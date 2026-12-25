"""Doble factor (TOTP): algoritmo, alta, login en dos pasos y las vias de
recuperacion (reset por otro admin y reset_2fa.py desde el servidor)."""
import base64

import pytest
from cryptography.fernet import Fernet

import reset_2fa
from app.core import totp
from app.core.security import (
  ZERO_BYTES_KEY, create_refresh_token, create_two_factor_token, derive_fernet_key,
)
from app.models.audit_log import AuditLog
from app.models.tenant import Tenant
from app.models.user import User
from app.utils.key_rotation import KeyRotationError, rotate_encryption_key
from tests.test_key_rotation import CONFIG

# RFC 6238, apendice B (SHA-1): el secreto ASCII "12345678901234567890"
RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()
# Cifrado con una clave que no es ni la de los tests ni la de la rotacion
OTHER = Fernet(derive_fernet_key("otra-clave-de-otra-instalacion"))


# ========== ALGORITMO ==========

@pytest.mark.parametrize("now, expected", [
  (59, "287082"),
  (1111111109, "081804"),
  (1234567890, "005924"),
  (20000000000, "353130"),
])
def test_totp_matches_rfc_6238_vectors(now, expected):
  assert totp.code_at(RFC_SECRET, totp.current_step(now)) == expected
  assert totp.verify(RFC_SECRET, expected, now=now) == totp.current_step(now)


def test_totp_accepts_one_step_of_clock_drift_only():
  now = 1234567890
  step = totp.current_step(now)
  for offset in (-1, 0, 1):
    assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step + offset), now=now) == step + offset
  for offset in (-2, 2):
    assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step + offset), now=now) is None


def test_totp_rejects_reused_and_malformed_codes():
  now = 1234567890
  step = totp.current_step(now)
  code = totp.code_at(RFC_SECRET, step)
  assert totp.verify(RFC_SECRET, code, last_step=step, now=now) is None
  assert totp.verify(RFC_SECRET, f"{code[:3]} {code[3:]}", now=now) == step  # con espacio
  for bad in ("", "12345", "1234567", "abcdef", None):
    assert totp.verify(RFC_SECRET, bad, now=now) is None


def test_generated_secret_and_uri():
  secret = totp.generate_secret()
  assert len(base64.b32decode(secret + "=" * (-len(secret) % 8))) == 20
  assert secret != totp.generate_secret()
  uri = totp.provisioning_uri(secret, "juan perez")
  assert uri.startswith("otpauth://totp/OT%20Network%20Manager%3Ajuan%20perez?")
  assert f"secret={secret}" in uri and "issuer=OT+Network+Manager" in uri


# ========== HELPERS ==========

def _next_code(db_session, user_id: int, secret: str) -> str:
  """Un codigo que el servidor todavia acepta (posterior al ultimo usado)."""
  db_session.expire_all()
  user = db_session.get(User, user_id)
  step = totp.current_step()
  if user.totp_last_step is not None:
    step = max(step, user.totp_last_step + 1)
  return totp.code_at(secret, step)


def _enroll(client, db_session, headers, user_id: int) -> str:
  setup = client.post("/api/auth/2fa/setup", headers=headers)
  assert setup.status_code == 200
  secret = setup.json()["secret"]
  enabled = client.post(
    "/api/auth/2fa/enable", headers=headers, json={"code": _next_code(db_session, user_id, secret)}
  )
  assert enabled.status_code == 200 and enabled.json()["totp_enabled"] is True
  return secret


def _login(client, username: str, password: str):
  return client.post("/api/auth/login", data={"username": username, "password": password})


def _actions(db_session, action: str) -> list:
  return db_session.query(AuditLog).filter(AuditLog.action == action).all()


# ========== ALTA Y LOGIN ==========

def test_login_without_two_factor_is_unchanged(client, admin_user):
  body = _login(client, "admin_test", "AdminPass123!").json()
  assert body["access_token"] and body["refresh_token"]
  assert body["two_factor_required"] is False


