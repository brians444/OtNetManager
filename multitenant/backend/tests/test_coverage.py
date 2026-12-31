"""Varios colectores por ubicacion: reparto, respaldo, estado desconocido,
alertas de colector y ping a pedido."""
import json
import threading
from datetime import datetime, timedelta

import pytest

import app.core.alerting as alerting
from app.core import collectors
from app.core.coverage import Coverage, current_statuses, is_connected
from app.models.audit_log import AuditLog
from app.models.collector import Collector, CollectorSubnet
from app.models.monitoring import Alert, DeviceStatusHistory
from app.models.user import DeviceInterface
from tests.conftest import TENANT
from tests.test_collectors import FakeCollector, plant  # noqa: F401

LONG_AGO = timedelta(minutes=10)


@pytest.fixture()
def add(db_session, plant):  # noqa: F811
  """Colector ya dado de alta en la planta."""
  def _add(name, coverage="location", subnets=(), connected=True, **fields):
    collector = Collector(**{
      "name": name, "location_id": plant["location"], "coverage": coverage, "public_key": b"x",
      "enrolled_at": datetime.utcnow() - LONG_AGO, "version": "0.3.0",
      "last_seen_at": datetime.utcnow() - (timedelta(0) if connected else LONG_AGO), **fields,
    })
    collector.subnets = [CollectorSubnet(subnet_id=s, is_backup=b) for s, b in subnets]
    db_session.add(collector)
    db_session.commit()
    return collector
  return _add


@pytest.fixture()
def responsible(db_session, plant):  # noqa: F811
  def _responsible():
    interface = db_session.get(DeviceInterface, plant["interface"])
    found = Coverage(db_session).responsible_for(interface)
    return found and found.name
  return _responsible


def seen(db_session, collector, ago):
  collector.last_seen_at = datetime.utcnow() - ago
  db_session.commit()


# ========== REPARTO ==========

def test_most_specific_connected_collector_measures(
  db_session, add, responsible, plant, subnet_factory  # noqa: F811
):
  a = subnet_factory(name="A", cidr="10.0.0.0/24", location_id=plant["location"]).id
  b = subnet_factory(name="B", cidr="10.0.1.0/24", location_id=plant["location"]).id
  added = [
    add("general-respaldo", "location_backup"), add("general"),
    add("subred-respaldo", "subnets", [(a, True)]), add("subred", "subnets", [(a, False)]),
  ]
  add("otra-subred", "subnets", [(b, False)])
  # La interfaz no tiene subred cargada: se deduce de su IP (10.0.0.5)
  for expected in ("subred", "subred-respaldo", "general", "general-respaldo", None):
    assert responsible() == expected
    if added:
      seen(db_session, added.pop(), LONG_AGO)
  db_session.get(DeviceInterface, plant["interface"]).subnet_id = b
  db_session.commit()
  assert responsible() == "otra-subred"


def test_each_target_goes_to_exactly_one_collector(
  db_session, add, plant, subnet_factory, device_factory, interface_factory  # noqa: F811
):
  a = subnet_factory(name="A", cidr="10.0.0.0/24", location_id=plant["location"]).id
  b = subnet_factory(name="B", cidr="10.0.1.0/24", location_id=plant["location"]).id
  device = device_factory(name="HMI", location_id=plant["location"])
  other = interface_factory(device.id, name="e", ip_address="10.0.1.5", subnet_id=b).id
  # Se respaldan entre si
  one = add("uno", "subnets", [(a, False), (b, True)])
  two = add("dos", "subnets", [(b, False), (a, True)])

  def targets(collector):
    config = collectors.heartbeat_and_config(collectors.Identity(TENANT, collector.id, ""))
    return [t["id"] for t in json.loads(config)["targets"]]
  assert (targets(one), targets(two)) == ([plant["interface"]], [other])
  seen(db_session, two, LONG_AGO)
  assert targets(one) == [plant["interface"], other]
  assert targets(two) == [other]  # al volver recupera lo suyo


