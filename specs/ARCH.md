# ARCH.md — Arquitectura de OT Network Manager (ipController)

Documento de referencia para que otro agente pueda **generar un proyecto con la
misma arquitectura**: stack, librerías con versiones, estructura de carpetas,
patrones de backend/frontend, despliegue offline en Windows y lecciones
aprendidas. Para el look & feel (tokens, layout, componentes UI) ver
[`style.md`](style.md); este documento no lo repite.

---

## 1. Qué es

Aplicación web full-stack para gestionar inventario de red OT/IT: dispositivos
con múltiples interfaces/IPs, subredes (IPAM), switches/VLANs/puertos,
credenciales cifradas, jerarquía Ubicación → Sector → Instalación, monitoreo por
ping con alertas, auditoría, backups, import/export CSV/JSON, webhooks y
actualizaciones en vivo por WebSocket.

Requisito clave que condiciona toda la arquitectura: **se instala en servidores
Windows sin internet** (redes industriales aisladas), a partir de un ZIP
autocontenido.

```
 Navegador ──HTTP :3000──▶ Next.js standalone (node server.js)
     │                       sirve HTML/JS + /runtime-config.js
     │
     └──HTTPS :8006 (REST + WS)──▶ FastAPI / Uvicorn
                                      ├─ SQLAlchemy ─▶ SQLite (default) | PostgreSQL
                                      ├─ APScheduler (ping, backups, limpieza)
                                      └─ httpx ─▶ webhooks salientes
```

El navegador habla **directo** con el backend (no hay proxy/BFF en Next.js):
CORS habilitado en FastAPI y la URL del backend se inyecta en runtime.

---

## 2. Stack y versiones

### Backend (`backend/requirements.txt`) — Python 3.11

| Paquete | Versión | Uso |
|---|---|---|
| fastapi | 0.162.6 | Framework HTTP + WebSocket |
| uvicorn[standard] | 0.54.0 | Servidor ASGI (con TLS nativo `--ssl-*`) |
| sqlalchemy | 2.1.8 | ORM (estilo `Column(...)` declarativo, `DeclarativeBase`) |
| alembic | 1.20.1 | Migraciones |
| psycopg2-binary | 2.9.11 | Driver PostgreSQL (**URL `postgresql+psycopg2://` explícita**) |
| pydantic / pydantic[email] | 2.14.3 | Schemas request/response |
| pydantic-settings | 2.16.3 | Modelo tipado de la config (cargada desde YAML) |
| email-validator | 2.1.1 | `EmailStr` |
| python-jose[cryptography] | 3.5.0 | JWT HS256 |
| bcrypt | 5.0.0 | Hash de passwords (directo, sin passlib) |
| cryptography | 50.0.2 | Fernet para credenciales + generación de cert TLS |
| python-multipart | 0.0.33 | Form login OAuth2 y upload de archivos |
| pyyaml | 6.0.1 | `config.yaml` |
| slowapi | 0.1.10 | Rate limiting (login 10/min) |
| apscheduler | 3.10.4 | Jobs en background (BackgroundScheduler) |
| httpx | 0.28.1 | Webhooks salientes |
| python-dotenv, python-dateutil | 1.2.4 / 2.8.2 | Utilidades |
| pytest | 8.3.4 | Tests (con `fastapi.testclient`) |

### Frontend (`frontend/package.json`) — Node 20

| Paquete | Versión | Uso |
|---|---|---|
| next | 16.4.6 | App Router, Turbopack en dev, `output: 'standalone'` |
| react / react-dom | 19.3.1 | |
| typescript | ^5 | `strict: true`, alias `@/* → src/*` |
| @tanstack/react-query | ^5.17 | Todo el fetching/cache/mutations (no hay Redux/Zustand) |
| axios | ^1.21 | Cliente HTTP con interceptors (token + refresh) |
| tailwindcss | ^3.3 | + `tailwindcss-animate`, `darkMode: ["class"]` |
| shadcn/ui (copiado) | — | `src/components/ui/*` sobre Radix UI |
| @radix-ui/react-{checkbox,dialog,popover,progress,select,slot,switch,tabs} | ver package.json | Primitivas |
| class-variance-authority, clsx, tailwind-merge | | Variantes + helper `cn()` |
| cmdk | ^1.1 | Command palette / combobox / búsqueda global |
| lucide-react | ^1.72 | Único set de iconos |
| recharts | ^3.7 | Gráficos del dashboard |
| date-fns | ^3.3 | Formato de fechas |
| react-hook-form, zod, @hookform/resolvers, @tanstack/react-table | | Declaradas pero **hoy sin uso** (formularios con `useState`, tablas con `ui/table.tsx`). Opcionales en un proyecto nuevo. |
| eslint 9 + eslint-config-next | 16.4.6 | Flat config (`eslint.config.mjs`) |

