def test_create_device(client, admin_headers):
  response = client.post(
    "/api/devices",
    headers=admin_headers,
    json={"name": "NewPLC", "model": "S7-1200", "brand": "Siemens"},
  )
  assert response.status_code == 201
  body = response.json()
  assert body["name"] == "NewPLC"
  assert body["brand"] == "Siemens"
  assert body["monitoring_enabled"] is True  # default


def test_create_device_with_monitoring_disabled(client, admin_headers):
  response = client.post(
    "/api/devices",
    headers=admin_headers,
    json={"name": "SinMonitoreo", "monitoring_enabled": False},
  )
  assert response.status_code == 201
  assert response.json()["monitoring_enabled"] is False


def test_toggle_monitoring_enabled_via_update(client, admin_headers, device_factory):
  device = device_factory(name="ToggleMonitoreo")
  response = client.put(
    f"/api/devices/{device.id}", headers=admin_headers, json={"monitoring_enabled": False}
  )
  assert response.status_code == 200
  assert response.json()["monitoring_enabled"] is False

  # volver a habilitarlo
  response2 = client.put(
    f"/api/devices/{device.id}", headers=admin_headers, json={"monitoring_enabled": True}
  )
  assert response2.json()["monitoring_enabled"] is True


def test_ping_job_excludes_devices_with_monitoring_disabled(
  db_session, device_factory, interface_factory
):
  from app.models.user import Device, DeviceInterface

  monitored = device_factory(name="Monitoreado", monitoring_enabled=True)
  interface_factory(monitored.id, name="eth0", ip_address="10.0.0.1")
  unmonitored = device_factory(name="SinMonitorear", monitoring_enabled=False)
  interface_factory(unmonitored.id, name="eth0", ip_address="10.0.0.2")

  interfaces = db_session.query(DeviceInterface).join(Device).filter(
    DeviceInterface.ip_address.isnot(None),
    DeviceInterface.ip_address != "",
    Device.monitoring_enabled.is_(True),
  ).all()
  ips = {i.ip_address for i in interfaces}
  assert ips == {"10.0.0.1"}


def test_get_device(client, admin_headers, device_factory):
  device = device_factory(name="GetMe")
  response = client.get(f"/api/devices/{device.id}", headers=admin_headers)
  assert response.status_code == 200
  assert response.json()["name"] == "GetMe"


def test_get_nonexistent_device(client, admin_headers):
  response = client.get("/api/devices/99999", headers=admin_headers)
  assert response.status_code == 404


def test_update_device(client, admin_headers, device_factory):
  device = device_factory(name="ToUpdate")
  response = client.put(
    f"/api/devices/{device.id}",
    headers=admin_headers,
    json={"brand": "ABB"},
  )
  assert response.status_code == 200
  assert response.json()["brand"] == "ABB"
  # el nombre no se pide actualizar, debe quedar igual
  assert response.json()["name"] == "ToUpdate"


def test_delete_device(client, admin_headers, device_factory):
  device = device_factory(name="ToDelete")
  url = f"/api/devices/{device.id}"
  response = client.delete(url, headers=admin_headers)
  assert response.status_code == 204
  assert client.get(url, headers=admin_headers).status_code == 404


def test_bulk_update_applies_only_sent_fields(client, admin_headers, device_factory, asset_type_factory):
  d1 = device_factory(name="Bulk1")
  d2 = device_factory(name="Bulk2")
  at = asset_type_factory("PLC")

  response = client.patch(
    "/api/devices/bulk",
    headers=admin_headers,
    json={"ids": [d1.id, d2.id], "brand": "Siemens", "asset_type": at.id},
  )
  assert response.status_code == 200
  body = response.json()
  assert body["updated_count"] == 2
  assert sorted(body["updated_ids"]) == sorted([d1.id, d2.id])

  r1 = client.get(f"/api/devices/{d1.id}", headers=admin_headers).json()
  assert r1["brand"] == "Siemens"
  assert r1["asset_type"] == at.id
  assert r1["name"] == "Bulk1"  # no se toco


