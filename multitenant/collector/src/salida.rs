//! Por dónde sale este colector hacia el servidor: directo o a través de otro
//! colector (relay). Con un relay no hay conexión con el servidor: se habla con
//! el relay, que repite los mensajes que reconoce (ver `relay.rs`).

use std::fmt;
use std::time::Duration;

use aws_lc_rs::signature::Ed25519KeyPair;
use aws_lc_rs::{digest, hmac};
use serde::{Deserialize, Serialize};

use crate::carpeta::Identidad;
use crate::codigo::Codigo;
use crate::conexion::separar_destino;
use crate::enlace::{Enlace, Fallo};
use crate::protocolo::{self, DelServidor, a_hex, de_hex, firma_relay};
use crate::tls::{self, Canal, Huella, Identificacion, conectar_tcp};

/// Colectores en cadena, como mucho. El servidor no autoriza cadenas más largas
/// ni en círculo (`backend/app/core/routes.py`); esto es por si igual pasara.
pub const SALTOS: u32 = 4;
pub const TIMEOUT: Duration = Duration::from_secs(10);
/// El relay contesta cuando ya llegó al servidor, quizá a través de otros.
const TIMEOUT_RELAY: Duration = Duration::from_secs(45);

#[derive(Clone, Debug, PartialEq)]
enum Salida {
    Directo,
    /// Dirección y huella de su clave: no se acepta otro equipo en su lugar.
    Relay(String, Huella),
}

/// En orden de preferencia.
#[derive(Clone, Debug, PartialEq)]
pub struct Salidas(Vec<Salida>);

/// Como se escribe un relay en `--via` y `salida.txt`.
pub fn texto_de_relay(direccion: &str, clave_publica: &[u8]) -> String {
    let huella = tls::huella_de_ed25519(clave_publica);
    format!("{}@{direccion}", a_hex(&huella.bytes()[..16]))
}

fn leer_salida(texto: &str) -> Result<Salida, String> {
    if texto == "directo" {
        return Ok(Salida::Directo);
    }
    let error = || {
        format!(
            "Salida inválida: '{texto}'. Se espera 'directo' o el texto HUELLA@IP:PUERTO que \
             muestran la web y 'collector relay' en el otro equipo"
        )
    };
    let (huella, direccion) = texto.split_once('@').ok_or_else(error)?;
    let huella = de_hex(huella).filter(|h| (16..=32).contains(&h.len()));
    separar_destino(direccion).map_err(|_| error())?;
    Ok(Salida::Relay(
        direccion.to_string(),
        Huella::parcial(&huella.ok_or_else(error)?),
    ))
}

impl Salidas {
    pub fn directo() -> Self {
        Salidas(vec![Salida::Directo])
    }

    /// Una por línea o separadas por comas; `#` inicia un comentario.
    pub fn leer(texto: &str) -> Result<Self, String> {
        let salidas = texto
            .lines()
            .map(|linea| linea.split('#').next().unwrap_or_default())
            .flat_map(|linea| linea.split(','))
            .map(str::trim)
            .filter(|t| !t.is_empty())
            .map(leer_salida)
            .collect::<Result<Vec<_>, _>>()?;
        if salidas.is_empty() {
            return Err("No hay ninguna salida: 'directo' o HUELLA@IP:PUERTO".into());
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
                Salida::Directo => "directo".into(),
                Salida::Relay(direccion, huella) => format!("{huella}@{direccion}"),
            })
            .collect();
        f.write_str(&textos.join(", "))
    }
}

