"""Interfaces de red, borrado de credenciales y ping de dispositivos."""
import pytest

from tests.conftest import assign_role, restrict_to_locations


def _iface_url(device_id, interface_id=None):
  base = f"/api/devices/{device_id}/interfaces"
  return f"{base}/{interface_id}" if interface_id else base


# ========== INTERFACES ==========

def test_first_interface_becomes_primary(client, admin_headers, device_factory):
  device = device_factory(name="PLC")
  first = client.post(_iface_url(device.id), headers=admin_headers, json={"name": "eth0", "ip_address": "10.0.0.5"})
  assert first.status_code == 201
  assert first.json()["is_primary"] is True

  second = client.post(_iface_url(device.id), headers=admin_headers, json={"name": "eth1"})
  assert second.json()["is_primary"] is False


def test_new_primary_interface_unsets_previous(client, admin_headers, device_factory):
  device = device_factory(name="PLC")
  client.post(_iface_url(device.id), headers=admin_headers, json={"name": "eth0"})
  client.post(_iface_url(device.id), headers=admin_headers, json={"name": "eth1", "is_primary": True})

  ifaces = client.get(_iface_url(device.id), headers=admin_headers).json()
  assert {i["name"]: i["is_primary"] for i in ifaces} == {"eth0": False, "eth1": True}


def test_set_primary_endpoint(client, admin_headers, device_factory, interface_factory):
  device = device_factory(name="PLC")
  interface_factory(device.id, name="eth0", is_primary=True)
  eth1 = interface_factory(device.id, name="eth1")

  response = client.post(f"{_iface_url(device.id, eth1.id)}/set-primary", headers=admin_headers)
  assert response.json()["is_primary"] is True
  ifaces = client.get(_iface_url(device.id), headers=admin_headers).json()
  assert [i["name"] for i in ifaces if i["is_primary"]] == ["eth1"]


def test_interface_enriched_with_subnet_data(
  client, admin_headers, db_session, device_factory, subnet_factory, network_level_factory
):
  level = network_level_factory("Nivel 2")
  subnet = subnet_factory(name="OT", cidr="10.0.0.0/24")
  subnet.default_gateway = "10.0.0.1"
  subnet.netmask = "255.255.255.0"
  subnet.network_level_id = level.id
  db_session.commit()
  device = device_factory(name="PLC")

  created = client.post(
    _iface_url(device.id), headers=admin_headers,
    json={"name": "eth0", "ip_address": "10.0.0.5", "subnet_id": subnet.id},
  ).json()
  assert created["subnet_name"] == "OT"
  assert created["subnet_gateway"] == "10.0.0.1"
  assert created["subnet_network_level_name"] == "Nivel 2"

  device_body = client.get(f"/api/devices/{device.id}", headers=admin_headers).json()
  assert device_body["primary_ip"] == "10.0.0.5"
  assert device_body["network_level_name"] == "Nivel 2"


def test_duplicate_ip_rejected_on_create_and_update(client, admin_headers, device_factory, interface_factory):
  a = device_factory(name="A")
  b = device_factory(name="B")
  interface_factory(a.id, name="eth0", ip_address="10.0.0.5")
  other = interface_factory(b.id, name="eth0", ip_address="10.0.0.6")

  assert client.post(
    _iface_url(b.id), headers=admin_headers, json={"name": "eth1", "ip_address": "10.0.0.5"}
  ).status_code == 400
  assert client.put(
    _iface_url(b.id, other.id), headers=admin_headers, json={"ip_address": "10.0.0.5"}
  ).status_code == 400
  # mantener la propia IP no cuenta como duplicado
  assert client.put(
    _iface_url(b.id, other.id), headers=admin_headers, json={"ip_address": "10.0.0.6", "name": "lan"}
  ).status_code == 200


def test_interface_update_and_delete(client, admin_headers, device_factory, interface_factory):
  device = device_factory(name="PLC")
  iface = interface_factory(device.id, name="eth0", ip_address="10.0.0.5")

  updated = client.put(
    _iface_url(device.id, iface.id), headers=admin_headers,
    json={"mac_address": "AA:BB:CC:DD:EE:FF", "description": "Puerto frontal"},
  )
  assert updated.json()["mac_address"] == "AA:BB:CC:DD:EE:FF"
  assert updated.json()["ip_address"] == "10.0.0.5"

  assert client.get(_iface_url(device.id, iface.id), headers=admin_headers).status_code == 200
  assert client.delete(_iface_url(device.id, iface.id), headers=admin_headers).status_code == 204
  assert client.get(_iface_url(device.id, iface.id), headers=admin_headers).status_code == 404


