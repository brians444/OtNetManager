# Plan: Implementar Interfaces de Red por Dispositivo

## Resumen
Crear una nueva entidad `DeviceInterface` que permita a cada dispositivo tener múltiples interfaces de red, cada una con su propia IP, MAC, subred, etc.

---

## Fase 1: Base de Datos (Migración Alembic 1_5_0)

### 1.1 Crear tabla `device_interfaces`
```sql
CREATE TABLE device_interfaces (
    id INTEGER PRIMARY KEY,
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,           -- eth0, NIC1, Port 1, ens192...
    ip_address VARCHAR(45),               -- IPv4 o IPv6
    mac_address VARCHAR(17),              -- AA:BB:CC:DD:EE:FF
    subnet_id INTEGER REFERENCES subnets(id) ON DELETE SET NULL,
    netmask VARCHAR(45),
    default_gateway VARCHAR(45),
    is_primary BOOLEAN DEFAULT FALSE,     -- Interfaz principal del dispositivo
    description TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

### 1.2 Migrar datos existentes
- Por cada device con ip_address, crear un DeviceInterface con is_primary=True
- Copiar: ip_address, mac_address, subnet_id, netmask, default_gateway

### 1.3 Actualizar tabla `switch_ports`
- Cambiar `device_id` por `interface_id` (FK a device_interfaces)
- Migrar referencias existentes

### 1.4 Limpiar tabla `devices`
- Eliminar columnas: ip_address, mac_address, subnet_id, netmask, default_gateway
- Mantener: network_level (se hereda a nivel dispositivo, no interfaz)

---

## Fase 2: Backend - Modelos y Schemas

### 2.1 Nuevo modelo `DeviceInterface` (models/user.py)
```python
class DeviceInterface(Base):
    __tablename__ = "device_interfaces"

    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(100), nullable=False)
    ip_address = Column(String(45))
    mac_address = Column(String(17))
    subnet_id = Column(Integer, ForeignKey("subnets.id", ondelete="SET NULL"))
    netmask = Column(String(45))
    default_gateway = Column(String(45))
    is_primary = Column(Boolean, default=False)
    description = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    device = relationship("Device", back_populates="interfaces")
    subnet = relationship("Subnet")
```

### 2.2 Actualizar modelo `Device`
```python
class Device(Base):
    # Remover: ip_address, mac_address, subnet_id, netmask, default_gateway
    # Agregar:
    interfaces = relationship("DeviceInterface", back_populates="device", cascade="all, delete-orphan")
```

### 2.3 Actualizar modelo `SwitchPort`
```python
class SwitchPort(Base):
    # Cambiar device_id por:
    interface_id = Column(Integer, ForeignKey("device_interfaces.id", ondelete="SET NULL"))
    interface = relationship("DeviceInterface")
```

### 2.4 Schemas (schemas/schemas.py)
```python
class DeviceInterfaceBase(BaseModel):
    name: str
    ip_address: Optional[str] = None
    mac_address: Optional[str] = None
    subnet_id: Optional[int] = None
    netmask: Optional[str] = None
    default_gateway: Optional[str] = None
    is_primary: bool = False
    description: Optional[str] = None

class DeviceInterfaceCreate(DeviceInterfaceBase):
    pass

class DeviceInterfaceUpdate(BaseModel):
    name: Optional[str] = None
    ip_address: Optional[str] = None
    mac_address: Optional[str] = None
    subnet_id: Optional[int] = None
    netmask: Optional[str] = None
    default_gateway: Optional[str] = None
    is_primary: Optional[bool] = None
    description: Optional[str] = None

class DeviceInterfaceResponse(DeviceInterfaceBase):
    id: int
    device_id: int
    created_at: datetime
    subnet_name: Optional[str] = None

    class Config:
        from_attributes = True
```

### 2.5 Actualizar DeviceResponse
```python
class DeviceResponse(DeviceBase):
    # ... campos existentes ...
    interfaces: List[DeviceInterfaceResponse] = []
    # Campos computados para compatibilidad:
    primary_ip: Optional[str] = None      # IP de interfaz primaria
    primary_mac: Optional[str] = None     # MAC de interfaz primaria
