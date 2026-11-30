from pydantic import BaseModel
from typing import Optional
from .types import UTCDatetime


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
  created_at: UTCDatetime
  updated_at: Optional[UTCDatetime] = None

  class Config:
    from_attributes = True
