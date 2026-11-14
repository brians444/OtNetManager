# TODO

Lista de tareas pendientes detectadas al revisar el estado del código y los últimos commits (2026-11-11).

## Webhooks (feat f698529 / fix fad8087)

- [ ] **Bug: resultado falso en envío masivo.** `backend/app/api/webhooks.py:72-95`, función `send_all_devices`. Delega el envío a `BackgroundTasks` pero retorna de inmediato `WebhookBulkResult(total=total, sent=total, errors=0)` sin esperar el resultado real de `_bulk_send`. El conteo de `sent`/`errors` calculado ahí se descarta y nunca llega al cliente — el frontend siempre muestra éxito aunque falle.
  - **Estado:** pendiente
- [ ] **Naming engañoso / feature incompleta.** El botón "Enviar todos a Zabbix" (`frontend/src/app/import-export/page.tsx` ~línea 697) en realidad dispara un POST HTTP genérico a cualquier webhook habilitado, no una integración específica de Zabbix. El commit menciona "Zabbix y monitoreo externo" pero no hay integración particular (API/trapper de Zabbix) — solo texto de UI. Decidir si se implementa soporte real de Zabbix o se corrige el copy para no prometer algo que no existe.
  - **Estado:** pendiente (decisión de producto)
- [ ] **Sin tests.** No existe ningún test para `backend/app/api/webhooks.py` ni `backend/app/utils/webhooks.py`. No hay carpeta `backend/tests` en el proyecto.
  - **Estado:** pendiente

## Importación masiva (fix 4365be0)

- [ ] **Entidad faltante: Credential.** `backend/app/api/import_export.py`, diccionario `SUPPORTED_ENTITIES` (líneas 20-93) no incluye `credentials`. El commit dice "corregir importación masiva para todas las entidades" pero credenciales queda sin soporte de import/export.
  - **Estado:** pendiente
- [ ] **Validación placeholder en devices.** `backend/app/api/import_export.py:127` — `pass  # Basic validation via required fields`. No valida IP/hostname/duplicados como sí hacen subnets, users, interfaces y vlans.
  - **Estado:** pendiente
- [ ] **Filtros de exportación sin implementar.** `backend/app/api/import_export.py:568-571` — comentario `# Aquí iría la lógica de filtros (implementación básica)` seguido de `pass`. La exportación a archivo ignora los filtros que el usuario configure.
  - **Estado:** pendiente

## Roles y permisos (feat 40dda25)

- [x] **`require_permission()` no se usaba en ningún endpoint.** Está definido en `backend/app/core/deps.py:94`. Conectado (2026-11-13) a los 3 endpoints de credenciales (`reveal_credential` → `credential_view`, `add_credential`/`delete_credential` → `credential_manage`), que eran el caso más sensible (exponían passwords de dispositivos a cualquier usuario activo). Al conectarlo se encontró y corrigió un bug: el bypass de admin en `get_user_permissions` dependía de que la tabla `permissions` ya tuviera filas — en una instalación nueva sin seedear, los admins quedaban bloqueados por sus propios `require_permission(...)`. Ahora `require_permission` chequea `is_admin` directo antes de mirar la tabla.
  - **Estado:** resuelto para credenciales. El resto de los endpoints (instalacion_templates, roles.py lectura por `user_id` arbitrario, etc.) sigue protegido solo por `get_current_active_user`/`get_current_admin_user` binario — pendiente decidir si amerita permisos granulares o alcanza con admin/no-admin.

## Revisión de seguridad + tests (2026-11-13)

Revisión completa de backend y frontend antes de producción. Corregido en esa pasada: `GET /api/auth/users` sin chequeo de admin (cualquier usuario podía listar todos los usuarios), credenciales gateadas por permiso, derivación débil de la clave Fernet (+ script de migración `backend/migrate_credential_encryption.py`), secretos placeholder rotados en `config.yaml`, rate limiting en `/login` (slowapi, estaba en requirements.txt sin usar), `POST /api/auth/refresh` no aceptaba el body que el frontend realmente envía (bug funcional, no solo de seguridad), consola del navegador dejaba de loguear tokens/errores crudos, guard de admin en `/roles` `/audit` `/users` `/network-scan`. Se agregó suite de pytest (`backend/tests/`, 57 tests) cubriendo auth, autorización, devices, locations, plantillas de instalación, import/export e credenciales.

