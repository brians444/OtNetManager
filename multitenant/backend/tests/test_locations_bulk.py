"""Edicion en lote de locaciones (sectors) e instalaciones, y arrastre de los
dispositivos cuando una locacion o instalacion cambia de lugar."""
import pytest

from app.models.user import Device, Instalacion, Sector
from tests.conftest import assign_role, restrict_to_locations

SECTORS_BULK = "/api/locations/sectors/bulk"
INST_BULK = "/api/locations/instalaciones/bulk"


@pytest.fixture()
def tree(location_factory, sector_factory, instalacion_factory, device_factory):
  norte = location_factory(name="Norte")
  sur = location_factory(name="Sur")
  pad1 = sector_factory(name="PAD1", location_id=norte.id)
  pad2 = sector_factory(name="PAD2", location_id=norte.id)
  pad3 = sector_factory(name="PAD3", location_id=sur.id)
  tablero = instalacion_factory(name="Tablero A", locacion_id=pad1.id)
  mcc = instalacion_factory(name="MCC", locacion_id=pad1.id)
  plc = device_factory("PLC-1", location_id=norte.id, sector_id=pad1.id, instalacion_id=tablero.id)
  return locals()


def _reload(db_session, model, obj_id):
  db_session.expire_all()
  return db_session.get(model, obj_id)


# ========== LOCACIONES ==========

def test_sectors_bulk_moves_and_describes(client, admin_headers, db_session, tree):
  ids = [tree["pad1"].id, tree["pad2"].id]
  r = client.patch(SECTORS_BULK, headers=admin_headers, json={
    "ids": ids, "location_id": tree["sur"].id, "description": "  Zona nueva  ",
  })
  assert r.status_code == 200, r.text
  assert r.json() == {"updated_count": 2, "updated_ids": ids, "skipped": []}
  for sector_id in ids:
    sector = _reload(db_session, Sector, sector_id)
    assert sector.location_id == tree["sur"].id
    assert sector.description == "Zona nueva"
  # el dispositivo de PAD1 acompana a su locacion
  assert _reload(db_session, Device, tree["plc"].id).location_id == tree["sur"].id


def test_sectors_bulk_omitted_fields_are_kept(client, admin_headers, db_session, tree):
  pad1 = tree["pad1"]
  pad1.description = "Original"
  db_session.commit()
  r = client.patch(SECTORS_BULK, headers=admin_headers, json={
    "ids": [pad1.id], "names": [{"id": pad1.id, "name": "Norte:PAD1"}],
  })
  assert r.json()["updated_count"] == 1
  sector = _reload(db_session, Sector, pad1.id)
  assert (sector.name, sector.location_id, sector.description) == ("Norte:PAD1", tree["norte"].id, "Original")


def test_sectors_bulk_empty_description_clears_it(client, admin_headers, db_session, tree):
  pad1 = tree["pad1"]
  pad1.description = "Borrar"
  db_session.commit()
  client.patch(SECTORS_BULK, headers=admin_headers, json={"ids": [pad1.id], "description": ""})
  assert _reload(db_session, Sector, pad1.id).description is None


def test_sectors_bulk_duplicate_name_is_skipped(client, admin_headers, db_session, tree):
  r = client.patch(SECTORS_BULK, headers=admin_headers, json={
    "ids": [tree["pad1"].id, tree["pad2"].id],
    "names": [{"id": tree["pad1"].id, "name": "PAD3"}, {"id": tree["pad2"].id, "name": "PAD2-B"}],
  })
  body = r.json()
  assert body["updated_ids"] == [tree["pad2"].id]
  assert body["skipped"] == [{"id": tree["pad1"].id, "reason": "Ya existe una locación con el nombre 'PAD3'"}]
  assert _reload(db_session, Sector, tree["pad1"].id).name == "PAD1"


def test_sectors_bulk_same_name_twice_in_batch(client, admin_headers, tree):
  r = client.patch(SECTORS_BULK, headers=admin_headers, json={
    "ids": [tree["pad1"].id, tree["pad2"].id],
    "names": [{"id": tree["pad1"].id, "name": "Igual"}, {"id": tree["pad2"].id, "name": "Igual"}],
  })
  body = r.json()
  assert body["updated_ids"] == [tree["pad1"].id]
  assert [s["id"] for s in body["skipped"]] == [tree["pad2"].id]


def test_sectors_bulk_missing_ids_are_skipped(client, admin_headers, tree):
  r = client.patch(SECTORS_BULK, headers=admin_headers, json={"ids": [tree["pad1"].id, 9999], "description": "x"})
  assert r.json()["skipped"] == [{"id": 9999, "reason": "No encontrada"}]


@pytest.mark.parametrize("body, status", [
  ({}, 400),
  ({"location_id": None}, 400),
  ({"location_id": 9999}, 404),
])
def test_sectors_bulk_rejects_invalid_requests(client, admin_headers, tree, body, status):
  r = client.patch(SECTORS_BULK, headers=admin_headers, json={"ids": [tree["pad1"].id], **body})
  assert r.status_code == status


