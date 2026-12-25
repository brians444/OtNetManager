"""Administracion de la plataforma: alta y baja de tenants.

Solo administradores de plataforma. Crear un tenant no da acceso a sus datos:
lo administra el usuario que se crea junto con el. Sumar una cuenta existente a
otro tenant tambien pasa por aca, porque un admin de tenant no debe poder
averiguar que cuentas tienen los demas."""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.deps import get_platform_admin
from ..core.provisioning import create_tenant, create_user, identity_conflict
from ..core.security import get_password_hash
from ..core.tenancy import context
from ..models.tenant import Tenant, TenantMembership
from ..models.user import User
from ..schemas.schemas import MemberAdd, TenantCreate, TenantResponse, TenantUpdate

router = APIRouter()


def _reject_taken_name(db: Session, name: str) -> None:
  if db.query(Tenant.id).filter(Tenant.name == name).first():
    raise HTTPException(status_code=400, detail="Ya existe un tenant con ese nombre")


@router.get("/tenants", response_model=List[TenantResponse])
def list_tenants(db: Session = Depends(get_db), _admin=Depends(get_platform_admin)):
  return db.query(Tenant).order_by(Tenant.name).all()


@router.post("/tenants", response_model=TenantResponse, status_code=status.HTTP_201_CREATED)
def add_tenant(
  body: TenantCreate, db: Session = Depends(get_db), _admin=Depends(get_platform_admin)
):
  _reject_taken_name(db, body.name)
  taken = identity_conflict(db, username=body.admin.username, email=body.admin.email)
  if taken:
    raise HTTPException(status_code=400, detail=f"El {taken} del administrador ya está en uso")
  tenant = create_tenant(db, body.name)
  with context(db, tenant_id=tenant.id):
    create_user(
      db, username=body.admin.username, email=body.admin.email,
      hashed_password=get_password_hash(body.admin.password), is_admin=True,
    )
  db.commit()
  return tenant


@router.put("/tenants/{tenant_id}", response_model=TenantResponse)
def update_tenant(
  tenant_id: int, body: TenantUpdate,
  db: Session = Depends(get_db), _admin=Depends(get_platform_admin),
):
  """Renombra o desactiva: con el tenant inactivo nadie entra, y los datos quedan."""
  tenant = db.get(Tenant, tenant_id)
  if tenant is None:
    raise HTTPException(status_code=404, detail="Tenant not found")
  if body.name is not None and body.name != tenant.name:
    _reject_taken_name(db, body.name)
    tenant.name = body.name
  if body.is_active is not None:
    tenant.is_active = body.is_active
  db.commit()
  return tenant


@router.post("/tenants/{tenant_id}/members", status_code=status.HTTP_204_NO_CONTENT)
def add_member(
  tenant_id: int, body: MemberAdd,
  db: Session = Depends(get_db), _admin=Depends(get_platform_admin),
):
  """Suma una cuenta existente al tenant (p. ej. un integrador con varios clientes)."""
  if db.get(Tenant, tenant_id) is None:
    raise HTTPException(status_code=404, detail="Tenant not found")
  with context(db):
    row = db.query(User.id).filter(User.username == body.username).first()
  if row is None:
    raise HTTPException(status_code=404, detail="User not found")
  with context(db, tenant_id=tenant_id):
    if db.get(TenantMembership, (tenant_id, row[0])):
      raise HTTPException(status_code=400, detail="El usuario ya pertenece a ese tenant")
    db.add(TenantMembership(user_id=row[0], is_admin=body.is_admin, is_active=True))
  db.commit()
