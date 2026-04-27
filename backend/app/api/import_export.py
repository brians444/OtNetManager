from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import List, Optional, Dict, Any
import csv
import json
import io
import os
from datetime import datetime
from ..core.database import get_db
from ..core.deps import get_current_admin_user
from ..schemas.schemas import ImportRequest, ImportResponse, ImportPreview, ImportPreviewItem, ExportRequest, ExportResponse
from ..crud.crud import get_device, get_subnet, get_user
import pandas as pd

router = APIRouter()

# Entidades soportadas para import/export
SUPPORTED_ENTITIES = {
    "devices": {
        "model": "Device",
        "required_fields": ["name"],
        "optional_fields": ["hostname", "location_id", "sector_id", "instalacion_id", "detail", "model", "brand", "asset_type", "is_public", "access_level"],
        "table": "devices"
    },
    "subnets": {
        "model": "Subnet",
        "required_fields": ["name", "subnet", "max_devices"],
        "optional_fields": ["location_id", "network_level_id", "default_gateway", "netmask"],
        "table": "subnets"
    },
    "users": {
        "model": "User",
        "required_fields": ["username", "email", "password"],
        "optional_fields": ["is_active", "is_admin"],
        "table": "users"
    },
    "locations": {
        "model": "Location",
        "required_fields": ["name"],
        "optional_fields": ["description"],
        "table": "locations"
    },
    "sectors": {
        "model": "Sector",
        "required_fields": ["name", "location_id"],
        "optional_fields": ["description"],
        "table": "sectors"
    },
    "instalaciones": {
        "model": "Instalacion",
        "required_fields": ["name", "locacion_id"],
        "optional_fields": ["description"],
        "table": "instalaciones"
    },
    "interfaces": {
        "model": "DeviceInterface",
        "required_fields": ["device_id", "name"],
        "optional_fields": ["ip_address", "mac_address", "subnet_id", "is_primary", "description"],
        "table": "device_interfaces"
    },
    "switches": {
        "model": "Switch",
        "required_fields": ["name"],
        "optional_fields": ["ip_address", "model", "location_id", "description"],
        "table": "switches"
    },
    "vlans": {
        "model": "Vlan",
        "required_fields": ["vlan_number", "name"],
        "optional_fields": ["subnet_id", "description"],
        "table": "vlans"
    },
    "asset_types": {
        "model": "AssetType",
        "required_fields": ["name"],
        "optional_fields": ["description"],
        "table": "asset_types"
    },
    "network_levels": {
        "model": "NetworkLevel",
        "required_fields": ["name"],
        "optional_fields": ["description"],
        "table": "network_levels"
    },
    "switch_ports": {
        "model": "SwitchPort",
        "required_fields": ["switch_id", "port_number"],
        "optional_fields": ["vlan_id", "interface_id", "description"],
        "table": "switch_ports"
    },
}

def validate_entity_data(entity_type: str, data: dict, db: Session) -> ImportPreviewItem:
    """Validar una fila de datos para importación"""
    entity_config = SUPPORTED_ENTITIES.get(entity_type)
    if not entity_config:
        return ImportPreviewItem(
            row_number=0,
            data=data,
            status="error",
            message=f"Tipo de entidad no soportado: {entity_type}"
        )
    
    # Verificar campos requeridos
    missing_fields = []
    for field in entity_config["required_fields"]:
        if field not in data or not str(data[field]).strip():
            # CSV exportado de usuarios tiene hashed_password en lugar de password
            if field == "password" and entity_type == "users" and str(data.get("hashed_password", "")).strip():
                continue
            missing_fields.append(field)
    
    if missing_fields:
        return ImportPreviewItem(
            row_number=data.get("_row_number", 0),
            data=data,
            status="error",
            message=f"Campos requeridos faltantes: {', '.join(missing_fields)}"
        )
    
    # Validaciones específicas por entidad
    warnings = []

    if entity_type == "devices":
        pass  # Basic validation via required fields

    elif entity_type == "subnets":
        # Validar formato de subnet CIDR
        subnet = data.get("subnet", "")
        if not is_valid_subnet(subnet):
            return ImportPreviewItem(
                row_number=data.get("_row_number", 0),
                data=data,
                status="error",
                message=f"Formato de subnet inválido: {subnet}"
            )

    elif entity_type == "users":
        # Validar formato de email
        email = data.get("email", "")
        if not is_valid_email(email):
            return ImportPreviewItem(
                row_number=data.get("_row_number", 0),
                data=data,
                status="error",
                message=f"Formato de email inválido: {email}"
            )

        # Verificar duplicados
        existing = get_user_by_username(db, data.get("username", ""))
        if existing:
            warnings.append(f"Usuario {data.get('username')} ya existe")

    elif entity_type == "interfaces":
        # Validar IP si se proporciona
        ip = data.get("ip_address", "")
        if ip and not is_valid_ip(ip):
            return ImportPreviewItem(
                row_number=data.get("_row_number", 0),
                data=data,
                status="error",
                message=f"Formato de IP inválido: {ip}"
            )
        mac = data.get("mac_address", "")
        if mac and not is_valid_mac(mac):
            warnings.append(f"Formato de MAC inválido: {mac}")

    elif entity_type == "vlans":
        vlan_num = data.get("vlan_number", "")
        try:
            vn = int(vlan_num)
            if vn < 1 or vn > 4094:
                warnings.append(f"VLAN number {vn} fuera de rango (1-4094)")
        except (ValueError, TypeError):
            return ImportPreviewItem(
                row_number=data.get("_row_number", 0),
                data=data,
                status="error",
                message=f"vlan_number debe ser un número: {vlan_num}"
            )
    
    return ImportPreviewItem(
        row_number=data.get("_row_number", 0),
        data=data,
        status="warning" if warnings else "valid",
        message="; ".join(warnings) if warnings else None
    )

