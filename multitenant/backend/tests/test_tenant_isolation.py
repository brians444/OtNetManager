"""Dos clientes con los mismos nombres e IPs: ninguno ve ni toca lo del otro.

Recorre TODAS las operaciones de la API (salen de OpenAPI). Una ruta nueva hace
fallar el test hasta que se agregue su cuerpo a BODIES o se la clasifique."""
import json
import os
from types import SimpleNamespace

import pytest
from sqlalchemy import text

import app.main as main_module
from app.core.database import Base, SessionLocal
from app.core.provisioning import create_tenant, create_user
from app.core.security import create_access_token, get_password_hash
from app.core.tenancy import encrypt_for_tenant, set_context
from app.models.audit_log import AuditLog
from app.models.collector import Collector, CollectorRoute
from app.models.device_note import DeviceNote
from app.models.instalacion_template import InstalacionTemplate, InstalacionTemplateItem
from app.models.monitoring import Alert, AlertConfig, DeviceStatusHistory
from app.models.permissions import Role
from app.models.user import (
  AssetType, Credential, Device, DeviceInterface, Instalacion, Location, NetworkLevel,
  Sector, Subnet, Switch, SwitchPort, Vlan,
)
from app.models.webhook import WebhookConfig
from tests.conftest import _admin_engine, token_data

IP = "10.0.0.5"
OPERATIONS = sorted(
  (method.upper(), path)
  for path, methods in main_module.app.openapi()["paths"].items() for method in methods
)

# Sin datos de tenant, o con tests propios (test_tenants.py, test_two_factor.py)
OUTSIDE_TENANT = {
  ("GET", "/"), ("GET", "/health"), ("GET", "/api/health"),
  ("POST", "/api/auth/login"), ("POST", "/api/auth/login/2fa"), ("POST", "/api/auth/refresh"),
  ("GET", "/api/platform/tenants"), ("POST", "/api/platform/tenants"),
  ("PUT", "/api/platform/tenants/{tenant_id}"),
  ("POST", "/api/platform/tenants/{tenant_id}/members"),
}

