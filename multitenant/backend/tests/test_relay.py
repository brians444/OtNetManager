"""Colectores que salen a traves de otro: autorizacion, estado y alertas."""
import json
from datetime import datetime, timedelta

import pytest

from app.core import collectors
from app.core.alerting import update_collector_alerts
from app.core.provisioning import create_tenant
from app.core.tenancy import context, set_context
from app.models.collector import Collector, CollectorRoute
from app.models.monitoring import Alert
from tests.conftest import TENANT
from tests.test_collectors import FakeCollector, plant  # noqa: F401
from tests.test_coverage import LONG_AGO, add, seen  # noqa: F401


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
    {"id": relay, "name": "Norte", "address": None, "in_use": False}]
  api("Ajeno")

  pending = db_session.get(Collector, created["id"]).enroll_hash
  assert config_of(relay) == {"clients": [], "codes": [{"name": "Sur", "hash": pending}]}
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
  connect(relay, relay="10.0.0.9:8007")
  fake = connect(created, via=relay["id"])

  def listed():
    return {c["name"]: c for c in client.get("/api/collectors", headers=admin_headers).json()}
  assert listed()["Norte"]["relay_address"] == "10.0.0.9:8007"
  assert {r["name"]: (r["address"], r["in_use"]) for r in listed()["Sur"]["relays"]} == {
    "Norte": ("10.0.0.9:8007", True), "Este": (None, False)}
  with client.websocket_connect("/collector/ws") as ws:  # ahora directo
    fake.auth(ws)
    ws.receive_json()
  assert not any(r["in_use"] for r in listed()["Sur"]["relays"])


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
