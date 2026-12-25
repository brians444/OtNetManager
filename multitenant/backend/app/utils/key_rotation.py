"""Rotacion de security.encryption.key, la clave maestra: vuelve a cifrar las
claves de los tenants y los secretos de doble factor, y guarda la nueva en
config.yaml. Las credenciales de los equipos no cambian: estan cifradas con la
clave de su tenant.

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
from app.models.tenant import Tenant
from app.models.user import User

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
  """Re-cifra las claves de los tenants y los secretos TOTP y escribe la clave
  nueva. La sesion no debe tener tenant, para ver a todos los usuarios. Todo o nada: si algun dato no se puede descifrar con la clave actual,
  no cambia nada. Devuelve cuantos tenants se actualizaron."""
  config_text = config_path.read_text(encoding="utf-8")
  old_key = read_encryption_key(config_text)
  new_key = new_key or secrets.token_urlsafe(32)
  old_cipher = Fernet(derive_fernet_key(old_key))
  new_cipher = Fernet(derive_fernet_key(new_key))

  tenants = db.query(Tenant).all()
  failed = []
  for tenant in tenants:
    try:
      plaintext = old_cipher.decrypt(tenant.data_key.encode())
    except InvalidToken:
      failed.append(tenant.name)
      continue
    tenant.data_key = new_cipher.encrypt(plaintext).decode()

  failed_users = []
  for user in db.query(User).filter(User.totp_secret.isnot(None)).all():
    try:
      plaintext = old_cipher.decrypt(user.totp_secret.encode())
    except InvalidToken:
      if user.totp_enabled:
        failed_users.append(user.username)
      else:
        user.totp_secret = None  # alta a medias que ya no sirve: se descarta
      continue
    user.totp_secret = new_cipher.encrypt(plaintext).decode()

  if failed or failed_users:
    db.rollback()
    problems = []
    if failed:
      problems.append(f"la clave de {', '.join(failed[:10])}")
    if failed_users:
      problems.append(
        f"el doble factor de {', '.join(failed_users[:10])} "
        "(se puede quitar con reset_2fa.py)"
      )
    raise KeyRotationError(
      f"No se pudo descifrar con la clave actual: {'; '.join(problems)}. "
      "No se cambio nada"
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
  return len(tenants)
