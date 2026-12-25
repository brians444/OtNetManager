from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

# timezone: las fechas se guardan sin zona y se leen como UTC, pero now() daria
# la hora local del servidor de base de datos
engine = create_engine(
  settings.database.url, pool_pre_ping=True, connect_args={"options": "-c timezone=UTC"}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
  pass


def get_db() -> Iterator[Session]:
  """Sesion sin tenant: get_current_user lo define a partir del token."""
  db = SessionLocal()
  try:
    yield db
  finally:
    db.close()
