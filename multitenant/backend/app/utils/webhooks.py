"""Webhook firing utility.

Dispara HTTP POST a todas las URLs configuradas cuando ocurre un evento.
Se ejecuta en background para no bloquear la respuesta al cliente.
"""
import hashlib
import hmac
import ipaddress
import json
import logging
import socket
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

import httpx
from sqlalchemy.orm import Session

from ..core.config import settings
from ..models.webhook import WebhookConfig

logger = logging.getLogger(__name__)

WEBHOOK_TIMEOUT = 10  # segundos
# En el envio masivo, fallos seguidos tras los que se deja de intentar con un
# webhook: si el receptor esta caido, cada equipo esperaria el timeout.
BULK_MAX_CONSECUTIVE_FAILURES = 3


def _build_payload(event: str, data: dict) -> dict:
  return {
    "event": event,
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "data": data,
  }


def _sign_payload(body: str, secret: str) -> str:
  return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


class BlockedDestination(Exception):
  """La URL apunta a la red interna del servidor."""


def _public_address(host: str, port: int) -> str:
  """IP publica del host. Se rechaza si alguna de sus direcciones es interna:
  un tenant no puede usar el servidor para llegar a otras redes."""
  addresses = {info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
  for address in addresses:
    ip = ipaddress.ip_address(address)
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if not ip.is_global or ip.is_multicast:
      raise BlockedDestination(f"{host} apunta a una red interna")
  return sorted(addresses)[0]


def _post(url: str, body: str, headers: dict, client: Optional[httpx.Client]) -> httpx.Response:
  post = client.post if client is not None else httpx.post
  if settings.webhooks.allow_private_networks:
    return post(url, content=body, headers=headers, timeout=WEBHOOK_TIMEOUT)
  parsed = httpx.URL(url)
  port = parsed.port or (443 if parsed.scheme == "https" else 80)
  address = _public_address(parsed.host, port)
  # Se conecta a la IP ya verificada: si resolviera el nombre otra vez, el DNS
  # podria contestar una interna. El certificado se valida contra el nombre.
  return post(
    parsed.copy_with(host=address), content=body, timeout=WEBHOOK_TIMEOUT,
    headers={**headers, "Host": parsed.netloc.decode()},
    extensions={"sni_hostname": parsed.host},
  )


def _fire_single(
  url: str, payload: dict, secret: str | None, client: Optional[httpx.Client] = None
) -> bool:
  body = json.dumps(payload)
  headers = {"Content-Type": "application/json"}
  if secret:
    headers["X-Webhook-Secret"] = _sign_payload(body, secret)
  try:
    response = _post(url, body, headers, client)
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


def send_bulk(db: Session, event: str, items: Iterable[dict]) -> dict:
  """Envia cada payload a los webhooks habilitados suscriptos a `event`, en la
  request, y devuelve el resultado real.

  Un item cuenta como enviado si todos los webhooks lo aceptaron. Un webhook
  que falla BULK_MAX_CONSECUTIVE_FAILURES veces seguidas se abandona (el resto
  de los items cuentan como error) y se informa en `unreachable`.
  """
  configs = [
    cfg for cfg in db.query(WebhookConfig).filter(WebhookConfig.enabled == True)  # noqa: E712
    if event in (cfg.events or [])
  ]
  items = list(items)
  result = {"total": len(items), "webhooks": len(configs), "sent": 0, "errors": 0, "unreachable": []}
  if not configs:
    return result

  failures = {cfg.id: 0 for cfg in configs}
  abandoned: set = set()
  with httpx.Client() as client:
    for data in items:
      payload = _build_payload(event, data)
      delivered = True
      for cfg in configs:
        if cfg.id in abandoned:
          delivered = False
          continue
        if _fire_single(cfg.url, payload, cfg.secret, client=client):
          failures[cfg.id] = 0
          continue
        delivered = False
        failures[cfg.id] += 1
        if failures[cfg.id] >= BULK_MAX_CONSECUTIVE_FAILURES:
          abandoned.add(cfg.id)
          result["unreachable"].append(cfg.name)
          logger.warning("Envio masivo: se abandona el webhook %s (%s)", cfg.name, cfg.url)
      result["sent" if delivered else "errors"] += 1
  return result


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
    "part_number": device.part_number,
    "location": location_name,
    "sector": sector_name,
    "detail": device.detail,
    "interfaces": interfaces,
  }
