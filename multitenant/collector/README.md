# Colector

Programa chico que se instala en la red de cada planta: hace ping a los equipos y
manda los resultados al servidor por una conexión que abre él. En la planta no se
abre ningún puerto, salvo en un equipo que haga de relay de otros. El mismo código
corre en Windows y Linux. Diseño completo en `../DISENO.md`.

## Instalar

1. En la web, **Colectores → Nuevo colector**. Muestra el comando con un código que
   sirve una vez y vence en 1 hora. El servidor necesita HTTPS (ver
   `../backend/README.md`).
2. En el equipo de la planta, **como administrador** (en Server 2012, con
   `collector-server2012.exe`), ejecutar ese comando:

   ```bat
   .\collector.exe install SERVIDOR --codigo XXXX-... --redes "10.20.0.0/16,192.168.1.0/24"
   ```

   Hace el alta, instala el servicio y avisa cuando está conectado. Arranca con el
   equipo y se reinicia solo si falla.

Sin argumentos (`sudo ./collector-linux`, o clic derecho en `collector.exe` →
Ejecutar como administrador) abre un **asistente**: se pega el comando de la web y
después muestra un menú para configurarlo.

SERVIDOR es `HOST:PUERTO`, por ejemplo `10.1.0.5:8006`. Es la única salida que necesita,
o el puerto de su relay. No usa internet.

| Comando | Qué hace |
|---|---|
| `status` | Estado, conexión y configuración |
| `install` | Con el alta ya hecha: instala el servicio, o lo actualiza |
| `uninstall` | Quita el servicio; conserva el alta y los datos |
| `server HOST:PUERTO` | Cambia la dirección del servidor, sin repetir el alta |
| `redes RED[,RED...]` | Cambia qué redes puede medir |
| `relay IP:PUERTO` / `relay no` | Otros colectores salen por este |
| `salida RELAY[,...]` / `salida directo` | Este sale a través de otro |

Los que cambian la configuración reinician el servicio. Una vez instalado se pueden
ejecutar desde cualquier copia, o desde la del servicio:
`C:\Program Files\IPControllerCollector\collector.exe` o
`sudo ipcontroller-collector status`.

**Para probarlo sin instalar:** `alta` con los mismos datos que `install`, y después
`run`, que funciona mientras la consola esté abierta. `correr`, el nombre anterior,
sigue andando.

### Carpeta de datos

`C:\ProgramData\IPControllerCollector` o `/var/lib/ipcontroller-collector`; se cambia
con `--dir CARPETA` en cada comando. Solo la pueden leer el servicio, los
administradores y quien hizo el alta.

