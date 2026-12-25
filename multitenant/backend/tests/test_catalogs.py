"""Tipos de activo y niveles de red: CRUD basico (los duplicados de nombre
ya estan cubiertos en test_locations.py)."""
import pytest

from tests.conftest import NO_AUTH_STATUSES

CATALOGS = [
  ("/api/asset-types", "asset_type_factory"),
  ("/api/network-levels", "network_level_factory"),
]


@pytest.mark.parametrize("base_url,factory_name", CATALOGS)
def test_catalog_crud_roundtrip(client, admin_headers, base_url, factory_name):
  created = client.post(
    base_url, headers=admin_headers, json={"name": "PLC", "description": "Controlador"}
  )
  assert created.status_code == 201
  item_id = created.json()["id"]

  listed = client.get(base_url, headers=admin_headers)
  assert [i["name"] for i in listed.json()] == ["PLC"]

  got = client.get(f"{base_url}/{item_id}", headers=admin_headers)
  assert got.json()["description"] == "Controlador"

  updated = client.put(
    f"{base_url}/{item_id}", headers=admin_headers, json={"description": "Otro"}
  )
  assert updated.status_code == 200
  assert updated.json()["name"] == "PLC"  # update parcial: no pisa el nombre
  assert updated.json()["description"] == "Otro"

  deleted = client.delete(f"{base_url}/{item_id}", headers=admin_headers)
  assert deleted.status_code == 204
  assert client.get(f"{base_url}/{item_id}", headers=admin_headers).status_code == 404


@pytest.mark.parametrize("base_url,factory_name", CATALOGS)
def test_catalog_missing_ids_return_404(client, admin_headers, base_url, factory_name):
  assert client.get(f"{base_url}/999", headers=admin_headers).status_code == 404
  assert client.put(
    f"{base_url}/999", headers=admin_headers, json={"name": "X"}
  ).status_code == 404
  assert client.delete(f"{base_url}/999", headers=admin_headers).status_code == 404


@pytest.mark.parametrize("base_url,factory_name", CATALOGS)
def test_catalog_requires_authentication(client, base_url, factory_name):
  assert client.get(base_url).status_code in NO_AUTH_STATUSES
  assert client.post(base_url, json={"name": "X"}).status_code in NO_AUTH_STATUSES


@pytest.mark.parametrize("base_url,factory_name", CATALOGS)
def test_catalog_rejects_empty_name(client, admin_headers, base_url, factory_name):
  response = client.post(base_url, headers=admin_headers, json={"name": ""})
  assert response.status_code == 422


@pytest.mark.parametrize("base_url,factory_name", CATALOGS)
def test_catalog_write_blocked_for_non_admin(
  client, regular_headers, request, base_url, factory_name
):
  item = request.getfixturevalue(factory_name)("Nivel X")
  response = client.delete(f"{base_url}/{item.id}", headers=regular_headers)
  assert response.status_code == 403
