//! Ping IPv4 con sockets ICMP, con el mismo código en Windows y Linux.
//!
//! Permisos: Microsoft documenta que en Windows hay que ser administrador,
//! aunque en un Windows 10 de prueba no hizo falta. En Linux alcanza con estar en
//! `net.ipv4.ping_group_range` o tener la capacidad CAP_NET_RAW.

use std::io::{self, ErrorKind};
use std::net::{IpAddr, Ipv4Addr, SocketAddr, UdpSocket};
use std::time::{Duration, Instant};

use socket2::{Domain, Protocol, Socket, Type};

const ECHO_REQUEST: u8 = 8;
const ECHO_REPLY: u8 = 0;
const CABECERA: usize = 8;
/// Se envían de a tandas para no desbordar el buffer de recepción.
const TANDA: usize = 64;

/// Dato aleatorio que vuelve en la respuesta. Un socket crudo recibe el ICMP de
/// todo el equipo: esto separa lo nuestro de otros programas y tandas viejas.
type Marca = [u8; 16];

#[derive(Debug)]
pub enum Resultado {
    Responde(Duration),
    SinRespuesta,
    /// Falla local (ej. sin ruta): no dice nada sobre el destino.
    NoEnviado(io::Error),
}

/// Un ping por IP, en paralelo. Devuelve los resultados en el mismo orden.
/// `Err` significa que no se pudo medir, no que los equipos estén caídos.
pub fn ping(ips: &[Ipv4Addr], timeout: Duration) -> io::Result<Vec<Resultado>> {
    let socket = abrir()?;
    let mut resultados = Vec::with_capacity(ips.len());
    for tanda in ips.chunks(TANDA) {
        resultados.extend(ping_tanda(&socket, tanda, timeout)?);
    }
    Ok(resultados)
}

/// Por qué no se puede hacer ping desde este proceso, si es así.
pub fn impedimento() -> Option<String> {
    abrir().err().map(|e| e.to_string())
}

/// Primero el socket ICMP sin privilegios, que solo existe en Linux; si no se
/// puede, uno crudo.
fn abrir() -> io::Result<UdpSocket> {
    let socket = Socket::new(Domain::IPV4, Type::DGRAM, Some(Protocol::ICMPV4))
        .or_else(|_| Socket::new(Domain::IPV4, Type::RAW, Some(Protocol::ICMPV4)))
        .map_err(|e| match e.kind() {
            ErrorKind::PermissionDenied => io::Error::new(e.kind(), SIN_PERMISO),
            _ => e,
        })?;
    // UdpSocket solo aporta send_to y recv_from: el protocolo sigue siendo ICMP.
    Ok(socket.into())
}

const SIN_PERMISO: &str = if cfg!(windows) {
    "falta permiso: ejecutar como administrador"
} else {
    "falta permiso: ejecutar como root o dar CAP_NET_RAW al ejecutable"
};

fn ping_tanda(
    socket: &UdpSocket,
    ips: &[Ipv4Addr],
    timeout: Duration,
) -> io::Result<Vec<Resultado>> {
    let mut marca: Marca = [0; 16];
    aws_lc_rs::rand::fill(&mut marca).map_err(|_| io::Error::other("sin datos aleatorios"))?;

    let mut resultados = Vec::with_capacity(ips.len());
    let mut enviados = Vec::with_capacity(ips.len());
    let mut pendientes = 0;
    for (secuencia, ip) in ips.iter().enumerate() {
        let paquete = armar_pedido(secuencia as u16, &marca);
        enviados.push(Instant::now());
        resultados.push(match socket.send_to(&paquete, (*ip, 0)) {
            Ok(_) => {
                pendientes += 1;
                Resultado::SinRespuesta
            }
            Err(e) => Resultado::NoEnviado(e),
        });
    }

    let limite = Instant::now() + timeout;
    let mut buffer = [0u8; 1500];
    while pendientes > 0 {
        let resta = limite.saturating_duration_since(Instant::now());
        if resta.is_zero() {
            break;
        }
        socket.set_read_timeout(Some(resta))?;
        let (largo, origen) = match socket.recv_from(&mut buffer) {
            Ok(recibido) => recibido,
            // Vencimiento: Linux informa WouldBlock y Windows TimedOut. Los demás
            // son avisos sobre un destino puntual, no fallas del socket.
            Err(e)
                if matches!(
                    e.kind(),
                    ErrorKind::WouldBlock
                        | ErrorKind::TimedOut
                        | ErrorKind::Interrupted
                        | ErrorKind::ConnectionReset
                        | ErrorKind::HostUnreachable
                        | ErrorKind::NetworkUnreachable
                ) =>
            {
                continue;
            }
            Err(e) => return Err(e),
        };
        let Some(i) = leer_respuesta(&buffer[..largo], &marca).map(usize::from) else {
            continue;
        };
        // Si contesta otro equipo, no prueba que el destino esté en línea.
        let coincide = ips.get(i).is_some_and(|ip| es_ip(origen, *ip));
        if coincide && matches!(resultados[i], Resultado::SinRespuesta) {
            resultados[i] = Resultado::Responde(enviados[i].elapsed());
            pendientes -= 1;
        }
    }
    Ok(resultados)
}