| Archivo | Contenido |
|---|---|
| `identidad.json` | Servidor, huella y **clave privada**. No copiarlo a otro equipo: dar de alta uno nuevo |
| `redes.txt` | Redes que puede medir. Se cambia con `redes` |
| `salida.txt` | Por dónde llega al servidor. Sin el archivo, directo |
| `relay.txt` | Dónde escucha a otros colectores. Sin el archivo, no es relay |
| `estado.json` | Si está conectado; lo muestra `status` |
| `memoria.json` | Última configuración, para medir aunque arranque sin conexión |
| `collector.log` | Registro de actividad (ver abajo) |
| `pendientes\` | Mediciones que el servidor no confirmó |

### Registro

`collector.log` anota todo lo que el colector manda a la red, para saber si un
tráfico salió de él: cada escaneo o ping pedido desde la web, con quién lo pidió, las
direcciones y los puertos, y cada ronda de monitoreo. Los pedidos se ven también en
la consola; las rondas, solo en el archivo.

- Las horas son UTC (terminan en `Z`) y salen del reloj del equipo.
- Las direcciones de una ronda son las del último `Monitoreo cada ... de:`.
- Al llegar a 10 MB pasa a `collector.log.1`; se conservan 5 anteriores.

Al conectarse informa a la web su nombre, sistema operativo y las IP desde las que
llega al servidor y a sus redes.

### Varios en una ubicación

En la web se elige qué mide cada uno: toda la ubicación, ser respaldo de ella, o
algunas subredes (como principal o respaldo). El respaldo empieza a medir cuando
el principal lleva 90 segundos sin conexión, así que tiene que llegar a las mismas
redes y tenerlas en `redes.txt`. Cada equipo se da de alta con su propio código.

### A través de otro colector (relay)

Para un equipo que no llega al servidor pero sí a otro colector que llega. Hacen
falta los dos permisos, el del equipo y el de la web. En el ejemplo, Norte llega al
servidor y Sur no; los dos con la 0.6 o superior.

La página **Colectores** guía los pasos y arma los comandos: **Usar como relay** en
Norte, y **A través de otro colector** al crear o editar Sur. En detalle:

1. **En Norte**, ya dado de alta, indicar en qué IP propia escuchar:

   ```bat
   .\collector.exe relay 10.20.0.5:8007
   ```

   Muestra el texto para salir por él, `HUELLA@10.20.0.5:8007`. `collector.log` tiene que decir `Relay: escucha en
   10.20.0.5:8007`. Permitir ese puerto de entrada
   en su firewall, solo desde Sur (`10.20.0.9` en el ejemplo):

   ```bat
   netsh advfirewall firewall add rule name="Colector relay" dir=in action=allow protocol=TCP localport=8007 remoteip=10.20.0.9
   ```

2. **En la web**, crear Sur, elegir **A través de otro colector** y marcar Norte. El
   comando de alta ya incluye `--via HUELLA@10.20.0.5:8007`. SERVIDOR se deja como está aunque desde Sur no se
   llegue.
3. **En Sur**, ejecutar ese comando.

Si Sur ya estaba dado de alta: marcar Norte en la web, ejecutar en Sur el comando que
muestra (`collector salida HUELLA@10.20.0.5:8007`). Se vuelve a ver con **ver comando**, en la columna Estado.

- **Varias salidas:** `--via` y `salida` aceptan una lista que se prueba en orden, por
  ejemplo `HUELLA1@10.20.0.5:8007,HUELLA2@10.20.0.6:8007,directo`. Se elige al
  conectar: no vuelve a la primera hasta que se corte la que está usando.
- **En cadena:** Sur también puede ser relay de otro. Hasta 4 colectores.
- **Seguridad:** Sur nunca se conecta con el servidor. Norte interpreta cada mensaje y
  repite solo los que conoce. Ve los datos de Sur, pero no puede modificarlos: van
  firmados. Qué cubre y qué no: `../DISENO.md`, sección 3.
- **Si se repite el alta de Norte** cambia su huella: copiar la nueva y ejecutar
  `collector salida` en Sur.
- **Para actualizar,** primero el servidor, después Norte y al final Sur: Norte no
  repite mensajes de una versión más nueva que la suya.
- **Para dejar de ser relay:** `collector relay no`.

`collector.log` anota en el relay quién se conecta, desde dónde, los pedidos que se le
hacen a los de atrás y los rechazos.

### Pausar

En la web, sin tocar el equipo. Sirve con cualquier versión:

- **Pausar** (en la lista): no mide ni escanea y no genera alertas. Sigue conectado, así
  que se reanuda desde la web. Si hay un respaldo, toma su lugar.
- **Pausar el relay** (en *Relay activo*): los que salen por él quedan "Sin ruta", salvo
  que tengan otra salida. Siguen midiendo y lo envían al reanudar.

**Eliminar** además lo deja sin nada que medir. Si en ese momento no está conectado, se
entera al volver (0.7 o superior), salvo que salga por un relay: el relay ya no lo deja
pasar y sigue midiendo hasta que se lo detiene en el equipo.

Para apagar el programa: `Stop-Service IPControllerCollector` en Windows o
`sudo systemctl stop ipcontroller-collector` en Linux. Vuelve al reiniciar el equipo;
para que no vuelva, `uninstall`.

### Actualizar

Ejecutar `install` con el ejecutable nuevo: reemplaza el del servicio y lo reinicia. El
alta y las mediciones pendientes se conservan. Si todavía se usa en una consola,
cerrarla antes: `install` lo pasa a servicio sin repetir el alta.

Si el servidor cambia de puerto o de dirección: `server HOST:PUERTO`.

**Orden:** servidor, relays y al final los demás. Un colector viejo funciona con un
servidor nuevo, pero la 0.6 no funciona con un servidor anterior.

| Desde | Suma |
|---|---|
| 0.3 | Ping y escaneo de red a pedido |
| 0.4 | Escaneo de puertos TCP |
| 0.5 | `collector.log` y datos del equipo |
| 0.6 | Relay y mensajes firmados |
| 0.7 | Servicio y asistente |

### Sin conexión

Sigue midiendo y guarda cada ronda en disco. Al volver las envía con su hora real:
completan el historial sin generar alertas viejas. Hasta 200 MB; después descarta
las más viejas. Reintenta con esperas crecientes: tras un corte largo puede tardar
hasta un minuto y medio en reconectarse.

### Problemas comunes

| Mensaje | Causa |
|---|---|
| `la huella del servidor no es la esperada` | Es otro servidor, un proxy inspecciona TLS, o se cambió la clave del certificado (repetir el alta) |
| `Codigo invalido, usado o vencido` | Pedir otro con **Código nuevo** |
| `Colector no autorizado` | Se eliminó en la web o se dio de alta otro equipo en su lugar |
| `este relay no lo tiene autorizado` | Falta marcarlo en la web, o se acaba de marcar: esperar 20 segundos |
| `relay ...: la clave no es la esperada` | Es otro equipo, o se repitió el alta del relay: copiar su dirección nueva y usar `collector salida` |
| `relay ...: no se pudo conectar` | El relay no está corriendo, o su firewall no permite el puerto |
| `relay ...: no llega al servidor` | El problema está entre el relay y el servidor |
| `Se conecto otro equipo con la misma identidad` | La carpeta de datos está copiada en dos equipos |

## Compilar

La versión de Rust se fija en `rust-toolchain.toml` y no cambia la del equipo.

| En | Requiere | Comando | Genera en `dist` |
|---|---|---|---|
| Windows | rustup, Build Tools de Visual Studio (C++) | `compilar.bat` | `collector.exe`, `collector-server2012.exe` |
| Linux | rustup, `musl-tools` | `sh compilar.sh` | `collector-linux` |

Sin compilar: en GitHub, **Actions → CI →** la corrida **→ Artifacts** están
`colector-Windows` (los dos `.exe`) y `colector-Linux`, ya probados. Hay que iniciar
sesión y se borran a los 90 días.

Tests: `cargo test -- --include-ignored`. Sin esa opción se saltea el ping real,
que necesita permisos.

## Permisos para el ping

Usa sockets ICMP, no `ping` ni la API de ping de Windows.

El servicio no corre como SYSTEM ni root, sino con una cuenta propia que solo puede
escribir en su carpeta de datos: `NT SERVICE\IPControllerCollector` en Windows e
`ipcontroller-collector` en Linux, con `CAP_NET_RAW` y `CAP_NET_BIND_SERVICE`.

- **Windows:** Microsoft documenta que el ping exige ser administrador, pero en los
  Windows actuales no hizo falta. Si en alguno no funciona, `install` lo detecta y
  ofrece usar SYSTEM (`install --sistema`).
- **Linux, sin el servicio:** muchas distribuciones ya lo permiten a cualquier usuario.
  Si dice `falta permiso`: `sudo setcap cap_net_raw+ep collector-linux`.

## Probar en Server 2012

Copiar `dist\collector-server2012.exe`. No necesita instalación ni runtime
de Visual C++. Abrir la consola **como administrador**.

1. `ver`, para registrar la versión: 6.2 es 2012 y 6.3 es 2012 R2.
2. Ping a un equipo encendido y a una IP libre:

   ```bat
   collector-server2012.exe ping 192.168.1.10 192.168.1.250
   ```

   Se espera `responde` en el primero y `sin respuesta` en el segundo. Si el
   primero no responde pero `ping` sí, revisar el firewall.
3. Instalarlo con el comando de la web. Si dice que el ping no funciona con la cuenta
   limitada, aceptar la del sistema y **anotarlo**. En la web tiene que figurar
   **Conectado**, y sus equipos, con estado en Monitoreo.
4. Desconectar la red 10 minutos y volver a conectarla. El
   historial no debe tener huecos ni aparecer alertas falsas.

En Linux es igual con `./collector-linux`, después de `chmod +x collector-linux`.

Si falla la conexión, `collector tls SERVIDOR` prueba solo el TLS: muestra la
huella recibida y termina con error a propósito. Con `--huella HUELLA` la verifica.
La correcta se obtiene **en el servidor**; es de la clave pública, así que no
coincide con la del certificado que muestra `certutil`:

```sh
openssl x509 -in server.crt -pubkey -noout | openssl pkey -pubin -outform der | openssl dgst -sha256
```

Códigos de salida: 0 bien, 1 algo falló, 2 argumentos inválidos.

## Límites actuales

- Solo IPv4, y solo x86_64 (no ARM).
- No distingue "inaccesible" de "sin respuesta": en los dos casos no contestó.
- Con la huella fijada no se mira el vencimiento del certificado.
