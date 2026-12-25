"""CRUD de subredes, acceso por ubicacion e IPAM. El conteo de dispositivos e
IPs reservadas esta en test_subnet_usage.py."""
from tests.conftest import restrict_to_locations

SUBNET_PAYLOAD = {
  "name": "OT-PLC",
  "subnet": "10.1.0.0/24",
  "default_gateway": "10.1.0.1",
  "netmask": "255.255.255.0",
  "max_devices": 200,
}


def _subnet(db_session, subnet_factory, name, cidr, location_id=None, gateway=None):
  subnet = subnet_factory(name=name, cidr=cidr, location_id=location_id)
  subnet.default_gateway = gateway or cidr.rsplit(".", 1)[0] + ".1"
  subnet.netmask = "255.255.255.0"
  db_session.commit()
  return subnet


def test_subnet_crud_roundtrip(client, admin_headers, location_factory):
  loc = location_factory(name="FDP")
  created = client.post(
    "/api/subnets", headers=admin_headers, json={**SUBNET_PAYLOAD, "location_id": loc.id}
  )
  assert created.status_code == 201
  body = created.json()
  assert body["location_name"] == "FDP"
  assert body["current_devices"] == 0
  assert body["usable_ips"] == 253

  updated = client.put(
    f"/api/subnets/{body['id']}", headers=admin_headers, json={"name": "OT-PLC-2"}
  )
  assert updated.status_code == 200
  assert updated.json()["name"] == "OT-PLC-2"
  assert updated.json()["subnet"] == "10.1.0.0/24"

  assert client.delete(f"/api/subnets/{body['id']}", headers=admin_headers).status_code == 204
  assert client.get(f"/api/subnets/{body['id']}", headers=admin_headers).status_code == 404


def test_create_subnet_rejects_invalid_cidr(client, admin_headers):
  response = client.post(
    "/api/subnets", headers=admin_headers, json={**SUBNET_PAYLOAD, "subnet": "10.1.0.0"}
  )
  assert response.status_code == 422


def test_missing_subnet_returns_404(client, admin_headers):
  for method, url in [
    ("get", "/api/subnets/999"),
    ("delete", "/api/subnets/999"),
    ("get", "/api/subnets/999/ip-info"),
    ("get", "/api/subnets/999/free-ips"),
    ("get", "/api/subnets/999/ipam"),
  ]:
    assert getattr(client, method)(url, headers=admin_headers).status_code == 404, url


def test_location_restricted_user_only_sees_own_subnets(
  client, db_session, regular_user, regular_headers, location_factory, subnet_factory
):
  own = location_factory(name="Propia")
  other = location_factory(name="Ajena")
  mine = _subnet(db_session, subnet_factory, "MIA", "10.2.0.0/24", location_id=own.id)
  theirs = _subnet(db_session, subnet_factory, "AJENA", "10.3.0.0/24", location_id=other.id)
  restrict_to_locations(db_session, regular_user, [own.id])

  listed = client.get("/api/subnets", headers=regular_headers)
  assert [s["name"] for s in listed.json()] == ["MIA"]

  assert client.get(f"/api/subnets/{mine.id}", headers=regular_headers).status_code == 200
  assert client.get(f"/api/subnets/{theirs.id}", headers=regular_headers).status_code == 403
  assert client.get(
    f"/api/subnets/by-location/{other.id}", headers=regular_headers
  ).status_code == 403
  assert client.put(
    f"/api/subnets/{theirs.id}", headers=regular_headers, json={"name": "X"}
  ).status_code == 403
  assert client.delete(f"/api/subnets/{theirs.id}", headers=regular_headers).status_code == 403
  assert client.post(
    "/api/subnets", headers=regular_headers, json={**SUBNET_PAYLOAD, "location_id": other.id}
  ).status_code == 403


def test_subnets_by_location(client, admin_headers, db_session, location_factory, subnet_factory):
  a = location_factory(name="A")
  b = location_factory(name="B")
  _subnet(db_session, subnet_factory, "SA", "10.4.0.0/24", location_id=a.id)
  _subnet(db_session, subnet_factory, "SB", "10.5.0.0/24", location_id=b.id)

  response = client.get(f"/api/subnets/by-location/{a.id}", headers=admin_headers)
  assert [s["name"] for s in response.json()] == ["SA"]


