from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.sql.dml import Insert, Update, Delete
import sqlite3
import logging
from datetime import datetime, timezone
from typing import Optional
from .config import settings

logger = logging.getLogger(__name__)

engine = create_engine(
  settings.database.url,
  echo=False,
  connect_args={"check_same_thread": False} if settings.database.type == "sqlite" else {},
  pool_pre_ping=True
)

@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
  """Activa foreign keys en SQLite (desactivadas por defecto)."""
  if isinstance(dbapi_connection, sqlite3.Connection):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

class Base(DeclarativeBase):
  pass

def get_db():
  db = SessionLocal()
  try:
    yield db
  finally:
    db.close()

# ============================================================
# Escritura dual (SQLite primaria -> PostgreSQL espejo) durante
# una migracion en curso. Ver app/api/config.py para los endpoints
# que habilitan/deshabilitan esto desde la pantalla de Configuracion.
#
# Se engancha a nivel de Engine (antes de que el DBAPI compile la
# sentencia), no a nivel de objetos del ORM, porque esta app escribe
# las tablas de asociacion (roles/permisos, accesos por ubicacion) con
# `tabla.insert()/.delete()` de Core directo -- esas escrituras nunca
# aparecen en session.new/dirty/deleted, asi que un hook a nivel de
# Session se las perderia por completo.
#
# Politica de fallos: "mejor esfuerzo". La base primaria (SQLite) ya
# confirmo la transaccion cuando se intenta replicar -- no hay forma de
# hacer esto atomico entre dos motores de base de datos distintos sin un
# coordinador de transacciones distribuidas, que no esta configurado
# aca. Si falla la replica, se loguea y se guarda el ultimo error para
# mostrarlo en la UI, pero la request original ya termino bien y no se
# ve afectada.
# ============================================================

_dual_write_last_error: Optional[str] = None
_dual_write_last_error_at: Optional[str] = None

def get_dual_write_error_state():
  return _dual_write_last_error, _dual_write_last_error_at

def clear_dual_write_error_state():
  global _dual_write_last_error, _dual_write_last_error_at
  _dual_write_last_error = None
  _dual_write_last_error_at = None

def _record_dual_write_error(message: str) -> None:
  global _dual_write_last_error, _dual_write_last_error_at
  _dual_write_last_error = message
  _dual_write_last_error_at = datetime.now(timezone.utc).isoformat()
  logger.error("Escritura dual a la base secundaria fallo: %s", message)

_secondary_cfg = settings.database.secondary
if _secondary_cfg and _secondary_cfg.enabled:
  secondary_engine = create_engine(_secondary_cfg.url, echo=False, pool_pre_ping=True)

  @event.listens_for(engine, "before_execute")
  def _buffer_write_for_mirror(conn, clauseelement, multiparams, params, execution_options):
    if isinstance(clauseelement, (Insert, Update, Delete)):
      conn.info.setdefault("_dual_write_buffer", []).append(
        (clauseelement, dict(params) if params else {})
      )

  @event.listens_for(engine, "commit")
  def _replay_to_secondary(conn):
    buffered = conn.info.pop("_dual_write_buffer", [])
    if not buffered:
      return
    try:
      with secondary_engine.begin() as mirror_conn:
        for clauseelement, params in buffered:
          mirror_conn.execute(clauseelement, params if params else None)
    except Exception as exc:
      _record_dual_write_error(str(exc))

  @event.listens_for(engine, "rollback")
  def _discard_mirror_buffer(conn):
    conn.info.pop("_dual_write_buffer", None)
else:
  secondary_engine = None
