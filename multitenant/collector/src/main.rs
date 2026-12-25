//! Colector mínimo: comprueba en un equipo real que funcionan el ping y la
//! conexión TLS 1.3 con el certificado del servidor fijado. El mismo código
//! corre en Windows y en Linux.

#![forbid(unsafe_code)]

mod ping;
mod tls;

use std::net::Ipv4Addr;
use std::process::ExitCode;
use std::time::Duration;

const AYUDA: &str = "\
Uso:
  collector ping IP [IP...]
  collector tls HOST:PUERTO [--huella SHA256]

Sin --huella, 'tls' solo muestra la huella del servidor y termina con error.
Salida: 0 = todo bien, 1 = algo falló, 2 = argumentos inválidos.";

const TIMEOUT_PING: Duration = Duration::from_secs(2);
const TIMEOUT_TLS: Duration = Duration::from_secs(10);

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(String::as_str).collect();

    let resultado = match args.as_slice() {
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
    match tls::probar(&host, puerto, esperada, TIMEOUT_TLS) {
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

fn separar_destino(destino: &str) -> Result<(String, u16), String> {
    let error = || format!("Se esperaba HOST:PUERTO, no '{destino}'");
    let (host, puerto) = destino.rsplit_once(':').ok_or_else(error)?;
    if host.is_empty() || host.contains(['/', ':']) {
        return Err(error());
    }
    Ok((host.to_string(), puerto.parse().map_err(|_| error())?))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn destino() {
        assert_eq!(
            separar_destino("srv.local:8006"),
            Ok(("srv.local".into(), 8006))
        );
        for malo in ["srv", "srv:", ":443", "srv:99999", "https://srv:443"] {
            assert!(separar_destino(malo).is_err(), "{malo}");
        }
    }
}
