from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from ..core.database import get_db
from ..core.deps import get_current_active_user, get_allowed_location_ids, check_location_access, require_permission
from ..models.user import User, Instalacion, Sector, Device, DeviceInterface, Subnet
from ..models.instalacion_template import InstalacionTemplate, InstalacionTemplateItem
from ..schemas.schemas import (
  InstalacionTemplateCreate, InstalacionTemplateUpdate, InstalacionTemplateResponse,
  ApplyInstalacionTemplateRequest, ApplyInstalacionTemplateResponse, ApplyInstalacionTemplateResultItem,
)
from ..utils.network import get_free_ips_in_subnet, get_used_ips_in_subnet, is_ip_in_subnet

router = APIRouter()


@router.get("", response_model=List[InstalacionTemplateResponse])
def list_templates(
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_active_user),
):
  """Listar plantillas de instalacion disponibles"""
  return db.query(InstalacionTemplate).order_by(InstalacionTemplate.name).all()


@router.post("", response_model=InstalacionTemplateResponse, status_code=status.HTTP_201_CREATED)
def create_template(
  payload: InstalacionTemplateCreate,
  db: Session = Depends(get_db),
  current_user: User = Depends(require_permission("location_manage")),
):
  """Crear una plantilla con sus equipos (items)"""
  db_template = InstalacionTemplate(name=payload.name, description=payload.description)
  db.add(db_template)
  db.flush()
  for i, item in enumerate(payload.items):
    db.add(InstalacionTemplateItem(
      template_id=db_template.id,
      name=item.name,
      asset_type_id=item.asset_type_id,
      model=item.model,
      brand=item.brand,
      sort_order=item.order if item.order else i,
    ))
  db.commit()
  db.refresh(db_template)
  return db_template


@router.put("/{template_id}", response_model=InstalacionTemplateResponse)
def update_template(
  template_id: int,
  payload: InstalacionTemplateUpdate,
  db: Session = Depends(get_db),
  current_user: User = Depends(require_permission("location_manage")),
):
  """Actualizar nombre/descripcion de una plantilla y, si se envian items, reemplazarlos todos"""
  db_template = db.query(InstalacionTemplate).filter(InstalacionTemplate.id == template_id).first()
  if not db_template:
    raise HTTPException(status_code=404, detail="Plantilla no encontrada")

  if payload.name is not None:
    db_template.name = payload.name
  if payload.description is not None:
    db_template.description = payload.description
  if payload.items is not None:
    db.query(InstalacionTemplateItem).filter(InstalacionTemplateItem.template_id == template_id).delete()
    for i, item in enumerate(payload.items):
      db.add(InstalacionTemplateItem(
        template_id=template_id,
        name=item.name,
        asset_type_id=item.asset_type_id,
        model=item.model,
        brand=item.brand,
        sort_order=item.order if item.order else i,
      ))

  db.commit()
  db.refresh(db_template)
  return db_template


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(
  template_id: int,
  db: Session = Depends(get_db),
  current_user: User = Depends(require_permission("location_manage")),
):
  """Eliminar una plantilla (y sus items, por cascada)"""
  db_template = db.query(InstalacionTemplate).filter(InstalacionTemplate.id == template_id).first()
  if not db_template:
    raise HTTPException(status_code=404, detail="Plantilla no encontrada")
  db.delete(db_template)
  db.commit()


@router.post("/apply", response_model=ApplyInstalacionTemplateResponse)
def apply_template(
  payload: ApplyInstalacionTemplateRequest,
  db: Session = Depends(get_db),
  current_user: User = Depends(require_permission("device_create")),
):
  """Crear un dispositivo por cada item de la plantilla, asociado a la instalacion
  indicada, tomando para cada uno la siguiente IP libre de la subred elegida."""
  db_template = db.query(InstalacionTemplate).filter(InstalacionTemplate.id == payload.template_id).first()
  if not db_template:
    raise HTTPException(status_code=404, detail="Plantilla no encontrada")
  if not db_template.items:
    raise HTTPException(status_code=400, detail="La plantilla no tiene equipos definidos")

  instalacion = db.query(Instalacion).filter(Instalacion.id == payload.instalacion_id).first()
  if not instalacion:
    raise HTTPException(status_code=404, detail="Instalacion no encontrada")

  sector = db.query(Sector).filter(Sector.id == instalacion.locacion_id).first() if instalacion.locacion_id else None
  allowed_ids = get_allowed_location_ids(db, current_user)
  if sector and not check_location_access(allowed_ids, sector.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")

  subnet = db.query(Subnet).filter(Subnet.id == payload.subnet_id).first()
  if not subnet:
    raise HTTPException(status_code=404, detail="Subred no encontrada")

  items = sorted(db_template.items, key=lambda item: item.sort_order)

  def default_name(item: InstalacionTemplateItem) -> str:
    # Sin espacios de relleno alrededor del separador: solo los que ya
    # formen parte de los nombres de la instalacion o del item.
    return f"{instalacion.name.strip()}-{item.name.strip()}"

  ip_by_item: dict = {}
  name_by_item: dict = {}

  if payload.ip_overrides:
    override_map = {o.item_id: o for o in payload.ip_overrides}
    missing = [item.id for item in items if item.id not in override_map]
    if missing:
      raise HTTPException(status_code=400, detail=f"Faltan IPs para los items: {missing}")

    used_ips = get_used_ips_in_subnet(db, subnet.id)
    seen_ips = set()
    for item in items:
      override = override_map[item.id]
      ip = override.ip_address.strip()
      if not is_ip_in_subnet(ip, subnet.subnet):
        raise HTTPException(status_code=400, detail=f"La IP {ip} no es valida o no pertenece a la subred {subnet.subnet}")
      if ip in used_ips:
        raise HTTPException(status_code=400, detail=f"La IP {ip} ya esta en uso")
      if ip in seen_ips:
        raise HTTPException(status_code=400, detail=f"La IP {ip} esta repetida entre los equipos de la plantilla")
      seen_ips.add(ip)
      ip_by_item[item.id] = ip
      name_by_item[item.id] = (override.device_name or "").strip() or default_name(item)
  else:
    free_ips = get_free_ips_in_subnet(
      db, subnet.id, subnet.subnet, limit=len(items),
      gateway=subnet.default_gateway,
    )
    if len(free_ips) < len(items):
      raise HTTPException(
        status_code=400,
        detail=(
          f"La subred no tiene suficientes IPs libres: se necesitan {len(items)}, "
          f"quedan {len(free_ips)} disponibles"
        ),
      )
    for item, ip in zip(items, free_ips):
      ip_by_item[item.id] = ip
      name_by_item[item.id] = default_name(item)

  created = []
  for item in items:
    db_device = Device(
      name=name_by_item[item.id],
      location_id=sector.location_id if sector else None,
      sector_id=instalacion.locacion_id,
      instalacion_id=instalacion.id,
      model=item.model,
      brand=item.brand,
      asset_type=item.asset_type_id,
      created_by=current_user.id,
    )
    db.add(db_device)
    db.flush()
    db.add(DeviceInterface(
      device_id=db_device.id,
      name="eth0",
      ip_address=ip_by_item[item.id],
      subnet_id=subnet.id,
      is_primary=True,
    ))
    created.append(ApplyInstalacionTemplateResultItem(
      device_id=db_device.id,
      device_name=db_device.name,
      ip_address=ip_by_item[item.id],
    ))

  db.commit()
  return ApplyInstalacionTemplateResponse(created=created)
