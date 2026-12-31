# Estado del proyecto multi-tenant

Actualizado: 2026-12-31. Para retomar el trabajo. El diseño y sus motivos están en
`DISENO.md`; los comandos, en `INICIO.md`.

## Dónde estamos

- Etapas 1, 2 y 3 fusionadas en `main` (PR #1 a #5), con el CI en verde.
- Etapa 4 (relay) en el PR #6, rama `relay`. Probada con un colector Linux
  que sale a través de otro: alta, configuración y escaneos.
- Etapa 5, parte del colector: servicio y asistente.
- Versión del colector: 0.7.0 (reemplazar el ejecutable en cada planta). Última migración: `0007`.
- **Próximo paso: probar `install` en un Windows y un Linux reales**, con un reinicio
  del equipo, y fusionar el PR #6.
- Después, el instalador del servidor.
- Sigue abierta la prueba en un **Server 2012 real**: ese ejecutable solo se probó en
  Windows 10. Falta saber si ahí el ping funciona con la cuenta limitada.
- La PC de desarrollo ya está preparada: para iniciar, `INICIO.md` desde el paso 2.

| Etapa | Estado |
|---|---|
| 1. Base multi-tenant | Hecha |
| 2. Un colector | Hecha, falta Server 2012 real |
| 3. Varios colectores | Hecha |
| 4. Encadenar colectores (relay) | Hecha |
| 5. Instaladores y servicio | Colector hecho; falta el servidor |

## Implementado

**Empresas y usuarios**
- Varias empresas en una instalación, aisladas por PostgreSQL (Row Level Security).
- Usuarios en varias empresas, selector de empresa y página Empresas.
- Contraseñas de equipos cifradas con una clave por empresa.
- La misma IP puede repetirse en ubicaciones distintas.
- Número de parte (código del fabricante) en los dispositivos, solo en esta versión.

**Colector (Rust, Windows y Linux)**
- Alta con código de un solo uso, que vence en 1 hora.
- Conexión saliente por TLS 1.3, con la clave del servidor fijada. Sin internet.
- Desde la 0.6 firma todo lo que manda, y el código de alta no viaja.
- Ping con sockets ICMP, sin la API de ping de Windows.
- Redes permitidas definidas en el propio equipo (`redes.txt`).
- Sin conexión guarda en disco (hasta 200 MB) y completa el historial al volver,
  sin duplicados ni alertas viejas. Probado con un corte de 10 minutos.

**Servicio e instalador del colector**
- `install` hace el alta e instala el servicio (Windows y systemd) en un comando.
- Asistente con menú al abrirlo sin argumentos. `status` muestra cómo está.
- Cuenta propia sin privilegios. Motivos en `DISENO.md`, "Servicio".
- `server` cambia la dirección sin repetir el alta.

**Varios por ubicación**
- Cobertura: toda la ubicación, respaldo de ella, o algunas subredes.
- El respaldo toma el lugar a los 90 s sin señales.
- Estado "desconocido" si nadie puede medir, en lugar de "caído".
- Una alerta por colector sin conexión, que se resuelve sola.
- Pausar y reanudar desde la web, el colector o solo su paso como relay.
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
- Doble habilitación: en la web a quién, y en el equipo dónde escucha. La página
  Colectores guía los pasos y avisa cuando el relay quedó activo.
- Si cae el relay hay una sola alerta, la suya; los de atrás figuran "Sin ruta".

## No implementado

**Etapa 5: instalación**
- Instalador del servidor, **con PostgreSQL incluido**: los servidores suelen
  estar sin internet. Los `.bat` de `scripts/` son de la versión original.

**Límites actuales**
- Solo IPv4 y x86_64.
- No se asigna colector por equipo, solo por subred.
- Sin autoactualización del colector ni aviso de versión vieja.
- Sin migración desde una base de la versión de una sola empresa.
- El backend tiene que correr en un solo proceso de uvicorn.

## Pendientes

- [x] Hacer la preparación de `INICIO.md` y probar la web con datos propios.
- [ ] Probar en Server 2012 (pasos en `collector/README.md`): ping, alta, y corte
      de red de 10 minutos. Anotar lo que muestra `ver`: 6.2 es 2012, 6.3 es R2.
- [x] Probar el relay entre dos equipos.
- [ ] Probar `install` en Windows y Linux reales, y que vuelva tras reiniciar el equipo.
- [ ] Instalador del servidor.
- [ ] Antes de venderlo: el repositorio y los ejecutables del CI son públicos.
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
- Orden para actualizar: servidor (`alembic upgrade head`), relays y al final los
  demás colectores. Se reemplaza el ejecutable, sin repetir el alta. Un colector 0.6
  no funciona con un servidor anterior; al revés sí.
- Los ejecutables ya probados están en cada corrida del CI, en Artifacts (90 días).
