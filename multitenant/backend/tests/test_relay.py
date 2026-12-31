"""Colectores que salen a traves de otro: autorizacion, estado y alertas."""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from starlette.websockets import WebSocketDisconnect

from app.core import collectors
from app.core.alerting import update_collector_alerts
from app.core.provisioning import create_tenant
from app.core.tenancy import context, set_context
from app.models.collector import Collector, CollectorRoute
from app.models.monitoring import Alert
from tests.conftest import TENANT
from tests.test_collectors import INFO, FakeCollector, close_code, plant  # noqa: F401
from tests.test_coverage import LONG_AGO, add, pause, seen  # noqa: F401


def config_of(collector_id: int) -> dict:
  return json.loads(
    collectors.heartbeat_and_config(collectors.Identity(TENANT, collector_id, "")))["relay"]


def enrolled(client, created: dict) -> int:
  FakeCollector(client).enroll(created["enrollment_code"])
  return created["id"]


@pytest.fixture()
def api(client, admin_headers, plant):  # noqa: F811
  def _send(name, relay_ids=(), collector_id=None):
    url = "/api/collectors" + (f"/{collector_id}" if collector_id else "")
    return client.request("PUT" if collector_id else "POST", url, headers=admin_headers, json={
      "name": name, "location_id": plant["location"], "relay_ids": list(relay_ids)})
  return _send


def test_relay_receives_who_may_go_through_it(client, api, db_session):
  relay = enrolled(client, api("Norte").json())
  created = api("Sur", [relay]).json()
  assert created["relays"] == [
    {"id": relay, "name": "Norte", "reference": None, "in_use": False}]
  api("Ajeno")

  code_hash = db_session.get(Collector, created["id"]).enroll_hash
  for_relay = hashlib.sha256(
    b"ipcontroller-collector-relay-code-v1\0" + bytes.fromhex(code_hash)).hexdigest()
  assert config_of(relay) == {"clients": [], "codes": [{"name": "Sur", "hash": for_relay}]}
  fake = FakeCollector(client)
  fake.enroll(created["enrollment_code"])
  assert config_of(relay) == {"codes": [], "clients": [{
    "id": created["id"], "name": "Sur", "public_key": fake.key.public_key().public_bytes_raw().hex()}]}

  assert api("Sur", [], created["id"]).json()["relays"] == []
  assert config_of(relay) == {"clients": [], "codes": []}


def test_authorization_expires_with_the_code(client, api, db_session):
  relay = enrolled(client, api("Norte").json())
  waiting = api("Sur", [relay]).json()["id"]
  assert len(config_of(relay)["codes"]) == 1
  db_session.get(Collector, waiting).enroll_expires_at = datetime.utcnow() - timedelta(seconds=1)
  db_session.commit()
  assert config_of(relay)["codes"] == []


def test_no_cycles_nor_long_chains(api):
  ids = [api("C0").json()["id"]]
  for n in range(1, 4):
    ids.append(api(f"C{n}", [ids[-1]]).json()["id"])
  too_long = api("C4", [ids[-1]])
  assert too_long.status_code == 400 and "hasta 4" in too_long.json()["detail"]
  # Tampoco alargando la cadena por el otro extremo
  first = api("Antes").json()["id"]
  assert api("C0", [first], ids[0]).status_code == 400
  cycle = api("C0", [ids[2]], ids[0])
  assert cycle.status_code == 400 and "círculo" in cycle.json()["detail"]
  assert api("C0", [ids[0]], ids[0]).status_code == 400
  # Con dos salidas posibles
  assert api("C4", [ids[0], first]).status_code == 201


def test_relay_of_other_tenant_does_not_exist(api, db_session):
  with context(db_session):
    other = create_tenant(db_session, "Otra").id
    set_context(db_session, tenant_id=other)
    foreign = Collector(name="Ajeno")
    db_session.add(foreign)
    db_session.commit()
    foreign_id = foreign.id
  response = api("Norte", [foreign_id])
  assert response.status_code == 400 and "no existe" in response.json()["detail"]


