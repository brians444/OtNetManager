# Versión multi-tenant con colectores remotos: diseño

Estado (2026-12-31): **etapas 1 a 4 terminadas**, salvo la prueba en un Server
2012 real y la del relay entre equipos distintos: base multi-tenant, varios
colectores por ubicación, con reparto, respaldo y ping a pedido, y colectores que
salen a través de otro. Las ubicaciones sin colector las mide el servidor.

## La idea

El backend y el frontend quedan centrales y dejan de hacer ping. El ping lo hace
un **colector**: un programa chico instalado en la red de cada planta, que se
conecta *hacia afuera* al servidor. En la planta no se abre ningún puerto hacia
internet; solo un relay escucha, y a los colectores que tiene detrás.

```
Tenant (empresa)
 └─ Ubicación (planta)
     └─ Colectores (1..N)
         └─ Interfaces que cada uno mide
```

```mermaid
flowchart LR
  subgraph T1["Tenant A · Planta Norte"]
    subgraph OT["Red OT, sin internet"]
      PLC["PLC / HMI / switches"]
      C2["Colector 2"]
    end
    subgraph DMZ["DMZ"]
      C1["Colector 1<br/>relay habilitado"]
    end
    C2 -- ping --> PLC
    C2 -- "sale por" --> C1
  end
  subgraph T2["Tenant B · Planta Sur"]
    C3["Colector 3"]
  end
  C1 -- "WSS 443" --> S["Backend + PostgreSQL"]
  C3 -- "WSS 443" --> S
  U["Navegador"] --> F["Frontend"] --> S
```

Las flechas indican quién inicia la conexión. Una vez abierta es bidireccional:
por ahí el servidor manda configuración y pedidos ("hacé ping ahora").

## Decisiones propuestas

| Tema | Propuesta | Por qué |
|---|---|---|
| Conexión | WebSocket sobre TLS (WSS), puerto 443 | Atraviesa firewalls y proxies; FastAPI ya lo soporta |
| Colector | Rust, un solo ejecutable, como servicio | No hay que llevar Python a cada planta; permite cubrir Server 2012 (ver sección 1) |
| Despliegue | El mismo producto, interno o en internet | Interno = una instalación con un tenant; se diseña para el caso más exigente |
| Identidad | Un par de claves por colector | Se revoca uno sin tocar los demás; el servidor no guarda secretos de colectores |
| Encadenado | El relay interpreta y repite mensajes, sin túnel | El servidor no queda conectado directo a la red protegida; el relay ve los datos pero no puede modificarlos, porque van firmados (ver sección 3) |
| Base | Solo PostgreSQL | Muchas escrituras simultáneas y aislamiento entre tenants dentro de la base |
| Aislamiento | `tenant_id` en las tablas + Row Level Security | Un filtro olvidado en el código no expone datos de otro cliente |

## 1. Colector

### Alta

1. Un admin del tenant crea el colector en la web y elige su ubicación. Obtiene
   un código de un solo uso que vence (ej. 1 hora).
2. En la planta: `collector install SERVIDOR:8006 --codigo XXXX --redes "10.20.0.0/16"`.
3. El colector genera su par de claves Ed25519. La privada nunca sale del equipo.
4. El servidor guarda la clave pública e invalida el código.

En cada conexión el servidor manda un número aleatorio y el colector lo incluye en
la firma de todos sus mensajes (hasta la 0.5, solo en la de ingreso).
El código de alta incluye la huella de la clave del servidor, así que el colector
lo verifica desde la primera conexión, sin CA ni internet. La huella es de la
clave pública y no del certificado: se puede renovar con la misma clave sin tocar
las plantas. No existe la opción "ignorar certificado". El alta y las mediciones
usan el mismo WebSocket, `/collector/ws`.

### Funcionamiento

- Recibe la lista de interfaces y los parámetros de ping, y la guarda en disco:
  **si se corta el enlace, sigue midiendo**.
