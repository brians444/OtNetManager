"""Gestion de usuarios y ciclo de vida de tokens (login/rate-limit ya estan
en test_auth.py)."""
import pytest

from app.core.security import create_access_token, create_refresh_token
from app.models.tenant import TenantMembership
from tests.conftest import token_data

NEW_USER = {"username": "operador1", "email": "op1@test.com", "password": "ClaveSegura1"}


def _login(client, username, password):
  return client.post("/api/auth/login", data={"username": username, "password": password})


# ========== REGISTRO Y LISTADO ==========

def test_admin_registers_user_who_can_then_log_in(client, admin_headers):
  created = client.post("/api/auth/register", headers=admin_headers, json=NEW_USER)
  assert created.status_code == 201
  body = created.json()
  assert body["is_admin"] is False
  assert "password" not in body and "hashed_password" not in body

  assert _login(client, "operador1", "ClaveSegura1").status_code == 200
  usernames = [u["username"] for u in client.get("/api/auth/users", headers=admin_headers).json()]
  assert "operador1" in usernames


def test_register_rejects_duplicates_and_weak_input(client, admin_headers, regular_user):
  dup_user = {**NEW_USER, "username": regular_user.username}
  assert client.post("/api/auth/register", headers=admin_headers, json=dup_user).status_code == 400
  dup_mail = {**NEW_USER, "email": regular_user.email}
  assert client.post("/api/auth/register", headers=admin_headers, json=dup_mail).status_code == 400
  short = {**NEW_USER, "password": "corta"}
  assert client.post("/api/auth/register", headers=admin_headers, json=short).status_code == 422
  bad_mail = {**NEW_USER, "email": "no-es-mail"}
  assert client.post("/api/auth/register", headers=admin_headers, json=bad_mail).status_code == 422


def test_register_is_admin_only(client, regular_headers):
  assert client.post("/api/auth/register", headers=regular_headers, json=NEW_USER).status_code == 403


# ========== EDICION ==========

def test_user_edits_own_profile_and_password(client, regular_user, regular_headers):
  response = client.put(
    f"/api/auth/users/{regular_user.id}", headers=regular_headers,
    json={"email": "nuevo@test.com", "password": "OtraClave123"},
  )
  assert response.status_code == 200
  assert response.json()["email"] == "nuevo@test.com"
  assert _login(client, regular_user.username, "OtraClave123").status_code == 200
  assert _login(client, regular_user.username, "UserPass123!").status_code == 401


def test_user_cannot_edit_others_or_escalate(client, admin_user, regular_user, regular_headers):
  assert client.put(
    f"/api/auth/users/{admin_user.id}", headers=regular_headers, json={"email": "x@test.com"}
  ).status_code == 403
  assert client.put(
    f"/api/auth/users/{regular_user.id}", headers=regular_headers, json={"is_admin": True}
  ).status_code == 403
  assert client.put(
    f"/api/auth/users/{regular_user.id}", headers=regular_headers, json={"is_active": False}
  ).status_code == 403


def test_admin_deactivates_user_and_blocks_access(client, admin_headers, regular_user, regular_headers):
  response = client.put(
    f"/api/auth/users/{regular_user.id}", headers=admin_headers, json={"is_active": False}
  )
  assert response.json()["is_active"] is False
  assert client.get("/api/devices", headers=regular_headers).status_code == 400  # "Inactive user"


def test_update_rejects_taken_username_or_email(client, admin_headers, admin_user, regular_user):
  url = f"/api/auth/users/{regular_user.id}"
  assert client.put(url, headers=admin_headers, json={"username": admin_user.username}).status_code == 400
  assert client.put(url, headers=admin_headers, json={"email": admin_user.email}).status_code == 400
  assert client.put("/api/auth/users/999", headers=admin_headers, json={"email": "a@b.com"}).status_code == 404


# ========== BORRADO ==========

def test_admin_deletes_user_but_not_self(client, admin_headers, admin_user, regular_user):
  assert client.delete(f"/api/auth/users/{admin_user.id}", headers=admin_headers).status_code == 400
  url = f"/api/auth/users/{regular_user.id}"
  assert client.delete(url, headers=admin_headers).status_code == 204
  assert client.delete(url, headers=admin_headers).status_code == 404


