from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, func
from sqlalchemy.orm import relationship
from ..core.database import Base
from .tenant import TenantMixin


class InstalacionTemplate(TenantMixin, Base):
  __tablename__ = "instalacion_templates"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), nullable=False)
  description = Column(String(500))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  items = relationship(
    "InstalacionTemplateItem",
    back_populates="template",
    cascade="all, delete-orphan",
    order_by="InstalacionTemplateItem.sort_order",
  )


class InstalacionTemplateItem(TenantMixin, Base):
  __tablename__ = "instalacion_template_items"

  id = Column(Integer, primary_key=True, index=True)
  template_id = Column(Integer, ForeignKey("instalacion_templates.id", ondelete="CASCADE"), nullable=False)
  name = Column(String(100), nullable=False)
  asset_type_id = Column(Integer, ForeignKey("asset_types.id", ondelete="SET NULL"))
  model = Column(String(100))
  brand = Column(String(100))
  sort_order = Column(Integer, default=0)

  template = relationship("InstalacionTemplate", back_populates="items")
  asset_type_rel = relationship("AssetType")

  @property
  def order(self) -> int:
    """Alias de sort_order: 'order' es palabra reservada en SQL, se evita como nombre de columna."""
    return self.sort_order
