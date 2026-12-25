from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from ..core.database import get_db
from ..core.deps import get_current_active_user, ensure_location_access, require_permission
from ..models.device_note import DeviceNote
from ..models.user import Device
from ..schemas.device_note import DeviceNoteCreate, DeviceNoteUpdate, DeviceNoteResponse

router = APIRouter()


def _get_accessible_device(db: Session, device_id: int, current_user) -> Device:
  """Dispositivo existente y dentro de las ubicaciones del usuario (404/403)."""
  device = db.query(Device).filter(Device.id == device_id).first()
  if not device:
    raise HTTPException(status_code=404, detail="Device not found")
  ensure_location_access(db, current_user, device.location_id)
  return device


def _get_accessible_note(db: Session, note_id: int, current_user) -> DeviceNote:
  """Nota existente cuyo dispositivo esta en las ubicaciones del usuario."""
  db_note = db.query(DeviceNote).filter(DeviceNote.id == note_id).first()
  if not db_note:
    raise HTTPException(status_code=404, detail="Note not found")
  device = db.query(Device).filter(Device.id == db_note.device_id).first()
  ensure_location_access(db, current_user, device.location_id if device else None)
  return db_note


@router.get("/devices/{device_id}/notes", response_model=List[DeviceNoteResponse])
def get_device_notes(
  device_id: int,
  db: Session = Depends(get_db),
  current_user=Depends(get_current_active_user)
):
  """Get all notes for a device"""
  _get_accessible_device(db, device_id, current_user)

  notes = db.query(DeviceNote).filter(
    DeviceNote.device_id == device_id
  ).order_by(DeviceNote.created_at.desc()).all()
  return notes


@router.post("/devices/{device_id}/notes", response_model=DeviceNoteResponse, status_code=status.HTTP_201_CREATED)
def create_device_note(
  device_id: int,
  note: DeviceNoteCreate,
  db: Session = Depends(get_db),
  current_user=Depends(require_permission("device_update"))
):
  """Add a note to a device"""
  _get_accessible_device(db, device_id, current_user)

  db_note = DeviceNote(
    device_id=device_id,
    user_id=current_user.id,
    username=current_user.username,
    content=note.content,
  )
  db.add(db_note)
  db.commit()
  db.refresh(db_note)
  return db_note


@router.put("/device-notes/{note_id}", response_model=DeviceNoteResponse)
def update_device_note(
  note_id: int,
  note: DeviceNoteUpdate,
  db: Session = Depends(get_db),
  current_user=Depends(require_permission("device_update"))
):
  """Update a note (owner or admin only)"""
  db_note = _get_accessible_note(db, note_id, current_user)

  if db_note.user_id != current_user.id and not current_user.is_admin:
    raise HTTPException(status_code=403, detail="Not authorized to edit this note")

  db_note.content = note.content
  db.commit()
  db.refresh(db_note)
  return db_note


@router.delete("/device-notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device_note(
  note_id: int,
  db: Session = Depends(get_db),
  current_user=Depends(require_permission("device_update"))
):
  """Delete a note (owner or admin only)"""
  db_note = _get_accessible_note(db, note_id, current_user)

  if db_note.user_id != current_user.id and not current_user.is_admin:
    raise HTTPException(status_code=403, detail="Not authorized to delete this note")

  db.delete(db_note)
  db.commit()
  return None
