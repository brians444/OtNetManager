"""Cuentas que pertenecen a varios tenants, administracion de la plataforma y
lo que PostgreSQL no puede aislar: WebSocket, webhooks y tareas programadas."""
import asyncio
from types import SimpleNamespace

import pytest

import app.core.scheduler as scheduler_module
import app.utils.webhooks as webhooks_module
import create_admin
from app.core.provisioning import create_tenant, create_user
from app.core.security import create_access_token, get_password_hash
from app.core.tenancy import context, set_context
from app.core.websocket import ConnectionManager
from app.models.audit_log import AuditLog
from app.models.monitoring import DeviceStatusHistory, MonitoringConfig
from app.models.tenant import Tenant, TenantMembership
from app.models.user import Device, DeviceInterface, User
from tests.conftest import token_data

PASSWORD = "Clave12345"


def headers_for(user_id: int, tenant_id=None) -> dict:
  data = token_data(user_id, tenant_id) if tenant_id else {"sub": str(user_id)}
  return {"Authorization": f"Bearer {create_access_token(data=data)}"}


def login(client, username: str, password: str = PASSWORD):
  return client.post("/api/auth/login", data={"username": username, "password": password})


def bearer(response) -> dict:
  return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def tenants(db_session):
  """A y B, cada uno con su admin; 'integrador' trabaja en los dos."""
  set_context(db_session)
  ids = SimpleNamespace(a=create_tenant(db_session, "A").id, b=create_tenant(db_session, "B").id)
  password = get_password_hash(PASSWORD)
  with context(db_session, tenant_id=ids.a):
    ids.admin_a = create_user(db_session, "admin_a", "a@a.com", password, is_admin=True).id
    ids.shared = create_user(db_session, "integrador", "i@i.com", password).id
  with context(db_session, tenant_id=ids.b):
    ids.admin_b = create_user(db_session, "admin_b", "b@b.com", password, is_admin=True).id
    db_session.add(TenantMembership(user_id=ids.shared, is_admin=True))
  ids.platform = create_user_without_tenant(db_session, password)
  db_session.commit()
  return ids


def create_user_without_tenant(db, password: str) -> int:
  user = User(username="plataforma", email="p@p.com", hashed_password=password, is_platform_admin=True)
  db.add(user)
  db.flush()
  return user.id


# ========== LOGIN Y CAMBIO DE TENANT ==========

def test_login_enters_first_tenant_and_can_switch(client, tenants):
  headers = bearer(login(client, "integrador"))
  me = client.get("/api/auth/me", headers=headers).json()
  assert (me["tenant"]["name"], me["is_admin"]) == ("A", False)
  assert [t["name"] for t in client.get("/api/auth/tenants", headers=headers).json()] == ["A", "B"]

  switched = client.post("/api/auth/switch-tenant", headers=headers, json={"tenant_id": tenants.b})
  me = client.get("/api/auth/me", headers=bearer(switched)).json()
  assert (me["tenant"]["name"], me["is_admin"]) == ("B", True)  # admin solo en B


def test_cannot_switch_or_forge_into_foreign_tenant(client, tenants):
  headers = headers_for(tenants.admin_a, tenants.a)
  url = "/api/auth/switch-tenant"
  assert client.post(url, headers=headers, json={"tenant_id": tenants.b}).status_code == 404
  # Un token viejo de alguien que ya no es miembro
  assert client.get("/api/devices", headers=headers_for(tenants.admin_a, tenants.b)).status_code == 401
  assert client.get("/api/devices", headers=headers_for(tenants.admin_a)).status_code == 401


def test_removed_member_loses_access_and_refresh(client, tenants):
  tokens = client.post(
    "/api/auth/switch-tenant", headers=headers_for(tenants.shared, tenants.a),
    json={"tenant_id": tenants.b}).json()
  removed = client.delete(
    f"/api/auth/users/{tenants.shared}", headers=headers_for(tenants.admin_b, tenants.b))
  assert removed.status_code == 204

  access = {"Authorization": f"Bearer {tokens['access_token']}"}
  assert client.get("/api/devices", headers=access).status_code == 401
  refresh = {"refresh_token": tokens["refresh_token"]}
  assert client.post("/api/auth/refresh", data=refresh).status_code == 401
  # La cuenta sigue: todavia pertenece a A
  assert client.get("/api/auth/me", headers=bearer(login(client, "integrador"))).json()["tenant"]["name"] == "A"


