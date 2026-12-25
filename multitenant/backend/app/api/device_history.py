from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from ..core.database import get_db
from ..core.deps import get_current_active_user, ensure_location_access
from ..models.audit_log import AuditLog
from ..models.user import Device
from ..schemas.device_history import DeviceHistoryResponse, FieldChange

router = APIRouter()


@router.get("/devices/{device_id}/history", response_model=List[DeviceHistoryResponse])
def get_device_history(
  device_id: int,
  skip: int = 0,
  limit: int = 50,
  db: Session = Depends(get_db),
  current_user=Depends(get_current_active_user)
):
  """Get change history for a device from audit logs"""
  device = db.query(Device).filter(Device.id == device_id).first()
  if not device:
    raise HTTPException(status_code=404, detail="Device not found")
  ensure_location_access(db, current_user, device.location_id)

  logs = db.query(AuditLog).filter(
    AuditLog.resource_type == "device",
    AuditLog.resource_id == device_id
  ).order_by(AuditLog.created_at.desc()).offset(skip).limit(limit).all()

  results = []
  for log in logs:
    changes = []
    if log.details and isinstance(log.details, dict):
      # Check for structured changes
      if "changes" in log.details:
        for ch in log.details["changes"]:
          changes.append(FieldChange(
            field=ch.get("field", ""),
            old_value=ch.get("old_value"),
            new_value=ch.get("new_value"),
          ))
      elif log.action == "CREATE":
        # For CREATE, show initial values
        skip_fields = {"password", "hashed_password", "secret", "token"}
        for key, value in log.details.items():
          if key not in skip_fields and value is not None and value != "":
            changes.append(FieldChange(field=key, new_value=value))

    results.append(DeviceHistoryResponse(
      id=log.id,
      username=log.username,
      action=log.action,
      changes=changes,
      details=log.details if not changes else None,
      created_at=log.created_at,
    ))

  return results