def test_delete_user_is_admin_only(client, admin_user, regular_headers):
  assert client.delete(f"/api/auth/users/{admin_user.id}", headers=regular_headers).status_code == 403


# ========== /me Y TOKENS ==========

def test_me_returns_current_user_without_password_hash(client, regular_user, regular_headers):
  body = client.get("/api/auth/me", headers=regular_headers).json()
  assert body["username"] == regular_user.username
  assert "hashed_password" not in body


def test_refresh_rejects_invalid_tokens(client, regular_user):
  assert client.post("/api/auth/refresh", data={"refresh_token": "basura"}).status_code == 401
  no_sub = create_refresh_token(data={})
  assert client.post("/api/auth/refresh", data={"refresh_token": no_sub}).status_code == 401
  ghost = create_refresh_token(data=token_data(9999))
  assert client.post("/api/auth/refresh", data={"refresh_token": ghost}).status_code == 401


def test_token_for_deleted_user_is_rejected(client, db_session, regular_user, regular_headers):
  db_session.delete(regular_user)
  db_session.commit()
  assert client.get("/api/devices", headers=regular_headers).status_code == 401


def test_refresh_token_is_not_accepted_as_access_token(client, regular_user):
  refresh = create_refresh_token(data=token_data(regular_user.id))
  response = client.get("/api/devices", headers={"Authorization": f"Bearer {refresh}"})
  assert response.status_code == 401


def test_refresh_rejected_for_inactive_user(client, db_session, regular_user):
  db_session.query(TenantMembership).filter_by(user_id=regular_user.id).one().is_active = False
  db_session.commit()
  refresh = create_refresh_token(data=token_data(regular_user.id))
  assert client.post("/api/auth/refresh", data={"refresh_token": refresh}).status_code == 401


def test_expired_access_token_is_rejected(client, regular_user):
  from datetime import timedelta

  expired = create_access_token(data=token_data(regular_user.id), expires_delta=timedelta(seconds=-1))
  assert client.get("/api/devices", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_access_token_is_not_accepted_for_refresh(client, regular_user):
  access = create_access_token(data=token_data(regular_user.id))
  assert client.post("/api/auth/refresh", data={"refresh_token": access}).status_code == 401


def test_refreshed_tokens_keep_their_types(client, regular_user):
  refresh = create_refresh_token(data=token_data(regular_user.id))
  body = client.post("/api/auth/refresh", data={"refresh_token": refresh}).json()
  assert client.get("/api/devices", headers={"Authorization": f"Bearer {body['access_token']}"}).status_code == 200
  assert client.post("/api/auth/refresh", data={"refresh_token": body["refresh_token"]}).status_code == 200


def test_legacy_token_without_type_is_rejected(client, regular_user):
  from jose import jwt
  from datetime import datetime, timedelta, timezone
  from app.core.config import settings

  legacy = jwt.encode(
    {**token_data(regular_user.id), "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
    settings.security.jwt.secret_key, algorithm=settings.security.jwt.algorithm,
  )
  assert client.get("/api/devices", headers={"Authorization": f"Bearer {legacy}"}).status_code == 401


def test_internal_domain_emails_are_accepted(client, admin_headers):
  """Dominios internos (.local, localhost) son habituales en redes OT."""
  created = client.post(
    "/api/auth/register", headers=admin_headers,
    json={**NEW_USER, "email": "Operador@Planta.LOCAL"},
  )
  assert created.status_code == 201
  assert created.json()["email"] == "Operador@planta.local"
  assert _login(client, NEW_USER["username"], NEW_USER["password"]).status_code == 200


def test_me_does_not_fail_on_legacy_stored_email(client, db_session, regular_user, regular_headers):
  """Un email guardado por fuera de la API (create_admin.py) no puede dejar /me
  en 500: el frontend no deja entrar a la app si /me falla."""
  regular_user.email = "admin@demo.local"
  db_session.commit()
  response = client.get("/api/auth/me", headers=regular_headers)
  assert response.status_code == 200
  assert response.json()["email"] == "admin@demo.local"
  assert client.get("/api/auth/users", headers=regular_headers).status_code in (200, 403)