- Guarda los resultados localmente, con límite de tamaño, y los envía al volver
  la conexión con la hora real de medición. El servidor los confirma por lote;
  un lote repetido no se duplica.
- Los resultados atrasados completan el historial, pero no disparan alertas
  viejas.
- Pings en paralelo. Hoy `ping_all_devices` los hace de a uno: con 3 intentos de
  5 s, un equipo caído ocupa unos 15 s, y 20 caídos agotan el intervalo de 5 min.
- Ping con sockets ICMP y el mismo código en Windows y Linux. No ejecuta `ping`
  (su texto cambia con el idioma) ni usa la API de ping de Windows. A cambio,
  necesita permisos: ver "Servicio".

### Servicio

Corre con una **cuenta propia sin privilegios**, no como SYSTEM ni root: si alguien
toma el control del colector, no se queda con el equipo. Solo escribe en su carpeta de
datos, y no puede cambiar su propio ejecutable.

- Windows: cuenta virtual `NT SERVICE\IPControllerCollector`, sin contraseña.
- Linux: usuario `ipcontroller-collector`, solo con las capacidades para el ping y para
  escuchar en un puerto menor a 1024, y el sistema de archivos en solo lectura.
- Si con esa cuenta el ping no funciona, el instalador lo detecta y pregunta antes de
  usar la del sistema. Falta saber si pasa en Server 2012.

### Por qué WSS y no SSH

El cifrado es de nivel equivalente; lo que importa es cómo se identifica cada
parte. Se toma lo bueno de SSH: **una clave por colector** y **verificación de
la clave del servidor**. Diferencias:

- SSH está hecho para dar consola y túneles. Habría que recortarlo con cuidado,
  y un error deja una puerta a la red. Con WSS solo existen los mensajes que
  definimos.
- La salida por 443 suele estar permitida; la de SSH suele estar bloqueada.
- Exige cuentas y claves en un `sshd` aparte del backend.

Condiciones: TLS 1.3, el colector acepta solo la clave fijada en el alta (no
cualquier certificado válido), y la firma incluye la identidad del servidor
para que no se pueda reutilizar en otro. Si un proxy corporativo inspecciona
TLS, la conexión falla en lugar de aceptarlo: hay que pedir una excepción.

### Windows Server 2012

Ni Go ni Rust lo soportan en su versión normal: ambos piden Windows 10 /
Server 2016 (Go desde 1.21, Rust desde 1.78). Rust mantiene además un target
aparte, `x86_64-win7-windows-msvc`, con compilador actual. Go obligaría a
quedarse en la 1.20, sin parches.

- Ese target es **Tier 3**: lo mantiene la comunidad, sin binarios oficiales, y
  hay que compilar la biblioteca estándar. Su documentación nombra Windows 7,
  no Server 2012: **se prueba en un Server 2012 real antes de prometerlo**.
- Se generan dos ejecutables de Windows, normal (2016+) y legado (2012), y uno de
  Linux.
- TLS con `rustls`, para no depender del TLS viejo del sistema operativo.
- Avance (2026-12-24): el ejecutable legado compila, funciona en Windows 10 y
  no importa funciones posteriores a Windows 7. Falta correrlo en un
  Server 2012 real: pasos en `collector/README.md`.
- Alternativa: poner el colector en otro equipo de la misma red (2016+ o Linux).
  No hace falta instalarlo en cada servidor, solo en uno que llegue a los equipos.

### Límites de seguridad

- Solo sabe hacer ping, barrer una subred y probar puertos TCP. **No ejecuta
  comandos** que mande el servidor.
- Un archivo local define las redes permitidas (ej. `10.20.0.0/16`). Aunque
  comprometan el servidor, no se puede usar el colector para explorar otras.