def test_setup_does_not_enable_until_confirmed(client, db_session, admin_user, admin_headers):
  setup = client.post("/api/auth/2fa/setup", headers=admin_headers).json()
  assert setup["otpauth_uri"].startswith("otpauth://totp/")

  db_session.expire_all()
  user = db_session.get(User, admin_user.id)
  assert user.totp_enabled is False
  assert user.totp_secret and setup["secret"] not in user.totp_secret  # guardado cifrado

  # Sin confirmar, el login sigue siendo solo con contrasena
  assert _login(client, "admin_test", "AdminPass123!").json()["access_token"]

  wrong = client.post("/api/auth/2fa/enable", headers=admin_headers, json={"code": "000000"})
  assert wrong.status_code == 400


def test_enable_requires_setup_first(client, admin_headers):
  response = client.post("/api/auth/2fa/enable", headers=admin_headers, json={"code": "123456"})
  assert response.status_code == 400


def test_two_step_login(client, db_session, admin_user, admin_headers):
  secret = _enroll(client, db_session, admin_headers, admin_user.id)
  assert len(_actions(db_session, "2FA_ENABLE")) == 1
  assert client.get("/api/auth/me", headers=admin_headers).json()["totp_enabled"] is True
  assert client.post("/api/auth/2fa/setup", headers=admin_headers).status_code == 400

  first = _login(client, "admin_test", "AdminPass123!").json()
  assert first["two_factor_required"] is True
  assert first["access_token"] is None and first["refresh_token"] is None

  code = _next_code(db_session, admin_user.id, secret)
  second = client.post(
    "/api/auth/login/2fa", json={"two_factor_token": first["two_factor_token"], "code": code}
  )
  assert second.status_code == 200
  tokens = second.json()
  assert client.get(
    "/api/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
  ).status_code == 200

  # El mismo codigo no sirve dos veces
  replay = client.post(
    "/api/auth/login/2fa", json={"two_factor_token": first["two_factor_token"], "code": code}
  )
  assert replay.status_code == 401


def test_two_factor_login_rejections(client, db_session, admin_user, admin_headers):
  secret = _enroll(client, db_session, admin_headers, admin_user.id)
  token = _login(client, "admin_test", "AdminPass123!").json()["two_factor_token"]

  wrong = client.post("/api/auth/login/2fa", json={"two_factor_token": token, "code": "000000"})
  assert wrong.status_code == 401

  # Otros tokens no sirven como paso intermedio
  code = _next_code(db_session, admin_user.id, secret)
  for other in (create_refresh_token({"sub": str(admin_user.id)}), "basura"):
    assert client.post(
      "/api/auth/login/2fa", json={"two_factor_token": other, "code": code}
    ).status_code == 401

  # Y el paso intermedio no sirve como sesion
  assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_two_factor_token_useless_for_user_without_two_factor(client, regular_user):
  token = create_two_factor_token(regular_user.id)
  response = client.post("/api/auth/login/2fa", json={"two_factor_token": token, "code": "123456"})
  assert response.status_code == 401


def test_undecryptable_secret_reports_recovery(client, db_session, admin_user, admin_headers):
  """config.yaml reemplazado por uno con otra clave: el login no da 500, avisa
  para que se resetee el doble factor."""
  _enroll(client, db_session, admin_headers, admin_user.id)
  user = db_session.get(User, admin_user.id)
  user.totp_secret = OTHER.encrypt(b"JBSWY3DPEHPK3PXP").decode()
  db_session.commit()

  token = _login(client, "admin_test", "AdminPass123!").json()["two_factor_token"]
  response = client.post("/api/auth/login/2fa", json={"two_factor_token": token, "code": "123456"})
  assert response.status_code == 409
  assert response.json()["detail"] == "two_factor_unavailable"


# ========== BAJA PROPIA ==========

def test_disable_requires_valid_code(client, db_session, regular_user, regular_headers):
  secret = _enroll(client, db_session, regular_headers, regular_user.id)
  assert client.post(
    "/api/auth/2fa/disable", headers=regular_headers, json={"code": "000000"}
  ).status_code == 400

  ok = client.post(
    "/api/auth/2fa/disable", headers=regular_headers,
    json={"code": _next_code(db_session, regular_user.id, secret)},
  )
  assert ok.status_code == 200 and ok.json()["totp_enabled"] is False
  assert len(_actions(db_session, "2FA_DISABLE")) == 1
  assert _login(client, "user_test", "UserPass123!").json()["access_token"]
  assert client.post(
    "/api/auth/2fa/disable", headers=regular_headers, json={"code": "123456"}
  ).status_code == 400


