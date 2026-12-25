# Colector (versión mínima)

Comprueba en un equipo real lo que más dudas daba del diseño (`../DISENO.md`):
hacer ping y conectarse por TLS 1.3 a un servidor cuyo
certificado está fijado. El mismo código corre en Windows y Linux. Todavía no tiene alta, WebSocket ni servicio.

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

- **Windows:** correr como administrador; el servicio correrá como LocalSystem.
  Es lo que documenta Microsoft, aunque en un Windows 10 de prueba no hizo falta.
- **Linux:** muchas distribuciones ya lo permiten a cualquier usuario. Si dice
  `falta permiso`: `sudo setcap cap_net_raw+ep collector-linux`.

## Probar en Server 2012

Copiar `dist\collector-server2012.exe`. No necesita instalación ni runtime
de Visual C++. Abrir la consola **como administrador**.

1. Ping a un equipo encendido y a una IP libre:

   ```bat
   collector-server2012.exe ping 192.168.1.10 192.168.1.250
   ```

   Se espera `responde` en el primero y `sin respuesta` en el segundo. Si el
   primero no responde pero `ping` sí, revisar el firewall. Correr también `ver`
   para registrar la versión: 6.2 es 2012 y 6.3 es 2012 R2.

2. TLS contra el backend de IP Controller con HTTPS:

   ```bat
   collector-server2012.exe tls SERVIDOR:8006
   ```

   Muestra la huella y termina con error a propósito. Obtener la huella **en el
   servidor**, con el certificado configurado en `ssl_certfile`:

   ```bat
   certutil -dump server.crt
   ```

   Comparar con "Hash de cert(sha256)" y repetir:

   ```bat
   collector-server2012.exe tls SERVIDOR:8006 --huella HUELLA
   ```

   Se espera `Huella verificada` y una línea `HTTP/1.1 ...`. Cualquier código
   HTTP sirve, incluso 404: prueba que los datos van y vuelven.

## Probar en Linux

```sh
chmod +x collector-linux
./collector-linux ping 192.168.1.10 192.168.1.250
./collector-linux tls SERVIDOR:8006
```

Códigos de salida: 0 bien, 1 algo falló, 2 argumentos inválidos.

## Límites actuales

- Solo IPv4, y solo x86_64 (no ARM).
- No distingue "inaccesible" de "sin respuesta": en los dos casos no contestó.
- Con la huella fijada no se mira el vencimiento del certificado, y al
  regenerarlo hay que actualizarla. Para el servidor en internet, que renueva
  certificados seguido, habrá que aceptar una CA.
