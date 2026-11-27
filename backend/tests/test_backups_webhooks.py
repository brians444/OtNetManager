import gzip
from types import SimpleNamespace

import pytest

from tests.conftest import NO_AUTH_STATUSES


# ========== BACKUPS ==========

@pytest.fixture()
def fake_sqlite_db(tmp_path, monkeypatch):
  """Apunta el backup a un .db temporal: nunca toca la base real de la app."""
  import app.api.backups as backups_module

  db_file = tmp_path / "ipcontrol.db"
  db_file.write_bytes(b"SQLite format 3\x00contenido-de-prueba")
  monkeypatch.setattr(
    backups_module, "settings",
    SimpleNamespace(database=SimpleNamespace(type="sqlite", url=f"sqlite:///{db_file}")),
  )
  return db_file


@pytest.fixture()
def backup_config(db_session):
  from app.models.monitoring import BackupConfig

  config = BackupConfig(enabled=False, retention_count=7, backup_directory="backups", compress=True)
  db_session.add(config)
  db_session.commit()
  return config


def test_create_compressed_backup_download_and_delete(
  client, admin_headers, fake_sqlite_db, backup_config
):
  created = client.post("/api/backups", headers=admin_headers)
  assert created.status_code == 200
  backup = created.json()["backup"]
  assert backup["filename"].endswith(".db.gz")
  assert backup["status"] == "completed"

  backup_file = fake_sqlite_db.parent / "backups" / backup["filename"]
  assert gzip.decompress(backup_file.read_bytes()) == fake_sqlite_db.read_bytes()

  listed = client.get("/api/backups", headers=admin_headers).json()
  assert listed["total"] == 1

  downloaded = client.get(f"/api/backups/{backup['id']}/download", headers=admin_headers)
  assert downloaded.status_code == 200
  assert downloaded.content == backup_file.read_bytes()

  assert client.delete(f"/api/backups/{backup['id']}", headers=admin_headers).status_code == 200
  assert not backup_file.exists()


def test_create_uncompressed_backup_without_config(client, admin_headers, fake_sqlite_db):
  backup = client.post("/api/backups", headers=admin_headers).json()["backup"]
  assert backup["filename"].endswith(".db")
  copied = fake_sqlite_db.parent / "backups" / backup["filename"]
  assert copied.read_bytes() == fake_sqlite_db.read_bytes()


def test_backup_rejected_for_non_sqlite(client, admin_headers, monkeypatch):
  import app.api.backups as backups_module

  monkeypatch.setattr(
    backups_module, "settings", SimpleNamespace(database=SimpleNamespace(type="postgresql", url=""))
  )
  assert client.post("/api/backups", headers=admin_headers).status_code == 400


def test_failed_backup_is_recorded(client, admin_headers, tmp_path, monkeypatch):
  import app.api.backups as backups_module

  missing = tmp_path / "no-existe.db"
  monkeypatch.setattr(
    backups_module, "settings",
    SimpleNamespace(database=SimpleNamespace(type="sqlite", url=f"sqlite:///{missing}")),
  )
  assert client.post("/api/backups", headers=admin_headers).status_code == 500

  listed = client.get("/api/backups", headers=admin_headers).json()
  assert listed["backups"][0]["status"] == "failed"
  failed_id = listed["backups"][0]["id"]
  assert client.get(f"/api/backups/{failed_id}/download", headers=admin_headers).status_code == 400


def test_backup_writes_require_admin(client, regular_headers, fake_sqlite_db):
  assert client.post("/api/backups", headers=regular_headers).status_code == 403
  assert client.get("/api/backups/1/download", headers=regular_headers).status_code == 403
  assert client.delete("/api/backups/1", headers=regular_headers).status_code == 403
  assert client.put("/api/backups/config", headers=regular_headers, json={"enabled": True}).status_code == 403


def test_backup_config_read_and_update(client, admin_headers, backup_config):
  assert client.get("/api/backups/config", headers=admin_headers).json()["retention_count"] == 7
  updated = client.put("/api/backups/config", headers=admin_headers, json={"retention_count": 3})
  assert updated.json()["retention_count"] == 3
  assert updated.json()["compress"] is True


def test_backup_missing_resources(client, admin_headers):
  assert client.get("/api/backups/config", headers=admin_headers).status_code == 404
  assert client.get("/api/backups/999/download", headers=admin_headers).status_code == 404
  assert client.delete("/api/backups/999", headers=admin_headers).status_code == 404


