"""APScheduler configuration for background tasks

Jobs:
- ping_devices: Periodic ping of all device interfaces
- create_backup: Scheduled database backup
- cleanup_old_data: Clean old status history and backups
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

from .database import SessionLocal, engine
from .config import settings

logger = logging.getLogger(__name__)


def _broadcast_sync(topic: str, message: dict):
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
      websocket_module.manager.broadcast(topic, message), loop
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
  descendente (SQLite los pone ultimos): con DESC, en PostgreSQL ganaba
  siempre la global."""
  from ..models.monitoring import AlertConfig

  return db.query(AlertConfig).filter(
    (AlertConfig.interface_id == interface_id) | (AlertConfig.interface_id.is_(None)),
    AlertConfig.enabled.is_(True),
  ).order_by(AlertConfig.interface_id.is_(None), AlertConfig.id).first()


def ping_all_devices():
  """Job: Ping all device interfaces with IP addresses"""
  from ..models.user import Device, DeviceInterface
  from ..models.monitoring import DeviceStatusHistory, MonitoringConfig, Alert, AlertStatus

  OPEN_ALERT_STATUSES = (AlertStatus.ACTIVE.value, AlertStatus.ACKNOWLEDGED.value)

  db = SessionLocal()
  try:
    # Get monitoring config
    config = db.query(MonitoringConfig).first()
    if not config or not config.enabled:
      logger.info("Monitoring is disabled, skipping ping job")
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

      # Check for alerts
      if not is_online:
        # Count recent offline statuses. El +1 es este chequeo: todavia no esta
        # en la base (autoflush=False). No se hace flush aca porque en SQLite
        # bloquearia las escrituras hasta el commit, al final de la ronda.
        recent_offline = 1 + db.query(DeviceStatusHistory).filter(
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
            _broadcast_sync("alerts", {"type": "alert_created"})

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
    _broadcast_sync("monitoring", {"type": "device_status_update"})
    _broadcast_sync("dashboard", {"type": "stats_update"})

  except Exception as e:
    logger.error(f"Error in ping job: {e}")
    db.rollback()
  finally:
    db.close()


def create_scheduled_backup():
  """Job: Create a scheduled database backup"""
  from ..models.monitoring import BackupConfig, BackupHistory
  from .config import settings
  import shutil
  import gzip
  import os

  db = SessionLocal()
  try:
    # Get backup config
    config = db.query(BackupConfig).first()
    if not config or not config.enabled:
      logger.info("Scheduled backup is disabled")
      return

    # Only works with SQLite
    if settings.database.type != "sqlite":
      logger.warning("Scheduled backup only supported for SQLite databases")
      return

    # Create backup directory if it doesn't exist
    backup_dir = os.path.join(os.path.dirname(settings.database.url.replace("sqlite:///", "")), config.backup_directory)
    os.makedirs(backup_dir, exist_ok=True)

    # Generate filename
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"ipcontrol_backup_{timestamp}"

    # Get source database path
    db_path = settings.database.url.replace("sqlite:///", "")

    if config.compress:
      filename += ".db.gz"
      backup_path = os.path.join(backup_dir, filename)
      # Compress backup
      with open(db_path, 'rb') as f_in:
        with gzip.open(backup_path, 'wb') as f_out:
          shutil.copyfileobj(f_in, f_out)
    else:
      filename += ".db"
      backup_path = os.path.join(backup_dir, filename)
      # Simple copy
      shutil.copy2(db_path, backup_path)

    file_size = os.path.getsize(backup_path)

    # Record in history
    history = BackupHistory(
      filename=filename,
      file_path=backup_path,
      file_size=file_size,
      backup_type="scheduled",
      status="completed"
    )
    db.add(history)
    db.commit()

    logger.info(f"Scheduled backup created: {filename} ({file_size} bytes)")

    # Cleanup old backups
    cleanup_old_backups(db, config.retention_count)

  except Exception as e:
    logger.error(f"Error creating scheduled backup: {e}")
    # Record failed backup
    history = BackupHistory(
      filename=f"failed_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
      file_path="",
      backup_type="scheduled",
      status="failed",
      error_message=str(e)
    )
    db.add(history)
    db.commit()
  finally:
    db.close()


def cleanup_old_backups(db: Session, retention_count: int):
  """Delete old backups beyond retention count"""
  from ..models.monitoring import BackupHistory
  import os

  # Get all completed backups ordered by date
  backups = db.query(BackupHistory).filter(
    BackupHistory.status == "completed"
  ).order_by(BackupHistory.created_at.desc()).all()

  # Delete backups beyond retention count
  for backup in backups[retention_count:]:
    try:
      if os.path.exists(backup.file_path):
        os.remove(backup.file_path)
      db.delete(backup)
      logger.info(f"Deleted old backup: {backup.filename}")
    except Exception as e:
      logger.error(f"Error deleting backup {backup.filename}: {e}")

  db.commit()


def cleanup_old_status_history():
  """Job: Clean up old device status history"""
  from ..models.monitoring import DeviceStatusHistory, MonitoringConfig

  db = SessionLocal()
  try:
    config = db.query(MonitoringConfig).first()
    if not config:
      return

    cutoff_date = datetime.utcnow() - timedelta(days=config.history_retention_days)

    deleted = db.query(DeviceStatusHistory).filter(
      DeviceStatusHistory.checked_at < cutoff_date
    ).delete()

    db.commit()
    logger.info(f"Cleaned up {deleted} old status history records")

  except Exception as e:
    logger.error(f"Error cleaning up status history: {e}")
    db.rollback()
  finally:
    db.close()


DEFAULT_PING_INTERVAL_SECONDS = 300
MIN_PING_INTERVAL_SECONDS = 30
DEFAULT_BACKUP_CRON = "0 2 * * *"


def build_ping_trigger(interval_seconds) -> IntervalTrigger:
  """Trigger del ping. Valores vacios o menores al minimo usan el default."""
  seconds = interval_seconds or DEFAULT_PING_INTERVAL_SECONDS
  if seconds < MIN_PING_INTERVAL_SECONDS:
    seconds = DEFAULT_PING_INTERVAL_SECONDS
  return IntervalTrigger(seconds=seconds)


def build_backup_trigger(cron_expr) -> CronTrigger:
  """Trigger del backup desde una expresion cron de 5 campos. Lanza
  ValueError si es invalida (la API la valida antes de guardarla)."""
  return CronTrigger.from_crontab((cron_expr or DEFAULT_BACKUP_CRON).strip())


def _load_job_settings() -> tuple:
  """(ping_interval_seconds, backup_cron) guardados en la base; defaults si
  la base no responde o todavia no tiene configuracion."""
  from ..models.monitoring import MonitoringConfig, BackupConfig
  db = SessionLocal()
  try:
    monitoring = db.query(MonitoringConfig).first()
    backup = db.query(BackupConfig).first()
    return (
      monitoring.ping_interval_seconds if monitoring else None,
      backup.schedule_cron if backup else None,
    )
  except Exception as e:
    logger.warning(f"No se pudo leer la configuracion de jobs, uso defaults: {e}")
    return None, None
  finally:
    db.close()


def _safe_backup_trigger(cron_expr) -> CronTrigger:
  try:
    return build_backup_trigger(cron_expr)
  except ValueError:
    logger.error(f"schedule_cron invalido '{cron_expr}', uso {DEFAULT_BACKUP_CRON}")
    return build_backup_trigger(DEFAULT_BACKUP_CRON)


def reschedule_ping_job(interval_seconds) -> None:
  """Aplica en caliente un nuevo intervalo de ping (si el scheduler corre)."""
  if scheduler is not None and scheduler.get_job('ping_devices'):
    scheduler.reschedule_job('ping_devices', trigger=build_ping_trigger(interval_seconds))


def reschedule_backup_job(cron_expr) -> None:
  """Aplica en caliente un nuevo horario de backup (si el scheduler corre)."""
  if scheduler is not None and scheduler.get_job('scheduled_backup'):
    scheduler.reschedule_job('scheduled_backup', trigger=build_backup_trigger(cron_expr))


def init_scheduler():
  """Initialize the scheduler with default jobs"""
  global scheduler
  ping_interval, backup_cron = _load_job_settings()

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

  # Add default jobs
  # Ping: intervalo de MonitoringConfig.ping_interval_seconds (default 5 min)
  scheduler.add_job(
    ping_all_devices,
    trigger=build_ping_trigger(ping_interval),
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

  # Backup: horario de BackupConfig.schedule_cron (default 2:00; el job
  # chequea si esta habilitado)
  scheduler.add_job(
    create_scheduled_backup,
    trigger=_safe_backup_trigger(backup_cron),
    id='scheduled_backup',
    name='Create scheduled backup',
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
