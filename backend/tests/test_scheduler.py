"""Jobs en segundo plano: ping periodico con alertas, backup programado y
limpieza de historial. Corren con su propia SessionLocal, que aca se apunta
a la base en memoria del test."""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import sessionmaker

import app.core.scheduler as scheduler_module
from app.models.monitoring import (
  Alert, AlertConfig, BackupConfig, BackupHistory, DeviceStatusHistory, MonitoringConfig,
)


@pytest.fixture()
def job_env(db_session, monkeypatch):
  """SessionLocal del scheduler -> base del test; sin broadcasts reales."""
  monkeypatch.setattr(scheduler_module, "SessionLocal", sessionmaker(autoflush=False, bind=db_session.get_bind()))
  broadcasts = []
  monkeypatch.setattr(scheduler_module, "_broadcast_sync", lambda topic, msg: broadcasts.append(topic))
  return SimpleNamespace(broadcasts=broadcasts)


@pytest.fixture()
def fake_ping(monkeypatch):
  """Controla que IPs responden. Devuelve el set mutable de IPs online."""
  online = set()
  calls = []

  def _ping(ip, timeout=5, count=3):
    calls.append(ip)
    return (True, 2.0) if ip in online else (False, None)

  monkeypatch.setattr(scheduler_module, "ping_host", _ping)
  return SimpleNamespace(online=online, calls=calls)


@pytest.fixture()
def monitoring_on(db_session):
  db_session.add(MonitoringConfig(
    enabled=True, ping_interval_seconds=300, ping_timeout_seconds=1, ping_count=1,
    history_retention_days=30,
  ))
  db_session.commit()


@pytest.fixture()
def plc(device_factory, interface_factory):
  device = device_factory(name="PLC-1")
  return interface_factory(device.id, name="eth0", ip_address="10.0.0.10")


def _run_ping(db_session, times=1):
  for _ in range(times):
    scheduler_module.ping_all_devices()
  db_session.expire_all()


# ========== PING JOB ==========

def test_ping_job_skips_when_monitoring_disabled(db_session, job_env, fake_ping, plc):
  db_session.add(MonitoringConfig(enabled=False))
  db_session.commit()
  _run_ping(db_session)
  assert fake_ping.calls == []
  assert db_session.query(DeviceStatusHistory).count() == 0


def test_ping_job_records_status_and_skips_unmonitored_devices(
  db_session, job_env, fake_ping, monitoring_on, plc, device_factory, interface_factory
):
  muted = device_factory(name="Silenciado", monitoring_enabled=False)
  interface_factory(muted.id, ip_address="10.0.0.20")
  no_ip_device = device_factory(name="SinIP")
  interface_factory(no_ip_device.id, name="eth0")
  fake_ping.online.add("10.0.0.10")

  _run_ping(db_session)
  assert fake_ping.calls == ["10.0.0.10"]
  history = db_session.query(DeviceStatusHistory).all()
  assert [(h.interface_id, h.status, h.latency_ms) for h in history] == [(plc.id, "online", 2.0)]
  assert {"monitoring", "dashboard"} <= set(job_env.broadcasts)


def test_alert_created_after_offline_threshold(
  db_session, job_env, fake_ping, monitoring_on, plc
):
  db_session.add(AlertConfig(name="Global", enabled=True, offline_threshold=3, severity="critical"))
  db_session.commit()

  _run_ping(db_session, times=2)
  assert db_session.query(Alert).count() == 0  # todavia bajo el umbral

  _run_ping(db_session)
  alerts = db_session.query(Alert).all()
  assert len(alerts) == 1
  assert alerts[0].severity == "critical"
  assert "PLC-1" in alerts[0].title
  assert "alerts" in job_env.broadcasts

  _run_ping(db_session)
  assert db_session.query(Alert).count() == 1  # no duplica mientras siga activa


def test_alert_auto_resolves_when_back_online(
  db_session, job_env, fake_ping, monitoring_on, plc
):
  db_session.add(AlertConfig(name="Global", enabled=True, offline_threshold=1))
  db_session.commit()
  _run_ping(db_session)
  assert db_session.query(Alert).one().status == "active"

  fake_ping.online.add("10.0.0.10")
  _run_ping(db_session)
  alert = db_session.query(Alert).one()
  assert alert.status == "resolved"
  assert alert.resolved_at is not None


