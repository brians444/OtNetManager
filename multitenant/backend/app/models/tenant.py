"""Clientes (tenants) y a cual pertenece cada fila."""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, func, text
from sqlalchemy.orm import declarative_mixin, declared_attr

from ..core.database import Base

# Funcion SQL definida en la migracion inicial: el tenant de la transaccion
CURRENT_TENANT = text("app_tenant_id()")


@declarative_mixin
class TenantMixin:
  """Fila que pertenece a un tenant. No hace falta asignar tenant_id: lo
  completa la base con el de la transaccion (ver app/core/tenancy.py)."""

  @declared_attr
  def tenant_id(cls):
    return Column(
      Integer, ForeignKey("tenants.id", ondelete="CASCADE"),
      nullable=False, index=True, server_default=CURRENT_TENANT,
    )


def tenant_id_column() -> Column:
  """Lo mismo que TenantMixin, para las tablas de asociacion."""
  return Column(
    "tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"),
    nullable=False, index=True, server_default=CURRENT_TENANT,
  )


class Tenant(Base):
  __tablename__ = "tenants"

  id = Column(Integer, primary_key=True)
  name = Column(String(100), unique=True, nullable=False)
  is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
  # Clave Fernet de las credenciales del tenant, cifrada con la maestra
  # (security.encryption.key de config.yaml)
  data_key = Column(Text, nullable=False)
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class TenantMembership(Base):
  """Pertenencia de un usuario a un tenant. Administrador y activo son por
  tenant: la misma persona puede administrar uno y solo leer otro."""
  __tablename__ = "tenant_memberships"

  tenant_id = Column(
    Integer, ForeignKey("tenants.id", ondelete="CASCADE"),
    primary_key=True, server_default=CURRENT_TENANT,
  )
  user_id = Column(
    Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
  )
  is_admin = Column(Boolean, nullable=False, default=False, server_default=text("false"))
  is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
  created_at = Column(DateTime, server_default=func.now())
