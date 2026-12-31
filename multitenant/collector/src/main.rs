//! Colector: mide los equipos de una planta con ping y manda los resultados al
//! servidor, por una conexión que abre él. El mismo código corre en Windows y
//! en Linux.

#![forbid(unsafe_code)]

mod acciones;
mod asistente;
mod carpeta;
mod codigo;
mod cola;
mod conexion;
mod correr;
mod enlace;
mod equipo;
mod medidor;
mod ping;
mod protocolo;
mod puertos;
mod redes;
mod registro;
mod relay;
mod reloj;
mod salida;
mod servicio;
mod tls;

use std::io::IsTerminal;
use std::net::Ipv4Addr;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::Duration;

use acciones::{Alta, Instalacion};
use carpeta::Carpeta;
use conexion::separar_destino;
use servicio::Cuenta;

const AYUDA: &str = "\
Uso (como administrador, o con sudo):
  collector                    asistente: instalar y configurar con un menú
  collector install SERVIDOR --codigo CODIGO --redes RED[,RED...] [--via RELAY[,...]]
                               alta e instalación como servicio, todo junto
  collector install            instala o actualiza el servicio; el alta ya está hecha
  collector uninstall          quita el servicio y conserva los datos
  collector status             cómo está y con qué configuración

Configurar uno ya dado de alta (reinicia el servicio solo):
  collector server SERVIDOR    cambia la dirección del servidor
  collector redes RED[,RED...] cambia qué redes puede medir
  collector relay IP:PUERTO    otros colectores pueden salir por este ('no' lo desactiva)
  collector salida RELAY[,...] este sale a través de otro, o 'directo'

Sin servicio:
  collector alta SERVIDOR --codigo CODIGO --redes RED[,RED...] [--via RELAY[,...]]
  collector run                funciona mientras la consola esté abierta

SERVIDOR es HOST:PUERTO. El código lo da la página Colectores de la web y se usa una sola vez. Solo se miden equipos de las redes
indicadas (ej. 10.20.0.0/16,192.168.1.0/24). RELAY es el texto HUELLA@IP:PUERTO que
muestra la web; además hay que autorizarlo ahí.

Diagnóstico:
  collector ping IP [IP...]
  collector tls SERVIDOR [--huella SHA256]

Opciones:
  --dir CARPETA   usar otra carpeta de datos
  --sistema       con 'install': correr como SYSTEM o root, si el ping no funciona
                  con la cuenta limitada
Salida: 0 = todo bien, 1 = algo falló, 2 = argumentos inválidos.";

const TIMEOUT_PING: Duration = Duration::from_secs(2);
const TIMEOUT_TLS: Duration = Duration::from_secs(10);

/// Argumentos ya separados. Las opciones pueden ir en cualquier lugar.
#[derive(Debug, Default, PartialEq)]
struct Argumentos {
    comando: Vec<String>,
    codigo: Option<String>,
    redes: Option<String>,
    via: Option<String>,
    huella: Option<String>,
    dir: Option<String>,
    sistema: bool,
}

impl Argumentos {
    fn leer(args: impl IntoIterator<Item = String>) -> Result<Self, String> {
        let mut leidos = Argumentos::default();
        let mut args = args.into_iter();
        while let Some(arg) = args.next() {
            let opcion = match arg.as_str() {
                "--codigo" => &mut leidos.codigo,
                "--redes" => &mut leidos.redes,
                "--via" => &mut leidos.via,
                "--huella" => &mut leidos.huella,
                "--dir" => &mut leidos.dir,
                "--sistema" => {
                    leidos.sistema = true;
                    continue;
                }
                otra if otra.starts_with("--") && otra != "--help" => {
                    return Err(format!("Opción desconocida: {otra}\n\n{AYUDA}"));
                }
                _ => {
                    leidos.comando.push(arg);
                    continue;
                }
            };
            *opcion = Some(args.next().ok_or(format!("Falta el valor de {arg}"))?);
        }
        Ok(leidos)
    }

