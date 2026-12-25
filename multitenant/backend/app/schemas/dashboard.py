"""Dashboard schemas"""
from pydantic import BaseModel
from typing import Optional
from .types import UTCDatetime


class DashboardStats(BaseModel):
  total_devices: int
  total_subnets: int
  total_locations: int
  total_users: int
  total_switches: int
  total_vlans: int
  devices_online: int
  devices_offline: int
  devices_unknown: int
  active_alerts: int


class DevicesByLocation(BaseModel):
  location_id: int
  location_name: str
  count: int


class DevicesByType(BaseModel):
  type_id: int
  type_name: str
  count: int


class SubnetUsage(BaseModel):
  subnet_id: int
  subnet_name: str
  subnet_cidr: str
  max_devices: int
  current_devices: int
  usage_percentage: float


class DeviceStatusSummary(BaseModel):
  device_id: int
  device_name: str
  interface_id: int
  interface_name: str
  ip_address: str
  status: str
  last_check: Optional[UTCDatetime] = None
  latency_ms: Optional[float] = None


class RecentActivity(BaseModel):
  id: int
  action: str
  resource_type: str
  resource_name: Optional[str] = None
  username: Optional[str] = None
  created_at: UTCDatetime


class AlertSummary(BaseModel):
  id: int
  title: str
  severity: str
  status: str
  device_name: str
  interface_name: str
  ip_address: str
  created_at: UTCDatetime


class AvailabilityHistory(BaseModel):
  date: str
  online_percentage: float
  total_checks: int
  online_checks: int
