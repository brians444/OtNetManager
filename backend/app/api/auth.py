from fastapi import APIRouter, Depends, Form, HTTPException, Request, status, Query
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from datetime import timedelta
from typing import List, Optional
from ..core.database import get_db
from ..crud.crud import get_user_by_username, get_user, get_user_by_email, create_user, get_users, delete_user
from ..schemas.schemas import (
  Token, UserCreate, UserUpdate, UserResponse, LoginResponse, TwoFactorLogin,
  TwoFactorCode, TwoFactorSetup,
)
from ..core.security import (
  create_access_token, create_refresh_token, verify_password, get_password_hash,
  create_two_factor_token, decode_token, TWO_FACTOR_TOKEN_TYPE,
)
from ..core.config import settings
from ..core.deps import get_current_active_user, get_current_admin_user
from ..core.rate_limit import limiter
from ..core import totp, two_factor
from ..core.two_factor import TwoFactorUnavailable

router = APIRouter()

# El frontend reconoce este detalle para explicar como recuperar el acceso
TWO_FACTOR_UNAVAILABLE = "two_factor_unavailable"


def _session_tokens(user) -> dict:
  access_token_expires = timedelta(minutes=settings.security.jwt.access_token_expire_minutes)
  access_token = create_access_token(
    data={"sub": str(user.id)}, expires_delta=access_token_expires
  )
  refresh_token = create_refresh_token(data={"sub": str(user.id)})
  return {
    "access_token": access_token,
    "refresh_token": refresh_token,
    "token_type": "bearer"
  }


def _check_code_or_raise(user, code: str) -> bool:
  try:
    return two_factor.check_code(user, code)
  except TwoFactorUnavailable:
    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=TWO_FACTOR_UNAVAILABLE)


@router.post("/login", response_model=LoginResponse)
@limiter.limit("10/minute")
def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
  user = get_user_by_username(db, username=form_data.username)
  if not user or not verify_password(form_data.password, user.hashed_password):
    raise HTTPException(
      status_code=status.HTTP_401_UNAUTHORIZED,
      detail="Incorrect username or password",
      headers={"WWW-Authenticate": "Bearer"},
    )
  if user.totp_enabled:
    # La contrasena es correcta, pero la sesion se entrega recien con el codigo
    return {
      "two_factor_required": True,
      "two_factor_token": create_two_factor_token(user.id),
    }
  return _session_tokens(user)


@router.post("/login/2fa", response_model=Token)
@limiter.limit("10/minute")
def login_two_factor(request: Request, body: TwoFactorLogin, db: Session = Depends(get_db)):
  invalid = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid two-factor code",
    headers={"WWW-Authenticate": "Bearer"},
  )
  payload = decode_token(body.two_factor_token, expected_type=TWO_FACTOR_TOKEN_TYPE)
  if payload is None or payload.get("sub") is None:
    raise invalid
  user = get_user(db, user_id=int(payload["sub"]))
  if user is None or not user.is_active or not user.totp_enabled:
    raise invalid
  if not _check_code_or_raise(user, body.code):
    raise invalid
  db.commit()  # guarda el paso usado: el mismo codigo no sirve dos veces
  return _session_tokens(user)


# ========== DOBLE FACTOR (propio) ==========

@router.post("/2fa/setup", response_model=TwoFactorSetup)
def setup_two_factor(
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user),
):
  """Genera el secreto para escanear. No activa nada hasta /2fa/enable."""
  if current_user.totp_enabled:
    raise HTTPException(status_code=400, detail="El doble factor ya está activo")
  secret = two_factor.start_setup(current_user)
  db.commit()
  return TwoFactorSetup(
    secret=secret, otpauth_uri=totp.provisioning_uri(secret, current_user.username)
  )


@router.post("/2fa/enable", response_model=UserResponse)
def enable_two_factor(
  request: Request,
  body: TwoFactorCode,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user),
):
  """Confirma el alta con un codigo de la app: asi se sabe que el telefono
  quedo bien configurado antes de exigirlo en el login."""
  if current_user.totp_enabled:
    raise HTTPException(status_code=400, detail="El doble factor ya está activo")
  if not current_user.totp_secret:
    raise HTTPException(status_code=400, detail="Primero generá el código QR")
  if not _check_code_or_raise(current_user, body.code):
    raise HTTPException(status_code=400, detail="Código incorrecto")
  current_user.totp_enabled = True
  two_factor.audit(db, "2FA_ENABLE", current_user, current_user, request)
  db.commit()
  db.refresh(current_user)
  return current_user


@router.post("/2fa/disable", response_model=UserResponse)
def disable_two_factor(
  request: Request,
  body: TwoFactorCode,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user),
):
  """Desactiva el propio doble factor; pide un codigo vigente para que una
  sesion abierta y descuidada no alcance para quitarlo."""
  if not current_user.totp_enabled:
    raise HTTPException(status_code=400, detail="El doble factor no está activo")
  if current_user.two_factor_required:
    raise HTTPException(status_code=400, detail="two_factor_required_by_role")
  if not _check_code_or_raise(current_user, body.code):
    raise HTTPException(status_code=400, detail="Código incorrecto")
  two_factor.disable(current_user)
  two_factor.audit(db, "2FA_DISABLE", current_user, current_user, request)
  db.commit()
  db.refresh(current_user)
  return current_user


