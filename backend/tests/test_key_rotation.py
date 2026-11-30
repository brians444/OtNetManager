"""Rotacion de la clave de cifrado de credenciales y deteccion de claves
debiles (la de install.bat en PowerShell 5.1 era 32 bytes en cero)."""
import base64

import pytest
from cryptography.fernet import Fernet

from app.core.security import ZERO_BYTES_KEY, derive_fernet_key, is_weak_encryption_key
from app.models.user import Credential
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
def setup(tmp_path, db_session, device_factory):
  config = tmp_path / "config.yaml"
  config.write_text(CONFIG.format(key=ZERO_BYTES_KEY), encoding="utf-8")
  old = Fernet(derive_fernet_key(ZERO_BYTES_KEY))
  device = device_factory(name="PLC-1")
  for secret in ("clave-1", "clave-2"):
    db_session.add(Credential(device_id=device.id, username="admin", password=old.encrypt(secret.encode()).decode()))
  db_session.commit()
  return config


def test_rotation_reencrypts_credentials_and_updates_config(db_session, setup):
  assert rotate_encryption_key(db_session, setup, new_key="clave-nueva-123") == 2

  text = setup.read_text(encoding="utf-8")
  assert read_encryption_key(text) == "clave-nueva-123"
  assert 'secret_key: "jwt-secreto"' in text  # el resto del config no se toca

  new = Fernet(derive_fernet_key("clave-nueva-123"))
  secrets = sorted(new.decrypt(c.password.encode()).decode() for c in db_session.query(Credential))
  assert secrets == ["clave-1", "clave-2"]
  backups = list(setup.parent.glob("config_pre-rotation_*.yaml"))
  assert len(backups) == 1 and ZERO_BYTES_KEY in backups[0].read_text(encoding="utf-8")


def test_rotation_generates_a_random_key_by_default(db_session, setup):
  rotate_encryption_key(db_session, setup)
  new_key = read_encryption_key(setup.read_text(encoding="utf-8"))
  assert not is_weak_encryption_key(new_key) and len(new_key) >= 40


def test_rotation_is_all_or_nothing(db_session, setup, device_factory):
  foreign = Fernet(derive_fernet_key("otra-clave")).encrypt(b"x").decode()
  db_session.add(Credential(device_id=device_factory(name="PLC-2").id, username="u", password=foreign))
  db_session.commit()
  before = sorted(c.password for c in db_session.query(Credential))

  with pytest.raises(KeyRotationError):
    rotate_encryption_key(db_session, setup, new_key="clave-nueva-123")

  assert read_encryption_key(setup.read_text(encoding="utf-8")) == ZERO_BYTES_KEY
  assert sorted(c.password for c in db_session.query(Credential)) == before
  assert not list(setup.parent.glob("config_pre-rotation_*.yaml"))


def test_read_key_without_quotes_and_missing(tmp_path):
  assert read_encryption_key("security:\n  encryption:\n    key: abc123\n") == "abc123"
  with pytest.raises(KeyRotationError):
    read_encryption_key("security:\n  jwt:\n    secret_key: x\n")