fn es_ip(origen: SocketAddr, ip: Ipv4Addr) -> bool {
    origen.ip() == IpAddr::V4(ip)
}

fn armar_pedido(secuencia: u16, marca: &Marca) -> Vec<u8> {
    let id = std::process::id() as u16;
    let mut paquete = vec![ECHO_REQUEST, 0, 0, 0];
    paquete.extend(id.to_be_bytes());
    paquete.extend(secuencia.to_be_bytes());
    paquete.extend(marca);
    let suma = checksum(&paquete);
    paquete[2..4].copy_from_slice(&suma.to_be_bytes());
    paquete
}

/// Secuencia de la respuesta, o `None` si el paquete no es una respuesta
/// nuestra. Acepta el paquete con cabecera IP (socket crudo) o sin ella.
fn leer_respuesta(paquete: &[u8], marca: &Marca) -> Option<u16> {
    let primero = *paquete.first()?;
    let icmp = if primero >> 4 == 4 {
        paquete.get(usize::from(primero & 0x0f) * 4..)?
    } else {
        paquete
    };
    if icmp.get(..2)? != [ECHO_REPLY, 0] || icmp.get(CABECERA..)? != marca {
        return None;
    }
    Some(u16::from_be_bytes([icmp[6], icmp[7]]))
}

/// Suma de verificación de internet (RFC 1071).
fn checksum(datos: &[u8]) -> u16 {
    let mut suma: u32 = datos
        .chunks(2)
        .map(|par| u32::from(par[0]) << 8 | u32::from(*par.get(1).unwrap_or(&0)))
        .sum();
    while suma > 0xffff {
        suma = (suma & 0xffff) + (suma >> 16);
    }
    !(suma as u16)
}

#[cfg(test)]
mod tests {
    use super::*;

    const MARCA: Marca = *b"0123456789abcdef";

    fn respuesta(secuencia: u16) -> Vec<u8> {
        let mut paquete = armar_pedido(secuencia, &MARCA);
        paquete[0] = ECHO_REPLY;
        paquete
    }

    #[test]
    fn checksum_conocido() {
        // Ejemplo del RFC 1071: la suma es 0xddf2 y se devuelve su complemento.
        let datos = [0x00, 0x01, 0xf2, 0x03, 0xf4, 0xf5, 0xf6, 0xf7];
        assert_eq!(checksum(&datos), !0xddf2);
        assert_eq!(checksum(&armar_pedido(7, &MARCA)), 0);
    }

    #[test]
    fn respuesta_con_y_sin_cabecera_ip() {
        let sin = respuesta(300);
        let mut con = vec![0u8; 24]; // cabecera de 24 bytes: incluye opciones
        con[0] = 0x46;
        con.extend(&sin);
        assert_eq!(leer_respuesta(&sin, &MARCA), Some(300));
        assert_eq!(leer_respuesta(&con, &MARCA), Some(300));
    }

    #[test]
    fn ignora_lo_ajeno() {
        let pedido = armar_pedido(1, &MARCA);
        assert_eq!(leer_respuesta(&pedido, &MARCA), None, "pedido propio");
        assert_eq!(leer_respuesta(&respuesta(1), &[0; 16]), None, "otra marca");
        for largo in 0..respuesta(1).len() {
            assert_eq!(leer_respuesta(&respuesta(1)[..largo], &MARCA), None);
        }
        assert_eq!(leer_respuesta(&[0x4f, 0, 0], &MARCA), None, "IP cortada");
    }

    #[test]
    #[ignore = "necesita permiso para sockets ICMP; correr con --include-ignored"]
    fn ping_real() {
        // 192.0.2.0/24 está reservada para ejemplos (RFC 5737): nadie responde.
        let ips = [
            Ipv4Addr::LOCALHOST,
            Ipv4Addr::new(192, 0, 2, 1),
            Ipv4Addr::LOCALHOST,
        ];
        let resultados = ping(&ips, Duration::from_millis(500)).unwrap();
        assert!(matches!(resultados[0], Resultado::Responde(_)));
        assert!(!matches!(resultados[1], Resultado::Responde(_)));
        assert!(matches!(resultados[2], Resultado::Responde(_)));
    }
}
