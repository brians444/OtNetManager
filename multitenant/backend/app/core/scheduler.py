"""APScheduler configuration for background tasks

Jobs:
- ping_devices: Periodic ping of all device interfaces
- cleanup_history: Clean old status history
"""
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
import logging
import platform
import subprocess
import threading
import time

from .database import SessionLocal
from .tenancy import set_context

logger = logging.getLogger(__name__)


def _broadcast_sync(tenant_id: int, topic: str, message: dict):
  """Envia un broadcast de WebSocket desde un hilo del scheduler.

  Las conexiones viven en el loop de uvicorn, no en este hilo (que ni
  siquiera tiene loop: asyncio.get_event_loop() falla aca). Por eso se
  agenda la corrutina en el loop principal registrado al arrancar."""
  import asyncio
  from . import websocket as websocket_module
  loop = websocket_module.get_main_loop()
  if loop is None or loop.is_closed() or not loop.is_running():
    logger.debug("WebSocket broadcast skipped: loop principal no disponible")
    return
  try:
    asyncio.run_coroutine_threadsafe(
      websocket_module.manager.broadcast(tenant_id, topic, message), loop
    )
  except Exception as e:
    logger.warning(f"WebSocket broadcast failed: {e}")

# Global scheduler instance
scheduler: BackgroundScheduler = None

# Se activa al apagar el backend. Los hilos del executor no son daemon: sin
# esto, Python espera a que termine la ronda de ping en curso antes de salir
# (con equipos caidos, cada uno tarda timeout x count segundos).
_stop_event = threading.Event()


class PingInterrupted(Exception):
  """El backend se esta apagando: el ping se corto y no tiene resultado."""


def _run_ping_command(cmd: list, timeout: float) -> tuple:
  """Corre el ping y devuelve (returncode, stdout). Lo mata si se apaga el
  backend (PingInterrupted) o si pasa el timeout (TimeoutExpired)."""
  kwargs = {}
  if platform.system().lower() == "windows":
    kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
  proc = subprocess.Popen(
    cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, **kwargs
  )
  deadline = time.monotonic() + timeout
  try:
    while True:
      try:
        stdout, _ = proc.communicate(timeout=0.25)
        return proc.returncode, stdout or ""
      except subprocess.TimeoutExpired:
        if _stop_event.is_set():
          raise PingInterrupted()
        if time.monotonic() >= deadline:
          raise
  finally:
    if proc.poll() is None:
      proc.kill()
      proc.communicate()


def get_scheduler() -> BackgroundScheduler:
  """Get the global scheduler instance"""
  global scheduler
  return scheduler


def ping_host(ip_address: str, timeout: int = 5, count: int = 3) -> tuple[bool, float | None]:
  """
  Ping a host and return (is_online, latency_ms)
  Cross-platform implementation using subprocess
  """
  try:
    # Determine the ping command based on platform
    if platform.system().lower() == "windows":
      cmd = ["ping", "-n", str(count), "-w", str(timeout * 1000), ip_address]
    else:
      cmd = ["ping", "-c", str(count), "-W", str(timeout), ip_address]

    returncode, output = _run_ping_command(cmd, timeout * count + 5)

    if returncode == 0:
      # Parse latency from output
      if platform.system().lower() == "windows":
        # Windows: "Average = 5ms"
        for line in output.split('\n'):
          if 'Average' in line or 'Media' in line:
            parts = line.split('=')
            if len(parts) >= 2:
              latency_str = parts[-1].strip().replace('ms', '').replace('MS', '')
              try:
                return True, float(latency_str)
              except ValueError:
                pass
      else:
        # Linux/Mac: "rtt min/avg/max/mdev = 1.234/2.345/3.456/0.789 ms"
        for line in output.split('\n'):
          if 'rtt' in line or 'round-trip' in line:
            parts = line.split('=')
            if len(parts) >= 2:
              stats = parts[1].strip().split('/')
              if len(stats) >= 2:
                try:
                  return True, float(stats[1])
                except ValueError:
                  pass
      # Online but couldn't parse latency
      return True, None
    else:
      return False, None
  except subprocess.TimeoutExpired:
    return False, None
  except PingInterrupted:
    raise
  except Exception as e:
    logger.error(f"Error pinging {ip_address}: {e}")
    return False, None


