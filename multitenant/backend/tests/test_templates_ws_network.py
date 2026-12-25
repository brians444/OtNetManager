"""Plantillas de instalacion (CRUD y errores de apply), gestor de WebSocket y
utilidades de red (ping). El flujo feliz de apply esta en
test_instalacion_templates.py."""
import asyncio
import threading
from types import SimpleNamespace

import pytest

import app.utils.network as network_module
from app.core.websocket import ConnectionManager
from tests.conftest import restrict_to_locations


# ========== PLANTILLAS ==========

def _template(client, headers, name="Tablero", items=("PLC", "HMI")):
  return client.post(
    "/api/instalacion-templates", headers=headers,
    json={"name": name, "items": [{"name": n} for n in items]},
  ).json()


def test_template_list_update_delete(client, admin_headers):
  tpl = _template(client, admin_headers)
  _template(client, admin_headers, name="Antes")
  assert [t["name"] for t in client.get("/api/instalacion-templates", headers=admin_headers).json()] == [
    "Antes", "Tablero"
  ]

  renamed = client.put(
    f"/api/instalacion-templates/{tpl['id']}", headers=admin_headers, json={"description": "MCC"}
  ).json()
  assert renamed["description"] == "MCC"
  assert len(renamed["items"]) == 2  # sin items en el payload, no se tocan

  replaced = client.put(
    f"/api/instalacion-templates/{tpl['id']}", headers=admin_headers, json={"items": [{"name": "RTU"}]}
  ).json()
  assert [i["name"] for i in replaced["items"]] == ["RTU"]

  assert client.delete(f"/api/instalacion-templates/{tpl['id']}", headers=admin_headers).status_code == 204
  assert client.delete(f"/api/instalacion-templates/{tpl['id']}", headers=admin_headers).status_code == 404
  assert client.put(
    f"/api/instalacion-templates/{tpl['id']}", headers=admin_headers, json={"name": "x"}
  ).status_code == 404


@pytest.fixture()
def apply_setup(client, admin_headers, location_factory, sector_factory, instalacion_factory, subnet_factory):
  loc = location_factory(name="FDP")
  sector = sector_factory(name="FDP:PAD1", location_id=loc.id)
  inst = instalacion_factory(name="Tablero 5", locacion_id=sector.id)
  subnet = subnet_factory(name="OT", cidr="10.30.0.0/24")
  tpl = _template(client, admin_headers)
  return SimpleNamespace(loc=loc, inst=inst, subnet=subnet, tpl=tpl)


def _apply(client, headers, template_id, instalacion_id, subnet_id):
  return client.post(
    "/api/instalacion-templates/apply", headers=headers,
    json={"template_id": template_id, "instalacion_id": instalacion_id, "subnet_id": subnet_id},
  )


def test_apply_template_reference_errors(client, admin_headers, apply_setup):
  s = apply_setup
  assert _apply(client, admin_headers, 999, s.inst.id, s.subnet.id).status_code == 404
  assert _apply(client, admin_headers, s.tpl["id"], 999, s.subnet.id).status_code == 404
  assert _apply(client, admin_headers, s.tpl["id"], s.inst.id, 999).status_code == 404

  empty = client.post("/api/instalacion-templates", headers=admin_headers, json={"name": "Vacia", "items": []}).json()
  assert _apply(client, admin_headers, empty["id"], s.inst.id, s.subnet.id).status_code == 400


def test_apply_template_respects_location_restriction(
  client, db_session, regular_user, regular_headers, location_factory, apply_setup
):
  other = location_factory(name="Otra")
  restrict_to_locations(db_session, regular_user, [other.id])
  s = apply_setup
  assert _apply(client, regular_headers, s.tpl["id"], s.inst.id, s.subnet.id).status_code == 403


# ========== WEBSOCKET MANAGER ==========

class FakeSocket:
  def __init__(self, fail=False):
    self.sent = []
    self.accepted = False
    self.fail = fail

  async def accept(self):
    self.accepted = True

  async def send_json(self, message):
    if self.fail:
      raise ConnectionError("cliente desconectado")
    self.sent.append(message)


def test_manager_broadcasts_by_topic_and_drops_dead_sockets():
  mgr = ConnectionManager()
  alive, dead, other = FakeSocket(), FakeSocket(fail=True), FakeSocket()

  async def scenario():
    await mgr.connect(alive, 1, ["alerts", "dashboard"])
    await mgr.connect(dead, 1, ["alerts"])
    await mgr.connect(other, 1, ["monitoring"])
    await mgr.broadcast(1, "alerts", {"type": "alert_created"})
    await mgr.broadcast(1, "sin-suscriptores", {"type": "x"})

  asyncio.run(scenario())
  assert alive.accepted and alive.sent == [{"type": "alert_created"}]
  assert other.sent == []
  assert dead not in mgr.connections.get((1, "alerts"), set())  # se limpio solo
  assert mgr.get_connection_count() == 2

  mgr.disconnect(alive)
  assert (1, "dashboard") not in mgr.connections  # el topic vacio se elimina
  assert mgr.get_connection_count() == 1