```

---

## Fase 3: Backend - CRUD y API

### 3.1 CRUD para DeviceInterface (crud/crud.py)
- `create_device_interface(db, device_id, interface)`
- `get_device_interfaces(db, device_id)`
- `get_interface(db, interface_id)`
- `update_device_interface(db, interface_id, interface)`
- `delete_device_interface(db, interface_id)`
- `set_primary_interface(db, device_id, interface_id)`

### 3.2 API endpoints (api/devices.py)
```
POST   /devices/{device_id}/interfaces          - Crear interfaz
GET    /devices/{device_id}/interfaces          - Listar interfaces del dispositivo
GET    /devices/{device_id}/interfaces/{id}     - Obtener interfaz
PUT    /devices/{device_id}/interfaces/{id}     - Actualizar interfaz
DELETE /devices/{device_id}/interfaces/{id}     - Eliminar interfaz
POST   /devices/{device_id}/interfaces/{id}/set-primary - Marcar como primaria
```

### 3.3 Actualizar enrich_device()
- Incluir lista de interfaces con subnet_name resuelto
- Computar primary_ip y primary_mac desde interfaz primaria

### 3.4 Actualizar SwitchPort API
- Cambiar `device_id` por `interface_id`
- Actualizar enrich para mostrar interface_name, device_name

---

## Fase 4: Frontend - Types y Services

### 4.1 Nuevos types (types/index.ts)
```typescript
interface DeviceInterface {
  id: number;
  device_id: number;
  name: string;
  ip_address: string | null;
  mac_address: string | null;
  subnet_id: number | null;
  netmask: string | null;
  default_gateway: string | null;
  is_primary: boolean;
  description: string | null;
  created_at: string;
  subnet_name: string | null;
}

interface DeviceInterfaceCreate {
  name: string;
  ip_address?: string;
  mac_address?: string;
  subnet_id?: number;
  netmask?: string;
  default_gateway?: string;
  is_primary?: boolean;
  description?: string;
}
```

### 4.2 Actualizar Device type
```typescript
interface Device {
  // Remover: ip_address, mac_address, subnet_id, netmask, default_gateway
  // Agregar:
  interfaces: DeviceInterface[];
  primary_ip: string | null;    // Computado desde interfaz primaria
  primary_mac: string | null;
}
```

### 4.3 Services (lib/services.ts)
```typescript
// Agregar a deviceService:
getInterfaces: (deviceId: number) => api.get(`/devices/${deviceId}/interfaces`),
createInterface: (deviceId: number, data: DeviceInterfaceCreate) => api.post(...),
updateInterface: (deviceId: number, interfaceId: number, data) => api.put(...),
deleteInterface: (deviceId: number, interfaceId: number) => api.delete(...),
setPrimaryInterface: (deviceId: number, interfaceId: number) => api.post(...),
```

---

## Fase 5: Frontend - UI

### 5.1 Actualizar tabla de dispositivos (devices/page.tsx)
- Columna "IP / Máscara" muestra IP primaria (o badge "N interfaces")
- Click en badge despliega lista de interfaces

### 5.2 Formulario de dispositivo
- Remover campos IP/MAC/Subnet del form principal
- Agregar sección "Interfaces de Red" debajo
- Tabla/lista editable de interfaces
- Botón "Agregar Interfaz"
- Cada interfaz: nombre, IP, MAC, subred, gateway, máscara, checkbox primaria

### 5.3 Modal de interfaces
- Al crear dispositivo: permitir agregar al menos 1 interfaz
- Al editar: gestión completa de interfaces (CRUD)

### 5.4 Actualizar Switch Ports
- Selector cambia de "Dispositivo" a "Interfaz"
- Mostrar: "Device Name - Interface Name (IP)"

---

## Fase 6: Verificación y Tests

- [ ] Migración crea tabla y migra datos existentes
- [ ] Migración actualiza switch_ports
- [ ] API CRUD de interfaces funciona
- [ ] Dispositivos muestran interfaces correctamente
- [ ] Crear/editar dispositivo con múltiples interfaces
- [ ] Switch ports se asignan a interfaces
- [ ] IP libre considera todas las interfaces, no solo primarias

---

## Orden de Ejecución

1. **Migración Alembic** - Crear tabla, migrar datos, actualizar switch_ports
2. **Modelos Backend** - DeviceInterface, actualizar Device y SwitchPort
3. **Schemas Backend** - Nuevos schemas de interfaces
4. **CRUD Backend** - Operaciones de interfaces
5. **API Backend** - Endpoints de interfaces
6. **Types Frontend** - Nuevos tipos TypeScript
7. **Services Frontend** - Nuevas funciones de API
8. **UI Frontend** - Tabla, formularios, switch ports
9. **Verificación** - Probar flujo completo

---

## Consideraciones

- **Compatibilidad**: Durante la migración, los campos legacy del dispositivo se copian a la interfaz primaria
- **Validación**: No permitir eliminar la última interfaz si tiene IP asignada
- **Subnets**: El conteo de dispositivos (`current_devices`) debe contar interfaces, no dispositivos
- **Ping**: Se debe poder hacer ping a cualquier interfaz, no solo la primaria
- **Búsqueda**: Filtrar dispositivos por IP debe buscar en todas sus interfaces
