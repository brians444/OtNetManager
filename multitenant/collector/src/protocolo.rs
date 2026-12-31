//! Mensajes con el servidor (JSON sobre WebSocket). La otra punta está en
//! `backend/app/api/collector_ws.py`.

use std::borrow::Cow;

use aws_lc_rs::signature::Ed25519KeyPair;
use aws_lc_rs::{digest, hmac};
use serde::{Deserialize, Serialize};

use crate::equipo::Equipo;
use crate::tls::Huella;

pub const RUTA: &str = "/collector/ws";
const CONTEXTO_ALTA: &[u8] = b"ipcontroller-collector-enroll-v2\0";
const CONTEXTO_CODIGO: &[u8] = b"ipcontroller-collector-code-v1\0";
const CONTEXTO_CODIGO_RELAY: &[u8] = b"ipcontroller-collector-relay-code-v1\0";
const CONTEXTO_FIRMADO: &[u8] = b"ipcontroller-collector-signed-v1\0";
const CONTEXTO_RELAY: &[u8] = b"ipcontroller-collector-relay-v1\0";

/// Códigos de cierre del servidor.
pub const CIERRE_MENSAJE_INVALIDO: u16 = 4000;
pub const CIERRE_NO_AUTORIZADO: u16 = 4001;
pub const CIERRE_REEMPLAZADO: u16 = 4009;

#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum DelServidor {
    Challenge {
        nonce: String,
    },
    Enrolled {
        collector_id: u32,
        name: String,
    },
    Welcome {
        server_time: i64,
    },
    Config(Config),
    Alive {
        server_time: i64,
    },
    Ack {
        batch: String,
    },
    /// Ping a pedido de un usuario.
    Ping {
        id: u64,
        ips: Vec<String>,
        timeout_seconds: u32,
        attempts: u32,
        /// Quién lo pidió, para el registro. No lo mandan los servidores viejos.
        requested_by: Option<String>,
    },
    /// Escaneo de puertos TCP de un equipo, a pedido de un administrador.
    Ports {
        id: u64,
        ip: String,
        ports: Vec<u16>,
        requested_by: Option<String>,
    },
    /// De un servidor más nuevo: se ignora en lugar de cortar la conexión.
    #[serde(other)]
    Desconocido,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct Config {
    pub interval_seconds: u32,
    pub timeout_seconds: u32,
    pub attempts: u32,
    pub targets: Vec<Destino>,
    /// No lo mandan los servidores viejos.
    #[serde(default)]
    pub relay: Autorizados,
}

/// Quiénes pueden salir a través de este colector, si además es relay.
#[derive(Clone, Debug, Default, Deserialize, PartialEq, Serialize)]
pub struct Autorizados {
    pub clients: Vec<ClienteAutorizado>,
    /// Altas pendientes. Vencen con su código: el servidor deja de mandarlas.
    pub codes: Vec<CodigoAutorizado>,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct ClienteAutorizado {
    pub id: u32,
    pub name: String,
    pub public_key: String,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct CodigoAutorizado {
    pub name: String,
    /// Ver `codigo_para_relay`: no alcanza para darse de alta.
    pub hash: String,
}

/// Interfaz a medir.
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct Destino {
    pub id: u32,
    pub ip: String,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Puerto {
    Open,
    Closed,
    /// No contestó: lo descarta un firewall o el equipo está apagado.
    Filtered,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum DelColector<'a> {
    Enroll {
        tenant_id: u32,
        public_key: String,
        /// Prueba que tiene el código, para esta clave y esta conexión.
        proof: String,
        signature: String,
        version: Cow<'a, str>,
        platform: Cow<'a, str>,
    },
    /// Todo lo que sigue va adentro de uno de estos: un relay no lo puede
    /// cambiar, repetir ni mandar sin firmar.
    Signed {
        /// Crece en cada mensaje de la conexión.
        seq: u64,
        body: Cow<'a, str>,
        signature: String,
    },
    Auth {
        tenant_id: u32,
        collector_id: u32,
        version: Cow<'a, str>,
        platform: Cow<'a, str>,
        host: Cow<'a, Equipo>,
        /// Colector por el que sale, si no es directo.
        via: Option<u32>,
        /// Dónde escucha, si es relay.
        relay: Option<Cow<'a, str>>,
    },
    Alive,
    Results {
        batch: Cow<'a, str>,
        /// Milisegundos desde 1970 (UTC), según el reloj del servidor.
        measured_at: i64,
        /// Interfaz y latencia en ms; `None` si no contestó.
        results: Cow<'a, [(u32, Option<f64>)]>,
        denied: usize,
        error: Option<Cow<'a, str>>,
    },
    PingResult {
        id: u64,
        /// Posición en la lista pedida y latencia. Lo que no se midió no va.
        results: Cow<'a, [(u32, Option<f64>)]>,
        error: Option<Cow<'a, str>>,
    },
    PortsResult {
        id: u64,
        /// Lo que no se pudo probar no va.
        results: Cow<'a, [(u16, Puerto)]>,
        error: Option<Cow<'a, str>>,
    },
}

impl DelColector<'_> {
    pub fn a_json(&self) -> String {
        serde_json::to_string(self).expect("los mensajes siempre se pueden serializar")
    }
}

/// Firma los mensajes de una conexión. Incluye la huella del servidor y el
/// número que mandó: no sirven en otro servidor ni en otra conexión.
pub struct Firmante<'a> {
    pub clave: &'a Ed25519KeyPair,
    pub huella: Huella,
    pub nonce: Vec<u8>,
    pub seq: u64,
}

impl Firmante<'_> {
    pub fn firmar(&mut self, body: &str) -> String {
        self.seq += 1;
        let texto = [
            CONTEXTO_FIRMADO,
            self.huella.bytes(),
            &self.nonce,
            &self.seq.to_be_bytes(),
            body.as_bytes(),
        ]
        .concat();
        DelColector::Signed {
            seq: self.seq,
            body: body.into(),
            signature: a_hex(self.clave.sign(&texto).as_ref()),
        }
        .a_json()
    }
}