# ========== WEBHOOKS ==========

def test_webhook_crud_admin_only(client, admin_headers, regular_headers):
  payload = {"name": "Zabbix", "url": "http://zabbix.local/hook", "events": ["device.created"]}
  assert client.post("/api/webhooks", headers=regular_headers, json=payload).status_code == 403
  assert client.get("/api/webhooks", headers=regular_headers).status_code == 403

  created = client.post("/api/webhooks", headers=admin_headers, json=payload)
  assert created.status_code == 201
  hook = created.json()
  assert hook["enabled"] is True

  updated = client.put(f"/api/webhooks/{hook['id']}", headers=admin_headers, json={"enabled": False})
  assert updated.json()["enabled"] is False
  assert updated.json()["events"] == ["device.created"]

  assert client.delete(f"/api/webhooks/{hook['id']}", headers=admin_headers).status_code == 204
  assert client.get("/api/webhooks", headers=admin_headers).json() == []
  assert client.delete(f"/api/webhooks/{hook['id']}", headers=admin_headers).status_code == 404


def test_webhook_rejects_unknown_events(client, admin_headers):
  response = client.post(
    "/api/webhooks", headers=admin_headers,
    json={"name": "X", "url": "http://x", "events": ["device.exploded"]},
  )
  assert response.status_code == 422


def test_fire_event_only_hits_enabled_subscribed_hooks_and_signs(db_session, monkeypatch):
  import hashlib
  import hmac
  import json

  import app.utils.webhooks as webhooks_module
  from app.models.webhook import WebhookConfig

  db_session.add_all([
    WebhookConfig(name="ok", url="http://ok", events=["device.created"], enabled=True, secret="s3cr3t"),
    WebhookConfig(name="off", url="http://off", events=["device.created"], enabled=False),
    WebhookConfig(name="other", url="http://other", events=["device.deleted"], enabled=True),
  ])
  db_session.commit()

  sent = []

  def fake_post(url, content, headers, timeout):
    sent.append((url, content, headers))
    return SimpleNamespace(status_code=200)

  monkeypatch.setattr(webhooks_module.httpx, "post", fake_post)
  webhooks_module.fire_event(db_session, "device.created", {"id": 1})

  assert [s[0] for s in sent] == ["http://ok"]
  url, body, headers = sent[0]
  assert json.loads(body)["event"] == "device.created"
  expected = hmac.new(b"s3cr3t", body.encode(), hashlib.sha256).hexdigest()
  assert headers["X-Webhook-Secret"] == expected


def test_fire_single_reports_failures_without_raising(monkeypatch):
  import app.utils.webhooks as webhooks_module

  monkeypatch.setattr(
    webhooks_module.httpx, "post", lambda *a, **k: SimpleNamespace(status_code=500)
  )
  assert webhooks_module._fire_single("http://x", {"a": 1}, None) is False

  def boom(*a, **k):
    raise ConnectionError("sin red")

  monkeypatch.setattr(webhooks_module.httpx, "post", boom)
  assert webhooks_module._fire_single("http://x", {"a": 1}, None) is False


def test_send_all_devices_queues_every_device(client, admin_headers, device_factory, monkeypatch):
  import app.api.webhooks as webhooks_api

  device_factory(name="D1")
  device_factory(name="D2")
  fired = []
  monkeypatch.setattr(webhooks_api, "fire_event", lambda db, event, payload: fired.append(payload["name"]))

  response = client.post("/api/webhooks/send-all-devices", headers=admin_headers)
  assert response.json()["total"] == 2
  assert sorted(fired) == ["D1", "D2"]  # TestClient corre las background tasks


def test_webhooks_require_authentication(client):
  assert client.get("/api/webhooks").status_code in NO_AUTH_STATUSES


def test_backup_config_validates_cron_and_reschedules(client, admin_headers, backup_config, monkeypatch):
  import app.api.backups as backups_module

  applied = []
  monkeypatch.setattr(backups_module, "reschedule_backup_job", applied.append)

  bad = client.put("/api/backups/config", headers=admin_headers, json={"schedule_cron": "todos los dias"})
  assert bad.status_code == 400
  assert client.put("/api/backups/config", headers=admin_headers, json={"retention_count": 0}).status_code == 400

  ok = client.put("/api/backups/config", headers=admin_headers, json={"schedule_cron": "30 4 * * *"})
  assert ok.json()["schedule_cron"] == "30 4 * * *"
  assert applied == ["30 4 * * *"]
