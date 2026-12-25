from typing import List, Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import or_
from sqlalchemy.orm import Session
from ..core.database import get_db
from ..core.security import decode_token, ACCESS_TOKEN_TYPE
from ..core.tenancy import set_context
from ..crud.crud import get_user
from ..models.tenant import Tenant

security = HTTPBearer()

# Lo unico que puede usar quien tiene el doble factor obligatorio sin activar:
# ver su usuario, dar de alta el doble factor (pagina Seguridad) o cambiar de
# tenant, porque lo exigen los roles de cada uno.
TWO_FACTOR_SETUP_PATHS = {
  "/api/auth/me", "/api/auth/2fa/setup", "/api/auth/2fa/enable",
  "/api/auth/tenants", "/api/auth/switch-tenant",
}
TWO_FACTOR_SETUP_REQUIRED = "two_factor_setup_required"
TENANT_REQUIRED = "tenant_required"


def get_identity(
  request: Request,
  credentials: HTTPAuthorizationCredentials = Depends(security),
  db: Session = Depends(get_db)
):
  """Usuario del token, con la sesion ya limitada a su tenant. Admite tokens
  sin tenant, que solo tienen los administradores de plataforma."""
  credentials_exception = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
  )
  token = credentials.credentials
  payload = decode_token(token, expected_type=ACCESS_TOKEN_TYPE)
  if payload is None or payload.get("sub") is None:
    raise credentials_exception
  tenant_id = payload.get("tenant")
  set_context(db, tenant_id=tenant_id)
  # Desde un tenant solo se ven sus miembros: si lo quitaron, no lo encuentra
  user = get_user(db, user_id=int(payload["sub"]))
  if user is None:
    raise credentials_exception
  if tenant_id is None:
    if not user.is_platform_admin:
      raise credentials_exception
  else:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None or not tenant.is_active:
      raise credentials_exception
  if user.two_factor_setup_pending and request.url.path not in TWO_FACTOR_SETUP_PATHS:
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=TWO_FACTOR_SETUP_REQUIRED)
  return user

def get_current_user(user = Depends(get_identity), db: Session = Depends(get_db)):
  """Usuario dentro de un tenant: lo que exige todo endpoint con datos."""
  if db.info.get("tenant_id") is None:
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=TENANT_REQUIRED)
  if not user.is_active:
    raise HTTPException(status_code=400, detail="Inactive user")
  return user

def get_platform_admin(user = Depends(get_identity)):
  if not user.is_platform_admin:
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not enough permissions")
  return user

async def get_current_active_user(current_user = Depends(get_current_user)):
  """Igual que get_current_user, que ya rechaza a los inactivos."""
  return current_user

async def get_current_admin_user(current_user = Depends(get_current_active_user)):
  if not current_user.is_admin:
    raise HTTPException(
      status_code=status.HTTP_403_FORBIDDEN,
      detail="Not enough permissions"
    )
  return current_user

def get_user_permissions(db: Session, user_id: int) -> List[str]:
  """Get all permission names for a user through their roles"""
  from ..models.permissions import Permission, Role, role_permissions, user_roles
  from ..models.user import User

  user = db.query(User).filter(User.id == user_id).first()
  if not user:
    return []

  # Super admin bypass: is_admin flag grants all permissions
  if user.is_admin:
    perms = db.query(Permission.name).all()
    return [p[0] for p in perms]

  # Get permissions through roles
  perms = (
    db.query(Permission.name)
    .join(role_permissions, Permission.id == role_permissions.c.permission_id)
    .join(Role, Role.id == role_permissions.c.role_id)
    .join(user_roles, Role.id == user_roles.c.role_id)
    .filter(user_roles.c.user_id == user_id)
    .distinct()
    .all()
  )
  return [p[0] for p in perms]

def get_allowed_location_ids(db: Session, user) -> Optional[List[int]]:
  """Get list of location IDs a user can access.
  Returns None if no restriction (admin or no assignments).
  Returns list of IDs if user has specific assignments."""
  if user.is_admin:
    return None
  from ..models.permissions import user_locations
  rows = db.query(user_locations.c.location_id).filter(
    user_locations.c.user_id == user.id
  ).all()
  if not rows:
    return None
  return [r[0] for r in rows]

def check_location_access(allowed_ids: Optional[List[int]], resource_location_id: Optional[int]) -> bool:
  """Check if user can access a resource given its location_id.
  None allowed_ids = unrestricted. None resource_location_id = visible to all."""
  if allowed_ids is None:
    return True
  if resource_location_id is None:
    return True
  return resource_location_id in allowed_ids

def location_scope(column, allowed_ids: List[int]):
  """Filtro SQL equivalente a check_location_access, para listados:
  recursos de las ubicaciones permitidas o sin ubicacion."""
  return or_(column.in_(allowed_ids), column.is_(None))

def scope_interfaces_query(query, allowed_ids: Optional[List[int]]):
  """Limita un query sobre DeviceInterface a equipos de las ubicaciones
  permitidas (None = sin restriccion)."""
  if allowed_ids is None:
    return query
  from ..models.user import Device, DeviceInterface
  return query.join(Device, DeviceInterface.device_id == Device.id).filter(
    location_scope(Device.location_id, allowed_ids)
  )

def ensure_location_access(db: Session, user, resource_location_id: Optional[int]) -> None:
  """403 si el usuario no puede ver un recurso de esa ubicacion."""
  allowed_ids = get_allowed_location_ids(db, user)
  if not check_location_access(allowed_ids, resource_location_id):
    raise HTTPException(
      status_code=status.HTTP_403_FORBIDDEN, detail="No access to this location"
    )

def require_permission(permission_name: str):
  """Dependency factory that checks if user has a specific permission.
  is_admin es un bypass directo: no depende de que la tabla de permisos ya
  este seedeada (get_user_permissions solo devuelve "todos los permisos"
  para un admin si esa tabla tiene filas — en una instalacion nueva, antes
  de seedear roles, eso dejaria afuera a los admins)."""
  async def permission_checker(
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
  ):
    if current_user.is_admin:
      return current_user
    user_perms = get_user_permissions(db, current_user.id)
    if permission_name not in user_perms:
      raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Permission required: {permission_name}"
      )
    return current_user
  return permission_checker
