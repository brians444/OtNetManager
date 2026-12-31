//! Relay: habla con el servidor en nombre de otros colectores que no llegan a él.
//! No es un túnel: termina las dos conexiones, interpreta cada mensaje y escribe
//! uno nuevo solo si lo reconoce. Lo que mandan los colectores va firmado por
//! ellos: acá se puede retener, pero no cambiar ni repetir.
//!
//! Hacen falta dos habilitaciones: la de este equipo (`relay.txt`) y la de la web,
//! que dice a quiénes. El destino es siempre el servidor del propio relay.

use std::net::{Ipv4Addr, SocketAddrV4, TcpListener, TcpStream};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use aws_lc_rs::signature::{ED25519, UnparsedPublicKey};
use aws_lc_rs::{hmac, rand};
use rustls::ServerConfig;
use serde::Serialize;

use crate::enlace::{Enlace, Fallo, PAUSA_CORTA};
use crate::protocolo::{Autorizados, DelColector, DelServidor, a_hex, de_hex, firma_relay};
use crate::registro::{direcciones, rangos, registrar};
use crate::salida::{self, Acceso, DelRelay, Presentacion, SALTOS, TIMEOUT};
use crate::tls::{self, CanalDeColector};

/// Sin identificarse todavía. Aparte de las sesiones, para que quien no está
/// autorizado no pueda ocupar el lugar de los que sí.
const SALUDOS: usize = 16;
const SESIONES: usize = 64;
/// Cada cuánto se comprueba que una sesión abierta siga autorizada.
const REVISION: Duration = Duration::from_secs(5);
const REINTENTO: Duration = Duration::from_secs(30);
/// Los rechazos se anotan agrupados: si no, alguien podría llenar el registro
/// y borrar lo anterior.
const ENTRE_RECHAZOS: Duration = Duration::from_secs(10);
/// Máximos que usa el servidor en un pedido.
const IPS_POR_PEDIDO: usize = 1024;
const PUERTOS_POR_PEDIDO: usize = 64;
const LARGO_TEXTO: usize = 255;

/// `IP:PUERTO` donde escuchar. Una IP concreta, para no abrirlo en todas las redes.
pub fn leer_direccion(texto: &str) -> Result<SocketAddrV4, String> {
    texto
        .trim()
        .parse()
        .ok()
        .filter(|d: &SocketAddrV4| *d.ip() != Ipv4Addr::UNSPECIFIED && d.port() != 0)
        .ok_or_else(|| {
            format!(
                "Se esperaba IP:PUERTO con una IP de este equipo (ej. 10.20.0.5:8007), no '{}'",
                texto.trim()
            )
        })
}

pub struct Relay<'a, F> {
    acceso: &'a Acceso,
    tls: Arc<ServerConfig>,
    /// Los que autoriza el servidor en este momento.
    autorizados: F,
    saludando: AtomicUsize,
    sesiones: AtomicUsize,
    rechazos: Mutex<(Option<Instant>, u32)>,
}

/// Un lugar ocupado; se libera solo.
struct Lugar<'a>(&'a AtomicUsize);

impl<'a> Lugar<'a> {
    fn tomar(contador: &'a AtomicUsize, maximo: usize) -> Option<Self> {
        let lugar = Lugar(contador);
        (contador.fetch_add(1, Ordering::Relaxed) < maximo).then_some(lugar)
    }
}

impl Drop for Lugar<'_> {
    fn drop(&mut self) {
        self.0.fetch_sub(1, Ordering::Relaxed);
    }
}

impl<'a, F: Fn() -> Autorizados + Sync> Relay<'a, F> {
    pub fn new(acceso: &'a Acceso, autorizados: F) -> Result<Self, String> {
        Ok(Relay {
            acceso,
            tls: tls::servidor_con_clave(&acceso.identidad.clave_privada)?,
            autorizados,
            saludando: AtomicUsize::new(0),
            sesiones: AtomicUsize::new(0),
            rechazos: Mutex::new((None, 0)),
        })
    }

    /// No termina. Si no puede escuchar (al arrancar, la red puede no estar
    /// lista) reintenta: no tiene que impedir que se siga midiendo.
    pub fn escuchar(&self, direccion: SocketAddrV4) -> ! {
        let mut avisado = false;
        loop {
            match TcpListener::bind(direccion) {
                Ok(escucha) => {
                    registrar(&format!("Relay: escucha en {direccion}"));
                    self.atender(&escucha);
                }
                Err(e) if !avisado => {
                    registrar(&format!(
                        "Relay: no se pudo escuchar en {direccion}, se sigue intentando: {e}"
                    ));
                    avisado = true;
                }
                Err(_) => {}
            }
            thread::sleep(REINTENTO);
        }
    }

