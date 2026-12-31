"""Monitoring API endpoints"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, desc
from datetime import datetime, timedelta
from typing import List

from ..core.database import get_db
from ..core.deps import (
  require_permission,
  get_current_user, get_current_admin_user, get_allowed_location_ids,
  scope_interfaces_query, ensure_location_access
)
from ..core.collectors import ping_from, responsible_or_error
from ..core.coverage import current_statuses
from ..core.scheduler import ping_host, MIN_PING_INTERVAL_SECONDS
from ..models.user import User, Device, DeviceInterface
from ..models.monitoring import DeviceStatusHistory, MonitoringConfig
from ..schemas.monitoring import (
  InterfaceStatus, MonitoringStatusResponse, StatusHistoryEntry,
  InterfaceHistoryResponse, PingResult, MonitoringConfigResponse,
  MonitoringConfigUpdate
)

router = APIRouter()


def _get_accessible_interface(db: Session, interface_id: int, current_user) -> DeviceInterface:
  iface = db.query(DeviceInterface).filter(DeviceInterface.id == interface_id).first()
  if not iface:
    raise HTTPException(status_code=404, detail="Interface not found")
  ensure_location_access(db, current_user, iface.device.location_id if iface.device else None)
  return iface


@router.get("/status", response_model=MonitoringStatusResponse)
def get_monitoring_status(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get current status of all monitored interfaces"""
  # Get all interfaces with IP addresses
  query = scope_interfaces_query(db.query(DeviceInterface), get_allowed_location_ids(db, current_user))
  interfaces = query.filter(
    DeviceInterface.ip_address.isnot(None),
    DeviceInterface.ip_address != ""
  ).options(joinedload(DeviceInterface.device)).all()

  current_by_id = current_statuses(db, interfaces)
  statuses = []
  online = 0
  offline = 0
  unknown = 0

  for iface in interfaces:
    current = current_by_id[iface.id]
    status = current.status
    if status == "online":
      online += 1
    elif status == "offline":
      offline += 1
    else:
      unknown += 1

    device = iface.device
    statuses.append(InterfaceStatus(
      interface_id=iface.id,
      device_id=device.id,
      device_name=device.name,
      interface_name=iface.name,
      ip_address=iface.ip_address,
      status=status,
      last_check=current.last_check,
      latency_ms=current.latency_ms,
      measured_by=current.measured_by,
    ))

  return MonitoringStatusResponse(
    total_interfaces=len(interfaces),
    online=online,
    offline=offline,
    unknown=unknown,
    interfaces=statuses
  )


@router.get("/history/{interface_id}", response_model=InterfaceHistoryResponse)
def get_interface_history(
  interface_id: int,
  hours: int = 24,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get status history for a specific interface"""
  iface = _get_accessible_interface(db, interface_id, current_user)

  cutoff = datetime.utcnow() - timedelta(hours=hours)

  history = db.query(DeviceStatusHistory).filter(
    DeviceStatusHistory.interface_id == interface_id,
    DeviceStatusHistory.checked_at >= cutoff
  ).order_by(desc(DeviceStatusHistory.checked_at)).all()

  # Calculate uptime percentage
  total_checks = len(history)
  online_checks = sum(1 for h in history if h.status == "online")
  uptime_percentage = round((online_checks / total_checks) * 100, 1) if total_checks > 0 else 0

  device = iface.device
  return InterfaceHistoryResponse(
    interface_id=iface.id,
    device_name=device.name,
    interface_name=iface.name,
    ip_address=iface.ip_address or "",
    history=[
      StatusHistoryEntry(
        id=h.id,
        status=h.status,
        latency_ms=h.latency_ms,
        checked_at=h.checked_at
      )
      for h in history
    ],
    uptime_percentage=uptime_percentage
  )


@router.post("/ping/{interface_id}", response_model=PingResult)
def ping_interface(
  interface_id: int,
  db: Session = Depends(get_db),
  current_user: User = Depends(require_permission("network_ping"))
):
  """Manually ping a specific interface"""
  iface = _get_accessible_interface(db, interface_id, current_user)

  if not iface.ip_address:
    raise HTTPException(status_code=400, detail="Interface has no IP address")

  collector = responsible_or_error(
    db, iface.device.location_id, iface.subnet_id, iface.ip_address)

  # Get monitoring config for timeout/count
  config = db.query(MonitoringConfig).first()
  timeout = config.ping_timeout_seconds if config else 5
  count = config.ping_count if config else 3

  if collector is not None:
    collector_id = collector.id
    [result] = ping_from(
      db, collector, [iface.ip_address], current_user.username, timeout=timeout, attempts=count)
    is_online, latency = result["online"], result["latency_ms"]
  else:
    collector_id = None
    is_online, latency = ping_host(iface.ip_address, timeout=timeout, count=count)

  # Record the result
  status = "online" if is_online else "offline"
  history = DeviceStatusHistory(
    interface_id=iface.id,
    status=status,
    latency_ms=latency,
    collector_id=collector_id,
  )
  db.add(history)
  db.commit()

  return PingResult(
    interface_id=iface.id,
    ip_address=iface.ip_address,
    online=is_online,
    latency_ms=latency,
    error=None if is_online else "Host unreachable"
  )


@router.get("/config", response_model=MonitoringConfigResponse)
def get_monitoring_config(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get monitoring configuration"""
  config = db.query(MonitoringConfig).first()
  if not config:
    raise HTTPException(status_code=404, detail="Monitoring config not found")

  return MonitoringConfigResponse(
    id=config.id,
    enabled=config.enabled,
    ping_interval_seconds=config.ping_interval_seconds,
    ping_timeout_seconds=config.ping_timeout_seconds,
    ping_count=config.ping_count,
    history_retention_days=config.history_retention_days
  )


@router.put("/config", response_model=MonitoringConfigResponse)
def update_monitoring_config(
  data: MonitoringConfigUpdate,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_admin_user)
):
  """Update monitoring configuration (admin only)"""
  config = db.query(MonitoringConfig).first()
  if not config:
    raise HTTPException(status_code=404, detail="Monitoring config not found")

  update_data = data.model_dump(exclude_unset=True)
  interval = update_data.get("ping_interval_seconds")
  if interval is not None and interval < MIN_PING_INTERVAL_SECONDS:
    raise HTTPException(
      status_code=400,
      detail=f"ping_interval_seconds debe ser al menos {MIN_PING_INTERVAL_SECONDS}"
    )
  for key in ("ping_timeout_seconds", "ping_count", "history_retention_days"):
    if key in update_data and update_data[key] is not None and update_data[key] < 1:
      raise HTTPException(status_code=400, detail=f"{key} debe ser mayor a 0")

  for key, value in update_data.items():
    setattr(config, key, value)

  db.commit()
  db.refresh(config)

  return MonitoringConfigResponse(
    id=config.id,
    enabled=config.enabled,
    ping_interval_seconds=config.ping_interval_seconds,
    ping_timeout_seconds=config.ping_timeout_seconds,
    ping_count=config.ping_count,
    history_retention_days=config.history_retention_days
  )
