"""Colectores: programas instalados en las plantas que hacen los pings."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, LargeBinary, String, UniqueConstraint, func
from sqlalchemy.orm import relationship

from ..core.database import Base
from .tenant import TenantMixin


class Collector(TenantMixin, Base):
  __tablename__ = "collectors"
  __table_args__ = (
    UniqueConstraint("tenant_id", "name"),
    # Por ahora, uno por ubicacion: el reparto entre varios es la etapa 3
    UniqueConstraint("tenant_id", "location_id"),
  )

  id = Column(Integer, primary_key=True)
  name = Column(String(100), nullable=False)
  location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"))
  # Clave publica Ed25519. NULL: todavia no se hizo el alta en la planta
  public_key = Column(LargeBinary)
  # Alta pendiente: hash del codigo de un solo uso
  enroll_hash = Column(String(64))
  enroll_expires_at = Column(DateTime)
  enrolled_at = Column(DateTime)
  last_seen_at = Column(DateTime)
  version = Column(String(50))
  platform = Column(String(50))
  # Lo que informa el colector sobre su ultima ronda
  denied_count = Column(Integer, nullable=False, default=0, server_default="0")
  last_error = Column(String(500))
  created_at = Column(DateTime, server_default=func.now())

  location = relationship("Location")