    fn atender(&self, escucha: &TcpListener) {
        thread::scope(|hilos| {
            loop {
                match escucha.accept() {
                    Ok((tcp, _)) => {
                        // Sin lugar o sin hilos: se cierra y el otro reintenta
                        if let Some(lugar) = Lugar::tomar(&self.saludando, SALUDOS) {
                            let _ = thread::Builder::new()
                                .spawn_scoped(hilos, move || self.recibir(tcp, lugar));
                        }
                    }
                    Err(_) => thread::sleep(Duration::from_secs(1)),
                }
            }
        })
    }

    fn recibir(&self, tcp: TcpStream, saludo: Lugar) {
        let origen = match tcp.peer_addr() {
            Ok(direccion) => direccion.ip(),
            Err(_) => return,
        };
        // Quien no termina el TLS no sabe con quién habla: no hay a quién contestar
        let mut abajo = match tls::aceptar(tcp, self.tls.clone(), TIMEOUT) {
            Ok(canal) => Enlace::con_colector(canal),
            Err(e) => return self.anotar_rechazo(&format!("{origen}: {e}")),
        };
        let (quien, saltos) = match self.identificar(&mut abajo) {
            Ok(identificado) => identificado,
            Err(motivo) => {
                self.anotar_rechazo(&format!("{origen}: {motivo}"));
                return contestar_error(&mut abajo, &motivo);
            }
        };
        drop(saludo);
        abajo.identificado();
        let sesion = Sesion {
            // Otro relay, que a su vez habla por uno de los suyos
            nombre: match saltos {
                0 | 1 => quien.nombre(),
                _ => format!("un colector detrás de {}", quien.nombre()),
            },
            por_otro: saltos > 1,
            quien,
        };
        let nombre = &sesion.nombre;
        let Some(_lugar) = Lugar::tomar(&self.sesiones, SESIONES) else {
            self.anotar_rechazo(&format!("{nombre} desde {origen}: no hay más lugar"));
            return contestar_error(&mut abajo, "tiene demasiadas conexiones");
        };
        let mut arriba = match self.acceso.abrir(saltos + 1) {
            Ok(conexion) => conexion,
            Err(e) => {
                self.anotar_rechazo(&format!("{nombre} desde {origen}: {e}"));
                return contestar_error(&mut abajo, &format!("no llega al servidor: {e}"));
            }
        };
        registrar(&format!("Relay: {nombre} conectado desde {origen}"));
        let listo = DelRelay::Ready {
            collector_id: self.acceso.identidad.collector_id,
            server_fingerprint: self.acceso.huella.to_string(),
        };
        let desafio = DelServidor::Challenge {
            nonce: a_hex(&arriba.nonce),
        };
        let fin = enviar(&mut abajo, &listo)
            .and_then(|()| enviar(&mut abajo, &desafio))
            .and_then(|()| arriba.enlace.no_bloquear())
            .and_then(|()| self.repetir(&sesion, &mut abajo, &mut arriba.enlace));
        if let Err(fallo) = fin {
            registrar(&format!("Relay: {nombre} desconectado: {fallo}"));
        }
    }

    fn identificar(&self, abajo: &mut Enlace<CanalDeColector>) -> Result<(Quien, u32), String> {
        let sin_red = |e: Fallo| format!("no se presentó como un colector ({e})");
        // Sin bloquear se respeta el plazo aunque mande de a un byte
        abajo.no_bloquear().map_err(sin_red)?;
        let mut nonce = [0u8; 32];
        rand::fill(&mut nonce).map_err(|_| "no hay números aleatorios")?;
        let hola = DelRelay::Hello {
            nonce: a_hex(&nonce),
        };
        enviar(abajo, &hola).map_err(sin_red)?;
        let presentacion = abajo.esperar(TIMEOUT).map_err(sin_red)?;
        let saltos = match presentacion {
            Presentacion::Collector { hops, .. } | Presentacion::Code { hops, .. } => hops,
        };
        let quien = reconocer(
            &presentacion,
            &nonce,
            self.acceso.huella.bytes(),
            &(self.autorizados)(),
        )
        .ok_or(
            "este relay no lo tiene autorizado. Si se acaba de autorizar en la web, \
             probar de nuevo en 20 segundos",
        )?;
        if saltos >= SALTOS {
            return Err("hay demasiados relays en cadena".into());
        }
        Ok((quien, saltos))
    }

