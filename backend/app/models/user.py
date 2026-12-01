from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Boolean, func
from sqlalchemy.orm import relationship
from ..core.database import Base

class User(Base):
  __tablename__ = "users"

  id = Column(Integer, primary_key=True, index=True)
  username = Column(String(50), unique=True, nullable=False)
  email = Column(String(100), unique=True, nullable=False)
  hashed_password = Column(String(255), nullable=False)
  is_active = Column(Boolean, default=True)
  is_admin = Column(Boolean, default=False)
  # Doble factor (TOTP). El secreto se guarda cifrado con la clave Fernet de
  # config.yaml; existe sin totp_enabled mientras el usuario lo esta activando.
  totp_secret = Column(Text, nullable=True)
  totp_enabled = Column(Boolean, nullable=False, default=False, server_default="0")
  # Ultimo paso de 30 s usado: impide reutilizar un codigo ya aceptado
  totp_last_step = Column(Integer, nullable=True)
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Roles relationship - uses string references to avoid circular imports
  roles = relationship("Role", secondary="user_roles", back_populates="users")
  # Location-based access control
  allowed_locations = relationship("Location", secondary="user_locations", backref="allowed_users")

  @property
  def two_factor_required(self) -> bool:
    """Algun rol del usuario exige doble factor."""
    return any(role.require_two_factor for role in self.roles)

  @property
  def two_factor_setup_pending(self) -> bool:
    """Le exigen doble factor y todavia no lo activo: solo puede configurarlo."""
    return self.two_factor_required and not self.totp_enabled

class AssetType(Base):
  __tablename__ = "asset_types"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(50), unique=True, nullable=False)
  description = Column(String(200))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

class NetworkLevel(Base):
  __tablename__ = "network_levels"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(50), unique=True, nullable=False)
  description = Column(String(200))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

class Location(Base):
  __tablename__ = "locations"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), unique=True, nullable=False)
  description = Column(String(500))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

class Sector(Base):
  __tablename__ = "sectors"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), unique=True, nullable=False)
  location_id = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"))
  description = Column(String(500))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  location = relationship("Location", backref="sectors")

class Instalacion(Base):
  __tablename__ = "instalaciones"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), nullable=False)
  locacion_id = Column(Integer, ForeignKey("sectors.id", ondelete="CASCADE"))
  description = Column(String(500))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  locacion = relationship("Sector", backref="instalaciones")

class Subnet(Base):
  __tablename__ = "subnets"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), nullable=False)
  location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"))
  network_level_id = Column(Integer, ForeignKey("network_levels.id", ondelete="SET NULL"))
  subnet = Column(String(45), nullable=False)
  default_gateway = Column(String(45))
  netmask = Column(String(45))
  max_devices = Column(Integer, nullable=False)
  current_devices = Column(Integer, default=0)
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  location_rel = relationship("Location", backref="subnets_rel")
  network_level_rel = relationship("NetworkLevel", backref="subnets_rel")

class Device(Base):
  __tablename__ = "devices"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), nullable=False)
  hostname = Column(String(100))
  # Relaciones normalizadas
  location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"))
  sector_id = Column(Integer, ForeignKey("sectors.id", ondelete="SET NULL"))
  instalacion_id = Column(Integer, ForeignKey("instalaciones.id", ondelete="SET NULL"))
  detail = Column(Text)

  # Campos para control de acceso a nivel de ubicación
  is_public = Column(Boolean, default=True)  # Visible para todos
  access_level = Column(String(20), default='basic')  # basic, restricted, confidential
  model = Column(String(100))
  brand = Column(String(100))
  asset_type = Column(Integer, ForeignKey("asset_types.id", ondelete="SET NULL"))
  monitoring_enabled = Column(Boolean, default=True, nullable=False, server_default="1")
  created_by = Column(Integer, ForeignKey("users.id"))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  location_rel = relationship("Location", backref="devices")
  sector_rel = relationship("Sector", backref="devices")
  instalacion_rel = relationship("Instalacion", backref="devices")
  asset_type_rel = relationship("AssetType", backref="devices")
  creator = relationship("User", backref="created_devices")
  interfaces = relationship("DeviceInterface", back_populates="device", cascade="all, delete-orphan")


class DeviceInterface(Base):
  __tablename__ = "device_interfaces"

  id = Column(Integer, primary_key=True, index=True)
  device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
  name = Column(String(100), nullable=False)  # eth0, NIC1, Port 1, ens192...
  ip_address = Column(String(45), index=True)
  mac_address = Column(String(17), index=True)
  subnet_id = Column(Integer, ForeignKey("subnets.id", ondelete="SET NULL"))
  is_primary = Column(Boolean, default=False)
  description = Column(Text)
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  device = relationship("Device", back_populates="interfaces")
  subnet_rel = relationship("Subnet", backref="device_interfaces")

class Credential(Base):
  __tablename__ = "credentials"

  id = Column(Integer, primary_key=True, index=True)
  device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
  username = Column(Text, nullable=False)
  password = Column(Text, nullable=False)
  description = Column(String(200))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

class Switch(Base):
  __tablename__ = "switches"

  id = Column(Integer, primary_key=True, index=True)
  name = Column(String(100), nullable=False)
  ip_address = Column(String(45), index=True)
  model = Column(String(100))
  location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"))
  description = Column(String(500))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  location_rel = relationship("Location", backref="switches")
  ports = relationship("SwitchPort", back_populates="switch_rel", cascade="all, delete-orphan")

class Vlan(Base):
  __tablename__ = "vlans"

  id = Column(Integer, primary_key=True, index=True)
  vlan_number = Column(Integer, nullable=False)
  name = Column(String(100), nullable=False)
  subnet_id = Column(Integer, ForeignKey("subnets.id", ondelete="SET NULL"))
  description = Column(String(500))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  subnet_rel = relationship("Subnet", backref="vlans")

class SwitchPort(Base):
  __tablename__ = "switch_ports"

  id = Column(Integer, primary_key=True, index=True)
  switch_id = Column(Integer, ForeignKey("switches.id", ondelete="CASCADE"), nullable=False)
  port_number = Column(String(50), nullable=False)
  vlan_id = Column(Integer, ForeignKey("vlans.id", ondelete="SET NULL"))
  interface_id = Column(Integer, ForeignKey("device_interfaces.id", ondelete="SET NULL"))
  description = Column(String(500))
  created_at = Column(DateTime, server_default=func.now())
  updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

  # Relationships
  switch_rel = relationship("Switch", back_populates="ports")
  vlan_rel = relationship("Vlan", backref="switch_ports")
  interface_rel = relationship("DeviceInterface", backref="switch_ports")