"""Backup API endpoints"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from datetime import datetime
from typing import List
import os
import shutil
import gzip

from ..core.database import get_db
from ..core.deps import get_current_user, get_current_admin_user
from ..core.config import settings
from ..core.scheduler import build_backup_trigger, reschedule_backup_job
from ..models.user import User
from ..models.monitoring import BackupHistory, BackupConfig
from ..schemas.backup import (
  BackupResponse, BackupListResponse, BackupConfigResponse,
  BackupConfigUpdate, CreateBackupResponse
)

router = APIRouter()


def format_file_size(size_bytes: int) -> str:
  """Format file size in human-readable format"""
  if size_bytes < 1024:
    return f"{size_bytes} B"
  elif size_bytes < 1024 * 1024:
    return f"{size_bytes / 1024:.1f} KB"
  elif size_bytes < 1024 * 1024 * 1024:
    return f"{size_bytes / (1024 * 1024):.1f} MB"
  else:
    return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"


def enrich_backup(backup: BackupHistory, db: Session) -> BackupResponse:
  """Enrich backup with related entity names"""
  creator_name = None
  if backup.created_by:
    user = db.query(User).filter(User.id == backup.created_by).first()
    creator_name = user.username if user else None

  return BackupResponse(
    id=backup.id,
    filename=backup.filename,
    file_size=backup.file_size,
    file_size_human=format_file_size(backup.file_size) if backup.file_size else None,
    backup_type=backup.backup_type,
    status=backup.status,
    error_message=backup.error_message,
    created_by=backup.created_by,
    created_by_name=creator_name,
    created_at=backup.created_at
  )


@router.get("", response_model=BackupListResponse)
def list_backups(
  skip: int = 0,
  limit: int = 50,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """List all backups"""
  total = db.query(BackupHistory).count()
  backups = db.query(BackupHistory).order_by(
    BackupHistory.created_at.desc()
  ).offset(skip).limit(limit).all()

  return BackupListResponse(
    total=total,
    backups=[enrich_backup(b, db) for b in backups]
  )


@router.post("", response_model=CreateBackupResponse)
def create_backup(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_admin_user)
):
  """Create a manual backup (admin only)"""
  # Only works with SQLite
  if settings.database.type != "sqlite":
    raise HTTPException(
      status_code=400,
      detail="Manual backup only supported for SQLite databases"
    )

  try:
    # Get backup config
    config = db.query(BackupConfig).first()

    # Get database path
    db_path = settings.database.url.replace("sqlite:///", "")

    # Create backup directory if it doesn't exist
    backup_dir = os.path.join(os.path.dirname(db_path), config.backup_directory if config else "backups")
    os.makedirs(backup_dir, exist_ok=True)

    # Generate filename
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if config and config.compress:
      filename = f"ipcontrol_manual_{timestamp}.db.gz"
      backup_path = os.path.join(backup_dir, filename)
      # Compress backup
      with open(db_path, 'rb') as f_in:
        with gzip.open(backup_path, 'wb') as f_out:
          shutil.copyfileobj(f_in, f_out)
    else:
      filename = f"ipcontrol_manual_{timestamp}.db"
      backup_path = os.path.join(backup_dir, filename)
      # Simple copy
      shutil.copy2(db_path, backup_path)

    file_size = os.path.getsize(backup_path)

    # Record in history
    history = BackupHistory(
      filename=filename,
      file_path=backup_path,
      file_size=file_size,
      backup_type="manual",
      status="completed",
      created_by=current_user.id
    )
    db.add(history)
    db.commit()
    db.refresh(history)

    return CreateBackupResponse(
      success=True,
      message=f"Backup created successfully: {filename}",
      backup=enrich_backup(history, db)
    )

  except Exception as e:
    # Record failed backup
    history = BackupHistory(
      filename=f"failed_manual_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
      file_path="",
      backup_type="manual",
      status="failed",
      error_message=str(e),
      created_by=current_user.id
    )
    db.add(history)
    db.commit()

    raise HTTPException(status_code=500, detail=f"Backup failed: {str(e)}")


@router.get("/{backup_id}/download")
def download_backup(
  backup_id: int,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_admin_user)
):
  """Download a backup file (admin only)"""
  backup = db.query(BackupHistory).filter(BackupHistory.id == backup_id).first()
  if not backup:
    raise HTTPException(status_code=404, detail="Backup not found")

  if backup.status != "completed":
    raise HTTPException(status_code=400, detail="Backup is not available for download")

  if not os.path.exists(backup.file_path):
    raise HTTPException(status_code=404, detail="Backup file not found on disk")

  return FileResponse(
    path=backup.file_path,
    filename=backup.filename,
    media_type="application/octet-stream"
  )


@router.delete("/{backup_id}")
def delete_backup(
  backup_id: int,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_admin_user)
):
  """Delete a backup (admin only)"""
  backup = db.query(BackupHistory).filter(BackupHistory.id == backup_id).first()
  if not backup:
    raise HTTPException(status_code=404, detail="Backup not found")

  # Delete file if exists
  if backup.file_path and os.path.exists(backup.file_path):
    try:
      os.remove(backup.file_path)
    except Exception as e:
      raise HTTPException(status_code=500, detail=f"Failed to delete backup file: {str(e)}")

  db.delete(backup)
  db.commit()

  return {"message": "Backup deleted"}


@router.get("/config", response_model=BackupConfigResponse)
def get_backup_config(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """Get backup configuration"""
  config = db.query(BackupConfig).first()
  if not config:
    raise HTTPException(status_code=404, detail="Backup config not found")

  return BackupConfigResponse(
    id=config.id,
    enabled=config.enabled,
    schedule_cron=config.schedule_cron,
    retention_count=config.retention_count,
    backup_directory=config.backup_directory,
    compress=config.compress
  )


@router.put("/config", response_model=BackupConfigResponse)
def update_backup_config(
  data: BackupConfigUpdate,
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_admin_user)
):
  """Update backup configuration (admin only)"""
  config = db.query(BackupConfig).first()
  if not config:
    raise HTTPException(status_code=404, detail="Backup config not found")

  update_data = data.model_dump(exclude_unset=True)
  cron_expr = update_data.get("schedule_cron")
  if cron_expr is not None:
    try:
      build_backup_trigger(cron_expr)
    except ValueError as e:
      raise HTTPException(status_code=400, detail=f"schedule_cron invalido: {e}")
  if update_data.get("retention_count") is not None and update_data["retention_count"] < 1:
    raise HTTPException(status_code=400, detail="retention_count debe ser mayor a 0")

  for key, value in update_data.items():
    setattr(config, key, value)

  db.commit()
  db.refresh(config)

  if cron_expr is not None:
    reschedule_backup_job(config.schedule_cron)

  return BackupConfigResponse(
    id=config.id,
    enabled=config.enabled,
    schedule_cron=config.schedule_cron,
    retention_count=config.retention_count,
    backup_directory=config.backup_directory,
    compress=config.compress
  )