def test_refresh_keeps_the_tenant(client, tenants):
  tokens = client.post(
    "/api/auth/switch-tenant", headers=headers_for(tenants.shared, tenants.a),
    json={"tenant_id": tenants.b}).json()
  refreshed = client.post("/api/auth/refresh", data={"refresh_token": tokens["refresh_token"]})
  assert client.get("/api/auth/me", headers=bearer(refreshed)).json()["tenant"]["name"] == "B"


# ========== CUENTAS COMPARTIDAS ==========

@pytest.mark.parametrize("change", [
  {"password": "Robada12345"}, {"email": "robado@x.com"}, {"username": "robado"},
])
def test_tenant_admin_cannot_take_over_shared_account(client, tenants, change):
  url = f"/api/auth/users/{tenants.shared}"
  response = client.put(url, headers=headers_for(tenants.admin_a, tenants.a), json=change)
  assert (response.status_code, response.json()["detail"]) == (403, "shared_account")
  assert login(client, "integrador").status_code == 200


def test_tenant_admin_cannot_reset_2fa_of_shared_account(client, tenants):
  response = client.post(
    f"/api/auth/2fa/reset/{tenants.shared}", headers=headers_for(tenants.admin_a, tenants.a))
  assert response.status_code == 403


def test_tenant_flags_of_shared_account_are_per_tenant(client, tenants):
  headers = headers_for(tenants.admin_a, tenants.a)
  response = client.put(
    f"/api/auth/users/{tenants.shared}", headers=headers, json={"is_active": False})
  assert response.json()["is_active"] is False
  # Bloqueado en A, entra directo a B
  assert client.get("/api/auth/me", headers=bearer(login(client, "integrador"))).json()["tenant"]["name"] == "B"


def test_users_import_cannot_escalate_nor_take_over(client, db_session, tenants):
  content = (
    "username;email;password;is_platform_admin;is_admin\n"
    f"admin_a;a@a.com;{PASSWORD};true;true\n"
    "nuevo;n@n.com;Clave12345;true;false\n"
    "integrador;i@i.com;Robada12345;;\n"
    "admin_b;x@x.com;Robada12345;;\n"
  )
  body = client.post(
    "/api/import-export/import", headers=headers_for(tenants.admin_a, tenants.a),
    data={"entity_type": "users", "merge_mode": "true", "dry_run": "false"},
    files={"file": ("u.csv", content, "text/csv")},
  ).json()
  assert body["imported_count"] == 2 and len(body["errors"]) == 2
  set_context(db_session)
  platform = [u.username for u in db_session.query(User).filter(User.is_platform_admin.is_(True))]
  assert platform == ["plataforma"]
  assert login(client, "integrador").status_code == login(client, "admin_b").status_code == 200


# ========== PLATAFORMA ==========

def test_platform_admin_without_tenant_sees_no_data(client, tenants):
  headers = bearer(login(client, "plataforma"))
  me = client.get("/api/auth/me", headers=headers).json()
  assert me["is_platform_admin"] is True and me["tenant"] is None
  response = client.get("/api/devices", headers=headers)
  assert (response.status_code, response.json()["detail"]) == (403, "tenant_required")


def test_tenant_admin_cannot_use_platform_api(client, tenants):
  headers = headers_for(tenants.admin_a, tenants.a)
  tenant = {"name": "C", "admin": {"username": "c", "email": "c@c.com", "password": PASSWORD}}
  url = "/api/platform/tenants"
  assert client.get(url, headers=headers).status_code == 403
  assert client.post(url, headers=headers, json=tenant).status_code == 403
  assert client.put(f"{url}/{tenants.b}", headers=headers, json={"is_active": False}).status_code == 403
  member = {"username": "admin_a", "is_admin": True}
  assert client.post(f"{url}/{tenants.b}/members", headers=headers, json=member).status_code == 403


