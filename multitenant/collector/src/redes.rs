//! Redes que el colector tiene permitido medir. Se definen en el equipo, no en
//! el servidor: aunque lo comprometan, no sirve para explorar otras redes.

use std::net::Ipv4Addr;

#[derive(Clone, Debug, PartialEq)]
struct Red {
    base: u32,
    mascara: u32,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Redes(Vec<Red>);

impl std::fmt::Display for Redes {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let redes = self.0.iter().map(|red| {
            let base = Ipv4Addr::from(red.base);
            format!("{base}/{}", red.mascara.count_ones())
        });
        f.write_str(&redes.collect::<Vec<_>>().join(", "))
    }
}

impl Redes {
    /// Una red por línea o separadas por comas; `#` inicia un comentario.
    pub fn leer(texto: &str) -> Result<Self, String> {
        let redes = texto
            .lines()
            .map(|linea| linea.split('#').next().unwrap_or_default())
            .flat_map(|linea| linea.split(','))
            .map(str::trim)
            .filter(|t| !t.is_empty())
            .map(leer_red)
            .collect::<Result<Vec<_>, _>>()?;
        if redes.is_empty() {
            return Err("No hay ninguna red permitida (ej. 10.20.0.0/16)".into());
        }
        Ok(Redes(redes))
    }

    pub fn permite(&self, ip: Ipv4Addr) -> bool {
        let ip = u32::from(ip);
        self.0.iter().any(|red| ip & red.mascara == red.base)
    }

    /// Una dirección de cada red.
    pub fn ejemplos(&self) -> impl Iterator<Item = Ipv4Addr> {
        self.0
            .iter()
            .map(|red| (red.base | (!red.mascara & 1)).into())
    }
}

fn leer_red(texto: &str) -> Result<Red, String> {
    let error = || format!("Red inválida: '{texto}' (se espera, por ejemplo, 10.20.0.0/16)");
    let (ip, prefijo) = texto.split_once('/').unwrap_or((texto, "32"));
    let ip: Ipv4Addr = ip.parse().map_err(|_| error())?;
    let prefijo: u32 = prefijo.parse().map_err(|_| error())?;
    if prefijo > 32 {
        return Err(error());
    }
    let mascara = u32::MAX.checked_shl(32 - prefijo).unwrap_or(0);
    Ok(Red {
        base: u32::from(ip) & mascara,
        mascara,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn permitidas() {
        let redes = Redes::leer("10.20.0.0/16 # planta\n\n192.168.1.7, 172.16.5.9/30").unwrap();
        for si in ["10.20.255.1", "192.168.1.7", "172.16.5.11"] {
            assert!(redes.permite(si.parse().unwrap()), "{si}");
        }
        for no in ["10.21.0.1", "192.168.1.8", "172.16.5.12"] {
            assert!(!redes.permite(no.parse().unwrap()), "{no}");
        }
        assert_eq!(
            redes.to_string(),
            "10.20.0.0/16, 192.168.1.7/32, 172.16.5.8/30"
        );
        let ejemplos: Vec<_> = redes.ejemplos().map(|ip| ip.to_string()).collect();
        assert_eq!(ejemplos, ["10.20.0.1", "192.168.1.7", "172.16.5.9"]);
        let todas = Redes::leer("0.0.0.0/0").unwrap();
        assert!(todas.permite(Ipv4Addr::new(8, 8, 8, 8)));
    }

    #[test]
    fn invalidas() {
        for mala in [
            "",
            "# nada",
            "10.0.0.0/33",
            "10.0.0/8",
            "red",
            "10.0.0.0/-1",
        ] {
            assert!(Redes::leer(mala).is_err(), "{mala}");
        }
    }
}