def is_valid_ip(ip: str) -> bool:
    """Validar formato de dirección IP"""
    try:
        parts = ip.split('.')
        if len(parts) != 4:
            return False
        for part in parts:
            if not part.isdigit() or not 0 <= int(part) <= 255:
                return False
        return True
    except:
        return False

def is_valid_mac(mac: str) -> bool:
    """Validar formato de MAC address"""
    import re
    pattern = r'^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$'
    return bool(re.match(pattern, mac))

def is_valid_subnet(subnet: str) -> bool:
    """Validar formato de subnet CIDR"""
    try:
        parts = subnet.split('/')
        if len(parts) != 2:
            return False
        ip, mask = parts
        return is_valid_ip(ip) and mask.isdigit() and 0 <= int(mask) <= 32
    except:
        return False

def is_valid_email(email: str) -> bool:
    """Validar formato de email"""
    import re
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email))

def get_device_by_ip(db: Session, ip: str):
    """Obtener dispositivo por IP"""
    from ..models.user import Device
    return db.query(Device).filter(Device.ip_address == ip).first()

def get_user_by_username(db: Session, username: str):
    """Obtener usuario por username"""
    from ..models.user import User
    return db.query(User).filter(User.username == username).first()

def parse_csv_file(file_content: str) -> List[dict]:
    """Parsear archivo CSV a lista de diccionarios"""
    reader = csv.DictReader(io.StringIO(file_content))
    return [dict(row) for row in reader]

def parse_json_file(file_content: str) -> List[dict]:
    """Parsear archivo JSON a lista de diccionarios"""
    data = json.loads(file_content)
    if isinstance(data, list):
        return data
    elif isinstance(data, dict) and "data" in data:
        return data["data"]
    else:
        return [data]

