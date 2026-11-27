from datetime import datetime, timedelta

import pytest

from tests.conftest import NO_AUTH_STATUSES


@pytest.fixture()
def monitored_iface(device_factory, interface_factory):
  device = device_factory(name="PLC-MON")
  return interface_factory(device.id, name="eth0", ip_address="10.0.0.50")


@pytest.fixture()
def monitoring_config(db_session):
  from app.models.monitoring import MonitoringConfig

  config = MonitoringConfig(
    enabled=True, ping_interval_seconds=300, ping_timeout_seconds=5,
    ping_count=3, history_retention_days=30,
  )
  db_session.add(config)
  db_session.commit()
  return config


# ========== MONITORING ==========

def test_monitoring_status_counts_latest_state_per_interface(
  client, admin_headers, device_factory, interface_factory, status_factory
):
  device = device_factory(name="PLC")
  up = interface_factory(device.id, name="eth0", ip_address="10.0.0.1")
  down = interface_factory(device.id, name="eth1", ip_address="10.0.0.2")
  interface_factory(device.id, name="eth2", ip_address="10.0.0.3")  # sin historial
  interface_factory(device.id, name="eth3")  # sin IP: no se monitorea

  now = datetime.utcnow()
  status_factory(up.id, "offline", checked_at=now - timedelta(minutes=10))
  status_factory(up.id, "online", checked_at=now)  # el ultimo manda
  status_factory(down.id, "offline", checked_at=now)

  body = client.get("/api/monitoring/status", headers=admin_headers).json()
  assert body["total_interfaces"] == 3
  assert (body["online"], body["offline"], body["unknown"]) == (1, 1, 1)


def test_interface_history_and_uptime(client, admin_headers, monitored_iface, status_factory):
  now = datetime.utcnow()
  for minutes, state in [(1, "online"), (2, "online"), (3, "online"), (4, "offline")]:
    status_factory(monitored_iface.id, state, checked_at=now - timedelta(minutes=minutes))
  status_factory(monitored_iface.id, "offline", checked_at=now - timedelta(hours=48))  # fuera de rango

  body = client.get(
    f"/api/monitoring/history/{monitored_iface.id}?hours=24", headers=admin_headers
  ).json()
  assert len(body["history"]) == 4
  assert body["uptime_percentage"] == 75.0
  assert body["device_name"] == "PLC-MON"


def test_manual_ping_records_result(
  client, admin_headers, db_session, monitored_iface, monitoring_config, monkeypatch
):
  import app.api.monitoring as monitoring_module
  from app.models.monitoring import DeviceStatusHistory

  calls = []

  def fake_ping(ip, timeout=5, count=3):
    calls.append((ip, timeout, count))
    return True, 4.2

  monkeypatch.setattr(monitoring_module, "ping_host", fake_ping)
  body = client.post(f"/api/monitoring/ping/{monitored_iface.id}", headers=admin_headers).json()
  assert body["online"] is True
  assert body["latency_ms"] == 4.2
  assert calls == [("10.0.0.50", 5, 3)]  # usa timeout/count de la config

  saved = db_session.query(DeviceStatusHistory).filter_by(interface_id=monitored_iface.id).all()
  assert [s.status for s in saved] == ["online"]


def test_manual_ping_without_ip_returns_400(client, admin_headers, device_factory, interface_factory):
  device = device_factory(name="SinIP")
  iface = interface_factory(device.id, name="eth0")
  assert client.post(f"/api/monitoring/ping/{iface.id}", headers=admin_headers).status_code == 400


def test_monitoring_missing_interface_returns_404(client, admin_headers):
  assert client.get("/api/monitoring/history/999", headers=admin_headers).status_code == 404
  assert client.post("/api/monitoring/ping/999", headers=admin_headers).status_code == 404


def test_monitoring_config_read_and_admin_update(
  client, admin_headers, regular_headers, monitoring_config
):
  assert client.get("/api/monitoring/config", headers=regular_headers).json()["ping_count"] == 3

  denied = client.put("/api/monitoring/config", headers=regular_headers, json={"ping_count": 1})
  assert denied.status_code == 403

  updated = client.put("/api/monitoring/config", headers=admin_headers, json={"ping_count": 5})
  assert updated.json()["ping_count"] == 5
  assert updated.json()["ping_interval_seconds"] == 300  # el resto no cambia


def test_monitoring_config_missing_returns_404(client, admin_headers):
  assert client.get("/api/monitoring/config", headers=admin_headers).status_code == 404


# ========== ALERTS ==========

