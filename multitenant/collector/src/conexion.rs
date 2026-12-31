//! Conexión con el servidor: alta, ingreso y envío de mediciones.

use std::borrow::Cow;
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

use aws_lc_rs::signature::{Ed25519KeyPair, KeyPair};

use crate::carpeta::Identidad;
use crate::codigo::Codigo;
use crate::enlace::{Enlace, Fallo};
use crate::equipo;
use crate::medidor;
use crate::ping;
use crate::protocolo::{self, Config, DelColector, DelServidor, Destino, Firmante, Puerto, a_hex};
use crate::puertos;
use crate::redes::Redes;
use crate::registro::{direcciones, rangos, registrar};
use crate::salida::{self, Acceso, Salidas};
use crate::tls::Canal;

const VERSION: &str = env!("CARGO_PKG_VERSION");
const TIMEOUT: Duration = Duration::from_secs(10);
/// Cada cuánto se mira si hay algo nuevo para enviar.
const PAUSA: Duration = Duration::from_millis(200);

/// `host:puerto`, como se escribe en el alta.
pub fn separar_destino(destino: &str) -> Result<(String, u16), String> {
    let error = || format!("Se esperaba HOST:PUERTO, no '{destino}'");
    let (host, puerto) = destino.rsplit_once(':').ok_or_else(error)?;
    if host.is_empty() || host.contains(['/', ':', '@']) || host.contains(char::is_whitespace) {
        return Err(error());
    }
    Ok((host.to_string(), puerto.parse().map_err(|_| error())?))
}

fn plataforma() -> String {
    format!("{} {}", std::env::consts::OS, std::env::consts::ARCH)
}

fn inesperado(mensaje: &DelServidor) -> Fallo {
    Fallo::Otro(format!("respuesta inesperada del servidor: {mensaje:?}"))
}

/// Genera la clave y la registra con el código. Devuelve también el nombre que
/// le puso el administrador.
pub fn alta(
    servidor: &str,
    salidas: &Salidas,
    codigo: &Codigo,
) -> Result<(Identidad, String), Fallo> {
    let sin_clave = |_| Fallo::Otro("no se pudo generar la clave".into());
    let clave = Ed25519KeyPair::generate().map_err(sin_clave)?;
    let privada = clave.to_pkcs8().map_err(sin_clave)?;

    let mut conexion = salida::abrir_con_codigo(servidor, salidas, codigo)?;
    let (huella, nonce) = (conexion.huella.bytes(), &conexion.nonce);
    let publica = clave.public_key().as_ref();
    let prueba = protocolo::prueba_de_alta(huella, nonce, &codigo.secreto, publica);
    let firma = clave.sign(&protocolo::firma_alta(huella, nonce, &prueba));
    conexion.enlace.enviar(
        DelColector::Enroll {
            tenant_id: codigo.tenant_id,
            public_key: a_hex(publica),
            proof: a_hex(&prueba),
            signature: a_hex(firma.as_ref()),
            version: VERSION.into(),
            platform: plataforma().into(),
        }
        .a_json(),
    )?;
    match conexion.enlace.esperar(TIMEOUT)? {
        DelServidor::Enrolled { collector_id, name } => Ok((
            Identidad {
                servidor: servidor.to_string(),
                huella: conexion.huella.to_string(),
                tenant_id: codigo.tenant_id,
                collector_id,
                clave_privada: a_hex(privada.as_ref()),
            },
            name,
        )),
        otro => Err(inesperado(&otro)),
    }
}

/// Lo que la conexión necesita del resto del colector.
pub trait Colector {
    fn hora_del_servidor(&self, ms: i64);
    fn nueva_config(&self, config: Config);
    /// Próxima medición a enviar: identificador y mensaje.
    fn pendiente(&self) -> Option<(String, String)>;
    fn confirmada(&self, id: &str);
    /// El servidor no la pudo interpretar: reenviarla no sirve.
    fn rechazada(&self, id: &str);
}

const OCUPADO: &str = "está ocupado con otros pedidos, probar en un rato";
/// Pedidos a la vez. Cada uno corre en su hilo para no frenar la conexión.
const PEDIDOS_A_LA_VEZ: usize = 8;

