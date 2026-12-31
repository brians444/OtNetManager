//! Datos del equipo donde corre el colector, para reconocerlo desde la web.

use std::net::{IpAddr, Ipv4Addr, UdpSocket};

use serde::{Deserialize, Serialize};

use crate::redes::Redes;

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Equipo {
    pub hostname: String,
    pub os: String,
    /// Desde las que llega al servidor y a sus redes: son las que ven los equipos.
    pub ips: Vec<String>,
}

/// `hacia_el_servidor`: dirección propia en la conexión abierta.
pub fn datos(hacia_el_servidor: Option<IpAddr>, redes: &Redes) -> Equipo {
    let mut ips: Vec<IpAddr> = hacia_el_servidor.into_iter().collect();
    for destino in redes.ejemplos() {
        if let Some(ip) = origen_hacia(destino)
            && !ips.contains(&ip)
        {
            ips.push(ip);
        }
    }
    Equipo {
        hostname: hostname(),
        os: sistema(),
        ips: ips.iter().map(IpAddr::to_string).collect(),
    }
}

/// Dirección que usaría el equipo para llegar a otro. En UDP conectar no manda
/// nada: solo consulta la tabla de rutas.
fn origen_hacia(destino: Ipv4Addr) -> Option<IpAddr> {
    let socket = UdpSocket::bind((Ipv4Addr::UNSPECIFIED, 0)).ok()?;
    socket.connect((destino, 9)).ok()?;
    let ip = socket.local_addr().ok()?.ip();
    (!ip.is_unspecified() && !ip.is_loopback()).then_some(ip)
}

#[cfg(windows)]
fn hostname() -> String {
    std::env::var("COMPUTERNAME").unwrap_or_default()
}

#[cfg(unix)]
fn hostname() -> String {
    std::fs::read_to_string("/proc/sys/kernel/hostname")
        .map(|nombre| nombre.trim().to_string())
        .unwrap_or_default()
}

#[cfg(windows)]
fn sistema() -> String {
    let Ok(clave) =
        windows_registry::LOCAL_MACHINE.open(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion")
    else {
        return "Windows".into();
    };
    let leer = |nombre| clave.get_string(nombre).unwrap_or_default();
    nombre_de_windows(&leer("ProductName"), &leer("CurrentBuildNumber"))
}

/// Windows 11 se sigue llamando "Windows 10" en el registro.
#[cfg(windows)]
fn nombre_de_windows(producto: &str, compilacion: &str) -> String {
    let producto = match producto.strip_prefix("Windows 10") {
        Some(resto) if compilacion.parse::<u32>().is_ok_and(|n| n >= 22_000) => {
            format!("Windows 11{resto}")
        }
        _ => producto.to_string(),
    };
    format!("{producto} ({compilacion})")
}

#[cfg(unix)]
fn sistema() -> String {
    let texto = std::fs::read_to_string("/etc/os-release").unwrap_or_default();
    texto
        .lines()
        .find_map(|linea| linea.strip_prefix("PRETTY_NAME="))
        .map_or("Linux".into(), |nombre| nombre.trim_matches('"').into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn datos_de_este_equipo() {
        let servidor = IpAddr::from([10, 9, 8, 7]);
        let equipo = datos(Some(servidor), &Redes::leer("127.0.0.0/8").unwrap());
        assert!(!equipo.hostname.is_empty());
        assert!(equipo.os.len() > 5, "{}", equipo.os);
        assert_eq!(equipo.ips, ["10.9.8.7"]);
    }

    #[cfg(windows)]
    #[test]
    fn windows_11() {
        assert_eq!(
            nombre_de_windows("Windows 10 Pro", "19045"),
            "Windows 10 Pro (19045)"
        );
        assert_eq!(
            nombre_de_windows("Windows 10 Pro", "22631"),
            "Windows 11 Pro (22631)"
        );
    }
}
