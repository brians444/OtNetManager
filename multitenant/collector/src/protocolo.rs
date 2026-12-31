//! Mensajes con el servidor (JSON sobre WebSocket). La otra punta está en
//! `backend/app/api/collector_ws.py`.

use serde::{Deserialize, Serialize};

use crate::equipo::Equipo;

pub const RUTA: &str = "/collector/ws";
const CONTEXTO_ALTA: &[u8] = b"ipcontroller-collector-enroll-v1\0";
const CONTEXTO_INGRESO: &[u8] = b"ipcontroller-collector-auth-v1\0";
const CONTEXTO_RELAY: &[u8] = b"ipcontroller-collector-relay-v1\0";

/// Códigos de cierre del servidor.
pub const CIERRE_MENSAJE_INVALIDO: u16 = 4000;
pub const CIERRE_NO_AUTORIZADO: u16 = 4001;
pub const CIERRE_REEMPLAZADO: u16 = 4009;

#[derive(Debug, Deserialize)]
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
    /// SHA-256 del secreto: no alcanza para darse de alta.
    pub hash: String,
}

/// Interfaz a medir.
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct Destino {
    pub id: u32,
    pub ip: String,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Puerto {
    Open,
    Closed,
    /// No contestó: lo descarta un firewall o el equipo está apagado.
    Filtered,
}

#[derive(Debug, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum DelColector<'a> {
    Enroll {
        tenant_id: u32,
        secret: String,
        public_key: String,
        signature: String,
        version: &'a str,
        platform: &'a str,
    },
    Auth {
        tenant_id: u32,
        collector_id: u32,
        signature: String,
        version: &'a str,
        platform: &'a str,
        host: &'a Equipo,
        /// Colector por el que sale, si no es directo.
        via: Option<u32>,
        /// Dónde escucha, si es relay.
        relay: Option<&'a str>,
    },
    Alive,
    Results {
        batch: &'a str,
        /// Milisegundos desde 1970 (UTC), según el reloj del servidor.
        measured_at: i64,
        /// Interfaz y latencia en ms; `None` si no contestó.
        results: &'a [(u32, Option<f64>)],
        denied: usize,
        error: Option<&'a str>,
    },
    PingResult {
        id: u64,
        /// Posición en la lista pedida y latencia. Lo que no se midió no va.
        results: &'a [(u32, Option<f64>)],
        error: Option<&'a str>,
    },
    PortsResult {
        id: u64,
        /// Lo que no se pudo probar no va.
        results: &'a [(u16, Puerto)],
        error: Option<&'a str>,
    },
}

impl DelColector<'_> {
    pub fn a_json(&self) -> String {
        serde_json::to_string(self).expect("los mensajes siempre se pueden serializar")
    }
}

/// Lo que se firma. Incluye la huella del servidor: la firma no sirve en otro.
pub fn firma_alta(huella: &[u8], nonce: &[u8], secreto: &[u8]) -> Vec<u8> {
    [CONTEXTO_ALTA, huella, nonce, secreto].concat()
}

pub fn firma_ingreso(huella: &[u8], nonce: &[u8]) -> Vec<u8> {
    [CONTEXTO_INGRESO, huella, nonce].concat()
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
            batch: "b",
            measured_at: 5,
            results: &[(1, Some(1.5)), (2, None)],
            denied: 0,
            error: None,
        };
        assert_eq!(
            resultados.a_json(),
            r#"{"type":"results","batch":"b","measured_at":5,"results":[[1,1.5],[2,null]],"denied":0,"error":null}"#
        );
        let puertos = DelColector::PortsResult {
            id: 7,
            results: &[(80, Puerto::Open), (81, Puerto::Filtered)],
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
