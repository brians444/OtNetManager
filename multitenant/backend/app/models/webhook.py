from sqlalchemy import Column, Integer, String, Boolean, DateTime, JSON, func
from ..core.database import Base
from .tenant import TenantMixin


class WebhookConfig(TenantMixin, Base):
  __tablename__ = "webhook_configs"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), nullable=False)
  url = Column(String(500), nullable=False)
  # Eventos que disparan el webhook: device.created, device.updated, device.deleted
  events = Column(JSON, nullable=False, default=list)
  enabled = Column(Boolean, default=True)
  # Secreto opcional para firma HMAC-SHA256 en header X-Webhook-Secret
  secret = Column(String(200), nullable=True)
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  @property
  def has_secret(self) -> bool:
    return bool(self.secret)