### Runtime de despliegue
- Python 3.11.9 **embeddable** (win-amd64) + pip bootstrap + wheels offline
- Node.js 20.11.1 **portable** (win-x64)
- NSSM 2.24 para servicios Windows

---

## 3. Estructura del repositorio

```
backend/
  app/
    main.py              # FastAPI app, middlewares, routers, /api/health, lifespan
    core/
      config.py          # Settings tipados (pydantic-settings) leídos de config.yaml
      database.py        # engine, SessionLocal, Base, get_db, escritura dual opcional
      security.py        # bcrypt, JWT (access/refresh), Fernet
      deps.py            # get_current_user / _active_ / _admin_, require_permission, ACL por ubicación
      rate_limit.py      # Limiter de slowapi (singleton)
      scheduler.py       # APScheduler: ping, backup, limpieza
      websocket.py       # ConnectionManager por "topics"
    api/                 # Un router por recurso (ver §4.6)
    models/              # SQLAlchemy; __init__.py importa todo en orden
    schemas/             # Pydantic (schemas.py principal + uno por feature)
    crud/crud.py         # Funciones de acceso a datos (~70 funciones)
    middleware/audit.py  # Auditoría automática de mutaciones
    utils/               # network.py (ping/IPAM), webhooks.py
  alembic/ + alembic.ini # Migraciones (env.py lee la URL de config.yaml)
  tests/                 # pytest, SQLite en memoria
  config.yaml(.example)  # Configuración única del backend
  create_admin.py, reset_2fa.py, generate_cert.py, rotate_encryption_key.py
frontend/
  src/app/<ruta>/page.tsx  # Una página por sección (App Router, todas client)
  src/components/          # Shell, guards, providers, componentes de dominio
  src/components/ui/       # shadcn/ui
  src/lib/                 # api.ts, config.ts, services.ts, hooks (websocket, theme, nav)
  src/types/index.ts       # Todos los tipos TS del dominio (espejo de los schemas)
  src/i18n/                # es.json, en.json, i18n-provider.tsx
  public/runtime-config.js # URL del backend en runtime (ver §5.3)
scripts/                 # .bat de instalación, servicios, start/stop
docs/                    # Guías offline (txt) + nginx de ejemplo
build-bundle.bat         # Arma el ZIP offline
```

---

## 4. Backend

### 4.1 Configuración
- Un único `backend/config.yaml` (no variables de entorno) cargado al importar
  `app.core.config` → objeto global `settings`. Secciones: `database`,
  `security.jwt`, `security.encryption`, `server` (host, port, ssl, `cors_origins`),
  `rate_limit`. Ver `config.yaml.example`.
- `build_database_url()` arma la URL: SQLite con **ruta absoluta relativa a
  `backend/`** (no al cwd); PostgreSQL con `postgresql+psycopg2://`.
- Al arrancar, `main.py` loguea un warning fuerte si los secretos siguen siendo
  placeholders.

### 4.2 Base de datos
- `engine` con `pool_pre_ping=True`; en SQLite `check_same_thread=False` y un
  listener que ejecuta `PRAGMA foreign_keys=ON` en cada conexión.
- `get_db()` es la dependencia estándar (`db: Session = Depends(get_db)`).
- Todos los modelos usan `id` Integer PK, `created_at`/`updated_at` con
  `server_default=func.now()` y `onupdate`.
- FKs con `ondelete` explícito (`CASCADE` para hijos, `SET NULL` para referencias).
- **Escritura dual opcional** (`database.secondary.enabled`): listeners
  `after_execute`/`commit`/`rollback` a nivel Engine replican INSERT (como upsert
  con el PK generado) / UPDATE / DELETE a una segunda base, para migrar
  SQLite↔PostgreSQL en caliente. Política "mejor esfuerzo": el error se guarda y
  se muestra en la UI. Solo copiar si el proyecto necesita migración de motor.