    /// Repite mensajes en los dos sentidos hasta que una punta se corte.
    fn repetir(
        &self,
        sesion: &Sesion,
        abajo: &mut Enlace<CanalDeColector>,
        arriba: &mut Enlace<tls::Canal>,
    ) -> Result<(), Fallo> {
        let mut revisado = Instant::now();
        let mut ingreso = false;
        loop {
            if revisado.elapsed() >= REVISION {
                if !sesion.quien.sigue_en(&(self.autorizados)()) {
                    abajo.cerrar(1000, "Ya no está autorizado");
                    return Err(Fallo::Otro("ya no está autorizado".into()));
                }
                revisado = Instant::now();
            }
            let mut quieto = true;
            // Si uno no termina de recibir, no se le lee más al otro
            if abajo.libre()? {
                match arriba.recibir() {
                    Ok(None) => {}
                    Ok(Some(texto)) => {
                        quieto = false;
                        match para_colector(&texto) {
                            Ok(mensaje) => {
                                if let Some(pedido) = describir_pedido(&mensaje) {
                                    registrar(&format!("Relay: para {}: {pedido}", sesion.nombre));
                                }
                                enviar(abajo, &mensaje)?;
                            }
                            Err(motivo) => self.anotar_rechazo(&format!(
                                "un mensaje del servidor para {}: {motivo}",
                                sesion.nombre
                            )),
                        }
                    }
                    Err(Fallo::Cerrada(codigo, motivo)) => {
                        abajo.cerrar(codigo, &motivo);
                        return Err(Fallo::Cerrada(codigo, motivo));
                    }
                    Err(fallo) => {
                        abajo.cerrar(1000, "Sin conexión con el servidor");
                        return Err(fallo);
                    }
                }
            }
            if arriba.libre()? {
                match abajo.recibir() {
                    Ok(None) => {}
                    Ok(Some(texto)) => {
                        quieto = false;
                        match para_servidor(&texto, sesion, &mut ingreso) {
                            Ok(mensaje) => enviar(arriba, &mensaje)?,
                            Err(motivo) => {
                                abajo.cerrar(1000, "Mensaje inválido");
                                return Err(Fallo::Otro(format!("mandó {motivo}")));
                            }
                        }
                    }
                    Err(fallo) => {
                        arriba.cerrar(1000, "");
                        return Err(fallo);
                    }
                }
            }
            if quieto {
                thread::sleep(PAUSA_CORTA);
            }
        }
    }

    fn anotar_rechazo(&self, detalle: &str) {
        let mut rechazos = self.rechazos.lock().unwrap_or_else(|e| e.into_inner());
        if rechazos.0.is_some_and(|t| t.elapsed() < ENTRE_RECHAZOS) {
            rechazos.1 += 1;
            return;
        }
        let otros = match rechazos.1 {
            0 => String::new(),
            n => format!(" (y otros {n} antes)"),
        };
        registrar(&format!("Relay: rechazado {detalle}{otros}"));
        *rechazos = (Some(Instant::now()), 0);
    }
}

fn enviar<S: std::io::Read + std::io::Write>(
    enlace: &mut Enlace<S>,
    mensaje: &impl Serialize,
) -> Result<(), Fallo> {
    enlace
        .enviar(serde_json::to_string(mensaje).expect("los mensajes siempre se pueden serializar"))
}

fn contestar_error(abajo: &mut Enlace<CanalDeColector>, motivo: &str) {
    let message = motivo.chars().take(400).collect();
    if enviar(abajo, &DelRelay::Error { message }).is_ok() {
        abajo.cerrar(1000, "");
    }
}

fn es_texto_corto(texto: &str) -> bool {
    texto.len() <= LARGO_TEXTO && !texto.contains(char::is_control)
}

/// Lo que puede llegarle a un colector: solo mensajes conocidos y de tamaño
/// razonable. El que se manda se escribe de nuevo, no es el recibido.
fn para_colector(texto: &str) -> Result<DelServidor, &'static str> {
    let mensaje = serde_json::from_str(texto).map_err(|_| "no se entiende")?;
    let es_ip = |ip: &String| ip.trim().parse::<Ipv4Addr>().is_ok();
    let valido = match &mensaje {
        DelServidor::Challenge { .. } | DelServidor::Desconocido => return Err("no se esperaba"),
        DelServidor::Welcome { .. } | DelServidor::Alive { .. } => true,
        DelServidor::Enrolled { name, .. } => es_texto_corto(name),
        DelServidor::Ack { batch } => es_texto_corto(batch),
        DelServidor::Config(config) => {
            let relay = &config.relay;
            config.targets.iter().all(|d| es_texto_corto(&d.ip))
                && relay
                    .clients
                    .iter()
                    .all(|c| es_texto_corto(&c.name) && es_texto_corto(&c.public_key))
                && relay
                    .codes
                    .iter()
                    .all(|c| es_texto_corto(&c.name) && es_texto_corto(&c.hash))
        }
        DelServidor::Ping {
            ips, requested_by, ..
        } => {
            ips.len() <= IPS_POR_PEDIDO
                && ips.iter().all(es_ip)
                && requested_by.as_deref().is_none_or(es_texto_corto)
        }
        DelServidor::Ports {
            ip,
            ports,
            requested_by,
            ..
        } => {
            es_ip(ip)
                && ports.len() <= PUERTOS_POR_PEDIDO
                && requested_by.as_deref().is_none_or(es_texto_corto)
        }
    };
    if valido {
        Ok(mensaje)
    } else {
        Err("tiene datos inválidos")
    }
}

