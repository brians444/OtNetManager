import pytest
from starlette.websockets import WebSocketDisconnect
from tests.conftest import token_data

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
  assert body["collector_name"] is None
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

  refresh = create_refresh_token(data=token_data(regular_user.id))
  with pytest.raises(WebSocketDisconnect) as exc:
    with client.websocket_connect(f"/ws?token={refresh}") as ws:
      ws.receive_text()
  assert exc.value.code == 4001