- [ ] **Revocación de refresh tokens.** No hay blacklist ni rotación con invalidación — un refresh token robado es válido 7 días sin forma de revocarlo. Necesitaría columna nueva (ej. `token_version` en `User`) + migración. No implementado en esta pasada (se decidió explícitamente dejarlo fuera de alcance).
  - **Estado:** pendiente
- [x] **Next.js 14.1.0 y axios 1.6.5 desactualizados** (~3 años), con CVEs conocidas (incluye un bypass de autenticación en middleware de Next.js). Upgrade requiere su propio ciclo de regresión, no se hizo en esta pasada a propósito.
  - **Estado:** resuelto (2026-11-13), ver sección "Migración de dependencias" más abajo.
- [ ] **Token del WebSocket en la URL** (`frontend/src/lib/use-websocket.ts`) — puede quedar expuesto en logs de proxy/servidor. Mitigación aceptada por ahora: servir siempre por WSS en producción. Resolverlo bien implicaría cambiar el mecanismo de auth de WS.
  - **Estado:** aceptado como riesgo, no resuelto
- [ ] **Entorno Python inconsistente.** `backend/venv/` es el venv real del proyecto, pero hay un Python global en la máquina con las mismas dependencias instaladas (y usado sin querer durante gran parte de esta sesión) que además sirve a otro proyecto no relacionado ("jesse"). Quedó `pytest`/`slowapi` instalados en ambos entornos. Sería bueno confirmar cuál usa realmente el servicio de Windows/NSSM en producción y desinstalar del global lo que no corresponda.
  - **Estado:** pendiente (decisión operativa, no de código)

## Migración de dependencias (2026-11-13)

Backend: fastapi 0.109→0.162.6, starlette resuelto transitivamente a 1.10.0,
sqlalchemy 2.0.36→2.1.8, cryptography 41.0.7→50.0.2, bcrypt 3.2.2→5.0.0,
httpx 0.26→0.28.1, alembic/pydantic/pydantic-settings/python-jose/uvicorn/
python-multipart/python-dotenv a sus últimas versiones estables. Se
eliminaron 4 dependencias muertas (`passlib`, `pythonping`, `numpy`,
`pandas` — ninguna se usaba realmente en el código, y numpy/pandas en las
versiones pineadas ni siquiera eran instalables en el Python 3.13 del venv,
que era la causa real del desvío entre `requirements.txt` y lo instalado).
62 tests en verde en cada paso de la migración, en rama `upgrade/deps-2026-11`.

Frontend: Next.js 14.1.0→16.4.6, React 18→19.3.1, axios 1.6.5→1.21.1,
vía `@next/codemod` paso a paso (14→15→16). `tsc`/`lint`/`build` en verde.

- [x] Hallazgo nuevo durante la migración (no causado por ella, preexistente
  en React 18 también): en `frontend/src/components/location-hierarchy-fields.tsx`,
  los diálogos de creación rápida de Ubicación/Locación/Instalación tienen su
  propio `<form onSubmit>` con `type="submit"` sin `stopPropagation()`. Como
  React hace bubbling de eventos sintéticos por el árbol de componentes (no
  por el DOM real, ni siquiera a través de un portal), al crear una
  ubicación/locación/instalación desde el modal "Agregar dispositivo" también
  se dispara el `onSubmit` del formulario padre, mandando un `POST
  /api/devices` incompleto (422, inofensivo pero innecesario — no crea nada
  corrupto, solo ensucia la consola/red).
  - **Estado:** pendiente (no se tocó en esta pasada, es un fix aparte).
