import pytest

from tests.conftest import NO_AUTH_STATUSES, restrict_to_locations


# ========== SWITCHES ==========

def test_switch_crud_roundtrip(client, admin_headers, location_factory):
  loc = location_factory(name="FDP")
  created = client.post(
    "/api/switches",
    headers=admin_headers,
    json={"name": "SW-CORE", "ip_address": "10.0.0.2", "model": "C9300", "location_id": loc.id},
  )
  assert created.status_code == 201
  sw = created.json()
  assert sw["location_name"] == "FDP"
  assert sw["ports_count"] == 0

  updated = client.put(f"/api/switches/{sw['id']}", headers=admin_headers, json={"model": "C9500"})
  assert updated.json()["model"] == "C9500"
  assert updated.json()["name"] == "SW-CORE"

  assert client.delete(f"/api/switches/{sw['id']}", headers=admin_headers).status_code == 204
  assert client.get(f"/api/switches/{sw['id']}", headers=admin_headers).status_code == 404


def test_switch_with_unknown_location_returns_404(client, admin_headers):
  response = client.post(
    "/api/switches", headers=admin_headers, json={"name": "SW", "location_id": 999}
  )
  assert response.status_code == 404


def test_switch_writes_require_admin(client, regular_headers, switch_factory):
  sw = switch_factory("SW1")
  assert client.post("/api/switches", headers=regular_headers, json={"name": "X"}).status_code == 403
  assert client.put(
    f"/api/switches/{sw.id}", headers=regular_headers, json={"name": "X"}
  ).status_code == 403
  assert client.delete(f"/api/switches/{sw.id}", headers=regular_headers).status_code == 403
  # lectura si esta permitida
  assert client.get(f"/api/switches/{sw.id}", headers=regular_headers).status_code == 200


def test_location_restricted_user_only_sees_own_switches(
  client, db_session, regular_user, regular_headers, location_factory, switch_factory
):
  own = location_factory(name="Propia")
  other = location_factory(name="Ajena")
  switch_factory("SW-MIO", location_id=own.id)
  ajeno = switch_factory("SW-AJENO", location_id=other.id)
  restrict_to_locations(db_session, regular_user, [own.id])

  listed = client.get("/api/switches", headers=regular_headers)
  assert [s["name"] for s in listed.json()] == ["SW-MIO"]
  assert client.get(f"/api/switches/{ajeno.id}", headers=regular_headers).status_code == 403


def test_switch_ports_link_vlan_and_interface(
  client, admin_headers, switch_factory, vlan_factory, device_factory, interface_factory
):
  sw = switch_factory("SW1")
  vlan = vlan_factory(10, "OT")
  device = device_factory(name="PLC")
  iface = interface_factory(device.id, name="eth0", ip_address="10.0.10.5")

  created = client.post(
    f"/api/switches/{sw.id}/ports",
    headers=admin_headers,
    json={"port_number": "Gi1/0/1", "vlan_id": vlan.id, "interface_id": iface.id},
  )
  assert created.status_code == 201
  port = created.json()
  assert port["switch_name"] == "SW1"
  assert port["vlan_name"] == "OT"
  assert port["device_name"] == "PLC"
  assert port["interface_ip"] == "10.0.10.5"

  ports = client.get(f"/api/switches/{sw.id}/ports", headers=admin_headers).json()
  assert [p["port_number"] for p in ports] == ["Gi1/0/1"]
  assert client.get(f"/api/switches/{sw.id}", headers=admin_headers).json()["ports_count"] == 1

  updated = client.put(
    f"/api/switches/ports/{port['id']}", headers=admin_headers, json={"description": "Uplink"}
  )
  assert updated.json()["description"] == "Uplink"

  assert client.delete(f"/api/switches/ports/{port['id']}", headers=admin_headers).status_code == 204
  assert client.delete(f"/api/switches/ports/{port['id']}", headers=admin_headers).status_code == 404


def test_switch_port_rejects_unknown_references(client, admin_headers, switch_factory):
  sw = switch_factory("SW1")
  url = f"/api/switches/{sw.id}/ports"
  assert client.post(url, headers=admin_headers, json={"port_number": "1", "vlan_id": 999}).status_code == 404
  assert client.post(url, headers=admin_headers, json={"port_number": "1", "interface_id": 999}).status_code == 404
  assert client.post(
    "/api/switches/999/ports", headers=admin_headers, json={"port_number": "1"}
  ).status_code == 404


def test_switch_ports_listing_requires_authentication(client, switch_factory):
  sw = switch_factory("SW1")
  assert client.get(f"/api/switches/{sw.id}/ports").status_code in NO_AUTH_STATUSES


def test_switch_ports_respect_location_restriction(
  client, db_session, regular_user, regular_headers, location_factory, switch_factory
):
  own = location_factory(name="Propia")
  other = location_factory(name="Ajena")
  restrict_to_locations(db_session, regular_user, [own.id])
  ajeno = switch_factory("SW-AJENO", location_id=other.id)
  assert client.get(f"/api/switches/{ajeno.id}/ports", headers=regular_headers).status_code == 403


# ========== VLANS ==========

def test_vlan_crud_roundtrip(client, admin_headers, subnet_factory):
  subnet = subnet_factory(name="OT", cidr="10.0.10.0/24")
  created = client.post(
    "/api/vlans",
    headers=admin_headers,
    json={"vlan_number": 10, "name": "OT", "subnet_id": subnet.id},
  )
  assert created.status_code == 201
  vlan = created.json()
  assert vlan["subnet_name"] == "OT"

  updated = client.put(f"/api/vlans/{vlan['id']}", headers=admin_headers, json={"name": "OT-2"})
  assert updated.json()["name"] == "OT-2"
  assert updated.json()["vlan_number"] == 10

  assert client.delete(f"/api/vlans/{vlan['id']}", headers=admin_headers).status_code == 204
  assert client.get(f"/api/vlans/{vlan['id']}", headers=admin_headers).status_code == 404


@pytest.mark.parametrize("vlan_number", [0, 4095])
def test_vlan_number_out_of_range_rejected(client, admin_headers, vlan_number):
  response = client.post(
    "/api/vlans", headers=admin_headers, json={"vlan_number": vlan_number, "name": "X"}
  )
  assert response.status_code == 422


def test_vlan_with_unknown_subnet_returns_404(client, admin_headers):
  response = client.post(
    "/api/vlans", headers=admin_headers, json={"vlan_number": 10, "name": "X", "subnet_id": 999}
  )
  assert response.status_code == 404


def test_vlan_writes_require_admin(client, regular_headers, vlan_factory):
  vlan = vlan_factory(20, "IT")
  assert client.post(
    "/api/vlans", headers=regular_headers, json={"vlan_number": 30, "name": "X"}
  ).status_code == 403
  assert client.put(f"/api/vlans/{vlan.id}", headers=regular_headers, json={"name": "X"}).status_code == 403
  assert client.delete(f"/api/vlans/{vlan.id}", headers=regular_headers).status_code == 403


def test_vlan_reads_require_authentication(client, vlan_factory):
  vlan = vlan_factory(10, "OT")
  assert client.get("/api/vlans").status_code in NO_AUTH_STATUSES
  assert client.get(f"/api/vlans/{vlan.id}").status_code in NO_AUTH_STATUSES
