import logging
from logging.config import fileConfig
from typing import Optional

from sqlalchemy import create_engine, engine_from_config, pool
from alembic import context
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import settings
from app.models.user import Base
from app.models.audit_log import AuditLog  # noqa: F401 - needed for alembic autogenerate
from app.models.permissions import Permission, Role, role_permissions, user_roles  # noqa: F401
from app.models.instalacion_template import InstalacionTemplate, InstalacionTemplateItem  # noqa: F401

config = context.config

# Permite correr las migraciones contra una URL distinta a la configurada en
# config.yaml (usado por la migracion sqlite->postgres para crear el esquema
# en la base destino antes de que config.yaml apunte ahi). Sin esta variable
# de entorno seteada, el comportamiento es identico al de siempre.
config.set_main_option(
  "sqlalchemy.url",
  os.environ.get("ALEMBIC_OVERRIDE_DATABASE_URL") or settings.database.url,
)

if config.config_file_name is not None:
  fileConfig(config.config_file_name)

target_metadata = Base.metadata
logger = logging.getLogger("alembic.env")

def run_migrations_offline() -> None:
  url = config.get_main_option("sqlalchemy.url")
  context.configure(
    url=url,
    target_metadata=target_metadata,
    literal_binds=True,
    dialect_opts={"paramstyle": "named"},
  )

  with context.begin_transaction():
    context.run_migrations()

def _migrate(connectable) -> None:
  with connectable.connect() as connection:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
      context.run_migrations()


def _secondary_url() -> Optional[str]:
  """URL de la base secundaria de la escritura dual, si hay que migrarla.

  La escritura dual replica cada INSERT/UPDATE con el esquema del modelo, asi
  que la secundaria tiene que estar en la misma revision que la primaria: si
  no, cada escritura a una columna nueva falla en el espejo. No aplica con
  ALEMBIC_OVERRIDE_DATABASE_URL (se esta preparando una base puntual) ni al
  autogenerar una revision (compararia el modelo contra dos bases).
  """
  if os.environ.get("ALEMBIC_OVERRIDE_DATABASE_URL"):
    return None
  if getattr(config.cmd_opts, "autogenerate", False):
    return None
  secondary = settings.database.secondary
  if secondary and secondary.enabled:
    return secondary.url
  return None


def run_migrations_online() -> None:
  _migrate(engine_from_config(
    config.get_section(config.config_ini_section, {}),
    prefix="sqlalchemy.",
    poolclass=pool.NullPool,
  ))

  secondary_url = _secondary_url()
  if secondary_url:
    # Mejor esfuerzo, como la escritura dual: si la secundaria no responde, la
    # primaria ya quedo migrada y la app funciona; se avisa y se sigue.
    try:
      _migrate(create_engine(secondary_url, poolclass=pool.NullPool))
    except Exception as exc:
      logger.warning(
        "No se pudo migrar la base secundaria de la escritura dual: %s. "
        "Las escrituras al espejo van a fallar hasta migrarla "
        "(Configuracion > Resincronizar).", exc,
      )

if context.is_offline_mode():
  run_migrations_offline()
else:
  run_migrations_online()