/// Hace el ping pedido y devuelve la respuesta a enviar. Valen las mismas redes
/// permitidas que para la medición periódica.
fn responder_ping(id: u64, config: &Config, redes: &Redes, quien: Option<&str>) -> String {
    let destinos = direcciones(config.targets.iter().map(|d| d.ip.as_str()));
    let pedido = match config.targets.len() {
        1 => format!("ping a {destinos}"),
        n => format!("escaneo de red (ping) de {n} direcciones: {destinos}"),
    };
    let ronda = registrar_pedido(id, quien, &pedido, || {
        let ronda = medidor::medir(config, redes, &ping::ping);
        let responden = ronda.resultados.iter().filter(|r| r.1.is_some()).count();
        let mut resumen = format!("responden {responden} de {}", ronda.resultados.len());
        if ronda.denegadas > 0 {
            resumen += &format!(", {} fuera de las redes permitidas", ronda.denegadas);
        }
        if let Some(error) = &ronda.error {
            resumen += &format!(", error: {error}");
        }
        (ronda, resumen)
    });
    DelColector::PingResult {
        id,
        results: ronda.resultados.into(),
        error: ronda.error.map(Into::into),
    }
    .a_json()
}

/// Deja constancia de quién pidió qué, antes de hacerlo y al terminar.
fn registrar_pedido<T>(
    id: u64,
    quien: Option<&str>,
    pedido: &str,
    hacer: impl FnOnce() -> (T, String),
) -> T {
    let quien = quien.unwrap_or("un usuario de la web");
    registrar(&format!("Pedido {id} de {quien}: {pedido}"));
    let inicio = Instant::now();
    let (resultado, resumen) = hacer();
    let segundos = inicio.elapsed().as_secs_f64();
    registrar(&format!(
        "Pedido {id} terminado en {segundos:.1} s: {resumen}"
    ));
    resultado
}

fn responder_puertos(
    id: u64,
    ip: &str,
    pedidos: &[u16],
    redes: &Redes,
    quien: Option<&str>,
) -> String {
    let pedido = format!(
        "escaneo de puertos TCP de {ip}: {}",
        rangos(pedidos, |puerto| puerto.to_string())
    );
    let escaneo = registrar_pedido(id, quien, &pedido, || {
        let escaneo = puertos::escanear(ip, pedidos, redes);
        let abiertos: Vec<u16> = escaneo
            .resultados
            .iter()
            .filter(|(_, estado)| *estado == Puerto::Open)
            .map(|(puerto, _)| *puerto)
            .collect();
        let mut resumen = match abiertos.len() {
            0 => "ninguno abierto".to_string(),
            _ => format!("abiertos {}", rangos(&abiertos, |p| p.to_string())),
        };
        if let Some(error) = &escaneo.error {
            resumen += &format!(", error: {error}");
        }
        (escaneo, resumen)
    });
    DelColector::PortsResult {
        id,
        results: escaneo.resultados.into(),
        error: escaneo.error.map(Into::into),
    }
    .a_json()
}

/// Conecta y atiende hasta que se corte. `conectado` se llama al ingresar.
pub fn atender(
    acceso: &Acceso,
    redes: &Redes,
    relay: Option<&str>,
    colector: &impl Colector,
    conectado: impl FnOnce(),
) -> Fallo {
    let mut enviada = None;
    let fallo = match atender_hasta_fallar(acceso, redes, relay, colector, conectado, &mut enviada)
    {
        Ok(nunca) => match nunca {},
        Err(fallo) => fallo,
    };
    if let (Fallo::Cerrada(protocolo::CIERRE_MENSAJE_INVALIDO, _), Some(id)) = (&fallo, enviada) {
        colector.rechazada(&id);
    }
    fallo
}

