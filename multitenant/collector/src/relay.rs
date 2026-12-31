//! Relay: deja salir por este equipo a otros colectores que no llegan al servidor.
//! Hacen falta dos habilitaciones: la de este equipo (`relay.txt`) y la de la web,
//! que dice a quiénes. El destino es siempre el del propio relay: el que se
//! conecta no puede elegirlo, y lo que pasa va cifrado de punta a punta.

use std::io::{ErrorKind, Read, Write};
use std::net::{Ipv4Addr, Shutdown, SocketAddrV4, TcpListener, TcpStream};
use std::sync::Mutex;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::thread;
use std::time::{Duration, Instant};

use aws_lc_rs::signature::{ED25519, UnparsedPublicKey};
use aws_lc_rs::{hmac, rand};

use crate::protocolo::{Autorizados, a_hex, de_hex, firma_relay};
use crate::registro::registrar;
use crate::salida::{self, Acceso, DelRelay, Presentacion, SALTOS};

/// Sin identificarse todavía. Aparte de los túneles, para que quien no está
/// autorizado no pueda ocupar el lugar de los que sí.
const SALUDOS: usize = 16;
const TUNELES: usize = 64;
const TIMEOUT: Duration = Duration::from_secs(10);
/// Servidor y colector se hablan cada 15 s en los dos sentidos.
const SILENCIO: Duration = Duration::from_secs(90);
/// Cada cuánto se comprueba que un túnel abierto siga autorizado.
const REVISION: Duration = Duration::from_secs(5);
const REINTENTO: Duration = Duration::from_secs(30);
/// Los rechazos se anotan agrupados: si no, alguien podría llenar el registro
/// y borrar lo anterior.
const ENTRE_RECHAZOS: Duration = Duration::from_secs(10);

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
    /// Los que autoriza el servidor en este momento.
    autorizados: F,
    saludando: AtomicUsize,
    tuneles: AtomicUsize,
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
    pub fn new(acceso: &'a Acceso, autorizados: F) -> Self {
        Relay {
            acceso,
            autorizados,
            saludando: AtomicUsize::new(0),
            tuneles: AtomicUsize::new(0),
            rechazos: Mutex::new((None, 0)),
        }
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

    fn recibir(&self, mut tcp: TcpStream, saludo: Lugar) {
        let origen = match tcp.peer_addr() {
            Ok(direccion) => direccion.ip(),
            Err(_) => return,
        };
        let (quien, saltos) = match self.identificar(&mut tcp) {
            Ok(identificado) => identificado,
            Err(motivo) => {
                self.anotar_rechazo(&format!("{origen}: {motivo}"));
                contestar_error(&mut tcp, motivo);
                return;
            }
        };
        drop(saludo);
        let nombre = quien.nombre();
        let Some(_lugar) = Lugar::tomar(&self.tuneles, TUNELES) else {
            self.anotar_rechazo(&format!("{nombre} desde {origen}: no hay más lugar"));
            contestar_error(&mut tcp, "tiene demasiadas conexiones");
            return;
        };
        let ruta = match self.acceso.abrir(saltos + 1) {
            Ok(ruta) => ruta,
            Err(e) => {
                self.anotar_rechazo(&format!("{nombre} desde {origen}: {e}"));
                contestar_error(&mut tcp, &format!("no llega al servidor: {e}"));
                return;
            }
        };
        let listo = DelRelay::Ready {
            collector_id: self.acceso.identidad.collector_id,
        };
        if salida::enviar(&mut tcp, &listo).is_err() {
            return;
        }
        registrar(&format!("Relay: {nombre} conectado desde {origen}"));
        let sigue = || quien.sigue_en(&(self.autorizados)());
        thread::scope(|hilos| {
            hilos.spawn(|| copiar(&tcp, &ruta.tcp, &sigue));
            copiar(&ruta.tcp, &tcp, &sigue);
        });
        registrar(&format!("Relay: {nombre} desconectado"));
    }

    fn identificar(&self, tcp: &mut TcpStream) -> Result<(Quien, u32), &'static str> {
        let sin_red = |_| "se cortó la conexión";
        tcp.set_nodelay(true).map_err(sin_red)?;
        tcp.set_write_timeout(Some(TIMEOUT)).map_err(sin_red)?;
        let mut nonce = [0u8; 32];
        rand::fill(&mut nonce).map_err(|_| "no hay números aleatorios")?;
        let desafio = DelRelay::Challenge {
            nonce: a_hex(&nonce),
        };
        salida::enviar(tcp, &desafio).map_err(sin_red)?;
        let presentacion =
            salida::recibir(tcp, TIMEOUT).map_err(|_| "no se presentó como un colector")?;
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
            return Err("hay demasiados relays en cadena");
        }
        Ok((quien, saltos))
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

