from fastapi import APIRouter, Depends, Form, HTTPException, Request, status, Query
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from datetime import timedelta
from typing import List, Optional
from ..core.database import get_db
from ..core.provisioning import (
  available_tenants, create_user, identity_conflict, is_shared_account, remove_from_tenant,
)
from ..crud.crud import get_user_by_username, get_user, get_users
from ..schemas.schemas import (
  Token, UserCreate, UserUpdate, UserResponse, CurrentUserResponse, LoginResponse, TwoFactorLogin,
  TwoFactorCode, TwoFactorSetup, TenantSummary, TenantSwitch,
)
from ..core.security import (
  create_access_token, create_refresh_token, verify_password, get_password_hash,
  create_two_factor_token, decode_token, REFRESH_TOKEN_TYPE, TWO_FACTOR_TOKEN_TYPE,
)
from ..core.config import settings
from ..core.deps import get_current_active_user, get_current_admin_user, get_identity
from ..core.rate_limit import limiter
from ..models.tenant import Tenant, TenantMembership
from ..core import totp, two_factor
from ..core.two_factor import TwoFactorUnavailable

router = APIRouter()

# El frontend reconoce este detalle para explicar como recuperar el acceso
TWO_FACTOR_UNAVAILABLE = "two_factor_unavailable"


NO_TENANT = "no_tenant"
IDENTITY_TAKEN = {"username": "Username already registered", "email": "Email already registered"}


def _session_tokens(user_id: int, tenant_id: Optional[int]) -> dict:
  data = {"sub": str(user_id)}
  if tenant_id is not None:
    data["tenant"] = tenant_id
  access_token_expires = timedelta(minutes=settings.security.jwt.access_token_expire_minutes)
  return {
    "access_token": create_access_token(data=data, expires_delta=access_token_expires),
    "refresh_token": create_refresh_token(data=data),
    "token_type": "bearer"
  }


def _login_tokens(db: Session, user) -> dict:
  """Entra al primer tenant del usuario; despues puede cambiar con
  /switch-tenant. Un admin de plataforma puede no pertenecer a ninguno."""
  user_id, platform_admin = user.id, user.is_platform_admin
  tenants = available_tenants(db, user_id)
  if not tenants and not platform_admin:
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NO_TENANT)
  return _session_tokens(user_id, tenants[0].id if tenants else None)


def _reject_shared_account(db: Session, target, current_user) -> None:
  """Un admin de tenant no toca el acceso de una cuenta que excede a su tenant."""
  if target.id != current_user.id and is_shared_account(db, target):
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="shared_account")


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
  return _login_tokens(db, user)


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
  if user is None or not user.totp_enabled:
    raise invalid
  if not _check_code_or_raise(user, body.code):
    raise invalid
  db.commit()  # guarda el paso usado: el mismo codigo no sirve dos veces
  return _login_tokens(db, user)


# ========== TENANTS ==========

@router.get("/tenants", response_model=List[TenantSummary])
def list_my_tenants(db: Session = Depends(get_db), current_user = Depends(get_identity)):
  """Tenants a los que puede entrar el usuario."""
  return available_tenants(db, current_user.id)


@router.post("/switch-tenant", response_model=Token)
def switch_tenant(
  body: TenantSwitch, db: Session = Depends(get_db), current_user = Depends(get_identity)
):
  """Tokens nuevos para trabajar en otro tenant propio."""
  user_id = current_user.id
  if body.tenant_id not in [t.id for t in available_tenants(db, user_id)]:
    raise HTTPException(status_code=404, detail="Tenant not found")
  return _session_tokens(user_id, body.tenant_id)


# ========== DOBLE FACTOR (propio) ==========

@router.post("/2fa/setup", response_model=TwoFactorSetup)
def setup_two_factor(
  db: Session = Depends(get_db),
  current_user = Depends(get_identity),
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
  current_user = Depends(get_identity),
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
  current_user = Depends(get_identity),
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
  _reject_shared_account(db, db_user, current_user)
  had_two_factor = db_user.totp_enabled
  two_factor.disable(db_user)
  if had_two_factor:
    two_factor.audit(db, "2FA_RESET", db_user, current_user, request)
  db.commit()
  db.refresh(db_user)
  return db_user

@router.post("/refresh", response_model=Token)
def refresh_token(refresh_token: str = Form(...), db: Session = Depends(get_db)):
  invalid = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token"
  )
  payload = decode_token(refresh_token, expected_type=REFRESH_TOKEN_TYPE)
  if payload is None or payload.get("sub") is None:
    raise invalid
  user = get_user(db, user_id=int(payload["sub"]))
  if user is None:
    raise invalid
  user_id, tenant_id = user.id, payload.get("tenant")
  # Se vuelve a comprobar: pudieron quitarlo del tenant o desactivar el tenant
  if tenant_id is None:
    if not user.is_platform_admin:
      raise invalid
  elif tenant_id not in [t.id for t in available_tenants(db, user_id)]:
    raise invalid
  return _session_tokens(user_id, tenant_id)

@router.get("/me", response_model=CurrentUserResponse)
def read_users_me(db: Session = Depends(get_db), current_user = Depends(get_identity)):
  response = CurrentUserResponse.model_validate(current_user)
  tenant_id = db.info.get("tenant_id")
  if tenant_id is not None:
    response.tenant = TenantSummary.model_validate(db.get(Tenant, tenant_id))
  return response

@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register_user(
  user: UserCreate,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_admin_user)
):
  """Register a new user in the current tenant (admin only)"""
  taken = identity_conflict(db, username=user.username, email=user.email)
  if taken:
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=IDENTITY_TAKEN[taken])

  db_user = create_user(
    db, username=user.username, email=user.email,
    hashed_password=get_password_hash(user.password), is_admin=user.is_admin,
  )
  db.commit()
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

  identity = {
    "username": user_update.username or db_user.username,
    "email": user_update.email or db_user.email,
  }
  changed = {field: value for field, value in identity.items() if value != getattr(db_user, field)}
  if changed or user_update.password:
    _reject_shared_account(db, db_user, current_user)
  if changed:
    taken = identity_conflict(db, exclude_id=user_id, **changed)
    if taken:
      raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=IDENTITY_TAKEN[taken])

  for field, value in changed.items():
    setattr(db_user, field, value)
  if user_update.password:
    db_user.hashed_password = get_password_hash(user_update.password)
  # Activo y administrador valen solo en este tenant
  membership = db.query(TenantMembership).filter(TenantMembership.user_id == user_id).one()
  if user_update.is_active is not None:
    membership.is_active = user_update.is_active
  if user_update.is_admin is not None:
    membership.is_admin = user_update.is_admin

  db.commit()
  db.refresh(db_user)
  return db_user

@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_user(
  user_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_admin_user)
):
  """Remove a user from the current tenant (admin only)"""
  if user_id == current_user.id:
    raise HTTPException(
      status_code=status.HTTP_400_BAD_REQUEST,
      detail="Cannot delete your own account"
    )

  db_user = get_user(db, user_id=user_id)
  if db_user is None:
    raise HTTPException(status_code=404, detail="User not found")
  remove_from_tenant(db, db_user)
  db.commit()
  return None
