from datetime import datetime, timedelta

import pytest

from tests.conftest import NO_AUTH_STATUSES


# ========== DASHBOARD ==========

def test_dashboard_stats(
  client, admin_headers, location_factory, subnet_factory, device_factory,
  interface_factory, status_factory, alert_factory, switch_factory, vlan_factory
):
  loc = location_factory(name="FDP")
  subnet_factory(name="S1", cidr="10.0.0.0/24")
  device = device_factory(name="PLC", location_id=loc.id)
  up = interface_factory(device.id, name="eth0", ip_address="10.0.0.1")
  down = interface_factory(device.id, name="eth1", ip_address="10.0.0.2")
  interface_factory(device.id, name="eth2", ip_address="10.0.0.3")  # sin historial
  status_factory(up.id, "online")
  status_factory(down.id, "offline")
  alert_factory(down.id, status="active")
  alert_factory(down.id, status="resolved")
  switch_factory("SW1")
  vlan_factory(10, "OT")

  stats = client.get("/api/dashboard/stats", headers=admin_headers).json()
  assert stats["total_devices"] == 1
  assert stats["total_subnets"] == 1
  assert stats["total_locations"] == 1
  assert stats["total_switches"] == 1
  assert stats["total_vlans"] == 1
  assert stats["total_users"] == 1  # admin del fixture
  assert (stats["devices_online"], stats["devices_offline"], stats["devices_unknown"]) == (1, 1, 1)
  assert stats["active_alerts"] == 1


def test_dashboard_devices_by_location_and_type(
  client, admin_headers, location_factory, asset_type_factory, device_factory
):
  fdp = location_factory(name="FDP")
  location_factory(name="Vacia")
  plc = asset_type_factory("PLC")
  device_factory(name="D1", location_id=fdp.id, asset_type=plc.id)
  device_factory(name="D2", location_id=fdp.id, asset_type=plc.id)

  by_loc = client.get("/api/dashboard/devices-by-location", headers=admin_headers).json()
  assert {r["location_name"]: r["count"] for r in by_loc} == {"FDP": 2, "Vacia": 0}

  by_type = client.get("/api/dashboard/devices-by-type", headers=admin_headers).json()
  assert {r["type_name"]: r["count"] for r in by_type} == {"PLC": 2}


def test_dashboard_subnet_usage_counts_live_devices(
  client, admin_headers, subnet_factory, device_factory, interface_factory
):
  subnet = subnet_factory(name="S1", cidr="10.0.0.0/24", max_devices=4)
  for i in range(2):
    device = device_factory(name=f"D{i}")
    interface_factory(device.id, ip_address=f"10.0.0.{10 + i}", subnet_id=subnet.id)

  usage = client.get("/api/dashboard/subnet-usage", headers=admin_headers).json()
  assert usage[0]["current_devices"] == 2
  assert usage[0]["usage_percentage"] == 50.0


def test_dashboard_device_status_and_alert_summary(
  client, admin_headers, device_factory, interface_factory, status_factory, alert_factory
):
  device = device_factory(name="PLC")
  iface = interface_factory(device.id, name="eth0", ip_address="10.0.0.1")
  status_factory(iface.id, "online", latency_ms=2.5)
  alert_factory(iface.id, title="Caida", severity="critical")

  statuses = client.get("/api/dashboard/device-status", headers=admin_headers).json()
  assert statuses[0]["status"] == "online"
  assert statuses[0]["latency_ms"] == 2.5

  alerts = client.get("/api/dashboard/alerts-summary", headers=admin_headers).json()
  assert alerts[0]["title"] == "Caida"
  assert alerts[0]["device_name"] == "PLC"


def test_dashboard_availability_history(
  client, admin_headers, device_factory, interface_factory, status_factory
):
  device = device_factory(name="PLC")
  iface = interface_factory(device.id, ip_address="10.0.0.1")
  now = datetime.utcnow()
  status_factory(iface.id, "online", checked_at=now)
  status_factory(iface.id, "offline", checked_at=now)
  status_factory(iface.id, "online", checked_at=now - timedelta(days=1))

  days = client.get("/api/dashboard/availability-history?days=3", headers=admin_headers).json()
  assert len(days) == 3
  assert (days[0]["total_checks"], days[0]["online_percentage"]) == (2, 50.0)
  assert (days[1]["total_checks"], days[1]["online_percentage"]) == (1, 100.0)
  assert days[2]["total_checks"] == 0


def test_dashboard_recent_activity(client, admin_headers, db_session, admin_user):
  from app.models.audit_log import AuditLog

  db_session.add(AuditLog(
    user_id=admin_user.id, username=admin_user.username, action="CREATE",
    resource_type="device", resource_name="PLC",
  ))
  db_session.commit()
  activity = client.get("/api/dashboard/recent-activity", headers=admin_headers).json()
  assert activity[0]["resource_name"] == "PLC"


def test_dashboard_requires_authentication(client):
  assert client.get("/api/dashboard/stats").status_code in NO_AUTH_STATUSES


# ========== SEARCH ==========

def test_global_search_finds_devices_interfaces_and_subnets(
  client, admin_headers, subnet_factory, device_factory, interface_factory
):
  subnet_factory(name="PLANTA-OT", cidr="10.77.0.0/24")
  device = device_factory(name="PLANTA-PLC", model="S7")
  interface_factory(device.id, name="eth0", ip_address="10.77.0.5")

  body = client.get("/api/search?q=planta", headers=admin_headers).json()
  types = {r["type"] for r in body["results"]}
  assert {"device", "subnet"} <= types

  by_ip = client.get("/api/search?q=10.77.0.5", headers=admin_headers).json()
  assert any(r["type"] == "interface" for r in by_ip["results"])


def test_global_search_requires_query(client, admin_headers):
  assert client.get("/api/search?q=", headers=admin_headers).status_code == 422


def test_global_search_requires_authentication(client):
  assert client.get("/api/search?q=x").status_code in NO_AUTH_STATUSES
