from pydantic_settings import BaseSettings
from sqlalchemy import URL
import os
import yaml
from pathlib import Path
from typing import List

class DatabaseSettings(BaseSettings):
  """Solo PostgreSQL 15 o superior: el aislamiento usa Row Level Security."""
  host: str
  port: int = 5432
  user: str
  password: str
  name: str

  @property
  def url(self) -> URL:
    # psycopg2 explicito: el dialecto "postgresql" a secas pide psycopg (v3)
    return URL.create(
      "postgresql+psycopg2", username=self.user, password=self.password,
      host=self.host, port=self.port, database=self.name,
    )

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

class WebhookSettings(BaseSettings):
  # Con varios clientes tiene que quedar en False: si no, cualquiera podria
  # usar los webhooks para alcanzar la red interna del servidor.
  allow_private_networks: bool = False

class CollectorSettings(BaseSettings):
  # Certificado (PEM) que ven los colectores. Vacio: server.ssl_certfile. Solo
  # hace falta si un proxy termina el TLS con otro certificado.
  certificate: str = ""
  # El servidor mide las ubicaciones sin colector. False si no tiene acceso a
  # las redes de los clientes (servidor en internet).
  server_ping: bool = True

class Settings(BaseSettings):
  database: DatabaseSettings
  security: SecuritySettings
  server: ServerSettings
  rate_limit: RateLimitSettings
  webhooks: WebhookSettings = WebhookSettings()
  collectors: CollectorSettings = CollectorSettings()

CONFIG_ENV_VAR = "IPCONTROL_CONFIG"

def get_config_path() -> Path:
  """config.yaml de backend/, salvo que IPCONTROL_CONFIG apunte a otro. Una ruta relativa se toma desde backend/."""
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
