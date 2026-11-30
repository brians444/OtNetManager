"""Backup schemas"""
from pydantic import BaseModel
from typing import Optional, List
from .types import UTCDatetime


class BackupResponse(BaseModel):
  id: int
  filename: str
  file_size: Optional[int] = None
  file_size_human: Optional[str] = None
  backup_type: str  # manual, scheduled
  status: str  # completed, failed
  error_message: Optional[str] = None
  created_by: Optional[int] = None
  created_by_name: Optional[str] = None
  created_at: UTCDatetime


class BackupListResponse(BaseModel):
  total: int
  backups: List[BackupResponse]


class BackupConfigResponse(BaseModel):
  id: int
  enabled: bool
  schedule_cron: str
  retention_count: int
  backup_directory: str
  compress: bool


class BackupConfigUpdate(BaseModel):
  enabled: Optional[bool] = None
  schedule_cron: Optional[str] = None
  retention_count: Optional[int] = None
  compress: Optional[bool] = None


class CreateBackupResponse(BaseModel):
  success: bool
  message: str
  backup: Optional[BackupResponse] = None