BODIES = {
  ("POST", "/api/auth/switch-tenant"): lambda r: {"tenant_id": r["tenant_id"]},
  ("POST", "/api/auth/2fa/enable"): lambda r: {"code": "123456"},
  ("POST", "/api/auth/2fa/disable"): lambda r: {"code": "123456"},
  ("POST", "/api/auth/register"): lambda r: {
    "username": "nuevo", "email": "nuevo@test.com", "password": "ClaveNueva1"},
  ("PUT", "/api/auth/users/{user_id}"): lambda r: {"password": "ClaveNueva1", "is_admin": True},
  ("POST", "/api/devices"): lambda r: {
    "name": "Nuevo", "location_id": r["location_id"], "sector_id": r["sector_id"],
    "instalacion_id": r["instalacion_id"], "asset_type": r["asset_type_id"]},
  ("PUT", "/api/devices/{device_id}"): lambda r: {
    "location_id": r["location_id"], "sector_id": r["sector_id"],
    "instalacion_id": r["instalacion_id"], "asset_type": r["asset_type_id"]},
  ("PATCH", "/api/devices/bulk"): lambda r: {
    "ids": [r["device_id"]], "location_id": r["location_id"], "sector_id": r["sector_id"]},
  ("PATCH", "/api/devices/bulk-rename"): lambda r: {
    "items": [{"id": r["device_id"], "name": "Pisado"}]},
  ("POST", "/api/devices/{device_id}/interfaces"): lambda r: {
    "name": "eth9", "ip_address": "10.0.0.9", "subnet_id": r["subnet_id"]},
  ("PUT", "/api/devices/{device_id}/interfaces/{interface_id}"): lambda r: {
    "subnet_id": r["subnet_id"], "description": "x"},
  ("POST", "/api/devices/{device_id}/credentials"): lambda r: {"username": "u", "password": "p"},
  ("POST", "/api/devices/ping-multiple"): lambda r: {"device_ids": [r["device_id"]]},
  ("POST", "/api/devices/{device_id}/ports"): lambda r: {
    "ports": [80], "interface_id": r["interface_id"]},
  ("POST", "/api/asset-types"): lambda r: {"name": "Nuevo"},
  ("PUT", "/api/asset-types/{asset_type_id}"): lambda r: {"name": "Pisado"},
  ("POST", "/api/network-levels"): lambda r: {"name": "Nuevo"},
  ("PUT", "/api/network-levels/{network_level_id}"): lambda r: {"name": "Pisado"},
  ("POST", "/api/subnets"): lambda r: {
    "name": "Nueva", "subnet": "10.1.0.0/24", "default_gateway": "10.1.0.1",
    "netmask": "255.255.255.0", "max_devices": 254, "location_id": r["location_id"],
    "network_level_id": r["network_level_id"]},
  ("PUT", "/api/subnets/{subnet_id}"): lambda r: {
    "location_id": r["location_id"], "network_level_id": r["network_level_id"]},
  ("POST", "/api/subnets/{subnet_id}/validate-ip"): lambda r: {"ip_address": "10.0.0.20"},
  ("POST", "/api/locations/instalaciones"): lambda r: {
    "name": "Nueva", "locacion_id": r["sector_id"]},
  ("PUT", "/api/locations/instalaciones/{instalacion_id}"): lambda r: {
    "name": "Pisada", "locacion_id": r["sector_id"]},
  ("PATCH", "/api/locations/instalaciones/bulk"): lambda r: {
    "ids": [r["instalacion_id"]], "locacion_id": r["sector_id"]},
  ("POST", "/api/locations/sectors"): lambda r: {"name": "Nuevo", "location_id": r["location_id"]},
  ("PUT", "/api/locations/sectors/{sector_id}"): lambda r: {
    "name": "Pisado", "location_id": r["location_id"]},
  ("PATCH", "/api/locations/sectors/bulk"): lambda r: {
    "ids": [r["sector_id"]], "location_id": r["location_id"]},
  ("POST", "/api/locations"): lambda r: {"name": "Nueva"},
  ("PUT", "/api/locations/{location_id}"): lambda r: {"name": "Pisada"},
  ("POST", "/api/network/quick-add"): lambda r: {
    "ip_address": "10.0.0.8", "name": "Rapido", "subnet_id": r["subnet_id"],
    "asset_type": r["asset_type_id"]},
  ("POST", "/api/roles"): lambda r: {"name": "nuevo", "permission_ids": []},
  ("PUT", "/api/roles/{role_id}"): lambda r: {"name": "pisado"},
  ("PUT", "/api/roles/users/{user_id}/roles"): lambda r: {"role_ids": [r["role_id"]]},
  ("PUT", "/api/roles/users/{user_id}/locations"): lambda r: {"location_ids": [r["location_id"]]},
  ("PUT", "/api/switches/ports/{port_id}"): lambda r: {
    "vlan_id": r["vlan_id"], "interface_id": r["interface_id"]},
  ("POST", "/api/switches"): lambda r: {"name": "Nuevo", "location_id": r["location_id"]},
  ("PUT", "/api/switches/{switch_id}"): lambda r: {
    "name": "Pisado", "location_id": r["location_id"]},
  ("POST", "/api/switches/{switch_id}/ports"): lambda r: {
    "port_number": "9", "vlan_id": r["vlan_id"], "interface_id": r["interface_id"]},
  ("POST", "/api/vlans"): lambda r: {
    "vlan_number": 99, "name": "Nueva", "subnet_id": r["subnet_id"]},
  ("PUT", "/api/vlans/{vlan_id}"): lambda r: {"name": "Pisada", "subnet_id": r["subnet_id"]},
  ("PUT", "/api/monitoring/config"): lambda r: {"ping_interval_seconds": 600},
  ("POST", "/api/alerts/configs"): lambda r: {"name": "N", "interface_id": r["interface_id"]},
  ("PUT", "/api/alerts/configs/{config_id}"): lambda r: {
    "name": "Pisada", "interface_id": r["interface_id"]},
  ("POST", "/api/devices/{device_id}/notes"): lambda r: {"content": "nota"},
  ("PUT", "/api/device-notes/{note_id}"): lambda r: {"content": "pisada"},
  ("POST", "/api/webhooks"): lambda r: {
    "name": "N", "url": "http://nuevo", "events": ["device.created"]},
  ("PUT", "/api/webhooks/{webhook_id}"): lambda r: {"url": "http://pisado"},
  ("POST", "/api/instalacion-templates"): lambda r: {
    "name": "N", "items": [{"name": "PLC", "asset_type_id": r["asset_type_id"]}]},
  ("PUT", "/api/instalacion-templates/{template_id}"): lambda r: {
    "name": "Pisada", "items": [{"name": "PLC", "asset_type_id": r["asset_type_id"]}]},
  ("POST", "/api/instalacion-templates/apply"): lambda r: {
    "template_id": r["template_id"], "instalacion_id": r["instalacion_id"],
    "subnet_id": r["subnet_id"]},
}

