from pydantic import BaseModel
from typing import Optional, Any, List
from .types import UTCDatetime


class FieldChange(BaseModel):
  field: str
  old_value: Any = None
  new_value: Any = None


class DeviceHistoryResponse(BaseModel):
  id: int
  username: Optional[str] = None
  action: str
  changes: List[FieldChange] = []
  details: Optional[dict] = None
  created_at: UTCDatetime
