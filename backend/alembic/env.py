from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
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

def run_migrations_online() -> None:
  connectable = engine_from_config(
    config.get_section(config.config_ini_section, {}),
    prefix="sqlalchemy.",
    poolclass=pool.NullPool,
  )

  with connectable.connect() as connection:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
      context.run_migrations()

if context.is_offline_mode():
  run_migrations_offline()
else:
  run_migrations_online()