# ========== RECUPERACION: OTRO ADMIN ==========

def test_admin_resets_other_users_two_factor(
  client, db_session, admin_user, admin_headers, regular_user, regular_headers
):
  _enroll(client, db_session, regular_headers, regular_user.id)
  listed = {u["username"]: u for u in client.get("/api/auth/users", headers=admin_headers).json()}
  assert listed["user_test"]["totp_enabled"] is True
  assert listed["admin_test"]["totp_enabled"] is False

  reset = client.post(f"/api/auth/2fa/reset/{regular_user.id}", headers=admin_headers)
  assert reset.status_code == 200 and reset.json()["totp_enabled"] is False

  db_session.expire_all()
  user = db_session.get(User, regular_user.id)
  assert user.totp_secret is None
  assert _login(client, "user_test", "UserPass123!").json()["access_token"]

  entries = _actions(db_session, "2FA_RESET")
  assert len(entries) == 1
  assert entries[0].username == "admin_test" and entries[0].resource_name == "user_test"


def test_reset_restrictions(client, admin_user, admin_headers, regular_user, regular_headers):
  assert client.post(f"/api/auth/2fa/reset/{admin_user.id}", headers=regular_headers).status_code == 403
  assert client.post(f"/api/auth/2fa/reset/{admin_user.id}", headers=admin_headers).status_code == 400
  assert client.post("/api/auth/2fa/reset/9999", headers=admin_headers).status_code == 404


def test_two_factor_codes_are_redacted_in_audit(client, db_session, admin_user, admin_headers):
  """El middleware guarda el cuerpo de los POST a /api/auth/users/...: un
  codigo nunca debe quedar en la auditoria."""
  client.put(
    f"/api/auth/users/{admin_user.id}", headers=admin_headers,
    json={"email": "nuevo@planta.local", "code": "123456"},
  )
  entry = db_session.query(AuditLog).filter(AuditLog.resource_type == "user").first()
  assert entry.details["code"] == "***REDACTED***"


# ========== RECUPERACION: DESDE EL SERVIDOR ==========

def test_reset_2fa_cli(client, db_session, admin_user, admin_headers, capsys):
  _enroll(client, db_session, admin_headers, admin_user.id)

  assert reset_2fa.reset(db_session, "admin_test") is True
  db_session.expire_all()
  user = db_session.get(User, admin_user.id)
  assert user.totp_enabled is False and user.totp_secret is None
  entry = _actions(db_session, "2FA_RESET")[0]
  assert entry.username == "servidor" and entry.details == {"origen": "reset_2fa.py"}
  assert _login(client, "admin_test", "AdminPass123!").json()["access_token"]

  assert reset_2fa.reset(db_session, "no-existe") is False
  assert reset_2fa.reset(db_session, "admin_test") is True  # ya sin 2FA: no falla
  assert "no tiene doble factor" in capsys.readouterr().out


# ========== ROTACION DE LA CLAVE ==========

@pytest.fixture()
def weak_config(tmp_path, db_session):
  config = tmp_path / "config.yaml"
  config.write_text(CONFIG.format(key=ZERO_BYTES_KEY), encoding="utf-8")
  old = Fernet(derive_fernet_key(ZERO_BYTES_KEY))
  db_session.query(Tenant).one().data_key = old.encrypt(b"clave-del-tenant").decode()
  db_session.commit()
  return config, old


def test_rotation_reencrypts_totp_secrets(db_session, admin_user, weak_config):
  config, old = weak_config
  admin_user.totp_secret = old.encrypt(RFC_SECRET.encode()).decode()
  admin_user.totp_enabled = True
  db_session.commit()

  rotate_encryption_key(db_session, config, new_key="clave-nueva-123")
  new = Fernet(derive_fernet_key("clave-nueva-123"))
  db_session.expire_all()
  assert new.decrypt(db_session.get(User, admin_user.id).totp_secret.encode()).decode() == RFC_SECRET


