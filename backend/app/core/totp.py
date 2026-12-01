"""TOTP (RFC 6238) con la libreria estandar: codigos de 6 digitos cada 30 s,
compatibles con Google Authenticator, Microsoft Authenticator, etc. Funciona
sin internet, igual que el resto de la aplicacion."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from typing import Optional
from urllib.parse import quote, urlencode

DIGITS = 6
PERIOD = 30
# Pasos de 30 s aceptados antes y despues del actual: tolera relojes
# desfasados hasta ~30 s entre el servidor y el telefono.
VALID_WINDOW = 1
ISSUER = "OT Network Manager"


def generate_secret() -> str:
  """Secreto de 160 bits en base32 (lo que escanean las apps)."""
  return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _b32decode(secret: str) -> bytes:
  normalized = secret.replace(" ", "").upper()
  return base64.b32decode(normalized + "=" * (-len(normalized) % 8))


def code_at(secret: str, step: int) -> str:
  digest = hmac.new(_b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
  offset = digest[-1] & 0x0F
  value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
  return str(value % 10 ** DIGITS).zfill(DIGITS)


def current_step(now: Optional[float] = None) -> int:
  return int((time.time() if now is None else now) // PERIOD)


def verify(
  secret: str, code: str, last_step: Optional[int] = None, now: Optional[float] = None
) -> Optional[int]:
  """Devuelve el paso en que coincidio el codigo, o None. Un paso igual o
  anterior a last_step se rechaza: cada codigo sirve una sola vez."""
  code = (code or "").replace(" ", "")
  if len(code) != DIGITS or not code.isdigit():
    return None
  step = current_step(now)
  for candidate in range(step - VALID_WINDOW, step + VALID_WINDOW + 1):
    if last_step is not None and candidate <= last_step:
      continue
    if hmac.compare_digest(code_at(secret, candidate), code):
      return candidate
  return None


def provisioning_uri(secret: str, account: str) -> str:
  """otpauth:// para el QR."""
  label = quote(f"{ISSUER}:{account}")
  params = urlencode({"secret": secret, "issuer": ISSUER, "digits": DIGITS, "period": PERIOD})
  return f"otpauth://totp/{label}?{params}"