- El servidor solo acepta resultados de interfaces asignadas a ese colector.
- No recibe credenciales de dispositivos.
- Sin autoactualización en la primera versión: la web muestra la versión de cada
  uno y avisa si quedó atrás.

## 2. Varios colectores por ubicación

Cada interfaz tiene una lista de candidatos y la mide el primero conectado
(`backend/app/core/coverage.py`). De lo más específico a lo más general:

1. Los que tienen asignada su subred, y después los que son respaldo de ella.
2. Los que cubren toda la ubicación, y después los que son respaldo de toda ella.

- **Reparto:** colector 1 mide la subred A y colector 2 la B.
- **Respaldo:** si el responsable no da señales por 90 s, mide el siguiente. Un
  colector asignado a subredes no reemplaza a nadie fuera de ellas: podría no
  llegar a esa red y daría todo por caído.
- Al volver, lo que midió el principal mientras estuvo desconectado solo completa
  los huecos: donde midió el respaldo, vale lo del respaldo.
- No se asigna por dispositivo, como decía la primera versión de este diseño: con
  subredes alcanza, y se puede agregar si hace falta.
- **Doble medición** (dos colectores miden lo mismo y se comparan): queda para
  después. Complica alertas e historial y no hace falta para empezar.

### Caído no es lo mismo que "no sé"

Es el cambio funcional más importante. Si se pierde un colector sin respaldo,
sus equipos pasan a **`unknown`**, no a `offline`, y sale **una** alerta
"Colector X sin conexión" en lugar de cientos de equipos caídos. También es `unknown`
una medición más vieja que dos intervalos (más 3 minutos). La alerta es crítica si
quedaron equipos sin medir y de advertencia si hay respaldo; se resuelve sola.

## 3. Encadenado (relay)

Para un colector sin salida a internet que sí ve a otro que la tiene.

**Requiere dos habilitaciones:**

1. En la web: el admin autoriza al colector 2 a salir a través del 1.
2. En el equipo: `collector relay IP:PUERTO` en el colector 1 activa la escucha, en
   una IP y puerto concretos.

Si falta una, no funciona. Así nadie convierte un equipo de planta en puente
solo desde la web.

**Cómo funciona:** el relay es un intermediario, no un túnel. El colector 2 habla solo
con el 1, y el 1 habla con el servidor en su nombre. Son dos conexiones TLS separadas:
el relay interpreta cada mensaje y manda uno nuevo solo si lo reconoce.

La primera versión era un túnel: el TLS iba de punta a punta y el relay no podía
revisar nada. Se descartó porque dejaba al servidor hablando directo con el equipo de
la red protegida. Si lo comprometen, un mensaje armado para explotar una falla del
colector ahora tiene que pasar primero por el relay.

- Hacia el colector pasan solo los mensajes conocidos, con tamaños acotados y escritos
  de nuevo. Hacia el servidor, solo los que le corresponden a ese colector.
- El colector 2 no elige el destino: siempre es el servidor, y ni siquiera llega a su
  puerto. El relay no sirve para saltar a otra máquina.
- Acepta solo la clave de ese relay (va en `--via`, la muestra la web).
- Con varios saltos (3 → 2 → 1 → servidor), cada uno conoce solo el siguiente.
- El relay anota en su `collector.log` los pedidos que repite.
- Revocar el colector 2 no afecta al 1. Al quitarle la autorización, el relay corta
  sus conexiones en unos 20 s.

**Si comprometen el relay:** ve las IP y los estados de los de atrás (los colectores
nunca reciben contraseñas) y puede dejar de repetir mensajes. No puede:

- Cambiar mediciones, repetirlas ni inventarlas: desde la 0.6 cada colector firma
  todo lo que manda, numerado y atado a esa conexión, y el servidor lo comprueba.
- Volver al protocolo sin firmas de la 0.5: la firma de ingreso es otra.
- Dar de alta su propia clave en lugar de la del colector: el código no viaja, y la
  prueba de tenerlo está atada a la clave.

