# Estado del proyecto multi-tenant

Actualizado: 2026-12-31. Para retomar el trabajo. El diseño y sus motivos están en
`DISENO.md`; los comandos, en `INICIO.md`.

## Dónde estamos

- Etapas 1, 2 y 3 fusionadas en `main` (PR #1, #2 y #3), con el CI en verde.
- Versión del colector: 0.6.0 (reemplazar el ejecutable en cada planta). Última migración: `0005`.
- **Próximo paso: probar el colector en un Server 2012 real.** Es la mayor duda
  abierta: hasta ahora ese ejecutable solo se probó en Windows 10.
- Etapa 4 (relay) hecha en la rama `relay`: falta probarla entre equipos distintos.
- Después, la etapa 5: hoy el colector deja de medir si se cierra la consola o se
  reinicia el equipo.
- En la PC de desarrollo todavía no están creados `backend\config.yaml` ni
  `backend\venv`: seguir `INICIO.md` desde el paso 1.

| Etapa | Estado |
|---|---|
| 1. Base multi-tenant | Hecha |
| 2. Un colector | Hecha, falta Server 2012 real |
| 3. Varios colectores | Hecha |
| 4. Encadenar colectores (relay) | Hecha, falta probar entre equipos distintos |
| 5. Instaladores y servicio | Sin empezar |

## Implementado

**Empresas y usuarios**
- Varias empresas en una instalación, aisladas por PostgreSQL (Row Level Security).
- Usuarios en varias empresas, selector de empresa y página Empresas.
- Contraseñas de equipos cifradas con una clave por empresa.
- La misma IP puede repetirse en ubicaciones distintas.

**Colector (Rust, Windows y Linux)**
- Alta con código de un solo uso, que vence en 1 hora.
- Conexión saliente por TLS 1.3, con la clave del servidor fijada. Sin internet.
- Ping con sockets ICMP, sin la API de ping de Windows.
- Redes permitidas definidas en el propio equipo (`redes.txt`).
- Sin conexión guarda en disco (hasta 200 MB) y completa el historial al volver,
  sin duplicados ni alertas viejas. Probado con un corte de 10 minutos.

**Varios por ubicación**
- Cobertura: toda la ubicación, respaldo de ella, o algunas subredes.
- El respaldo toma el lugar a los 90 s sin señales.
- Estado "desconocido" si nadie puede medir, en lugar de "caído".
- Una alerta por colector sin conexión, que se resuelve sola.
- Ping, escaneo e IPAM a pedido a través del colector (máximo una /22 por vez).
- Escaneo de puertos TCP de un equipo (colector 0.4), solo administradores. Sin nmap,
  por su licencia: ver `DISENO.md`.
- El escaneo de red muestra quién lo hizo.
- `collector.log` en cada planta: quién pidió cada escaneo y a qué direcciones.
- La web muestra nombre, sistema operativo e IP del equipo de cada colector.
- Las ubicaciones sin colector las mide el servidor (`collectors.server_ping`).

**Relay**
- Un colector sin llegada al servidor sale a través de otro, hasta 4 en cadena, con
  salidas alternativas. Uso en `collector/README.md`.
- El relay es un intermediario, no un túnel: repite solo mensajes conocidos, y lo que
  manda cada colector va firmado. Motivos y límites en `DISENO.md`, sección 3.
- Doble habilitación: en la web a quién, y en el equipo dónde escucha.
- Si cae el relay hay una sola alerta, la suya; los de atrás figuran "Sin ruta".

## No implementado

**Etapa 5: instalación**
- Colector como servicio de Windows y de systemd. Hoy `correr` necesita la
  consola abierta.
- Instalador del colector.
- Instalador del servidor, **con PostgreSQL incluido**: los servidores suelen
  estar sin internet. Los `.bat` de `scripts/` son de la versión original.

**Límites actuales**
- Solo IPv4 y x86_64.
- No se asigna colector por equipo, solo por subred.
- Sin autoactualización del colector ni aviso de versión vieja.
- Sin migración desde una base de la versión de una sola empresa.
- El backend tiene que correr en un solo proceso de uvicorn.

## Pendientes

- [ ] Hacer la preparación de `INICIO.md` y probar la web con datos propios.
- [ ] Probar en Server 2012 (pasos en `collector/README.md`): ping, alta, y corte
      de red de 10 minutos. Anotar lo que muestra `ver`: 6.2 es 2012, 6.3 es R2.
- [ ] Probar el relay entre dos equipos, con el firewall de por medio.
- [ ] Etapa 5.
- [ ] La barra de navegación superior no entra a lo ancho y aparece scroll
      horizontal (visto a 1300 px).

Los pendientes de la versión original están en `../TODO.md`.

## Para recordar

- La versión original (`backend/`, `frontend/`) no se toca desde acá. Un arreglo
  en una hay que llevarlo a mano a la otra.
- `gh` no está instalado: los PR se crean desde la web.
- El CI corre al abrir o actualizar un PR. Si falla un test del backend
  multi-tenant, el error aparece como anotación en el PR.
- Al sumar una tabla o una ruta, ver "Cómo se aísla" en `backend/README.md`.
- Al actualizar un servidor: `alembic upgrade head`. Los colectores se actualizan
  reemplazando el ejecutable, sin repetir el alta.