@router.post("/2fa/reset/{user_id}", response_model=UserResponse)
def reset_two_factor(
  user_id: int,
  request: Request,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_admin_user),
):
  """Recuperacion: un administrador quita el doble factor de otro usuario
  (p. ej. perdio el telefono). El usuario entra con su contrasena y puede
  volver a activarlo."""
  if user_id == current_user.id:
    raise HTTPException(
      status_code=400,
      detail="Para tu propio usuario usá Desactivar, con un código de la app",
    )
  db_user = get_user(db, user_id=user_id)
  if db_user is None:
    raise HTTPException(status_code=404, detail="User not found")
  had_two_factor = db_user.totp_enabled
  two_factor.disable(db_user)
  if had_two_factor:
    two_factor.audit(db, "2FA_RESET", db_user, current_user, request)
  db.commit()
  db.refresh(db_user)
  return db_user

@router.post("/refresh", response_model=Token)
def refresh_token(refresh_token: str = Form(...), db: Session = Depends(get_db)):
  from ..core.security import decode_token, REFRESH_TOKEN_TYPE
  payload = decode_token(refresh_token, expected_type=REFRESH_TOKEN_TYPE)
  if payload is None:
    raise HTTPException(
      status_code=status.HTTP_401_UNAUTHORIZED,
      detail="Invalid refresh token"
    )
  user_id = payload.get("sub")
  if user_id is None:
    raise HTTPException(
      status_code=status.HTTP_401_UNAUTHORIZED,
      detail="Invalid refresh token"
    )
  user = get_user(db, user_id=int(user_id))
  if user is None or not user.is_active:
    raise HTTPException(
      status_code=status.HTTP_401_UNAUTHORIZED,
      detail="Invalid refresh token"
    )
  access_token_expires = timedelta(minutes=settings.security.jwt.access_token_expire_minutes)
  access_token = create_access_token(
    data={"sub": str(user.id)}, expires_delta=access_token_expires
  )
  refresh_token = create_refresh_token(data={"sub": str(user.id)})
  return {
    "access_token": access_token,
    "refresh_token": refresh_token,
    "token_type": "bearer"
  }

@router.get("/me", response_model=UserResponse)
def read_users_me(current_user = Depends(get_current_active_user)):
  return current_user

@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register_user(
  user: UserCreate,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_admin_user)
):
  """Register a new user (admin only)"""
  # Check if username already exists
  if get_user_by_username(db, username=user.username):
    raise HTTPException(
      status_code=status.HTTP_400_BAD_REQUEST,
      detail="Username already registered"
    )

  # Check if email already exists
  if get_user_by_email(db, email=user.email):
    raise HTTPException(
      status_code=status.HTTP_400_BAD_REQUEST,
      detail="Email already registered"
    )

  # Create user with hashed password
  class UserWithHashedPassword:
    def __init__(self, username, email, hashed_password):
      self.username = username
      self.email = email
      self.hashed_password = hashed_password

  user_data = UserWithHashedPassword(
    username=user.username,
    email=user.email,
    hashed_password=get_password_hash(user.password)
  )

  db_user = create_user(db, user_data, is_admin=user.is_admin)
  return db_user

@router.get("/users", response_model=List[UserResponse])
def list_users(
  skip: int = 0,
  limit: Optional[int] = Query(None, ge=1),
  db: Session = Depends(get_db),
  current_user = Depends(get_current_admin_user)
):
  """List all users (admin only)"""
  return get_users(db, skip=skip, limit=limit)

@router.put("/users/{user_id}", response_model=UserResponse)
def update_user(
  user_id: int,
  user_update: UserUpdate,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  """Update a user (admins can edit anyone, users can only edit themselves)"""
  db_user = get_user(db, user_id=user_id)
  if db_user is None:
    raise HTTPException(status_code=404, detail="User not found")

  # Non-admin users can only edit their own profile
  if not current_user.is_admin and current_user.id != user_id:
    raise HTTPException(
      status_code=status.HTTP_403_FORBIDDEN,
      detail="You can only edit your own profile"
    )

  # Non-admin users cannot change is_admin or is_active fields
  if not current_user.is_admin:
    if user_update.is_admin is not None:
      raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only admins can change admin status"
      )
    if user_update.is_active is not None:
      raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only admins can change active status"
      )

  # Check if trying to update to an existing username
  if user_update.username and user_update.username != db_user.username:
    existing = get_user_by_username(db, username=user_update.username)
    if existing:
      raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Username already registered"
      )

  # Check if trying to update to an existing email
  if user_update.email and user_update.email != db_user.email:
    existing = get_user_by_email(db, email=user_update.email)
    if existing:
      raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Email already registered"
      )

  # Update fields
  if user_update.username:
    db_user.username = user_update.username
  if user_update.email:
    db_user.email = user_update.email
  if user_update.password:
    db_user.hashed_password = get_password_hash(user_update.password)
  if user_update.is_active is not None:
    db_user.is_active = user_update.is_active
  if user_update.is_admin is not None:
    db_user.is_admin = user_update.is_admin

  db.commit()
  db.refresh(db_user)
  return db_user

@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_user(
  user_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_admin_user)
):
  """Delete a user (admin only)"""
  if user_id == current_user.id:
    raise HTTPException(
      status_code=status.HTTP_400_BAD_REQUEST,
      detail="Cannot delete your own account"
    )

  if not delete_user(db, user_id=user_id):
    raise HTTPException(status_code=404, detail="User not found")
  return None