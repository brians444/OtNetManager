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
| `memoria.json` | Última configuración, para medir aunque arranque sin conexión |
| `pendientes\` | Mediciones que el servidor no confirmó |

### Varios en una ubicación

En la web se elige qué mide cada uno: toda la ubicación, ser respaldo de ella, o
algunas subredes (como principal o respaldo). El respaldo empieza a medir cuando
el principal lleva 90 segundos sin conexión, así que tiene que llegar a las mismas
redes y tenerlas en `redes.txt`. Cada equipo se da de alta con su propio código.

### Actualizar

Cerrar `correr`, reemplazar el ejecutable y volver a abrirlo: el alta y las
mediciones pendientes se conservan. Desde la 0.3 hace ping y escaneo a pedido.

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
| `Se conecto otro equipo con la misma identidad` | La carpeta de datos está copiada en dos equipos |

## Compilar

La versión de Rust se fija en `rust-toolchain.toml` y no cambia la del equipo.

| En | Requiere | Comando | Genera en `dist` |
|---|---|---|---|
| Windows | rustup, Build Tools de Visual Studio (C++) | `compilar.bat` | `collector.exe`, `collector-server2012.exe` |
| Linux | rustup, `musl-tools` | `sh compilar.sh` | `collector-linux` |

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
