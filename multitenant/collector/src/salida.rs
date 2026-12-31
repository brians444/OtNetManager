//! Por dónde sale este colector hacia el servidor: directo o a través de otro
//! colector (relay). El que se conecta a un relay solo prueba quién es: no puede
//! pedir un destino. Después de eso el relay es un cable: el TLS es con el servidor.

use std::fmt;
use std::io::{self, Read, Write};
use std::net::TcpStream;
use std::time::{Duration, Instant};

use aws_lc_rs::digest;
use aws_lc_rs::hmac;
use aws_lc_rs::signature::Ed25519KeyPair;
use serde::{Deserialize, Serialize, de::DeserializeOwned};

use crate::carpeta::Identidad;
use crate::codigo::Codigo;
use crate::conexion::separar_destino;
use crate::protocolo::{a_hex, de_hex, firma_relay};
use crate::tls::{self, Huella, conectar_tcp};

/// Colectores en cadena, como mucho. El servidor no autoriza cadenas más largas
/// ni en círculo (`backend/app/api/collectors.py`); esto es por si igual pasara.
pub const SALTOS: u32 = 4;
const TIMEOUT: Duration = Duration::from_secs(10);
/// El relay contesta cuando ya llegó al servidor, quizá a través de otros.
const TIMEOUT_RELAY: Duration = Duration::from_secs(45);
const LARGO_LINEA: usize = 1024;

#[derive(Clone, Debug, PartialEq)]
enum Salida {
    Directo,
    Relay(String),
}

/// En orden de preferencia.
#[derive(Clone, Debug, PartialEq)]
pub struct Salidas(Vec<Salida>);

impl Salidas {
    pub fn directo() -> Self {
        Salidas(vec![Salida::Directo])
    }

    /// Una por línea o separadas por comas: `directo` o `HOST:PUERTO` de un relay.
    pub fn leer(texto: &str) -> Result<Self, String> {
        let salidas = texto
            .lines()
            .map(|linea| linea.split('#').next().unwrap_or_default())
            .flat_map(|linea| linea.split(','))
            .map(str::trim)
            .filter(|t| !t.is_empty())
            .map(|t| match t {
                "directo" => Ok(Salida::Directo),
                relay => separar_destino(relay).map(|_| Salida::Relay(relay.to_string())),
            })
            .collect::<Result<Vec<_>, _>>()?;
        if salidas.is_empty() {
            return Err("No hay ninguna salida (ej. 10.20.0.5:8007 o directo)".into());
        }
        Ok(Salidas(salidas))
    }
}

impl fmt::Display for Salidas {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let textos: Vec<_> = self
            .0
            .iter()
            .map(|salida| match salida {
                Salida::Directo => "directo",
                Salida::Relay(relay) => relay,
            })
            .collect();
        f.write_str(&textos.join(", "))
    }
}

/// Lo que manda el relay. JSON, uno por línea.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum DelRelay {
    Challenge {
        nonce: String,
    },
    /// Ya hay camino hasta el servidor: lo que sigue es la conexión con él.
    Ready {
        collector_id: u32,
    },
    Error {
        message: String,
    },
}

/// Cómo se presenta el que quiere salir por un relay.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Presentacion {
    Collector {
        collector_id: u32,
        signature: String,
        hops: u32,
    },
    /// Todavía sin alta: prueba que tiene el código, sin mostrárselo al relay.
    Code { proof: String, hops: u32 },
}

/// Lo que hace falta para salir.
pub struct Acceso {
    pub identidad: Identidad,
    pub huella: Huella,
    pub clave: Ed25519KeyPair,
    pub salidas: Salidas,
}

/// Conexión ya abierta hacia el servidor.
pub struct Ruta {
    pub tcp: TcpStream,
    /// Colector por el que se sale, si no es directo.
    pub via: Option<u32>,
}

impl Acceso {
    pub fn new(identidad: Identidad, salidas: Salidas) -> Result<Self, String> {
        let clave = de_hex(&identidad.clave_privada)
            .and_then(|bytes| Ed25519KeyPair::from_pkcs8(&bytes).ok())
            .ok_or("la clave privada está dañada: repetir el alta")?;
        Ok(Acceso {
            huella: tls::leer_huella(&identidad.huella)?,
            identidad,
            clave,
            salidas,
        })
    }

    /// `saltos`: colectores recorridos hasta acá, contando a este.
    pub fn abrir(&self, saltos: u32) -> Result<Ruta, String> {
        abrir(&self.identidad.servidor, &self.salidas, |nonce| {
            let firma = self.clave.sign(&firma_relay(self.huella.bytes(), nonce));
            Presentacion::Collector {
                collector_id: self.identidad.collector_id,
                signature: a_hex(firma.as_ref()),
                hops: saltos,
            }
        })
    }
}