### 4.3 Modelo de datos

```
Location 1─* Sector 1─* Instalacion
   │            │            │
   └──────┬─────┴────────────┘
          ▼
        Device ─* DeviceInterface (name, ip, mac, subnet_id, is_primary)
          │              ▲
          ├─* Credential │ (username/password cifrados con Fernet)
          ├─* DeviceNote │
          └─ asset_type → AssetType
Subnet (cidr, gateway, location, network_level → NetworkLevel)
Switch 1─* SwitchPort ─→ Vlan (─→ Subnet), ─→ DeviceInterface
User *─* Role *─* Permission      User *─* Location (user_locations: ACL)
AuditLog, WebhookConfig, InstalacionTemplate(+Item)
Monitoreo: DeviceStatusHistory, MonitoringConfig, AlertConfig, Alert,
           BackupConfig, BackupHistory
```

`models/__init__.py` importa todos los modelos en orden para que las
`relationship("...")` por string resuelvan; `main.py` hace `from . import models`
antes de registrar routers.

### 4.4 Autenticación y autorización
- **Login**: `POST /api/auth/login` con `OAuth2PasswordRequestForm`
  (form-urlencoded), rate limit `10/minute`. Devuelve `access_token` (15 min) y
  `refresh_token` (7 días), ambos JWT HS256 con `sub=user_id`.
- **Refresh**: `POST /api/auth/refresh` (form `refresh_token`) rota ambos tokens.
- Transporte: header `Authorization: Bearer` (`HTTPBearer`); en WebSocket, query
  `?token=`.
- Dependencias en `core/deps.py`:
  - `get_current_user` → `get_current_active_user` → `get_current_admin_user`
  - `require_permission("device_update")`: RBAC por roles; **`is_admin` es bypass
    directo** (no depende de que la tabla de permisos esté sembrada).
  - `get_allowed_location_ids` + `check_location_access`: ACL por ubicación
    (`None` = sin restricción; recursos sin ubicación son visibles para todos).
- Roles/permisos por defecto en `models/permissions.py`
  (`DEFAULT_PERMISSIONS`, `DEFAULT_ROLES`: super_admin, admin, operator, viewer);
  `create_admin.py` las siembra y crea el primer admin.
- Passwords con `bcrypt` directo (`hashpw`/`checkpw`).

### 4.5 Seguridad de datos
- Credenciales de dispositivos cifradas con **Fernet** (`cryptography`); la clave
  se deriva con SHA-256 de `security.encryption.key` (passphrase de cualquier
  largo). Existe `derive_fernet_key_legacy` solo para migrar datos viejos.
- Ver credenciales requiere permiso `credential_view` y queda auditado.

### 4.6 API (routers montados en `main.py`)

| Prefijo | Router | Notas |
|---|---|---|
| `/api/auth` | auth | login, refresh, me, CRUD usuarios |
| `/api/devices` | devices | CRUD, interfaces, credenciales, bulk update/rename, ping; dispara webhooks vía `BackgroundTasks` |
| `/api/subnets`, `/api/vlans`, `/api/switches` | | IPAM, IPs libres, puertos |
| `/api/locations` | locations | ubicaciones, sectores, instalaciones |
| `/api/asset-types`, `/api/network-levels` | | catálogos |
| `/api/network` | network_scan | scan de subred (ping concurrente), quick-add |
| `/api/monitoring`, `/api/alerts` | | estado, historial, config, alertas |
| `/api/dashboard`, `/api/search` | | estadísticas, búsqueda global |
| `/api/audit` | audit | consulta/exportación de auditoría |
| `/api/import-export` | import_export | preview + import CSV/JSON, export a `backend/exports/` |
| `/api/backups`, `/api/config` | | backups, config de BD, migración SQLite↔PG, escritura dual |
| `/api/webhooks` | webhooks | CRUD + test |
| `/api/instalacion-templates` | | plantillas para crear instalaciones |
| `/api` | device_notes, device_history | rutas anidadas bajo devices |
| `/ws` | ws | WebSocket |
| `/api/health` | main | `{status, version, db}` — lo usa la pantalla de login |