def test_interface_specific_alert_config_wins_over_global(
  db_session, job_env, fake_ping, monitoring_on, plc
):
  db_session.add_all([
    AlertConfig(name="Global", enabled=True, offline_threshold=1, severity="info"),
    AlertConfig(name="PLC", interface_id=plc.id, enabled=True, offline_threshold=1, severity="critical"),
  ])
  db_session.commit()
  _run_ping(db_session)
  assert db_session.query(Alert).one().severity == "critical"


def test_disabled_alert_config_creates_no_alerts(
  db_session, job_env, fake_ping, monitoring_on, plc
):
  db_session.add(AlertConfig(name="Global", enabled=False, offline_threshold=1))
  db_session.commit()
  _run_ping(db_session, times=3)
  assert db_session.query(Alert).count() == 0


def test_acknowledged_alert_is_not_duplicated_while_still_offline(
  db_session, job_env, fake_ping, monitoring_on, plc
):
  db_session.add(AlertConfig(name="Global", enabled=True, offline_threshold=1))
  db_session.commit()
  _run_ping(db_session)
  alert = db_session.query(Alert).one()
  alert.status = "acknowledged"
  db_session.commit()

  _run_ping(db_session)
  assert db_session.query(Alert).count() == 1


def test_scheduler_uses_configured_ping_interval(db_session, job_env, monkeypatch):
  db_session.add(MonitoringConfig(enabled=True, ping_interval_seconds=60))
  db_session.commit()
  sched = scheduler_module.init_scheduler()
  assert sched.get_job("ping_devices").trigger.interval == timedelta(seconds=60)


def test_scheduler_uses_configured_backup_cron(db_session, job_env):
  db_session.add(BackupConfig(enabled=True, schedule_cron="30 4 * * *"))
  db_session.commit()
  trigger = scheduler_module.init_scheduler().get_job("scheduled_backup").trigger
  fields = {f.name: str(f) for f in trigger.fields}
  assert (fields["hour"], fields["minute"]) == ("4", "30")


# ========== HOUSEKEEPING ==========

def test_cleanup_old_status_history(db_session, job_env, plc, status_factory):
  db_session.add(MonitoringConfig(enabled=True, history_retention_days=7))
  db_session.commit()
  status_factory(plc.id, "online", checked_at=datetime.utcnow() - timedelta(days=10))
  recent = status_factory(plc.id, "online")

  scheduler_module.cleanup_old_status_history()
  db_session.expire_all()
  assert [h.id for h in db_session.query(DeviceStatusHistory).all()] == [recent.id]


@pytest.fixture()
def fake_db_file(tmp_path, monkeypatch):
  db_file = tmp_path / "ipcontrol.db"
  db_file.write_bytes(b"datos")
  monkeypatch.setattr(
    scheduler_module, "settings",
    SimpleNamespace(database=SimpleNamespace(type="sqlite", url=f"sqlite:///{db_file}")),
  )
  import app.core.config as config_module
  monkeypatch.setattr(config_module, "settings", scheduler_module.settings)  # import local del job
  return db_file


def test_scheduled_backup_disabled_does_nothing(db_session, job_env, fake_db_file):
  db_session.add(BackupConfig(enabled=False))
  db_session.commit()
  scheduler_module.create_scheduled_backup()
  db_session.expire_all()
  assert db_session.query(BackupHistory).count() == 0


def test_scheduled_backup_applies_retention(db_session, job_env, fake_db_file):
  db_session.add(BackupConfig(enabled=True, compress=False, retention_count=2, backup_directory="bk"))
  old_files = []
  for days_ago in (3, 2):
    path = fake_db_file.parent / f"viejo_{days_ago}.db"
    path.write_bytes(b"x")
    old_files.append(path)
    db_session.add(BackupHistory(
      filename=path.name, file_path=str(path), status="completed", backup_type="scheduled",
      created_at=datetime.utcnow() - timedelta(days=days_ago),
    ))
  db_session.commit()

  scheduler_module.create_scheduled_backup()
  db_session.expire_all()
  kept = db_session.query(BackupHistory).filter_by(status="completed").all()
  assert len(kept) == 2
  assert not old_files[0].exists()  # el mas viejo se borra del disco
  assert old_files[1].exists()
  new = [b for b in kept if b.filename.startswith("ipcontrol_backup_")]
  assert len(new) == 1
  assert (fake_db_file.parent / "bk" / new[0].filename).read_bytes() == b"datos"


