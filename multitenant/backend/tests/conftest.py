"""Los tests corren contra un PostgreSQL real descartable (tests/postgres.py),
con el esquema de las migraciones y un usuario comun: igual que en produccion,
quien aisla los tenants es la base."""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import bcrypt
import pytest
import yaml
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

BACKEND = Path(__file__).parent.parent
sys.path.insert(0, str(BACKEND))

from generate_cert import generate_cert  # noqa: E402
from tests.postgres import APP_USER, DB_NAME, TemporaryPostgres  # noqa: E402

postgres = TemporaryPostgres()
atexit.register(postgres.stop)

with create_engine(
  postgres.url(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
).connect() as conn:
  conn.execute(text(f"CREATE ROLE {APP_USER} LOGIN"))
  conn.execute(text(f"CREATE DATABASE {DB_NAME} OWNER {APP_USER}"))

# La configuracion se lee al importar la app: tiene que estar lista antes
_config = yaml.safe_load((BACKEND / "config.yaml.example").read_text(encoding="utf-8"))
_config["database"] = {
  "host": "127.0.0.1", "port": postgres.port, "user": APP_USER, "password": "", "name": DB_NAME,
}
_cert_dir = Path(tempfile.mkdtemp(prefix="ipcontroller-cert-"))
generate_cert(_cert_dir)
atexit.register(shutil.rmtree, _cert_dir, ignore_errors=True)
_config["collectors"] = {"certificate": str(_cert_dir / "server.crt")}
_config["webhooks"] = {"allow_private_networks": True}
_config_file = Path(tempfile.mkdtemp(prefix="ipcontroller-cfg-")) / "config.yaml"
_config_file.write_text(yaml.safe_dump(_config), encoding="utf-8")
atexit.register(lambda: (_config_file.unlink(), _config_file.parent.rmdir()))
os.environ["IPCONTROL_CONFIG"] = str(_config_file)

import app.main as main_module  # noqa: E402
from app.core import provisioning  # noqa: E402
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.core.security import create_access_token, get_password_hash  # noqa: E402
from app.core.tenancy import encrypt_for_tenant, new_data_key, set_context  # noqa: E402
from app.models.permissions import DEFAULT_PERMISSIONS, DEFAULT_ROLES, Permission, Role, role_permissions, user_roles  # noqa: E402
from app.models.tenant import Tenant  # noqa: E402
from app.models.user import AssetType, Credential, Device, DeviceInterface, Instalacion, Location, NetworkLevel, Sector, Subnet, User  # noqa: E402

_alembic = Config(str(BACKEND / "alembic.ini"))
_alembic.set_main_option("script_location", str(BACKEND / "alembic"))
_alembic.config_file_name = None  # que no reconfigure el logging de pytest
command.upgrade(_alembic, "head")
atexit.register(engine.dispose)

# Hash de contrasenas barato: el costo real solo haria lenta la suite
_gensalt = bcrypt.gensalt
bcrypt.gensalt = lambda rounds=4, prefix=b"2b": _gensalt(4, prefix)

# Los tests que no hablan de tenants usan este; se crea primero, asi que es el 1
TENANT = 1

_admin_engine = create_engine(postgres.url(), poolclass=NullPool)
# DELETE y no TRUNCATE: con tablas de pocas filas es mucho mas rapido
_CLEAN = [text("SET LOCAL lock_timeout = '5s'"), text("SET LOCAL session_replication_role = replica")]
_CLEAN += [text(f"DELETE FROM {t.name}") for t in Base.metadata.sorted_tables]
_CLEAN.append(text(
  "SELECT setval(format('%I.%I', schemaname, sequencename)::regclass, 1, false) FROM pg_sequences"
))


@pytest.fixture(autouse=True)
def reset_rate_limiter():
  """El Limiter de slowapi es un singleton a nivel de modulo: sin esto, el
  rate-limit de /login (10/minute) se acumularia entre tests distintos."""
  limiter.reset()
  yield
  limiter.reset()


@pytest.fixture(autouse=True)
def isolated_cwd(tmp_path, monkeypatch):
  """Las exportaciones se escriben en exports/ del directorio actual."""
  monkeypatch.chdir(tmp_path)


@pytest.fixture()
def db_session():
  """Sesion del test, en el tenant 1, sobre una base vacia. Los endpoints usan
  las suyas, como en produccion."""
  with _admin_engine.begin() as conn:
    for statement in _CLEAN:
      conn.execute(statement)
  with SessionLocal() as session:
    session.add(Tenant(name="Empresa de prueba", data_key=new_data_key()))
    session.commit()
    set_context(session, tenant_id=TENANT)
    session.commit()
    yield session


class SyncedClient(TestClient):
  """Antes de cada pedido cierra la transaccion del test: suelta sus bloqueos y
  obliga a releer despues lo que haya cambiado el endpoint."""
  session = None

  def request(self, *args, **kwargs):
    self.session.commit()
    return super().request(*args, **kwargs)


@pytest.fixture()
def client(db_session):
  test_client = SyncedClient(main_module.app)
  test_client.session = db_session
  return test_client


def _make_user(db_session, username, email, password, is_admin=False):
  user = provisioning.create_user(
    db_session, username, email, get_password_hash(password), is_admin=is_admin
  )
  db_session.commit()
  return user


def token_data(user_id, tenant_id=TENANT) -> dict:
  return {"sub": str(user_id), "tenant": tenant_id}


@pytest.fixture()
def admin_user(db_session):
  return _make_user(db_session, "admin_test", "admin_test@test.com", "AdminPass123!", is_admin=True)


@pytest.fixture()
def regular_user(db_session):
  return _make_user(db_session, "user_test", "user_test@test.com", "UserPass123!", is_admin=False)


@pytest.fixture()
def admin_token(admin_user):
  return create_access_token(data=token_data(admin_user.id))


@pytest.fixture()
def regular_token(regular_user):
  return create_access_token(data=token_data(regular_user.id))


@pytest.fixture()
def admin_headers(admin_token):
  return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture()
def regular_headers(regular_token):
  return {"Authorization": f"Bearer {regular_token}"}


@pytest.fixture()
def seed_permissions(db_session):
  """Crea los permisos y roles por defecto (mismo set que create_tenant)
  para los tests que necesitan asignar un permiso puntual a un usuario no
  admin. Devuelve {permission_name: Permission, role_name: Role}."""
  result = {}
  perm_by_name = {}
  for pdata in DEFAULT_PERMISSIONS:
    perm = Permission(**pdata)
    db_session.add(perm)
    db_session.flush()
    perm_by_name[pdata["name"]] = perm
    result[pdata["name"]] = perm

  for role_name, role_data in DEFAULT_ROLES.items():
    role = Role(name=role_name, description=role_data.get("description", ""), is_system=role_data.get("is_system", 0))
    db_session.add(role)
    db_session.flush()
    for perm_name in role_data.get("permissions", []):
      if perm_name in perm_by_name:
        db_session.execute(
          role_permissions.insert().values(role_id=role.id, permission_id=perm_by_name[perm_name].id)
        )
    result[role_name] = role

  db_session.commit()
  return result


def assign_role(db_session, user: User, role: Role) -> None:
  db_session.execute(user_roles.insert().values(user_id=user.id, role_id=role.id))
  db_session.commit()


@pytest.fixture()
def regular_operator(db_session, regular_user, seed_permissions):
  """regular_user con el rol operator: sin rol, un usuario no admin solo puede
  leer (ver require_permission en la API)."""
  assign_role(db_session, regular_user, seed_permissions["operator"])
  return regular_user


@pytest.fixture()
def location_factory(db_session):
  def _make(name="FDP", description=None):
    loc = Location(name=name, description=description)
    db_session.add(loc)
    db_session.commit()
    db_session.refresh(loc)
    return loc
  return _make


@pytest.fixture()
def sector_factory(db_session):
  def _make(name, location_id, description=None):
    sector = Sector(name=name, location_id=location_id, description=description)
    db_session.add(sector)
    db_session.commit()
    db_session.refresh(sector)
    return sector
  return _make


@pytest.fixture()
def instalacion_factory(db_session):
  def _make(name, locacion_id, description=None):
    inst = Instalacion(name=name, locacion_id=locacion_id, description=description)
    db_session.add(inst)
    db_session.commit()
    db_session.refresh(inst)
    return inst
  return _make


@pytest.fixture()
def asset_type_factory(db_session):
  def _make(name, description=None):
    at = AssetType(name=name, description=description)
    db_session.add(at)
    db_session.commit()
    db_session.refresh(at)
    return at
  return _make


@pytest.fixture()
def network_level_factory(db_session):
  def _make(name, description=None):
    nl = NetworkLevel(name=name, description=description)
    db_session.add(nl)
    db_session.commit()
    db_session.refresh(nl)
    return nl
  return _make


@pytest.fixture()
def subnet_factory(db_session):
  def _make(name, cidr, location_id=None, max_devices=50):
    subnet = Subnet(name=name, subnet=cidr, location_id=location_id, max_devices=max_devices)
    db_session.add(subnet)
    db_session.commit()
    db_session.refresh(subnet)
    return subnet
  return _make


@pytest.fixture()
def device_factory(db_session, admin_user):
  def _make(name, location_id=None, sector_id=None, instalacion_id=None, **kwargs):
    device = Device(
      name=name,
      location_id=location_id,
      sector_id=sector_id,
      instalacion_id=instalacion_id,
      created_by=admin_user.id,
      **kwargs,
    )
    db_session.add(device)
    db_session.commit()
    db_session.refresh(device)
    return device
  return _make


@pytest.fixture()
def interface_factory(db_session):
  def _make(device_id, name="eth0", ip_address=None, subnet_id=None, is_primary=False, **kwargs):
    iface = DeviceInterface(
      device_id=device_id,
      name=name,
      ip_address=ip_address,
      subnet_id=subnet_id,
      is_primary=is_primary,
      **kwargs,
    )
    db_session.add(iface)
    db_session.commit()
    db_session.refresh(iface)
    return iface
  return _make


@pytest.fixture()
def credential_factory(db_session):
  def _make(device_id, username="admin", password="SecretPass123"):
    cred = Credential(
      device_id=device_id,
      username=username,
      password=encrypt_for_tenant(db_session, password),
    )
    db_session.add(cred)
    db_session.commit()
    db_session.refresh(cred)
    return cred
  return _make


def restrict_to_locations(db_session, user: User, location_ids) -> None:
  """Asigna ubicaciones a un usuario no admin: a partir de ahi solo ve esas
  (get_allowed_location_ids deja de devolver None)."""
  from app.models.permissions import user_locations
  for loc_id in location_ids:
    db_session.execute(user_locations.insert().values(user_id=user.id, location_id=loc_id))
  db_session.commit()


NO_AUTH_STATUSES = (401, 403)  # HTTPBearer sin header: 403 o 401 segun version


@pytest.fixture()
def switch_factory(db_session):
  from app.models.user import Switch

  def _make(name, ip_address=None, location_id=None, model=None):
    sw = Switch(name=name, ip_address=ip_address, location_id=location_id, model=model)
    db_session.add(sw)
    db_session.commit()
    db_session.refresh(sw)
    return sw
  return _make


@pytest.fixture()
def vlan_factory(db_session):
  from app.models.user import Vlan

  def _make(vlan_number, name, subnet_id=None, description=None):
    vlan = Vlan(vlan_number=vlan_number, name=name, subnet_id=subnet_id, description=description)
    db_session.add(vlan)
    db_session.commit()
    db_session.refresh(vlan)
    return vlan
  return _make


@pytest.fixture()
def alert_factory(db_session):
  from app.models.monitoring import Alert

  def _make(interface_id, title="Equipo offline", severity="warning", status="active"):
    alert = Alert(interface_id=interface_id, title=title, severity=severity, status=status)
    db_session.add(alert)
    db_session.commit()
    db_session.refresh(alert)
    return alert
  return _make


@pytest.fixture()
def status_factory(db_session):
  from app.models.monitoring import DeviceStatusHistory

  def _make(interface_id, status="online", latency_ms=1.0, checked_at=None):
    kwargs = {"checked_at": checked_at} if checked_at else {}
    entry = DeviceStatusHistory(
      interface_id=interface_id, status=status, latency_ms=latency_ms, **kwargs
    )
    db_session.add(entry)
    db_session.commit()
    db_session.refresh(entry)
    return entry
  return _make
