from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from ..core.database import get_db
from ..core.deps import get_current_active_user
from ..models.device_note import DeviceNote
from ..models.user import Device
from ..schemas.device_note import DeviceNoteCreate, DeviceNoteUpdate, DeviceNoteResponse

router = APIRouter()


@router.get("/devices/{device_id}/notes", response_model=List[DeviceNoteResponse])
def get_device_notes(
  device_id: int,
  db: Session = Depends(get_db),
  current_user=Depends(get_current_active_user)
):
  """Get all notes for a device"""
  device = db.query(Device).filter(Device.id == device_id).first()
  if not device:
    raise HTTPException(status_code=404, detail="Device not found")

  notes = db.query(DeviceNote).filter(
    DeviceNote.device_id == device_id
  ).order_by(DeviceNote.created_at.desc()).all()
  return notes


@router.post("/devices/{device_id}/notes", response_model=DeviceNoteResponse, status_code=status.HTTP_201_CREATED)
def create_device_note(
  device_id: int,
  note: DeviceNoteCreate,
  db: Session = Depends(get_db),
  current_user=Depends(get_current_active_user)
):
  """Add a note to a device"""
  device = db.query(Device).filter(Device.id == device_id).first()
  if not device:
    raise HTTPException(status_code=404, detail="Device not found")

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
  current_user=Depends(get_current_active_user)
):
  """Update a note (owner or admin only)"""
  db_note = db.query(DeviceNote).filter(DeviceNote.id == note_id).first()
  if not db_note:
    raise HTTPException(status_code=404, detail="Note not found")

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
  current_user=Depends(get_current_active_user)
):
  """Delete a note (owner or admin only)"""
  db_note = db.query(DeviceNote).filter(DeviceNote.id == note_id).first()
  if not db_note:
    raise HTTPException(status_code=404, detail="Note not found")

  if db_note.user_id != current_user.id and not current_user.is_admin:
    raise HTTPException(status_code=403, detail="Not authorized to delete this note")

  db.delete(db_note)
  db.commit()
  return None
