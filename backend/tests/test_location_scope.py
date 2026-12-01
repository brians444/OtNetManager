"""Usuarios restringidos a una ubicacion en notas, historial, alertas,
monitoreo, busqueda global y dashboard: ven lo de su ubicacion y lo que no
tiene ubicacion, nunca lo de otras."""
from types import SimpleNamespace

import pytest

from tests.conftest import restrict_to_locations


@pytest.fixture()
def scope(
  regular_operator, db_session, regular_user, location_factory, sector_factory, instalacion_factory,
  subnet_factory, device_factory, interface_factory, switch_factory,
  alert_factory, status_factory,
):
  """Dos plantas: el usuario regular solo ve 'Mia'. Hay un equipo en cada
  una y otro sin ubicacion (visible para todos)."""
  from app.models.audit_log import AuditLog
  from app.models.device_note import DeviceNote

  mine_loc = location_factory(name="Mia")
  other_loc = location_factory(name="Otra")
  restrict_to_locations(db_session, regular_user, [mine_loc.id])

  net = {}
  for key, loc, cidr in (("mine", mine_loc, "10.1.0.0/24"), ("other", other_loc, "10.2.0.0/24")):
    net[key] = SimpleNamespace(
      subnet=subnet_factory(name=f"Red-{loc.name}", cidr=cidr, location_id=loc.id),
      sector=sector_factory(name=f"Sector-{loc.name}", location_id=loc.id),
      switch=switch_factory(name=f"SW-{loc.name}", ip_address=cidr.replace("0/24", "254"), location_id=loc.id),
    )
    net[key].inst = instalacion_factory(name=f"Tablero-{loc.name}", locacion_id=net[key].sector.id)

  devices, ifaces, alerts = {}, {}, {}
  for key, loc_id, ip in (
    ("mine", mine_loc.id, "10.1.0.10"), ("other", other_loc.id, "10.2.0.10"), ("shared", None, "10.9.0.10"),
  ):
    devices[key] = device_factory(name=f"PLC-{key}", location_id=loc_id)
    ifaces[key] = interface_factory(devices[key].id, ip_address=ip)
    alerts[key] = alert_factory(ifaces[key].id, title=f"Caido {key}")
    status_factory(ifaces[key].id, status="offline" if key == "other" else "online")

  notes = {}
  for key in ("mine", "other"):
    note = DeviceNote(device_id=devices[key].id, user_id=regular_user.id, username=regular_user.username, content=key)
    db_session.add(note)
    db_session.add(AuditLog(
      action="UPDATE", resource_type="device", resource_id=devices[key].id,
      resource_name=devices[key].name, username="admin_test",
    ))
    db_session.commit()
    notes[key] = note
  return SimpleNamespace(
    mine_loc=mine_loc, other_loc=other_loc, net=net,
    devices=devices, ifaces=ifaces, alerts=alerts, notes=notes,
  )


# ========== NOTAS E HISTORIAL ==========

def test_notes_of_other_location_are_forbidden(client, regular_headers, scope):
  mine, other = scope.devices["mine"].id, scope.devices["other"].id
  assert client.get(f"/api/devices/{mine}/notes", headers=regular_headers).status_code == 200
  assert client.get(f"/api/devices/{other}/notes", headers=regular_headers).status_code == 403
  assert client.post(
    f"/api/devices/{other}/notes", headers=regular_headers, json={"content": "x"}
  ).status_code == 403

  # Aunque la nota sea suya: si el equipo ya no esta en su ubicacion, no la toca
  other_note = scope.notes["other"].id
  assert client.put(
    f"/api/device-notes/{other_note}", headers=regular_headers, json={"content": "y"}
  ).status_code == 403
  assert client.delete(f"/api/device-notes/{other_note}", headers=regular_headers).status_code == 403
  assert client.put(
    f"/api/device-notes/{scope.notes['mine'].id}", headers=regular_headers, json={"content": "ok"}
  ).status_code == 200


def test_history_of_other_location_is_forbidden(client, regular_headers, admin_headers, scope):
  other = scope.devices["other"].id
  assert client.get(f"/api/devices/{scope.devices['mine'].id}/history", headers=regular_headers).status_code == 200
  assert client.get(f"/api/devices/{other}/history", headers=regular_headers).status_code == 403
  assert client.get(f"/api/devices/{other}/history", headers=admin_headers).status_code == 200


# ========== ALERTAS ==========

def test_alert_list_is_scoped(client, regular_headers, admin_headers, scope):
  titles = {a["title"] for a in client.get("/api/alerts", headers=regular_headers).json()}
  assert titles == {"Caido mine", "Caido shared"}
  assert len(client.get("/api/alerts", headers=admin_headers).json()) == 3


def test_alert_actions_on_other_location_are_forbidden(client, regular_headers, scope):
  other = scope.alerts["other"].id
  assert client.get(f"/api/alerts/{other}", headers=regular_headers).status_code == 403
  assert client.post(f"/api/alerts/{other}/acknowledge", headers=regular_headers).status_code == 403
  assert client.post(f"/api/alerts/{other}/resolve", headers=regular_headers).status_code == 403
  mine = scope.alerts["mine"].id
  assert client.post(f"/api/alerts/{mine}/acknowledge", headers=regular_headers).status_code == 200


def test_alert_configs_hide_other_location_interfaces(client, db_session, regular_headers, scope):
  from app.models.monitoring import AlertConfig

  db_session.add_all([
    AlertConfig(name="Global", interface_id=None),
    AlertConfig(name="Mia", interface_id=scope.ifaces["mine"].id),
    AlertConfig(name="Otra", interface_id=scope.ifaces["other"].id),
  ])
  db_session.commit()
  names = {c["name"] for c in client.get("/api/alerts/configs", headers=regular_headers).json()}
  assert names == {"Global", "Mia"}


