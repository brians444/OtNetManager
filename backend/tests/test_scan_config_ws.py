import pytest
import yaml
from starlette.websockets import WebSocketDisconnect

# ========== NETWORK SCAN ==========


def test_scan_subnet_classifies_hosts(
  client, admin_headers, subnet_factory, device_factory, interface_factory, monkeypatch
):
  import app.api.network_scan as scan_module

  subnet = subnet_factory(name="S", cidr="10.20.0.0/29")  # hosts .1-.6
  device = device_factory(name="PLC")
  interface_factory(device.id, ip_address="10.20.0.2", subnet_id=subnet.id)
  online = {"10.20.0.2", "10.20.0.3"}  # .2 registrada, .3 nueva

  def fake_ping(ips, max_workers=20, timeout=2):
    return [{"ip": ip, "online": ip in online, "latency_ms": 1.0 if ip in online else None} for ip in ips]

  monkeypatch.setattr(scan_module, "ping_multiple_hosts", fake_ping)
  body = client.post(f"/api/network/{subnet.id}/scan", headers=admin_headers).json()
  assert body["scanned_ips"] == 6
  assert (body["online_count"], body["offline_count"]) == (2, 4)
  assert (body["registered_count"], body["new_count"]) == (1, 1)
  by_ip = {r["ip"]: r for r in body["results"]}
  assert by_ip["10.20.0.2"]["device_name"] == "PLC"
  assert by_ip["10.20.0.3"]["is_registered"] is False


def test_scan_admin_only_and_missing_subnet(client, admin_headers, regular_headers, subnet_factory):
  subnet = subnet_factory(name="S", cidr="10.21.0.0/30")
  assert client.post(f"/api/network/{subnet.id}/scan", headers=regular_headers).status_code == 403
  assert client.post("/api/network/999/scan", headers=admin_headers).status_code == 404


def test_quick_add_creates_device_with_primary_interface(
  client, admin_headers, db_session, subnet_factory
):
  from app.models.user import DeviceInterface

  subnet = subnet_factory(name="S", cidr="10.22.0.0/24")
  payload = {"ip_address": "10.22.0.9", "name": "Descubierto", "subnet_id": subnet.id}
  created = client.post("/api/network/quick-add", headers=admin_headers, json=payload)
  assert created.status_code == 201

  iface = db_session.query(DeviceInterface).filter_by(ip_address="10.22.0.9").one()
  assert iface.is_primary is True
  assert iface.subnet_id == subnet.id
  assert iface.device.name == "Descubierto"

  dup = client.post("/api/network/quick-add", headers=admin_headers, json={**payload, "name": "Otro"})
  assert dup.status_code == 400
  assert "Descubierto" in dup.json()["detail"]


def test_quick_add_validations(client, admin_headers, regular_headers, subnet_factory):
  subnet = subnet_factory(name="S", cidr="10.23.0.0/24")
  payload = {"ip_address": "10.23.0.9", "name": "X", "subnet_id": subnet.id}
  assert client.post("/api/network/quick-add", headers=regular_headers, json=payload).status_code == 403
  assert client.post(
    "/api/network/quick-add", headers=admin_headers, json={**payload, "subnet_id": 999}
  ).status_code == 404


def test_quick_add_rejects_ip_outside_subnet(client, admin_headers, subnet_factory):
  subnet = subnet_factory(name="S", cidr="10.24.0.0/24")
  response = client.post(
    "/api/network/quick-add", headers=admin_headers,
    json={"ip_address": "192.168.99.9", "name": "X", "subnet_id": subnet.id},
  )
  assert response.status_code == 400


def test_quick_add_rejects_reserved_ip(client, admin_headers, db_session, subnet_factory):
  subnet = subnet_factory(name="S", cidr="10.25.0.0/24")
  subnet.default_gateway = "10.25.0.1"
  db_session.commit()
  for ip in ("10.25.0.0", "10.25.0.1", "10.25.0.255"):
    response = client.post(
      "/api/network/quick-add", headers=admin_headers,
      json={"ip_address": ip, "name": "X", "subnet_id": subnet.id},
    )
    assert response.status_code == 400, ip


# ========== DATABASE CONFIG ==========