def test_interface_must_belong_to_device_in_url(client, admin_headers, device_factory, interface_factory):
  a = device_factory(name="A")
  b = device_factory(name="B")
  iface = interface_factory(a.id, name="eth0")
  for method in ("get", "delete"):
    assert getattr(client, method)(_iface_url(b.id, iface.id), headers=admin_headers).status_code == 404
  assert client.put(_iface_url(b.id, iface.id), headers=admin_headers, json={"name": "x"}).status_code == 404
  assert client.post(f"{_iface_url(b.id, iface.id)}/set-primary", headers=admin_headers).status_code == 404


def test_interface_endpoints_missing_device(client, admin_headers):
  assert client.get(_iface_url(999), headers=admin_headers).status_code == 404
  assert client.post(_iface_url(999), headers=admin_headers, json={"name": "eth0"}).status_code == 404


def test_invalid_mac_rejected(client, admin_headers, device_factory):
  device = device_factory(name="PLC")
  response = client.post(_iface_url(device.id), headers=admin_headers, json={"name": "eth0", "mac_address": "zz"})
  assert response.status_code == 422


def test_interface_ip_must_be_valid_and_inside_subnet(client, admin_headers, device_factory, subnet_factory):
  device = device_factory(name="PLC")
  subnet = subnet_factory(name="OT", cidr="10.0.0.0/24")
  not_an_ip = client.post(_iface_url(device.id), headers=admin_headers, json={"name": "eth0", "ip_address": "abc"})
  outside = client.post(
    _iface_url(device.id), headers=admin_headers,
    json={"name": "eth1", "ip_address": "192.168.1.5", "subnet_id": subnet.id},
  )
  assert (not_an_ip.status_code, outside.status_code) == (422, 400)


def test_interfaces_respect_location_restriction(
  client, db_session, regular_user, regular_headers, location_factory, device_factory, interface_factory
):
  own = location_factory(name="Propia")
  other = location_factory(name="Ajena")
  restrict_to_locations(db_session, regular_user, [own.id])
  foreign = device_factory(name="Ajeno", location_id=other.id)
  iface = interface_factory(foreign.id, name="eth0")
  assert client.delete(_iface_url(foreign.id, iface.id), headers=regular_headers).status_code == 403


# ========== CREDENCIALES ==========

def test_delete_credential_requires_permission_and_location(
  client, db_session, admin_headers, regular_user, regular_headers, seed_permissions,
  location_factory, device_factory, credential_factory
):
  own = location_factory(name="Propia")
  other = location_factory(name="Ajena")
  mine = credential_factory(device_factory(name="Mio", location_id=own.id).id)
  theirs = credential_factory(device_factory(name="Ajeno", location_id=other.id).id)

  assert client.delete(f"/api/devices/credentials/{mine.id}", headers=regular_headers).status_code == 403

  assign_role(db_session, regular_user, seed_permissions["admin"])  # tiene credential_manage
  restrict_to_locations(db_session, regular_user, [own.id])
  assert client.delete(f"/api/devices/credentials/{theirs.id}", headers=regular_headers).status_code == 403
  assert client.delete(f"/api/devices/credentials/{mine.id}", headers=regular_headers).status_code == 204
  assert client.delete(f"/api/devices/credentials/{mine.id}", headers=admin_headers).status_code == 404


def test_device_response_never_exposes_credential_secrets(
  client, admin_headers, device_factory, credential_factory
):
  device = device_factory(name="PLC")
  credential_factory(device.id, username="op", password="SuperSecreta1")
  body = client.get(f"/api/devices/{device.id}", headers=admin_headers).text
  assert "SuperSecreta1" not in body
  assert '"password"' not in body


# ========== PING ==========

@pytest.fixture()
def fake_device_ping(monkeypatch):
  import app.api.devices as devices_module

  online = {"10.0.0.5"}
  monkeypatch.setattr(
    devices_module, "ping_host",
    lambda ip, timeout=2: {"ip": ip, "online": ip in online, "latency_ms": 1.5 if ip in online else None,
                           "error": None if ip in online else "Timeout"},
  )
  monkeypatch.setattr(
    devices_module, "ping_multiple_hosts",
    lambda ips, max_workers=20, timeout=2: [
      {"ip": ip, "online": ip in online, "latency_ms": 1.5 if ip in online else None, "error": None}
      for ip in ips
    ],
  )