def test_reports_where_it_listens_and_the_route_in_use(client, api, admin_headers):
  relay, unused = api("Norte").json(), api("Este").json()
  created = api("Sur", [relay["id"], unused["id"]]).json()

  def connect(code_of, **info):
    fake = FakeCollector(client)
    fake.enroll(code_of["enrollment_code"])
    with client.websocket_connect("/collector/ws") as ws:
      fake.auth(ws, **info)
      assert ws.receive_json()["type"] == "welcome"
    return fake
  key = connect(relay, relay="10.0.0.9:8007").key.public_key().public_bytes(
    Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
  fake = connect(created, via=relay["id"])

  def listed():
    return {c["name"]: c for c in client.get("/api/collectors", headers=admin_headers).json()}
  assert listed()["Norte"]["relay_address"] == "10.0.0.9:8007"
  assert {r["name"]: (r["reference"], r["in_use"]) for r in listed()["Sur"]["relays"]} == {
    "Norte": (f"{hashlib.sha256(key).hexdigest()[:32]}@10.0.0.9:8007", True), "Este": (None, False)}
  with client.websocket_connect("/collector/ws") as ws:  # ahora directo
    fake.auth(ws)
    ws.receive_json()
  assert not any(r["in_use"] for r in listed()["Sur"]["relays"])


# ========== MENSAJES FIRMADOS (0.6) ==========

class SigningCollector(FakeCollector):
  """Como el colector desde la 0.6."""

  def enroll(self, code: str, relay_key=None) -> dict:
    raw = base64.b32decode(code.replace("-", ""))
    self.tenant_id = int.from_bytes(raw[:4], "big")
    code_hash = hashlib.sha256(raw[4:14]).digest()
    with self.client.websocket_connect("/collector/ws") as ws:
      nonce = bytes.fromhex(ws.receive_json()["nonce"])
      public = self.key.public_key().public_bytes_raw()
      proof = hmac.digest(
        code_hash, b"ipcontroller-collector-code-v1\0" + self.fingerprint + nonce + public, "sha256")
      signer = self.key
      if relay_key is not None:  # el relay la cambia por la suya, con todo lo que vio pasar
        signer, public = relay_key, relay_key.public_key().public_bytes_raw()
      signed = b"ipcontroller-collector-enroll-v2\0" + self.fingerprint + nonce + proof
      ws.send_json({
        "type": "enroll", "tenant_id": self.tenant_id, "proof": proof.hex(),
        "public_key": public.hex(), "signature": signer.sign(signed).hex(), **INFO})
      answer = ws.receive_json()
    self.collector_id = answer["collector_id"]
    return answer

  def sign(self, body: dict, seq: int) -> dict:
    text = json.dumps(body)
    signed = (b"ipcontroller-collector-signed-v1\0" + self.fingerprint + self.nonce
              + seq.to_bytes(8, "big") + text.encode())
    return {"type": "signed", "seq": seq, "body": text, "signature": self.key.sign(signed).hex()}

  def auth(self, ws, **override) -> None:
    self.nonce = bytes.fromhex(ws.receive_json()["nonce"])
    ws.send_json(self.sign({
      "type": "auth", "tenant_id": self.tenant_id, "collector_id": self.collector_id,
      **INFO, **override}, 1))


@pytest.fixture()
def signing(client, api):
  collector = SigningCollector(client)
  collector.enroll(api("Sur").json()["enrollment_code"])
  return collector


RESULTS = {"type": "results", "batch": "b", "measured_at": 1, "results": []}


def test_signed_messages_are_accepted_once_and_in_order(client, signing):
  with client.websocket_connect("/collector/ws") as ws:
    signing.auth(ws)
    assert [ws.receive_json()["type"] for _ in range(2)] == ["welcome", "config"]
    ws.send_json(signing.sign(RESULTS, 2))
    assert ws.receive_json() == {"type": "ack", "batch": "b"}
    ws.send_json(signing.sign(RESULTS, 2))  # repetido
    assert close_code(ws) == 4000


@pytest.mark.parametrize("tamper", [
  lambda signed: {**signed, "body": signed["body"].replace('"b"', '"c"')},
  lambda signed: {**signed, "seq": 3},
  lambda signed: json.loads(signed["body"]),  # sin la firma
  lambda signed: {"type": "alive"},
])
def test_a_relay_cannot_alter_messages(client, signing, tamper):
  with client.websocket_connect("/collector/ws") as ws:
    signing.auth(ws)
    ws.receive_json(), ws.receive_json()
    ws.send_json(tamper(signing.sign(RESULTS, 2)))
    assert close_code(ws) == 4000


def test_a_relay_cannot_enter_as_the_collector(client, signing):
  """Con lo que vio en otra conexion, ni pasando al protocolo sin firmas."""
  with client.websocket_connect("/collector/ws") as ws:
    signing.auth(ws)
  old = signing.sign(
    {"type": "auth", "tenant_id": TENANT, "collector_id": signing.collector_id, **INFO}, 1)
  with client.websocket_connect("/collector/ws") as ws:
    ws.receive_json()
    ws.send_json(old)
    assert close_code(ws) == 4001
  with client.websocket_connect("/collector/ws") as ws:
    ws.receive_json()
    ws.send_json({**json.loads(old["body"]), "signature": old["signature"]})
    assert close_code(ws) == 4001


def test_a_relay_cannot_enroll_its_own_key(client, api, db_session):
  created = api("Sur").json()
  with pytest.raises(WebSocketDisconnect) as exc:
    SigningCollector(client).enroll(created["enrollment_code"], Ed25519PrivateKey.generate())
  assert exc.value.code == 4001
  assert db_session.get(Collector, created["id"]).public_key is None
  collector = SigningCollector(client)
  assert collector.enroll(created["enrollment_code"])["name"] == "Sur"
  with pytest.raises(WebSocketDisconnect):  # ya usado
    SigningCollector(client).enroll(created["enrollment_code"])


# ========== CAIDA DEL RELAY ==========

@pytest.fixture()
def chain(db_session, add):  # noqa: F811
  """c sale por b, y b por a."""
  a, b, c = add("a"), add("b", "location_backup"), add("c", "location_backup")
  for collector, relay in ((b, a), (c, b)):
    db_session.add(CollectorRoute(collector_id=collector.id, relay_id=relay.id, in_use=True))
  db_session.commit()
  return a, b, c


def alerts(db_session):
  update_collector_alerts(db_session)
  db_session.commit()
  return {
    alert.title.split(": ")[1] for alert in db_session.query(Alert).filter(Alert.status == "active")}


def test_only_the_relay_is_blamed(client, admin_headers, db_session, chain):
  a, b, c = chain
  # Los de atras dejaron de verse unos segundos antes que el relay
  for collector, ago in ((a, 80), (b, 92), (c, 95)):
    seen(db_session, collector, timedelta(seconds=ago))
  assert alerts(db_session) == set()
  seen(db_session, a, LONG_AGO)
  assert alerts(db_session) == {"a"}
  alert = db_session.query(Alert).one()
  assert alert.severity == "critical" and "also offline: b, c." in alert.message
  status = {
    x["name"]: x["status"] for x in client.get("/api/collectors", headers=admin_headers).json()}
  assert status == {"a": "disconnected", "b": "no_route", "c": "no_route"}

  # Vuelve el relay: los de atras tienen un rato para reconectarse
  seen(db_session, a, timedelta(0))
  assert alerts(db_session) == set()
  seen(db_session, b, timedelta(0))
  assert alerts(db_session) == set()
  alert.resolved_at = datetime.utcnow() - LONG_AGO
  db_session.commit()
  assert alerts(db_session) == {"c"}


def test_a_collector_that_fails_alone_has_its_own_alert(db_session, chain):
  seen(db_session, chain[1], LONG_AGO)
  seen(db_session, chain[2], LONG_AGO)
  assert alerts(db_session) == {"b"}
  assert "also offline: c." in db_session.query(Alert).one().message


# ========== RELAY PAUSADO ==========

def test_paused_relay_lets_nobody_through(client, api, admin_headers):
  relay = enrolled(client, api("Norte").json())
  enrolled(client, api("Sur", [relay]).json())
  api("Nuevo", [relay])
  assert [len(x) for x in config_of(relay).values()] == [1, 1]
  assert pause(client, admin_headers, relay, relay_paused=True)["paused"] is False
  assert config_of(relay) == {"clients": [], "codes": []}
  pause(client, admin_headers, relay, relay_paused=False)
  assert [len(x) for x in config_of(relay).values()] == [1, 1]


def test_no_alerts_for_those_behind_a_paused_relay(client, admin_headers, db_session, chain):
  a, b, c = chain
  pause(client, admin_headers, a.id, relay_paused=True)
  for collector in (b, c):
    seen(db_session, collector, LONG_AGO)
  assert alerts(db_session) == set()
  status = {
    x["name"]: x["status"] for x in client.get("/api/collectors", headers=admin_headers).json()}
  assert status == {"a": "connected", "b": "no_route", "c": "no_route"}
  # Al reanudarlo tienen un rato para reconectarse
  pause(client, admin_headers, a.id, relay_paused=False)
  assert alerts(db_session) == set()
  a.relay_resumed_at = datetime.utcnow() - LONG_AGO
  db_session.commit()
  assert alerts(db_session) == {"b"}


def test_paused_collector_that_cuts_others_off_has_an_alert(
  client, admin_headers, db_session, chain
):
  a, b, c = chain
  pause(client, admin_headers, a.id, paused=True)
  for collector in chain:
    seen(db_session, collector, LONG_AGO)
  assert alerts(db_session) == {"a"}
  pause(client, admin_headers, b.id, paused=True)
  pause(client, admin_headers, c.id, paused=True)
  assert alerts(db_session) == set()