def test_alert_lifecycle_acknowledge_then_resolve(
  client, admin_headers, admin_user, monitored_iface, alert_factory
):
  alert = alert_factory(monitored_iface.id)

  acked = client.post(f"/api/alerts/{alert.id}/acknowledge", headers=admin_headers)
  assert acked.status_code == 200
  assert acked.json()["status"] == "acknowledged"
  assert acked.json()["acknowledged_by_name"] == admin_user.username

  # solo se reconoce una alerta activa
  assert client.post(f"/api/alerts/{alert.id}/acknowledge", headers=admin_headers).status_code == 400

  resolved = client.post(f"/api/alerts/{alert.id}/resolve", headers=admin_headers)
  assert resolved.json()["status"] == "resolved"
  assert resolved.json()["resolved_by_name"] == admin_user.username
  assert client.post(f"/api/alerts/{alert.id}/resolve", headers=admin_headers).status_code == 400


def test_list_alerts_filters(client, admin_headers, monitored_iface, alert_factory):
  alert_factory(monitored_iface.id, title="A", severity="critical", status="active")
  alert_factory(monitored_iface.id, title="B", severity="warning", status="resolved")

  active = client.get("/api/alerts?status=active", headers=admin_headers).json()
  assert [a["title"] for a in active] == ["A"]
  assert active[0]["device_name"] == "PLC-MON"
  critical = client.get("/api/alerts?severity=critical", headers=admin_headers).json()
  assert [a["title"] for a in critical] == ["A"]


def test_alert_not_found(client, admin_headers):
  assert client.get("/api/alerts/999", headers=admin_headers).status_code == 404
  assert client.post("/api/alerts/999/acknowledge", headers=admin_headers).status_code == 404


def test_alert_config_crud_admin_only(client, admin_headers, regular_headers, monitored_iface):
  payload = {"name": "PLC critico", "interface_id": monitored_iface.id, "severity": "critical"}
  assert client.post("/api/alerts/configs", headers=regular_headers, json=payload).status_code == 403

  created = client.post("/api/alerts/configs", headers=admin_headers, json=payload)
  assert created.status_code == 200
  cfg = created.json()
  assert cfg["device_name"] == "PLC-MON"

  updated = client.put(
    f"/api/alerts/configs/{cfg['id']}", headers=admin_headers, json={"offline_threshold": 5}
  )
  assert updated.json()["offline_threshold"] == 5
  assert updated.json()["severity"] == "critical"


def test_alert_config_unknown_interface_returns_404(client, admin_headers):
  response = client.post(
    "/api/alerts/configs", headers=admin_headers, json={"name": "X", "interface_id": 999}
  )
  assert response.status_code == 404


def test_default_alert_config_cannot_be_deleted(client, admin_headers):
  first = client.post("/api/alerts/configs", headers=admin_headers, json={"name": "Global"}).json()
  assert first["id"] == 1
  assert client.delete("/api/alerts/configs/1", headers=admin_headers).status_code == 400

  second = client.post("/api/alerts/configs", headers=admin_headers, json={"name": "Otra"}).json()
  assert client.delete(f"/api/alerts/configs/{second['id']}", headers=admin_headers).status_code == 200


def test_list_alert_configs(client, admin_headers):
  client.post("/api/alerts/configs", headers=admin_headers, json={"name": "Global"})
  response = client.get("/api/alerts/configs", headers=admin_headers)
  assert response.status_code == 200
  assert [c["name"] for c in response.json()] == ["Global"]


def test_alerts_require_authentication(client):
  assert client.get("/api/alerts").status_code in NO_AUTH_STATUSES
  assert client.get("/api/monitoring/status").status_code in NO_AUTH_STATUSES


def test_monitoring_config_validates_and_reschedules(client, admin_headers, monitoring_config, monkeypatch):
  import app.api.monitoring as monitoring_module

  applied = []
  monkeypatch.setattr(monitoring_module, "reschedule_ping_job", applied.append)

  assert client.put("/api/monitoring/config", headers=admin_headers, json={"ping_interval_seconds": 5}).status_code == 400
  assert client.put("/api/monitoring/config", headers=admin_headers, json={"ping_count": 0}).status_code == 400
  assert applied == []

  ok = client.put("/api/monitoring/config", headers=admin_headers, json={"ping_interval_seconds": 120})
  assert ok.json()["ping_interval_seconds"] == 120
  assert applied == [120]  # se aplica sin reiniciar el servicio

  client.put("/api/monitoring/config", headers=admin_headers, json={"ping_count": 2})
  assert applied == [120]  # cambiar otra cosa no reprograma
