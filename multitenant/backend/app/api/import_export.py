from fastapi import APIRouter, Depends, HTTPException, Request, status, UploadFile, File, Form
from fastapi.responses import FileResponse, Response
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

router = APIRouter()

# Entidades soportadas para import/export
SUPPORTED_ENTITIES = {
    "devices": {
        "model": "Device",
        "required_fields": ["name"],
        "optional_fields": ["hostname", "location_id", "sector_id", "instalacion_id", "detail", "model", "brand", "part_number", "asset_type", "is_public", "access_level", "monitoring_enabled"],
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
    "devices_report": {
        # Entidad especial: une Device + DeviceInterface y resuelve nombres
        # en lugar de IDs. Su import/export no sigue el mapeo generico de
        # columnas (ver build_devices_report / apply_devices_report_rows).
        "model": None,
        "required_fields": ["device_name"],
        "optional_fields": [
            "hostname", "ubicacion", "locacion", "instalacion", "tipo_activo",
            "modelo", "marca", "numero_parte", "detalle", "monitoreo_habilitado", "interfaz",
            "ip_address", "mac_address", "subred", "es_primaria", "descripcion_interfaz",
        ],
        "table": None,
    },
    "credentials": {
        # Entidad especial: mismas columnas que el export de credenciales
        # (export_credentials), asi se puede reimportar ese archivo. El
        # dispositivo se identifica por nombre (y por IP si el nombre se
        # repite); la contrasena se guarda cifrada. Solo importacion: el
        # export generico escribiria contrasenas en claro en exports/.
        "model": None,
        "required_fields": ["Dispositivo", "Usuario", "Contrasena"],
        "optional_fields": ["IP", "Descripcion"],
        "table": None,
    },
}

DEVICES_REPORT_COLUMNS = [
    "device_name", "hostname", "ubicacion", "locacion", "instalacion",
    "tipo_activo", "modelo", "marca", "numero_parte", "detalle", "monitoreo_habilitado",
    "interfaz", "ip_address", "mac_address", "subred", "es_primaria", "descripcion_interfaz",
]

def normalize_devices_report_row(row: dict) -> dict:
    """Acepta 'name' como sinonimo de 'device_name': si alguien reimporta el
    export crudo de 'devices' (que usa el nombre de columna real 'name')
    con el tipo de entidad devices_report, lo seguimos reconociendo."""
    if not (row.get("device_name") or "").strip() and (row.get("name") or "").strip():
        row["device_name"] = row["name"]
    return row

# Nombres alternativos de columna para credenciales (CSV hechos a mano)
CREDENTIAL_COLUMN_ALIASES = {
    "Dispositivo": ("dispositivo", "device", "device_name", "name"),
    "Usuario": ("usuario", "username", "user"),
    "Contrasena": ("contrasena", "contraseña", "password"),
    "Descripcion": ("descripcion", "descripción", "description"),
    "IP": ("ip", "ip_address"),
}

# Lo que escribe el export cuando una contrasena no se pudo descifrar
UNDECRYPTABLE_PASSWORD = "<no se pudo descifrar>"


def normalize_credentials_row(row: dict) -> dict:
    """Lleva las columnas a los nombres del export, sin importar mayusculas
    ni el idioma del encabezado."""
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for canonical, aliases in CREDENTIAL_COLUMN_ALIASES.items():
        if str(row.get(canonical) or "").strip():
            continue
        for alias in aliases:
            value = lowered.get(alias)
            if value is not None and str(value).strip():
                row[canonical] = value
                break
    return row


def mask_credential_row(row: dict) -> dict:
    """Copia de la fila sin la contrasena, para la previsualizacion."""
    masked = {k: v for k, v in row.items() if k.lower() not in ("password", "contraseña", "contrasena")}
    if row.get("Contrasena"):
        masked["Contrasena"] = "********"
    return masked


def find_credential_device(db: Session, row: dict):
    """Dispositivo de una fila de credenciales: (device, None) o (None, error).
    Si hay varios con el mismo nombre, desempata por la IP de la fila."""
    from ..models.user import Device, DeviceInterface

    name = str(row.get("Dispositivo") or "").strip()
    devices = db.query(Device).filter(Device.name == name).all()
    if not devices:
        return None, f"El dispositivo '{name}' no existe"
    if len(devices) == 1:
        return devices[0], None

    ips = [ip.strip() for ip in str(row.get("IP") or "").split("|") if ip.strip()]
    if ips:
        matches = (
            db.query(Device).join(DeviceInterface)
            .filter(Device.name == name, DeviceInterface.ip_address.in_(ips))
            .distinct().all()
        )
        if len(matches) == 1:
            return matches[0], None
    return None, f"Hay {len(devices)} dispositivos llamados '{name}': indicar su IP en la columna IP"


def apply_credential_rows(valid_data: list, db: Session) -> tuple:
    """Crea o actualiza (por dispositivo + usuario) cada credencial validada.
    Devuelve (creadas, actualizadas, errores)."""
    from ..models.user import Credential
    from ..core.tenancy import encrypt_for_tenant

    created = updated = 0
    errors = []
    for row in valid_data:
        sp = db.begin_nested()
        try:
            device, error = find_credential_device(db, row)
            if error:
                raise ValueError(error)
            username = str(row["Usuario"]).strip()
            description = str(row.get("Descripcion") or "").strip() or None
            credential = db.query(Credential).filter(
                Credential.device_id == device.id, Credential.username == username
            ).first()
            is_new = credential is None
            if is_new:
                credential = Credential(device_id=device.id, username=username)
                db.add(credential)
            credential.password = encrypt_for_tenant(db, str(row["Contrasena"]))
            if description is not None:
                credential.description = description
            sp.commit()
            if is_new:
                created += 1
            else:
                updated += 1
        except Exception as e:
            sp.rollback()
            errors.append(f"Error fila {row.get('_row_number', '?')}: {e}")
    db.commit()
    return created, updated, errors


def import_user_row(row: dict, merge_mode: bool, db: Session, current_user) -> None:
    """Crea o actualiza un usuario del tenant. Solo estos campos: copiar
    cualquier columna del archivo permitiria hacerse admin de plataforma."""
    from ..core.provisioning import create_user, identity_conflict, is_shared_account
    from ..core.security import get_password_hash
    from ..models.tenant import TenantMembership
    from ..models.user import User

    username = str(row.get("username") or "").strip()
    email = str(row.get("email") or "").strip()
    password = row.get("password") or None
    flags = coerce_boolean_columns(
        TenantMembership,
        {k: row[k] for k in ("is_admin", "is_active") if str(row.get(k) or "").strip()},
    )

    existing = db.query(User).filter(User.username == username).first() if merge_mode else None
    if existing is None:
        if not password:
            raise ValueError("Se requiere password para crear un usuario nuevo")
        if identity_conflict(db, username=username, email=email):
            raise ValueError("El usuario o el email ya están en uso")
        create_user(db, username, email, get_password_hash(password), **flags)
        return

    if password or email != existing.email:
        if existing.id != current_user.id and is_shared_account(db, existing):
            raise ValueError("La cuenta también pertenece a otra empresa: solo su dueño puede cambiarla")
        if identity_conflict(db, email=email, exclude_id=existing.id):
            raise ValueError("El email ya está en uso")
        existing.email = email
        if password:
            existing.hashed_password = get_password_hash(password)
    if flags:
        db.query(TenantMembership).filter(TenantMembership.user_id == existing.id).update(flags)


def build_users_export(db: Session) -> list:
    """Usuarios del tenant, sin hashes de contrasena ni secretos: la cuenta
    puede pertenecer tambien a otra empresa."""
    from ..models.user import User

    return [
        {
            "id": user.id, "username": user.username, "email": user.email,
            "is_active": user.is_active, "is_admin": user.is_admin,
            "created_at": user.created_at,
        }
        for user in db.query(User).order_by(User.id)
    ]


def exports_dir(db: Session) -> str:
    """Carpeta de exportaciones del tenant: nunca se comparte entre clientes."""
    return os.path.realpath(os.path.join("exports", str(db.info["tenant_id"])))


def build_devices_report(db: Session) -> list:
    """Reporte legible de dispositivos: una fila por interfaz de red, con
    los nombres de ubicacion/locacion/instalacion/subred/tipo de activo en
    lugar de sus IDs. Un dispositivo sin interfaces genera una sola fila
    con los campos de interfaz vacios."""
    from sqlalchemy.orm import joinedload
    from ..models.user import Device, DeviceInterface

    devices = db.query(Device).options(
        joinedload(Device.location_rel),
        joinedload(Device.sector_rel),
        joinedload(Device.instalacion_rel),
        joinedload(Device.asset_type_rel),
        joinedload(Device.interfaces).joinedload(DeviceInterface.subnet_rel),
    ).order_by(Device.name).all()

    rows = []
    for device in devices:
        base = {
            "device_name": device.name,
            "hostname": device.hostname or "",
            "ubicacion": device.location_rel.name if device.location_rel else "",
            "locacion": device.sector_rel.name if device.sector_rel else "",
            "instalacion": device.instalacion_rel.name if device.instalacion_rel else "",
            "tipo_activo": device.asset_type_rel.name if device.asset_type_rel else "",
            "modelo": device.model or "",
            "marca": device.brand or "",
            "numero_parte": device.part_number or "",
            "detalle": device.detail or "",
            "monitoreo_habilitado": "Si" if device.monitoring_enabled else "No",
        }
        interfaces = sorted(device.interfaces, key=lambda i: (not i.is_primary, i.name or ""))
        if not interfaces:
            rows.append({
                **base, "interfaz": "", "ip_address": "", "mac_address": "",
                "subred": "", "es_primaria": "", "descripcion_interfaz": "",
            })
        else:
            for iface in interfaces:
                rows.append({
                    **base,
                    "interfaz": iface.name,
                    "ip_address": iface.ip_address or "",
                    "mac_address": iface.mac_address or "",
                    "subred": iface.subnet_rel.name if iface.subnet_rel else "",
                    "es_primaria": "Si" if iface.is_primary else "No",
                    "descripcion_interfaz": iface.description or "",
                })
    return rows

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
            # El export de usuarios no trae contrasenas: solo hace falta para crear
            if field == "password" and entity_type == "users":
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
        elif not str(data.get("password") or "").strip():
            return ImportPreviewItem(
                row_number=data.get("_row_number", 0),
                data=data,
                status="error",
                message="Se requiere password para crear un usuario nuevo"
            )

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

    elif entity_type == "devices_report":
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

        for label, field in [
            ("Ubicación", "ubicacion"), ("Locación", "locacion"), ("Instalación", "instalacion"),
            ("Tipo de activo", "tipo_activo"), ("Subred", "subred"),
        ]:
            value = data.get(field, "")
            if not value:
                continue
            finder = {
                "ubicacion": find_location_id_by_name,
                "locacion": find_sector_id_by_name,
                "instalacion": find_instalacion_id_by_name,
                "tipo_activo": find_asset_type_id_by_name,
                "subred": find_subnet_id_by_name,
            }[field]
            if finder(db, value) is None:
                warnings.append(f"{label} '{value}' no existe, se importará sin asignar")

    elif entity_type == "credentials":
        from ..models.user import Credential

        def error(message: str) -> ImportPreviewItem:
            return ImportPreviewItem(
                row_number=data.get("_row_number", 0), data=data,
                status="error", message=message,
            )

        if str(data.get("Contrasena")).strip() == UNDECRYPTABLE_PASSWORD:
            return error("La contraseña no se pudo descifrar al exportar: cargarla a mano")
        device, problem = find_credential_device(db, data)
        if problem:
            return error(problem)
        exists = db.query(Credential).filter(
            Credential.device_id == device.id,
            Credential.username == str(data.get("Usuario")).strip(),
        ).first()
        if exists:
            warnings.append("Ya existe: se reemplazará la contraseña")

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

def find_location_id_by_name(db: Session, name: str):
    if not name or not name.strip():
        return None
    from ..models.user import Location
    loc = db.query(Location).filter(Location.name == name.strip()).first()
    return loc.id if loc else None

def find_sector_id_by_name(db: Session, name: str):
    if not name or not name.strip():
        return None
    from ..models.user import Sector
    sector = db.query(Sector).filter(Sector.name == name.strip()).first()
    return sector.id if sector else None

def find_instalacion_id_by_name(db: Session, name: str):
    if not name or not name.strip():
        return None
    from ..models.user import Instalacion
    inst = db.query(Instalacion).filter(Instalacion.name == name.strip()).first()
    return inst.id if inst else None

def find_asset_type_id_by_name(db: Session, name: str):
    if not name or not name.strip():
        return None
    from ..models.user import AssetType
    at = db.query(AssetType).filter(AssetType.name == name.strip()).first()
    return at.id if at else None

def find_subnet_id_by_name(db: Session, name: str):
    if not name or not name.strip():
        return None
    from ..models.user import Subnet
    subnet = db.query(Subnet).filter(Subnet.name == name.strip()).first()
    return subnet.id if subnet else None

def apply_devices_report_rows(valid_data: list, db: Session, current_user) -> tuple:
    """Agrupa las filas validadas por device_name (una fila = una interfaz)
    y crea/actualiza el Device y cada DeviceInterface correspondiente.
    Devuelve (cantidad_de_equipos_procesados, lista_de_errores)."""
    from collections import OrderedDict
    from ..models.user import Device, DeviceInterface

    groups = OrderedDict()
    for row in valid_data:
        name = (row.get("device_name") or "").strip()
        if not name:
            continue
        groups.setdefault(name, []).append(row)

    imported_count = 0
    errors = []
    for device_name, rows in groups.items():
        sp = db.begin_nested()
        try:
            first = rows[0]
            device = db.query(Device).filter(Device.name == device_name).first()
            if device is None:
                device = Device(name=device_name, created_by=current_user.id)
                db.add(device)

            device.hostname = (first.get("hostname") or "").strip() or None
            device.location_id = find_location_id_by_name(db, first.get("ubicacion", ""))
            device.sector_id = find_sector_id_by_name(db, first.get("locacion", ""))
            device.instalacion_id = find_instalacion_id_by_name(db, first.get("instalacion", ""))
            device.asset_type = find_asset_type_id_by_name(db, first.get("tipo_activo", ""))
            device.model = (first.get("modelo") or "").strip() or None
            device.brand = (first.get("marca") or "").strip() or None
            if "numero_parte" in first:  # los archivos viejos no traen la columna
                device.part_number = (first.get("numero_parte") or "").strip() or None
            if (first.get("detalle") or "").strip():
                device.detail = first.get("detalle").strip()

            monitoring_value = (first.get("monitoreo_habilitado") or "").strip().lower()
            if monitoring_value:
                device.monitoring_enabled = monitoring_value in ("si", "sí", "true", "1", "yes")
            elif device.monitoring_enabled is None:
                # equipo nuevo y la columna vino vacia/ausente (export viejo): default encendido
                device.monitoring_enabled = True
            db.flush()

            for row in rows:
                iface_name = (row.get("interfaz") or "").strip()
                ip_address = (row.get("ip_address") or "").strip() or None
                mac_address = (row.get("mac_address") or "").strip() or None
                description = (row.get("descripcion_interfaz") or "").strip() or None
                is_primary = (row.get("es_primaria") or "").strip().lower() in ("si", "sí", "true", "1", "yes")
                subnet_id = find_subnet_id_by_name(db, row.get("subred", ""))

                if not iface_name and not ip_address:
                    continue  # fila de equipo sin datos de interfaz: nada que crear

                iface = None
                if iface_name:
                    iface = db.query(DeviceInterface).filter(
                        DeviceInterface.device_id == device.id,
                        DeviceInterface.name == iface_name,
                    ).first()
                if iface is None and ip_address:
                    iface = db.query(DeviceInterface).filter(
                        DeviceInterface.device_id == device.id,
                        DeviceInterface.ip_address == ip_address,
                    ).first()
                if iface is None:
                    iface = DeviceInterface(device_id=device.id, name=iface_name or "eth0")
                    db.add(iface)
                elif iface_name:
                    iface.name = iface_name

                iface.ip_address = ip_address
                iface.mac_address = mac_address
                iface.subnet_id = subnet_id
                iface.is_primary = is_primary
                if description:
                    iface.description = description

            sp.commit()
            imported_count += 1
        except Exception as e:
            sp.rollback()
            errors.append(f"Error en equipo '{device_name}': {str(e)}")

    db.commit()
    return imported_count, errors

# Separador de todos los CSV que exporta la app. ';' porque Excel con
# configuracion regional en espanol usa la coma como separador decimal y abre
# los CSV con ',' en una sola columna.
CSV_DELIMITER = ";"

def detect_csv_delimiter(file_content: str) -> str:
    """';' (exports actuales) o ',' (exports anteriores y CSV hechos a mano),
    segun cual aparezca mas en la fila de encabezados. Los nombres de columna
    no contienen ninguno de los dos, asi que el conteo es confiable."""
    header = file_content.split("\n", 1)[0]
    return ";" if header.count(";") > header.count(",") else ","

TRUE_VALUES = {"true", "1", "yes", "si", "sí", "t", "y"}
FALSE_VALUES = {"false", "0", "no", "f", "n"}

def coerce_boolean_columns(model_class, data: dict) -> dict:
    """Convierte a bool los valores de texto de columnas Boolean del modelo.
    Un CSV trae 'True', '1', 'Si', etc. y SQLAlchemy rechaza strings en
    columnas Boolean ("Not a boolean value"), por lo que reimportar un
    export fallaba en todas las filas."""
    from sqlalchemy import Boolean
    result = dict(data)
    for column in model_class.__table__.columns:
        value = result.get(column.key)
        if not isinstance(column.type, Boolean) or not isinstance(value, str):
            continue
        normalized = value.strip().lower()
        if normalized in TRUE_VALUES:
            result[column.key] = True
        elif normalized in FALSE_VALUES:
            result[column.key] = False
        else:
            raise ValueError(f"Valor booleano invalido en '{column.key}': {value}")
    return result

def parse_csv_file(file_content: str) -> List[dict]:
    """Parsear archivo CSV a lista de diccionarios"""
    reader = csv.DictReader(
        io.StringIO(file_content), delimiter=detect_csv_delimiter(file_content)
    )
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
    file_content = content.decode('utf-8-sig')  # tolera el BOM de los exports
    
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
        if entity_type == "devices_report":
            row = normalize_devices_report_row(row)
        elif entity_type == "credentials":
            row = normalize_credentials_row(row)
        item = validate_entity_data(entity_type, row, db)
        if entity_type == "credentials":
            item.data = mask_credential_row(item.data)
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
    file_content = content.decode('utf-8-sig')  # tolera el BOM de los exports
    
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
        if entity_type == "devices_report":
            row = normalize_devices_report_row(row)
        elif entity_type == "credentials":
            row = normalize_credentials_row(row)
        item = validate_entity_data(entity_type, row, db)
        preview_items.append(item)
        
        if item.status in ["valid", "warning"]:
            # Limpiar datos para inserción
            clean_data = {k: v for k, v in row.items() if not k.startswith("_")}
            # Se conserva solo para los mensajes de error ("Error fila N");
            # el filtrado por columnas del modelo lo descarta antes de insertar.
            clean_data["_row_number"] = row["_row_number"]
            valid_data.append(clean_data)
        if entity_type == "credentials":
            # La respuesta nunca devuelve contrasenas
            item.data = mask_credential_row(item.data)
    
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

    if entity_type == "credentials":
        from ..models.audit_log import AuditLog

        created, updated, errors = apply_credential_rows(valid_data, db)
        db.add(AuditLog(
            user_id=current_user.id,
            username=current_user.username,
            action="IMPORT",
            resource_type="credential",
            resource_name="credenciales (archivo)",
            details={"created": created, "updated": updated, "errors": len(errors)},
            http_method="POST",
            endpoint="/api/import-export/import",
            status_code=200,
        ))
        db.commit()
        return ImportResponse(
            success=True,
            message=f"Importación completada. {created} credenciales nuevas, {updated} actualizadas.",
            imported_count=created + updated,
            errors=errors if errors else None
        )

    if entity_type == "devices_report":
        imported_count, errors = apply_devices_report_rows(valid_data, db, current_user)
        return ImportResponse(
            success=True,
            message=f"Importación completada. {imported_count} equipos procesados.",
            imported_count=imported_count,
            errors=errors if errors else None
        )

    try:
        from ..models.user import (
            Device, Subnet, Location, Sector, Instalacion,
            DeviceInterface, Switch, Vlan, AssetType, NetworkLevel, SwitchPort
        )

        MODEL_MAP = {
            "devices": Device,
            "subnets": Subnet,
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

        model_class = MODEL_MAP.get(entity_type)  # None: usuarios, van aparte

        # Entities where name has a UNIQUE constraint — safe to upsert by name
        UNIQUE_NAME_ENTITIES = {"locations", "sectors", "asset_types", "network_levels"}

        if entity_type == "users":
            for row_data in valid_data:
                # Una transaccion por fila: crear un usuario cambia el
                # contexto de tenant y un error deshace todo lo pendiente
                try:
                    import_user_row(row_data, merge_mode, db, current_user)
                    db.commit()
                    imported_count += 1
                except Exception as e:
                    db.rollback()
                    errors.append(f"Error fila {row_data.get('_row_number', '?')}: {str(e)}")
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
                int_fields = {"location_id", "sector_id", "instalacion_id", "asset_type"}
            elif entity_type == "switch_ports":
                int_fields = {"switch_id", "vlan_id", "interface_id"}

            # current_devices is a computed counter managed by the app — never overwrite it
            entity_extra_auto = {"current_devices"} if entity_type == "subnets" else set()
            auto_columns = {'id', 'tenant_id', 'created_by', 'created_at', 'updated_at'} | entity_extra_auto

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
                    # Filter out unknown columns for compatibility with old CSVs
                    valid_columns = {c.key for c in model_class.__table__.columns}
                    clean = {k: v for k, v in clean.items() if k in valid_columns}
                    # Convert empty strings to None (handles DateTime and optional FK columns)
                    clean = {k: (None if v == "" else v) for k, v in clean.items()}
                    clean = coerce_boolean_columns(model_class, clean)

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

    if entity_type == "credentials":
        # No se escriben contrasenas en claro en exports/: hay un endpoint
        # aparte que genera el CSV en memoria
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Las credenciales se exportan con /api/import-export/export/credentials"
        )

    # Obtener datos
    if entity_type == "devices_report":
        data = build_devices_report(db)
    elif entity_type == "users":
        data = build_users_export(db)
    else:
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
        data = [
            {k: v for k, v in zip(columns, row) if k != "tenant_id"} for row in rows
        ]

    # Generar archivo
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"{entity_type}_export_{timestamp}.{format}"
    directory = exports_dir(db)
    filepath = os.path.join(directory, filename)

    # Crear directorio si no existe
    os.makedirs(directory, exist_ok=True)

    if format == "csv":
        # Exportar a CSV
        # utf-8-sig: BOM para que Excel detecte UTF-8 (acentos, ñ)
        with open(filepath, 'w', newline='', encoding='utf-8-sig') as csvfile:
            if entity_type == "devices_report":
                writer = csv.DictWriter(
                    csvfile, fieldnames=DEVICES_REPORT_COLUMNS, delimiter=CSV_DELIMITER
                )
                writer.writeheader()
                writer.writerows(data)
            elif data:
                writer = csv.DictWriter(
                    csvfile, fieldnames=data[0].keys(), delimiter=CSV_DELIMITER
                )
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

CREDENTIALS_EXPORT_COLUMNS = [
    "Dispositivo", "Hostname", "Ubicacion", "IP", "Subred", "Interfaz",
    "Usuario", "Contrasena", "Descripcion", "Creada", "Actualizada",
]

def build_credentials_report(db: Session) -> list:
    """Una fila por credencial, con el dispositivo, su IP y subred (la
    interfaz primaria primero; si hay varias, separadas por ' | ') y la
    contrasena descifrada."""
    from sqlalchemy.orm import joinedload
    from ..models.user import Credential, Device, DeviceInterface
    from ..core.tenancy import decrypt_for_tenant

    rows_db = (
        db.query(Credential, Device)
        .join(Device, Credential.device_id == Device.id)
        .options(
            joinedload(Device.location_rel),
            joinedload(Device.interfaces).joinedload(DeviceInterface.subnet_rel),
        )
        .order_by(Device.name, Credential.username)
        .all()
    )

    def fmt_date(value) -> str:
        return value.strftime("%Y-%m-%d %H:%M") if value else ""

    rows = []
    for cred, device in rows_db:
        interfaces = sorted(
            device.interfaces, key=lambda i: (not i.is_primary, i.name or "")
        )
        with_ip = [i for i in interfaces if i.ip_address]
        try:
            password = decrypt_for_tenant(db, cred.password)
        except Exception:
            password = "<no se pudo descifrar>"
        rows.append({
            "Dispositivo": device.name,
            "Hostname": device.hostname or "",
            "Ubicacion": device.location_rel.name if device.location_rel else "",
            "IP": " | ".join(i.ip_address for i in with_ip),
            "Subred": " | ".join(
                f"{i.subnet_rel.name} ({i.subnet_rel.subnet})" if i.subnet_rel else "-"
                for i in with_ip
            ),
            "Interfaz": " | ".join(i.name for i in with_ip),
            "Usuario": cred.username,
            "Contrasena": password,
            "Descripcion": cred.description or "",
            "Creada": fmt_date(cred.created_at),
            "Actualizada": fmt_date(cred.updated_at),
        })
    return rows

@router.get("/export/credentials")
async def export_credentials(
    request: Request,
    current_user = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Exporta todas las credenciales (con contrasena descifrada) a CSV.

    Se genera en memoria y se envia directo: a diferencia del resto de los
    exports, no se escribe en exports/ para no dejar contrasenas en claro en
    disco. Solo admins, y queda registrado en auditoria."""
    from ..models.audit_log import AuditLog

    data = build_credentials_report(db)

    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=CREDENTIALS_EXPORT_COLUMNS, delimiter=CSV_DELIMITER
    )
    writer.writeheader()
    writer.writerows(data)
    # BOM UTF-8 para que Excel muestre bien acentos y caracteres especiales
    content = "\ufeff" + buffer.getvalue()

    db.add(AuditLog(
        user_id=current_user.id,
        username=current_user.username,
        action="EXPORT",
        resource_type="credential",
        resource_name="credenciales (CSV)",
        details={"record_count": len(data)},
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        http_method="GET",
        endpoint=str(request.url.path),
        status_code=200,
    ))
    db.commit()

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"credenciales_{timestamp}.csv"
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Record-Count": str(len(data)),
        },
    )

@router.get("/download/{filename}")
async def download_file(
    filename: str,
    current_user = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Descargar archivo exportado"""
    # Solo un nombre de archivo simple: sin esto, en Windows '..\config.yaml'
    # (el path param acepta '\') leia archivos fuera de exports/.
    directory = exports_dir(db)
    filepath = os.path.realpath(os.path.join(directory, filename))
    if (
        os.path.basename(filename) != filename
        or "\\" in filename
        or os.path.dirname(filepath) != directory
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nombre de archivo invalido"
        )

    if not os.path.isfile(filepath):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Archivo no encontrado"
        )
    
    return FileResponse(
        path=filepath,
        filename=filename,
        media_type='application/octet-stream'
    )