fn contestar_error(tcp: &mut TcpStream, motivo: &str) {
    // Que entre en una línea de las que acepta el otro
    let message = motivo.chars().take(400).collect();
    let _ = salida::enviar(tcp, &DelRelay::Error { message });
}

/// Quién abrió un túnel.
#[derive(Debug, PartialEq)]
enum Quien {
    Colector { nombre: String, clave: String },
    Alta { nombre: String, codigo: String },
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

/// Pasa bytes en un sentido hasta que se cierre, se calle o deje de estar autorizado.
fn copiar(mut de: &TcpStream, mut a: &TcpStream, sigue: &(dyn Fn() -> bool + Sync)) {
    let mut bytes = [0u8; 16 * 1024];
    let (mut ultimo, mut revisado) = (Instant::now(), Instant::now());
    let _ = de.set_read_timeout(Some(REVISION));
    loop {
        if revisado.elapsed() >= REVISION {
            if !sigue() {
                break;
            }
            revisado = Instant::now();
        }
        match de.read(&mut bytes) {
            Ok(0) => {
                // Solo este sentido: en el otro puede quedar algo por entregar
                let _ = a.shutdown(Shutdown::Write);
                return;
            }
            Ok(n) => {
                ultimo = Instant::now();
                if a.write_all(&bytes[..n]).is_err() {
                    break;
                }
            }
            Err(e) if e.kind() == ErrorKind::Interrupted => {}
            Err(e)
                if matches!(e.kind(), ErrorKind::WouldBlock | ErrorKind::TimedOut)
                    && ultimo.elapsed() < SILENCIO => {}
            Err(_) => break,
        }
    }
    let _ = de.shutdown(Shutdown::Both);
    let _ = a.shutdown(Shutdown::Both);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::carpeta::Identidad;
    use crate::codigo::Codigo;
    use crate::protocolo::{ClienteAutorizado, CodigoAutorizado};
    use crate::salida::Salidas;
    use crate::tls::Huella;
    use aws_lc_rs::digest;
    use aws_lc_rs::signature::{Ed25519KeyPair, KeyPair};

    const SECRETO: [u8; 10] = [7; 10];

    fn acceso(id: u32, servidor: &str, salidas: &str) -> Acceso {
        let clave = Ed25519KeyPair::generate().unwrap();
        let identidad = Identidad {
            servidor: servidor.into(),
            huella: "ab".repeat(32),
            tenant_id: 1,
            collector_id: id,
            clave_privada: a_hex(clave.to_pkcs8().unwrap().as_ref()),
        };
        Acceso::new(identidad, Salidas::leer(salidas).unwrap()).unwrap()
    }

    fn autorizar(clientes: &[&Acceso]) -> Autorizados {
        Autorizados {
            clients: clientes
                .iter()
                .map(|acceso| ClienteAutorizado {
                    id: acceso.identidad.collector_id,
                    name: format!("C{}", acceso.identidad.collector_id),
                    public_key: a_hex(acceso.clave.public_key().as_ref()),
                })
                .collect(),
            codes: vec![CodigoAutorizado {
                name: "nuevo".into(),
                hash: a_hex(digest::digest(&digest::SHA256, &SECRETO).as_ref()),
            }],
        }
    }

    /// Relay corriendo hasta que termine el proceso de test.
    fn levantar(
        acceso: Acceso,
        autorizados: impl Fn() -> Autorizados + Send + Sync + 'static,
    ) -> String {
        let escucha = TcpListener::bind("127.0.0.1:0").unwrap();
        let direccion = escucha.local_addr().unwrap().to_string();
        thread::spawn(move || Relay::new(&acceso, autorizados).atender(&escucha));
        direccion
    }

    /// Devuelve en mayúsculas lo que recibe.
    fn servidor() -> String {
        let escucha = TcpListener::bind("127.0.0.1:0").unwrap();
        let direccion = escucha.local_addr().unwrap().to_string();
        thread::spawn(move || {
            for tcp in escucha.incoming() {
                thread::spawn(move || {
                    let mut tcp = tcp.unwrap();
                    let mut bytes = [0; 100];
                    while let Ok(n @ 1..) = tcp.read(&mut bytes) {
                        let _ = tcp.write_all(&bytes[..n].to_ascii_uppercase());
                    }
                });
            }
        });
        direccion
    }

    fn eco(tcp: &mut TcpStream) -> String {
        tcp.write_all(b"hola").unwrap();
        let mut bytes = [0; 4];
        tcp.read_exact(&mut bytes).unwrap();
        String::from_utf8(bytes.to_vec()).unwrap()
    }

    #[test]
    fn tres_saltos_hasta_el_servidor() {
        let servidor = servidor();
        let a = acceso(1, &servidor, "directo");
        // Los de atrás no conocen un servidor alcanzable: no lo eligen ellos
        let nadie = "198.51.100.1:1";
        let b_sin_salida = acceso(2, nadie, "directo");
        let permiso = autorizar(&[&b_sin_salida]);
        let relay_a = levantar(a, move || permiso.clone());
        let b = Acceso {
            salidas: Salidas::leer(&relay_a).unwrap(),
            ..b_sin_salida
        };
        let c = acceso(3, nadie, "directo");
        let permiso = autorizar(&[&c]);
        let relay_b = levantar(b, move || permiso.clone());
        let c = Acceso {
            salidas: Salidas::leer(&relay_b).unwrap(),
            ..c
        };
        let mut ruta = c.abrir(1).unwrap();
        assert_eq!((ruta.via, eco(&mut ruta.tcp)), (Some(2), "HOLA".into()));

        // Alta a través de los dos relays, solo con el código
        let codigo = |secreto| Codigo {
            tenant_id: 1,
            secreto,
            huella: Huella::parcial(&[0; 16]),
        };
        let salidas = Salidas::leer(&relay_b).unwrap();
        let mut ruta = salida::abrir_con_codigo(nadie, &salidas, &codigo(SECRETO)).unwrap();
        assert_eq!(eco(&mut ruta.tcp), "HOLA");
        let error = salida::abrir_con_codigo(nadie, &salidas, &codigo([8; 10])).err();
        assert!(error.unwrap().contains("no lo tiene autorizado"));

        // Dos más lejos ya son cinco en cadena; el motivo llega hasta el origen
        assert!(c.abrir(2).is_ok());
        assert!(c.abrir(3).err().unwrap().contains("demasiados relays"));
        assert!(c.abrir(4).err().unwrap().contains("demasiados relays"));
    }

    #[test]
    fn no_se_puede_elegir_el_destino() {
        let prohibido = TcpListener::bind("127.0.0.1:0").unwrap();
        prohibido.set_nonblocking(true).unwrap();
        let destino = prohibido.local_addr().unwrap();
        let cliente = acceso(2, &destino.to_string(), "directo");
        let permiso = autorizar(&[&cliente]);
        let relay = levantar(acceso(1, &servidor(), "directo"), move || permiso.clone());

        let mut tcp = TcpStream::connect(&relay).unwrap();
        let DelRelay::Challenge { nonce } = salida::recibir(&mut tcp, TIMEOUT).unwrap() else {
            panic!("sin desafío");
        };
        let mensaje = firma_relay(cliente.huella.bytes(), &de_hex(&nonce).unwrap());
        salida::enviar(
            &mut tcp,
            &serde_json::json!({
                "type": "collector", "collector_id": 2, "hops": 1,
                "signature": a_hex(cliente.clave.sign(&mensaje).as_ref()),
                "server": destino, "host": "127.0.0.1", "port": destino.port(), "target": destino,
            }),
        )
        .unwrap();
        let listo = salida::recibir(&mut tcp, TIMEOUT).unwrap();
        assert!(matches!(listo, DelRelay::Ready { collector_id: 1 }));
        // Tampoco pidiéndolo como a un proxy: es texto que recibe el servidor
        let pedido = format!("connect {destino}");
        tcp.write_all(pedido.as_bytes()).unwrap();
        let mut recibido = vec![0; pedido.len()];
        tcp.read_exact(&mut recibido).unwrap();
        assert_eq!(recibido, pedido.to_ascii_uppercase().as_bytes());
        assert_eq!(
            prohibido.accept().err().unwrap().kind(),
            ErrorKind::WouldBlock
        );
    }

    #[test]
    fn rechaza_a_los_demas() {
        let (cliente, otro) = (acceso(2, "x:1", "directo"), acceso(2, "x:1", "directo"));
        let ajeno = acceso(3, "x:1", "directo");
        let autorizados = autorizar(&[&cliente]);
        let presentar = |quien: &Acceso, huella: &[u8], nonce: &[u8]| {
            let presentacion = Presentacion::Collector {
                collector_id: quien.identidad.collector_id,
                signature: a_hex(quien.clave.sign(&firma_relay(huella, nonce)).as_ref()),
                hops: 1,
            };
            reconocer(&presentacion, &[1; 32], &[0xab; 32], &autorizados).is_some()
        };
        assert!(presentar(&cliente, &[0xab; 32], &[1; 32]));
        assert!(!presentar(&otro, &[0xab; 32], &[1; 32]), "otra clave");
        assert!(!presentar(&ajeno, &[0xab; 32], &[1; 32]), "no autorizado");
        assert!(!presentar(&cliente, &[0xab; 32], &[2; 32]), "firma vieja");
        assert!(!presentar(&cliente, &[0; 32], &[1; 32]), "otro servidor");
    }

    #[test]
    fn al_quitar_la_autorizacion_se_corta() {
        let cliente = acceso(2, "x:1", "directo");
        let permiso = autorizar(&[&cliente]);
        static QUITADA: AtomicUsize = AtomicUsize::new(0);
        let relay = levantar(acceso(1, &servidor(), "directo"), move || {
            match QUITADA.load(Ordering::Relaxed) {
                0 => permiso.clone(),
                _ => Autorizados::default(),
            }
        });
        let cliente = Acceso {
            salidas: Salidas::leer(&relay).unwrap(),
            ..cliente
        };
        let mut ruta = cliente.abrir(1).unwrap();
        assert_eq!(eco(&mut ruta.tcp), "HOLA");
        QUITADA.store(1, Ordering::Relaxed);
        ruta.tcp.set_read_timeout(Some(REVISION * 3)).unwrap();
        assert!(matches!(ruta.tcp.read(&mut [0; 1]), Ok(0)) || ruta.tcp.write_all(b"x").is_err());
        assert!(cliente.abrir(1).is_err());
    }

    #[test]
    fn direccion_concreta() {
        assert!(leer_direccion("10.20.0.5:8007\n").is_ok());
        for mala in ["0.0.0.0:8007", "10.20.0.5", "10.20.0.5:0", "equipo:8007"] {
            assert!(leer_direccion(mala).is_err(), "{mala}");
        }
    }
}
