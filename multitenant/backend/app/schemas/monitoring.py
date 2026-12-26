"""Monitoring and alerts schemas"""
from pydantic import BaseModel
from typing import Optional, List
from .types import UTCDatetime


# Device Status
class InterfaceStatus(BaseModel):
  interface_id: int
  device_id: int
  device_name: str
  interface_name: str
  ip_address: str
  status: str  # online, offline, unknown
  last_check: Optional[UTCDatetime] = None
  latency_ms: Optional[float] = None
  measured_by: Optional[str] = None  # colector; null si midio el servidor


class MonitoringStatusResponse(BaseModel):
  total_interfaces: int
  online: int
  offline: int
  unknown: int
  interfaces: List[InterfaceStatus]


class StatusHistoryEntry(BaseModel):
  id: int
  status: str
  latency_ms: Optional[float] = None
  checked_at: UTCDatetime


class InterfaceHistoryResponse(BaseModel):
  interface_id: int
  device_name: str
  interface_name: str
  ip_address: str
  history: List[StatusHistoryEntry]
  uptime_percentage: float  # Last 24 hours


class PingResult(BaseModel):
  interface_id: int
  ip_address: str
  online: bool
  latency_ms: Optional[float] = None
  error: Optional[str] = None


# Monitoring Config
class MonitoringConfigResponse(BaseModel):
  id: int
  enabled: bool
  ping_interval_seconds: int
  ping_timeout_seconds: int
  ping_count: int
  history_retention_days: int


class MonitoringConfigUpdate(BaseModel):
  enabled: Optional[bool] = None
  ping_interval_seconds: Optional[int] = None
  ping_timeout_seconds: Optional[int] = None
  ping_count: Optional[int] = None
  history_retention_days: Optional[int] = None


# Alerts
class AlertResponse(BaseModel):
  id: int
  # Alerta de colector: interfaz y equipo en null, y su nombre en device_name
  interface_id: Optional[int] = None
  collector_id: Optional[int] = None
  device_id: Optional[int] = None
  device_name: str
  interface_name: str
  ip_address: str
  title: str
  message: Optional[str] = None
  severity: str
  status: str
  acknowledged_by: Optional[int] = None
  acknowledged_by_name: Optional[str] = None
  acknowledged_at: Optional[UTCDatetime] = None
  resolved_by: Optional[int] = None
  resolved_by_name: Optional[str] = None
  resolved_at: Optional[UTCDatetime] = None
  created_at: UTCDatetime


class AlertConfigResponse(BaseModel):
  id: int
  name: str
  interface_id: Optional[int] = None
  device_name: Optional[str] = None
  interface_name: Optional[str] = None
  enabled: bool
  offline_threshold: int
  severity: str
  created_at: UTCDatetime


class AlertConfigCreate(BaseModel):
  name: str
  interface_id: Optional[int] = None
  enabled: bool = True
  offline_threshold: int = 3
  severity: str = "warning"


class AlertConfigUpdate(BaseModel):
  name: Optional[str] = None
  interface_id: Optional[int] = None
  enabled: Optional[bool] = None
  offline_threshold: Optional[int] = None
  severity: Optional[str] = None
