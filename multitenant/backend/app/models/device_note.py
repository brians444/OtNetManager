"""Device Notes model

Allows users to add collaborative notes/comments to devices.
"""
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, func
from sqlalchemy.orm import relationship, backref
from ..core.database import Base
from .tenant import TenantMixin


class DeviceNote(TenantMixin, Base):
  """Notas/comentarios en dispositivos"""
  __tablename__ = "device_notes"

  id = Column(Integer, primary_key=True, index=True)
  device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
  user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
  username = Column(String(50), nullable=True)
  content = Column(Text, nullable=False)
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  device = relationship("Device", backref=backref("notes", cascade="all, delete-orphan"))
  user = relationship("User")
