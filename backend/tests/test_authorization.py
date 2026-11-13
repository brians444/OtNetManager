from tests.conftest import assign_role


def test_list_users_blocked_for_non_admin(client, regular_headers):
  response = client.get("/api/auth/users", headers=regular_headers)
  assert response.status_code == 403


def test_list_users_allowed_for_admin(client, admin_headers, regular_user):
  response = client.get("/api/auth/users", headers=admin_headers)
  assert response.status_code == 200
  usernames = [u["username"] for u in response.json()]
  assert regular_user.username in usernames


def test_reveal_credential_blocked_without_permission(
  client, regular_headers, device_factory, credential_factory
):
  device = device_factory(name="PLC1")
  credential = credential_factory(device.id, password="RealPassword1")
  response = client.get(f"/api/devices/credentials/{credential.id}/reveal", headers=regular_headers)
  assert response.status_code == 403


def test_reveal_credential_allowed_with_credential_view_permission(
  client, db_session, regular_user, regular_headers, device_factory, credential_factory, seed_permissions
):
  assign_role(db_session, regular_user, seed_permissions["operator"])  # operator tiene credential_view
  device = device_factory(name="PLC2")
  credential = credential_factory(device.id, password="RealPassword2")
  response = client.get(f"/api/devices/credentials/{credential.id}/reveal", headers=regular_headers)
  assert response.status_code == 200
  assert response.json()["password"] == "RealPassword2"


def test_add_credential_blocked_for_viewer_role(
  client, db_session, regular_user, regular_headers, device_factory, seed_permissions
):
  # viewer no tiene credential_manage ni credential_view
  assign_role(db_session, regular_user, seed_permissions["viewer"])
  device = device_factory(name="PLC3")
  response = client.post(
    f"/api/devices/{device.id}/credentials",
    headers=regular_headers,
    json={"username": "admin", "password": "pw", "description": ""},
  )
  assert response.status_code == 403


def test_add_credential_allowed_with_credential_manage_permission(
  client, db_session, regular_user, regular_headers, device_factory, seed_permissions
):
  assign_role(db_session, regular_user, seed_permissions["admin"])  # admin role tiene credential_manage
  device = device_factory(name="PLC4")
  response = client.post(
    f"/api/devices/{device.id}/credentials",
    headers=regular_headers,
    json={"username": "admin", "password": "pw", "description": ""},
  )
  assert response.status_code == 201


def test_delete_credential_blocked_without_permission(
  client, regular_headers, device_factory, credential_factory
):
  device = device_factory(name="PLC5")
  credential = credential_factory(device.id)
  response = client.delete(f"/api/devices/credentials/{credential.id}", headers=regular_headers)
  assert response.status_code == 403


def test_admin_flag_bypasses_permission_checks(
  client, admin_headers, device_factory, credential_factory
):
  """is_admin es un bypass total de permisos (deps.get_user_permissions)."""
  device = device_factory(name="PLC6")
  credential = credential_factory(device.id, password="AdminCanSeeThis")
  response = client.get(f"/api/devices/credentials/{credential.id}/reveal", headers=admin_headers)
  assert response.status_code == 200
  assert response.json()["password"] == "AdminCanSeeThis"


def test_location_scoped_user_cannot_see_device_outside_allowed_locations(
  client, db_session, regular_user, regular_headers, location_factory, device_factory
):
  from app.models.permissions import user_locations

  allowed_location = location_factory(name="FDP")
  other_location = location_factory(name="LBAS")
  db_session.execute(
    user_locations.insert().values(user_id=regular_user.id, location_id=allowed_location.id)
  )
  db_session.commit()

  visible_device = device_factory(name="VisibleDevice", location_id=allowed_location.id)
  hidden_device = device_factory(name="HiddenDevice", location_id=other_location.id)

  response = client.get("/api/devices", headers=regular_headers)
  assert response.status_code == 200
  names = [d["name"] for d in response.json()]
  assert visible_device.name in names
  assert hidden_device.name not in names

  response_single = client.get(f"/api/devices/{hidden_device.id}", headers=regular_headers)
  assert response_single.status_code == 403
