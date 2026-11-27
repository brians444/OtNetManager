"""Dashboard API endpoints"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, or_, and_
from datetime import datetime, timedelta
from typing import List

from ..core.database import get_db
from ..core.deps import (
  get_current_user, get_allowed_location_ids, location_scope, scope_interfaces_query
)
from .alerts import scope_alerts_query
from ..models.user import User, Device, Subnet, Location, DeviceInterface, AssetType
from ..models.audit_log import AuditLog
from ..utils.network import get_used_ips_by_subnet
from ..models.permissions import Role
from ..models.monitoring import DeviceStatusHistory, Alert, AlertStatus
from ..schemas.dashboard import (
  DashboardStats, DevicesByLocation, DevicesByType, SubnetUsage,
  DeviceStatusSummary, RecentActivity, AlertSummary, AvailabilityHistory
)

router = APIRouter()


def _scoped(query, column, allowed_ids):
  """Filtra por ubicacion solo si el usuario esta restringido."""
  if allowed_ids is None:
    return query
  return query.filter(location_scope(column, allowed_ids))


def _scope_status_history(query, allowed_ids):
  """Limita un query sobre DeviceStatusHistory a interfaces visibles."""
  if allowed_ids is None:
    return query
  return scope_interfaces_query(
    query.join(DeviceInterface, DeviceStatusHistory.interface_id == DeviceInterface.id),
    allowed_ids,
  )


@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get general dashboard statistics"""
  from ..models.user import Switch, Vlan

  allowed_ids = get_allowed_location_ids(db, current_user)
  total_devices = _scoped(
    db.query(func.count(Device.id)), Device.location_id, allowed_ids
  ).scalar() or 0
  total_subnets = _scoped(
    db.query(func.count(Subnet.id)), Subnet.location_id, allowed_ids
  ).scalar() or 0
  locations_query = db.query(func.count(Location.id))
  if allowed_ids is not None:
    locations_query = locations_query.filter(Location.id.in_(allowed_ids))
  total_locations = locations_query.scalar() or 0
  total_users = db.query(func.count(User.id)).scalar() or 0
  total_switches = _scoped(
    db.query(func.count(Switch.id)), Switch.location_id, allowed_ids
  ).scalar() or 0
  total_vlans = db.query(func.count(Vlan.id)).scalar() or 0

  # Get device status from latest status history
  # Subquery to get the latest status for each interface
  latest_status_subq = db.query(
    DeviceStatusHistory.interface_id,
    func.max(DeviceStatusHistory.checked_at).label('max_checked')
  ).group_by(DeviceStatusHistory.interface_id).subquery()

  latest_statuses = _scope_status_history(db.query(DeviceStatusHistory).join(
    latest_status_subq,
    (DeviceStatusHistory.interface_id == latest_status_subq.c.interface_id) &
    (DeviceStatusHistory.checked_at == latest_status_subq.c.max_checked)
  ), allowed_ids).all()

  devices_online = sum(1 for s in latest_statuses if s.status == "online")
  devices_offline = sum(1 for s in latest_statuses if s.status == "offline")

  # Interfaces without status history are "unknown"
  interfaces_with_ip = scope_interfaces_query(
    db.query(func.count(DeviceInterface.id)), allowed_ids
  ).filter(
    DeviceInterface.ip_address.isnot(None),
    DeviceInterface.ip_address != ""
  ).scalar() or 0
  devices_unknown = interfaces_with_ip - len(latest_statuses)

  active_alerts = scope_alerts_query(db.query(func.count(Alert.id)), allowed_ids).filter(
    Alert.status == AlertStatus.ACTIVE.value
  ).scalar() or 0

  return DashboardStats(
    total_devices=total_devices,
    total_subnets=total_subnets,
    total_locations=total_locations,
    total_users=total_users,
    total_switches=total_switches,
    total_vlans=total_vlans,
    devices_online=devices_online,
    devices_offline=devices_offline,
    devices_unknown=devices_unknown,
    active_alerts=active_alerts
  )


