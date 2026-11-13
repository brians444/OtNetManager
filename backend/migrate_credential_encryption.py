"""
Migra las credenciales de dispositivos cifradas con la derivacion de clave
VIEJA (relleno/truncado con ceros) a la derivacion NUEVA (SHA-256), despues
de rotar el encryption.key real en backend/config.yaml.

Es un script de un solo uso. Antes de correrlo:
  1. Hacer backup de ipcontroller.db.
  2. Ya tener el encryption.key NUEVO puesto en config.yaml (este script lee
     la clave nueva desde ahi mismo).
  3. Detener el backend.

Uso:
  cd backend
  python migrate_credential_encryption.py "<passphrase vieja de encryption.key>"

La passphrase vieja es el valor que tenia encryption.key en config.yaml
ANTES de rotarlo (el default de fabrica era:
your-encryption-key-32-bytes-long).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from cryptography.fernet import Fernet
from app.core.database import SessionLocal
from app.core.security import derive_fernet_key_legacy, get_encryption_key
from app.models.user import Credential


def main() -> None:
  if len(sys.argv) != 2:
    print('Uso: python migrate_credential_encryption.py "<passphrase vieja de encryption.key>"')
    sys.exit(1)

  old_passphrase = sys.argv[1]
  old_cipher = Fernet(derive_fernet_key_legacy(old_passphrase))
  new_cipher = Fernet(get_encryption_key())

  db = SessionLocal()
  try:
    credentials = db.query(Credential).all()
    if not credentials:
      print("No hay credenciales guardadas, nada para migrar.")
      return

    migrated = 0
    errors = []
    for cred in credentials:
      try:
        plaintext = old_cipher.decrypt(cred.password.encode())
      except Exception as e:
        errors.append(f"Credential id={cred.id}: no se pudo descifrar con la clave vieja ({e})")
        continue
      cred.password = new_cipher.encrypt(plaintext).decode()
      migrated += 1

    if errors:
      print("ERRORES - no se migro nada, revisar la passphrase vieja:")
      for e in errors:
        print(" -", e)
      db.rollback()
      sys.exit(1)

    db.commit()
    print(f"Migradas {migrated} credenciales a la nueva clave de cifrado.")
  finally:
    db.close()


if __name__ == "__main__":
  main()