@pytest.fixture()
def isolated_config(tmp_path, monkeypatch):
  """config.yaml temporal y cwd temporal: save_config escribe un
  config_backup_*.yaml en el directorio actual (por eso aparecian esos
  archivos sueltos en backend/)."""
  import app.api.config as config_module

  config_file = tmp_path / "config.yaml"
  config_file.write_text(yaml.safe_dump({
    "database": {"type": "sqlite", "name": "ipcontrol"},
    "server": {"port": 8006},
  }), encoding="utf-8")
  monkeypatch.setattr(config_module, "CONFIG_PATH", str(config_file))
  monkeypatch.chdir(tmp_path)
  return config_file


def test_database_config_endpoints_admin_only(client, regular_headers, isolated_config):
  for method, url in [
    ("get", "/api/config/database"),
    ("get", "/api/config/database/dual-write/status"),
    ("post", "/api/config/database/dual-write/disable"),
    ("post", "/api/config/database/cutover"),
  ]:
    assert getattr(client, method)(url, headers=regular_headers).status_code == 403, url
  body = {"type": "sqlite", "name": "x"}
  assert client.post("/api/config/database/test", headers=regular_headers, json=body).status_code == 403
  assert client.put("/api/config/database", headers=regular_headers, json=body).status_code == 403


def test_get_database_config(client, admin_headers, isolated_config):
  body = client.get("/api/config/database", headers=admin_headers).json()
  assert body["type"] == "sqlite"
  assert body["current_type"] == "sqlite"
  assert body["requires_restart"] is True


def test_database_connection_test(client, admin_headers, isolated_config):
  ok = client.post(
    "/api/config/database/test", headers=admin_headers, json={"type": "sqlite", "name": "prueba"}
  ).json()
  assert ok["success"] is True

  missing = client.post(
    "/api/config/database/test", headers=admin_headers, json={"type": "postgresql", "name": "db"}
  ).json()
  assert missing["success"] is False

  invalid = client.post(
    "/api/config/database/test", headers=admin_headers, json={"type": "mysql", "name": "db"}
  )
  assert invalid.status_code == 422


def test_update_database_config_failing_connection_does_not_write(
  client, admin_headers, isolated_config
):
  before = isolated_config.read_text(encoding="utf-8")
  response = client.put(
    "/api/config/database", headers=admin_headers,
    json={"type": "postgresql", "host": "127.0.0.1", "port": 1, "user": "u", "password": "p", "name": "db"},
  )
  assert response.status_code == 400
  assert isolated_config.read_text(encoding="utf-8") == before
  assert list(isolated_config.parent.glob("config_backup_*.yaml")) == []


def test_update_database_config_writes_and_keeps_backup(client, admin_headers, isolated_config):
  response = client.put(
    "/api/config/database", headers=admin_headers, json={"type": "sqlite", "name": "nueva"}
  )
  assert response.status_code == 200

  saved = yaml.safe_load(isolated_config.read_text(encoding="utf-8"))
  assert saved["database"]["name"] == "nueva"
  assert saved["server"] == {"port": 8006}  # el resto del archivo se conserva
  backups = list(isolated_config.parent.glob("config_backup_*.yaml"))
  assert len(backups) == 1
  assert yaml.safe_load(backups[0].read_text(encoding="utf-8"))["database"]["name"] == "ipcontrol"


def test_dual_write_status_disabled_by_default(client, admin_headers, isolated_config):
  body = client.get("/api/config/database/dual-write/status", headers=admin_headers).json()
  assert body["enabled"] is False


# ========== WEBSOCKET ==========

@pytest.mark.parametrize("query", ["", "?token=no-es-un-jwt"])
def test_websocket_rejects_missing_or_invalid_token(client, query):
  with pytest.raises(WebSocketDisconnect) as exc:
    with client.websocket_connect(f"/ws{query}") as ws:
      ws.receive_text()
  assert exc.value.code == 4001


def test_websocket_ping_pong_with_valid_token(client, admin_token):
  with client.websocket_connect(f"/ws?token={admin_token}&topics=alerts") as ws:
    ws.send_text("ping")
    assert ws.receive_text() == "pong"


def test_websocket_rejects_refresh_token(client, regular_user):
  from app.core.security import create_refresh_token

  refresh = create_refresh_token(data={"sub": str(regular_user.id)})
  with pytest.raises(WebSocketDisconnect) as exc:
    with client.websocket_connect(f"/ws?token={refresh}") as ws:
      ws.receive_text()
  assert exc.value.code == 4001