def select_alert_config(db, interface_id: int):
  """Config de alerta que aplica a una interfaz: la especifica si existe, si
  no la global (interface_id NULL). Se ordena por "IS NULL" y no por
  interface_id DESC porque PostgreSQL pone los NULL primero en orden
  descendente: con DESC ganaria siempre la global."""
  from ..models.monitoring import AlertConfig

  return db.query(AlertConfig).filter(
    (AlertConfig.interface_id == interface_id) | (AlertConfig.interface_id.is_(None)),
    AlertConfig.enabled.is_(True),
  ).order_by(AlertConfig.interface_id.is_(None), AlertConfig.id).first()


def active_tenant_ids() -> list[int]:
  from ..models.tenant import Tenant

  with SessionLocal() as db:
    return [row[0] for row in db.query(Tenant.id).filter(Tenant.is_active.is_(True)).order_by(Tenant.id)]


def tenant_session(tenant_id: int) -> Session:
  """Los jobs recorren los tenants de a uno, con el mismo aislamiento que la
  API: no hay ninguna sesion que vea los datos de todos."""
  db = SessionLocal()
  set_context(db, tenant_id=tenant_id)
  return db


# Inicio de la ultima ronda de ping por tenant (time.monotonic)
_last_ping: dict[int, float] = {}


def ping_due_tenants():
  """Job: mide los tenants cuyo intervalo de ping ya paso"""
  from ..models.monitoring import MonitoringConfig

  for tenant_id in active_tenant_ids():
    if _stop_event.is_set():
      return
    with tenant_session(tenant_id) as db:
      config = db.query(MonitoringConfig).first()
      interval = (config and config.ping_interval_seconds) or DEFAULT_PING_INTERVAL_SECONDS
    now = time.monotonic()
    last = _last_ping.get(tenant_id)
    # Medio tick de tolerancia: el job no corre exactamente cada 30 s
    if last is not None and now - last < interval - MIN_PING_INTERVAL_SECONDS / 2:
      continue
    _last_ping[tenant_id] = now
    ping_tenant_devices(tenant_id)


def ping_tenant_devices(tenant_id: int):
  """Ping all device interfaces of a tenant and update its alerts"""
  from ..models.user import Device, DeviceInterface
  from ..models.monitoring import DeviceStatusHistory, MonitoringConfig, Alert, AlertStatus

  OPEN_ALERT_STATUSES = (AlertStatus.ACTIVE.value, AlertStatus.ACKNOWLEDGED.value)

  db = tenant_session(tenant_id)
  try:
    # Get monitoring config
    config = db.query(MonitoringConfig).first()
    if not config or not config.enabled:
      logger.info(f"Tenant {tenant_id}: monitoring is disabled, skipping ping job")
      return

    # Get all interfaces with IP addresses, excluding devices with
    # monitoring deshabilitado individualmente
    interfaces = db.query(DeviceInterface).join(Device).filter(
      DeviceInterface.ip_address.isnot(None),
      DeviceInterface.ip_address != "",
      Device.monitoring_enabled.is_(True)
    ).all()

    logger.info(f"Pinging {len(interfaces)} interfaces...")

    for interface in interfaces:
      if _stop_event.is_set():
        break
      try:
        is_online, latency = ping_host(
          interface.ip_address,
          timeout=config.ping_timeout_seconds,
          count=config.ping_count
        )
      except PingInterrupted:
        break  # sin resultado: no se registra como offline

      status = "online" if is_online else "offline"

      # Record status history
      history = DeviceStatusHistory(
        interface_id=interface.id,
        status=status,
        latency_ms=latency
      )
      db.add(history)
      db.flush()  # la sesion no hace autoflush: sin esto no se contaria este chequeo

      # Check for alerts
      if not is_online:
        # Count recent offline statuses
        recent_offline = db.query(DeviceStatusHistory).filter(
          DeviceStatusHistory.interface_id == interface.id,
          DeviceStatusHistory.status == "offline",
          DeviceStatusHistory.checked_at >= datetime.utcnow() - timedelta(hours=1)
        ).count()

        # Get alert config (interface-specific or global)
        alert_config = select_alert_config(db, interface.id)

        if alert_config and recent_offline >= alert_config.offline_threshold:
          # Una alerta reconocida sigue abierta (el equipo sigue caido): no se
          # crea otra hasta que se resuelva.
          existing_alert = db.query(Alert).filter(
            Alert.interface_id == interface.id,
            Alert.status.in_(OPEN_ALERT_STATUSES)
          ).first()

          if not existing_alert:
            # Create new alert
            device = interface.device
            alert = Alert(
              interface_id=interface.id,
              alert_config_id=alert_config.id,
              title=f"Device Offline: {device.name}",
              message=f"Interface {interface.name} ({interface.ip_address}) has been offline for {recent_offline} consecutive checks.",
              severity=alert_config.severity
            )
            db.add(alert)
            logger.warning(f"Alert created for interface {interface.id}: {interface.ip_address}")
            _broadcast_sync(tenant_id, "alerts", {"type": "alert_created"})

      else:
        # Device came back online - resolve any open alerts (active or acknowledged)
        active_alerts = db.query(Alert).filter(
          Alert.interface_id == interface.id,
          Alert.status.in_(OPEN_ALERT_STATUSES)
        ).all()

        for alert in active_alerts:
          alert.status = AlertStatus.RESOLVED.value
          alert.resolved_at = datetime.utcnow()
          logger.info(f"Auto-resolved alert for interface {interface.id}")

    # Si se interrumpio, se guarda lo ya medido (cada interfaz es independiente)
    db.commit()
    if _stop_event.is_set():
      logger.info("Ping job interrumpido por el apagado del backend")
      return
    logger.info("Ping job completed")

    # Broadcast via WebSocket
    _broadcast_sync(tenant_id, "monitoring", {"type": "device_status_update"})
    _broadcast_sync(tenant_id, "dashboard", {"type": "stats_update"})

  except Exception as e:
    logger.error(f"Error in ping job: {e}")
    db.rollback()
  finally:
    db.close()


