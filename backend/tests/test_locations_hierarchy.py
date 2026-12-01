"""Ubicacion -> locacion (sector) -> instalacion: CRUD y acceso por
ubicacion. Los duplicados de nombre estan en test_locations.py."""
import pytest

from tests.conftest import restrict_to_locations


@pytest.fixture()
def tree(location_factory, sector_factory, instalacion_factory):
  """Dos ubicaciones con un sector y una instalacion cada una."""
  own = location_factory(name="Propia")
  other = location_factory(name="Ajena")
  own_sector = sector_factory(name="Propia:PAD1", location_id=own.id)
  other_sector = sector_factory(name="Ajena:PAD1", location_id=other.id)
  own_inst = instalacion_factory(name="Tablero A", locacion_id=own_sector.id)
  other_inst = instalacion_factory(name="Tablero B", locacion_id=other_sector.id)
  return locals()


# ========== LOCATIONS ==========

def test_location_crud_roundtrip(client, admin_headers):
  created = client.post("/api/locations", headers=admin_headers, json={"name": "FDP", "description": "Planta"})
  loc_id = created.json()["id"]
  assert client.get(f"/api/locations/{loc_id}", headers=admin_headers).json()["description"] == "Planta"
  assert [l["name"] for l in client.get("/api/locations", headers=admin_headers).json()] == ["FDP"]
  assert client.delete(f"/api/locations/{loc_id}", headers=admin_headers).status_code == 204
  assert client.get(f"/api/locations/{loc_id}", headers=admin_headers).status_code == 404
  assert client.delete(f"/api/locations/{loc_id}", headers=admin_headers).status_code == 404


def test_restricted_user_location_access(client, db_session, regular_user, regular_headers, tree):
  restrict_to_locations(db_session, regular_user, [tree["own"].id])
  other_id = tree["other"].id

  assert [l["name"] for l in client.get("/api/locations", headers=regular_headers).json()] == ["Propia"]
  assert client.get(f"/api/locations/{other_id}", headers=regular_headers).status_code == 403
  assert client.put(f"/api/locations/{other_id}", headers=regular_headers, json={"name": "X"}).status_code == 403
  assert client.delete(f"/api/locations/{other_id}", headers=regular_headers).status_code == 403


def test_creating_location_does_not_restrict_unrestricted_user(
  regular_operator, client, regular_headers, location_factory
):
  location_factory(name="Existente")
  client.post("/api/locations", headers=regular_headers, json={"name": "Nueva"})
  names = {l["name"] for l in client.get("/api/locations", headers=regular_headers).json()}
  assert names == {"Existente", "Nueva"}


# ========== SECTORS (LOCACIONES) ==========

def test_sector_crud_roundtrip(client, admin_headers, location_factory):
  loc = location_factory(name="FDP")
  created = client.post(
    "/api/locations/sectors", headers=admin_headers, json={"name": "FDP:PAD1", "location_id": loc.id}
  )
  assert created.status_code == 201
  sector = created.json()
  assert sector["location_name"] == "FDP"

  got = client.get(f"/api/locations/sectors/{sector['id']}", headers=admin_headers).json()
  assert got["location_name"] == "FDP"

  updated = client.put(
    f"/api/locations/sectors/{sector['id']}", headers=admin_headers, json={"description": "Pad 1"}
  )
  assert updated.json()["description"] == "Pad 1"

  by_loc = client.get(f"/api/locations/sectors?location_id={loc.id}", headers=admin_headers).json()
  assert [s["name"] for s in by_loc] == ["FDP:PAD1"]

  assert client.delete(f"/api/locations/sectors/{sector['id']}", headers=admin_headers).status_code == 204
  assert client.get(f"/api/locations/sectors/{sector['id']}", headers=admin_headers).status_code == 404


def test_sector_unknown_location_returns_404(client, admin_headers):
  response = client.post(
    "/api/locations/sectors", headers=admin_headers, json={"name": "X", "location_id": 999}
  )
  assert response.status_code == 404


