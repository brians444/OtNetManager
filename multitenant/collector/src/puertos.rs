//! Escaneo de puertos TCP a pedido. Solo abre y cierra la conexión: no manda
//! datos, para no confundir a equipos industriales.

use std::io::{self, ErrorKind};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::sync::{Mutex, TryLockError};
use std::thread;
use std::time::Duration;

use crate::protocolo::Puerto;
use crate::redes::Redes;

/// Por pedido. La web divide un rango grande en varios. Si cambia este valor o
/// los dos siguientes, cambiarlo también en `backend/app/core/collector_link.py`.
const MAXIMO: usize = 64;
/// Conexiones simultáneas. Pocas a propósito: muchos PLC aceptan menos de diez.
const A_LA_VEZ: usize = 4;
/// Windows reintenta cuando rechazan la conexión y tarda unos 2 s en informarlo:
/// con menos, un puerto cerrado parecería filtrado.
const TIMEOUT: Duration = Duration::from_secs(3);

/// Uno por colector, aunque se reconecte mientras corre.
static EN_USO: Mutex<()> = Mutex::new(());

#[derive(Debug, Default, PartialEq)]
pub struct Escaneo {
    /// En orden. Los que no se pudieron probar no están.
    pub resultados: Vec<(u16, Puerto)>,
    pub error: Option<String>,
}

impl Escaneo {
    fn fallido(error: &str) -> Self {
        Escaneo {
            resultados: Vec::new(),
            error: Some(error.to_string()),
        }
    }
}

pub fn escanear(ip: &str, puertos: &[u16], redes: &Redes) -> Escaneo {
    let ip: Ipv4Addr = match ip.trim().parse() {
        Ok(ip) if redes.permite(ip) => ip,
        Ok(_) => return Escaneo::fallido("la dirección está fuera de sus redes permitidas"),
        Err(_) => return Escaneo::fallido("solo se pueden escanear direcciones IPv4"),
    };
    if puertos.len() > MAXIMO {
        return Escaneo::fallido("se pidieron demasiados puertos");
    }
    let _turno = match EN_USO.try_lock() {
        Ok(turno) => turno,
        Err(TryLockError::Poisoned(e)) => e.into_inner(),
        Err(TryLockError::WouldBlock) => {
            return Escaneo::fallido("está haciendo otro escaneo de puertos, probar en un minuto");
        }
    };

    let pendientes = Mutex::new(puertos.iter().copied());
    let escaneo = Mutex::new(Escaneo::default());
    thread::scope(|hilos| {
        for _ in 0..A_LA_VEZ {
            hilos.spawn(|| {
                loop {
                    let Some(puerto) = pendientes.lock().expect("falló otro hilo").next() else {
                        return;
                    };
                    let conexion =
                        TcpStream::connect_timeout(&SocketAddr::from((ip, puerto)), TIMEOUT);
                    let mut escaneo = escaneo.lock().expect("falló otro hilo");
                    match interpretar(conexion.map(drop)) {
                        Ok(estado) => escaneo.resultados.push((puerto, estado)),
                        Err(e) => escaneo.error = Some(format!("no se pudo conectar: {e}")),
                    }
                }
            });
        }
    });
    let mut escaneo = escaneo.into_inner().expect("falló otro hilo");
    escaneo.resultados.sort_by_key(|(puerto, _)| *puerto);
    escaneo
}

/// `Err` si la falla es de este equipo: no dice nada sobre el puerto.
fn interpretar(conexion: io::Result<()>) -> io::Result<Puerto> {
    match conexion {
        Ok(()) => Ok(Puerto::Open),
        Err(e) => match e.kind() {
            ErrorKind::ConnectionRefused | ErrorKind::ConnectionReset => Ok(Puerto::Closed),
            ErrorKind::TimedOut | ErrorKind::HostUnreachable => Ok(Puerto::Filtered),
            _ => Err(e),
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    #[test]
    fn distingue_abierto_de_cerrado() {
        let redes = Redes::leer("127.0.0.0/8").unwrap();
        let escucha = TcpListener::bind("127.0.0.1:0").unwrap();
        let abierto = escucha.local_addr().unwrap().port();
        let cerrado = {
            let otro = TcpListener::bind("127.0.0.1:0").unwrap();
            otro.local_addr().unwrap().port()
        };
        let mut esperado = vec![(abierto, Puerto::Open), (cerrado, Puerto::Closed)];
        esperado.sort_by_key(|(puerto, _)| *puerto);
        // Los rechazados no ocupan el turno, así que van en el mismo test.
        let escaneo = escanear("127.0.0.1", &[cerrado, abierto], &redes);
        assert_eq!((escaneo.resultados, escaneo.error), (esperado, None));

        let _turno = EN_USO.lock().unwrap();
        let ocupado = escanear("127.0.0.1", &[abierto], &redes);
        assert!(ocupado.error.unwrap().contains("otro escaneo"));
    }

    #[test]
    fn rechaza_lo_que_no_corresponde() {
        let redes = Redes::leer("10.0.0.0/8").unwrap();
        for (ip, cantidad, motivo) in [
            ("192.168.0.1", 1, "redes permitidas"),
            ("equipo", 1, "IPv4"),
            ("10.0.0.1", MAXIMO + 1, "demasiados"),
        ] {
            let escaneo = escanear(ip, &vec![80; cantidad], &redes);
            assert_eq!(escaneo.resultados, []);
            assert!(escaneo.error.unwrap().contains(motivo), "{ip}");
        }
    }

    #[test]
    fn una_falla_propia_no_es_un_puerto_cerrado() {
        let falla = |kind: ErrorKind| interpretar(Err(kind.into())).ok();
        assert_eq!(falla(ErrorKind::TimedOut), Some(Puerto::Filtered));
        assert_eq!(falla(ErrorKind::NetworkUnreachable), None);
    }
}