def cleanup_old_status_history():
  """Job: Clean up old device status history"""
  from ..models.monitoring import DeviceStatusHistory, MonitoringConfig

  for tenant_id in active_tenant_ids():
    try:
      with tenant_session(tenant_id) as db:
        config = db.query(MonitoringConfig).first()
        if not config:
          continue
        cutoff_date = datetime.utcnow() - timedelta(days=config.history_retention_days)
        deleted = db.query(DeviceStatusHistory).filter(
          DeviceStatusHistory.checked_at < cutoff_date
        ).delete()
        db.commit()
        logger.info(f"Tenant {tenant_id}: cleaned up {deleted} old status history records")
    except Exception as e:
      logger.error(f"Tenant {tenant_id}: error cleaning up status history: {e}")


DEFAULT_PING_INTERVAL_SECONDS = 300
MIN_PING_INTERVAL_SECONDS = 30


def init_scheduler():
  """Initialize the scheduler with default jobs"""
  global scheduler

  executors = {
    'default': ThreadPoolExecutor(5)
  }
  job_defaults = {
    'coalesce': True,
    'max_instances': 1,
    'misfire_grace_time': 60
  }

  scheduler = BackgroundScheduler(
    executors=executors,
    job_defaults=job_defaults
  )

  # Cada tenant tiene su intervalo de ping: el job corre seguido y solo mide a
  # los que les toca, asi un cambio de configuracion se aplica sin reiniciar
  scheduler.add_job(
    ping_due_tenants,
    trigger=IntervalTrigger(seconds=MIN_PING_INTERVAL_SECONDS),
    id='ping_devices',
    name='Ping all device interfaces',
    replace_existing=True
  )

  # Cleanup old history daily at 3 AM
  scheduler.add_job(
    cleanup_old_status_history,
    trigger=CronTrigger(hour=3, minute=0),
    id='cleanup_history',
    name='Cleanup old status history',
    replace_existing=True
  )

  return scheduler


def start_scheduler():
  """Start the scheduler"""
  global scheduler
  if scheduler is None:
    scheduler = init_scheduler()

  if not scheduler.running:
    _stop_event.clear()
    scheduler.start()
    logger.info("Scheduler started")


def shutdown_scheduler():
  """Shutdown the scheduler"""
  global scheduler
  _stop_event.set()
  if scheduler and scheduler.running:
    scheduler.shutdown(wait=False)
    logger.info("Scheduler shutdown")
