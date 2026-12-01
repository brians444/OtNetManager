"""Permisos por rol en la API: sin rol un usuario no admin solo lee; los roles
habilitan cada tipo de escritura. Ver require_permission en app/core/deps.py."""
import pytest
from sqlalchemy import create_engine, text

from tests.conftest import assign_role

DEVICE = {"name": "PLC-NUEVO"}
SUBNET = {
  "name": "OT", "subnet": "10.9.0.0/24", "default_gateway": "10.9.0.1",
  "netmask": "255.255.255.0", "max_devices": 50,
}


@pytest.fixture()
def device(device_factory):
  return device_factory(name="PLC-1")


def _write_statuses(client, headers, device, alert_id):
  return {
    "device_create": client.post("/api/devices", headers=headers, json=DEVICE).status_code,
    "device_update": client.put(f"/api/devices/{device.id}", headers=headers, json={"brand": "X"}).status_code,
    "device_delete": client.delete(f"/api/devices/{device.id}", headers=headers).status_code,
    "subnet_create": client.post("/api/subnets", headers=headers, json=SUBNET).status_code,
    "location_manage": client.post("/api/locations", headers=headers, json={"name": "Nueva"}).status_code,
    "alert_manage": client.post(f"/api/alerts/{alert_id}/acknowledge", headers=headers).status_code,
  }


@pytest.fixture()
def alert_id(device, interface_factory, alert_factory):
  iface = interface_factory(device.id, ip_address="10.0.0.1")
  return alert_factory(iface.id).id


def test_user_without_role_is_read_only(client, regular_headers, device, alert_id):
  assert client.get("/api/devices", headers=regular_headers).status_code == 200
  assert client.get("/api/subnets", headers=regular_headers).status_code == 200
  assert client.get("/api/locations", headers=regular_headers).status_code == 200

  statuses = _write_statuses(client, regular_headers, device, alert_id)
  assert set(statuses.values()) == {403}, statuses


def test_viewer_is_read_only(client, db_session, regular_user, regular_headers, seed_permissions, device, alert_id):
  assign_role(db_session, regular_user, seed_permissions["viewer"])
  statuses = _write_statuses(client, regular_headers, device, alert_id)
  assert set(statuses.values()) == {403}, statuses


def test_operator_edits_devices_but_cannot_delete_or_manage_subnets(
  client, regular_operator, regular_headers, device, alert_id
):
  statuses = _write_statuses(client, regular_headers, device, alert_id)
  assert statuses == {
    "device_create": 201,
    "device_update": 200,
    "device_delete": 403,
    "subnet_create": 403,
    "location_manage": 201,
    "alert_manage": 200,
  }


def test_admin_bypasses_permissions(client, admin_headers, device, alert_id):
  statuses = _write_statuses(client, admin_headers, device, alert_id)
  assert statuses["device_create"] == 201 and statuses["subnet_create"] == 201
  assert statuses["device_delete"] in (200, 204)


def test_forbidden_response_names_the_permission(client, regular_headers):
  response = client.post("/api/devices", headers=regular_headers, json=DEVICE)
  assert response.json()["detail"] == "Permission required: device_create"


def test_migration_adds_new_permissions_to_seeded_database(tmp_path, monkeypatch):
  """Una base ya sembrada (antes de 2_6_0) recibe los permisos nuevos y los
  roles por defecto quedan con ellos; viewer no."""
  from pathlib import Path

  from alembic import command
  from alembic.config import Config

  url = f"sqlite:///{tmp_path / 'vieja.db'}"
  monkeypatch.setenv("ALEMBIC_OVERRIDE_DATABASE_URL", url)
  monkeypatch.chdir(Path(__file__).parent.parent)
  cfg = Config("alembic.ini")
  command.upgrade(cfg, "2_5_0")

  engine = create_engine(url)
  with engine.begin() as conn:
    conn.execute(text("INSERT INTO permissions (id, name, category) VALUES (1, 'device_read', 'device')"))
    for i, role in enumerate(("super_admin", "admin", "operator", "viewer"), 1):
      conn.execute(text("INSERT INTO roles (id, name, is_system) VALUES (:i, :n, 1)"), {"i": i, "n": role})

  command.upgrade(cfg, "head")
  command.upgrade(cfg, "head")  # idempotente

  with engine.connect() as conn:
    grants = conn.execute(text(
      "SELECT r.name, p.name FROM role_permissions rp "
      "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
    )).all()
  assert sorted(grants) == sorted(
    (role, perm)
    for role in ("super_admin", "admin", "operator")
    for perm in ("alert_manage", "location_manage")
  )

  command.downgrade(cfg, "2_5_0")
  with engine.connect() as conn:
    names = {r[0] for r in conn.execute(text("SELECT name FROM permissions"))}
  assert names == {"device_read"}
