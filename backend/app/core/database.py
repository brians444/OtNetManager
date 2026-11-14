from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.sql.dml import Insert, Update, Delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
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
# Escritura dual (SQLite primaria -> PostgreSQL espejo, o viceversa)
# durante una migracion en curso. Ver app/api/config.py para los
# endpoints que habilitan/deshabilitan esto desde la pantalla de
# Configuracion.
#
# Se engancha a nivel de Engine, no a nivel de objetos del ORM, porque
# esta app escribe las tablas de asociacion (roles/permisos, accesos
# por ubicacion) con `tabla.insert()/.delete()` de Core directo -- esas
# escrituras nunca aparecen en session.new/dirty/deleted, asi que un
# hook a nivel de Session se las perderia por completo.
#
# Importante: se usa "after_execute" (no "before_execute") para poder
# leer result.inserted_primary_key. Para columnas autoincrement/SERIAL,
# el INSERT original no lleva el id en sus parametros -- lo genera la
# base al ejecutar. Si solo replicaramos los params originales, cada
# lado (primaria y secundaria) le asignaria su PROPIO id de forma
# independiente, y en una tabla de alto volumen (ej. audit_logs, que
# escribe una fila por request) los ids de las dos bases divergen tarde
# o temprano. Por eso, para los INSERT se captura el id realmente
# generado y se fuerza ese mismo valor explicito al reproducir en la
# secundaria (con upsert por PK, usando la sintaxis del dialecto real
# de la secundaria -- Postgres y SQLite no comparten la misma).
#
# Politica de fallos: "mejor esfuerzo". La base primaria ya confirmo la
# transaccion cuando se intenta replicar -- no hay forma de hacer esto
# atomico entre dos motores de base de datos distintos sin un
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
  _secondary_insert = pg_insert if secondary_engine.dialect.name == "postgresql" else sqlite_insert

  @event.listens_for(engine, "after_execute")
  def _buffer_write_for_mirror(conn, clauseelement, multiparams, params, execution_options, result):
    if isinstance(clauseelement, Insert):
      values = dict(params) if params else {}
      try:
        pk_cols = [c.name for c in clauseelement.table.primary_key.columns]
        inserted_pk = result.inserted_primary_key
        if inserted_pk is not None:
          for col_name, pk_value in zip(pk_cols, inserted_pk):
            values[col_name] = pk_value
      except Exception:
        pass
      conn.info.setdefault("_dual_write_buffer", []).append(("insert", clauseelement.table, values))
    elif isinstance(clauseelement, (Update, Delete)):
      conn.info.setdefault("_dual_write_buffer", []).append(
        ("replay", clauseelement, dict(params) if params else {})
      )

  @event.listens_for(engine, "commit")
  def _replay_to_secondary(conn):
    buffered = conn.info.pop("_dual_write_buffer", [])
    if not buffered:
      return
    try:
      with secondary_engine.begin() as mirror_conn:
        for kind, a, b in buffered:
          if kind == "insert":
            table, values = a, b
            stmt = _secondary_insert(table).values(**values)
            pk_cols = [c.name for c in table.primary_key.columns]
            if pk_cols:
              update_cols = {c: stmt.excluded[c] for c in values if c not in pk_cols}
              if update_cols:
                stmt = stmt.on_conflict_do_update(index_elements=pk_cols, set_=update_cols)
              else:
                stmt = stmt.on_conflict_do_nothing(index_elements=pk_cols)
            mirror_conn.execute(stmt)
          else:
            clauseelement, params = a, b
            mirror_conn.execute(clauseelement, params if params else None)
    except Exception as exc:
      _record_dual_write_error(str(exc))

  @event.listens_for(engine, "rollback")
  def _discard_mirror_buffer(conn):
    conn.info.pop("_dual_write_buffer", None)
else:
  secondary_engine = None
