"""Colectores: alta, autenticacion, configuracion y registro de resultados, con
un colector simulado que habla el mismo protocolo que el real."""
import base64
import hashlib
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.websockets import WebSocketDisconnect

import app.core.scheduler as scheduler_module
from app.api import collector_ws
from app.core import collectors, coverage
from app.core.alerting import update_alerts
from app.core.config import settings
from app.core.provisioning import create_tenant
from app.core.tenancy import context
from app.models.collector import Collector
from app.models.monitoring import Alert, AlertConfig, DeviceStatusHistory, MonitoringConfig
from app.models.tenant import Tenant
from generate_cert import generate_cert
from tests.conftest import TENANT

INFO = {"version": "0.0.0", "platform": "test"}


class FakeCollector:
  """Lo que hace el colector en Rust, para probar el servidor por separado."""

  def __init__(self, client):
    self.client = client
    self.key = Ed25519PrivateKey.generate()
    self.fingerprint = collectors.server_fingerprint()
    self.tenant_id = self.collector_id = None

  def enroll(self, code: str) -> dict:
    raw = base64.b32decode(code.replace("-", ""))
    self.tenant_id, secret = int.from_bytes(raw[:4], "big"), raw[4:14]
    assert raw[14:] == self.fingerprint[:16]
    with self.client.websocket_connect("/collector/ws") as ws:
      nonce = bytes.fromhex(ws.receive_json()["nonce"])
      signed = b"ipcontroller-collector-enroll-v1\0" + self.fingerprint + nonce + secret
      ws.send_json({
        "type": "enroll", "tenant_id": self.tenant_id, "secret": secret.hex(),
        "public_key": self.key.public_key().public_bytes_raw().hex(),
        "signature": self.key.sign(signed).hex(), **INFO,
      })
      answer = ws.receive_json()
    self.collector_id = answer["collector_id"]
    return answer

  def auth(self, ws, **override) -> None:
    nonce = bytes.fromhex(ws.receive_json()["nonce"])
    signed = b"ipcontroller-collector-auth-v1\0" + self.fingerprint + nonce
    ws.send_json({
      "type": "auth", "tenant_id": self.tenant_id, "collector_id": self.collector_id,
      "signature": self.key.sign(signed).hex(), **INFO, **override,
    })


def close_code(ws) -> int:
  with pytest.raises(WebSocketDisconnect) as exc:
    ws.receive_json()
  return exc.value.code


def ms(moment: datetime) -> int:
  return int(moment.replace(tzinfo=timezone.utc).timestamp() * 1000)


@pytest.fixture()
def plant(db_session, location_factory, device_factory, interface_factory):
  """Planta con un equipo; monitoreo activo."""
  db_session.add(MonitoringConfig(enabled=True, ping_interval_seconds=60))
  db_session.add(AlertConfig(name="Global", is_default=True, offline_threshold=2))
  db_session.commit()
  location = location_factory(name="Planta")
  device = device_factory(name="PLC", location_id=location.id)
  interface = interface_factory(device.id, name="eth0", ip_address="10.0.0.5")
  return {"location": location.id, "device": device.id, "interface": interface.id}


@pytest.fixture()
def create(client, admin_headers, plant):
  def _create(**body):
    response = client.post(
      "/api/collectors", headers=admin_headers,
      json={"name": "Norte", "location_id": plant["location"], **body})
    assert response.status_code == 201, response.text
    return response.json()
  return _create


@pytest.fixture()
def collector(client, create):
  fake = FakeCollector(client)
  fake.enroll(create()["enrollment_code"])
  return fake


# ========== ALTA ==========

def test_enrollment_code_works_once(client, admin_headers, create):
  created = create()
  assert created["status"] == "pending"
  answer = FakeCollector(client).enroll(created["enrollment_code"])
  assert (answer["type"], answer["collector_id"], answer["name"]) == ("enrolled", created["id"], "Norte")
  with pytest.raises(WebSocketDisconnect) as exc:
    FakeCollector(client).enroll(created["enrollment_code"])
  assert exc.value.code == 4001
  listed = client.get("/api/collectors", headers=admin_headers).json()[0]
  assert (listed["status"], listed["platform"]) == ("disconnected", "test")
  audit = client.get("/api/audit", headers=admin_headers).json()
  assert "COLLECTOR_ENROLL" in str(audit)


def test_expired_and_replaced_codes_are_rejected(client, admin_headers, db_session, create):
  first = create()
  second = client.post(
    f"/api/collectors/{first['id']}/enrollment-code", headers=admin_headers).json()
  with pytest.raises(WebSocketDisconnect):
    FakeCollector(client).enroll(first["enrollment_code"])
  db_session.query(Collector).one().enroll_expires_at = datetime.utcnow() - timedelta(seconds=1)
  db_session.commit()
  with pytest.raises(WebSocketDisconnect):
    FakeCollector(client).enroll(second["enrollment_code"])


