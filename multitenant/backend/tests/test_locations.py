def test_create_location(client, admin_headers):
  response = client.post("/api/locations", headers=admin_headers, json={"name": "FDP"})
  assert response.status_code == 201


def test_create_location_duplicate_name_rejected(client, admin_headers, location_factory):
  location_factory(name="FDP")
  response = client.post("/api/locations", headers=admin_headers, json={"name": "FDP"})
  assert response.status_code == 400


def test_update_location_duplicate_name_rejected(client, admin_headers, location_factory):
  location_factory(name="FDP")
  other = location_factory(name="LBAS")
  response = client.put(f"/api/locations/{other.id}", headers=admin_headers, json={"name": "FDP"})
  assert response.status_code == 400


def test_update_location_same_name_not_blocked(client, admin_headers, location_factory):
  loc = location_factory(name="FDP")
  response = client.put(
    f"/api/locations/{loc.id}", headers=admin_headers, json={"name": "FDP", "description": "actualizado"}
  )
  assert response.status_code == 200
  assert response.json()["description"] == "actualizado"


def test_create_sector_duplicate_name_rejected(client, admin_headers, location_factory, sector_factory):
  loc = location_factory(name="FDP")
  sector_factory(name="FDP:PAD1", location_id=loc.id)
  response = client.post(
    "/api/locations/sectors", headers=admin_headers, json={"name": "FDP:PAD1", "location_id": loc.id}
  )
  assert response.status_code == 400


def test_update_sector_duplicate_name_rejected(client, admin_headers, location_factory, sector_factory):
  loc = location_factory(name="FDP")
  sector_factory(name="FDP:PAD1", location_id=loc.id)
  other = sector_factory(name="FDP:PAD2", location_id=loc.id)
  response = client.put(
    f"/api/locations/sectors/{other.id}", headers=admin_headers, json={"name": "FDP:PAD1"}
  )
  assert response.status_code == 400


def test_update_sector_same_name_not_blocked(client, admin_headers, location_factory, sector_factory):
  loc = location_factory(name="FDP")
  sector = sector_factory(name="FDP:PAD1", location_id=loc.id)
  response = client.put(
    f"/api/locations/sectors/{sector.id}",
    headers=admin_headers,
    json={"name": "FDP:PAD1", "description": "actualizado"},
  )
  assert response.status_code == 200


def test_create_asset_type_duplicate_name_rejected(client, admin_headers, asset_type_factory):
  asset_type_factory("PLC")
  response = client.post("/api/asset-types", headers=admin_headers, json={"name": "PLC"})
  assert response.status_code == 400


def test_update_asset_type_duplicate_name_rejected(client, admin_headers, asset_type_factory):
  asset_type_factory("PLC")
  other = asset_type_factory("HMI")
  response = client.put(f"/api/asset-types/{other.id}", headers=admin_headers, json={"name": "PLC"})
  assert response.status_code == 400


def test_create_network_level_duplicate_name_rejected(client, admin_headers, network_level_factory):
  network_level_factory("Nivel 1")
  response = client.post("/api/network-levels", headers=admin_headers, json={"name": "Nivel 1"})
  assert response.status_code == 400


def test_update_network_level_duplicate_name_rejected(client, admin_headers, network_level_factory):
  network_level_factory("Nivel 1")
  other = network_level_factory("Nivel 2")
  response = client.put(f"/api/network-levels/{other.id}", headers=admin_headers, json={"name": "Nivel 1"})
  assert response.status_code == 400
