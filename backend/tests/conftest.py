import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

import app.main as main_module
import app.middleware.audit as audit_module
from app.core.database import Base, get_db
from app.core.rate_limit import limiter
from app.core.security import get_password_hash, create_access_token
from app.models.user import User, Location, Sector, Instalacion, AssetType, NetworkLevel, Subnet, Device, DeviceInterface, Credential
from app.models.permissions import Permission, Role, role_permissions, user_roles, DEFAULT_PERMISSIONS, DEFAULT_ROLES


@pytest.fixture(autouse=True)
def reset_rate_limiter():
  """El Limiter de slowapi es un singleton a nivel de modulo: sin esto, el
  rate-limit de /login (10/minute) se acumularia entre tests distintos."""
  limiter.reset()
  yield
  limiter.reset()


@pytest.fixture(autouse=True)
def cleanup_export_files():
  """/api/import-export/export escribe el archivo generado en exports/ del
  disco real (no es parte de la base de datos). Borra lo que un test haya
  generado ahi para no dejar basura despues de correr la suite."""
  exports_dir = Path(__file__).parent.parent / "exports"
  before = set(exports_dir.glob("*")) if exports_dir.exists() else set()
  yield
  after = set(exports_dir.glob("*")) if exports_dir.exists() else set()
  for new_file in after - before:
    new_file.unlink(missing_ok=True)


@pytest.fixture()
def db_session():
  """Motor SQLite en memoria compartido por toda la conexion (StaticPool),
  para que las escrituras hechas por un endpoint sean visibles para el test.
  Tambien redirige el SessionLocal propio del middleware de auditoria a este
  mismo motor — si no, el middleware escribe en la base real de la app
  (nos paso en esta sesion al testear a mano)."""
  engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
  )

  @event.listens_for(engine, "connect")
  def _set_sqlite_fk(dbapi_connection, connection_record):
    dbapi_connection.execute("PRAGMA foreign_keys=ON")

  Base.metadata.create_all(engine)
  TestSessionLocal = sessionmaker(bind=engine)

  original_audit_session_local = audit_module.SessionLocal
  audit_module.SessionLocal = TestSessionLocal

  session = TestSessionLocal()
  try:
    yield session
  finally:
    session.close()
    audit_module.SessionLocal = original_audit_session_local


@pytest.fixture()
def client(db_session):
  def override_get_db():
    yield db_session

  main_module.app.dependency_overrides[get_db] = override_get_db
  yield TestClient(main_module.app)
  main_module.app.dependency_overrides.clear()


def _make_user(db_session, username, email, password, is_admin=False):
  user = User(
    username=username,
    email=email,
    hashed_password=get_password_hash(password),
    is_admin=is_admin,
    is_active=True,
  )
  db_session.add(user)
  db_session.commit()
  db_session.refresh(user)
  return user


@pytest.fixture()
def admin_user(db_session):
  return _make_user(db_session, "admin_test", "admin_test@test.com", "AdminPass123!", is_admin=True)


@pytest.fixture()
def regular_user(db_session):
  return _make_user(db_session, "user_test", "user_test@test.com", "UserPass123!", is_admin=False)


@pytest.fixture()
def admin_token(admin_user):
  return create_access_token(data={"sub": str(admin_user.id)})


@pytest.fixture()
def regular_token(regular_user):
  return create_access_token(data={"sub": str(regular_user.id)})


@pytest.fixture()
def admin_headers(admin_token):
  return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture()
def regular_headers(regular_token):
  return {"Authorization": f"Bearer {regular_token}"}


@pytest.fixture()
def seed_permissions(db_session):
  """Crea los permisos y roles por defecto (mismo set que create_admin.py)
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
  from app.core.security import encrypt_sensitive_data

  def _make(device_id, username="admin", password="SecretPass123"):
    cred = Credential(
      device_id=device_id,
      username=username,
      password=encrypt_sensitive_data(password),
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
