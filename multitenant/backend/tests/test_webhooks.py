from types import SimpleNamespace

import pytest

from tests.conftest import NO_AUTH_STATUSES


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


@pytest.fixture()
def fake_receivers(monkeypatch):
  """Receptores HTTP simulados: `down` es el set de URLs que responden 500.
  Se reemplaza el httpx del modulo de webhooks (no la clase httpx.Client, que
  tambien usa el TestClient)."""
  import app.utils.webhooks as webhooks_module

  state = SimpleNamespace(down=set(), calls=[], status=None)

  class FakeClient:
    def __enter__(self):
      return self

    def __exit__(self, *exc):
      return False

    def post(self, url, content, headers, timeout):
      state.calls.append((url, content, headers))
      if state.status is not None:
        return SimpleNamespace(status_code=next(state.status))
      return SimpleNamespace(status_code=500 if url in state.down else 200)

  monkeypatch.setattr(webhooks_module, "httpx", SimpleNamespace(Client=FakeClient))
  return state


def _add_webhooks(db_session, *specs):
  from app.models.webhook import WebhookConfig

  for name, events in specs:
    db_session.add(WebhookConfig(name=name, url=f"http://{name}", events=events, enabled=True))
  db_session.commit()


def _send_all(client, admin_headers):
  response = client.post("/api/webhooks/send-all-devices", headers=admin_headers)
  assert response.status_code == 200
  return response.json()


def test_send_all_devices_reports_real_result(
  client, admin_headers, device_factory, db_session, fake_receivers
):
  import json

  _add_webhooks(db_session, ("zabbix", ["device.created"]), ("otro", ["device.deleted"]))
  for name in ("D1", "D2", "D3"):
    device_factory(name=name)

  result = _send_all(client, admin_headers)
  assert result == {"total": 3, "webhooks": 1, "sent": 3, "errors": 0, "unreachable": []}
  assert [json.loads(c[1])["data"]["name"] for c in fake_receivers.calls] == ["D1", "D2", "D3"]
  assert {c[0] for c in fake_receivers.calls} == {"http://zabbix"}


def test_send_all_devices_counts_failures(
  client, admin_headers, device_factory, db_session, fake_receivers
):
  """Antes respondia sent=total, errors=0 aunque el receptor fallara."""
  _add_webhooks(db_session, ("bien", ["device.created"]), ("caido", ["device.created"]))
  fake_receivers.down.add("http://caido")
  for i in range(5):
    device_factory(name=f"D{i}")

  result = _send_all(client, admin_headers)
  assert result["sent"] == 0 and result["errors"] == 5
  assert result["unreachable"] == ["caido"]
  # tras 3 fallos seguidos no se insiste con el caido; el otro recibe todo
  urls = [c[0] for c in fake_receivers.calls]
  assert urls.count("http://caido") == 3
  assert urls.count("http://bien") == 5


def test_send_all_devices_intermittent_failure_does_not_abandon(
  client, admin_headers, device_factory, db_session, fake_receivers
):
  _add_webhooks(db_session, ("inestable", ["device.created"]))
  for i in range(4):
    device_factory(name=f"D{i}")
  fake_receivers.status = iter([200, 500, 200, 200])

  result = _send_all(client, admin_headers)
  assert (result["sent"], result["errors"], result["unreachable"]) == (3, 1, [])


def test_send_all_devices_without_subscribed_webhook(
  client, admin_headers, device_factory, db_session, fake_receivers
):
  _add_webhooks(db_session, ("solo-bajas", ["device.deleted"]))
  device_factory(name="D1")

  result = _send_all(client, admin_headers)
  assert result == {"total": 1, "webhooks": 0, "sent": 0, "errors": 0, "unreachable": []}
  assert fake_receivers.calls == []


def test_webhooks_require_authentication(client):
  assert client.get("/api/webhooks").status_code in NO_AUTH_STATUSES


