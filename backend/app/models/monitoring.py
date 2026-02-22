"""Monitoring, Alerts and Backup models

Tables for device monitoring (ping), alerting system, and backup history.
"""
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Boolean, Float, Enum, func
from sqlalchemy.orm import relationship, backref
from ..core.database import Base
import enum


class DeviceStatusEnum(str, enum.Enum):
  ONLINE = "online"
  OFFLINE = "offline"
  UNKNOWN = "unknown"


class AlertSeverity(str, enum.Enum):
  INFO = "info"
  WARNING = "warning"
  CRITICAL = "critical"


class AlertStatus(str, enum.Enum):
  ACTIVE = "active"
  ACKNOWLEDGED = "acknowledged"
  RESOLVED = "resolved"


class DeviceStatusHistory(Base):
  """Historial de estados de dispositivos (ping)"""
  __tablename__ = "device_status_history"

  id = Column(Integer, primary_key=True, index=True)
  interface_id = Column(Integer, ForeignKey("device_interfaces.id", ondelete="CASCADE"), nullable=False, index=True)
  status = Column(String(20), nullable=False)  # online, offline, unknown
  latency_ms = Column(Float, nullable=True)
  checked_at = Column(DateTime, server_default=func.now(), index=True)

  # Relationships
  interface = relationship("DeviceInterface", backref=backref("status_history", cascade="all, delete-orphan"))


class MonitoringConfig(Base):
  """Configuración global de monitoreo"""
  __tablename__ = "monitoring_config"

  id = Column(Integer, primary_key=True, index=True)
  enabled = Column(Boolean, default=True)
  ping_interval_seconds = Column(Integer, default=300)  # 5 minutes
  ping_timeout_seconds = Column(Integer, default=5)
  ping_count = Column(Integer, default=3)
  history_retention_days = Column(Integer, default=30)
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class AlertConfig(Base):
  """Configuración de alertas por interfaz o global"""
  __tablename__ = "alert_configs"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), nullable=False)
  interface_id = Column(Integer, ForeignKey("device_interfaces.id", ondelete="CASCADE"), nullable=True, index=True)
  # If interface_id is NULL, applies globally
  enabled = Column(Boolean, default=True)
  # Alert when device goes offline for X consecutive checks
  offline_threshold = Column(Integer, default=3)
  # Alert severity
  severity = Column(String(20), default=AlertSeverity.WARNING.value)
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  interface = relationship("DeviceInterface", backref=backref("alert_configs", cascade="all, delete-orphan"))


class Alert(Base):
  """Alertas activas y resueltas"""
  __tablename__ = "alerts"

  id = Column(Integer, primary_key=True, index=True)
  interface_id = Column(Integer, ForeignKey("device_interfaces.id", ondelete="CASCADE"), nullable=False, index=True)
  alert_config_id = Column(Integer, ForeignKey("alert_configs.id", ondelete="SET NULL"), nullable=True)
  title = Column(String(200), nullable=False)
  message = Column(Text)
  severity = Column(String(20), default=AlertSeverity.WARNING.value)
  status = Column(String(20), default=AlertStatus.ACTIVE.value, index=True)
  acknowledged_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
  acknowledged_at = Column(DateTime, nullable=True)
  resolved_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
  resolved_at = Column(DateTime, nullable=True)
  created_at = Column(DateTime, server_default=func.now(), index=True)

  # Relationships
  interface = relationship("DeviceInterface", backref=backref("alerts", cascade="all, delete-orphan"))
  alert_config = relationship("AlertConfig", backref="alerts")
  acknowledger = relationship("User", foreign_keys=[acknowledged_by], backref="acknowledged_alerts")
  resolver = relationship("User", foreign_keys=[resolved_by], backref="resolved_alerts")


class BackupHistory(Base):
  """Historial de backups realizados"""
  __tablename__ = "backup_history"

  id = Column(Integer, primary_key=True, index=True)
  filename = Column(String(255), nullable=False)
  file_path = Column(String(500), nullable=False)
  file_size = Column(Integer)  # bytes
  backup_type = Column(String(20), default="manual")  # manual, scheduled
  status = Column(String(20), default="completed")  # completed, failed
  error_message = Column(Text, nullable=True)
  created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
  created_at = Column(DateTime, server_default=func.now(), index=True)

  # Relationships
  creator = relationship("User", backref="created_backups")


class BackupConfig(Base):
  """Configuración de backup automático"""
  __tablename__ = "backup_config"

  id = Column(Integer, primary_key=True, index=True)
  enabled = Column(Boolean, default=False)
  schedule_cron = Column(String(100), default="0 2 * * *")  # 2 AM daily
  retention_count = Column(Integer, default=7)  # Keep last 7 backups
  backup_directory = Column(String(500), default="backups")
  compress = Column(Boolean, default=True)
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