def test_scheduled_backup_failure_is_recorded(db_session, job_env, tmp_path, monkeypatch):
  missing = SimpleNamespace(database=SimpleNamespace(type="sqlite", url=f"sqlite:///{tmp_path / 'no.db'}"))
  import app.core.config as config_module
  monkeypatch.setattr(config_module, "settings", missing)
  db_session.add(BackupConfig(enabled=True, compress=True))
  db_session.commit()

  scheduler_module.create_scheduled_backup()
  db_session.expire_all()
  assert db_session.query(BackupHistory).one().status == "failed"


def test_init_scheduler_registers_jobs_with_defaults(job_env):
  sched = scheduler_module.init_scheduler()  # base sin configuracion
  assert {j.id for j in sched.get_jobs()} == {"ping_devices", "cleanup_history", "scheduled_backup"}
  assert sched.get_job("ping_devices").trigger.interval == timedelta(minutes=5)
  fields = {f.name: str(f) for f in sched.get_job("scheduled_backup").trigger.fields}
  assert (fields["hour"], fields["minute"]) == ("2", "0")


def test_invalid_saved_cron_falls_back_to_default(db_session, job_env):
  db_session.add(BackupConfig(enabled=True, schedule_cron="no es cron"))
  db_session.commit()
  fields = {f.name: str(f) for f in scheduler_module.init_scheduler().get_job("scheduled_backup").trigger.fields}
  assert (fields["hour"], fields["minute"]) == ("2", "0")


def test_reschedule_jobs_in_place(db_session, job_env, monkeypatch):
  sched = scheduler_module.init_scheduler()
  monkeypatch.setattr(scheduler_module, "scheduler", sched)
  scheduler_module.reschedule_ping_job(120)
  scheduler_module.reschedule_backup_job("15 1 * * *")
  assert sched.get_job("ping_devices").trigger.interval == timedelta(seconds=120)
  fields = {f.name: str(f) for f in sched.get_job("scheduled_backup").trigger.fields}
  assert (fields["hour"], fields["minute"]) == ("1", "15")


def test_acknowledged_alert_resolves_when_back_online(
  db_session, job_env, fake_ping, monitoring_on, plc
):
  db_session.add(AlertConfig(name="Global", enabled=True, offline_threshold=1))
  db_session.commit()
  _run_ping(db_session)
  db_session.query(Alert).one().status = "acknowledged"
  db_session.commit()

  fake_ping.online.add("10.0.0.10")
  _run_ping(db_session)
  assert db_session.query(Alert).one().status == "resolved"


# ========== PING PARSING ==========

@pytest.mark.parametrize("system,stdout,expected", [
  ("Windows", "Paquetes: enviados = 3\n    Mínimo = 1ms, Máximo = 3ms, Media = 2ms\n", 2.0),
  ("Windows", "Minimum = 1ms, Maximum = 9ms, Average = 5ms\n", 5.0),
  ("Linux", "rtt min/avg/max/mdev = 1.100/2.345/3.400/0.700 ms\n", 2.345),
  ("Darwin", "round-trip min/avg/max/stddev = 1.0/4.5/9.0/1.2 ms\n", 4.5),
  ("Linux", "respuesta sin estadisticas\n", None),
])
def test_ping_host_parses_latency(monkeypatch, system, stdout, expected):
  monkeypatch.setattr(scheduler_module.platform, "system", lambda: system)
  monkeypatch.setattr(scheduler_module, "_run_ping_command", lambda *a, **k: (0, stdout))
  assert scheduler_module.ping_host("10.0.0.1") == (True, expected)


