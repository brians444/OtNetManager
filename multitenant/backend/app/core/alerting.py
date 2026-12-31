"""Alertas de equipo caido, a partir de los chequeos ya guardados, y de colector
sin conexion."""
import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..models.collector import Collector
from ..models.monitoring import Alert, AlertConfig, AlertSeverity, AlertStatus, DeviceStatusHistory
from ..models.user import Device, DeviceInterface
from .coverage import Coverage, is_connected
from .routes import Routes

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
# Cuando vuelve un relay, los de atras tardan hasta 90 s por eslabon en reconectarse
BACK_AFTER_RELAY = timedelta(minutes=5)


def update_collector_alerts(db: Session) -> bool:
  """Una alerta por colector sin conexion, en lugar de una por equipo: de los
  equipos no se sabe nada. Se resuelve sola al volver. Si cayo un relay, la alerta
  es suya y no de los que salen por el. Uno pausado no tiene alertas, salvo que deje
  sin conexion a otros. Devuelve si algo cambio."""
  coverage, routes = Coverage(db), Routes(db)
  open_alerts: dict[int, list[Alert]] = {}
  for alert in db.query(Alert).filter(
    Alert.collector_id.isnot(None), Alert.status.in_(OPEN_ALERT_STATUSES)
  ):
    open_alerts.setdefault(alert.collector_id, []).append(alert)

  changed = False
  for collector in sorted(db.query(Collector).filter(
    Collector.public_key.isnot(None), Collector.location_id.isnot(None)
  ), key=is_connected, reverse=True):  # antes los que volvieron: puede ser un relay
    cut_off = [c for c in routes.cut_off_by(collector) if not c.paused]
    if is_connected(collector) or (collector.paused and not cut_off):
      for alert in open_alerts.get(collector.id, []):
        alert.status = AlertStatus.RESOLVED.value
        alert.resolved_at = datetime.utcnow()
        changed = True
      db.flush()
      continue
    # Entre el alta y el primer arranque se le da un rato
    just_enrolled = collector.last_seen_at is None and (
      datetime.utcnow() - collector.enrolled_at < NEVER_CONNECTED_AFTER)
    if collector.id in open_alerts or just_enrolled or _relay_to_blame(db, routes, collector):
      continue
    unmeasured = _unmeasured(db, coverage, [collector, *cut_off])
    db.add(Alert(
      collector_id=collector.id,
      title=f"Collector Offline: {collector.name}",
      message=(
        f"{unmeasured} interfaces are not being measured." if unmeasured
        else "Its interfaces are being measured by another collector."
      ) + (
        f" Collectors behind it are also offline: {', '.join(c.name for c in cut_off)}."
        if cut_off else ""
      ),
      severity=(AlertSeverity.CRITICAL if unmeasured else AlertSeverity.WARNING).value,
    ))
    logger.warning("Alerta: colector %s sin conexion", collector.name)
    changed = True
  return changed


def _relay_to_blame(db: Session, routes: Routes, collector: Collector) -> bool:
  """Cayo el relay por el que sale, o volvio hace un rato y todavia se reconecta."""
  if routes.without_route(collector):
    return True
  relays = routes.relays_of(collector)
  recently = datetime.utcnow() - BACK_AFTER_RELAY
  if any(r.relay_resumed_at and r.relay_resumed_at > recently for r in relays):
    return True
  return db.query(Alert).filter(
    Alert.collector_id.in_([r.id for r in relays]), Alert.resolved_at > recently,
  ).first() is not None


def _unmeasured(db: Session, coverage: Coverage, collectors: list[Collector]) -> int:
  """Interfaces de estos colectores que ahora no mide nadie."""
  total = 0
  for interface in db.query(DeviceInterface).join(DeviceInterface.device).filter(
    Device.location_id.in_({c.location_id for c in collectors} - {None}),
    Device.monitoring_enabled.is_(True),
    DeviceInterface.ip_address.isnot(None), DeviceInterface.ip_address != "",
  ):
    candidates = coverage.candidates_for(interface)
    total += any(c in candidates for c in collectors) and not any(map(is_connected, candidates))
  return total
