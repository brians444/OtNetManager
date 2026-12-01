from datetime import datetime, timedelta, timezone
from typing import Optional
from jose import JWTError, jwt
import bcrypt
from cryptography.fernet import Fernet
from .config import settings

def verify_password(plain_password: str, hashed_password: str) -> bool:
  return bcrypt.checkpw(plain_password.encode(), hashed_password.encode())

def get_password_hash(password: str) -> str:
  return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

# Claim "type": sin el, un refresh token (7 dias) seria aceptado como token
# de acceso en cualquier endpoint y el vencimiento corto no protegeria nada.
ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"
# Paso intermedio del login con doble factor: solo sirve para /login/2fa
TWO_FACTOR_TOKEN_TYPE = "2fa"
TWO_FACTOR_TOKEN_MINUTES = 5

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
  to_encode = {**data, "type": ACCESS_TOKEN_TYPE}
  if expires_delta:
    expire = datetime.now(timezone.utc) + expires_delta
  else:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.security.jwt.access_token_expire_minutes)
  to_encode.update({"exp": expire})
  encoded_jwt = jwt.encode(to_encode, settings.security.jwt.secret_key, algorithm=settings.security.jwt.algorithm)
  return encoded_jwt

def create_refresh_token(data: dict) -> str:
  to_encode = {**data, "type": REFRESH_TOKEN_TYPE}
  expire = datetime.now(timezone.utc) + timedelta(days=settings.security.jwt.refresh_token_expire_days)
  to_encode.update({"exp": expire})
  encoded_jwt = jwt.encode(to_encode, settings.security.jwt.secret_key, algorithm=settings.security.jwt.algorithm)
  return encoded_jwt

def create_two_factor_token(user_id: int) -> str:
  expire = datetime.now(timezone.utc) + timedelta(minutes=TWO_FACTOR_TOKEN_MINUTES)
  to_encode = {"sub": str(user_id), "type": TWO_FACTOR_TOKEN_TYPE, "exp": expire}
  return jwt.encode(to_encode, settings.security.jwt.secret_key, algorithm=settings.security.jwt.algorithm)

def decode_token(token: str, expected_type: Optional[str] = None) -> Optional[dict]:
  """Decodifica y valida el JWT. Con expected_type, ademas exige ese tipo de
  token (los emitidos antes de existir el claim no lo tienen y se rechazan)."""
  try:
    payload = jwt.decode(token, settings.security.jwt.secret_key, algorithms=[settings.security.jwt.algorithm])
  except JWTError:
    return None
  if expected_type is not None and payload.get("type") != expected_type:
    return None
  return payload

def derive_fernet_key(passphrase: str) -> bytes:
  """Deriva una clave Fernet valida (32 bytes, base64 url-safe) a partir de
  una passphrase de cualquier longitud, usando SHA-256 como KDF simple.
  A diferencia de rellenar/truncar la passphrase cruda, esto siempre produce
  32 bytes con entropia pareja sin importar el largo de la passphrase."""
  import base64
  import hashlib
  digest = hashlib.sha256(passphrase.encode()).digest()
  return base64.urlsafe_b64encode(digest)

def derive_fernet_key_legacy(passphrase: str) -> bytes:
  """Derivacion anterior (relleno/truncado con ceros). Solo para migrar
  datos cifrados antes del cambio a derive_fernet_key — ver
  backend/migrate_credential_encryption.py. No usar para datos nuevos."""
  import base64
  key = passphrase
  if len(key.encode()) < 32:
    key = key.ljust(32, '0')[:32]
  elif len(key.encode()) > 32:
    key = key[:32]
  key_bytes = key.encode()[:32].ljust(32, b'\0')
  return base64.urlsafe_b64encode(key_bytes)

# Claves de cifrado que no protegen nada: placeholders de fabrica y la que
# generaba install.bat en Windows PowerShell 5.1 (RandomNumberGenerator::Fill
# no existe ahi: el comando seguia y codificaba 32 bytes en cero, la misma
# clave en todas las instalaciones).
ZERO_BYTES_KEY = "A" * 43 + "="
WEAK_ENCRYPTION_KEYS = frozenset({
  "",
  ZERO_BYTES_KEY,
  "your-encryption-key-32-bytes-long",
  "CHANGE-ME-generate-a-random-encryption-passphrase",
})

def is_weak_encryption_key(passphrase: str) -> bool:
  return passphrase.strip() in WEAK_ENCRYPTION_KEYS

def get_encryption_key() -> bytes:
  return derive_fernet_key(settings.security.encryption.key)

cipher_suite = Fernet(get_encryption_key())

def encrypt_sensitive_data(data: str) -> str:
  return cipher_suite.encrypt(data.encode()).decode()

def decrypt_sensitive_data(encrypted_data: str) -> str:
  return cipher_suite.decrypt(encrypted_data.encode()).decode()
