from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, status
from sqlalchemy.orm import Session
from typing import List

from ..core.database import get_db
from ..core.deps import get_current_admin_user
from ..models.webhook import WebhookConfig
from ..models.user import Device
from ..schemas.schemas import (
  WebhookConfigCreate, WebhookConfigUpdate, WebhookConfigResponse, WebhookBulkResult
)
from ..utils.webhooks import fire_event, device_to_payload

router = APIRouter()


# ========== CRUD ==========

@router.get("", response_model=List[WebhookConfigResponse])
def list_webhooks(
  db: Session = Depends(get_db),
  current_user=Depends(get_current_admin_user),
):
  return db.query(WebhookConfig).order_by(WebhookConfig.id).all()


@router.post("", response_model=WebhookConfigResponse, status_code=status.HTTP_201_CREATED)
def create_webhook(
  webhook: WebhookConfigCreate,
  db: Session = Depends(get_db),
  current_user=Depends(get_current_admin_user),
):
  data = webhook.model_dump()
  data["secret"] = data["secret"] or None
  db_webhook = WebhookConfig(**data)
  db.add(db_webhook)
  db.commit()
  db.refresh(db_webhook)
  return db_webhook


@router.put("/{webhook_id}", response_model=WebhookConfigResponse)
def update_webhook(
  webhook_id: int,
  webhook: WebhookConfigUpdate,
  db: Session = Depends(get_db),
  current_user=Depends(get_current_admin_user),
):
  db_webhook = db.query(WebhookConfig).filter(WebhookConfig.id == webhook_id).first()
  if not db_webhook:
    raise HTTPException(status_code=404, detail="Webhook no encontrado")
  # El secreto no se devuelve nunca, asi que el formulario de edicion no lo
  # conoce: si no viene, se conserva; "" o null lo borran.
  for field, value in webhook.model_dump(exclude_unset=True).items():
    if field == "secret":
      value = value or None
    setattr(db_webhook, field, value)
  db.commit()
  db.refresh(db_webhook)
  return db_webhook


@router.delete("/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_webhook(
  webhook_id: int,
  db: Session = Depends(get_db),
  current_user=Depends(get_current_admin_user),
):
  db_webhook = db.query(WebhookConfig).filter(WebhookConfig.id == webhook_id).first()
  if not db_webhook:
    raise HTTPException(status_code=404, detail="Webhook no encontrado")
  db.delete(db_webhook)
  db.commit()


# ========== BULK SEND ==========

@router.post("/send-all-devices", response_model=WebhookBulkResult)
def send_all_devices(
  background_tasks: BackgroundTasks,
  db: Session = Depends(get_db),
  current_user=Depends(get_current_admin_user),
):
  """Envía todos los dispositivos a los webhooks habilitados con evento device.created."""
  devices = db.query(Device).all()
  total = len(devices)

  def _bulk_send():
    sent = 0
    errors = 0
    for device in devices:
      try:
        payload = device_to_payload(device, db)
        fire_event(db, "device.created", payload)
        sent += 1
      except Exception:
        errors += 1

  background_tasks.add_task(_bulk_send)

  return WebhookBulkResult(total=total, sent=total, errors=0)