def test_api_validates_and_saves_assignment(
  client, admin_headers, plant, subnet_factory, location_factory  # noqa: F811
):
  subnet = subnet_factory(name="A", cidr="10.0.0.0/24", location_id=plant["location"]).id
  foreign = subnet_factory(
    name="F", cidr="10.0.0.0/24", location_id=location_factory(name="Otra").id).id
  body = {"name": "N", "location_id": plant["location"], "coverage": "subnets"}

  def send(subnets, method="POST", url="/api/collectors", **extra):
    return client.request(method, url, headers=admin_headers, json={
      **body, "subnets": [{"subnet_id": s} for s in subnets], **extra})
  assert send([]).status_code == 400
  assert send([subnet, foreign]).status_code == 400
  created = send([subnet]).json()
  assert created["subnets"] == [
    {"subnet_id": subnet, "is_backup": False, "name": "A", "cidr": "10.0.0.0/24"}]
  url = f"/api/collectors/{created['id']}"
  assert send([subnet], "PUT", url).status_code == 200
  assert send([subnet], "PUT", url, coverage="location").json()["subnets"] == []
  # Ahora puede haber otro en la misma ubicacion
  assert send([], name="M", coverage="location_backup").status_code == 201


def test_deleting_the_subnet_does_not_widen_the_collector(
  client, admin_headers, db_session, add, responsible, plant, subnet_factory  # noqa: F811
):
  subnet = subnet_factory(name="A", cidr="10.0.0.0/24", location_id=plant["location"]).id
  add("uno", "subnets", [(subnet, False)])
  assert responsible() == "uno"
  assert client.delete(f"/api/subnets/{subnet}", headers=admin_headers).status_code in (200, 204)
  assert responsible() is None


# ========== RESULTADOS CON RESPALDO ==========

def test_late_results_do_not_contradict_the_backup(db_session, add, plant):  # noqa: F811
  """El principal quedo aislado y vio todo caido; el respaldo si llegaba."""
  main, backup = add("uno"), add("dos", "location_backup")

  def record(collector, minutes, latency):
    batch = collectors.Batch(
      datetime.utcnow() - timedelta(minutes=minutes), {plant["interface"]: latency})
    return collectors.record_batch(
      collectors.Identity(TENANT, collector.id, collector.name), batch)[0]
  for minutes in (20, 19, 18):
    assert record(backup, minutes, 1.0) == 1
  assert [record(main, m, None) for m in (30, 19.5, 18.5)] == [1, 0, 0]
  db_session.commit()
  assert db_session.query(DeviceStatusHistory).filter_by(status="offline").count() == 1


# ========== ESTADO DESCONOCIDO ==========

def status_of(db_session, plant):  # noqa: F811
  interface = db_session.get(DeviceInterface, plant["interface"])
  return current_statuses(db_session, [interface])[interface.id]


def test_status_is_unknown_when_nobody_measures(
  client, admin_headers, db_session, add, plant  # noqa: F811
):
  collector = add("uno")
  db_session.add(DeviceStatusHistory(
    interface_id=plant["interface"], status="offline", collector_id=collector.id))
  db_session.commit()
  current = status_of(db_session, plant)
  assert (current.status, current.measured_by) == ("offline", "uno")

  seen(db_session, collector, LONG_AGO)
  body = client.get("/api/monitoring/status", headers=admin_headers).json()
  assert (body["offline"], body["unknown"]) == (0, 1)
  assert body["interfaces"][0]["last_check"] is not None
  stats = client.get("/api/dashboard/stats", headers=admin_headers).json()
  assert (stats["devices_offline"], stats["devices_unknown"]) == (0, 1)

  add("dos", "location_backup")
  assert status_of(db_session, plant).status == "offline"


def test_old_measurement_is_unknown_only_with_a_collector(db_session, add, plant):  # noqa: F811
  db_session.add(DeviceStatusHistory(
    interface_id=plant["interface"], status="online", checked_at=datetime.utcnow() - LONG_AGO))
  db_session.commit()
  assert status_of(db_session, plant).status == "online"
  add("uno")
  assert status_of(db_session, plant).status == "unknown"


# ========== ALERTA DE COLECTOR ==========

def check(db_session):
  changed = alerting.update_collector_alerts(db_session)
  db_session.commit()
  return changed


def test_one_alert_per_disconnected_collector(
  client, admin_headers, db_session, add, plant  # noqa: F811
):
  collector = add("uno")
  assert not check(db_session)
  seen(db_session, collector, LONG_AGO)
  assert check(db_session) and not check(db_session)  # una sola
  [alert] = client.get("/api/alerts", headers=admin_headers).json()
  assert (alert["device_name"], alert["severity"]) == ("uno", "critical")
  assert alert["interface_id"] is None and "1 interfaces" in alert["message"]
  assert client.get("/api/dashboard/alerts-summary", headers=admin_headers).status_code == 200
  assert client.post(
    f"/api/alerts/{alert['id']}/acknowledge", headers=admin_headers).status_code == 200
  assert not check(db_session)
  seen(db_session, collector, timedelta(0))
  assert check(db_session)
  assert db_session.query(Alert).one().status == "resolved"


