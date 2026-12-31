//! Colector: mide los equipos de una planta con ping y manda los resultados al
//! servidor, por una conexión que abre él. El mismo código corre en Windows y
//! en Linux.

#![forbid(unsafe_code)]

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
mod tls;

use std::net::Ipv4Addr;
use std::path::Path;
use std::process::ExitCode;
use std::time::Duration;

use aws_lc_rs::signature::KeyPair;

use carpeta::Carpeta;
use conexion::separar_destino;
use salida::Salidas;

const AYUDA: &str = "\
Uso:
  collector alta HOST:PUERTO --codigo CODIGO --redes RED[,RED...]
                 [--via RELAY[,RELAY...]] [--dir CARPETA]
  collector correr [--dir CARPETA]

Si este equipo no llega al servidor, puede salir por otro colector:
  collector relay IP:PUERTO [--dir CARPETA]     en el que sí llega: dónde escuchar
  collector relay no [--dir CARPETA]            deja de ser relay
  collector salida RELAY[,RELAY...] [--dir CARPETA]   en el que no llega, ya dado de alta

RELAY es el texto HUELLA@IP:PUERTO que muestran la web y 'collector relay', o
'directo'; se prueban en orden. Además hay que autorizarlo en la web. Reiniciar
'correr' después de cambiarlos.

El código lo da la página Colectores de la web y se usa una sola vez. Solo se
miden equipos de las redes indicadas (ej. 10.20.0.0/16,192.168.1.0/24).

Diagnóstico:
  collector ping IP [IP...]
  collector tls HOST:PUERTO [--huella SHA256]

Sin --huella, 'tls' solo muestra la huella del servidor y termina con error.
Salida: 0 = todo bien, 1 = algo falló, 2 = argumentos inválidos.";

const TIMEOUT_PING: Duration = Duration::from_secs(2);
const TIMEOUT_TLS: Duration = Duration::from_secs(10);

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(String::as_str).collect();

    let por_defecto = Carpeta::por_defecto();
    let (args, dir) = match args.as_slice() {
        [resto @ .., "--dir", dir] => (resto, Path::new(dir)),
        todos => (todos, por_defecto.as_path()),
    };

    let resultado = match args {
        ["alta", servidor, "--codigo", codigo, "--redes", redes] => {
            comando_alta(servidor, codigo, redes, "directo", dir)
        }
        [
            "alta",
            servidor,
            "--codigo",
            codigo,
            "--redes",
            redes,
            "--via",
            via,
        ] => comando_alta(servidor, codigo, redes, via, dir),
        ["relay", direccion] => comando_relay(direccion, dir),
        ["salida", salidas] => comando_salida(salidas, dir),
        ["correr"] => comando_correr(dir),
        ["ping", ips @ ..] if !ips.is_empty() => comando_ping(ips),
        ["tls", destino] => comando_tls(destino, None),
        ["tls", destino, "--huella", huella] => comando_tls(destino, Some(huella)),
        _ => Err(AYUDA.to_string()),
    };

    match resultado {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::from(1),
        Err(mensaje) => {
            eprintln!("{mensaje}");
            ExitCode::from(2)
        }
    }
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

fn comando_alta(
    servidor: &str,
    texto: &str,
    redes: &str,
    via: &str,
    ruta: &Path,
) -> Result<bool, String> {
    let codigo = codigo::leer(texto)?;
    separar_destino(servidor)?;
    redes::Redes::leer(redes)?;
    let salidas = Salidas::leer(via)?;
    encabezado();
    // Antes de gastar el código, comprobar que se va a poder guardar.
    let resultado = Carpeta::crear(ruta).and_then(|carpeta| {
        carpeta.guardar_redes(redes)?;
        carpeta.guardar_salidas(&salidas)?;
        let (identidad, nombre) =
            conexion::alta(servidor, &salidas, &codigo).map_err(|e| e.to_string())?;
        carpeta.guardar_identidad(&identidad)?;
        Ok(nombre)
    });
    match resultado {
        Ok(nombre) => {
            println!("Alta completa: este equipo es el colector '{nombre}'");
            println!("Datos en {}", ruta.display());
            Ok(true)
        }
        Err(e) => {
            println!("No se pudo dar de alta: {e}");
            Ok(false)
        }
    }
}

fn comando_relay(direccion: &str, ruta: &Path) -> Result<bool, String> {
    let direccion = match direccion {
        "no" => None,
        texto => Some(relay::leer_direccion(texto)?),
    };
    let carpeta = Carpeta::abrir(ruta);
    let clave = carpeta.identidad().and_then(|identidad| identidad.clave());
    Ok(informar(clave.and_then(|clave| {
        match direccion {
            Some(direccion) => carpeta.guardar_relay(direccion).map(|()| {
                let publica = clave.public_key().as_ref();
                format!(
                    "Relay activado. Para salir por acá, en el otro equipo se usa:\n  {}\n\
                 Falta autorizarlo en la web y permitir el puerto en el firewall de este equipo.",
                    salida::texto_de_relay(&direccion.to_string(), publica)
                )
            }),
            None => carpeta
                .quitar_relay()
                .map(|()| "Este equipo deja de ser relay.".into()),
        }
    })))
}

fn comando_salida(texto: &str, ruta: &Path) -> Result<bool, String> {
    let salidas = Salidas::leer(texto)?;
    let carpeta = Carpeta::abrir(ruta);
    let guardado = carpeta
        .identidad()
        .and_then(|_| carpeta.guardar_salidas(&salidas));
    Ok(informar(guardado.map(|()| format!("Salida: {salidas}"))))
}

fn informar(resultado: Result<String, String>) -> bool {
    match &resultado {
        Ok(exito) => println!("{exito}\nReiniciar el colector para que tome el cambio."),
        Err(e) => println!("{e}"),
    }
    resultado.is_ok()
}

fn comando_correr(ruta: &Path) -> Result<bool, String> {
    if let Err(e) = correr::correr(ruta) {
        eprintln!("{e}");
    }
    Ok(false)
}
