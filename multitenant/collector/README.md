# Colector

Programa chico que se instala en la red de cada planta: hace ping a los equipos y
manda los resultados al servidor por una conexión que abre él. En la planta no se
abre ningún puerto. El mismo código corre en Windows y Linux. Diseño completo en
`../DISENO.md`.

Todavía no se instala como servicio: `correr` funciona mientras la consola esté
abierta.

## Usar

1. En la web, **Colectores → Nuevo colector**. Muestra el comando de alta con un
   código que sirve una vez y vence en 1 hora. El servidor necesita HTTPS (ver
   `../backend/README.md`).
2. En el equipo de la planta, como administrador, ejecutar ese comando (en Server
   2012, con `collector-server2012.exe`):

   ```bat
   .\collector.exe alta SERVIDOR:8006 --codigo XXXX-... --redes "10.20.0.0/16,192.168.1.0/24"
   ```

3. Dejarlo corriendo:

   ```bat
   .\collector.exe correr
   ```

La única salida que necesita es hacia el puerto del servidor. No usa internet.

### Carpeta de datos

`C:\ProgramData\IPControllerCollector` o `/var/lib/ipcontroller-collector`; se cambia
con `--dir CARPETA` al final de los dos comandos. Solo la pueden leer SYSTEM, los
administradores y quien hizo el alta (en Linux, su dueño).

| Archivo | Contenido |
|---|---|
| `identidad.json` | Servidor, huella y **clave privada**. No copiarlo a otro equipo: dar de alta uno nuevo |
| `redes.txt` | Redes que puede medir. Se edita a mano y se reinicia el colector |
| `salida.txt` | Por dónde llega al servidor. Sin el archivo, directo |
| `relay.txt` | Dónde escucha a otros colectores. Sin el archivo, no es relay |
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

1. **En Norte**, ya dado de alta, indicar en qué IP propia escuchar y reiniciar
   `correr`:

   ```bat
   .\collector.exe relay 10.20.0.5:8007
   ```

   Muestra el texto para salir por él, `HUELLA@10.20.0.5:8007`, y al reiniciar tiene que
   decir `Relay: escucha en 10.20.0.5:8007`. Permitir ese puerto de entrada
   en su firewall, solo desde Sur (`10.20.0.9` en el ejemplo):

   ```bat
   netsh advfirewall firewall add rule name="Colector relay" dir=in action=allow protocol=TCP localport=8007 remoteip=10.20.0.9
   ```

2. **En la web**, crear Sur y marcar Norte en **Sale a través de**. El comando de alta
   ya incluye `--via HUELLA@10.20.0.5:8007`. SERVIDOR se deja como está aunque desde Sur no se
   llegue.
3. **En Sur**, ejecutar ese comando y `correr`.

Si Sur ya estaba dado de alta: marcar Norte en la web, ejecutar en Sur
`collector salida HUELLA@10.20.0.5:8007` y reiniciar `correr`.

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
- **Para dejar de ser relay:** `collector relay no` y reiniciar.

`collector.log` anota en el relay quién se conecta, desde dónde, los pedidos que se le
hacen a los de atrás y los rechazos.

### Actualizar

Cerrar `correr`, reemplazar el ejecutable y volver a abrirlo: el alta y las
mediciones pendientes se conservan. Desde la 0.3 hace ping y escaneo de red a pedido; desde la 0.4, escaneo de
puertos TCP; desde la 0.5, `collector.log`; desde la 0.6, relay. Hacia una versión nueva del servidor no
hace falta actualizarlo enseguida: lo anterior sigue funcionando. Al revés no: la 0.6
necesita el servidor actualizado.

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

- **Windows:** correr como administrador; el servicio (etapa 5) correrá como LocalSystem.
  Es lo que documenta Microsoft, aunque en un Windows 10 de prueba no hizo falta.
- **Linux:** muchas distribuciones ya lo permiten a cualquier usuario. Si dice
  `falta permiso`: `sudo setcap cap_net_raw+ep collector-linux`.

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
3. Hacer el alta y `correr`, como arriba. En la web tiene que figurar
   **Conectado**, y sus equipos, con estado en Monitoreo.
4. Desconectar la red 10 minutos con `correr` abierto y volver a conectarla. El
   historial no debe tener huecos ni aparecer alertas falsas.

En Linux es igual con `./collector-linux`, después de `chmod +x collector-linux`.

Si falla la conexión, `collector tls SERVIDOR:8006` prueba solo el TLS: muestra la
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
