"""Colectores: programas instalados en las plantas que hacen los pings."""
from sqlalchemy import JSON, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, LargeBinary, String, UniqueConstraint, func
from sqlalchemy.orm import relationship

from ..core.database import Base
from .tenant import TenantMixin


# Que mide un colector dentro de su ubicacion (ver core/coverage.py)
COVERS_LOCATION = "location"
COVERS_LOCATION_BACKUP = "location_backup"
COVERS_SUBNETS = "subnets"  # solo las de CollectorSubnet


class Collector(TenantMixin, Base):
  __tablename__ = "collectors"
  __table_args__ = (
    UniqueConstraint("tenant_id", "name"),
  )

  id = Column(Integer, primary_key=True)
  name = Column(String(100), nullable=False)
  location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"))
  coverage = Column(
    String(20), nullable=False, default=COVERS_LOCATION, server_default=COVERS_LOCATION)
  # Clave publica Ed25519. NULL: todavia no se hizo el alta en la planta
  public_key = Column(LargeBinary)
  # Alta pendiente: hash del codigo de un solo uso
  enroll_hash = Column(String(64))
  enroll_expires_at = Column(DateTime)
  enrolled_at = Column(DateTime)
  last_seen_at = Column(DateTime)
  version = Column(String(50))
  platform = Column(String(50))
  # Equipo donde corre, segun el mismo colector (0.5 o superior)
  hostname = Column(String(255))
  os = Column(String(255))
  ip_addresses = Column(JSON)
  # Donde escucha a otros colectores, si es relay (0.6 o superior)
  relay_address = Column(String(50))
  # Pausado desde la web: sigue conectado, pero no mide ni escanea
  paused = Column(Boolean, nullable=False, default=False, server_default="false")
  # No deja pasar a los que salen por el; lo suyo lo sigue midiendo
  relay_paused = Column(Boolean, nullable=False, default=False, server_default="false")
  relay_resumed_at = Column(DateTime)
  # Lo que informa el colector sobre su ultima ronda
  denied_count = Column(Integer, nullable=False, default=0, server_default="0")
  last_error = Column(String(500))
  created_at = Column(DateTime, server_default=func.now())

  location = relationship("Location")
  subnets = relationship(
    "CollectorSubnet", cascade="all, delete-orphan", passive_deletes=True,
    order_by="CollectorSubnet.subnet_id")
  routes = relationship(
    "CollectorRoute", cascade="all, delete-orphan", passive_deletes=True,
    foreign_keys="CollectorRoute.collector_id", order_by="CollectorRoute.relay_id")


class CollectorSubnet(TenantMixin, Base):
  """Subred asignada a un colector."""
  __tablename__ = "collector_subnets"
  __table_args__ = (UniqueConstraint("collector_id", "subnet_id"),)

  id = Column(Integer, primary_key=True)
  collector_id = Column(
    Integer, ForeignKey("collectors.id", ondelete="CASCADE"), nullable=False)
  subnet_id = Column(
    Integer, ForeignKey("subnets.id", ondelete="CASCADE"), nullable=False, index=True)
  # Mide solo si no hay un principal conectado
  is_backup = Column(Boolean, nullable=False, default=False, server_default="false")

  subnet = relationship("Subnet")


class CollectorRoute(TenantMixin, Base):
  """Un colector autorizado a salir a traves de otro (ver core/routes.py)."""
  __tablename__ = "collector_routes"
  __table_args__ = (
    UniqueConstraint("collector_id", "relay_id"),
    CheckConstraint("collector_id <> relay_id", name="ck_collector_routes_other"),
  )

  id = Column(Integer, primary_key=True)
  collector_id = Column(
    Integer, ForeignKey("collectors.id", ondelete="CASCADE"), nullable=False)
  relay_id = Column(
    Integer, ForeignKey("collectors.id", ondelete="CASCADE"), nullable=False, index=True)
  # Salio por aca la ultima vez que se conecto
  in_use = Column(Boolean, nullable=False, default=False, server_default="false")

  relay = relationship("Collector", foreign_keys=[relay_id])