    fn alta(&self, servidor: &str) -> Result<Alta, String> {
        let falta = |opcion| format!("Falta {opcion}\n\n{AYUDA}");
        Alta::leer(
            servidor,
            self.codigo.as_deref().ok_or_else(|| falta("--codigo"))?,
            self.redes.as_deref().ok_or_else(|| falta("--redes"))?,
            self.via.as_deref(),
        )
    }
}

fn main() -> ExitCode {
    match Argumentos::leer(std::env::args().skip(1)).and_then(|args| despachar(&args)) {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::from(1),
        Err(mensaje) => {
            eprintln!("{mensaje}");
            ExitCode::from(2)
        }
    }
}

/// `Err` es un argumento inválido; `Ok(false)`, algo que falló al hacerlo.
fn despachar(args: &Argumentos) -> Result<bool, String> {
    // Completa: el servicio no arranca en la carpeta actual
    let dir = args
        .dir
        .as_ref()
        .map_or_else(Carpeta::por_defecto, PathBuf::from);
    let dir = std::path::absolute(&dir).map_err(|e| format!("--dir: {e}"))?;
    let dir = dir.as_path();
    let comando: Vec<&str> = args.comando.iter().map(String::as_str).collect();
    let cuenta = if args.sistema {
        Cuenta::Sistema
    } else {
        Cuenta::Propia
    };
    match comando.as_slice() {
        [] if std::io::stdin().is_terminal() => Ok(asistente::iniciar(dir)),
        ["install"] if args.codigo.is_none() => Ok(comando_instalar(dir, None, cuenta)),
        ["install", servidor] => Ok(comando_instalar(dir, Some(args.alta(servidor)?), cuenta)),
        ["uninstall"] => Ok(informar(acciones::desinstalar(dir))),
        ["status"] => {
            encabezado();
            println!("{}", acciones::resumen(dir));
            Ok(true)
        }
        ["alta", servidor] => {
            let alta = args.alta(servidor)?;
            encabezado();
            Ok(informar(acciones::dar_de_alta(dir, &alta)))
        }
        ["server", servidor] => {
            separar_destino(servidor)?;
            Ok(informar(acciones::cambiar_servidor(dir, servidor)))
        }
        ["redes", redes] => {
            redes::Redes::leer(redes)?;
            Ok(informar(acciones::cambiar_redes(dir, redes)))
        }
        ["relay", direccion] => {
            if *direccion != "no" {
                relay::leer_direccion(direccion)?;
            }
            Ok(informar(acciones::cambiar_relay(dir, direccion)))
        }
        ["salida", salidas] => {
            salida::Salidas::leer(salidas)?;
            Ok(informar(acciones::cambiar_salida(dir, salidas)))
        }
        // 'correr' es el nombre que tenía hasta la 0.6
        ["run" | "correr"] => comando_correr(dir),
        #[cfg(windows)]
        ["service"] => servicio::atender(dir).map(|()| true),
        ["ping", ips @ ..] if !ips.is_empty() => comando_ping(ips),
        ["tls", destino] => comando_tls(destino, args.huella.as_deref()),
        _ => Err(AYUDA.to_string()),
    }
}

fn informar(resultado: Result<String, String>) -> bool {
    match &resultado {
        Ok(texto) | Err(texto) => println!("{texto}"),
    }
    resultado.is_ok()
}

fn comando_instalar(dir: &Path, alta: Option<Alta>, cuenta: Cuenta) -> bool {
    encabezado();
    let mut resultado = acciones::instalar(dir, alta.as_ref(), cuenta);
    if let Ok(Instalacion::SinPing(motivo)) = &resultado
        && cuenta == Cuenta::Propia
    {
        println!(
            "En este sistema el ping no funciona con la cuenta limitada del servicio ({motivo})."
        );
        if !asistente::confirmar("¿Usar la cuenta del sistema (SYSTEM o root)?") {
            println!("Para usarla: install --sistema");
            return false;
        }
        resultado = acciones::instalar(dir, None, Cuenta::Sistema);
    }
    informar(resultado.and_then(|instalacion| match instalacion {
        Instalacion::Lista(texto) => Ok(texto),
        Instalacion::SinPing(motivo) => Err(format!("El servicio no puede hacer ping: {motivo}")),
    }))
}