def test_bulk_update_skips_nonexistent_id(client, admin_headers, device_factory):
  d1 = device_factory(name="BulkSkip")
  response = client.patch(
    "/api/devices/bulk",
    headers=admin_headers,
    json={"ids": [d1.id, 99999], "brand": "ABB"},
  )
  assert response.status_code == 200
  body = response.json()
  assert body["updated_count"] == 1
  assert body["updated_ids"] == [d1.id]
  assert body["skipped"][0]["id"] == 99999


def test_bulk_update_requires_at_least_one_field(client, admin_headers, device_factory):
  d1 = device_factory(name="NoFields")
  response = client.patch("/api/devices/bulk", headers=admin_headers, json={"ids": [d1.id]})
  assert response.status_code == 400


def test_bulk_rename_sets_per_device_names(client, admin_headers, device_factory):
  d1 = device_factory(name="OLD-PLC1")
  d2 = device_factory(name="OLD-PLC2")
  response = client.patch(
    "/api/devices/bulk-rename",
    headers=admin_headers,
    json={"items": [
      {"id": d1.id, "name": "NEW-PLC1"},
      {"id": d2.id, "name": "NEW-PLC2"},
    ]},
  )
  assert response.status_code == 200
  assert response.json()["updated_count"] == 2
  assert client.get(f"/api/devices/{d1.id}", headers=admin_headers).json()["name"] == "NEW-PLC1"
  assert client.get(f"/api/devices/{d2.id}", headers=admin_headers).json()["name"] == "NEW-PLC2"


def test_bulk_rename_skips_nonexistent_id(client, admin_headers, device_factory):
  d1 = device_factory(name="RenameMe")
  response = client.patch(
    "/api/devices/bulk-rename",
    headers=admin_headers,
    json={"items": [{"id": d1.id, "name": "Renamed"}, {"id": 99999, "name": "Ghost"}]},
  )
  assert response.status_code == 200
  body = response.json()
  assert body["updated_count"] == 1
  assert body["skipped"][0]["id"] == 99999


def test_create_interface(client, admin_headers, device_factory):
  device = device_factory(name="WithInterface")
  response = client.post(
    f"/api/devices/{device.id}/interfaces",
    headers=admin_headers,
    json={"name": "eth0", "ip_address": "10.0.0.5", "is_primary": True},
  )
  assert response.status_code == 201
  assert response.json()["ip_address"] == "10.0.0.5"


def test_update_interface(client, admin_headers, device_factory, interface_factory):
  device = device_factory(name="WithInterface2")
  iface = interface_factory(device.id, name="eth0", ip_address="10.0.0.1")
  response = client.put(
    f"/api/devices/{device.id}/interfaces/{iface.id}",
    headers=admin_headers,
    json={"ip_address": "10.0.0.2"},
  )
  assert response.status_code == 200
  assert response.json()["ip_address"] == "10.0.0.2"


def test_delete_interface(client, admin_headers, device_factory, interface_factory):
  device = device_factory(name="WithInterface3")
  iface = interface_factory(device.id, name="eth0", ip_address="10.0.0.1")
  response = client.delete(f"/api/devices/{device.id}/interfaces/{iface.id}", headers=admin_headers)
  assert response.status_code == 204


def test_part_number(client, admin_headers, device_factory):
  code = "6ES7 214-1AG40-0XB0"
  device = client.post(
    "/api/devices", headers=admin_headers, json={"name": "PLC", "part_number": code}).json()
  url = f"/api/devices/{device['id']}"
  assert device["part_number"] == client.get(url, headers=admin_headers).json()["part_number"] == code
  [found] = client.get("/api/search?q=214-1ag40", headers=admin_headers).json()["results"]
  assert (found["id"], found["match_field"], found["match_value"]) == (device["id"], "part_number", code)

  assert client.put(url, headers=admin_headers, json={"part_number": "X" * 101}).status_code == 422
  assert client.put(url, headers=admin_headers, json={"name": "PLC-1"}).json()["part_number"] == code
  assert client.put(
    url, headers=admin_headers, json={"part_number": None}).json()["part_number"] is None
  other = device_factory(name="Otro").id
  client.patch("/api/devices/bulk", headers=admin_headers, json={
    "ids": [device["id"], other], "part_number": code})
  assert {d["part_number"] for d in client.get("/api/devices", headers=admin_headers).json()} == {code}