def test_ping_device_uses_primary_or_requested_interface(
  client, admin_headers, device_factory, interface_factory, fake_device_ping
):
  device = device_factory(name="PLC")
  interface_factory(device.id, name="eth0", ip_address="10.0.0.5", is_primary=True)
  backup = interface_factory(device.id, name="eth1", ip_address="10.0.0.6")

  primary = client.get(f"/api/devices/{device.id}/ping", headers=admin_headers).json()
  assert (primary["ip_address"], primary["online"], primary["latency_ms"]) == ("10.0.0.5", True, 1.5)

  other = client.get(f"/api/devices/{device.id}/ping?interface_id={backup.id}", headers=admin_headers).json()
  assert (other["ip_address"], other["online"]) == ("10.0.0.6", False)


def test_ping_device_falls_back_to_first_interface(
  client, admin_headers, device_factory, interface_factory, fake_device_ping
):
  device = device_factory(name="PLC")
  interface_factory(device.id, name="eth0", ip_address="10.0.0.5", is_primary=False)
  assert client.get(f"/api/devices/{device.id}/ping", headers=admin_headers).json()["online"] is True


def test_ping_device_errors(client, admin_headers, device_factory, interface_factory, fake_device_ping):
  no_ip = device_factory(name="SinIP")
  interface_factory(no_ip.id, name="eth0")
  assert client.get(f"/api/devices/{no_ip.id}/ping", headers=admin_headers).status_code == 400
  assert client.get("/api/devices/999/ping", headers=admin_headers).status_code == 404
  assert client.get(f"/api/devices/{no_ip.id}/ping?interface_id=999", headers=admin_headers).status_code == 404


def test_ping_multiple_devices(client, admin_headers, device_factory, interface_factory, fake_device_ping):
  up = device_factory(name="Arriba")
  interface_factory(up.id, ip_address="10.0.0.5", is_primary=True)
  down = device_factory(name="Abajo")
  interface_factory(down.id, ip_address="10.0.0.9", is_primary=True)
  sin_ip = device_factory(name="SinIP")

  results = client.post(
    "/api/devices/ping-multiple", headers=admin_headers,
    json={"device_ids": [up.id, down.id, sin_ip.id, 999]},
  ).json()
  assert {r["device_name"]: r["online"] for r in results} == {"Arriba": True, "Abajo": False}

  empty = client.post("/api/devices/ping-multiple", headers=admin_headers, json={"device_ids": [sin_ip.id]})
  assert empty.json() == []


def test_interface_update_validates_ip_against_subnet(
  client, admin_headers, device_factory, interface_factory, subnet_factory
):
  device = device_factory(name="PLC")
  subnet = subnet_factory(name="OT", cidr="10.0.0.0/24")
  other = subnet_factory(name="IT", cidr="10.9.0.0/24")
  iface = interface_factory(device.id, name="eth0", ip_address="10.0.0.5", subnet_id=subnet.id)
  url = _iface_url(device.id, iface.id)

  assert client.put(url, headers=admin_headers, json={"ip_address": "10.1.1.1"}).status_code == 400
  assert client.put(url, headers=admin_headers, json={"subnet_id": other.id}).status_code == 400
  assert client.put(url, headers=admin_headers, json={"ip_address": "no-ip"}).status_code == 422
  moved = client.put(url, headers=admin_headers, json={"ip_address": "10.9.0.7", "subnet_id": other.id})
  assert moved.status_code == 200
  cleared = client.put(url, headers=admin_headers, json={"ip_address": ""})
  assert cleared.json()["ip_address"] is None  # "" limpia la IP


def test_editing_other_fields_of_legacy_inconsistent_interface_is_allowed(
  client, admin_headers, device_factory, interface_factory, subnet_factory
):
  device = device_factory(name="PLC")
  subnet = subnet_factory(name="OT", cidr="10.0.0.0/24")
  legacy = interface_factory(device.id, name="eth0", ip_address="172.16.0.9", subnet_id=subnet.id)
  response = client.put(_iface_url(device.id, legacy.id), headers=admin_headers, json={"description": "ok"})
  assert response.status_code == 200
