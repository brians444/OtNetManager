import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine, pool

sys.path.insert(0, str(Path(__file__).parent.parent))

import app.models  # noqa: E402,F401 - registra todas las tablas en Base.metadata
from app.core.config import settings  # noqa: E402
from app.core.database import Base  # noqa: E402

config = context.config
if config.config_file_name is not None:
  fileConfig(config.config_file_name, disable_existing_loggers=False)


def include_object(obj, name, type_, reflected, compare_to) -> bool:
  """Las restricciones por tenant solo existen en las migraciones (los modelos
  usan claves simples): sin esto, --autogenerate propondria borrarlas."""
  return not (name or "").startswith(("fk_tenant_", "uq_tenant_"))


OPTIONS = {"target_metadata": Base.metadata, "include_object": include_object}


def run_migrations() -> None:
  if context.is_offline_mode():
    context.configure(url=settings.database.url, literal_binds=True, **OPTIONS)
    with context.begin_transaction():
      context.run_migrations()
    return
  engine = create_engine(settings.database.url, poolclass=pool.NullPool)
  with engine.connect() as connection:
    context.configure(connection=connection, **OPTIONS)
    with context.begin_transaction():
      context.run_migrations()


run_migrations()
