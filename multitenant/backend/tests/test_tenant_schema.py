"""La base aisla por si misma: cada tabla nueva tiene que traer su RLS y sus
claves foraneas por tenant."""
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.pool import NullPool

from app.core.database import Base, SessionLocal, engine
from app.core.provisioning import create_tenant
from app.core.tenancy import context, ensure_role_is_isolated, set_context
from app.models.user import Location, Sector
from tests.conftest import postgres

# Comunes a todos los clientes: sin RLS a proposito
GLOBAL_TABLES = {"tenants", "permissions", "alembic_version"}


def test_every_table_enforces_row_level_security():
  with engine.connect() as conn:
    rows = conn.execute(text(
      "SELECT relname, relrowsecurity AND relforcerowsecurity FROM pg_class "
      "WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p')"
    )).all()
  assert {name for name, enforced in rows if not enforced} == GLOBAL_TABLES


def test_references_between_tenant_tables_include_the_tenant():
  """Una clave foranea simple no pasa por RLS y dejaria referenciar a otro."""
  inspector = inspect(engine)
  tables = [t for t in Base.metadata.sorted_tables if "tenant_id" in t.c]
  names = {t.name for t in tables} - {"tenant_memberships"}
  missing = []
  for table in tables:
    composite = {
      fk["constrained_columns"][1]
      for fk in inspector.get_foreign_keys(table.name)
      if fk["constrained_columns"][:1] == ["tenant_id"] and len(fk["constrained_columns"]) == 2
    }
    missing += [
      f"{table.name}.{fk.parent.name}" for fk in table.foreign_keys
      if fk.column.table.name in names and fk.parent.name not in composite
    ]
  assert missing == []


def test_models_match_migrations():
  def include(obj, name, *_):
    return not (name or "").startswith(("fk_tenant_", "uq_tenant_"))

  with engine.connect() as conn:
    diff = compare_metadata(
      MigrationContext.configure(conn, opts={"include_object": include}), Base.metadata)
  assert diff == []


@pytest.fixture()
def two_tenants(db_session):
  set_context(db_session)
  ids = [create_tenant(db_session, name).id for name in ("A", "B")]
  db_session.commit()
  for tenant_id in ids:
    set_context(db_session, tenant_id=tenant_id)
    db_session.add(Location(name="Planta"))
    db_session.commit()
  return ids


def test_without_tenant_nothing_is_visible_or_writable(two_tenants):
  with SessionLocal() as db:
    assert db.query(Location).count() == 0
    db.add(Location(name="Huerfana"))
    with pytest.raises(DBAPIError):
      db.commit()


def test_cannot_write_rows_or_references_of_other_tenant(two_tenants):
  a, b = two_tenants
  with SessionLocal() as db:
    set_context(db, tenant_id=b)
    foreign = db.query(Location.id).scalar()
    db.commit()
    set_context(db, tenant_id=a)
    db.add(Location(name="Colada", tenant_id=b))
    with pytest.raises(DBAPIError, match="row-level security|seguridad"):
      db.flush()
    db.rollback()
    db.add(Sector(name="S", location_id=foreign))
    with pytest.raises(IntegrityError):
      db.flush()


def test_context_does_not_leak_through_the_connection_pool(two_tenants):
  with SessionLocal() as db:
    set_context(db, tenant_id=two_tenants[0])
    assert db.query(Location).count() == 1
    db.commit()
  for _ in range(engine.pool.size() + 1):
    with engine.connect() as conn:
      assert conn.execute(text("SELECT count(*) FROM locations")).scalar() == 0


def test_context_survives_commit_and_is_restored_after_error(two_tenants):
  a, b = two_tenants
  with SessionLocal() as db:
    set_context(db, tenant_id=a)
    db.commit()
    assert db.query(Location.tenant_id).scalar() == a
    with pytest.raises(ValueError):
      with context(db, tenant_id=b):
        assert db.query(Location.tenant_id).scalar() == b
        raise ValueError
    assert db.query(Location.tenant_id).scalar() == a


def test_superuser_is_rejected_at_startup():
  ensure_role_is_isolated(engine)
  superuser = create_engine(postgres.url(), poolclass=NullPool)
  with pytest.raises(RuntimeError, match="superusuario"):
    ensure_role_is_isolated(superuser)