**Lo que no resuelve:**

- Un pedido válido (ping o escaneo dentro de `redes.txt`) pasa, aunque lo mande un
  servidor comprometido.
- Lo que va del servidor al colector no está firmado: un relay comprometido puede
  pedir esos mismos pings y escaneos, o mandar otra hora o configuración.
- Relay y colector son el mismo programa: una misma falla podría servir contra los dos.

**Reglas:** mismo tenant, sin ciclos, máximo 4 saltos. Se puede definir una
salida alternativa (`salida.txt`, en orden) por si el relay cae: se usa al
reconectar, y no vuelve sola a la primera mientras la otra funcione. Si cae sin
alternativa, la alerta es del relay y los colectores de atrás figuran como "sin ruta".

**Alta detrás de un relay:** el servidor le pasa al relay una autorización
temporal ligada al código de alta, y vence con él. Recibe algo
derivado del código: puede reconocerlo, pero no usarlo.

## 4. Multi-tenant

### Usuarios

- **Admin de plataforma:** crea tenants. No ve sus datos por defecto.
- **Admin de tenant:** lo que hoy es `is_admin`, dentro de su tenant.
- Un usuario puede pertenecer a varios tenants con distintos roles, y elige el
  activo. El token lleva el tenant y el backend verifica la pertenencia.

### Qué cambia del código actual

| Hoy | Problema | Cambio |
|---|---|---|
| Nombres únicos globales (ubicaciones, sectores, tipos, niveles, roles) | Dos clientes no podrían tener "Planta Norte" | Únicos por tenant |
| `get_interface_by_ip` y el alta rápida buscan la IP en toda la base | Dos clientes no podrían usar `192.168.1.10` | IP única por **ámbito de red** (ver abajo) |
| `is_admin` saltea todos los filtros | Vería todos los tenants | Limitarlo al tenant |
| Sin ubicaciones asignadas = ve todo; recurso sin ubicación = visible a todos | Fuga entre clientes | Filtrar siempre primero por tenant |
| `MonitoringConfig`, alertas globales y webhooks son únicos del sistema | Se pisarían entre clientes | Uno por tenant |
| El WebSocket avisa a todos los suscriptos a un tema | Un cliente ve actividad de otro | Temas por tenant |
| Una clave Fernet para todas las credenciales | Una filtración expone a todos | Una clave por tenant, cifrada con una maestra |
| Los webhooks aceptan cualquier URL | Un tenant podría apuntar a la red interna del servidor | Bloquear destinos privados |
| El backup copia el archivo SQLite | No sirve con PostgreSQL | `pg_dump` desde el servidor, fuera de la aplicación (ver `backend/README.md`) |

**Ámbito de red:** incluso dentro de una empresa, dos plantas pueden repetir
`192.168.1.0/24`. No es la norma, pero pasa: la IP es única por **ubicación**.
Cada medición se guarda por interfaz, no por IP, así que no se mezclan.

### Tablas nuevas

- `tenants`, `tenant_memberships`
- `collectors`: tenant, ubicación, clave pública, estado, versión, última
  conexión, relay habilitado
- `collector_subnets`: colector, subred, principal o respaldo
- `collector_routes`: colector, relay autorizado, si es el que está usando. El orden
  de preferencia lo define cada equipo
- `device_status_history` suma `tenant_id`, `collector_id` y hora de recepción

### Ping y escaneo a pedido

El backend se lo pide al colector responsable por su conexión abierta y espera la
respuesta. Si no está, dice "colector sin conexión", no "equipo caído".

El escaneo y el IPAM funcionan igual. No hizo falta pasarlos a segundo plano ni
guardar trabajos en la base: el colector mide 64 direcciones a la vez y una /24
tarda unos 8 segundos. El máximo por pedido es una /22.

### Escaneo de puertos

