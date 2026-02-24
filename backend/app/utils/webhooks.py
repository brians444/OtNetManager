"""Webhook firing utility.

Dispara HTTP POST a todas las URLs configuradas cuando ocurre un evento.
Se ejecuta en background para no bloquear la respuesta al cliente.
"""
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..models.webhook import WebhookConfig

logger = logging.getLogger(__name__)

WEBHOOK_TIMEOUT = 10  # segundos


def _build_payload(event: str, data: dict) -> dict:
  return {
    "event": event,
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "data": data,
  }


def _sign_payload(body: str, secret: str) -> str:
  return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


def _fire_single(url: str, payload: dict, secret: str | None) -> bool:
  body = json.dumps(payload)
  headers = {"Content-Type": "application/json"}
  if secret:
    headers["X-Webhook-Secret"] = _sign_payload(body, secret)
  try:
    response = httpx.post(url, content=body, headers=headers, timeout=WEBHOOK_TIMEOUT)
    if response.status_code < 400:
      return True
    logger.warning("Webhook %s respondió %s", url, response.status_code)
    return False
  except Exception as exc:
    logger.error("Error disparando webhook %s: %s", url, exc)
    return False


def fire_event(db: Session, event: str, data: dict) -> None:
  """Llamar desde BackgroundTasks. Carga los webhooks activos y dispara."""
  configs = (
    db.query(WebhookConfig)
    .filter(WebhookConfig.enabled == True)  # noqa: E712
    .all()
  )
  payload = _build_payload(event, data)
  for cfg in configs:
    if event in (cfg.events or []):
      _fire_single(cfg.url, payload, cfg.secret)


def device_to_payload(device: Any, db: Session) -> dict:
  """Convierte un objeto Device a dict serializable para el payload."""
  from ..models.user import Location, Sector

  location_name = None
  sector_name = None
  if device.location_id:
    loc = db.query(Location).filter_by(id=device.location_id).first()
    if loc:
      location_name = loc.name
  if device.sector_id:
    sec = db.query(Sector).filter_by(id=device.sector_id).first()
    if sec:
      sector_name = sec.name

  interfaces = []
  for iface in (device.interfaces or []):
    interfaces.append({
      "id": iface.id,
      "name": iface.name,
      "ip_address": iface.ip_address,
      "mac_address": iface.mac_address,
      "is_primary": iface.is_primary,
    })

  return {
    "id": device.id,
    "name": device.name,
    "hostname": device.hostname,
    "model": device.model,
    "brand": device.brand,
    "location": location_name,
    "sector": sector_name,
    "detail": device.detail,
    "interfaces": interfaces,
  }
