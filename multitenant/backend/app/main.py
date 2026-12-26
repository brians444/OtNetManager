from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
import time
import logging
import asyncio

from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler

from .core.config import settings
from .core.database import engine, get_db
from .core.scheduler import start_scheduler, shutdown_scheduler
from .core.websocket import set_main_loop
from .core.rate_limit import limiter
from .core.security import is_weak_encryption_key
from .core.tenancy import ensure_role_is_isolated
# Import models first to ensure proper relationship loading
from . import models  # noqa: F401
from .api import auth, platform, devices, asset_types, network_levels, subnets, import_export, locations, audit, network_scan, roles, switches, vlans, dashboard, search, monitoring, alerts, device_notes, device_history, ws, collectors, collector_ws, webhooks, instalacion_templates
from .middleware.audit import AuditMiddleware

logger = logging.getLogger(__name__)

PLACEHOLDER_SECRETS = {
  "jwt.secret_key": "your-secret-key-change-this-in-production",
}

def warn_if_placeholder_secrets() -> None:
  """Alerta fuerte (no bloquea el arranque) si los secretos siguen siendo
  los placeholders de fabrica — no deberian usarse en produccion."""
  if settings.security.jwt.secret_key == PLACEHOLDER_SECRETS["jwt.secret_key"]:
    logger.warning(
      "!!! SEGURIDAD: security.jwt.secret_key en config.yaml sigue siendo el "
      "valor placeholder de fabrica. Generar uno nuevo antes de produccion."
    )
  if is_weak_encryption_key(settings.security.encryption.key):
    logger.warning(
      "!!! SEGURIDAD: security.encryption.key en config.yaml es un valor "
      "conocido (placeholder o la clave fija que generaba install.bat). "
      "Rotarla con: python rotate_encryption_key.py"
    )

def ignore_client_connection_resets(loop: asyncio.AbstractEventLoop, context: dict) -> None:
  """Manejador de excepciones del loop que descarta un falso error de Windows.

  En Windows, asyncio (ProactorEventLoop) registra como "Exception in
  callback _ProactorBasePipeTransport._call_connection_lost" con
  ConnectionResetError [WinError 10054] cada vez que un cliente corta la
  conexion de golpe: el navegador cerrando un WebSocket o un keep-alive,
  rechazando el certificado autofirmado, o el apagado del servidor. La
  conexion ya estaba cerrada y no se pierde nada. Todo lo demas sigue al
  manejador por defecto.
  """
  exception = context.get("exception")
  where = str(context.get("handle") or context.get("message") or "")
  if isinstance(exception, ConnectionResetError) and "_call_connection_lost" in where:
    logger.debug("Conexion cerrada por el cliente: %s", exception)
    return
  loop.default_exception_handler(context)


@asynccontextmanager
async def lifespan(app: FastAPI):
  # Startup
  warn_if_placeholder_secrets()
  ensure_role_is_isolated(engine)
  set_main_loop(asyncio.get_running_loop())
  asyncio.get_running_loop().set_exception_handler(ignore_client_connection_resets)
  try:
    logger.info("Starting scheduler...")
    start_scheduler()
    logger.info("Scheduler started successfully")
  except Exception as e:
    logger.error(f"Failed to start scheduler: {e}")
  yield
  # Shutdown
  try:
    logger.info("Shutting down scheduler...")
    shutdown_scheduler()
  except Exception as e:
    logger.error(f"Error shutting down scheduler: {e}")

app = FastAPI(
    title="OT Network Manager API",
    description="API for managing network devices and configurations",
    version="2.1.2",
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.server.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add Audit middleware
app.add_middleware(AuditMiddleware)

@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = str(process_time)
    return response

# Detras de un proxy inverso (nginx) el backend ve la IP del proxy. Con
# server.trusted_proxies, se toma la IP real de X-Forwarded-For solo si la
# conexion viene de uno de esos proxies. Se agrega al final para que sea el
# middleware mas externo: auditoria y limite de intentos ya ven la IP real.
def add_proxy_headers(target: FastAPI, trusted_proxies: list[str]) -> None:
    if trusted_proxies:
        target.add_middleware(ProxyHeadersMiddleware, trusted_hosts=trusted_proxies)

add_proxy_headers(app, settings.server.trusted_proxies)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["authentication"])
app.include_router(platform.router, prefix="/api/platform", tags=["platform"])
app.include_router(devices.router, prefix="/api/devices", tags=["devices"])
app.include_router(asset_types.router, prefix="/api/asset-types", tags=["asset-types"])
app.include_router(network_levels.router, prefix="/api/network-levels", tags=["network-levels"])
app.include_router(subnets.router, prefix="/api/subnets", tags=["subnets"])
app.include_router(import_export.router, prefix="/api/import-export", tags=["import-export"])
app.include_router(locations.router, prefix="/api/locations", tags=["locations"])
app.include_router(audit.router, prefix="/api/audit", tags=["audit"])
app.include_router(network_scan.router, prefix="/api/network", tags=["network-scan"])
app.include_router(roles.router, prefix="/api/roles", tags=["roles"])
app.include_router(switches.router, prefix="/api/switches", tags=["switches"])
app.include_router(vlans.router, prefix="/api/vlans", tags=["vlans"])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["dashboard"])
app.include_router(search.router, prefix="/api/search", tags=["search"])
app.include_router(monitoring.router, prefix="/api/monitoring", tags=["monitoring"])
app.include_router(alerts.router, prefix="/api/alerts", tags=["alerts"])
app.include_router(device_notes.router, prefix="/api", tags=["device-notes"])
app.include_router(device_history.router, prefix="/api", tags=["device-history"])
app.include_router(ws.router, tags=["websocket"])
app.include_router(collectors.router, prefix="/api/collectors", tags=["collectors"])
app.include_router(collector_ws.router, tags=["collectors"])
app.include_router(webhooks.router, prefix="/api/webhooks", tags=["webhooks"])
app.include_router(instalacion_templates.router, prefix="/api/instalacion-templates", tags=["instalacion-templates"])

@app.get("/")
def root():
    return {"message": "OT Network Manager API"}

@app.get("/health")
def health_check():
    return {"status": "healthy", "timestamp": time.time()}

@app.get("/api/health")
def api_health_check(db: Session = Depends(get_db)):
    db_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"
    return {
        "status": "healthy" if db_status == "ok" else "degraded",
        "version": app.version,
        "timestamp": time.time(),
        "db": db_status,
    }

# Las claves foraneas por tenant rechazan referencias a datos de otro cliente (o
# inexistentes): es un pedido invalido, no una falla del servidor.
@app.exception_handler(IntegrityError)
def integrity_error_handler(request: Request, exc: IntegrityError):
    logger.warning("Restriccion de la base: %s", exc.orig)
    duplicate = getattr(exc.orig, "pgcode", None) == "23505"
    return JSONResponse(
        status_code=409 if duplicate else 400,
        content={"detail": "Ya existe un registro con esos datos" if duplicate
                 else "Referencia a un registro inexistente"},
    )

# Exception handler - returns proper CORS headers
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    # Get CORS origins from settings
    origin = request.headers.get("origin", "")
    headers = {}
    if origin in settings.server.cors_origins:
        headers = {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Credentials": "true",
        }
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal server error: {str(exc)}"},
        headers=headers,
    )
