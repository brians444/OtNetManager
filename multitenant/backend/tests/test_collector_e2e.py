"""El colector real contra un servidor real, por TLS, con la red cortada en el
medio. Necesita el ejecutable: COLLECTOR_BIN=../collector/target/release/collector

E2E_CUT_SECONDS alarga el corte (por defecto 14 s)."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.core.config import settings
from app.models.collector import Collector
from app.models.monitoring import Alert, AlertConfig, DeviceStatusHistory, MonitoringConfig
from tests.conftest import BACKEND

BINARY = os.environ.get("COLLECTOR_BIN")
if BINARY:
  BINARY = str(Path(BINARY).resolve())  # Windows no lanza "../x/y.exe"
CUT_SECONDS = int(os.environ.get("E2E_CUT_SECONDS", "14"))

pytestmark = pytest.mark.skipif(not BINARY, reason="falta COLLECTOR_BIN")


class Network:
  """Proxy TCP entre el colector y el servidor, que se puede cortar."""

  def __init__(self, target_port: int) -> None:
    self._target = ("127.0.0.1", target_port)
    self._listener = socket.create_server(("127.0.0.1", 0))
    self.port = self._listener.getsockname()[1]
    self._sockets: list[socket.socket] = []
    self.frozen = self.down = False
    threading.Thread(target=self._accept, daemon=True).start()

  def _accept(self) -> None:
    while True:
      try:
        incoming, _ = self._listener.accept()
      except OSError:
        return
      if self.down:
        incoming.close()
        continue
      outgoing = socket.create_connection(self._target)
      self._sockets += [incoming, outgoing]
      for pair in ((incoming, outgoing), (outgoing, incoming)):
        threading.Thread(target=self._forward, args=pair, daemon=True).start()

  def _forward(self, source: socket.socket, destination: socket.socket) -> None:
    try:
      while data := source.recv(65536):
        if not self.frozen:  # congelada: lo enviado se pierde sin aviso
          destination.sendall(data)
    except OSError:
      pass
    # Con close() solo, en Linux la otra punta no se entera mientras el otro
    # hilo siga leyendo del mismo socket
    self._shut(source, destination)

  @staticmethod
  def _shut(*sockets: socket.socket) -> None:
    for s in sockets:
      try:
        s.shutdown(socket.SHUT_RDWR)
      except OSError:
        pass

  def cut(self) -> None:
    self.down = True
    self._shut(*self._sockets)
    self._sockets.clear()

  def restore(self) -> None:
    self.frozen = self.down = False

  def close(self) -> None:
    self.cut()
    self._listener.close()


def wait_for(condition, timeout: float, what: str) -> None:
  deadline = time.monotonic() + timeout
  while not condition():
    assert time.monotonic() < deadline, f"no llego a: {what}"
    time.sleep(0.2)


SERVE = """
import sys, uvicorn
from app.api import collector_ws
collector_ws.HEARTBEAT = float(sys.argv[1])
uvicorn.run("app.main:app", port=int(sys.argv[2]), ssl_certfile=sys.argv[3], ssl_keyfile=sys.argv[4])
"""


@pytest.fixture()
def network(tmp_path, request):
  """El parametro son los segundos entre latidos, si no son los reales."""
  heartbeat = getattr(request, "param", 15)
  certificate = Path(settings.collectors.certificate)
  with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
  with open(tmp_path / "server.log", "w") as log:
    server = subprocess.Popen(
      [sys.executable, "-c", SERVE, str(heartbeat), str(port), str(certificate),
       str(certificate.with_suffix(".key"))],
      cwd=BACKEND, stdout=log, stderr=log,
    )
  proxy = Network(port)
  proxy.api = f"https://127.0.0.1:{port}"

  def healthy() -> bool:
    assert server.poll() is None, (tmp_path / "server.log").read_text(errors="replace")
    try:
      return httpx.get(f"{proxy.api}/api/health", verify=False).is_success
    except httpx.TransportError:
      return False
  try:
    wait_for(healthy, 40, "servidor iniciado")
    yield proxy
  finally:
    proxy.close()
    server.kill()
    server.wait()
    print((tmp_path / "server.log").read_text(errors="replace")[-4000:])


def test_nothing_is_lost_when_the_network_goes_down(
  client, admin_headers, db_session, location_factory, device_factory, interface_factory,
  network, tmp_path,
):
  db_session.add(MonitoringConfig(
    enabled=True, ping_interval_seconds=1, ping_timeout_seconds=1, ping_count=1))
  db_session.add(AlertConfig(name="Global", is_default=True, offline_threshold=2))
  db_session.commit()
  location = location_factory(name="Planta").id
  device = device_factory(name="PLC", location_id=location).id
  measured = interface_factory(device, name="a", ip_address="127.0.0.1").id
  interface_factory(device, name="b", ip_address="198.51.100.1")  # fuera de --redes
  code = client.post(
    "/api/collectors", headers=admin_headers, json={"name": "Norte", "location_id": location},
  ).json()["enrollment_code"]

  folder = tmp_path / "colector"
  enroll = [BINARY, "alta", f"127.0.0.1:{network.port}", "--codigo", code,
            "--redes", "127.0.0.0/8", "--dir", str(folder)]
  result = subprocess.run(enroll, capture_output=True, timeout=30)
  assert result.returncode == 0, result.stdout
  assert subprocess.run(enroll, capture_output=True, timeout=30).returncode != 0  # ya usado

  def pending() -> list[Path]:
    return sorted((folder / "pendientes").glob("*.json"))

  def rows() -> list[DeviceStatusHistory]:
    db_session.rollback()
    return db_session.query(DeviceStatusHistory).order_by(DeviceStatusHistory.checked_at).all()

  log = open(tmp_path / "collector.log", "w")
  start = lambda: subprocess.Popen([BINARY, "run", "--dir", str(folder)], stdout=log, stderr=log)  # noqa: E731
  collector = start()
  try:
    wait_for(lambda: len(rows()) >= 3, 20, "primeras mediciones")

    # Primero lo enviado desaparece sin aviso, despues se cae la conexion
    network.frozen = True
    time.sleep(3)
    network.cut()
    before = len(rows())
    time.sleep(CUT_SECONDS / 2)
    collector.kill()  # corte de luz: arranca de nuevo, todavia sin red
    collector.wait()
    collector = start()
    time.sleep(CUT_SECONDS / 2)
    assert len(rows()) == before
    saved = [json.loads(p.read_text()) for p in pending()]
    assert len(saved) >= CUT_SECONDS * 0.8

    network.restore()
    last = datetime.fromtimestamp(saved[-1]["measured_at"] / 1000, timezone.utc).replace(tzinfo=None)
    # La espera entre reintentos llega a 90 s en un corte largo
    wait_for(lambda: rows()[-1].checked_at > last and len(pending()) <= 1, 120, "ponerse al dia")
  finally:
    collector.kill()
    collector.wait()
    log.close()
    print((tmp_path / "collector.log").read_text(encoding="utf-8", errors="replace")[-4000:])

  history = rows()
  stored = [round(h.checked_at.replace(tzinfo=timezone.utc).timestamp() * 1000) for h in history]
  assert {b["measured_at"] for b in saved} <= set(stored)
  assert len(stored) == len(set(stored))
  gaps = [b.checked_at - a.checked_at for a, b in zip(history, history[1:])]
  print(f"{len(history)} mediciones, {len(saved)} guardadas durante el corte, hueco maximo {max(gaps)}")
  assert max(gaps) < timedelta(seconds=5)  # el reinicio
  assert {(h.interface_id, h.status) for h in history} == {(measured, "online")}
  assert db_session.query(Alert).count() == 0
  assert db_session.query(Collector).one().denied_count == 1


def test_backup_takes_over_and_answers_pings(
  client, admin_headers, admin_user, db_session, location_factory, device_factory, interface_factory,
  subnet_factory, network, tmp_path,
):
  db_session.add(MonitoringConfig(
    enabled=True, ping_interval_seconds=1, ping_timeout_seconds=1, ping_count=1))
  db_session.commit()
  location = location_factory(name="Planta").id
  subnet = subnet_factory(name="Local", cidr="127.0.0.0/30", location_id=location).id
  device = device_factory(name="PLC", location_id=location).id
  measured = interface_factory(device, name="a", ip_address="127.0.0.1", subnet_id=subnet).id
  outside = interface_factory(device, name="b", ip_address="198.51.100.1").id
  running, ids = {}, {}

  def newest() -> tuple:
    db_session.rollback()
    row = db_session.query(DeviceStatusHistory).filter_by(interface_id=measured).order_by(
      DeviceStatusHistory.checked_at.desc()).first()
    return row and row.collector_id

  def post(url: str, body: dict | None = None) -> httpx.Response:
    return httpx.post(network.api + url, headers=admin_headers, verify=False, timeout=30, json=body)
  try:
    for name, coverage in (("principal", "location"), ("respaldo", "location_backup")):
      created = client.post("/api/collectors", headers=admin_headers, json={
        "name": name, "location_id": location, "coverage": coverage}).json()
      ids[name], folder = created["id"], str(tmp_path / name)
      subprocess.run(
        [BINARY, "alta", f"127.0.0.1:{network.port}", "--codigo", created["enrollment_code"],
         "--redes", "127.0.0.0/8", "--dir", folder], check=True, capture_output=True, timeout=30)
      running[name] = subprocess.Popen(
        [BINARY, "run", "--dir", folder], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
      wait_for(lambda: newest() == ids["principal"], 40, f"mide el principal ({name})")

    # Pausado, toma su lugar el respaldo; al reanudarlo vuelve
    for paused, expected in ((True, "respaldo"), (False, "principal")):
      response = client.put(
        f"/api/collectors/{ids['principal']}/pause", headers=admin_headers, json={"paused": paused})
      assert response.status_code == 200, response.text
      wait_for(lambda: newest() == ids[expected], 40, f"pausa {paused}: mide el {expected}")

    # A pedido, con los dos conectados: contesta el principal
    result = post(f"/api/monitoring/ping/{measured}")
    assert result.status_code == 200 and result.json()["online"], result.text
    response = post(f"/api/monitoring/ping/{outside}")
    assert response.status_code == 409 and "redes permitidas" in response.json()["detail"]

    with socket.create_server(("127.0.0.1", 0)) as listener, socket.socket() as unused:
      unused.bind(("127.0.0.1", 0))  # sin listen: rechaza
      opened, closed = listener.getsockname()[1], unused.getsockname()[1]
      scan = post(f"/api/devices/{device}/ports", {"interface_id": measured, "ports": [opened, closed]})
    assert scan.status_code == 200, scan.text
    assert {r["port"]: r["state"] for r in scan.json()["results"]} == {
      opened: "open", closed: "closed"}
    response = post(f"/api/devices/{device}/ports", {"interface_id": outside, "ports": [80]})
    assert response.status_code == 409 and "redes permitidas" in response.json()["detail"]

    log = (tmp_path / "principal" / "collector.log").read_text(encoding="utf-8")
    for text in ("ping a 127.0.0.1", "escaneo de puertos TCP de 127.0.0.1", f"abiertos {opened}",
                 "Monitoreo cada 1 s de: 127.0.0.1\n", f"de {admin_user.username}:"):
      assert text in log, log
    [listed] = [c for c in client.get("/api/collectors", headers=admin_headers).json()
                if c["name"] == "principal"]
    assert listed["hostname"] == socket.gethostname()[:15].upper() or os.name != "nt"
    assert listed["os"] and "127.0.0.1" in listed["ip_addresses"]

    running["principal"].kill()
    running["principal"].wait()
    time.sleep(1)
    # Para no esperar los 90 s reales sin senales
    db_session.rollback()
    db_session.get(Collector, ids["principal"]).last_seen_at = datetime.utcnow() - timedelta(minutes=5)
    db_session.commit()
    wait_for(lambda: newest() == ids["respaldo"], 40, "mide el respaldo")
    scan = post(f"/api/network/{subnet}/scan").json()
    assert (scan["scanned_ips"], scan["results"][0]["online"]) == (2, True)

    # Eliminado deja de medir, no como en un corte de red
    memory = tmp_path / "respaldo" / "memoria.json"
    assert json.loads(memory.read_text())["config"]["targets"]
    assert httpx.delete(
      network.api + f"/api/collectors/{ids['respaldo']}", headers=admin_headers, verify=False,
    ).status_code == 204
    wait_for(lambda: json.loads(memory.read_text())["config"]["targets"] == [], 10, "deja de medir")
  finally:
    for process in running.values():
      process.kill()
      process.wait()


@pytest.mark.parametrize("network", [2], indirect=True)
def test_three_collectors_in_a_chain(
  client, admin_headers, db_session, location_factory, device_factory, interface_factory, network,
  tmp_path,
):
  """C sale por B, B por A, y solo A conoce una direccion que llega al servidor.
  A y B no son un tunel: interpretan y repiten cada mensaje."""
  db_session.add(MonitoringConfig(
    enabled=True, ping_interval_seconds=1, ping_timeout_seconds=1, ping_count=1))
  db_session.commit()
  ids, running, measured, address = {}, {}, {}, {}

  def run(*args) -> subprocess.CompletedProcess:
    return subprocess.run([BINARY, *args], capture_output=True, timeout=60)

  def start(name: str) -> None:
    running[name] = subprocess.Popen(
      [BINARY, "run", "--dir", str(tmp_path / name)],
      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

  def newest(name: str) -> datetime:
    db_session.rollback()
    row = db_session.query(DeviceStatusHistory).filter_by(
      collector_id=ids[name], interface_id=measured[name], status="online",
    ).order_by(DeviceStatusHistory.checked_at.desc()).first()
    return row.checked_at if row else datetime.min

  try:
    for name, relay in (("A", None), ("B", "A"), ("C", "B")):
      location = location_factory(name=f"Planta {name}").id
      device = device_factory(name=f"PLC {name}", location_id=location).id
      measured[name] = interface_factory(device, name="a", ip_address="127.0.0.1").id
      created = client.post("/api/collectors", headers=admin_headers, json={
        "name": name, "location_id": location, "relay_ids": [ids[relay]] if relay else []}).json()
      ids[name], folder = created["id"], str(tmp_path / name)
      # 198.51.100.1 no existe: el destino lo pone el relay, no el que se conecta
      server = "198.51.100.1:1" if relay else f"127.0.0.1:{network.port}"
      enroll = ["alta", server, "--codigo", created["enrollment_code"], "--redes", "127.0.0.0/8"]
      if relay:
        [reference] = [r["reference"] for r in created["relays"]]
        assert reference.endswith(f"@{address[relay]}")
        enroll += ["--via", reference]
      # La autorizacion llega al relay en el proximo latido
      deadline = time.monotonic() + 40
      while (result := run(*enroll, "--dir", folder)).returncode != 0:
        assert "no lo tiene autorizado" in result.stdout.decode(), result.stdout.decode()
        assert time.monotonic() < deadline
        time.sleep(1)
      with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        address[name] = f"127.0.0.1:{probe.getsockname()[1]}"
      if name != "C":
        assert f"@{address[name]}" in run("relay", address[name], "--dir", folder).stdout.decode()
      start(name)
      wait_for(lambda: newest(name) > datetime.min, 40, f"mide {name}")

    # A pedido, ida y vuelta por toda la cadena
    result = httpx.post(
      f"{network.api}/api/monitoring/ping/{measured['C']}", headers=admin_headers, verify=False,
      timeout=30)
    assert result.status_code == 200 and result.json()["online"], result.text
    listed = {c["name"]: c for c in client.get("/api/collectors", headers=admin_headers).json()}
    assert listed["A"]["relay_address"] == address["A"]
    assert [listed[n]["relays"][0]["in_use"] for n in ("B", "C")] == [True, True]

    # Los intermedios dejan constancia de lo que se le pidio a otro
    for name in ("A", "B"):
      log = (tmp_path / name / "collector.log").read_text(encoding="utf-8")
      assert "pedido de" in log and "ping a 127.0.0.1" in log, log

    # Cae el primero: los otros siguen midiendo y al volver no falta nada
    running["A"].kill()
    running["A"].wait()
    time.sleep(4)
    cut = newest("C")
    start("A")
    wait_for(lambda: newest("C") > cut + timedelta(seconds=5), 60, "vuelve C")
    times = [row.checked_at for row in db_session.query(DeviceStatusHistory).filter_by(
      collector_id=ids["C"]).order_by(DeviceStatusHistory.checked_at)]
    assert max(b - a for a, b in zip(times, times[1:])) < timedelta(seconds=4)

    # Quitar la autorizacion en la web lo deja afuera
    body = {"name": "C", "location_id": listed["C"]["location_id"], "relay_ids": []}
    assert client.put(
      f"/api/collectors/{ids['C']}", headers=admin_headers, json=body).status_code == 200
    time.sleep(1)
    wait_for(lambda: datetime.utcnow() - newest("C") > timedelta(seconds=6), 45, "se corta C")
    assert datetime.utcnow() - newest("B") < timedelta(seconds=6)
  finally:
    for name, process in running.items():
      process.kill()
      process.wait()
      print(name, (tmp_path / name / "collector.log").read_text(encoding="utf-8")[-3000:])