def test_code_is_not_stored_and_never_listed(client, admin_headers, db_session, create):
  created = create()
  secret = base64.b32decode(created["enrollment_code"].replace("-", ""))[4:14]
  assert db_session.query(Collector).one().enroll_hash == hashlib.sha256(secret).hexdigest()
  assert "enrollment_code" not in client.get("/api/collectors", headers=admin_headers).json()[0]


def test_reinstall_keeps_old_key_until_new_one_enrolls(client, admin_headers, collector):
  url = f"/api/collectors/{collector.collector_id}/enrollment-code"
  code = client.post(url, headers=admin_headers).json()["enrollment_code"]
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    assert ws.receive_json()["type"] == "welcome"
  FakeCollector(client).enroll(code)
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    assert close_code(ws) == 4001


def test_enrollment_needs_https(client, admin_headers, plant, monkeypatch):
  monkeypatch.setattr(settings.collectors, "certificate", "")
  response = client.post(
    "/api/collectors", headers=admin_headers, json={"name": "N", "location_id": plant["location"]})
  assert response.status_code == 503 and "HTTPS" in response.json()["detail"]
  assert client.get("/api/collectors", headers=admin_headers).json() == []


def test_management_is_admin_only_and_validates(client, admin_headers, regular_headers, create, plant):
  created = create()
  url = "/api/collectors"
  assert client.get(url, headers=regular_headers).status_code == 403
  assert client.delete(f"{url}/{created['id']}", headers=regular_headers).status_code == 403
  same = {"name": "Norte", "location_id": plant["location"]}
  assert client.post(url, headers=admin_headers, json=same).status_code == 400
  assert client.post(
    url, headers=admin_headers, json={"name": "Otro", "location_id": 999}).status_code == 400


def test_renewing_the_certificate_keeps_the_fingerprint(tmp_path, monkeypatch):
  monkeypatch.setattr(settings.collectors, "certificate", str(tmp_path / "server.crt"))
  seen = set()
  for _ in range(2):
    generate_cert(tmp_path)
    seen.add((collectors.server_fingerprint(), (tmp_path / "server.crt").read_bytes()))
  assert len(seen) == 2 and len({fingerprint for fingerprint, _ in seen}) == 1


# ========== AUTENTICACION ==========

def test_auth_rejects_wrong_key_replay_and_other_server(client, collector):
  stranger = FakeCollector(client)
  stranger.tenant_id, stranger.collector_id = collector.tenant_id, collector.collector_id
  with client.websocket_connect("/collector/ws") as ws:
    stranger.auth(ws)
    assert close_code(ws) == 4001

  # Firma hecha para otra conexion
  old = collector.key.sign(b"ipcontroller-collector-auth-v1\0" + collector.fingerprint + bytes(32))
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws, signature=old.hex())
    assert close_code(ws) == 4001

  collector.fingerprint = bytes(32)  # firma hecha para otro servidor
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    assert close_code(ws) == 4001


def test_collector_of_other_tenant_cannot_enter(client, db_session, collector):
  with context(db_session):
    other = create_tenant(db_session, "Otra").id
    db_session.commit()
  collector.tenant_id = other
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    assert close_code(ws) == 4001


def test_deleting_a_connected_collector_stops_it(client, admin_headers, collector):
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    assert ws.receive_json()["type"] == "welcome"
    assert ws.receive_json()["targets"]
    client.delete(f"/api/collectors/{collector.collector_id}", headers=admin_headers)
    assert ws.receive_json()["targets"] == []
    assert close_code(ws) == 4001


def test_deleted_collector_or_inactive_tenant_cannot_enter(client, admin_headers, db_session, collector):
  db_session.get(Tenant, TENANT).is_active = False
  db_session.commit()
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    assert close_code(ws) == 4001
  db_session.get(Tenant, TENANT).is_active = True
  db_session.commit()
  client.delete(f"/api/collectors/{collector.collector_id}", headers=admin_headers)
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    assert close_code(ws) == 4001


@pytest.mark.parametrize("message", ["no es json", "[]", "{}", '{"type": "auth"}', '{"type": "results"}'])
def test_garbage_before_auth_closes(client, message):
  with client.websocket_connect("/collector/ws") as ws:
    ws.receive_json()
    ws.send_text(message)
    assert close_code(ws) == 4000