Swagger en `/api/docs`, ReDoc en `/api/redoc`, OpenAPI en `/api/openapi.json`.

### 4.7 Middlewares y handlers
1. `CORSMiddleware` con `settings.server.cors_origins` (incluir http y https,
   localhost e IP del servidor, puerto 3000).
2. `AuditMiddleware` (Starlette `BaseHTTPMiddleware`): para POST/PUT/PATCH/DELETE
   sobre rutas mapeadas por regex a un `resource_type`, lee el body (redactando
   `password`/`secret`/`token`), captura el estado previo del device para
   calcular diffs por campo y, si la respuesta es 2xx, inserta un `AuditLog` con
   su propia `SessionLocal`.
3. Middleware `X-Process-Time`.
4. Handler global de `Exception` → 500 JSON **agregando headers CORS** (si no, el
   navegador reporta un error de CORS en lugar del 500 real).
5. `slowapi`: `app.state.limiter` + handler de `RateLimitExceeded`.

### 4.8 Tareas en background
- `APScheduler.BackgroundScheduler` (ThreadPool de 5, `coalesce`,
  `max_instances=1`) arrancado/parado en el `lifespan` de FastAPI:
  - `ping_devices` cada 5 min: ping por `subprocess` (`ping -n/-c`, parseo de
    latencia en Windows/Linux, también "Media" en Windows en español), guarda
    `DeviceStatusHistory`, crea/resuelve `Alert` según umbral.
  - `scheduled_backup` 02:00 (solo SQLite; copia gzip + retención).
  - `cleanup_history` 03:00.
- Ping masivo on-demand: `utils/network.py` con `ThreadPoolExecutor(20)`.
- IPAM con el módulo estándar `ipaddress`.

### 4.9 Tiempo real
- `core/websocket.py`: `ConnectionManager` con suscripción por *topics*
  (`dashboard`, `monitoring`, `alerts`, …). Endpoint `/ws?token=JWT&topics=a,b`;
  el cliente manda `"ping"` y recibe `"pong"` como keepalive.
- Los jobs (hilos) publican con `asyncio.run_coroutine_threadsafe`.
- Los mensajes son señales (`{"type": "device_status_update"}`); el frontend
  reacciona **invalidando queries** de TanStack Query, no aplicando payloads.

### 4.10 Webhooks
- `WebhookConfig` (url, events, secret, enabled). `fire_event()` corre en
  `BackgroundTasks`, hace POST JSON con `httpx` (timeout 10 s) y firma con
  HMAC-SHA256 en `X-Webhook-Secret` si hay secret.

### 4.11 Migraciones
- Alembic; `alembic/env.py` toma la URL de `settings` o de la variable
  `ALEMBIC_OVERRIDE_DATABASE_URL` (usada para crear el esquema en la base destino
  al migrar de motor). Importar todos los modelos para autogenerate.
- Escribir migraciones portables SQLite **y** PostgreSQL (batch ops para SQLite,
  booleanos con `sa.true()`/`server_default` compatibles, sin SQL crudo de un
  solo dialecto).

### 4.12 Tests
- `pytest` + `TestClient`. `conftest.py`: SQLite en memoria con `StaticPool`,
  override de `get_db`, **redirige también el `SessionLocal` del middleware de
  auditoría** (si no, escribe en la base real), `limiter.reset()` autouse,
  limpieza de archivos exportados.

### 4.13 Convenciones Python
- **Indentación de 2 espacios**, líneas ≤ 88, type hints, imports relativos dentro
  de `app` (`from ..core.database import get_db`).
- Routers delgados → lógica en `crud/crud.py` o `utils/`.

---

## 5. Frontend

### 5.1 Composición (`src/app/layout.tsx`)
```
<html>
  <head>
    <script src="/runtime-config.js" />           ← síncrono, antes que la app
    <script>tema oscuro desde localStorage</script> ← evita flash
  </head>
  <body>
    QueryProvider (staleTime 60s, sin refetchOnWindowFocus)
      I18nProvider (es/en, persistido en localStorage)
        AuthGuard (sin access_token → /login; /login es pública)
          AppShell (Navbar superior o Sidebar colapsable, elegible por el usuario)
            {page}
```
- Todas las páginas son **client components** (`"use client"`): la app es una
  SPA autenticada servida por Next; no hay SSR de datos ni Server Actions.
