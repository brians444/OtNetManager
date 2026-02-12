from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class DeviceNoteCreate(BaseModel):
  content: str


class DeviceNoteUpdate(BaseModel):
  content: str


class DeviceNoteResponse(BaseModel):
  id: int
  device_id: int
  user_id: Optional[int] = None
  username: Optional[str] = None
  content: str
  created_at: datetime
  updated_at: Optional[datetime] = None

  class Config:
    from_attributes = True