fn atender_hasta_fallar(
    acceso: &Acceso,
    redes: &Redes,
    relay: Option<&str>,
    colector: &impl Colector,
    conectado: impl FnOnce(),
    enviada: &mut Option<String>,
) -> Result<std::convert::Infallible, Fallo> {
    let identidad = &acceso.identidad;
    let conexion = acceso.abrir(1)?;
    let mut enlace = conexion.enlace;
    let mut firmante = Firmante {
        clave: &acceso.clave,
        huella: conexion.huella,
        nonce: conexion.nonce,
        seq: 0,
    };
    let propia = enlace.tcp().local_addr().ok();
    let equipo = equipo::datos(propia.map(|direccion| direccion.ip()), redes);
    registrar(&format!(
        "Equipo: {} | {} | {}",
        equipo.hostname,
        equipo.os,
        equipo.ips.join(", ")
    ));
    let mut enviar =
        |enlace: &mut Enlace<Canal>, texto: String| enlace.enviar(firmante.firmar(&texto));
    enviar(
        &mut enlace,
        DelColector::Auth {
            tenant_id: identidad.tenant_id,
            collector_id: identidad.collector_id,
            version: VERSION.into(),
            platform: plataforma().into(),
            host: Cow::Owned(equipo),
            via: conexion.via,
            relay: relay.map(Into::into),
        }
        .a_json(),
    )?;
    match enlace.esperar(TIMEOUT)? {
        DelServidor::Welcome { server_time } => colector.hora_del_servidor(server_time),
        otro => return Err(inesperado(&otro)),
    }
    conectado();
    let tcp = enlace.tcp();
    tcp.set_read_timeout(Some(PAUSA))
        .map_err(|e| e.to_string())?;

    let (respuesta_lista, respuestas) = mpsc::channel();
    let mut en_curso = 0;
    loop {
        for respuesta in respuestas.try_iter() {
            en_curso -= 1;
            enviar(&mut enlace, respuesta)?;
        }
        // De a una: la siguiente sale cuando el servidor confirma que la guardó.
        if enviada.is_none()
            && let Some((id, mensaje)) = colector.pendiente()
        {
            *enviada = Some(id);
            enviar(&mut enlace, mensaje)?;
        }
        let mensaje = enlace
            .recibir()?
            .map(|texto| serde_json::from_str(&texto))
            .transpose()
            .map_err(|e| format!("mensaje inválido del servidor: {e}"))?;
        match mensaje {
            None | Some(DelServidor::Desconocido) => {}
            Some(DelServidor::Ping { id, .. }) if en_curso == PEDIDOS_A_LA_VEZ => {
                registrar(&format!("Pedido {id} de ping rechazado: {OCUPADO}"));
                enviar(
                    &mut enlace,
                    DelColector::PingResult {
                        id,
                        results: Vec::new().into(),
                        error: Some(OCUPADO.into()),
                    }
                    .a_json(),
                )?;
            }
            Some(DelServidor::Ping {
                id,
                ips,
                timeout_seconds,
                attempts,
                requested_by,
            }) => {
                en_curso += 1;
                let config = Config {
                    interval_seconds: 0,
                    timeout_seconds,
                    attempts,
                    relay: Default::default(),
                    targets: (0..).zip(ips).map(|(id, ip)| Destino { id, ip }).collect(),
                };
                let (redes, respuesta_lista) = (redes.clone(), respuesta_lista.clone());
                thread::spawn(move || {
                    // Falla solo si mientras tanto se cortó la conexión.
                    let _ = respuesta_lista.send(responder_ping(
                        id,
                        &config,
                        &redes,
                        requested_by.as_deref(),
                    ));
                });
            }
            Some(DelServidor::Ports { id, .. }) if en_curso == PEDIDOS_A_LA_VEZ => {
                registrar(&format!("Pedido {id} de puertos rechazado: {OCUPADO}"));
                enviar(
                    &mut enlace,
                    DelColector::PortsResult {
                        id,
                        results: Vec::new().into(),
                        error: Some(OCUPADO.into()),
                    }
                    .a_json(),
                )?;
            }
            Some(DelServidor::Ports {
                id,
                ip,
                ports,
                requested_by,
            }) => {
                en_curso += 1;
                let (redes, respuesta_lista) = (redes.clone(), respuesta_lista.clone());
                thread::spawn(move || {
                    let _ = respuesta_lista.send(responder_puertos(
                        id,
                        &ip,
                        &ports,
                        &redes,
                        requested_by.as_deref(),
                    ));
                });
            }
            Some(DelServidor::Config(config)) => {
                colector.nueva_config(config);
                enviar(&mut enlace, DelColector::Alive.a_json())?;
            }
            Some(DelServidor::Alive { server_time }) => {
                colector.hora_del_servidor(server_time);
                enviar(&mut enlace, DelColector::Alive.a_json())?;
            }
            Some(DelServidor::Ack { batch }) => {
                if enviada.as_deref() == Some(&batch) {
                    colector.confirmada(&batch);
                    *enviada = None;
                }
            }
            Some(otro) => return Err(inesperado(&otro)),
        }
    }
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
        for malo in [
            "",
            "srv",
            "s v:1",
            "srv:",
            ":443",
            "srv:99999",
            "https://srv:443",
        ] {
            assert!(separar_destino(malo).is_err(), "{malo}");
        }
    }
}
