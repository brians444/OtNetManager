# TODO

Pendientes verificados contra el código el 2026-12-01. Lo ya resuelto se quitó
de esta lista (queda en el historial de git).

## Bugs

- [ ] **Envío masivo de webhooks informa un resultado falso.**
  `backend/app/api/webhooks.py`, `send_all_devices`: delega en
  `BackgroundTasks` y responde enseguida `sent=total, errors=0`; el conteo
  real de `_bulk_send` se descarta, así que la UI siempre muestra éxito.
  Opciones: enviar en la request y devolver el conteo real, o responder
  "encolado" y que la UI no muestre enviados/errores.
- [ ] **Los diálogos de creación rápida disparan el formulario del
  dispositivo.** `frontend/src/components/location-hierarchy-fields.tsx`: los
  `<form onSubmit>` de Ubicación/Locación/Instalación no hacen
  `e.stopPropagation()`. React propaga el submit por el árbol de componentes
  (también a través del portal del diálogo), así que se envía además un
  `POST /api/devices` incompleto (422 inofensivo, ensucia red y consola).

## Funcionalidad incompleta

- [ ] **"Enviar todos a Zabbix" no es una integración con Zabbix.**
  `frontend/src/app/import-export/page.tsx`: el botón hace un POST genérico a
  los webhooks habilitados. Decidir si se integra Zabbix de verdad (API o
  trapper) o se cambia el texto. *(decisión de producto)*
- [ ] **Validación de dispositivos en la importación.**
  `backend/app/api/import_export.py`: `pass  # Basic validation via required
  fields`. No valida IP ni duplicados, como sí hacen subredes, usuarios,
  interfaces y VLANs.
- [ ] **Filtros de exportación sin implementar.**
  `backend/app/api/import_export.py`: `# Aquí iría la lógica de filtros` y
  `pass`; la exportación ignora los filtros elegidos.
- [ ] **Credenciales sin importación.** Se exportan como reporte
  (`/export/credentials`) pero no figuran en `SUPPORTED_ENTITIES`.

## Seguridad

- [ ] **Revocación de refresh tokens.** No hay lista negra ni rotación con
  invalidación: un refresh token robado sirve 7 días. Necesita una columna
  (ej. `User.token_version`) y su migración.
- [ ] **Permisos granulares en el resto de la API.** `require_permission()`
  solo protege las credenciales (`backend/app/api/devices.py`); lo demás usa
  admin / no admin. Decidir si alcanza.
- [ ] **Doble factor obligatorio por rol.** Hoy es opcional por usuario.
- [ ] **Token del WebSocket en la URL** (`frontend/src/lib/use-websocket.ts`):
  puede quedar en logs de proxies. Riesgo aceptado mientras se sirva por WSS.

## Mantenimiento

- [ ] **Dependencias:** `zod` tiene un aviso de seguridad que requiere subir
  de versión mayor; el resto de `npm audit` es tooling de ESLint.
- [ ] **Downgrade de migraciones** no se prueba (solo el de `2_4_0`, a mano).
  Riesgo bajo: el flujo normal nunca hace downgrade.
- [ ] **`react-hooks/set-state-in-effect` desactivada** en
  `frontend/eslint.config.mjs`. La alternativa es reescribir con
  `useSyncExternalStore` los 8 lugares que leen `localStorage` al montar.
  *(decisión aceptada; retomar solo si se adopta React Compiler)*

## Entorno de desarrollo (local, no es código)

- Usar siempre `backend\venv`. En el Python global, los paquetes `jesse` y
  `lightphe` instalaron un paquete `tests` que tapa `backend/tests`: pytest
  corrido con el Python global falla con `No module named 'tests.conftest'`.
- `backend/config.yaml` local tiene `ssl_certfile`/`ssl_keyfile` vacíos (el
  backend de desarrollo corre por HTTP). Los certificados están en
  `backend/ssl/` si se quiere probar HTTPS.
- Con `npm run dev`, el HMR solo conecta por `http://localhost:3000`, no por
  `127.0.0.1` (Next 16 valida el origen). No afecta producción.