BODIES.update({
  ("POST", "/api/collectors"): lambda r: {"name": "N", "location_id": r["location_id"]},
  ("PUT", "/api/collectors/{collector_id}"): lambda r: {
    "name": "Pisado", "location_id": r["location_id"]},
  ("PUT", "/api/collectors/{collector_id}/pause"): lambda r: {"paused": True, "relay_paused": True},
})

SECTORS_CSV = "name;location_id\nImportado;{location_id}\n"
FORMS = {
  ("POST", "/api/import-export/import/preview"): lambda r: {
    "data": {"entity_type": "sectors"},
    "files": {"file": ("s.csv", SECTORS_CSV.format(**r), "text/csv")}},
  # Reemplazar borra todo antes de importar: es el caso mas peligroso
  ("POST", "/api/import-export/import"): lambda r: {
    "data": {"entity_type": "sectors", "merge_mode": "false", "dry_run": "false"},
    "files": {"file": ("s.csv", SECTORS_CSV.format(**r), "text/csv")}},
  ("POST", "/api/import-export/export"): lambda r: {
    "data": {"entity_type": "sectors", "format": "json"}},
}

QUERIES = {("GET", "/api/search"): lambda r: {"q": "PLC"}}

# Pedido propio que correctamente no da 2xx
OWN_STATUS = {
  ("POST", "/api/auth/2fa/enable"): 400,  # no hay alta empezada
  ("POST", "/api/auth/2fa/disable"): 400,
  ("POST", "/api/devices/{device_id}/ports"): 409,  # la ubicacion no tiene colector
}


def _add(db, row):
  db.add(row)
  db.flush()
  return row.id


def build_tenant(name: str) -> dict:
  """Tenant completo, una fila por tabla. Nombres e IPs iguales en todos; solo
  la marca, en los textos libres, dice de quien es cada dato."""
  mark = f"MARCA-{name}"
  with SessionLocal() as db:
    tenant_id = create_tenant(db, name).id
    db.commit()
    set_context(db, tenant_id=tenant_id)
    password = get_password_hash("Clave12345")
    admin = create_user(db, f"admin{name}", f"admin@{name}.com".lower(), password, is_admin=True).id
    r = {"tenant_id": tenant_id, "mark": mark, "admin_id": admin}
    r["user_id"] = create_user(db, f"op-{mark}", f"op@{name}.com".lower(), password).id
    r["location_id"] = _add(db, Location(name="Planta", description=mark))
    r["sector_id"] = _add(db, Sector(name="Sector", location_id=r["location_id"], description=mark))
    r["instalacion_id"] = _add(
      db, Instalacion(name="Linea", locacion_id=r["sector_id"], description=mark))
    r["asset_type_id"] = _add(db, AssetType(name="PLC", description=mark))
    r["network_level_id"] = _add(db, NetworkLevel(name="OT", description=mark))
    r["subnet_id"] = _add(db, Subnet(
      name=f"Red {mark}", subnet="10.0.0.0/24", default_gateway="10.0.0.1",
      netmask="255.255.255.0", max_devices=254, current_devices=1,
      location_id=r["location_id"], network_level_id=r["network_level_id"]))
    r["device_id"] = _add(db, Device(
      name="PLC-1", detail=mark, hostname=mark, created_by=admin, asset_type=r["asset_type_id"],
      location_id=r["location_id"], sector_id=r["sector_id"], instalacion_id=r["instalacion_id"]))
    r["interface_id"] = _add(db, DeviceInterface(
      device_id=r["device_id"], name="eth0", ip_address=IP, subnet_id=r["subnet_id"],
      is_primary=True, description=mark))
    r["credential_id"] = _add(db, Credential(
      device_id=r["device_id"], username=mark, password=encrypt_for_tenant(db, f"clave-{mark}")))
    r["switch_id"] = _add(db, Switch(name="SW", description=mark, location_id=r["location_id"]))
    r["vlan_id"] = _add(db, Vlan(
      vlan_number=10, name="V10", description=mark, subnet_id=r["subnet_id"]))
    r["port_id"] = _add(db, SwitchPort(
      switch_id=r["switch_id"], port_number="1", vlan_id=r["vlan_id"],
      interface_id=r["interface_id"], description=mark))
    r["config_id"] = _add(db, AlertConfig(name=mark, interface_id=r["interface_id"]))
    r["alert_id"] = _add(db, Alert(
      interface_id=r["interface_id"], alert_config_id=r["config_id"], title=mark, message=mark))
    _add(db, DeviceStatusHistory(interface_id=r["interface_id"], status="online", latency_ms=1))
    r["note_id"] = _add(db, DeviceNote(
      device_id=r["device_id"], user_id=admin, username=mark, content=mark))
    r["webhook_id"] = _add(db, WebhookConfig(
      name=mark, url=f"http://{mark}", events=["device.created", "device.updated"], enabled=True))
    # Sin ubicacion y sin alta: con ellas el servidor no haria los pings
    r["collector_id"] = _add(db, Collector(name=mark, last_error=mark))
    relay = _add(db, Collector(name=f"relay-{mark}", relay_address=mark))
    _add(db, CollectorRoute(collector_id=r["collector_id"], relay_id=relay))
    template = InstalacionTemplate(
      name="Tablero", description=mark,
      items=[InstalacionTemplateItem(name="PLC", brand=mark, asset_type_id=r["asset_type_id"])])
    r["template_id"] = _add(db, template)
    r["role_id"] = _add(db, Role(name="Turno", description=mark, is_system=0))
    db.add(AuditLog(
      user_id=admin, username=mark, action=f"ACT-{mark}", resource_type=f"res-{mark}",
      resource_id=r["device_id"], details={"x": mark}))
    db.commit()
  r["filename"] = f"{mark}.csv"
  os.makedirs(f"exports/{tenant_id}", exist_ok=True)
  with open(f"exports/{tenant_id}/{r['filename']}", "w") as f:
    f.write(mark)
  token = create_access_token(data=token_data(admin, tenant_id))
  r["headers"] = {"Authorization": f"Bearer {token}"}
  return r