def test_scheduler_broadcast_reaches_websocket_clients(monkeypatch):
  import app.core.scheduler as scheduler_module
  import app.core.websocket as websocket_module

  mgr = ConnectionManager()
  delivered = threading.Event()

  class SignalingSocket(FakeSocket):
    async def send_json(self, message):
      await super().send_json(message)
      delivered.set()

  sock = SignalingSocket()
  mgr.connections[(1, "alerts")] = {sock}
  monkeypatch.setattr(websocket_module, "manager", mgr)

  # Loop "de uvicorn" corriendo en su propio hilo, registrado como en el lifespan
  loop = asyncio.new_event_loop()
  loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
  loop_thread.start()
  monkeypatch.setattr(websocket_module, "_main_loop", loop)
  try:
    # El job corre en un hilo del ThreadPoolExecutor de APScheduler, sin loop propio
    worker = threading.Thread(
      target=scheduler_module._broadcast_sync, args=(1, "alerts", {"type": "alert_created"})
    )
    worker.start()
    worker.join(timeout=5)
    assert delivered.wait(timeout=5)
    assert sock.sent == [{"type": "alert_created"}]
  finally:
    loop.call_soon_threadsafe(loop.stop)
    loop_thread.join(timeout=5)
    loop.close()


def test_scheduler_broadcast_without_main_loop_is_skipped(monkeypatch):
  import app.core.scheduler as scheduler_module
  import app.core.websocket as websocket_module

  monkeypatch.setattr(websocket_module, "_main_loop", None)
  scheduler_module._broadcast_sync(1, "alerts", {"type": "x"})  # no explota


# ========== UTILIDADES DE RED ==========

def test_network_helpers_handle_invalid_cidr():
  assert network_module.get_all_ips_in_subnet("no-es-cidr") == []
  assert network_module.is_ip_in_subnet("10.0.0.1", "no-es-cidr") is False
  assert network_module.get_subnet_info("no-es-cidr") == {}
  assert network_module.get_reserved_ips("no-es-cidr", "10.0.0.1") == {"10.0.0.1"}


def test_get_subnet_info():
  info = network_module.get_subnet_info("192.168.10.0/26")
  assert info == {
    "network_address": "192.168.10.0",
    "broadcast_address": "192.168.10.63",
    "netmask": "255.255.255.192",
    "prefix_length": 26,
    "total_hosts": 62,
  }
  assert network_module.get_subnet_info("10.0.0.0/31")["total_hosts"] == 2


def test_capacity_for_point_to_point_and_invalid():
  assert network_module.compute_subnet_capacity("10.0.0.0/31", None, set())["usable_ips"] == 2
  assert network_module.compute_subnet_capacity("10.0.0.5/32", None, {"10.0.0.5"})["free_ips"] == 0
  assert network_module.compute_subnet_capacity("basura", None, set())["usable_ips"] == 0
  # IPs basura o de otra red en las interfaces no rompen el conteo
  capacity = network_module.compute_subnet_capacity("10.0.0.0/30", None, {"abc", "192.168.0.1"})
  assert capacity["used_ips"] == 0


@pytest.mark.parametrize("system,stdout,expected", [
  ("Windows", "Respuesta desde 10.0.0.1: bytes=32 tiempo=4ms TTL=64\n", 4.0),
  ("Windows", "Reply from 10.0.0.1: bytes=32 time<1ms TTL=64\n", 1.0),
  ("Linux", "64 bytes from 10.0.0.1: icmp_seq=1 ttl=64 time=0.42 ms\n", 0.42),
  ("Linux", "sin datos de tiempo\n", None),
])
def test_ping_host_parses_latency(monkeypatch, system, stdout, expected):
  monkeypatch.setattr(network_module.platform, "system", lambda: system)
  monkeypatch.setattr(network_module.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=stdout))
  result = network_module.ping_host("10.0.0.1")
  assert (result["online"], result["latency_ms"]) == (True, expected)


def test_ping_host_offline_timeout_and_error(monkeypatch):
  monkeypatch.setattr(network_module.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout=""))
  assert network_module.ping_host("10.0.0.1")["online"] is False

  def timeout(*a, **k):
    raise network_module.subprocess.TimeoutExpired(cmd="ping", timeout=1)

  monkeypatch.setattr(network_module.subprocess, "run", timeout)
  assert network_module.ping_host("10.0.0.1")["error"] == "Timeout"

  def boom(*a, **k):
    raise OSError("ping no instalado")

  monkeypatch.setattr(network_module.subprocess, "run", boom)
  assert network_module.ping_host("10.0.0.1")["error"] == "ping no instalado"


def test_ping_multiple_hosts_sorted_by_ip(monkeypatch):
  monkeypatch.setattr(
    network_module, "ping_host",
    lambda ip, timeout=2: {"ip": ip, "online": True, "latency_ms": 1.0, "error": None},
  )
  results = network_module.ping_multiple_hosts(["10.0.0.10", "10.0.0.2", "10.0.0.1"])
  assert [r["ip"] for r in results] == ["10.0.0.1", "10.0.0.2", "10.0.0.10"]  # orden numerico