def test_ping_host_offline_and_errors(monkeypatch):
  monkeypatch.setattr(scheduler_module, "_run_ping_command", lambda *a, **k: (1, ""))
  assert scheduler_module.ping_host("10.0.0.1") == (False, None)

  def timeout(*a, **k):
    raise scheduler_module.subprocess.TimeoutExpired(cmd="ping", timeout=1)

  monkeypatch.setattr(scheduler_module, "_run_ping_command", timeout)
  assert scheduler_module.ping_host("10.0.0.1") == (False, None)


# ========== APAGADO ==========

@pytest.fixture()
def stop_event():
  scheduler_module._stop_event.clear()
  yield scheduler_module._stop_event
  scheduler_module._stop_event.clear()


def _slow_command():
  """Un proceso que tarda mucho, como un ping a un equipo caido."""
  import sys
  return [sys.executable, "-c", "import time; time.sleep(30)"]


def test_ping_command_is_killed_on_shutdown(stop_event):
  import threading
  import time

  threading.Timer(0.3, stop_event.set).start()
  started = time.monotonic()
  with pytest.raises(scheduler_module.PingInterrupted):
    scheduler_module._run_ping_command(_slow_command(), timeout=60)
  assert time.monotonic() - started < 5


def test_ping_command_timeout_kills_process(stop_event):
  with pytest.raises(scheduler_module.subprocess.TimeoutExpired):
    scheduler_module._run_ping_command(_slow_command(), timeout=0.5)


def test_ping_job_stops_without_marking_offline(
  db_session, job_env, monitoring_on, device_factory, interface_factory, monkeypatch, stop_event
):
  first = interface_factory(device_factory(name="PLC-A").id, ip_address="10.0.0.1")
  interface_factory(device_factory(name="PLC-B").id, ip_address="10.0.0.2")
  calls = []

  def _ping(ip, timeout=5, count=3):
    calls.append(ip)
    if len(calls) == 1:
      return True, 1.0
    stop_event.set()  # Ctrl+C mientras se pinguea el segundo equipo
    raise scheduler_module.PingInterrupted()

  monkeypatch.setattr(scheduler_module, "ping_host", _ping)
  _run_ping(db_session)

  rows = db_session.query(DeviceStatusHistory).all()
  assert [(r.interface_id, r.status) for r in rows] == [(first.id, "online")]


# ========== ELECCION DE CONFIG DE ALERTA ==========

@pytest.mark.parametrize("global_first", [True, False])
def test_select_alert_config_prefers_interface_specific(
  db_session, plc, device_factory, interface_factory, global_first
):
  other = interface_factory(device_factory(name="PLC-2").id, ip_address="10.0.0.20")
  global_cfg = AlertConfig(name="Global", interface_id=None)
  specific = AlertConfig(name="Especifica", interface_id=plc.id)
  for cfg in ([global_cfg, specific] if global_first else [specific, global_cfg]):
    db_session.add(cfg)
    db_session.commit()

  assert scheduler_module.select_alert_config(db_session, plc.id).name == "Especifica"
  assert scheduler_module.select_alert_config(db_session, other.id).name == "Global"

  specific.enabled = False
  db_session.commit()
  assert scheduler_module.select_alert_config(db_session, plc.id).name == "Global"


def test_select_alert_config_does_not_depend_on_null_ordering(db_session):
  """En PostgreSQL 'ORDER BY interface_id DESC' pone los NULL (la global)
  primero: el orden tiene que ser por 'IS NULL', no por el valor."""
  from sqlalchemy.dialects import postgresql

  captured = {}

  class Capture:
    def __init__(self, query):
      self.query = query

    def filter(self, *a):
      return Capture(self.query.filter(*a))

    def order_by(self, *a):
      captured["sql"] = str(self.query.order_by(*a).statement.compile(dialect=postgresql.dialect()))
      return SimpleNamespace(first=lambda: None)

  original_query = db_session.query
  db_session.query = lambda *a: Capture(original_query(*a))
  try:
    scheduler_module.select_alert_config(db_session, 1)
  finally:
    db_session.query = original_query

  order_clause = captured["sql"].split("ORDER BY", 1)[1]
  assert "IS NULL" in order_clause
  assert "DESC" not in order_clause
