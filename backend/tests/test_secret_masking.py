"""La API nunca devuelve la contrasena de la base ni el secreto HMAC de los
webhooks, y los formularios que no los reenvian conservan el valor guardado."""
import pytest
import yaml

import app.api.config as config_module
from app.models.webhook import WebhookConfig

PRIMARY = {
  "type": "postgresql", "host": "pg", "port": 5432, "user": "u",
  "password": "clave-principal", "name": "ipc",
}
SECONDARY = {
  "type": "sqlite", "name": "espejo", "password": "clave-secundaria", "enabled": True,
}


@pytest.fixture()
def config_file(tmp_path, monkeypatch):
  path = tmp_path / "config.yaml"
  path.write_text(yaml.safe_dump({"database": {**PRIMARY, "secondary": SECONDARY}}), encoding="utf-8")
  monkeypatch.setattr(config_module, "CONFIG_PATH", str(path))
  monkeypatch.chdir(tmp_path)  # save_config deja config_backup_*.yaml en el cwd
  return path


@pytest.fixture()
def tested(monkeypatch):
  """Registra con que contrasena se probo cada conexion, sin red."""
  calls = []

  def fake_test(db_type, host=None, port=None, user=None, password=None, name=""):
    calls.append(password)
    return config_module.ConnectionTest(success=True, message="ok")

  monkeypatch.setattr(config_module, "test_database_connection", fake_test)
  return calls


def _saved(path) -> dict:
  return yaml.safe_load(path.read_text(encoding="utf-8"))["database"]


# ========== BASE DE DATOS ==========

def test_get_database_config_hides_password(client, admin_headers, config_file):
  body = client.get("/api/config/database", headers=admin_headers).json()
  assert "password" not in body
  assert body["has_password"] is True
  assert body["host"] == "pg" and body["user"] == "u"
  assert "clave" not in str(body)


def test_dual_write_status_hides_password(client, admin_headers, config_file):
  body = client.get("/api/config/database/dual-write/status", headers=admin_headers).json()
  assert body["target"]["has_password"] is True
  assert "password" not in body["target"]
  assert "clave" not in str(body)


def test_test_connection_reuses_stored_password(client, admin_headers, config_file, tested):
  form = {k: v for k, v in PRIMARY.items() if k != "password"}
  assert client.post("/api/config/database/test", headers=admin_headers, json=form).status_code == 200
  assert client.post(
    "/api/config/database/test", headers=admin_headers, json={**form, "password": ""}
  ).status_code == 200
  assert tested == ["clave-principal", "clave-principal"]


def test_typed_password_wins_over_stored(client, admin_headers, config_file, tested):
  client.post("/api/config/database/test", headers=admin_headers, json={**PRIMARY, "password": "nueva"})
  assert tested == ["nueva"]


def test_other_database_does_not_inherit_password(client, admin_headers, config_file, tested):
  form = {k: v for k, v in PRIMARY.items() if k != "password"}
  client.post("/api/config/database/test", headers=admin_headers, json={**form, "host": "otro-servidor"})
  client.post("/api/config/database/test", headers=admin_headers, json={**form, "user": "otro"})
  assert tested == [None, None]


def test_update_keeps_password_and_secondary(client, admin_headers, config_file, tested):
  form = {k: v for k, v in PRIMARY.items() if k != "password"}
  response = client.put("/api/config/database", headers=admin_headers, json=form)
  assert response.status_code == 200
  assert "password" not in response.json()
  assert response.json()["has_password"] is True

  saved = _saved(config_file)
  assert saved["password"] == "clave-principal"
  assert saved["secondary"] == SECONDARY


def test_update_with_new_password_replaces_it(client, admin_headers, config_file, tested):
  client.put("/api/config/database", headers=admin_headers, json={**PRIMARY, "password": "rotada"})
  assert _saved(config_file)["password"] == "rotada"


# ========== WEBHOOKS ==========

HOOK = {"name": "siem", "url": "http://siem/hook", "events": ["device.created"]}


def _stored_secret(db_session, hook_id: int):
  db_session.expire_all()
  return db_session.get(WebhookConfig, hook_id).secret


def test_webhook_secret_never_returned(client, admin_headers, db_session):
  created = client.post("/api/webhooks", headers=admin_headers, json={**HOOK, "secret": "s3cr3t"})
  assert created.status_code == 201
  body = created.json()
  assert body["has_secret"] is True and "secret" not in body

  listed = client.get("/api/webhooks", headers=admin_headers).json()
  assert listed[0]["has_secret"] is True
  assert "s3cr3t" not in str(listed)
  assert _stored_secret(db_session, body["id"]) == "s3cr3t"


def test_webhook_update_without_secret_keeps_it(client, admin_headers, db_session):
  hook_id = client.post("/api/webhooks", headers=admin_headers, json={**HOOK, "secret": "s3cr3t"}).json()["id"]
  updated = client.put(f"/api/webhooks/{hook_id}", headers=admin_headers, json={**HOOK, "name": "siem-2"})
  assert updated.json()["has_secret"] is True
  assert _stored_secret(db_session, hook_id) == "s3cr3t"

  client.put(f"/api/webhooks/{hook_id}", headers=admin_headers, json={"secret": "otro"})
  assert _stored_secret(db_session, hook_id) == "otro"


@pytest.mark.parametrize("cleared", ["", None])
def test_webhook_secret_can_be_removed(client, admin_headers, db_session, cleared):
  hook_id = client.post("/api/webhooks", headers=admin_headers, json={**HOOK, "secret": "s3cr3t"}).json()["id"]
  updated = client.put(f"/api/webhooks/{hook_id}", headers=admin_headers, json={"secret": cleared})
  assert updated.json()["has_secret"] is False
  assert _stored_secret(db_session, hook_id) is None


def test_webhook_empty_secret_on_create_is_none(client, admin_headers, db_session):
  body = client.post("/api/webhooks", headers=admin_headers, json={**HOOK, "secret": ""}).json()
  assert body["has_secret"] is False
  assert _stored_secret(db_session, body["id"]) is None
