"""Aislamiento entre tenants.

Quien aisla es PostgreSQL, con Row Level Security: cada tabla con datos de un
cliente solo deja ver y escribir las filas del tenant de la transaccion. Este
modulo le informa a la base cual es. Una consulta que se olvida de filtrar no
expone datos de otro cliente, y sin tenant definido no devuelve nada.

El contexto vive en `Session.info` y se aplica al empezar cada transaccion con
alcance local: al devolver la conexion al pool no queda nada del anterior.
"""
from contextlib import contextmanager
from typing import Iterator, Optional

from cryptography.fernet import Fernet
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .database import SessionLocal
from .security import decrypt_sensitive_data, encrypt_sensitive_data

_APPLY = text(
  "SELECT set_config('app.tenant_id', :tenant_id, true), "
  "set_config('app.user_id', :user_id, true)"
)


def _params(db: Session) -> dict:
  return {
    "tenant_id": str(db.info.get("tenant_id") or ""),
    "user_id": str(db.info.get("user_id") or ""),
  }


@event.listens_for(Session, "after_begin")
def _apply_on_begin(session, transaction, connection) -> None:
  connection.execute(_APPLY, _params(session))


def set_context(
  db: Session, tenant_id: Optional[int] = None, user_id: Optional[int] = None
) -> None:
  """Cambia el contexto de la sesion, tambien en la transaccion en curso.

  - tenant_id: ve los datos de ese tenant y solo a sus usuarios.
  - user_id (sin tenant): ve las pertenencias de ese usuario; es lo que hace
    falta en el login para saber a que tenants puede entrar.
  - ninguno: solo las tablas globales (usuarios, tenants, permisos).
  """
  if db.in_transaction():
    db.flush()
  db.info["tenant_id"] = tenant_id
  db.info["user_id"] = user_id
  if db.in_transaction():
    db.execute(_APPLY, _params(db))
  # Lo ya cargado se vuelve a leer con los permisos nuevos
  db.expire_all()


def tenant_session(tenant_id: Optional[int]) -> Session:
  """Sesion propia limitada a un tenant, para lo que corre fuera de un pedido:
  no hay ninguna que vea los datos de todos."""
  db = SessionLocal()
  set_context(db, tenant_id=tenant_id)
  return db


@contextmanager
def context(
  db: Session, tenant_id: Optional[int] = None, user_id: Optional[int] = None
) -> Iterator[None]:
  """set_context temporal: al salir vuelve al anterior, tambien si hay error."""
  previous = {"tenant_id": db.info.get("tenant_id"), "user_id": db.info.get("user_id")}
  set_context(db, tenant_id, user_id)
  try:
    yield
  except BaseException:
    db.info.update(previous)
    # Deshacer descarta cualquier cambio a medias y el contexto temporal: la
    # proxima transaccion empieza con el anterior.
    db.rollback()
    raise
  set_context(db, **previous)


def _tenant_cipher(db: Session) -> Fernet:
  from ..models.tenant import Tenant

  tenant = db.get(Tenant, db.info["tenant_id"])
  return Fernet(decrypt_sensitive_data(tenant.data_key).encode())


def new_data_key() -> str:
  """Clave nueva para un tenant, ya cifrada con la maestra."""
  return encrypt_sensitive_data(Fernet.generate_key().decode())


def encrypt_for_tenant(db: Session, data: str) -> str:
  return _tenant_cipher(db).encrypt(data.encode()).decode()


def decrypt_for_tenant(db: Session, encrypted_data: str) -> str:
  return _tenant_cipher(db).decrypt(encrypted_data.encode()).decode()


def ensure_role_is_isolated(engine: Engine) -> None:
  """Un superusuario ignora Row Level Security: con el, todos los clientes
  verian los datos de todos. Mejor no arrancar."""
  with engine.connect() as conn:
    bypasses = conn.execute(text(
      "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
    )).scalar()
  if bypasses:
    raise RuntimeError(
      "El usuario de PostgreSQL de config.yaml es superusuario o tiene BYPASSRLS: "
      "no hay aislamiento entre clientes. Usar un usuario comun (ver README.md)."
    )