/// Saludo del relay, antes de repetir los mensajes del servidor.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum DelRelay {
    Hello {
        nonce: String,
    },
    /// Ya está conectado con el servidor.
    Ready {
        collector_id: u32,
        server_fingerprint: String,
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

/// Conexión lista para presentarse ante el servidor.
pub struct Conexion {
    pub enlace: Enlace<Canal>,
    /// Huella completa del servidor y número que mandó: van en cada firma.
    pub huella: Huella,
    pub nonce: Vec<u8>,
    /// Colector por el que se sale, si no es directo.
    pub via: Option<u32>,
}

impl Acceso {
    pub fn new(identidad: Identidad, salidas: Salidas) -> Result<Self, String> {
        Ok(Acceso {
            huella: tls::leer_huella(&identidad.huella)?,
            clave: identidad.clave()?,
            identidad,
            salidas,
        })
    }

    /// `saltos`: colectores recorridos hasta acá, contando a este.
    pub fn abrir(&self, saltos: u32) -> Result<Conexion, Fallo> {
        let servidor = &self.identidad.servidor;
        abrir(servidor, &self.huella, &self.salidas, |nonce| {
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
) -> Result<Conexion, Fallo> {
    abrir(servidor, &codigo.huella, salidas, |nonce| {
        let codigo = digest::digest(&digest::SHA256, &codigo.secreto);
        let para_relay = protocolo::codigo_para_relay(codigo.as_ref());
        Presentacion::Code {
            proof: a_hex(prueba_de_codigo(&para_relay, nonce).as_ref()),
            hops: 1,
        }
    })
}

fn prueba_de_codigo(para_relay: &[u8], nonce: &[u8]) -> hmac::Tag {
    hmac::sign(&clave_de_codigo(para_relay), nonce)
}

pub fn clave_de_codigo(para_relay: &[u8]) -> hmac::Key {
    hmac::Key::new(hmac::HMAC_SHA256, para_relay)
}

/// Prueba las salidas en orden y se queda con la primera que funciona.
fn abrir(
    servidor: &str,
    esperada: &Huella,
    salidas: &Salidas,
    presentarse: impl Fn(&[u8]) -> Presentacion,
) -> Result<Conexion, Fallo> {
    let mut errores = Vec::new();
    for salida in &salidas.0 {
        let intento = match salida {
            Salida::Directo => directo(servidor, esperada),
            Salida::Relay(direccion, huella) => {
                por_relay(direccion, huella, esperada, &presentarse)
                    .map_err(|e| Fallo::Otro(format!("relay {direccion}: {e}")))
            }
        };
        match intento {
            Ok(conexion) => return Ok(conexion),
            Err(e) => errores.push(e.to_string()),
        }
    }
    Err(Fallo::Otro(errores.join("; ")))
}

fn conectar(
    destino: &str,
    esperada: &Huella,
    identificacion: Identificacion,
) -> Result<(Canal, Huella), Fallo> {
    let (host, puerto) = separar_destino(destino)?;
    let tcp = conectar_tcp(&host, puerto, TIMEOUT)
        .map_err(|e| format!("no se pudo conectar a {destino}: {e}"))?;
    tls::conectar(tcp, &host, Some(esperada), identificacion).map_err(|e| {
        Fallo::Otro(match (e, identificacion) {
            (tls::Error::Huella { recibida }, Identificacion::Certificado) => format!(
                "la huella del servidor no es la esperada (recibida: {recibida}). \
                 Puede ser otro equipo, un proxy que inspecciona TLS, o que se \
                 cambió la clave del certificado: en ese caso, repetir el alta"
            ),
            (tls::Error::Huella { .. }, Identificacion::ClaveCruda) => {
                "la clave no es la esperada. Es otro equipo, o se repitió su alta: en ese \
                 caso, copiar su dirección nueva de la web y ejecutar 'collector salida'"
                    .into()
            }
            (tls::Error::Otro(e), _) => e,
        })
    })
}

fn directo(servidor: &str, esperada: &Huella) -> Result<Conexion, Fallo> {
    let (canal, huella) = conectar(servidor, esperada, Identificacion::Certificado)?;
    let url = format!("wss://{servidor}{}", protocolo::RUTA);
    let mut enlace = Enlace::con_servidor(canal, url)?;
    let nonce = recibir_desafio(&mut enlace)?;
    Ok(Conexion {
        enlace,
        huella,
        nonce,
        via: None,
    })
}

fn por_relay(
    direccion: &str,
    huella_relay: &Huella,
    esperada: &Huella,
    presentarse: &impl Fn(&[u8]) -> Presentacion,
) -> Result<Conexion, Fallo> {
    let (canal, _) = conectar(direccion, huella_relay, Identificacion::ClaveCruda)?;
    let mut enlace = Enlace::con_relay(canal);
    let nonce = match enlace.esperar(TIMEOUT)? {
        DelRelay::Hello { nonce } => leer_nonce(&nonce)?,
        otro => return Err(Fallo::Otro(format!("respuesta inesperada: {otro:?}"))),
    };
    let presentacion = serde_json::to_string(&presentarse(&nonce)).expect("siempre se puede");
    enlace.enviar(presentacion)?;
    let (via, huella) = match enlace.esperar(TIMEOUT_RELAY)? {
        DelRelay::Ready {
            collector_id,
            server_fingerprint,
        } => (collector_id, tls::leer_huella(&server_fingerprint)?),
        DelRelay::Error { message } => {
            return Err(Fallo::Otro(message.replace(char::is_control, " ")));
        }
        otro => return Err(Fallo::Otro(format!("respuesta inesperada: {otro:?}"))),
    };
    if !esperada.corresponde_a(&huella) {
        return Err(Fallo::Otro("sale hacia otro servidor".into()));
    }
    let nonce = recibir_desafio(&mut enlace)?;
    Ok(Conexion {
        enlace,
        huella,
        nonce,
        via: Some(via),
    })
}

fn recibir_desafio(enlace: &mut Enlace<Canal>) -> Result<Vec<u8>, Fallo> {
    match enlace.esperar(TIMEOUT)? {
        DelServidor::Challenge { nonce } => leer_nonce(&nonce),
        otro => Err(Fallo::Otro(format!("respuesta inesperada: {otro:?}"))),
    }
}

fn leer_nonce(texto: &str) -> Result<Vec<u8>, Fallo> {
    de_hex(texto)
        .filter(|nonce| nonce.len() == 32)
        .ok_or_else(|| Fallo::Otro("nonce inválido".into()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lista_de_salidas() {
        let huella = "0a".repeat(16);
        let texto = format!("{huella}@10.0.0.5:8007 # principal\n\n{huella}@srv-b:8007,directo");
        let salidas = Salidas::leer(&texto).unwrap();
        assert_eq!(
            salidas.to_string(),
            format!("{huella}@10.0.0.5:8007, {huella}@srv-b:8007, directo")
        );
        for mala in [
            "",
            "# nada",
            "10.0.0.5:8007",
            "0a@10.0.0.5:8007",
            &format!("{huella}@10.0.0.5"),
            "directa",
        ] {
            assert!(Salidas::leer(mala).is_err(), "{mala}");
        }
    }
}
