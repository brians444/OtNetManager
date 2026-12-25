"""Alta de tenants y de sus usuarios."""
from typing import Optional

from sqlalchemy.orm import Session

from ..models.monitoring import AlertConfig, MonitoringConfig
from ..models.permissions import DEFAULT_PERMISSIONS, DEFAULT_ROLES, Permission, Role
from ..models.tenant import Tenant, TenantMembership
from ..models.user import User
from .tenancy import context, new_data_key


def seed_permissions(db: Session) -> dict:
  """Crea los permisos que falten (son un catalogo comun). {nombre: Permission}"""
  permissions = {p.name: p for p in db.query(Permission)}
  for data in DEFAULT_PERMISSIONS:
    if data["name"] not in permissions:
      permissions[data["name"]] = Permission(**data)
      db.add(permissions[data["name"]])
  db.flush()
  return permissions


def create_tenant(db: Session, name: str) -> Tenant:
  """Tenant con sus roles y configuracion inicial. No confirma la transaccion."""
  tenant = Tenant(name=name, data_key=new_data_key())
  db.add(tenant)
  db.flush()
  tenant_id = tenant.id
  with context(db, tenant_id=tenant_id):
    permissions = seed_permissions(db)
    for role_name, data in DEFAULT_ROLES.items():
      db.add(Role(
        name=role_name, description=data["description"], is_system=data["is_system"],
        permissions=[permissions[p] for p in data["permissions"]],
      ))
    db.add(MonitoringConfig())
    db.add(AlertConfig(name="Global", is_default=True))
  return tenant


def create_user(
  db: Session, username: str, email: str, hashed_password: str,
  is_admin: bool = False, is_active: bool = True, is_platform_admin: bool = False,
) -> User:
  """Usuario nuevo, miembro del tenant de la sesion. No confirma la transaccion."""
  # Un usuario sin pertenencia no es visible desde el tenant, ni siquiera para
  # el INSERT ... RETURNING que lo crea: se inserta sin contexto.
  with context(db):
    user = User(
      username=username, email=email, hashed_password=hashed_password,
      is_platform_admin=is_platform_admin,
    )
    db.add(user)
    db.flush()
    user_id = user.id
  db.add(TenantMembership(user_id=user_id, is_admin=is_admin, is_active=is_active))
  db.flush()
  return user


def identity_conflict(
  db: Session, username: Optional[str] = None, email: Optional[str] = None,
  exclude_id: Optional[int] = None,
) -> Optional[str]:
  """'username' o 'email' si ya lo usa otra cuenta de cualquier tenant."""
  with context(db):
    for field, value in (("username", username), ("email", email)):
      if not value:
        continue
      query = db.query(User.id).filter(getattr(User, field) == value)
      if exclude_id is not None:
        query = query.filter(User.id != exclude_id)
      if query.first():
        return field
  return None


def is_shared_account(db: Session, user: User) -> bool:
  """La cuenta excede a este tenant: tambien pertenece a otro o administra la
  plataforma. Un admin de tenant no puede tocarle la contrasena, el email ni el
  doble factor, porque con eso entraria a los datos de otro cliente."""
  user_id, platform = user.id, user.is_platform_admin
  with context(db, user_id=user_id):
    memberships = db.query(TenantMembership).filter(TenantMembership.user_id == user_id).count()
  return platform or memberships > 1


def available_tenants(db: Session, user_id: int) -> list[Tenant]:
  """Tenants activos en los que el usuario esta habilitado."""
  with context(db, user_id=user_id):
    ids = [row[0] for row in db.query(Tenant.id).join(
      TenantMembership, TenantMembership.tenant_id == Tenant.id
    ).filter(
      TenantMembership.user_id == user_id,
      TenantMembership.is_active.is_(True), Tenant.is_active.is_(True),
    )]
  return db.query(Tenant).filter(Tenant.id.in_(ids)).order_by(Tenant.name).all()


def remove_from_tenant(db: Session, user: User) -> None:
  """Quita al usuario del tenant de la sesion; si no le queda nada mas, borra
  la cuenta. No confirma la transaccion."""
  user_id, shared = user.id, is_shared_account(db, user)
  db.query(TenantMembership).filter(TenantMembership.user_id == user_id).delete()
  if not shared:
    with context(db):
      db.query(User).filter(User.id == user_id).delete()
