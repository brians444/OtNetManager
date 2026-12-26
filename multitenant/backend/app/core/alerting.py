"""Alertas de equipo caido, a partir de los chequeos ya guardados."""
import logging
from datetime import datetime

from sqlalchemy.orm import Session

from ..models.monitoring import Alert, AlertConfig, AlertStatus, DeviceStatusHistory
from ..models.user import DeviceInterface

logger = logging.getLogger(__name__)

OPEN_ALERT_STATUSES = (AlertStatus.ACTIVE.value, AlertStatus.ACKNOWLEDGED.value)


def select_alert_config(db: Session, interface_id: int):
  """Config de alerta que aplica a una interfaz: la especifica si existe, si
  no la global (interface_id NULL). Se ordena por "IS NULL" y no por
  interface_id DESC porque PostgreSQL pone los NULL primero en orden
  descendente: con DESC ganaria siempre la global."""
  return db.query(AlertConfig).filter(
    (AlertConfig.interface_id == interface_id) | (AlertConfig.interface_id.is_(None)),
    AlertConfig.enabled.is_(True),
  ).order_by(AlertConfig.interface_id.is_(None), AlertConfig.id).first()


def update_alerts(db: Session, statuses: dict[int, bool]) -> int:
  """Abre o resuelve alertas segun el ultimo estado de cada interfaz
  ({interface_id: en linea}), que ya tiene que estar en el historial. Devuelve
  cuantas se abrieron. No confirma la transaccion."""
  if not statuses:
    return 0
  open_alerts: dict[int, list[Alert]] = {}
  for alert in db.query(Alert).filter(
    Alert.interface_id.in_(statuses), Alert.status.in_(OPEN_ALERT_STATUSES)
  ):
    open_alerts.setdefault(alert.interface_id, []).append(alert)

  created = 0
  for interface_id, is_online in statuses.items():
    if is_online:
      for alert in open_alerts.get(interface_id, []):
        alert.status = AlertStatus.RESOLVED.value
        alert.resolved_at = datetime.utcnow()
    # Una alerta reconocida sigue abierta (el equipo sigue caido): no se crea
    # otra hasta que se resuelva.
    elif interface_id not in open_alerts and _open_alert(db, interface_id):
      created += 1
  return created


def _open_alert(db: Session, interface_id: int) -> bool:
  config = select_alert_config(db, interface_id)
  if config is None:
    return False
  threshold = max(config.offline_threshold, 1)
  last = [row[0] for row in db.query(DeviceStatusHistory.status).filter(
    DeviceStatusHistory.interface_id == interface_id
  ).order_by(DeviceStatusHistory.checked_at.desc(), DeviceStatusHistory.id.desc()).limit(threshold)]
  if last != ["offline"] * threshold:
    return False
  interface = db.get(DeviceInterface, interface_id)
  db.add(Alert(
    interface_id=interface_id,
    alert_config_id=config.id,
    title=f"Device Offline: {interface.device.name}",
    message=(
      f"Interface {interface.name} ({interface.ip_address}) has been offline "
      f"for {threshold} consecutive checks."
    ),
    severity=config.severity,
  ))
  logger.warning("Alerta: interfaz %s sin respuesta", interface_id)
  return True
