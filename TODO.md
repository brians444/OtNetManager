# TODO

Pendientes verificados contra el código el 2026-12-01. Lo ya resuelto se quitó
de esta lista (queda en el historial de git).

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

## Seguridad

- [ ] **Revocación de refresh tokens.** No hay lista negra ni rotación con
  invalidación: un refresh token robado sirve 7 días. Necesita una columna
  (ej. `User.token_version`) y su migración.
- [ ] **Token del WebSocket en la URL** (`frontend/src/lib/use-websocket.ts`):
  puede quedar en logs de proxies. Riesgo aceptado mientras se sirva por WSS.
  El WebSocket tampoco aplica el doble factor obligatorio: solo avisa que algo
  cambió, sin datos.
- [ ] **Permisos en páginas solo para admins.** Tipos de activo, niveles,
  switches/VLANs, configuración, usuarios y roles siguen siendo admin / no
  admin (no usan los permisos por rol). Alcanza mientras esas tareas sean de
  administradores.

## Mantenimiento

- [ ] **`npm audit`**: quedan 7 avisos en herramientas de build y lint
  (`cross-spawn`, `brace-expansion`, `minimatch`, `picomatch`, `browserslist`,
  `postcss-selector-parser`, `source-map-js`); no llegan al código que sirve
  la app. `npm audit fix` (sin `--force`) los resuelve, pero no se aplicó:
  hay que probar el build y vigilar el error de npm con `edgesOut`.
- [ ] **Downgrade de migraciones** solo se prueba para `2_4_0` (a mano) y
  `2_6_0` (test). Riesgo bajo: el flujo normal nunca hace downgrade.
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
