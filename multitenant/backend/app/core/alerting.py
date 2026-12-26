"""Alertas de equipo caido, a partir de los chequeos ya guardados, y de colector
sin conexion."""
import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..models.collector import Collector
from ..models.monitoring import Alert, AlertConfig, AlertSeverity, AlertStatus, DeviceStatusHistory
from ..models.user import Device, DeviceInterface
from .coverage import Coverage, is_connected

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


NEVER_CONNECTED_AFTER = timedelta(minutes=10)


def update_collector_alerts(db: Session) -> bool:
  """Una alerta por colector sin conexion, en lugar de una por equipo: de los
  equipos no se sabe nada. Se resuelve sola al volver. Devuelve si algo cambio."""
  coverage = Coverage(db)
  open_alerts: dict[int, list[Alert]] = {}
  for alert in db.query(Alert).filter(
    Alert.collector_id.isnot(None), Alert.status.in_(OPEN_ALERT_STATUSES)
  ):
    open_alerts.setdefault(alert.collector_id, []).append(alert)

  changed = False
  for collector in db.query(Collector).filter(
    Collector.public_key.isnot(None), Collector.location_id.isnot(None)
  ):
    if is_connected(collector):
      for alert in open_alerts.get(collector.id, []):
        alert.status = AlertStatus.RESOLVED.value
        alert.resolved_at = datetime.utcnow()
        changed = True
      continue
    # Entre el alta y el primer arranque se le da un rato
    just_enrolled = collector.last_seen_at is None and (
      datetime.utcnow() - collector.enrolled_at < NEVER_CONNECTED_AFTER)
    if collector.id in open_alerts or just_enrolled:
      continue
    unmeasured = 0
    for interface in db.query(DeviceInterface).join(DeviceInterface.device).filter(
      Device.location_id == collector.location_id, Device.monitoring_enabled.is_(True),
      DeviceInterface.ip_address.isnot(None), DeviceInterface.ip_address != "",
    ):
      candidates = coverage.candidates_for(interface)
      unmeasured += collector in candidates and not any(map(is_connected, candidates))
    db.add(Alert(
      collector_id=collector.id,
      title=f"Collector Offline: {collector.name}",
      message=(
        f"{unmeasured} interfaces are not being measured." if unmeasured
        else "Its interfaces are being measured by another collector."
      ),
      severity=(AlertSeverity.CRITICAL if unmeasured else AlertSeverity.WARNING).value,
    ))
    logger.warning("Alerta: colector %s sin conexion", collector.name)
    changed = True
  return changed