def test_ip_info_excludes_reserved_addresses(
  client, admin_headers, db_session, subnet_factory, device_factory, interface_factory
):
  subnet = _subnet(db_session, subnet_factory, "S", "10.6.0.0/24")
  device = device_factory(name="PLC")
  interface_factory(device.id, ip_address="10.6.0.10", subnet_id=subnet.id)

  info = client.get(f"/api/subnets/{subnet.id}/ip-info", headers=admin_headers).json()
  assert info["total_ips"] == 253
  assert info["used_ips"] == 1
  assert info["free_ips"] == 252


def test_free_ips_limit(client, admin_headers, db_session, subnet_factory):
  subnet = _subnet(db_session, subnet_factory, "S", "10.7.0.0/24")
  limited = client.get(f"/api/subnets/{subnet.id}/free-ips?limit=3", headers=admin_headers)
  assert [f["ip"] for f in limited.json()] == ["10.7.0.2", "10.7.0.3", "10.7.0.4"]
  unlimited = client.get(f"/api/subnets/{subnet.id}/free-ips?limit=0", headers=admin_headers)
  assert len(unlimited.json()) == 253


def test_validate_ip_outside_subnet_and_in_use(
  client, admin_headers, db_session, subnet_factory, device_factory, interface_factory
):
  subnet = _subnet(db_session, subnet_factory, "S", "10.8.0.0/24")
  device = device_factory(name="PLC")
  interface_factory(device.id, ip_address="10.8.0.20", subnet_id=subnet.id)
  url = f"/api/subnets/{subnet.id}/validate-ip"

  outside = client.post(url, headers=admin_headers, json={"ip_address": "192.168.0.5"}).json()
  assert outside["in_subnet"] is False and outside["available"] is False

  used = client.post(url, headers=admin_headers, json={"ip_address": "10.8.0.20"}).json()
  assert used["in_subnet"] is True and used["available"] is False

  free = client.post(url, headers=admin_headers, json={"ip_address": "10.8.0.21"}).json()
  assert free["available"] is True


def test_ipam_view_marks_each_address(
  client, admin_headers, db_session, subnet_factory, device_factory, interface_factory
):
  subnet = _subnet(db_session, subnet_factory, "S", "10.9.0.0/29")  # hosts .1-.6
  device = device_factory(name="HMI")
  interface_factory(device.id, name="eth0", ip_address="10.9.0.3", subnet_id=subnet.id)

  body = client.get(f"/api/subnets/{subnet.id}/ipam", headers=admin_headers).json()
  by_ip = {e["ip"]: e for e in body["entries"]}
  assert by_ip["10.9.0.0"]["status"] == "network"
  assert by_ip["10.9.0.7"]["status"] == "broadcast"
  assert by_ip["10.9.0.1"]["status"] == "gateway"
  assert by_ip["10.9.0.3"]["status"] == "used"
  assert by_ip["10.9.0.3"]["device_name"] == "HMI"
  assert by_ip["10.9.0.4"]["status"] == "free"
  assert body["total_ips"] == 6
  assert body["used_ips"] == 1
  assert body["free_ips"] == 4  # 6 hosts - 1 usada - gateway


def test_ipam_ping_merges_results(client, admin_headers, db_session, subnet_factory, monkeypatch):
  import app.api.subnets as subnets_module

  subnet = _subnet(db_session, subnet_factory, "S", "10.10.0.0/30")  # hosts .1-.2

  def fake_ping(ips, max_workers=20, timeout=2):
    return [
      {"ip": ip, "online": ip == "10.10.0.2", "latency_ms": 3.0 if ip == "10.10.0.2" else None}
      for ip in ips
    ]

  monkeypatch.setattr(subnets_module, "ping_multiple_hosts", fake_ping)
  body = client.post(f"/api/subnets/{subnet.id}/ipam/ping", headers=admin_headers).json()
  by_ip = {e["ip"]: e for e in body["entries"]}
  assert by_ip["10.10.0.2"]["online"] is True
  assert by_ip["10.10.0.2"]["latency_ms"] == 3.0
  assert by_ip["10.10.0.1"]["online"] is False
