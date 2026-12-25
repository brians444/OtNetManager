from datetime import datetime, timedelta

import pytest


@pytest.fixture()
def audit_factory(db_session):
  from app.models.audit_log import AuditLog

  def _make(action="CREATE", resource_type="device", resource_id=None, username="admin_test",
            user_id=None, details=None, created_at=None):
    kwargs = {"created_at": created_at} if created_at else {}
    log = AuditLog(
      action=action, resource_type=resource_type, resource_id=resource_id,
      username=username, user_id=user_id, details=details, **kwargs,
    )
    db_session.add(log)
    db_session.commit()
    db_session.refresh(log)
    return log
  return _make


# ========== AUDIT ==========

def test_audit_endpoints_admin_only(client, regular_headers):
  for url in ["/api/audit", "/api/audit/count", "/api/audit/actions",
              "/api/audit/resources", "/api/audit/users"]:
    assert client.get(url, headers=regular_headers).status_code == 403, url


def test_audit_filters_and_count(client, admin_headers, admin_user, audit_factory):
  old = datetime.utcnow() - timedelta(days=10)
  audit_factory("CREATE", "device", user_id=admin_user.id, created_at=old)
  audit_factory("UPDATE", "device", user_id=admin_user.id)
  audit_factory("DELETE", "subnet", username="otro", user_id=None)

  logs = client.get("/api/audit?resource_type=device", headers=admin_headers).json()
  assert [l["action"] for l in logs] == ["UPDATE", "CREATE"]  # mas reciente primero

  assert client.get("/api/audit/count?action=DELETE", headers=admin_headers).json() == {"count": 1}
  assert client.get("/api/audit/count?username=otr", headers=admin_headers).json() == {"count": 1}

  since = (datetime.utcnow() - timedelta(days=1)).isoformat()
  recent = client.get(f"/api/audit/count?date_from={since}", headers=admin_headers).json()
  assert recent == {"count": 2}

  assert sorted(client.get("/api/audit/actions", headers=admin_headers).json()) == [
    "CREATE", "DELETE", "UPDATE"
  ]
  assert sorted(client.get("/api/audit/resources", headers=admin_headers).json()) == ["device", "subnet"]
  users = client.get("/api/audit/users", headers=admin_headers).json()
  assert users == [{"id": admin_user.id, "username": "admin_test"}]  # sin user_id se omite


def test_audit_middleware_records_write_requests(client, admin_headers, db_session):
  from app.models.audit_log import AuditLog

  client.post("/api/locations", headers=admin_headers, json={"name": "Auditada"})
  db_session.expire_all()
  assert db_session.query(AuditLog).filter(AuditLog.action == "CREATE").count() >= 1


# ========== DEVICE NOTES ==========

def test_device_notes_crud(client, admin_headers, admin_user, device_factory):
  device = device_factory(name="PLC")
  created = client.post(
    f"/api/devices/{device.id}/notes", headers=admin_headers, json={"content": "Cambio de CPU"}
  )
  assert created.status_code == 201
  note = created.json()
  assert note["username"] == admin_user.username

  listed = client.get(f"/api/devices/{device.id}/notes", headers=admin_headers).json()
  assert [n["content"] for n in listed] == ["Cambio de CPU"]

  updated = client.put(
    f"/api/device-notes/{note['id']}", headers=admin_headers, json={"content": "Editada"}
  )
  assert updated.json()["content"] == "Editada"

  assert client.delete(f"/api/device-notes/{note['id']}", headers=admin_headers).status_code == 204
  assert client.get(f"/api/devices/{device.id}/notes", headers=admin_headers).json() == []


def test_device_note_only_owner_or_admin_can_edit(
  regular_operator, client, admin_headers, regular_headers, device_factory
):
  device = device_factory(name="PLC")
  admin_note = client.post(
    f"/api/devices/{device.id}/notes", headers=admin_headers, json={"content": "del admin"}
  ).json()
  own_note = client.post(
    f"/api/devices/{device.id}/notes", headers=regular_headers, json={"content": "mia"}
  ).json()

  assert client.put(
    f"/api/device-notes/{admin_note['id']}", headers=regular_headers, json={"content": "x"}
  ).status_code == 403
  assert client.delete(f"/api/device-notes/{admin_note['id']}", headers=regular_headers).status_code == 403

  assert client.put(
    f"/api/device-notes/{own_note['id']}", headers=regular_headers, json={"content": "editada"}
  ).status_code == 200
  # el admin puede tocar la de cualquiera
  assert client.delete(f"/api/device-notes/{own_note['id']}", headers=admin_headers).status_code == 204


def test_device_notes_missing_resources(client, admin_headers):
  assert client.get("/api/devices/999/notes", headers=admin_headers).status_code == 404
  assert client.post("/api/devices/999/notes", headers=admin_headers, json={"content": "x"}).status_code == 404
  assert client.put("/api/device-notes/999", headers=admin_headers, json={"content": "x"}).status_code == 404


# ========== DEVICE HISTORY ==========

def test_device_history_from_audit_log(client, admin_headers, device_factory, audit_factory):
  device = device_factory(name="PLC")
  now = datetime.utcnow()
  audit_factory(
    "CREATE", "device", resource_id=device.id, created_at=now - timedelta(minutes=5),
    details={"name": "PLC", "password": "no-debe-salir", "hostname": ""},
  )
  audit_factory(
    "UPDATE", "device", resource_id=device.id, created_at=now,
    details={"changes": [{"field": "model", "old_value": "S7-1200", "new_value": "S7-1500"}]},
  )
  audit_factory("UPDATE", "device", resource_id=device.id + 1)  # otro dispositivo

  history = client.get(f"/api/devices/{device.id}/history", headers=admin_headers).json()
  assert [h["action"] for h in history] == ["UPDATE", "CREATE"]
  assert history[0]["changes"] == [
    {"field": "model", "old_value": "S7-1200", "new_value": "S7-1500"}
  ]
  create_fields = {c["field"] for c in history[1]["changes"]}
  assert create_fields == {"name"}  # sin password ni campos vacios


def test_device_history_missing_device(client, admin_headers):
  assert client.get("/api/devices/999/history", headers=admin_headers).status_code == 404
