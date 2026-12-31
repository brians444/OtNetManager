//! Una ronda de ping sobre los equipos asignados.

use std::io;
use std::net::Ipv4Addr;
use std::time::Duration;

use crate::ping::Resultado;
use crate::protocolo::Config;
use crate::redes::Redes;

#[derive(Debug, Default, PartialEq)]
pub struct Ronda {
    /// Interfaz y latencia en ms; `None` si no contestó.
    pub resultados: Vec<(u32, Option<f64>)>,
    /// Interfaces fuera de las redes permitidas: no se midieron.
    pub denegadas: usize,
    /// Falla de este equipo, no de los medidos.
    pub error: Option<String>,
}

type Ping<'a> = &'a dyn Fn(&[Ipv4Addr], Duration) -> io::Result<Vec<Resultado>>;

/// Quien contesta un intento ya no se vuelve a probar. Lo que no se pudo enviar
/// (ej. cable desconectado) no se informa: no dice nada sobre el equipo.
pub fn medir(config: &Config, redes: &Redes, ping: Ping) -> Ronda {
    let mut ronda = Ronda::default();
    let mut pendientes: Vec<(u32, Ipv4Addr, bool)> = Vec::new();
    for destino in &config.targets {
        match destino.ip.trim().parse() {
            Ok(ip) if redes.permite(ip) => pendientes.push((destino.id, ip, false)),
            Ok(_) => ronda.denegadas += 1,
            Err(_) => ronda.error = Some(format!("IP no soportada: {}", destino.ip)),
        }
    }

    let timeout = Duration::from_secs(config.timeout_seconds.clamp(1, 60).into());
    for _ in 0..config.attempts.clamp(1, 10) {
        if pendientes.is_empty() {
            break;
        }
        let ips: Vec<_> = pendientes.iter().map(|(_, ip, _)| *ip).collect();
        let respuestas = match ping(&ips, timeout) {
            Ok(respuestas) => respuestas,
            Err(e) => {
                ronda.error = Some(format!("No se pudo hacer ping: {e}"));
                // Lo que falta puede no haberse medido bien: no se da por caído.
                return ronda;
            }
        };
        let mut siguen = Vec::new();
        for ((id, ip, enviado), respuesta) in pendientes.into_iter().zip(respuestas) {
            match respuesta {
                Resultado::Responde(t) => {
                    let ms = (t.as_secs_f64() * 10_000.0).round() / 10.0;
                    ronda.resultados.push((id, Some(ms)));
                }
                Resultado::SinRespuesta => siguen.push((id, ip, true)),
                Resultado::NoEnviado(e) => {
                    ronda.error = Some(format!("No se pudo enviar a {ip}: {e}"));
                    siguen.push((id, ip, enviado));
                }
            }
        }
        pendientes = siguen;
    }
    let caidas = pendientes.into_iter().filter(|(_, _, enviado)| *enviado);
    ronda.resultados.extend(caidas.map(|(id, _, _)| (id, None)));
    ronda
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::protocolo::Destino;
    use std::cell::RefCell;

    fn config(ips: &[&str]) -> Config {
        Config {
            relay: Default::default(),
            interval_seconds: 60,
            timeout_seconds: 1,
            attempts: 3,
            targets: (1..)
                .zip(ips)
                .map(|(id, ip)| Destino {
                    id,
                    ip: ip.to_string(),
                })
                .collect(),
        }
    }

    fn redes() -> Redes {
        Redes::leer("10.0.0.0/8").unwrap()
    }

    #[test]
    fn reintenta_solo_lo_que_no_contesta() {
        let pedidos = RefCell::new(Vec::new());
        let ping = |ips: &[Ipv4Addr], _| {
            pedidos.borrow_mut().push(ips.len());
            let intento = pedidos.borrow().len();
            Ok(ips
                .iter()
                .map(|ip| match ip.octets()[3] {
                    1 => Resultado::Responde(Duration::from_micros(1540)),
                    2 if intento == 2 => Resultado::Responde(Duration::from_millis(3)),
                    4 => Resultado::NoEnviado(io::Error::other("sin ruta")),
                    _ => Resultado::SinRespuesta,
                })
                .collect())
        };
        let ronda = medir(
            &config(&["10.0.0.1", "10.0.0.2", "10.0.0.3", "10.0.0.4", "8.8.8.8"]),
            &redes(),
            &ping,
        );
        assert_eq!(*pedidos.borrow(), [4, 3, 2]);
        assert_eq!(
            ronda.resultados,
            [(1, Some(1.5)), (2, Some(3.0)), (3, None)]
        );
        assert_eq!(ronda.denegadas, 1);
        assert!(ronda.error.unwrap().contains("sin ruta"));
    }

    #[test]
    fn si_no_puede_medir_no_da_nada_por_caido() {
        let ping = |_: &[Ipv4Addr], _| Err(io::Error::other("sin permiso"));
        let ronda = medir(&config(&["10.0.0.1"]), &redes(), &ping);
        assert_eq!(ronda.resultados, []);
        assert!(ronda.error.unwrap().contains("sin permiso"));
    }
}
