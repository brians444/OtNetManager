"""Alerts API endpoints"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc, or_
from datetime import datetime
from typing import List, Optional

from ..core.database import get_db
from ..core.deps import (
  require_permission,
  get_current_user, get_current_admin_user, get_allowed_location_ids,
  check_location_access, location_scope, ensure_location_access
)
from ..models.collector import Collector
from ..models.user import User, Device, DeviceInterface
from ..models.monitoring import Alert, AlertConfig, AlertStatus
from ..schemas.monitoring import (
  AlertResponse, AlertConfigResponse, AlertConfigCreate, AlertConfigUpdate
)

router = APIRouter()


def scope_alerts_query(query, allowed_ids):
  """Limita un query de Alert a las ubicaciones permitidas (None = todas)."""
  if allowed_ids is None:
    return query
  return query.outerjoin(Alert.interface).outerjoin(DeviceInterface.device).outerjoin(
    Alert.collector
  ).filter(or_(
    and_(Alert.interface_id.isnot(None), location_scope(Device.location_id, allowed_ids)),
    and_(Alert.collector_id.isnot(None), location_scope(Collector.location_id, allowed_ids)),
  ))


def _alert_location_id(alert: Alert):
  if alert.collector:
    return alert.collector.location_id
  iface = alert.interface
  return iface.device.location_id if iface and iface.device else None


def alert_subject(alert: Alert) -> dict:
  """De que es la alerta: un equipo o un colector."""
  if alert.collector:
    return {"device_name": alert.collector.name, "interface_name": "", "ip_address": ""}
  iface = alert.interface
  return {
    "device_name": iface.device.name, "interface_name": iface.name,
    "ip_address": iface.ip_address or "",
  }


def _get_accessible_alert(db: Session, alert_id: int, current_user) -> Alert:
  alert = db.query(Alert).filter(Alert.id == alert_id).first()
  if not alert:
    raise HTTPException(status_code=404, detail="Alert not found")
  ensure_location_access(db, current_user, _alert_location_id(alert))
  return alert


def enrich_alert(alert: Alert, db: Session) -> AlertResponse:
  """Enrich alert with related entity names"""
  acknowledger = None
  resolver = None
  if alert.acknowledged_by:
    ack_user = db.query(User).filter(User.id == alert.acknowledged_by).first()
    acknowledger = ack_user.username if ack_user else None
  if alert.resolved_by:
    res_user = db.query(User).filter(User.id == alert.resolved_by).first()
    resolver = res_user.username if res_user else None

  return AlertResponse(
    id=alert.id,
    interface_id=alert.interface_id,
    collector_id=alert.collector_id,
    device_id=alert.interface.device_id if alert.interface else None,
    **alert_subject(alert),
    title=alert.title,
    message=alert.message,
    severity=alert.severity,
    status=alert.status,
    acknowledged_by=alert.acknowledged_by,
    acknowledged_by_name=acknowledger,
    acknowledged_at=alert.acknowledged_at,
    resolved_by=alert.resolved_by,
    resolved_by_name=resolver,
    resolved_at=alert.resolved_at,
    created_at=alert.created_at
  )


@router.get("", response_model=List[AlertResponse])
def list_alerts(
  status: Optional[str] = Query(None, description="Filter by status: active, acknowledged, resolved"),
  severity: Optional[str] = Query(None, description="Filter by severity: info, warning, critical"),
  skip: int = 0,
  limit: int = 50,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """List alerts with optional filters"""
  query = scope_alerts_query(db.query(Alert), get_allowed_location_ids(db, current_user))

  if status:
    query = query.filter(Alert.status == status)
  if severity:
    query = query.filter(Alert.severity == severity)

  alerts = query.order_by(desc(Alert.created_at)).offset(skip).limit(limit).all()
  return [enrich_alert(a, db) for a in alerts]


# Alert Configurations
# NOTE: GET /configs debe declararse ANTES que GET /{alert_id}: si no,
# 'configs' se toma como alert_id y la ruta responde 422.
@router.get("/configs", response_model=List[AlertConfigResponse])
def list_alert_configs(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """List alert configurations"""
  configs = db.query(AlertConfig).all()
  allowed_ids = get_allowed_location_ids(db, current_user)

  results = []
  for c in configs:
    device_name = None
    interface_name = None
    if c.interface_id:
      iface = db.query(DeviceInterface).filter(DeviceInterface.id == c.interface_id).first()
      if iface and iface.device and not check_location_access(
        allowed_ids, iface.device.location_id
      ):
        continue  # config de un equipo de otra ubicacion
      if iface:
        interface_name = iface.name
        device_name = iface.device.name if iface.device else None

    results.append(AlertConfigResponse(
      id=c.id,
      name=c.name,
      interface_id=c.interface_id,
      device_name=device_name,
      interface_name=interface_name,
      enabled=c.enabled,
      offline_threshold=c.offline_threshold,
      severity=c.severity,
      created_at=c.created_at
    ))

  return results


@router.get("/{alert_id}", response_model=AlertResponse)
def get_alert(
  alert_id: int,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get a specific alert"""
  alert = _get_accessible_alert(db, alert_id, current_user)
  return enrich_alert(alert, db)


