from app.core.security import create_access_token, create_refresh_token
from tests.conftest import token_data


def test_login_success(client, admin_user):
  response = client.post(
    "/api/auth/login",
    data={"username": admin_user.username, "password": "AdminPass123!"},
  )
  assert response.status_code == 200
  body = response.json()
  assert "access_token" in body
  assert "refresh_token" in body
  assert body["token_type"] == "bearer"


def test_login_wrong_password(client, admin_user):
  response = client.post(
    "/api/auth/login",
    data={"username": admin_user.username, "password": "wrong-password"},
  )
  assert response.status_code == 401


def test_login_nonexistent_user(client):
  response = client.post(
    "/api/auth/login",
    data={"username": "nobody", "password": "whatever"},
  )
  assert response.status_code == 401


def test_login_rate_limited_after_too_many_attempts(client, admin_user):
  statuses = []
  for _ in range(12):
    r = client.post(
      "/api/auth/login",
      data={"username": admin_user.username, "password": "wrong-password"},
    )
    statuses.append(r.status_code)
  assert statuses[:10] == [401] * 10
  assert statuses[10] == 429
  assert statuses[11] == 429


def test_refresh_token_issues_new_access_token(client, regular_user):
  refresh_token = create_refresh_token(data=token_data(regular_user.id))
  response = client.post(
    "/api/auth/refresh",
    data={"refresh_token": refresh_token},
  )
  assert response.status_code == 200
  assert "access_token" in response.json()


def test_protected_endpoint_without_token_is_rejected(client):
  response = client.get("/api/devices")
  assert response.status_code in (401, 403)


def test_protected_endpoint_with_invalid_token_is_rejected(client):
  response = client.get("/api/devices", headers={"Authorization": "Bearer not-a-real-token"})
  assert response.status_code == 401


def test_protected_endpoint_with_valid_token_succeeds(client, regular_headers):
  response = client.get("/api/devices", headers=regular_headers)
  assert response.status_code == 200
