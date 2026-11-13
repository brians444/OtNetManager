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

from .database import SessionLocal, engine
from .config import settings

logger = logging.getLogger(__name__)


def _broadcast_sync(topic: str, message: dict):
  """Broadcast a WebSocket message from a synchronous thread context"""
  import asyncio
  try:
    from .websocket import manager
    loop = asyncio.get_event_loop()
    if loop.is_running():
      asyncio.run_coroutine_threadsafe(manager.broadcast(topic, message), loop)
    else:
      loop.run_until_complete(manager.broadcast(topic, message))
  except Exception as e:
    logger.debug(f"WebSocket broadcast skipped: {e}")

# Global scheduler instance
scheduler: BackgroundScheduler = None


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

    result = subprocess.run(
      cmd,
      capture_output=True,
      text=True,
      timeout=timeout * count + 5
    )

    if result.returncode == 0:
      # Parse latency from output
      output = result.stdout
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
  except Exception as e:
    logger.error(f"Error pinging {ip_address}: {e}")
    return False, None


def ping_all_devices():
  """Job: Ping all device interfaces with IP addresses"""
  from ..models.user import Device, DeviceInterface
  from ..models.monitoring import DeviceStatusHistory, MonitoringConfig, Alert, AlertConfig, AlertStatus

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
      is_online, latency = ping_host(
        interface.ip_address,
        timeout=config.ping_timeout_seconds,
        count=config.ping_count
      )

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
        # Count recent offline statuses
        recent_offline = db.query(DeviceStatusHistory).filter(
          DeviceStatusHistory.interface_id == interface.id,
          DeviceStatusHistory.status == "offline",
          DeviceStatusHistory.checked_at >= datetime.utcnow() - timedelta(hours=1)
        ).count()

        # Get alert config (interface-specific or global)
        alert_config = db.query(AlertConfig).filter(
          (AlertConfig.interface_id == interface.id) | (AlertConfig.interface_id.is_(None)),
          AlertConfig.enabled == True
        ).order_by(AlertConfig.interface_id.desc()).first()  # Prefer specific over global

        if alert_config and recent_offline >= alert_config.offline_threshold:
          # Check if there's already an active alert for this interface
          existing_alert = db.query(Alert).filter(
            Alert.interface_id == interface.id,
            Alert.status == AlertStatus.ACTIVE.value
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
        # Device came back online - resolve any active alerts
        active_alerts = db.query(Alert).filter(
          Alert.interface_id == interface.id,
          Alert.status == AlertStatus.ACTIVE.value
        ).all()

        for alert in active_alerts:
          alert.status = AlertStatus.RESOLVED.value
          alert.resolved_at = datetime.utcnow()
          logger.info(f"Auto-resolved alert for interface {interface.id}")

    db.commit()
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

  # Add default jobs
  # Ping devices every 5 minutes (configurable via MonitoringConfig)
  scheduler.add_job(
    ping_all_devices,
    trigger=IntervalTrigger(minutes=5),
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

  # Scheduled backup at 2 AM (will check if enabled)
  scheduler.add_job(
    create_scheduled_backup,
    trigger=CronTrigger(hour=2, minute=0),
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
    scheduler.start()
    logger.info("Scheduler started")


def shutdown_scheduler():
  """Shutdown the scheduler"""
  global scheduler
  if scheduler and scheduler.running:
    scheduler.shutdown(wait=False)
    logger.info("Scheduler shutdown")