def test_silent_client_is_dropped(client, monkeypatch):
  monkeypatch.setattr(collector_ws, "HANDSHAKE_TIMEOUT", 0.05)
  with client.websocket_connect("/collector/ws") as ws:
    ws.receive_json()
    assert close_code(ws) == 1000


# ========== CONFIGURACION ==========

def test_config_has_only_its_location_and_follows_changes(
  client, admin_headers, collector, plant, device_factory, interface_factory, monkeypatch
):
  monkeypatch.setattr(collector_ws, "HEARTBEAT", 0.05)
  elsewhere = device_factory(name="Ajeno")
  interface_factory(elsewhere.id, name="e", ip_address="10.0.0.6")
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    assert ws.receive_json()["type"] == "welcome"
    config = ws.receive_json()
    assert config["targets"] == [{"id": plant["interface"], "ip": "10.0.0.5"}]
    assert (config["interval_seconds"], config["attempts"]) == (60, 3)
    assert client.get("/api/collectors", headers=admin_headers).json()[0]["status"] == "connected"

    client.put(f"/api/devices/{plant['device']}", headers=admin_headers, json={"monitoring_enabled": False})
    message = ws.receive_json()
    while message["type"] == "alive":
      message = ws.receive_json()
    assert message["targets"] == []

    # Al eliminarlo se corta en el acto, no en la proxima conexion
    client.delete(f"/api/collectors/{collector.collector_id}", headers=admin_headers)
    with pytest.raises(WebSocketDisconnect) as exc:
      while True:
        ws.receive_json()
    assert exc.value.code == 4001


def test_silent_collector_is_not_seen_as_connected(client, admin_headers, collector, monkeypatch):
  """Cable cortado: la conexion sigue abierta, pero ya no contesta."""
  monkeypatch.setattr(collector_ws, "HEARTBEAT", 0.05)
  monkeypatch.setattr(coverage, "CONNECTED_WITHIN", timedelta(seconds=0.6))

  def status():
    return client.get("/api/collectors", headers=admin_headers).json()[0]["status"]
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    for _ in range(20):  # contesta por mas tiempo que el limite
      ws.receive_json()
      ws.send_json({"type": "alive"})
    assert status() == "connected"
    for _ in range(20):
      ws.receive_json()
    assert status() == "disconnected"


def test_new_connection_replaces_previous(client, collector):
  with client.websocket_connect("/collector/ws") as first:
    collector.auth(first)
    assert first.receive_json()["type"] == "welcome"
    assert first.receive_json()["type"] == "config"
    with client.websocket_connect("/collector/ws") as second:
      collector.auth(second)
      assert second.receive_json()["type"] == "welcome"
      assert close_code(first) == 4009


# ========== RESULTADOS ==========

@pytest.fixture()
def record(collector):
  identity = collectors.Identity(collector.tenant_id, collector.collector_id, "Norte")

  def _record(ago: timedelta, results: dict, **extra):
    batch = collectors.Batch(datetime.utcnow() - ago, results, **extra)
    return collectors.record_batch(identity, batch), batch
  _record.again = lambda batch: collectors.record_batch(identity, batch)
  return _record


def test_results_over_websocket_are_stored_and_acknowledged(client, db_session, collector, plant):
  now = datetime.utcnow()
  message = {
    "type": "results", "batch": "b1", "measured_at": ms(now),
    "results": [[plant["interface"], 1.5]], "denied": 2, "error": "algo",
  }
  with client.websocket_connect("/collector/ws") as ws:
    collector.auth(ws)
    assert [ws.receive_json()["type"] for _ in range(2)] == ["welcome", "config"]
    for _ in range(2):  # reenvio: se confirma igual, sin duplicar
      ws.send_json(message)
      assert ws.receive_json() == {"type": "ack", "batch": "b1"}
  db_session.commit()
  row = db_session.query(DeviceStatusHistory).one()
  assert (row.status, row.latency_ms, row.collector_id) == ("online", 1.5, collector.collector_id)
  assert abs(row.checked_at - now) < timedelta(milliseconds=2)
  stored = db_session.query(Collector).one()
  assert (stored.denied_count, stored.last_error) == (2, "algo")


def test_invalid_results_close_the_connection(client, collector):
  for results in ([["x", 1]], [[1, -1]], [[0, 1]], "nada"):
    with client.websocket_connect("/collector/ws") as ws:
      collector.auth(ws)
      ws.receive_json(), ws.receive_json()
      ws.send_json({"type": "results", "batch": "b", "measured_at": 1, "results": results})
      assert close_code(ws) == 4000