@router.post("/{alert_id}/acknowledge", response_model=AlertResponse)
def acknowledge_alert(
  alert_id: int,
  db: Session = Depends(get_db),
  current_user: User = Depends(require_permission("alert_manage"))
):
  """Acknowledge an active alert"""
  alert = _get_accessible_alert(db, alert_id, current_user)

  if alert.status != AlertStatus.ACTIVE.value:
    raise HTTPException(status_code=400, detail="Alert is not active")

  alert.status = AlertStatus.ACKNOWLEDGED.value
  alert.acknowledged_by = current_user.id
  alert.acknowledged_at = datetime.utcnow()

  db.commit()
  db.refresh(alert)

  return enrich_alert(alert, db)


@router.post("/{alert_id}/resolve", response_model=AlertResponse)
def resolve_alert(
  alert_id: int,
  db: Session = Depends(get_db),
  current_user: User = Depends(require_permission("alert_manage"))
):
  """Resolve an alert"""
  alert = _get_accessible_alert(db, alert_id, current_user)

  if alert.status == AlertStatus.RESOLVED.value:
    raise HTTPException(status_code=400, detail="Alert is already resolved")

  alert.status = AlertStatus.RESOLVED.value
  alert.resolved_by = current_user.id
  alert.resolved_at = datetime.utcnow()

  db.commit()
  db.refresh(alert)

  return enrich_alert(alert, db)


@router.post("/configs", response_model=AlertConfigResponse)
def create_alert_config(
  data: AlertConfigCreate,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_admin_user)
):
  """Create a new alert configuration (admin only)"""
  # Validate interface if provided
  if data.interface_id:
    iface = db.query(DeviceInterface).filter(DeviceInterface.id == data.interface_id).first()
    if not iface:
      raise HTTPException(status_code=404, detail="Interface not found")

  config = AlertConfig(
    name=data.name,
    interface_id=data.interface_id,
    enabled=data.enabled,
    offline_threshold=data.offline_threshold,
    severity=data.severity
  )
  db.add(config)
  db.commit()
  db.refresh(config)

  device_name = None
  interface_name = None
  if config.interface_id:
    iface = db.query(DeviceInterface).filter(DeviceInterface.id == config.interface_id).first()
    if iface:
      interface_name = iface.name
      device_name = iface.device.name if iface.device else None

  return AlertConfigResponse(
    id=config.id,
    name=config.name,
    interface_id=config.interface_id,
    device_name=device_name,
    interface_name=interface_name,
    enabled=config.enabled,
    offline_threshold=config.offline_threshold,
    severity=config.severity,
    created_at=config.created_at
  )


@router.put("/configs/{config_id}", response_model=AlertConfigResponse)
def update_alert_config(
  config_id: int,
  data: AlertConfigUpdate,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_admin_user)
):
  """Update an alert configuration (admin only)"""
  config = db.query(AlertConfig).filter(AlertConfig.id == config_id).first()
  if not config:
    raise HTTPException(status_code=404, detail="Alert config not found")

  update_data = data.model_dump(exclude_unset=True)

  # Validate interface if provided
  if "interface_id" in update_data and update_data["interface_id"]:
    iface = db.query(DeviceInterface).filter(DeviceInterface.id == update_data["interface_id"]).first()
    if not iface:
      raise HTTPException(status_code=404, detail="Interface not found")

  for key, value in update_data.items():
    setattr(config, key, value)

  db.commit()
  db.refresh(config)

  device_name = None
  interface_name = None
  if config.interface_id:
    iface = db.query(DeviceInterface).filter(DeviceInterface.id == config.interface_id).first()
    if iface:
      interface_name = iface.name
      device_name = iface.device.name if iface.device else None

  return AlertConfigResponse(
    id=config.id,
    name=config.name,
    interface_id=config.interface_id,
    device_name=device_name,
    interface_name=interface_name,
    enabled=config.enabled,
    offline_threshold=config.offline_threshold,
    severity=config.severity,
    created_at=config.created_at
  )


@router.delete("/configs/{config_id}")
def delete_alert_config(
  config_id: int,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_admin_user)
):
  """Delete an alert configuration (admin only)"""
  config = db.query(AlertConfig).filter(AlertConfig.id == config_id).first()
  if not config:
    raise HTTPException(status_code=404, detail="Alert config not found")

  # Don't allow deleting the default config
  if config.is_default:
    raise HTTPException(status_code=400, detail="Cannot delete the default alert config")

  db.delete(config)
  db.commit()

  return {"message": "Alert config deleted"}