# ========== MONITOREO ==========

def test_monitoring_status_is_scoped(client, regular_headers, scope):
  body = client.get("/api/monitoring/status", headers=regular_headers).json()
  assert {i["device_name"] for i in body["interfaces"]} == {"PLC-mine", "PLC-shared"}
  assert (body["total_interfaces"], body["online"], body["offline"]) == (2, 2, 0)


def test_monitoring_interface_actions_on_other_location_are_forbidden(
  client, regular_headers, scope, monkeypatch
):
  import app.api.monitoring as monitoring_module

  monkeypatch.setattr(monitoring_module, "ping_host", lambda *a, **k: (True, 1.0))
  other = scope.ifaces["other"].id
  assert client.get(f"/api/monitoring/history/{other}", headers=regular_headers).status_code == 403
  assert client.post(f"/api/monitoring/ping/{other}", headers=regular_headers).status_code == 403
  mine = scope.ifaces["mine"].id
  assert client.post(f"/api/monitoring/ping/{mine}", headers=regular_headers).status_code == 200


# ========== BUSQUEDA GLOBAL ==========

@pytest.mark.parametrize("term,kind", [
  ("PLC-", "device"),
  ("10.", "interface"),
  ("Red-", "subnet"),
  ("Sector-", "sector"),
  ("Tablero-", "instalacion"),
  ("SW-", "switch"),
])
def test_search_hides_other_location(client, regular_headers, admin_headers, scope, term, kind):
  def found(headers):
    results = client.get(f"/api/search?q={term}", headers=headers).json()["results"]
    return {r["title"] for r in results if r["type"] == kind}

  restricted, everything = found(regular_headers), found(admin_headers)
  assert not any("other" in t or "Otra" in t for t in restricted), restricted
  assert any("other" in t or "Otra" in t for t in everything)
  assert restricted  # lo propio sigue apareciendo


def test_search_locations_only_allowed(client, regular_headers, scope):
  results = client.get("/api/search?q=a", headers=regular_headers).json()["results"]
  assert {r["title"] for r in results if r["type"] == "location"} == {"Mia"}


# ========== DASHBOARD ==========

def test_dashboard_stats_are_scoped(client, regular_headers, admin_headers, scope):
  stats = client.get("/api/dashboard/stats", headers=regular_headers).json()
  assert stats["total_devices"] == 2  # mine + shared
  assert stats["total_subnets"] == 1
  assert stats["total_locations"] == 1
  assert stats["total_switches"] == 1
  assert (stats["devices_online"], stats["devices_offline"], stats["devices_unknown"]) == (2, 0, 0)
  assert stats["active_alerts"] == 2

  full = client.get("/api/dashboard/stats", headers=admin_headers).json()
  assert (full["total_devices"], full["devices_offline"], full["active_alerts"]) == (3, 1, 3)


def test_dashboard_breakdowns_are_scoped(client, db_session, regular_headers, asset_type_factory, scope):
  plc = asset_type_factory("PLC")
  for device in scope.devices.values():
    device.asset_type = plc.id
  db_session.commit()

  by_location = client.get("/api/dashboard/devices-by-location", headers=regular_headers).json()
  assert [(r["location_name"], r["count"]) for r in by_location] == [("Mia", 1)]

  by_type = client.get("/api/dashboard/devices-by-type", headers=regular_headers).json()
  assert [(r["type_name"], r["count"]) for r in by_type] == [("PLC", 2)]

  usage = client.get("/api/dashboard/subnet-usage", headers=regular_headers).json()
  assert [u["subnet_name"] for u in usage] == ["Red-Mia"]


def test_dashboard_device_type_keeps_empty_types(client, regular_headers, asset_type_factory, scope):
  asset_type_factory("HMI")
  by_type = client.get("/api/dashboard/devices-by-type", headers=regular_headers).json()
  assert {r["type_name"]: r["count"] for r in by_type} == {"HMI": 0}


def test_dashboard_status_alerts_and_availability_are_scoped(client, regular_headers, scope):
  statuses = client.get("/api/dashboard/device-status", headers=regular_headers).json()
  assert {s["device_name"] for s in statuses} == {"PLC-mine", "PLC-shared"}

  summary = client.get("/api/dashboard/alerts-summary", headers=regular_headers).json()
  assert {a["device_name"] for a in summary} == {"PLC-mine", "PLC-shared"}

  today = client.get("/api/dashboard/availability-history?days=1", headers=regular_headers).json()[0]
  assert (today["total_checks"], today["online_checks"]) == (2, 2)


def test_dashboard_recent_activity_is_scoped(client, db_session, regular_user, regular_headers, admin_headers, scope):
  from app.models.audit_log import AuditLog

  db_session.add_all([
    AuditLog(action="LOGIN", resource_type="user", resource_name="propio", user_id=regular_user.id),
    AuditLog(action="UPDATE", resource_type="location", resource_name="ajeno"),
  ])
  db_session.commit()

  names = {a["resource_name"] for a in client.get("/api/dashboard/recent-activity", headers=regular_headers).json()}
  assert names == {"PLC-mine", "propio"}
  everything = client.get("/api/dashboard/recent-activity", headers=admin_headers).json()
  assert len(everything) == 4


def test_unrestricted_regular_user_sees_everything(client, db_session, regular_user, regular_headers, scope):
  """Sin ubicaciones asignadas no hay restriccion (mismo criterio que devices)."""
  from app.models.permissions import user_locations

  db_session.execute(user_locations.delete().where(user_locations.c.user_id == regular_user.id))
  db_session.commit()
  assert len(client.get("/api/alerts", headers=regular_headers).json()) == 3
  assert client.get("/api/dashboard/stats", headers=regular_headers).json()["total_devices"] == 3