def snapshot(tenant_id: int) -> dict:
  """Todo lo de un tenant, leido como superusuario (sin pasar por RLS)."""
  data = {}
  with _admin_engine.connect() as conn:
    for table in Base.metadata.sorted_tables:
      if "tenant_id" in table.c:
        where = "t.tenant_id = :id"
      elif table.name == "tenants":
        where = "t.id = :id"
      elif table.name == "users":
        where = "t.id IN (SELECT user_id FROM tenant_memberships WHERE tenant_id = :id)"
      else:
        continue
      data[table.name] = sorted(conn.execute(
        text(f"SELECT to_jsonb(t)::text FROM {table.name} t WHERE {where}"), {"id": tenant_id}
      ).scalars())
  return data


@pytest.fixture()
def world(client, monkeypatch):
  """Tenants A y B, sin trafico de red real."""
  import app.api.devices as devices
  import app.api.monitoring as monitoring
  import app.api.network_scan as network_scan
  import app.api.subnets as subnets
  import app.utils.webhooks as webhooks

  def ping(ip, *args, **kwargs):
    return {"ip": ip, "online": True, "latency_ms": 1.0, "error": None}

  monkeypatch.setattr(monitoring, "ping_host", lambda ip, **kwargs: (True, 1.0))
  monkeypatch.setattr(devices, "ping_host", ping)
  for module in (devices, network_scan, subnets):
    monkeypatch.setattr(module, "ping_multiple_hosts", lambda ips, **kwargs: [ping(i) for i in ips])
  posts = []

  def fake_post(url, body, headers, client):
    posts.append((url, body))
    return SimpleNamespace(status_code=200)

  monkeypatch.setattr(webhooks, "_post", fake_post)
  a, b = build_tenant("A"), build_tenant("B")
  return client, a, b, posts


def _send(client, operation, path_refs, body_refs, headers):
  method, path = operation
  kwargs = {}
  if operation in BODIES:
    kwargs["json"] = BODIES[operation](body_refs)
  if operation in FORMS:
    kwargs.update(FORMS[operation](body_refs))
  if operation in QUERIES:
    kwargs["params"] = QUERIES[operation](body_refs)
  return client.request(method, path.format(**path_refs), headers=headers, **kwargs)


def test_every_operation_is_covered():
  spec = main_module.app.openapi()["paths"]
  with_body = {(m.upper(), p) for p, ms in spec.items() for m, op in ms.items() if "requestBody" in op}
  assert with_body - OUTSIDE_TENANT == set(BODIES) | set(FORMS)
  assert OUTSIDE_TENANT <= set(OPERATIONS)


def test_the_check_detects_a_leak(world):
  """Sin RLS en una tabla, el recorrido tiene que notarlo."""
  client, a, b, _ = world
  with _admin_engine.begin() as conn:
    conn.execute(text("ALTER TABLE vlans DISABLE ROW LEVEL SECURITY"))
  try:
    assert b["mark"] in client.get("/api/vlans", headers=a["headers"]).text
  finally:
    with _admin_engine.begin() as conn:
      conn.execute(text("ALTER TABLE vlans ENABLE ROW LEVEL SECURITY"))