def test_sectors_bulk_respects_location_access(
  client, db_session, regular_user, regular_headers, regular_operator, tree
):
  restrict_to_locations(db_session, regular_user, [tree["norte"].id])
  # no puede mover a una ubicacion ajena
  r = client.patch(SECTORS_BULK, headers=regular_headers, json={
    "ids": [tree["pad1"].id], "location_id": tree["sur"].id,
  })
  assert r.status_code == 403
  # las locaciones ajenas se saltean, las propias se actualizan
  r = client.patch(SECTORS_BULK, headers=regular_headers, json={
    "ids": [tree["pad1"].id, tree["pad3"].id], "description": "x",
  })
  body = r.json()
  assert body["updated_ids"] == [tree["pad1"].id]
  assert body["skipped"] == [{"id": tree["pad3"].id, "reason": "Sin acceso a la ubicacion actual"}]


def test_sectors_bulk_requires_location_manage(client, db_session, regular_user, regular_headers, seed_permissions, tree):
  assign_role(db_session, regular_user, seed_permissions["viewer"])
  r = client.patch(SECTORS_BULK, headers=regular_headers, json={"ids": [tree["pad1"].id], "description": "x"})
  assert r.status_code == 403


def test_single_sector_move_also_moves_devices(client, admin_headers, db_session, tree):
  r = client.put(f"/api/locations/sectors/{tree['pad1'].id}", headers=admin_headers, json={"location_id": tree["sur"].id})
  assert r.status_code == 200
  assert _reload(db_session, Device, tree["plc"].id).location_id == tree["sur"].id


# ========== INSTALACIONES ==========

def test_instalaciones_bulk_moves_renames_and_drags_devices(client, admin_headers, db_session, tree):
  ids = [tree["tablero"].id, tree["mcc"].id]
  r = client.patch(INST_BULK, headers=admin_headers, json={
    "ids": ids,
    "locacion_id": tree["pad3"].id,
    "names": [{"id": tree["tablero"].id, "name": "PS-Tablero A"}, {"id": tree["mcc"].id, "name": "PS-MCC"}],
  })
  assert r.status_code == 200, r.text
  assert r.json()["updated_ids"] == ids
  assert _reload(db_session, Instalacion, tree["tablero"].id).name == "PS-Tablero A"
  assert _reload(db_session, Instalacion, tree["mcc"].id).locacion_id == tree["pad3"].id
  device = _reload(db_session, Device, tree["plc"].id)
  assert (device.sector_id, device.location_id) == (tree["pad3"].id, tree["sur"].id)


def test_instalaciones_bulk_description_only(client, admin_headers, db_session, tree):
  r = client.patch(INST_BULK, headers=admin_headers, json={"ids": [tree["mcc"].id], "description": "Motores"})
  assert r.json()["updated_count"] == 1
  inst = _reload(db_session, Instalacion, tree["mcc"].id)
  assert (inst.description, inst.locacion_id) == ("Motores", tree["pad1"].id)
  # el dispositivo no se toca si la instalacion no se movio
  assert _reload(db_session, Device, tree["plc"].id).sector_id == tree["pad1"].id


@pytest.mark.parametrize("body, status", [
  ({}, 400),
  ({"locacion_id": None}, 400),
  ({"locacion_id": 9999}, 404),
])
def test_instalaciones_bulk_rejects_invalid_requests(client, admin_headers, tree, body, status):
  r = client.patch(INST_BULK, headers=admin_headers, json={"ids": [tree["mcc"].id], **body})
  assert r.status_code == status


def test_instalaciones_bulk_respects_location_access(
  client, db_session, regular_user, regular_headers, regular_operator, tree
):
  restrict_to_locations(db_session, regular_user, [tree["sur"].id])
  r = client.patch(INST_BULK, headers=regular_headers, json={"ids": [tree["mcc"].id], "locacion_id": tree["pad1"].id})
  assert r.status_code == 403
  r = client.patch(INST_BULK, headers=regular_headers, json={"ids": [tree["mcc"].id], "description": "x"})
  assert r.json()["skipped"] == [{"id": tree["mcc"].id, "reason": "Sin acceso a la ubicacion actual"}]


def test_single_instalacion_move_also_moves_devices(client, admin_headers, db_session, tree):
  r = client.put(
    f"/api/locations/instalaciones/{tree['tablero'].id}", headers=admin_headers, json={"locacion_id": tree["pad3"].id}
  )
  assert r.status_code == 200
  device = _reload(db_session, Device, tree["plc"].id)
  assert (device.sector_id, device.location_id) == (tree["pad3"].id, tree["sur"].id)


def test_rename_only_ignores_rows_whose_name_does_not_change(client, admin_headers, tree):
  r = client.patch(SECTORS_BULK, headers=admin_headers, json={
    "ids": [tree["pad1"].id, tree["pad2"].id], "names": [{"id": tree["pad1"].id, "name": "PAD1-B"}],
  })
  assert r.json() == {"updated_count": 1, "updated_ids": [tree["pad1"].id], "skipped": []}
  r = client.patch(INST_BULK, headers=admin_headers, json={
    "ids": [tree["mcc"].id, tree["tablero"].id], "names": [{"id": tree["mcc"].id, "name": "MCC-1"}],
  })
  assert r.json()["updated_ids"] == [tree["mcc"].id]