def test_results_of_unassigned_interfaces_are_ignored(
  db_session, record, plant, device_factory, interface_factory
):
  other = interface_factory(device_factory(name="Otro").id, name="e", ip_address="10.0.0.9").id
  (new, _), _ = record(timedelta(0), {plant["interface"]: 1.0, other: 1.0, 9999: 1.0})
  assert new == 1
  db_session.commit()
  assert [h.interface_id for h in db_session.query(DeviceStatusHistory)] == [plant["interface"]]


def test_alert_opens_and_resolves_with_live_results(db_session, record, plant):
  down, up = {plant["interface"]: None}, {plant["interface"]: 1.0}
  assert record(timedelta(seconds=90), down)[0] == (1, False)
  assert record(timedelta(seconds=30), down)[0] == (1, True)
  assert record(timedelta(seconds=0), up)[0] == (1, False)
  db_session.commit()
  assert db_session.query(Alert).one().status == "resolved"


def test_late_results_fill_history_without_alerts(db_session, record, plant):
  """Corte de 40 minutos: el equipo estuvo caido un rato, pero ya volvio."""
  for minutes in range(40, 5, -5):
    assert record(timedelta(minutes=minutes), {plant["interface"]: None})[0] == (1, False)
  record(timedelta(0), {plant["interface"]: 1.0})
  db_session.commit()
  assert db_session.query(Alert).count() == 0
  assert db_session.query(DeviceStatusHistory).count() == 8


def test_out_of_order_batch_does_not_override_current_state(db_session, record, plant):
  record(timedelta(0), {plant["interface"]: 1.0})
  for seconds in (50, 40):
    record(timedelta(seconds=seconds), {plant["interface"]: None})
  db_session.commit()
  assert db_session.query(Alert).count() == 0


def test_future_batch_is_discarded(db_session, record, plant):
  assert record(timedelta(minutes=-30), {plant["interface"]: None})[0] == (0, False)
  db_session.commit()
  assert db_session.query(DeviceStatusHistory).count() == 0


def test_alert_needs_consecutive_failures(db_session, plant):
  """Dos fallas con una respuesta en el medio no son dos seguidas."""
  now = datetime.utcnow()
  for minutes, status in ((3, "offline"), (2, "online"), (1, "offline")):
    db_session.add(DeviceStatusHistory(
      interface_id=plant["interface"], status=status, checked_at=now - timedelta(minutes=minutes)))
  db_session.flush()
  assert update_alerts(db_session, {plant["interface"]: False}) == 0


def test_history_survives_deleting_the_collector(client, admin_headers, db_session, record, collector, plant):
  record(timedelta(0), {plant["interface"]: 1.0})
  assert client.delete(
    f"/api/collectors/{collector.collector_id}", headers=admin_headers).status_code == 204
  assert db_session.query(DeviceStatusHistory).one().collector_id is None


# ========== EL SERVIDOR NO MIDE LO DEL COLECTOR ==========

def test_server_leaves_covered_locations_to_the_collector(
  client, admin_headers, db_session, create, plant, device_factory, interface_factory, monkeypatch
):
  pinged = []
  monkeypatch.setattr(scheduler_module, "ping_host", lambda ip, **k: pinged.append(ip) or (True, 1.0))
  interface_factory(device_factory(name="SinUbicacion").id, name="e", ip_address="10.0.0.6")
  created = create()
  db_session.commit()

  scheduler_module.ping_tenant_devices(TENANT)
  assert sorted(pinged) == ["10.0.0.5", "10.0.0.6"]  # sin alta, sigue el servidor

  pinged.clear()
  FakeCollector(client).enroll(created["enrollment_code"])
  scheduler_module.ping_tenant_devices(TENANT)
  assert pinged == ["10.0.0.6"]



def test_server_ping_can_be_disabled(monkeypatch):
  monkeypatch.setattr(settings.collectors, "server_ping", False)
  monkeypatch.setattr(scheduler_module, "active_tenant_ids", lambda: pytest.fail("no tenia que medir"))
  scheduler_module.ping_due_tenants()


def test_collector_reports_its_host(client, admin_headers, create):
  fake = FakeCollector(client)
  fake.enroll(create()["enrollment_code"])
  host = {"hostname": "SRV-PLANTA", "os": "Windows Server 2012 R2", "ips": ["10.0.0.9", "192.168.1.9"]}

  def connect(**info):
    with client.websocket_connect("/collector/ws") as ws:
      fake.auth(ws, **info)
      ws.receive_json()
    [listed] = client.get("/api/collectors", headers=admin_headers).json()
    return {"hostname": listed["hostname"], "os": listed["os"], "ips": listed["ip_addresses"]}

  assert connect() == {"hostname": None, "os": None, "ips": []}  # anterior a la 0.5
  assert connect(host=host) == host
