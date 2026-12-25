from app.core.security import (
  derive_fernet_key,
  derive_fernet_key_legacy,
  encrypt_sensitive_data,
  decrypt_sensitive_data,
)
from app.core.tenancy import decrypt_for_tenant


def test_encrypt_decrypt_round_trip():
  ciphertext = encrypt_sensitive_data("MySecretPassword123")
  assert ciphertext != "MySecretPassword123"
  assert decrypt_sensitive_data(ciphertext) == "MySecretPassword123"


def test_new_key_derivation_uses_full_32_bytes_regardless_of_passphrase_length():
  short_key = derive_fernet_key("abc")
  long_key = derive_fernet_key("a" * 100)
  assert len(short_key) == 44  # base64 de 32 bytes
  assert len(long_key) == 44
  assert short_key != long_key


def test_legacy_and_new_derivation_produce_different_keys_for_same_passphrase():
  """Confirma que el cambio de derivacion es real (no es un no-op) — por
  eso hace falta el script de migracion para las credenciales viejas."""
  passphrase = "your-encryption-key-32-bytes-long"
  assert derive_fernet_key(passphrase) != derive_fernet_key_legacy(passphrase)


def test_reveal_credential_with_corrupted_ciphertext_raises_instead_of_leaking_raw_blob(
  client, admin_headers, device_factory, db_session
):
  from app.models.user import Credential

  device = device_factory(name="Corrupto")
  credential = Credential(device_id=device.id, username="admin", password="esto-no-es-un-token-fernet-valido")
  db_session.add(credential)
  db_session.commit()
  db_session.refresh(credential)

  response = client.get(f"/api/devices/credentials/{credential.id}/reveal", headers=admin_headers)
  assert response.status_code == 500
  # el blob corrupto nunca debe aparecer en la respuesta como si fuera la password real
  assert "esto-no-es-un-token-fernet-valido" not in response.text


def test_add_credential_stores_encrypted_not_plaintext(
  client, admin_headers, device_factory, db_session
):
  from app.models.user import Credential

  device = device_factory(name="AlmacenaCifrado")
  response = client.post(
    f"/api/devices/{device.id}/credentials",
    headers=admin_headers,
    json={"username": "admin", "password": "PasswordEnTextoClaro", "description": ""},
  )
  assert response.status_code == 201

  stored = db_session.query(Credential).filter(Credential.device_id == device.id).first()
  assert stored.password != "PasswordEnTextoClaro"
  assert decrypt_for_tenant(db_session, stored.password) == "PasswordEnTextoClaro"