def test_platform_creates_tenant_ready_to_use(client, db_session, tenants):
  headers = headers_for(tenants.platform)
  url = "/api/platform/tenants"
  body = {"name": "C", "admin": {"username": "admin_c", "email": "c@c.com", "password": PASSWORD}}
  assert client.post(url, headers=headers, json=body).status_code == 201
  assert client.post(url, headers=headers, json=body).status_code == 400
  assert client.post(url, headers=headers, json={**body, "name": "D"}).status_code == 400  # usuario repetido
  assert [t["name"] for t in client.get(url, headers=headers).json()][:3] == ["A", "B", "C"]

  admin = bearer(login(client, "admin_c"))
  assert client.get("/api/devices", headers=admin).json() == []
  assert len(client.get("/api/roles", headers=admin).json()) == 4
  assert client.get("/api/monitoring/config", headers=admin).status_code == 200

  # Queda auditado en la plataforma, sin la contrasena
  set_context(db_session)
  entries = db_session.query(AuditLog).filter(AuditLog.resource_type == "tenant").all()
  assert entries and PASSWORD not in str([e.details for e in entries])


def test_platform_adds_existing_account_to_tenant(client, tenants):
  headers = headers_for(tenants.platform)
  url = f"/api/platform/tenants/{tenants.b}/members"
  assert client.post(url, headers=headers, json={"username": "admin_a"}).status_code == 204
  assert client.post(url, headers=headers, json={"username": "admin_a"}).status_code == 400
  assert client.post(url, headers=headers, json={"username": "nadie"}).status_code == 404
  own = client.get("/api/auth/tenants", headers=headers_for(tenants.admin_a, tenants.a)).json()
  assert [t["name"] for t in own] == ["A", "B"]


def test_inactive_tenant_blocks_everyone(client, tenants):
  headers = headers_for(tenants.admin_a, tenants.a)
  assert client.get("/api/devices", headers=headers).status_code == 200
  client.put(
    f"/api/platform/tenants/{tenants.a}", headers=headers_for(tenants.platform),
    json={"is_active": False})
  assert client.get("/api/devices", headers=headers).status_code == 401
  response = login(client, "admin_a")
  assert (response.status_code, response.json()["detail"]) == (403, "no_tenant")


def test_create_admin_script(client, db_session):
  set_context(db_session)
  create_admin.create_first_admin(db_session, "Nueva", "jefe", "j@j.com", PASSWORD)
  me = client.get("/api/auth/me", headers=bearer(login(client, "jefe"))).json()
  assert (me["tenant"]["name"], me["is_admin"], me["is_platform_admin"]) == ("Nueva", True, True)
  with pytest.raises(ValueError):
    create_admin.create_first_admin(db_session, "Otra", "jefe", "k@k.com", PASSWORD)


# ========== WEBSOCKET ==========

def test_websocket_broadcast_stays_in_tenant():
  class Socket:
    def __init__(self):
      self.received = []

    async def accept(self):
      pass

    async def send_json(self, message):
      self.received.append(message)

    async def send_text(self, message):
      self.received.append(message)

  async def scenario():
    manager, one, two = ConnectionManager(), Socket(), Socket()
    await manager.connect(one, 1, ["alerts"])
    await manager.connect(two, 2, ["alerts"])
    await manager.broadcast(1, "alerts", {"type": "alert_created"})
    return len(one.received), len(two.received)

  assert asyncio.run(scenario()) == (1, 0)


# ========== WEBHOOKS ==========

@pytest.mark.parametrize("address", [
  "127.0.0.1", "10.0.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0",
  "::1", "::ffff:10.0.0.1", "fe80::1", "fd00::1", "224.0.0.1",
])
def test_webhook_to_internal_network_is_blocked(monkeypatch, address):
  _public_only(monkeypatch, [address])
  assert webhooks_module._fire_single("http://interno.example/x", {}, None) is False


def test_webhook_with_any_internal_address_is_blocked(monkeypatch):
  calls = _public_only(monkeypatch, ["93.184.216.34", "10.0.0.1"])
  assert webhooks_module._fire_single("http://mixto.example/x", {}, None) is False
  assert calls == []