@pytest.mark.parametrize(
  "operation", [o for o in OPERATIONS if o not in OUTSIDE_TENANT], ids=" ".join
)
def test_operation_never_crosses_tenants(world, operation):
  client, a, b, posts = world
  before = snapshot(b["tenant_id"])

  if "{" in operation[1]:  # recursos de B en la URL
    response = _send(client, operation, b, a, a["headers"])
    if operation == ("GET", "/api/subnets/by-location/{location_id}"):
      assert response.json() == []  # es un filtro, no un recurso
    else:
      assert response.status_code == 404, response.text
    assert b["mark"] not in response.text

  body = BODIES.get(operation) or FORMS.get(operation)
  if body and body(a) != body(b):  # recursos de B en el cuerpo
    response = _send(client, operation, a, b, a["headers"])
    assert response.status_code < 500, response.text
    assert b["mark"] not in response.text

  own = _send(client, operation, a, a, a["headers"])
  expected = OWN_STATUS.get(operation)
  assert own.status_code == expected if expected else own.is_success, own.text
  assert b["mark"] not in own.text

  assert snapshot(b["tenant_id"]) == before
  assert not any(b["mark"] in part for post in posts for part in post)


def test_operations_reject_missing_token(client):
  refs = {name: 1 for name in (
    "user_id", "device_id", "interface_id", "credential_id", "asset_type_id", "network_level_id",
    "location_id", "sector_id", "instalacion_id", "subnet_id", "filename", "role_id", "switch_id",
    "port_id", "vlan_id", "alert_id", "config_id", "note_id", "webhook_id", "template_id",
    "collector_id",
  )}
  opened = [
    operation for operation in OPERATIONS if operation not in OUTSIDE_TENANT
    and client.request(operation[0], operation[1].format(**refs)).status_code not in (401, 403)
  ]
  assert opened == []


def test_same_ip_in_other_tenant_is_not_a_conflict(world):
  client, a, b, _ = world
  for tenant in (a, b):
    device = client.post("/api/devices", headers=tenant["headers"], json={
      "name": "PLC-2", "location_id": tenant["location_id"]}).json()
    url = f"/api/devices/{device['id']}/interfaces"
    ok = client.post(url, headers=tenant["headers"], json={"name": "e", "ip_address": "10.0.0.77"})
    assert ok.status_code == 201
    taken = client.post(url, headers=tenant["headers"], json={"name": "f", "ip_address": IP})
    assert taken.status_code == 400


def test_same_ip_in_other_location_is_allowed_but_not_after_moving(world):
  client, a, _, _ = world
  headers = a["headers"]
  other = client.post("/api/locations", headers=headers, json={"name": "Planta 2"}).json()["id"]
  device = client.post(
    "/api/devices", headers=headers, json={"name": "PLC-2", "location_id": other}).json()["id"]
  created = client.post(
    f"/api/devices/{device}/interfaces", headers=headers, json={"name": "e", "ip_address": IP})
  assert created.status_code == 201

  moved = client.put(
    f"/api/devices/{device}", headers=headers, json={"location_id": a["location_id"]})
  assert moved.status_code == 400 and IP in moved.json()["detail"]
  bulk = client.patch("/api/devices/bulk", headers=headers, json={
    "ids": [device], "location_id": a["location_id"]}).json()
  assert bulk["updated_count"] == 0 and IP in bulk["skipped"][0]["reason"]


def test_exports_have_only_own_rows(world):
  client, a, b, _ = world
  from app.api.import_export import SUPPORTED_ENTITIES

  for entity in SUPPORTED_ENTITIES:
    if entity == "credentials":
      continue
    export = client.post("/api/import-export/export", headers=a["headers"], data={
      "entity_type": entity, "format": "json"})
    assert export.status_code == 200, (entity, export.text)
    url = f"/api/import-export/download/{export.json()['filename']}"
    content = client.get(url, headers=a["headers"]).text
    assert a["mark"] in content or entity == "network_levels", entity
    assert b["mark"] not in content, entity
    assert "tenant_id" not in content and "hashed_password" not in content, entity
    assert client.get(url, headers=b["headers"]).status_code == 404
  own = client.get("/api/import-export/export/credentials", headers=a["headers"]).text
  assert f"clave-{a['mark']}" in own and b["mark"] not in own


def test_audit_goes_to_the_tenant_that_acted(world):
  client, a, b, _ = world
  client.post("/api/locations", headers=a["headers"], json={"name": "Auditada"})
  mine = client.get("/api/audit", headers=a["headers"]).json()
  theirs = client.get("/api/audit", headers=b["headers"]).json()
  assert "Auditada" in json.dumps(mine) and "Auditada" not in json.dumps(theirs)