fn encabezado() {
    println!(
        "collector {} | {} {}",
        env!("CARGO_PKG_VERSION"),
        std::env::consts::OS,
        std::env::consts::ARCH
    );
}

/// `Ok(true)` si respondieron todas las IPs.
fn comando_ping(textos: &[&str]) -> Result<bool, String> {
    let ips = textos
        .iter()
        .map(|t| t.parse().map_err(|_| format!("IPv4 inválida: {t}")))
        .collect::<Result<Vec<Ipv4Addr>, String>>()?;

    encabezado();
    let resultados = match ping::ping(&ips, TIMEOUT_PING) {
        Ok(resultados) => resultados,
        Err(e) => {
            println!("No se pudo hacer ping: {e}");
            return Ok(false);
        }
    };
    for (ip, resultado) in ips.iter().zip(&resultados) {
        match resultado {
            ping::Resultado::Responde(t) => {
                println!("{ip}: responde, {:.1} ms", t.as_secs_f64() * 1000.0)
            }
            ping::Resultado::SinRespuesta => println!("{ip}: sin respuesta"),
            ping::Resultado::NoEnviado(e) => println!("{ip}: no se pudo enviar ({e})"),
        }
    }
    Ok(resultados
        .iter()
        .all(|r| matches!(r, ping::Resultado::Responde(_))))
}

/// `Ok(true)` si la huella coincide y el servidor contestó dentro del túnel.
fn comando_tls(destino: &str, huella: Option<&str>) -> Result<bool, String> {
    let (host, puerto) = separar_destino(destino)?;
    let esperada = huella.map(tls::leer_huella).transpose()?;

    encabezado();
    match tls::probar(&host, puerto, esperada.as_ref(), TIMEOUT_TLS) {
        Ok(info) => {
            println!("TLS: {} | {}", info.version, info.cifrado);
            println!("Huella verificada");
            println!("Respuesta del servidor: {}", info.respuesta);
            Ok(true)
        }
        Err(tls::Error::Huella { recibida }) => {
            println!("Huella del servidor: {recibida}");
            println!(
                "{}",
                if esperada.is_some() {
                    "NO COINCIDE con la esperada: conexión rechazada"
                } else {
                    "Compararla con la del servidor y repetir con --huella"
                }
            );
            Ok(false)
        }
        Err(tls::Error::Otro(e)) => {
            println!("Falló la conexión: {e}");
            Ok(false)
        }
    }
}

fn comando_correr(ruta: &Path) -> Result<bool, String> {
    if let Err(e) = correr::correr(ruta) {
        eprintln!("{e}");
    }
    Ok(false)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn leer(texto: &str) -> Result<Argumentos, String> {
        Argumentos::leer(texto.split_whitespace().map(String::from))
    }

    #[test]
    fn opciones_en_cualquier_lugar() {
        let args = leer("--dir /x install srv --redes 10.0.0.0/8 --codigo AB --sistema").unwrap();
        assert_eq!(args.comando, ["install", "srv"]);
        assert_eq!(args.dir.as_deref(), Some("/x"));
        assert_eq!(args.redes.as_deref(), Some("10.0.0.0/8"));
        assert_eq!(args.codigo.as_deref(), Some("AB"));
        assert!(args.sistema);
        assert!(leer("install srv --codigo").is_err());
        assert!(leer("install srv --otra 1").is_err());
    }

    #[test]
    fn argumentos_invalidos() {
        // Se rechazan antes de tocar nada
        for texto in [
            "otro",
            "alta srv --redes 10.0.0.0/8",
            "install srv --codigo AB --redes 10.0.0.0/8",
            "relay 0.0.0.0:443",
            "server https://srv",
            "server srv",
            "redes 10.0.0.0/40",
            "salida cualquiera",
            "ping",
        ] {
            assert!(despachar(&leer(texto).unwrap()).is_err(), "{texto}");
        }
    }
}