@router.post("/import/preview", response_model=ImportPreview)
async def preview_import(
    entity_type: str = Form(...),
    file: UploadFile = File(...),
    current_user = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Previsualizar datos de importación sin aplicar cambios"""
    if entity_type not in SUPPORTED_ENTITIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de entidad no soportado: {entity_type}"
        )
    
    # Leer archivo
    content = await file.read()
    file_content = content.decode('utf-8')
    
    # Parsear según el tipo de archivo
    if file.filename.endswith('.csv'):
        data_rows = parse_csv_file(file_content)
    elif file.filename.endswith('.json'):
        data_rows = parse_json_file(file_content)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato de archivo no soportado. Use CSV o JSON."
        )
    
    # Validar cada fila
    preview_items = []
    for i, row in enumerate(data_rows, 1):
        row["_row_number"] = i
        item = validate_entity_data(entity_type, row, db)
        preview_items.append(item)
    
    # Calcular estadísticas
    total_rows = len(preview_items)
    valid_rows = len([item for item in preview_items if item.status == "valid"])
    warnings = len([item for item in preview_items if item.status == "warning"])
    errors = len([item for item in preview_items if item.status == "error"])
    
    return ImportPreview(
        total_rows=total_rows,
        valid_rows=valid_rows,
        warnings=warnings,
        errors=errors,
        items=preview_items
    )

@router.post("/import", response_model=ImportResponse)
async def import_data(
    entity_type: str = Form(...),
    file: UploadFile = File(...),
    merge_mode: bool = Form(True),
    dry_run: bool = Form(False),
    current_user = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Importar datos desde archivo CSV o JSON"""
    if entity_type not in SUPPORTED_ENTITIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de entidad no soportado: {entity_type}"
        )
    
    # Leer y parsear archivo
    content = await file.read()
    file_content = content.decode('utf-8')
    
    if file.filename.endswith('.csv'):
        data_rows = parse_csv_file(file_content)
    elif file.filename.endswith('.json'):
        data_rows = parse_json_file(file_content)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato de archivo no soportado. Use CSV o JSON."
        )
    
    # Validar y preparar datos
    preview_items = []
    valid_data = []
    for i, row in enumerate(data_rows, 1):
        row["_row_number"] = i
        item = validate_entity_data(entity_type, row, db)
        preview_items.append(item)
        
        if item.status in ["valid", "warning"]:
            # Limpiar datos para inserción
            clean_data = {k: v for k, v in row.items() if not k.startswith("_")}
            valid_data.append(clean_data)
    
    # Si es dry run, solo devolver preview
    if dry_run:
        total_rows = len(preview_items)
        valid_rows = len([item for item in preview_items if item.status == "valid"])
        warnings = len([item for item in preview_items if item.status == "warning"])
        errors = len([item for item in preview_items if item.status == "error"])
        
        return ImportResponse(
            success=True,
            message="Preview generado exitosamente",
            preview=ImportPreview(
                total_rows=total_rows,
                valid_rows=valid_rows,
                warnings=warnings,
                errors=errors,
                items=preview_items
            )
        )
    
    # Aplicar importación real
    imported_count = 0
    errors = []
    
    try:
        from ..models.user import (
            Device, Subnet, User, Location, Sector, Instalacion,
            DeviceInterface, Switch, Vlan, AssetType, NetworkLevel, SwitchPort
        )

        MODEL_MAP = {
            "devices": Device,
            "subnets": Subnet,
            "users": User,
            "locations": Location,
            "sectors": Sector,
            "instalaciones": Instalacion,
            "interfaces": DeviceInterface,
            "switches": Switch,
            "vlans": Vlan,
            "asset_types": AssetType,
            "network_levels": NetworkLevel,
            "switch_ports": SwitchPort,
        }

        model_class = MODEL_MAP[entity_type]

        # Entities where name has a UNIQUE constraint — safe to upsert by name
        UNIQUE_NAME_ENTITIES = {"locations", "sectors", "asset_types", "network_levels"}

        # Users: special handling for password hashing
        if entity_type == "users":
            from ..core.security import get_password_hash
            for row_data in valid_data:
                sp = db.begin_nested()
                try:
                    clean = row_data.copy()
                    valid_columns = {c.key for c in User.__table__.columns}
                    clean = {k: v for k, v in clean.items() if k in valid_columns}
                    clean = {k: (None if v == "" else v) for k, v in clean.items()}

                    raw_password = row_data.get("password") or None
                    existing_hash = clean.pop("hashed_password", None)

                    if merge_mode:
                        existing = db.query(User).filter(
                            User.username == clean.get("username", "")
                        ).first()
                        if existing:
                            for key, value in clean.items():
                                if key not in {"id", "created_at", "updated_at"}:
                                    setattr(existing, key, value)
                            if raw_password:
                                existing.hashed_password = get_password_hash(raw_password)
                            sp.commit()
                            imported_count += 1
                            continue

                    insert_data = {k: v for k, v in clean.items()
                                   if k not in {"id", "created_at", "updated_at"}}
                    if raw_password:
                        insert_data["hashed_password"] = get_password_hash(raw_password)
                    elif existing_hash:
                        insert_data["hashed_password"] = existing_hash
                    else:
                        raise ValueError("Se requiere password para crear un usuario nuevo")
                    db.add(User(**insert_data))
                    sp.commit()
                    imported_count += 1
                except Exception as e:
                    sp.rollback()
                    errors.append(f"Error fila {row_data.get('_row_number', '?')}: {str(e)}")
            db.commit()
        else:
            if not merge_mode:
                db.query(model_class).delete()
                db.commit()

            # Cast integer fields for entities that need them
            int_fields = set()
            if entity_type == "sectors":
                int_fields = {"location_id"}
            elif entity_type == "instalaciones":
                int_fields = {"locacion_id"}
            elif entity_type == "interfaces":
                int_fields = {"device_id", "subnet_id"}
            elif entity_type == "vlans":
                int_fields = {"vlan_number", "subnet_id"}
            elif entity_type == "switches":
                int_fields = {"location_id"}
            elif entity_type == "subnets":
                int_fields = {"max_devices", "location_id", "network_level_id"}
            elif entity_type == "devices":
                int_fields = {"location_id", "sector_id", "instalacion_id", "asset_type", "created_by"}
            elif entity_type == "switch_ports":
                int_fields = {"switch_id", "vlan_id", "interface_id"}

            # current_devices is a computed counter managed by the app — never overwrite it
            entity_extra_auto = {"current_devices"} if entity_type == "subnets" else set()
            auto_columns = {'id', 'created_at', 'updated_at'} | entity_extra_auto

            for row_data in valid_data:
                sp = db.begin_nested()
                try:
                    clean = row_data.copy()
                    # Cast integer fields
                    for field in int_fields:
                        if field in clean and clean[field] not in (None, ""):
                            clean[field] = int(clean[field])
                        elif field in clean and clean[field] == "":
                            clean[field] = None
                    # Handle boolean fields
                    if entity_type == "interfaces" and "is_primary" in clean:
                        clean["is_primary"] = str(clean["is_primary"]).lower() in ("true", "1", "yes")
                    if entity_type == "devices" and "is_public" in clean:
                        clean["is_public"] = str(clean["is_public"]).lower() in ("true", "1", "yes")
                    # Filter out unknown columns for compatibility with old CSVs
                    valid_columns = {c.key for c in model_class.__table__.columns}
                    clean = {k: v for k, v in clean.items() if k in valid_columns}
                    # Convert empty strings to None (handles DateTime and optional FK columns)
                    clean = {k: (None if v == "" else v) for k, v in clean.items()}

                    if merge_mode:
                        existing = None
                        # Try by id first — most reliable when reimporting an export
                        raw_id = clean.get('id')
                        if raw_id is not None:
                            try:
                                existing = db.query(model_class).filter(
                                    model_class.id == int(raw_id)
                                ).first()
                            except (ValueError, TypeError):
                                pass
                        # For entities with a unique name, fall back to name lookup
                        if existing is None and entity_type in UNIQUE_NAME_ENTITIES and 'name' in clean:
                            existing = db.query(model_class).filter(
                                model_class.name == clean['name']
                            ).first()
                        if existing:
                            for key, value in clean.items():
                                if key not in auto_columns:
                                    setattr(existing, key, value)
                            sp.commit()
                            imported_count += 1
                            continue

                    # Exclude auto-managed columns so the DB uses its defaults (PK, timestamps)
                    insert_data = {k: v for k, v in clean.items() if k not in auto_columns}
                    db.add(model_class(**insert_data))
                    sp.commit()
                    imported_count += 1
                except Exception as e:
                    sp.rollback()
                    errors.append(f"Error fila {row_data.get('_row_number', '?')}: {str(e)}")
            db.commit()
        
        return ImportResponse(
            success=True,
            message=f"Importación completada. {imported_count} registros importados.",
            imported_count=imported_count,
            errors=errors if errors else None
        )
        
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error durante la importación: {str(e)}"
        )