Lo pide un administrador desde la lista de equipos y lo hace solo el colector.
Abre y cierra conexiones TCP, sin mandar datos, de a 4 y con 3 s de espera: hay PLC
que se cuelgan con más. Un colector hace uno por vez. La web lo divide en tandas de
32 puertos para mostrar el avance; cada tanda queda en auditoría. El resultado no
se guarda.

No se usa nmap: su licencia considera obra derivada a un programa hecho para
ejecutarlo e interpretar su resultado, y para un producto cerrado exige una
licencia comercial (nmap.org/oem). Por eso no se detectan versiones de servicios.

### Frontend

Se mantiene. Se agregan: selector de tenant, página **Colectores** (estado,
alta, relay, asignaciones), el colector que midió en Monitoreo y el estado
`unknown` visible.

## 5. Carpeta

```
multitenant/
  DISENO.md
  backend/     copia adaptada
  frontend/    copia adaptada
  collector/   nuevo, en Rust
```

La versión actual no se toca. El costo de copiar es que un arreglo en una
versión hay que llevarlo a mano a la otra.

`.gitignore` y el CI ya contemplan las carpetas nuevas.

## 6. Etapas

1. **Base multi-tenant.** Copia, PostgreSQL, `tenant_id`, RLS y usuarios.
   *Listo cuando:* los tests recorren todos los endpoints con dos tenants de
   IPs y nombres repetidos, y ninguno ve datos del otro.
   *Hecho (2026-12-25).* El aislamiento lo prueban
   `backend/tests/test_tenant_isolation.py` (todas las operaciones de la API) y
   `test_tenant_schema.py` (toda tabla y clave foránea nueva).
2. **Un colector.** Primero, un ejecutable mínimo (ping + TLS) probado en
   Server 2012. Después: alta, conexión, ping periódico y guardado sin conexión.
   *Listo cuando:* se corta la red 10 minutos y no se pierde ninguna medición
   ni aparecen alertas falsas.
   *Hecho (2026-12-25)* con `backend/tests/test_collector_e2e.py`, que además
   reinicia el colector durante el corte. **Falta el Server 2012 real.**
3. **Varios colectores.** Asignación, respaldo, `unknown`, ping y escaneo a
   pedido.
   *Hecho (2026-12-25)*: `backend/tests/test_coverage.py`, y con dos colectores
   reales en `test_collector_e2e.py`.
4. **Relay.** *Listo cuando:* funciona con 3 saltos y un test confirma que no se
   puede llegar a otro destino.
   *Hecho (2026-12-31)*: `collector/src/relay.rs` (qué pasa y qué no),
   `backend/tests/test_relay.py`, y tres colectores reales en cadena en
   `test_collector_e2e.py`, en Windows y en Linux. Falta probarlo entre equipos y
   redes distintas.
5. **Instalación.** Instalador del colector para Windows y Linux, y despliegue
   del servidor.
   *Colector hecho (2026-12-31)*: `collector/src/servicio.rs` y `asistente.rs`; lo
   prueba `collector/tests/servicio.rs`. Falta el servidor.

Multi-tenant va primero porque toca todas las tablas: agregarlo después
obligaría a rehacer lo del colector.

## 7. Definido y pendiente

Definido (2026-12-24): servidor interno por empresa como caso principal, con
opción de hosting para varias; colector en Rust; IP repetible entre plantas.

Definido (2026-12-25): los servidores suelen estar **sin internet**. Nada puede
depender de un servicio externo, y el instalador (etapa 5) tiene que incluir
PostgreSQL, que hoy no va en el bundle.

Pendiente:

1. **¿Server 2012 o 2012 R2?** Y si hay uno disponible para probar.
2. **Límites locales opcionales**, definidos en el equipo: rechazar pings y escaneos a
   pedido, intervalo mínimo entre rondas. Por ahora no se hacen, para no quitar
   funciones; cubrirían el pedido válido de un servidor comprometido.
