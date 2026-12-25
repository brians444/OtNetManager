def test_subnet_list_counts_devices_and_reserves_gateway(
  client, admin_headers, db_session, subnet_factory, device_factory, interface_factory
):
  subnet = subnet_factory(name="SUB24", cidr="10.20.0.0/24", max_devices=254)
  subnet.default_gateway = "10.20.0.1"
  subnet.netmask = "255.255.255.0"
  db_session.commit()

  plc = device_factory(name="PLC")
  interface_factory(plc.id, name="eth0", ip_address="10.20.0.10", subnet_id=subnet.id)
  interface_factory(plc.id, name="eth1", ip_address="10.20.0.11", subnet_id=subnet.id)
  hmi = device_factory(name="HMI")
  interface_factory(hmi.id, name="eth0", ip_address="10.20.0.12", subnet_id=subnet.id)

  response = client.get("/api/subnets", headers=admin_headers)
  assert response.status_code == 200
  row = next(s for s in response.json() if s["id"] == subnet.id)
  assert row["current_devices"] == 2  # dispositivos distintos, no interfaces
  assert row["usable_ips"] == 253  # 256 - red - broadcast - gateway
  assert row["used_ips"] == 3
  assert row["free_ips"] == 250


def test_free_ips_and_validation_exclude_reserved(
  client, admin_headers, db_session, subnet_factory
):
  subnet = subnet_factory(name="SUB30", cidr="10.30.0.0/30")
  subnet.default_gateway = "10.30.0.1"
  db_session.commit()

  free = client.get(f"/api/subnets/{subnet.id}/free-ips?limit=0", headers=admin_headers)
  assert [f["ip"] for f in free.json()] == ["10.30.0.2"]

  for ip in ("10.30.0.0", "10.30.0.1", "10.30.0.3"):
    res = client.post(
      f"/api/subnets/{subnet.id}/validate-ip", headers=admin_headers, json={"ip_address": ip}
    )
    assert res.json()["available"] is False, ip
