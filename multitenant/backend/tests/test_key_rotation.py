"""Rotacion de la clave maestra y deteccion de claves
debiles (la de install.bat en PowerShell 5.1 era 32 bytes en cero)."""
import base64

import pytest
from cryptography.fernet import Fernet

from app.core.security import ZERO_BYTES_KEY, derive_fernet_key, is_weak_encryption_key
from app.core.tenancy import set_context
from app.models.tenant import Tenant
from app.utils.key_rotation import KeyRotationError, read_encryption_key, rotate_encryption_key

CONFIG = """database:
  type: sqlite
  name: ipcontroller

security:
  jwt:
    secret_key: "jwt-secreto"
    algorithm: "HS256"
  encryption:
    key: "{key}"

server:
  port: 8006
"""


def test_zero_bytes_key_is_what_powershell_51_produced():
  assert ZERO_BYTES_KEY == base64.b64encode(bytes(32)).decode()
  assert is_weak_encryption_key(ZERO_BYTES_KEY)
  assert is_weak_encryption_key("your-encryption-key-32-bytes-long")
  assert is_weak_encryption_key("")
  assert not is_weak_encryption_key("x9Jr2-una-clave-aleatoria-de-verdad")


@pytest.fixture()
def setup(tmp_path, db_session):
  """Dos tenants cuyas claves estan cifradas con la maestra debil."""
  config = tmp_path / "config.yaml"
  config.write_text(CONFIG.format(key=ZERO_BYTES_KEY), encoding="utf-8")
  old = Fernet(derive_fernet_key(ZERO_BYTES_KEY))
  set_context(db_session)
  db_session.query(Tenant).one().data_key = old.encrypt(b"clave-1").decode()
  db_session.add(Tenant(name="Otra", data_key=old.encrypt(b"clave-2").decode()))
  db_session.commit()
  return config


def test_rotation_reencrypts_tenant_keys_and_updates_config(db_session, setup):
  assert rotate_encryption_key(db_session, setup, new_key="clave-nueva-123") == 2

  text = setup.read_text(encoding="utf-8")
  assert read_encryption_key(text) == "clave-nueva-123"
  assert 'secret_key: "jwt-secreto"' in text  # el resto del config no se toca

  new = Fernet(derive_fernet_key("clave-nueva-123"))
  keys = sorted(new.decrypt(t.data_key.encode()).decode() for t in db_session.query(Tenant))
  assert keys == ["clave-1", "clave-2"]
  backups = list(setup.parent.glob("config_pre-rotation_*.yaml"))
  assert len(backups) == 1 and ZERO_BYTES_KEY in backups[0].read_text(encoding="utf-8")


def test_rotation_generates_a_random_key_by_default(db_session, setup):
  rotate_encryption_key(db_session, setup)
  new_key = read_encryption_key(setup.read_text(encoding="utf-8"))
  assert not is_weak_encryption_key(new_key) and len(new_key) >= 40


def test_rotation_is_all_or_nothing(db_session, setup):
  foreign = Fernet(derive_fernet_key("otra-clave")).encrypt(b"x").decode()
  db_session.add(Tenant(name="Ajena", data_key=foreign))
  db_session.commit()
  before = sorted(t.data_key for t in db_session.query(Tenant))

  with pytest.raises(KeyRotationError):
    rotate_encryption_key(db_session, setup, new_key="clave-nueva-123")

  assert read_encryption_key(setup.read_text(encoding="utf-8")) == ZERO_BYTES_KEY
  assert sorted(t.data_key for t in db_session.query(Tenant)) == before
  assert not list(setup.parent.glob("config_pre-rotation_*.yaml"))


def test_read_key_without_quotes_and_missing(tmp_path):
  assert read_encryption_key("security:\n  encryption:\n    key: abc123\n") == "abc123"
  with pytest.raises(KeyRotationError):
    read_encryption_key("security:\n  jwt:\n    secret_key: x\n")