@router.post("/export", response_model=ExportResponse)
async def export_data(
    entity_type: str = Form(...),
    format: str = Form(...),
    filters: Optional[str] = Form(None),
    current_user = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Exportar datos a CSV o JSON"""
    if entity_type not in SUPPORTED_ENTITIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de entidad no soportado: {entity_type}"
        )
    
    if format not in ["csv", "json"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Formato no soportado: {format}"
        )
    
    # Parsear filtros
    filter_dict = {}
    if filters:
        try:
            filter_dict = json.loads(filters)
        except:
            pass
    
    # Obtener datos
    entity_config = SUPPORTED_ENTITIES[entity_type]
    table_name = entity_config["table"]
    
    # Construir query
    query = f"SELECT * FROM {table_name}"
    if filter_dict:
        # Aquí iría la lógica de filtros (implementación básica)
        pass
    
    result = db.execute(text(query))
    rows = result.fetchall()
    
    # Convertir a lista de diccionarios
    columns = result.keys()
    data = [dict(zip(columns, row)) for row in rows]
    
    # Generar archivo
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"{entity_type}_export_{timestamp}.{format}"
    filepath = f"exports/{filename}"
    
    # Crear directorio si no existe
    os.makedirs("exports", exist_ok=True)
    
    if format == "csv":
        # Exportar a CSV
        with open(filepath, 'w', newline='', encoding='utf-8') as csvfile:
            if data:
                writer = csv.DictWriter(csvfile, fieldnames=data[0].keys())
                writer.writeheader()
                writer.writerows(data)
    else:
        # Exportar a JSON
        with open(filepath, 'w', encoding='utf-8') as jsonfile:
            json.dump(data, jsonfile, indent=2, ensure_ascii=False, default=str)
    
    return ExportResponse(
        success=True,
        message=f"Exportación completada. {len(data)} registros exportados.",
        download_url=f"/api/import-export/download/{filename}",
        filename=filename,
        record_count=len(data)
    )

@router.get("/download/{filename}")
async def download_file(
    filename: str,
    current_user = Depends(get_current_admin_user)
):
    """Descargar archivo exportado"""
    filepath = f"exports/{filename}"
    
    if not os.path.exists(filepath):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Archivo no encontrado"
        )
    
    return FileResponse(
        path=filepath,
        filename=filename,
        media_type='application/octet-stream'
    )