- `AdminGuard` envuelve páginas admin-only (consulta `/api/auth/me`); el backend
  sigue siendo la barrera real (403).

### 5.2 Capa de datos
- `lib/api.ts`: instancia axios.
  - Interceptor de request: `baseURL = getApiUrl()` (en cada request) + header
    `Bearer` desde `localStorage.access_token`.
  - Interceptor de response: ante 401 (salvo `/api/auth/login`) intenta un
    refresh una vez (`_retry`), guarda los tokens nuevos y reintenta; si falla,
    borra tokens y redirige a `/login`.
- `lib/services.ts`: objetos `xxxService` con funciones async tipadas por
  recurso (`deviceService.getDevices`, …) que devuelven `response.data`.
- `types/index.ts`: interfaces TS espejo de los schemas Pydantic.
- En páginas: `useQuery({ queryKey: ["devices", filtros], queryFn })` y
  `useMutation` + `queryClient.invalidateQueries({ queryKey: ["devices"] })`.
- `lib/use-websocket.ts`: conecta a `/ws` con el token, keepalive cada 30 s,
  reconexión a los 5 s, e invalida queries por topic.

### 5.3 URL del backend en runtime (importante)
- **Nunca** leer `process.env.NEXT_PUBLIC_API_URL` directo: usar
  `getApiUrl()` de `@/lib/config`, que prioriza
  `window.__RUNTIME_CONFIG__.apiUrl` (definido en `public/runtime-config.js`) y
  cae al valor de build.
- `next.config.js` sirve `/runtime-config.js` con `Cache-Control: no-store`.
- Motivo: los chunks de `/_next/static` se cachean `immutable` con hash
  calculado en el build; si el instalador parchea la URL dentro de ellos, los
  navegadores que visitaron una instalación previa siguen usando la URL vieja
  (síntoma: "backend no disponible", funciona en incógnito).
- El esquema del WebSocket (`ws`/`wss`) sigue al de la URL del backend, no al de
  la página (frontend http + backend https es la configuración por defecto).

### 5.4 i18n, tema y preferencias
- i18n propio y mínimo: JSON anidado por idioma, `t("login.title", {param})`,
  fallback a español y luego a la key. Sin librería externa.
- Tema claro/oscuro: clase `dark` en `<html>`, `localStorage.theme`,
  sincronizado entre componentes con un `CustomEvent("theme-change")`.
- Layout (navbar/sidebar), sidebar colapsado y columnas visibles de tablas
  también persisten en `localStorage`.

### 5.5 Convenciones TS/React
- `"use client"` en todo componente con hooks; imports absolutos `@/`.
- Query keys siempre arrays. Iconos solo de `lucide-react`.
- Login muestra el estado del backend (`/api/health` con timeout de 5 s, versión
  y estado de BD) y un hint de certificado si la URL es https.

---

## 6. Despliegue offline en Windows

### 6.1 Build del bundle (`build-bundle.bat`, máquina con internet)
1. Descarga Python embeddable, reescribe `python311._pth` para habilitar
   `import site` y `Lib\site-packages`, instala pip con `get-pip.py`.
2. `pip download -r requirements.txt --only-binary=:all: --platform win_amd64
   --python-version 3.11` → `runtime/python-wheels/`.
3. Descarga Node portable y NSSM.
4. `npm install && npm run build` (Next `standalone`); copia
   `.next/standalone`, `.next/static` → `.next/static` y `public/` → `public/`
   (standalone no los incluye solo).
5. Copia backend (app, alembic, scripts Python), `scripts/*.bat` y `docs/`; zip.

### 6.2 Instalación (`scripts/install.bat`, como Administrador, sin internet)
1. Copia runtime y app a `C:\OtNetworkManager` (configurable).
2. `pip install --no-index --find-links=runtime\python-wheels`.
3. Genera `config.yaml` con secretos aleatorios (PowerShell RNG), detecta la IP
   del servidor y la agrega a CORS.
4. `alembic upgrade head`.
5. `generate_cert.py`: cert autofirmado RSA-2048, 10 años, SAN
   localhost/127.0.0.1/IP → `backend/ssl/`; habilita HTTPS en el backend.