def test_webhook_connects_to_the_verified_address(monkeypatch):
  calls = _public_only(monkeypatch, ["93.184.216.34"])
  assert webhooks_module._fire_single("https://hook.example:8443/x?y=1", {}, None) is True
  (url, kwargs), = calls
  assert str(url) == "https://93.184.216.34:8443/x?y=1"
  assert kwargs["headers"]["Host"] == "hook.example:8443"
  assert kwargs["extensions"] == {"sni_hostname": "hook.example"}


def _public_only(monkeypatch, addresses) -> list:
  calls = []

  def fake_post(url, **kwargs):
    calls.append((url, kwargs))
    return SimpleNamespace(status_code=200)

  monkeypatch.setattr(
    webhooks_module, "settings",
    SimpleNamespace(webhooks=SimpleNamespace(allow_private_networks=False)))
  monkeypatch.setattr(
    webhooks_module.socket, "getaddrinfo",
    lambda *a, **k: [(0, 0, 0, "", (address, 0)) for address in addresses])
  monkeypatch.setattr(webhooks_module.httpx, "post", fake_post)
  return calls


# ========== TAREAS PROGRAMADAS ==========

@pytest.fixture()
def monitored(db_session, tenants, monkeypatch):
  """Un equipo con la misma IP en cada tenant."""
  for tenant_id in (tenants.a, tenants.b):
    set_context(db_session, tenant_id=tenant_id)
    device = Device(name="PLC", interfaces=[DeviceInterface(name="e", ip_address="10.0.0.5")])
    db_session.add(device)
    db_session.query(MonitoringConfig).one().enabled = True
    db_session.commit()
  clock = SimpleNamespace(now=1000.0)
  monkeypatch.setattr(scheduler_module, "_last_ping", {})
  monkeypatch.setattr(scheduler_module.time, "monotonic", lambda: clock.now)
  monkeypatch.setattr(scheduler_module, "ping_host", lambda *a, **k: (True, 1.0))
  sent = []
  monkeypatch.setattr(scheduler_module, "_broadcast_sync", lambda tenant, *a: sent.append(tenant))
  return SimpleNamespace(clock=clock, sent=sent, tenants=tenants)


def _checks(db, tenant_id: int) -> int:
  db.commit()
  set_context(db, tenant_id=tenant_id)
  return db.query(DeviceStatusHistory).count()


def test_ping_job_records_each_tenant_separately(db_session, monitored):
  scheduler_module.ping_due_tenants()
  assert _checks(db_session, monitored.tenants.a) == _checks(db_session, monitored.tenants.b) == 1
  assert set(monitored.sent) == {monitored.tenants.a, monitored.tenants.b}


def test_ping_job_respects_each_tenant_interval(db_session, monitored):
  a, b = monitored.tenants.a, monitored.tenants.b
  set_context(db_session, tenant_id=a)
  db_session.query(MonitoringConfig).one().ping_interval_seconds = 60
  db_session.commit()
  for _ in range(5):  # 0 a 120 s, un tick cada 30
    scheduler_module.ping_due_tenants()
    monitored.clock.now += 30
  assert (_checks(db_session, a), _checks(db_session, b)) == (3, 1)


def test_ping_job_skips_inactive_tenant_and_survives_errors(db_session, monitored, monkeypatch):
  a, b = monitored.tenants.a, monitored.tenants.b
  first = []

  def failing_ping(*args, **kwargs):
    if not first:
      first.append(1)
      raise RuntimeError("falla del primer tenant")
    return True, 1.0

  monkeypatch.setattr(scheduler_module, "ping_host", failing_ping)
  scheduler_module.ping_due_tenants()
  assert (_checks(db_session, a), _checks(db_session, b)) == (0, 1)

  db_session.get(Tenant, b).is_active = False
  db_session.commit()
  monitored.clock.now += 1000
  scheduler_module.ping_due_tenants()
  assert (_checks(db_session, a), _checks(db_session, b)) == (1, 1)