@router.get("/devices-by-location", response_model=List[DevicesByLocation])
def get_devices_by_location(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get device count by location"""
  allowed_ids = get_allowed_location_ids(db, current_user)
  query = db.query(
    Location.id,
    Location.name,
    func.count(Device.id).label('count')
  ).outerjoin(Device, Device.location_id == Location.id)
  if allowed_ids is not None:
    query = query.filter(Location.id.in_(allowed_ids))
  results = query.group_by(Location.id, Location.name).all()

  return [
    DevicesByLocation(location_id=r[0], location_name=r[1], count=r[2])
    for r in results
  ]


@router.get("/devices-by-type", response_model=List[DevicesByType])
def get_devices_by_type(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get device count by asset type"""
  allowed_ids = get_allowed_location_ids(db, current_user)
  join_on = Device.asset_type == AssetType.id
  if allowed_ids is not None:
    # En el ON (no en el WHERE) para que los tipos sin equipos sigan con 0
    join_on = and_(join_on, location_scope(Device.location_id, allowed_ids))
  results = db.query(
    AssetType.id,
    AssetType.name,
    func.count(Device.id).label('count')
  ).outerjoin(Device, join_on).group_by(
    AssetType.id, AssetType.name
  ).all()

  return [
    DevicesByType(type_id=r[0], type_name=r[1], count=r[2])
    for r in results
  ]


@router.get("/subnet-usage", response_model=List[SubnetUsage])
def get_subnet_usage(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get subnet usage statistics"""
  allowed_ids = get_allowed_location_ids(db, current_user)
  subnets = _scoped(db.query(Subnet), Subnet.location_id, allowed_ids).all()
  usage = get_used_ips_by_subnet(db, [s.id for s in subnets])

  result = []
  for s in subnets:
    count = len(usage.get(s.id, {}).get("devices", set()))
    result.append(SubnetUsage(
      subnet_id=s.id,
      subnet_name=s.name,
      subnet_cidr=s.subnet,
      max_devices=s.max_devices,
      current_devices=count,
      usage_percentage=round((count / s.max_devices) * 100, 1) if s.max_devices > 0 else 0
    ))
  return result


@router.get("/device-status", response_model=List[DeviceStatusSummary])
def get_device_status_summary(
  limit: int = 20,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get current status of devices (latest ping results)"""
  # Get interfaces with IP addresses
  interfaces = scope_interfaces_query(
    db.query(DeviceInterface), get_allowed_location_ids(db, current_user)
  ).filter(
    DeviceInterface.ip_address.isnot(None),
    DeviceInterface.ip_address != ""
  ).limit(limit).all()

  results = []
  for iface in interfaces:
    # Get latest status
    latest_status = db.query(DeviceStatusHistory).filter(
      DeviceStatusHistory.interface_id == iface.id
    ).order_by(desc(DeviceStatusHistory.checked_at)).first()

    results.append(DeviceStatusSummary(
      device_id=iface.device.id,
      device_name=iface.device.name,
      interface_id=iface.id,
      interface_name=iface.name,
      ip_address=iface.ip_address,
      status=latest_status.status if latest_status else "unknown",
      last_check=latest_status.checked_at if latest_status else None,
      latency_ms=latest_status.latency_ms if latest_status else None
    ))

  return results


@router.get("/recent-activity", response_model=List[RecentActivity])
def get_recent_activity(
  limit: int = 10,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get recent audit log activity"""
  query = db.query(AuditLog)
  allowed_ids = get_allowed_location_ids(db, current_user)
  if allowed_ids is not None:
    # Restringido: sus propias acciones y los cambios de equipos que puede ver
    visible_devices = db.query(Device.id).filter(location_scope(Device.location_id, allowed_ids))
    query = query.filter(or_(
      AuditLog.user_id == current_user.id,
      and_(AuditLog.resource_type == "device", AuditLog.resource_id.in_(visible_devices)),
    ))
  logs = query.order_by(desc(AuditLog.created_at)).limit(limit).all()

  return [
    RecentActivity(
      id=log.id,
      action=log.action,
      resource_type=log.resource_type,
      resource_name=log.resource_name,
      username=log.username,
      created_at=log.created_at
    )
    for log in logs
  ]


@router.get("/alerts-summary", response_model=List[AlertSummary])
def get_alerts_summary(
  limit: int = 10,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get recent alerts summary"""
  alerts = scope_alerts_query(
    db.query(Alert), get_allowed_location_ids(db, current_user)
  ).order_by(desc(Alert.created_at)).limit(limit).all()

  results = []
  for alert in alerts:
    iface = alert.interface
    device = iface.device if iface else None
    results.append(AlertSummary(
      id=alert.id,
      title=alert.title,
      severity=alert.severity,
      status=alert.status,
      device_name=device.name if device else "Unknown",
      interface_name=iface.name if iface else "Unknown",
      ip_address=iface.ip_address if iface else "Unknown",
      created_at=alert.created_at
    ))

  return results


@router.get("/availability-history", response_model=List[AvailabilityHistory])
def get_availability_history(
  days: int = 7,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get availability history for the last N days"""
  results = []
  today = datetime.utcnow().date()
  allowed_ids = get_allowed_location_ids(db, current_user)

  for i in range(days):
    date = today - timedelta(days=i)
    start = datetime.combine(date, datetime.min.time())
    end = datetime.combine(date, datetime.max.time())

    total_checks = _scope_status_history(
      db.query(func.count(DeviceStatusHistory.id)), allowed_ids
    ).filter(
      DeviceStatusHistory.checked_at >= start,
      DeviceStatusHistory.checked_at <= end
    ).scalar() or 0

    online_checks = _scope_status_history(
      db.query(func.count(DeviceStatusHistory.id)), allowed_ids
    ).filter(
      DeviceStatusHistory.checked_at >= start,
      DeviceStatusHistory.checked_at <= end,
      DeviceStatusHistory.status == "online"
    ).scalar() or 0

    online_percentage = round((online_checks / total_checks) * 100, 1) if total_checks > 0 else 0

    results.append(AvailabilityHistory(
      date=date.isoformat(),
      online_percentage=online_percentage,
      total_checks=total_checks,
      online_checks=online_checks
    ))

  return results