def test_alert_is_a_warning_when_there_is_a_backup(db_session, add):
  add("uno", connected=False)
  add("dos", "location_backup")
  check(db_session)
  assert db_session.query(Alert).one().severity == "warning"


def test_no_alert_right_after_enrolling(db_session, add):
  add("uno", last_seen_at=None, enrolled_at=datetime.utcnow())
  assert not check(db_session)


def test_collector_alerts_respect_user_locations(
  client, db_session, add, regular_user, regular_headers, location_factory, plant  # noqa: F811
):
  add("uno", connected=False)
  check(db_session)
  regular_user.allowed_locations = [location_factory(name="Otra")]
  db_session.commit()
  assert client.get("/api/alerts", headers=regular_headers).json() == []
  regular_user.allowed_locations = [db_session.get(Collector, 1).location]
  db_session.commit()
  assert len(client.get("/api/alerts", headers=regular_headers).json()) == 1


# ========== PING A PEDIDO ==========

@pytest.fixture()
def answering(client, admin_headers, plant):  # noqa: F811
  """Colector conectado que contesta un pedido con `answer(mensaje)`."""
  sockets = []

  def _start(answer, version="0.3.0"):
    created = client.post("/api/collectors", headers=admin_headers, json={
      "name": "Norte", "location_id": plant["location"]}).json()
    fake = FakeCollector(client)
    fake.enroll(created["enrollment_code"])
    ws = client.websocket_connect("/collector/ws").__enter__()
    sockets.append(ws)
    fake.auth(ws, version=version)
    assert [ws.receive_json()["type"] for _ in range(2)] == ["welcome", "config"]

    def serve():
      message = ws.receive_json()
      while message["type"] not in ("ping", "ports"):
        message = ws.receive_json()
      reply = answer(message)
      if reply is None:
        ws.close()
      else:
        ws.send_json({"type": f"{message['type']}_result", "id": message["id"], **reply})
    threading.Thread(target=serve, daemon=True).start()
    return fake
  yield _start
  for ws in sockets:
    ws.__exit__(None, None, None)


def test_ping_goes_through_the_collector(
  client, admin_headers, db_session, answering, plant  # noqa: F811
):
  asked = []
  fake = answering(lambda m: asked.append(m["ips"]) or {"results": [[0, 2.5]]})
  result = client.post(f"/api/monitoring/ping/{plant['interface']}", headers=admin_headers).json()
  assert (result["online"], result["latency_ms"], asked) == (True, 2.5, [["10.0.0.5"]])
  row = db_session.query(DeviceStatusHistory).one()
  assert (row.status, row.collector_id) == ("online", fake.collector_id)


def test_scan_goes_through_the_collector(
  client, admin_headers, db_session, answering, plant, subnet_factory  # noqa: F811
):
  subnet = subnet_factory(name="OT", cidr="10.0.0.0/29", location_id=plant["location"]).id
  # La ultima no se pudo medir: no figura como caida
  fake = answering(lambda m: {"results": [[i, 1.0 if i == 0 else None] for i in range(5)]})
  body = client.post(f"/api/network/{subnet}/scan", headers=admin_headers).json()
  assert (body["scanned_ips"], body["online_count"], body["offline_count"]) == (5, 1, 4)
  assert body["results"][0]["ip"] == "10.0.0.1"
  assert body["collector_name"] == db_session.get(Collector, fake.collector_id).name


@pytest.mark.parametrize("reply, status, text", [
  ({"results": []}, 409, "redes permitidas"),
  ({"results": [], "error": "sin ruta"}, 409, "sin ruta"),
  (None, 503, "no respondió"),
])
def test_failed_ping_is_an_error_and_not_offline(
  client, admin_headers, db_session, answering, plant, reply, status, text  # noqa: F811
):
  answering(lambda m: reply)
  response = client.post(f"/api/monitoring/ping/{plant['interface']}", headers=admin_headers)
  assert response.status_code == status and text in response.json()["detail"]
  assert db_session.query(DeviceStatusHistory).count() == 0


def test_ping_without_available_collector(
  client, admin_headers, db_session, add, plant, subnet_factory  # noqa: F811
):
  url = f"/api/devices/{plant['device']}/ping"
  collector = add("uno", connected=False)
  response = client.get(url, headers=admin_headers)
  assert response.status_code == 503 and "uno" in response.json()["detail"]
  seen(db_session, collector, timedelta(0))
  collector.version = "0.2.0"
  db_session.commit()
  response = client.get(url, headers=admin_headers)
  assert response.status_code == 409 and "0.3" in response.json()["detail"]
  # En varios a la vez se omite, no se informa caido
  assert client.post(
    "/api/devices/ping-multiple", headers=admin_headers, json={"device_ids": [plant["device"]]},
  ).json() == []
  big = subnet_factory(name="G", cidr="10.0.0.0/21", location_id=plant["location"]).id
  assert client.post(f"/api/network/{big}/scan", headers=admin_headers).status_code == 400
  assert is_connected(collector)