def test_rotation_aborts_on_undecryptable_active_totp(db_session, admin_user, weak_config):
  config, _ = weak_config
  before = config.read_text(encoding="utf-8")
  admin_user.totp_secret = OTHER.encrypt(b"cifrado-con-otra-clave").decode()
  admin_user.totp_enabled = True
  db_session.commit()

  with pytest.raises(KeyRotationError, match="reset_2fa.py"):
    rotate_encryption_key(db_session, config, new_key="clave-nueva-123")
  assert config.read_text(encoding="utf-8") == before


def test_rotation_discards_undecryptable_pending_setup(db_session, admin_user, weak_config):
  config, _ = weak_config
  admin_user.totp_secret = OTHER.encrypt(b"alta-a-medias").decode()
  admin_user.totp_enabled = False
  db_session.commit()

  rotate_encryption_key(db_session, config, new_key="clave-nueva-123")
  db_session.expire_all()
  assert db_session.get(User, admin_user.id).totp_secret is None


# ========== OBLIGATORIO POR ROL ==========

@pytest.fixture()
def strict_role(client, db_session, admin_headers, seed_permissions, regular_user):
  """El rol operator exige doble factor y regular_user lo tiene."""
  from tests.conftest import assign_role

  role = seed_permissions["operator"]
  response = client.put(f"/api/roles/{role.id}", headers=admin_headers, json={"require_two_factor": True})
  assert response.status_code == 200 and response.json()["require_two_factor"] is True
  assign_role(db_session, regular_user, role)
  return role


def test_required_role_limits_user_to_setup(client, db_session, regular_user, regular_headers, strict_role):
  me = client.get("/api/auth/me", headers=regular_headers)
  assert me.status_code == 200
  assert me.json()["two_factor_required"] is True and me.json()["totp_enabled"] is False

  # hasta activarlo, el resto de la API responde 403 con un motivo reconocible
  blocked = client.get("/api/devices", headers=regular_headers)
  assert blocked.status_code == 403 and blocked.json()["detail"] == "two_factor_setup_required"

  _enroll(client, db_session, regular_headers, regular_user.id)
  assert client.get("/api/devices", headers=regular_headers).status_code == 200


def test_required_two_factor_cannot_be_disabled(client, db_session, regular_user, regular_headers, strict_role):
  secret = _enroll(client, db_session, regular_headers, regular_user.id)
  response = client.post(
    "/api/auth/2fa/disable", headers=regular_headers,
    json={"code": _next_code(db_session, regular_user.id, secret)},
  )
  assert response.status_code == 400 and response.json()["detail"] == "two_factor_required_by_role"


def test_reset_of_required_user_forces_new_enrollment(
  client, db_session, admin_headers, regular_user, regular_headers, strict_role
):
  """La recuperacion sigue funcionando: tras el reset entra con la contrasena
  y lo unico que puede hacer es volver a configurarlo."""
  _enroll(client, db_session, regular_headers, regular_user.id)
  assert client.post(f"/api/auth/2fa/reset/{regular_user.id}", headers=admin_headers).status_code == 200

  login = _login(client, "user_test", "UserPass123!").json()
  assert login["two_factor_required"] is False  # sin codigo: ya no tiene doble factor
  headers = {"Authorization": f"Bearer {login['access_token']}"}
  assert client.get("/api/devices", headers=headers).json()["detail"] == "two_factor_setup_required"
  _enroll(client, db_session, headers, regular_user.id)
  assert client.get("/api/devices", headers=headers).status_code == 200


def test_roles_without_flag_do_not_require_two_factor(client, db_session, seed_permissions, regular_user, regular_headers):
  from tests.conftest import assign_role

  assign_role(db_session, regular_user, seed_permissions["viewer"])
  assert client.get("/api/auth/me", headers=regular_headers).json()["two_factor_required"] is False
  assert client.get("/api/devices", headers=regular_headers).status_code == 200
