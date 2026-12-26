"""Monitoring and Alerts models

Tables for device monitoring (ping) and alerting system.
"""
from sqlalchemy import CheckConstraint, Column, Integer, String, DateTime, ForeignKey, Text, Boolean, Float, UniqueConstraint, Index, func, text
from sqlalchemy.orm import relationship, backref
from ..core.database import Base
from .tenant import TenantMixin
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


class DeviceStatusHistory(TenantMixin, Base):
  """Historial de estados de dispositivos (ping)"""
  __tablename__ = "device_status_history"
  # Un colector que no recibio la confirmacion reenvia la ronda: no se duplica
  __table_args__ = (
    Index(
      "uq_history_collector_check", "interface_id", "checked_at", unique=True,
      postgresql_where=text("collector_id IS NOT NULL"),
    ),
  )

  id = Column(Integer, primary_key=True, index=True)
  interface_id = Column(Integer, ForeignKey("device_interfaces.id", ondelete="CASCADE"), nullable=False, index=True)
  status = Column(String(20), nullable=False)  # online, offline, unknown
  latency_ms = Column(Float, nullable=True)
  checked_at = Column(DateTime, server_default=func.now(), index=True)
  # NULL: lo midio el servidor
  collector_id = Column(Integer, ForeignKey("collectors.id", ondelete="SET NULL"), index=True)
  # Cuando llego al servidor; despues de un corte, mucho mas tarde que checked_at
  received_at = Column(DateTime)

  # Relationships
  interface = relationship("DeviceInterface", backref=backref("status_history", cascade="all, delete-orphan"))


class MonitoringConfig(TenantMixin, Base):
  """Configuración de monitoreo del tenant (una sola)"""
  __tablename__ = "monitoring_config"
  __table_args__ = (UniqueConstraint("tenant_id"),)

  id = Column(Integer, primary_key=True, index=True)
  enabled = Column(Boolean, default=True)
  ping_interval_seconds = Column(Integer, default=300)  # 5 minutes
  ping_timeout_seconds = Column(Integer, default=5)
  ping_count = Column(Integer, default=3)
  history_retention_days = Column(Integer, default=30)
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class AlertConfig(TenantMixin, Base):
  """Configuración de alertas por interfaz o global"""
  __tablename__ = "alert_configs"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), nullable=False)
  interface_id = Column(Integer, ForeignKey("device_interfaces.id", ondelete="CASCADE"), nullable=True, index=True)
  # If interface_id is NULL, applies globally
  # La que se crea con el tenant: no se puede borrar
  is_default = Column(Boolean, nullable=False, default=False, server_default="false")
  enabled = Column(Boolean, default=True)
  # Alert when device goes offline for X consecutive checks
  offline_threshold = Column(Integer, default=3)
  # Alert severity
  severity = Column(String(20), default=AlertSeverity.WARNING.value)
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  interface = relationship("DeviceInterface", backref=backref("alert_configs", cascade="all, delete-orphan"))


class Alert(TenantMixin, Base):
  """Alertas activas y resueltas"""
  __tablename__ = "alerts"
  # De un equipo caido o de un colector sin conexion
  __table_args__ = (
    CheckConstraint("num_nonnulls(interface_id, collector_id) = 1", name="ck_alerts_subject"),
  )

  id = Column(Integer, primary_key=True, index=True)
  interface_id = Column(Integer, ForeignKey("device_interfaces.id", ondelete="CASCADE"), nullable=True, index=True)
  collector_id = Column(Integer, ForeignKey("collectors.id", ondelete="CASCADE"), nullable=True, index=True)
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
  collector = relationship("Collector", backref=backref("alerts", passive_deletes=True))
  alert_config = relationship("AlertConfig", backref="alerts")
  acknowledger = relationship("User", foreign_keys=[acknowledged_by])
  resolver = relationship("User", foreign_keys=[resolved_by])