# ========== PAUSA ==========

def pause(client, headers, collector_id, **body):
  response = client.put(f"/api/collectors/{collector_id}/pause", headers=headers, json=body)
  assert response.status_code == 200, response.text
  return response.json()


def test_paused_collector_does_not_measure(
  client, admin_headers, regular_headers, db_session, add, responsible, plant  # noqa: F811
):
  main = add("principal").id
  assert client.put(
    f"/api/collectors/{main}/pause", headers=regular_headers, json={"paused": True}
  ).status_code == 403
  answer = pause(client, admin_headers, main, paused=True)
  assert (answer["paused"], answer["relay_paused"], answer["target_count"]) == (True, False, 0)
  assert answer["status"] == "connected" and responsible() is None
  config = json.loads(collectors.heartbeat_and_config(collectors.Identity(TENANT, main, "")))
  assert config["targets"] == []

  # A pedido tampoco, y el servidor no lo hace en su lugar
  response = client.get(f"/api/devices/{plant['device']}/ping", headers=admin_headers)
  assert response.status_code == 409 and "pausado: principal" in response.json()["detail"]
  assert db_session.query(DeviceInterface).join(DeviceInterface.device).filter(
    collectors.measured_by_server()).count() == 0

  add("respaldo", "location_backup")
  assert responsible() == "respaldo"
  assert pause(client, admin_headers, main, paused=False)["target_count"] == 1
  assert responsible() == "principal"


def test_paused_collector_has_no_alert(client, admin_headers, db_session, add):
  collector = add("uno", connected=False)
  assert check(db_session)
  pause(client, admin_headers, collector.id, paused=True)
  assert check(db_session) and not check(db_session)
  assert db_session.query(Alert).one().status == "resolved"
  pause(client, admin_headers, collector.id, paused=False)
  assert check(db_session)


# ========== ESCANEO DE PUERTOS ==========

def test_port_scan_goes_through_the_collector(
  client, admin_headers, admin_user, db_session, answering, plant  # noqa: F811
):
  asked = []
  answering(lambda m: asked.append((m["ip"], m["ports"], m["requested_by"])) or {
    "results": [[502, "open"], [80, "closed"], [9999, "open"]]}, version="0.4.0")
  response = client.post(
    f"/api/devices/{plant['device']}/ports", headers=admin_headers, json={"ports": [502, 80, 80]})
  body = response.json()
  assert asked == [("10.0.0.5", [502, 80], admin_user.username)]
  assert (body["collector_name"], body["ip_address"]) == ("Norte", "10.0.0.5")
  # El 9999 no se pidio
  assert body["results"] == [{"port": 80, "state": "closed"}, {"port": 502, "state": "open"}]
  entry = db_session.query(AuditLog).filter_by(resource_type="port_scan").one()
  assert (entry.resource_id, entry.details["ports"]) == (plant["device"], [502, 80, 80])


@pytest.mark.parametrize("version, reply, status, text", [
  ("0.4.0", {"results": [], "error": "fuera de sus redes"}, 409, "fuera de sus redes"),
  ("0.4.0", None, 503, "no respondió"),
  ("0.3.0", None, 409, "0.4"),
])
def test_failed_port_scan_is_an_error(
  client, admin_headers, answering, plant, version, reply, status, text  # noqa: F811
):
  answering(lambda m: reply, version=version)
  response = client.post(
    f"/api/devices/{plant['device']}/ports", headers=admin_headers, json={"ports": [80]})
  assert response.status_code == status and text in response.json()["detail"]


def test_port_scan_needs_admin_collector_and_valid_ports(
  client, admin_headers, regular_headers, plant  # noqa: F811
):
  url = f"/api/devices/{plant['device']}/ports"
  assert client.post(url, headers=regular_headers, json={"ports": [80]}).status_code == 403
  # Sin colector no lo hace el servidor
  response = client.post(url, headers=admin_headers, json={"ports": [80]})
  assert response.status_code == 409 and "necesita un colector" in response.json()["detail"]
  for ports in ([], [0], [65536], list(range(1, 66))):
    assert client.post(url, headers=admin_headers, json={"ports": ports}).status_code == 422
