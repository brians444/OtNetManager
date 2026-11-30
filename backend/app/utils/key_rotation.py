"""Rotacion de security.encryption.key: vuelve a cifrar las credenciales de
los equipos con una clave nueva y la guarda en config.yaml.

La usa backend/rotate_encryption_key.py (a mano o desde install.bat al
actualizar una instalacion con clave debil)."""
import re
import secrets
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.core.security import derive_fernet_key
from app.models.user import Credential

# Linea "key: ..." dentro del bloque "encryption:" de config.yaml
_KEY_LINE = re.compile(r'(?m)^(\s*encryption:\s*\n\s+key:\s*)(["\']?)(.*?)\2\s*$')


class KeyRotationError(Exception):
  pass


def read_encryption_key(config_text: str) -> str:
  match = _KEY_LINE.search(config_text)
  if not match:
    raise KeyRotationError("No se encontro security.encryption.key en config.yaml")
  return match.group(3)


def _replace_key(config_text: str, new_key: str) -> str:
  return _KEY_LINE.sub(lambda m: f'{m.group(1)}"{new_key}"', config_text, count=1)


def rotate_encryption_key(
  db: Session, config_path: Path, new_key: Optional[str] = None
) -> int:
  """Re-cifra todas las credenciales y escribe la clave nueva. Todo o nada:
  si alguna credencial no se puede descifrar con la clave actual, no cambia
  nada. Devuelve cuantas credenciales se re-cifraron."""
  config_text = config_path.read_text(encoding="utf-8")
  old_key = read_encryption_key(config_text)
  new_key = new_key or secrets.token_urlsafe(32)
  old_cipher = Fernet(derive_fernet_key(old_key))
  new_cipher = Fernet(derive_fernet_key(new_key))

  credentials = db.query(Credential).all()
  failed = []
  for cred in credentials:
    try:
      plaintext = old_cipher.decrypt(cred.password.encode())
    except InvalidToken:
      failed.append(cred.id)
      continue
    cred.password = new_cipher.encrypt(plaintext).decode()
  if failed:
    db.rollback()
    raise KeyRotationError(
      f"{len(failed)} credencial(es) no se pudieron descifrar con la clave actual "
      f"(ids {failed[:10]}): no se cambio nada"
    )

  # config primero (con copia): si el commit falla, se restaura la copia
  backup = config_path.with_name(
    f"{config_path.stem}_pre-rotation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.yaml"
  )
  shutil.copy2(config_path, backup)
  config_path.write_text(_replace_key(config_text, new_key), encoding="utf-8")
  try:
    db.commit()
  except Exception:
    db.rollback()
    shutil.copy2(backup, config_path)
    raise
  return len(credentials)