6. Escribe la URL `https://<IP>:8006` en `public/runtime-config.js`.
7. Copia scripts de control (`start/stop`, `install-service`, `create-admin`,
   `set-backend-url`).

### 6.3 Servicios (`install-service.bat`, NSSM)
- `OtNetworkManager-Backend`: `python -m uvicorn app.main:app --host 0.0.0.0
  --port 8006 [--ssl-keyfile --ssl-certfile]`, cwd `app\backend`.
- `OtNetworkManager-Frontend`: `node server.js`, cwd `app\frontend`,
  `NODE_ENV=production PORT=3000`.
- Ambos: auto-start, logs en `logs\` con rotación a 10 MB, reinicio a los 5 s.

### 6.4 Operación
- Cambiar la URL del backend: `set-backend-url.bat` (reescribe
  `runtime-config.js`; aplica con F5).
- El usuario debe aceptar el certificado autofirmado abriendo una vez
  `https://<IP>:8006/api/health` en el navegador.

---

## 7. Lecciones aprendidas (evitar en un proyecto nuevo)

1. **No parchear config dentro de assets hasheados/inmutables.** Usar un archivo
   de config en runtime sin cache (§5.3).
2. **SQLAlchemy 2.1 + PostgreSQL**: especificar `postgresql+psycopg2://`; el
   dialecto sin sufijo busca psycopg v3.
3. **SQLite no aplica FKs** salvo `PRAGMA foreign_keys=ON` por conexión.
4. **Rutas de SQLite absolutas**, no relativas al cwd (servicios Windows arrancan
   con otro cwd).
5. **Migraciones portables** entre SQLite y PostgreSQL desde el día uno.
6. **Escritura dual**: engancharse a nivel Engine (las tablas de asociación se
   escriben con Core y no pasan por la Session) y forzar el PK generado al
   replicar INSERTs, o los IDs divergen.
7. **El handler global de 500 debe incluir headers CORS.**
8. **El middleware de auditoría usa su propia sesión**: en tests hay que
   redirigirla también.
9. **slowapi es singleton**: resetearlo entre tests.
10. **`is_admin` como bypass explícito** en los checks de permisos, para que una
    instalación nueva sin roles sembrados no deje afuera al admin.
11. **WebSocket**: derivar `wss/ws` de la URL del backend y autenticar por query.
12. Python embeddable: sin editar `._pth` no encuentra `site-packages`.

---

## 8. Receta para generar un proyecto similar

1. **Backend**: crear `backend/app/{core,api,models,schemas,crud,middleware,utils}`
   con los archivos de `core/` descritos en §4.1–4.5 casi literales (config YAML
   tipado, database, security, deps, rate_limit). `config.yaml.example` con las
   mismas secciones.
2. Definir modelos con PK Integer + timestamps; importar todos en
   `models/__init__.py`; `alembic init`, ajustar `env.py` (URL desde settings +
   override por env var) y generar la migración inicial.
3. Por cada recurso: modelo → schemas Pydantic (`Create`, `Update`, `Response`
   con `from_attributes=True`) → funciones en `crud` → router con
   `Depends(get_db)` y `Depends(require_permission(...))` → `include_router` en
   `main.py` con prefijo `/api/<recurso>`.
4. Agregar `/api/health`, CORS, handler global con CORS, `AuditMiddleware`,
   `lifespan` con scheduler si hay jobs, WebSocket con topics si hay tiempo real.
5. Script `create_admin.py` (siembra roles y crea el admin); tests con el `conftest.py` de §4.12.
6. **Frontend**: `create-next-app` (TS, Tailwind, App Router, `src/`), `shadcn`
   init y los componentes de la lista en `style.md`; `next.config.js` con
   `output: 'standalone'` y el header no-store de `runtime-config.js`.
7. Crear `lib/config.ts` (`getApiUrl`), `lib/api.ts` (axios + refresh),
   `lib/services.ts`, `types/index.ts`, `QueryProvider`, `I18nProvider`,
   `AuthGuard`, `AppShell`, página `/login` con chequeo de salud, y una página
   por recurso con `useQuery`/`useMutation`.
8. **Despliegue offline**: adaptar `build-bundle.bat`, `scripts/install.bat` e
   `install-service.bat` (cambiar nombres de servicio, puertos y directorio).

Puertos por convención: backend **8006**, frontend **3000**.
