def test_list_permissions_and_categories(client, regular_headers, seed_permissions):
  perms = client.get("/api/roles/permissions", headers=regular_headers).json()
  names = {p["name"] for p in perms}
  assert {"credential_view", "credential_manage"} <= names
  categories = client.get("/api/roles/permissions/categories", headers=regular_headers).json()
  assert len(categories) == len(set(categories)) > 0


def test_role_crud_admin_only(client, admin_headers, regular_headers, seed_permissions):
  perm_id = seed_permissions["credential_view"].id
  payload = {"name": "auditor", "description": "Solo lectura", "permission_ids": [perm_id]}

  assert client.post("/api/roles", headers=regular_headers, json=payload).status_code == 403

  created = client.post("/api/roles", headers=admin_headers, json=payload)
  assert created.status_code == 201
  role = created.json()
  assert [p["name"] for p in role["permissions"]] == ["credential_view"]

  assert client.post("/api/roles", headers=admin_headers, json=payload).status_code == 400  # duplicado

  updated = client.put(
    f"/api/roles/{role['id']}", headers=admin_headers, json={"permission_ids": []}
  )
  assert updated.json()["permissions"] == []
  assert updated.json()["name"] == "auditor"

  assert client.delete(f"/api/roles/{role['id']}", headers=admin_headers).status_code == 204
  assert client.get(f"/api/roles/{role['id']}", headers=admin_headers).status_code == 404


def test_system_roles_cannot_be_renamed_or_deleted(client, admin_headers, db_session, seed_permissions):
  from app.models.permissions import Role

  system_role = db_session.query(Role).filter(Role.is_system == 1).first()
  assert system_role is not None, "DEFAULT_ROLES deberia incluir al menos un rol de sistema"

  renamed = client.put(
    f"/api/roles/{system_role.id}", headers=admin_headers, json={"name": "otro-nombre"}
  )
  assert renamed.status_code == 400
  assert client.delete(f"/api/roles/{system_role.id}", headers=admin_headers).status_code == 400


def test_assign_roles_grants_effective_permissions(
  client, admin_headers, regular_headers, regular_user, seed_permissions
):
  operator = seed_permissions["operator"]
  response = client.put(
    f"/api/roles/users/{regular_user.id}/roles",
    headers=admin_headers,
    json={"role_ids": [operator.id, 9999]},  # un rol inexistente se ignora
  )
  assert response.status_code == 200
  assert [r["name"] for r in response.json()["roles"]] == ["operator"]

  mine = client.get("/api/roles/me/permissions", headers=regular_headers).json()
  assert "credential_view" in mine["permissions"]
  assert mine["is_admin"] is False

  effective = client.get(
    f"/api/roles/users/{regular_user.id}/permissions", headers=admin_headers
  ).json()
  assert set(effective["permissions"]) == set(mine["permissions"])

  # reasignar reemplaza (no suma)
  client.put(f"/api/roles/users/{regular_user.id}/roles", headers=admin_headers, json={"role_ids": []})
  assert client.get("/api/roles/me/permissions", headers=regular_headers).json()["permissions"] == []


def test_assign_roles_admin_only(client, regular_headers, regular_user, seed_permissions):
  response = client.put(
    f"/api/roles/users/{regular_user.id}/roles",
    headers=regular_headers,
    json={"role_ids": [seed_permissions["admin"].id]},
  )
  assert response.status_code == 403  # nadie se auto-promueve


def test_assign_locations_replaces_and_restricts(
  client, admin_headers, regular_headers, regular_user, location_factory, subnet_factory
):
  a = location_factory(name="A")
  b = location_factory(name="B")

  response = client.put(
    f"/api/roles/users/{regular_user.id}/locations",
    headers=admin_headers,
    json={"location_ids": [a.id, 9999]},
  )
  assert [l["name"] for l in response.json()["locations"]] == ["A"]

  replaced = client.put(
    f"/api/roles/users/{regular_user.id}/locations",
    headers=admin_headers,
    json={"location_ids": [b.id]},
  )
  assert [l["name"] for l in replaced.json()["locations"]] == ["B"]

  got = client.get(f"/api/roles/users/{regular_user.id}/locations", headers=admin_headers).json()
  assert [l["name"] for l in got["locations"]] == ["B"]

  assert client.put(
    f"/api/roles/users/{regular_user.id}/locations",
    headers=regular_headers,
    json={"location_ids": [a.id]},
  ).status_code == 403


def test_role_endpoints_missing_user(client, admin_headers):
  assert client.get("/api/roles/users/999/roles", headers=admin_headers).status_code == 404
  assert client.get("/api/roles/users/999/permissions", headers=admin_headers).status_code == 404
  assert client.get("/api/roles/users/999/locations", headers=admin_headers).status_code == 404