def test_restricted_user_sector_access(client, db_session, regular_user, regular_headers, tree):
  restrict_to_locations(db_session, regular_user, [tree["own"].id])
  other_sector = tree["other_sector"]

  names = [s["name"] for s in client.get("/api/locations/sectors", headers=regular_headers).json()]
  assert names == ["Propia:PAD1"]
  assert client.get(
    f"/api/locations/sectors?location_id={tree['other'].id}", headers=regular_headers
  ).status_code == 403
  assert client.get(f"/api/locations/sectors/{other_sector.id}", headers=regular_headers).status_code == 403
  assert client.put(
    f"/api/locations/sectors/{other_sector.id}", headers=regular_headers, json={"description": "x"}
  ).status_code == 403
  assert client.delete(f"/api/locations/sectors/{other_sector.id}", headers=regular_headers).status_code == 403
  assert client.post(
    "/api/locations/sectors", headers=regular_headers,
    json={"name": "Ajena:PAD2", "location_id": tree["other"].id},
  ).status_code == 403


# ========== INSTALACIONES ==========

def test_instalacion_crud_roundtrip(client, admin_headers, location_factory, sector_factory):
  loc = location_factory(name="FDP")
  sector = sector_factory(name="FDP:PAD1", location_id=loc.id)
  created = client.post(
    "/api/locations/instalaciones", headers=admin_headers,
    json={"name": "Tablero 5", "locacion_id": sector.id},
  )
  assert created.status_code == 201
  inst = created.json()
  assert inst["locacion_name"] == "FDP:PAD1"

  got = client.get(f"/api/locations/instalaciones/{inst['id']}", headers=admin_headers).json()
  assert got["name"] == "Tablero 5"

  updated = client.put(
    f"/api/locations/instalaciones/{inst['id']}", headers=admin_headers, json={"description": "MCC"}
  )
  assert updated.json()["description"] == "MCC"
  assert updated.json()["locacion_name"] == "FDP:PAD1"

  filtered = client.get(
    f"/api/locations/instalaciones?locacion_id={sector.id}", headers=admin_headers
  ).json()
  assert [i["name"] for i in filtered] == ["Tablero 5"]

  assert client.delete(f"/api/locations/instalaciones/{inst['id']}", headers=admin_headers).status_code == 204
  assert client.get(f"/api/locations/instalaciones/{inst['id']}", headers=admin_headers).status_code == 404


def test_instalacion_missing_references(client, admin_headers):
  assert client.post(
    "/api/locations/instalaciones", headers=admin_headers, json={"name": "X", "locacion_id": 999}
  ).status_code == 404
  assert client.put(
    "/api/locations/instalaciones/999", headers=admin_headers, json={"name": "X"}
  ).status_code == 404
  assert client.delete("/api/locations/instalaciones/999", headers=admin_headers).status_code == 404


def test_restricted_user_instalacion_access(client, db_session, regular_user, regular_headers, tree):
  restrict_to_locations(db_session, regular_user, [tree["own"].id])
  other_inst = tree["other_inst"]

  names = [i["name"] for i in client.get("/api/locations/instalaciones", headers=regular_headers).json()]
  assert names == ["Tablero A"]
  assert client.get(f"/api/locations/instalaciones/{other_inst.id}", headers=regular_headers).status_code == 403
  assert client.put(
    f"/api/locations/instalaciones/{other_inst.id}", headers=regular_headers, json={"name": "X"}
  ).status_code == 403
  assert client.delete(f"/api/locations/instalaciones/{other_inst.id}", headers=regular_headers).status_code == 403
  assert client.post(
    "/api/locations/instalaciones", headers=regular_headers,
    json={"name": "Intrusa", "locacion_id": tree["other_sector"].id},
  ).status_code == 403


def test_instalaciones_filter_by_foreign_sector_is_blocked(
  client, db_session, regular_user, regular_headers, tree
):
  restrict_to_locations(db_session, regular_user, [tree["own"].id])
  response = client.get(
    f"/api/locations/instalaciones?locacion_id={tree['other_sector'].id}", headers=regular_headers
  )
  assert response.status_code == 403 or response.json() == []


def test_restricted_user_gets_access_to_location_they_create(
  regular_operator, client, db_session, regular_user, regular_headers, location_factory
):
  own = location_factory(name="Propia")
  location_factory(name="Ajena")
  restrict_to_locations(db_session, regular_user, [own.id])

  assert client.post("/api/locations", headers=regular_headers, json={"name": "Nueva"}).status_code == 201
  names = {l["name"] for l in client.get("/api/locations", headers=regular_headers).json()}
  assert names == {"Propia", "Nueva"}