/// Para el alta, cuando todavía no hay identidad.
pub fn abrir_con_codigo(
    servidor: &str,
    salidas: &Salidas,
    codigo: &Codigo,
) -> Result<Ruta, String> {
    abrir(servidor, salidas, |nonce| {
        let resumen = digest::digest(&digest::SHA256, &codigo.secreto);
        Presentacion::Code {
            proof: a_hex(hmac::sign(&clave_de_codigo(resumen.as_ref()), nonce).as_ref()),
            hops: 1,
        }
    })
}

/// El relay conoce solo el resumen del código: le alcanza para comprobarlo.
pub fn clave_de_codigo(resumen: &[u8]) -> hmac::Key {
    hmac::Key::new(hmac::HMAC_SHA256, resumen)
}

/// Prueba las salidas en orden y se queda con la primera que funciona.
fn abrir(
    servidor: &str,
    salidas: &Salidas,
    presentarse: impl Fn(&[u8]) -> Presentacion,
) -> Result<Ruta, String> {
    let mut errores = Vec::new();
    for salida in &salidas.0 {
        let intento = match salida {
            Salida::Directo => conectar(servidor).map(|tcp| Ruta { tcp, via: None }),
            Salida::Relay(relay) => por_relay(relay, &presentarse),
        };
        match intento {
            Ok(ruta) => return Ok(ruta),
            Err(e) => errores.push(e),
        }
    }
    Err(errores.join("; "))
}

fn conectar(destino: &str) -> Result<TcpStream, String> {
    let (host, puerto) = separar_destino(destino)?;
    conectar_tcp(&host, puerto, TIMEOUT)
        .map_err(|e| format!("no se pudo conectar a {destino}: {e}"))
}

fn por_relay(relay: &str, presentarse: &impl Fn(&[u8]) -> Presentacion) -> Result<Ruta, String> {
    let error = |e: &dyn fmt::Display| format!("relay {relay}: {e}");
    let mut tcp = conectar(relay).map_err(|e| error(&e))?;
    let nonce = match recibir(&mut tcp, TIMEOUT).map_err(|e| error(&e))? {
        DelRelay::Challenge { nonce } => de_hex(&nonce).filter(|n| n.len() == 32),
        _ => None,
    };
    let nonce = nonce.ok_or_else(|| error(&"no contestó como un relay"))?;
    enviar(&mut tcp, &presentarse(&nonce)).map_err(|e| error(&e))?;
    match recibir(&mut tcp, TIMEOUT_RELAY).map_err(|e| error(&e))? {
        DelRelay::Ready { collector_id } => {
            tcp.set_read_timeout(Some(TIMEOUT)).map_err(|e| error(&e))?;
            Ok(Ruta {
                tcp,
                via: Some(collector_id),
            })
        }
        DelRelay::Error { message } => Err(error(&message.replace(char::is_control, " "))),
        DelRelay::Challenge { .. } => Err(error(&"no contestó como un relay")),
    }
}

pub fn enviar(tcp: &mut TcpStream, mensaje: &impl Serialize) -> io::Result<()> {
    let texto = serde_json::to_string(mensaje).expect("los mensajes siempre se pueden serializar");
    tcp.write_all(format!("{texto}\n").as_bytes())
}

/// Lee de a un byte para no llevarse nada de lo que sigue a la línea.
pub fn recibir<T: DeserializeOwned>(tcp: &mut TcpStream, plazo: Duration) -> io::Result<T> {
    let limite = Instant::now() + plazo;
    let mut linea = Vec::new();
    loop {
        let falta = limite.saturating_duration_since(Instant::now());
        if falta.is_zero() {
            return Err(io::ErrorKind::TimedOut.into());
        }
        tcp.set_read_timeout(Some(falta))?;
        let mut byte = [0u8];
        match tcp.read(&mut byte) {
            Ok(0) => return Err(io::Error::other("cerró la conexión")),
            Ok(_) if byte == *b"\n" => break,
            Ok(_) if linea.len() == LARGO_LINEA => {
                return Err(io::Error::other("no contestó como un relay"));
            }
            Ok(_) => linea.push(byte[0]),
            Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => {
                return Err(io::ErrorKind::TimedOut.into());
            }
            Err(e) => return Err(e),
        }
    }
    serde_json::from_slice(&linea).map_err(|_| io::Error::other("no contestó como un relay"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lista_de_salidas() {
        let salidas = Salidas::leer("10.0.0.5:8007 # principal\n\nsrv-b:8007,directo").unwrap();
        assert_eq!(salidas.to_string(), "10.0.0.5:8007, srv-b:8007, directo");
        for mala in ["", "# nada", "10.0.0.5", "directa"] {
            assert!(Salidas::leer(mala).is_err(), "{mala}");
        }
    }
}