/// Prueba de que se tiene el código, atada a la clave que se registra: el relay
/// que la vea pasar no puede cambiarla por la suya.
pub fn prueba_de_alta(huella: &[u8], nonce: &[u8], secreto: &[u8], publica: &[u8]) -> Vec<u8> {
    let codigo = digest::digest(&digest::SHA256, secreto);
    let clave = hmac::Key::new(hmac::HMAC_SHA256, codigo.as_ref());
    let texto = [CONTEXTO_CODIGO, huella, nonce, publica].concat();
    hmac::sign(&clave, &texto).as_ref().to_vec()
}

/// Lo que recibe un relay para reconocer un alta pendiente. No permite calcular
/// `prueba_de_alta`.
pub fn codigo_para_relay(codigo: &[u8]) -> Vec<u8> {
    let texto = [CONTEXTO_CODIGO_RELAY, codigo].concat();
    digest::digest(&digest::SHA256, &texto).as_ref().to_vec()
}

pub fn firma_alta(huella: &[u8], nonce: &[u8], prueba: &[u8]) -> Vec<u8> {
    [CONTEXTO_ALTA, huella, nonce, prueba].concat()
}

/// Para un relay: no sirve para ingresar al servidor.
pub fn firma_relay(huella: &[u8], nonce: &[u8]) -> Vec<u8> {
    [CONTEXTO_RELAY, huella, nonce].concat()
}

pub fn a_hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn de_hex(texto: &str) -> Option<Vec<u8>> {
    if !texto.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let (pares, resto) = texto.as_bytes().as_chunks::<2>();
    if !resto.is_empty() {
        return None;
    }
    pares
        .iter()
        .map(|par| u8::from_str_radix(std::str::from_utf8(par).ok()?, 16).ok())
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex_ida_y_vuelta() {
        assert_eq!(de_hex(&a_hex(&[0, 10, 255])), Some(vec![0, 10, 255]));
        for malo in ["0", "0g", "ñ1", "+1"] {
            assert_eq!(de_hex(malo), None, "{malo}");
        }
    }

    #[test]
    fn formato_de_los_mensajes() {
        let resultados = DelColector::Results {
            batch: "b".into(),
            measured_at: 5,
            results: vec![(1, Some(1.5)), (2, None)].into(),
            denied: 0,
            error: None,
        };
        assert_eq!(
            resultados.a_json(),
            r#"{"type":"results","batch":"b","measured_at":5,"results":[[1,1.5],[2,null]],"denied":0,"error":null}"#
        );
        let puertos = DelColector::PortsResult {
            id: 7,
            results: vec![(80, Puerto::Open), (81, Puerto::Filtered)].into(),
            error: None,
        };
        assert_eq!(
            puertos.a_json(),
            r#"{"type":"ports_result","id":7,"results":[[80,"open"],[81,"filtered"]],"error":null}"#
        );
        assert_eq!(DelColector::Alive.a_json(), r#"{"type":"alive"}"#);
        assert!(matches!(
            serde_json::from_str(r#"{"type":"futuro","x":[1]}"#),
            Ok(DelServidor::Desconocido)
        ));
        let ping = r#"{"type":"ping","id":1,"ips":[],"timeout_seconds":2,"attempts":1}"#;
        assert!(matches!(
            serde_json::from_str(ping),
            Ok(DelServidor::Ping {
                requested_by: None,
                ..
            })
        ));
        let config = r#"{"type":"config","interval_seconds":60,"timeout_seconds":5,"attempts":3,"targets":[{"id":1,"ip":"10.0.0.5"}]}"#;
        assert!(matches!(
            serde_json::from_str(config),
            Ok(DelServidor::Config(Config { targets, .. })) if targets[0].id == 1
        ));
    }
}