- [ ] `react-hooks/set-state-in-effect` desactivada en `eslint.config.mjs`.
  Next 16 trae una versión de `eslint-plugin-react-hooks` mucho más estricta
  (pensada para React Compiler) que marca como error el patrón "hidratar
  estado desde localStorage en un `useEffect` de montaje" — patrón correcto
  para evitar mismatches de hidratación SSR, usado en 8 archivos (tema,
  layout de nav, idioma, columnas de dispositivos, etc.). La reescritura
  "ideal" con `useSyncExternalStore` es un refactor de esos 8 archivos con
  riesgo real de romper la hidratación si queda mal — se decidió desactivar
  la regla en vez de forzar el refactor dentro de esta migración.
  - **Estado:** decisión aceptada, no pendiente salvo que se quiera adoptar
    `useSyncExternalStore` más adelante.
- [ ] En desarrollo (`npm run dev` con Turbopack, Next 16), el WebSocket de
  HMR solo conecta accediendo por `http://localhost:3000`, no por
  `http://127.0.0.1:3000` (mismo loopback, pero Next ahora valida el origen
  de forma más estricta). No afecta producción (`next start`/standalone).
  - **Estado:** caveat documentado, no requiere fix.

## Migración SQLite → PostgreSQL + escritura dual (2026-11-14)

Implementado el botón "Migrar" real en Configuración (antes era un stub que
solo reescribía `config.yaml` sin crear tablas ni copiar datos), más un modo
de escritura dual para validar Postgres antes de cortar del todo. En el
camino se encontraron y corrigieron 4 bugs reales de portabilidad a
Postgres: dos migraciones con `INSERT`/`WHERE` de enteros sin comillas
contra columnas `Boolean` (`1_5_0`, `1_6_0`), una con `recreate='always'`
forzando la estrategia de SQLite viejo en todos los dialectos (`1_8_0`), y
el driver por defecto de SQLAlchemy 2.1 para `postgresql://` (psycopg v3,
no instalado) sin especificar `+psycopg2` explícito — este último afectaba
a **cualquier** conexión a Postgres, no solo a la migración.

- [ ] **`create_database_backup()` tiene el nombre de archivo SQLite
  hardcodeado.** `backend/app/api/config.py`, rama `if db_type == "sqlite"`:
  hace `shutil.copy2("ipcontroller.db", backup_path)` sin mirar
  `config['database']['name']` — si alguna vez la base no se llama
  literalmente `ipcontroller.db` (nombre custom, o la base de pruebas usada
  para verificar esta misma migración), el backup termina copiando el
  archivo equivocado en vez de fallar o copiar el correcto. Detectado
  durante la verificación de esta feature (dejó 4 backups de la base real
  como efecto secundario de probar contra una base de prueba). No se
  corrigió en esta pasada — no formaba parte de lo pedido.
  - **Estado:** pendiente
- [ ] **Downgrade de migraciones nunca probado.** Las correcciones de este
  commit (`1_5_0`, `1_6_0`, `1_8_0`) se verificaron con `alembic upgrade
  head` contra SQLite y PostgreSQL reales, pero `alembic downgrade` no se
  ejecutó en ningún momento (ni antes ni después del fix) — si algún
  `downgrade()` tiene el mismo tipo de bug u otro no detectado, seguiría
  sin probar.
  - **Estado:** pendiente (riesgo bajo, downgrade no se usa en el flujo
    normal de la app)

## Limpieza menor (detectado en `git status`, no afecta código)

- [ ] Archivos de exportación de prueba sin trackear en el repo: `backend/exports/*.csv` y carpeta `exports/`. Confirmar si se deben borrar o agregar a `.gitignore`.
  - **Estado:** pendiente
- [ ] `backend/config.yaml` tiene `ssl_keyfile`/`ssl_certfile` vacíos localmente (antes apuntaban a una ruta que ya no existe: `D:\Proyectos\ipcontrol\...`). Confirmar si se debe regenerar el certificado o dejar HTTPS deshabilitado en este entorno.
  - **Estado:** pendiente (config local, no commiteado)
