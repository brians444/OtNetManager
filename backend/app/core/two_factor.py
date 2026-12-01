"""Doble factor por usuario: alta, verificacion y baja del TOTP.

Perder el telefono nunca deja los datos inaccesibles: el TOTP solo protege el
login. Para recuperar el acceso, otro administrador lo resetea desde la web
(POST /api/auth/2fa/reset/{id}) o, sin ningun admin disponible, quien tenga
acceso al servidor corre reset-2fa.bat."""
from typing import Optional

from cryptography.fernet import InvalidToken
from fastapi import Request
from sqlalchemy.orm import Session

from app.core import totp
from app.core.security import decrypt_sensitive_data, encrypt_sensitive_data
from app.models.audit_log import AuditLog
from app.models.user import User


class TwoFactorUnavailable(Exception):
  """El secreto guardado no se puede descifrar (config.yaml con otra clave)."""


def start_setup(user: User) -> str:
  """Genera un secreto nuevo, pendiente hasta que se confirme con un codigo."""
  secret = totp.generate_secret()
  user.totp_secret = encrypt_sensitive_data(secret)
  user.totp_enabled = False
  user.totp_last_step = None
  return secret


def _secret(user: User) -> str:
  try:
    return decrypt_sensitive_data(user.totp_secret)
  except (InvalidToken, ValueError, TypeError) as exc:
    raise TwoFactorUnavailable() from exc


def check_code(user: User, code: str) -> bool:
  """Verifica el codigo contra el secreto del usuario (activo o pendiente) y,
  si coincide, lo marca como usado."""
  if not user.totp_secret:
    return False
  step = totp.verify(_secret(user), code, last_step=user.totp_last_step)
  if step is None:
    return False
  user.totp_last_step = step
  return True


def disable(user: User) -> None:
  user.totp_secret = None
  user.totp_enabled = False
  user.totp_last_step = None


def audit(
  db: Session,
  action: str,
  target: User,
  actor: Optional[User] = None,
  request: Optional[Request] = None,
  details: Optional[dict] = None,
) -> None:
  """Registro explicito en la auditoria (el middleware no distingue estas
  acciones de un CREATE generico). Sin actor: accion desde el servidor."""
  db.add(AuditLog(
    user_id=actor.id if actor else None,
    username=actor.username if actor else "servidor",
    action=action,
    resource_type="user",
    resource_id=target.id,
    resource_name=target.username,
    details=details,
    ip_address=request.client.host if request and request.client else None,
    user_agent=request.headers.get("user-agent", "")[:500] if request else None,
    http_method=request.method if request else None,
    endpoint=str(request.url.path) if request else None,
    status_code=200,
  ))