/// Lo que se le pide hacer en su red. Queda también en el registro del relay.
fn describir_pedido(mensaje: &DelServidor) -> Option<String> {
    let (quien, que) = match mensaje {
        DelServidor::Ping {
            ips, requested_by, ..
        } => (
            requested_by,
            format!("ping a {}", direcciones(ips.iter().map(String::as_str))),
        ),
        DelServidor::Ports {
            ip,
            ports,
            requested_by,
            ..
        } => (
            requested_by,
            format!("puertos TCP de {ip}: {}", rangos(ports, |p| p.to_string())),
        ),
        _ => return None,
    };
    let quien = quien.as_deref().unwrap_or("un usuario de la web");
    Some(format!("pedido de {quien}: {que}"))
}

/// Lo que puede mandar un colector. El contenido firmado se revisa pero no se
/// reescribe, porque dejaría de coincidir con la firma.
fn para_servidor(
    texto: &str,
    sesion: &Sesion,
    ingreso: &mut bool,
) -> Result<DelColector<'static>, &'static str> {
    let mensaje: DelColector =
        serde_json::from_str(texto).map_err(|_| "algo que no se entiende")?;
    match (&sesion.quien, &mensaje) {
        (Quien::Alta { .. }, DelColector::Enroll { .. }) => Ok(mensaje),
        (_, DelColector::Enroll { .. }) if sesion.por_otro && !*ingreso => Ok(mensaje),
        (Quien::Colector { id, .. }, DelColector::Signed { body, .. }) => {
            let contenido: DelColector =
                serde_json::from_str(body).map_err(|_| "algo que no se entiende")?;
            match contenido {
                DelColector::Auth { collector_id, .. }
                    if !*ingreso && (sesion.por_otro || collector_id == *id) =>
                {
                    *ingreso = true;
                    Ok(mensaje)
                }
                DelColector::Alive
                | DelColector::Results { .. }
                | DelColector::PingResult { .. }
                | DelColector::PortsResult { .. }
                    if *ingreso =>
                {
                    Ok(mensaje)
                }
                _ => Err("un mensaje que no corresponde"),
            }
        }
        _ => Err("un mensaje que no corresponde"),
    }
}

/// Una conexión ya autorizada.
struct Sesion {
    quien: Quien,
    nombre: String,
    /// Se conectó un relay en nombre de otro colector. Cuál es lo comprueba el
    /// servidor, por la firma.
    por_otro: bool,
}

/// Quién se conectó a este relay.
#[derive(Debug, PartialEq)]
enum Quien {
    Colector {
        id: u32,
        nombre: String,
        clave: String,
    },
    Alta {
        nombre: String,
        codigo: String,
    },
}

impl Quien {
    fn nombre(&self) -> String {
        match self {
            Quien::Colector { nombre, .. } => format!("'{nombre}'"),
            Quien::Alta { nombre, .. } => format!("'{nombre}' (alta)"),
        }
    }

    fn sigue_en(&self, autorizados: &Autorizados) -> bool {
        match self {
            Quien::Colector { clave, .. } => {
                autorizados.clients.iter().any(|c| c.public_key == *clave)
            }
            Quien::Alta { codigo, .. } => autorizados.codes.iter().any(|c| c.hash == *codigo),
        }
    }
}

fn reconocer(
    presentacion: &Presentacion,
    nonce: &[u8],
    huella: &[u8],
    autorizados: &Autorizados,
) -> Option<Quien> {
    match presentacion {
        Presentacion::Collector {
            collector_id,
            signature,
            ..
        } => {
            let cliente = autorizados.clients.iter().find(|c| c.id == *collector_id)?;
            UnparsedPublicKey::new(&ED25519, de_hex(&cliente.public_key)?)
                .verify(&firma_relay(huella, nonce), &de_hex(signature)?)
                .ok()?;
            Some(Quien::Colector {
                id: cliente.id,
                nombre: cliente.name.clone(),
                clave: cliente.public_key.clone(),
            })
        }
        Presentacion::Code { proof, .. } => {
            let prueba = de_hex(proof)?;
            let codigo = autorizados.codes.iter().find(|c| {
                de_hex(&c.hash).is_some_and(|resumen| {
                    hmac::verify(&salida::clave_de_codigo(&resumen), nonce, &prueba).is_ok()
                })
            })?;
            Some(Quien::Alta {
                nombre: codigo.name.clone(),
                codigo: codigo.hash.clone(),
            })
        }
    }
}

#[cfg(test)]
mod tests;
