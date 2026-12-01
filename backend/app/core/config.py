from pydantic_settings import BaseSettings
import os
import yaml
from pathlib import Path
from typing import List, Optional

def build_database_url(db_type: str, host: str, port: int, user: str, password: str, name: str) -> str:
  if db_type == "postgresql":
    # Driver explicito: desde SQLAlchemy 2.1 el dialecto "postgresql://" sin
    # sufijo intenta usar psycopg (v3) por defecto, que no esta instalado
    # (el proyecto usa psycopg2-binary). Sin esto, CUALQUIER conexion a
    # Postgres falla con "No module named 'psycopg'".
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{name}"
  elif db_type == "sqlite":
    # Ruta absoluta relativa al directorio backend/ para evitar
    # que el .db se cree en el cwd de quien ejecuta uvicorn
    db_path = Path(__file__).parent.parent.parent / f"{name}.db"
    return f"sqlite:///{db_path}"
  raise ValueError(f"Unsupported database type: {db_type}")

class SecondaryDatabaseSettings(BaseSettings):
  """Base espejo opcional para la escritura dual durante una migracion
  sqlite->postgres (ver app/core/database.py y app/api/config.py)."""
  enabled: bool = False
  type: str
  host: str
  port: int
  user: str
  password: str
  name: str

  @property
  def url(self) -> str:
    return build_database_url(self.type, self.host, self.port, self.user, self.password, self.name)

class DatabaseSettings(BaseSettings):
  type: str
  host: str
  port: int
  user: str
  password: str
  name: str
  secondary: Optional[SecondaryDatabaseSettings] = None

  @property
  def url(self) -> str:
    return build_database_url(self.type, self.host, self.port, self.user, self.password, self.name)

class JWTSettings(BaseSettings):
  secret_key: str
  algorithm: str
  access_token_expire_minutes: int
  refresh_token_expire_days: int

class EncryptionSettings(BaseSettings):
  key: str

class SecuritySettings(BaseSettings):
  jwt: JWTSettings
  encryption: EncryptionSettings

class ServerSettings(BaseSettings):
  host: str
  port: int
  ssl_keyfile: str = ""
  ssl_certfile: str = ""
  cors_origins: List[str]
  # IPs de proxies inversos (ej. nginx) cuyas cabeceras X-Forwarded-For se
  # aceptan para conocer la IP real del cliente. Vacio: no se confia en ninguno.
  trusted_proxies: List[str] = []

class RateLimitSettings(BaseSettings):
  requests_per_minute: int

class Settings(BaseSettings):
  database: DatabaseSettings
  security: SecuritySettings
  server: ServerSettings
  rate_limit: RateLimitSettings

CONFIG_ENV_VAR = "IPCONTROL_CONFIG"

def get_config_path() -> Path:
  """config.yaml de backend/, salvo que IPCONTROL_CONFIG apunte a otro (p. ej.
  config.demo.yaml de seed_demo.py). Una ruta relativa se toma desde backend/."""
  backend_dir = Path(__file__).parent.parent.parent
  override = os.environ.get(CONFIG_ENV_VAR)
  if not override:
    return backend_dir / "config.yaml"
  path = Path(override)
  return path if path.is_absolute() else backend_dir / path

def load_config() -> Settings:
  config_path = get_config_path()
  with open(config_path) as f:
    config_data = yaml.safe_load(f)
  return Settings(**config_data)

settings = load_config()
