def test_create_template_with_items(client, admin_headers):
  response = client.post(
    "/api/instalacion-templates",
    headers=admin_headers,
    json={
      "name": "Tablero PAD estandar",
      "description": "Kit estandar",
      "items": [
        {"name": "PLC", "order": 0},
        {"name": "Conversor", "order": 1},
      ],
    },
  )
  assert response.status_code == 201
  body = response.json()
  assert len(body["items"]) == 2
  assert body["items"][0]["name"] == "PLC"


def _setup_hierarchy(location_factory, sector_factory, instalacion_factory, subnet_factory):
  loc = location_factory(name="FDP")
  sector = sector_factory(name="FDP:PAD1", location_id=loc.id)
  inst = instalacion_factory(name="Tablero 5", locacion_id=sector.id)
  subnet = subnet_factory(name="SUB24", cidr="10.10.20.0/24", location_id=loc.id, max_devices=250)
  return loc, sector, inst, subnet


def test_apply_template_auto_assigns_free_ips(
  client, admin_headers, location_factory, sector_factory, instalacion_factory, subnet_factory
):
  _, _, inst, subnet = _setup_hierarchy(location_factory, sector_factory, instalacion_factory, subnet_factory)
  template = client.post(
    "/api/instalacion-templates",
    headers=admin_headers,
    json={"name": "T1", "items": [{"name": "PLC", "order": 0}, {"name": "HMI", "order": 1}]},
  ).json()

  response = client.post(
    "/api/instalacion-templates/apply",
    headers=admin_headers,
    json={"template_id": template["id"], "instalacion_id": inst.id, "subnet_id": subnet.id},
  )
  assert response.status_code == 200
  created = response.json()["created"]
  assert len(created) == 2
  assert created[0]["ip_address"] == "10.10.20.1"
  assert created[1]["ip_address"] == "10.10.20.2"
  assert created[0]["device_name"] == "Tablero 5-PLC"


def test_apply_template_with_manual_ip_overrides(
  client, admin_headers, location_factory, sector_factory, instalacion_factory, subnet_factory
):
  _, _, inst, subnet = _setup_hierarchy(location_factory, sector_factory, instalacion_factory, subnet_factory)
  template = client.post(
    "/api/instalacion-templates",
    headers=admin_headers,
    json={"name": "T2", "items": [{"name": "PLC", "order": 0}]},
  ).json()
  item_id = template["items"][0]["id"]

  response = client.post(
    "/api/instalacion-templates/apply",
    headers=admin_headers,
    json={
      "template_id": template["id"],
      "instalacion_id": inst.id,
      "subnet_id": subnet.id,
      "ip_overrides": [{"item_id": item_id, "ip_address": "10.10.20.50", "device_name": "Nombre Custom"}],
    },
  )
  assert response.status_code == 200
  created = response.json()["created"][0]
  assert created["ip_address"] == "10.10.20.50"
  assert created["device_name"] == "Nombre Custom"


def test_apply_template_rejects_ip_outside_subnet(
  client, admin_headers, location_factory, sector_factory, instalacion_factory, subnet_factory
):
  _, _, inst, subnet = _setup_hierarchy(location_factory, sector_factory, instalacion_factory, subnet_factory)
  template = client.post(
    "/api/instalacion-templates",
    headers=admin_headers,
    json={"name": "T3", "items": [{"name": "PLC", "order": 0}]},
  ).json()
  item_id = template["items"][0]["id"]

  response = client.post(
    "/api/instalacion-templates/apply",
    headers=admin_headers,
    json={
      "template_id": template["id"],
      "instalacion_id": inst.id,
      "subnet_id": subnet.id,
      "ip_overrides": [{"item_id": item_id, "ip_address": "192.168.1.1"}],
    },
  )
  assert response.status_code == 400


def test_apply_template_rejects_duplicate_ip_already_in_use(
  client, admin_headers, location_factory, sector_factory, instalacion_factory, subnet_factory, device_factory, interface_factory
):
  _, _, inst, subnet = _setup_hierarchy(location_factory, sector_factory, instalacion_factory, subnet_factory)
  existing_device = device_factory(name="YaExiste")
  interface_factory(existing_device.id, name="eth0", ip_address="10.10.20.5", subnet_id=subnet.id)

  template = client.post(
    "/api/instalacion-templates",
    headers=admin_headers,
    json={"name": "T4", "items": [{"name": "PLC", "order": 0}]},
  ).json()
  item_id = template["items"][0]["id"]

  response = client.post(
    "/api/instalacion-templates/apply",
    headers=admin_headers,
    json={
      "template_id": template["id"],
      "instalacion_id": inst.id,
      "subnet_id": subnet.id,
      "ip_overrides": [{"item_id": item_id, "ip_address": "10.10.20.5"}],
    },
  )
  assert response.status_code == 400


def test_apply_template_fails_when_not_enough_free_ips(
  client, admin_headers, location_factory, sector_factory, instalacion_factory
):
  loc = location_factory(name="FDP")
  sector = sector_factory(name="FDP:PAD1", location_id=loc.id)
  inst = instalacion_factory(name="Tablero Chico", locacion_id=sector.id)

  # Subred /30: solo 2 IPs host utilizables, no alcanzan para 3 items.
  r = client.post(
    "/api/subnets",
    headers=admin_headers,
    json={
      "name": "SUB30",
      "subnet": "10.10.30.0/30",
      "max_devices": 2,
      "location_id": loc.id,
      "default_gateway": "10.10.30.1",
      "netmask": "255.255.255.252",
    },
  )
  subnet_id = r.json()["id"]

  template = client.post(
    "/api/instalacion-templates",
    headers=admin_headers,
    json={"name": "T5", "items": [{"name": "PLC", "order": 0}, {"name": "HMI", "order": 1}, {"name": "Radio", "order": 2}]},
  ).json()

  response = client.post(
    "/api/instalacion-templates/apply",
    headers=admin_headers,
    json={"template_id": template["id"], "instalacion_id": inst.id, "subnet_id": subnet_id},
  )
  assert response.status_code == 400
