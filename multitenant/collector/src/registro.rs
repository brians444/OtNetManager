//! Registro de actividad: la consola y `collector.log`. El archivo anota todo lo
//! que el colector manda a la red, para saber si un tráfico salió de acá.

use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, OnceLock};

use crate::reloj;

const LIMITE: u64 = 10 * 1024 * 1024;
/// Archivos llenos que se conservan: collector.log.1 es el más nuevo.
const ANTERIORES: u32 = 5;

static ARCHIVO: OnceLock<Mutex<Archivo>> = OnceLock::new();

struct Archivo {
    ruta: PathBuf,
    archivo: File,
    escrito: u64,
    limite: u64,
}

impl Archivo {
    fn abrir(ruta: &Path, limite: u64) -> io::Result<Self> {
        let archivo = OpenOptions::new().create(true).append(true).open(ruta)?;
        Ok(Archivo {
            ruta: ruta.to_path_buf(),
            escrito: archivo.metadata()?.len(),
            archivo,
            limite,
        })
    }

    fn escribir(&mut self, linea: &str) -> io::Result<()> {
        if self.escrito >= self.limite {
            self.rotar()?;
        }
        self.archivo.write_all(format!("{linea}\n").as_bytes())?;
        self.escrito += linea.len() as u64 + 1;
        Ok(())
    }

    fn rotar(&mut self) -> io::Result<()> {
        let numerado = |n: u32| PathBuf::from(format!("{}.{n}", self.ruta.display()));
        for n in (1..ANTERIORES).rev() {
            if numerado(n).exists() {
                fs::rename(numerado(n), numerado(n + 1))?;
            }
        }
        fs::rename(&self.ruta, numerado(1))?;
        *self = Archivo::abrir(&self.ruta, self.limite)?;
        Ok(())
    }
}

/// Desde acá, lo registrado también va al archivo.
pub fn iniciar(ruta: &Path) -> Result<(), String> {
    let archivo = Archivo::abrir(ruta, LIMITE)
        .map_err(|e| format!("No se pudo abrir {}: {e}", ruta.display()))?;
    let _ = ARCHIVO.set(Mutex::new(archivo));
    Ok(())
}

/// A la consola y al archivo.
pub fn registrar(mensaje: &str) {
    let linea = armar(mensaje);
    eprintln!("{linea}");
    guardar(&linea);
}

/// Solo al archivo: lo que en la consola sería ruido.
pub fn anotar(mensaje: &str) {
    guardar(&armar(mensaje));
}

/// Una sola línea: parte del texto viene del servidor y no debe poder simular
/// otra entrada.
fn armar(mensaje: &str) -> String {
    let limpio = mensaje.replace(char::is_control, " ");
    format!("{} {limpio}", reloj::ahora_utc())
}

fn guardar(linea: &str) {
    let Some(archivo) = ARCHIVO.get() else {
        return;
    };
    let resultado = archivo
        .lock()
        .unwrap_or_else(|e| e.into_inner())
        .escribir(linea);
    if let Err(e) = resultado {
        eprintln!("No se pudo escribir en collector.log: {e}");
    }
}

/// `80, 443, 8000-8100`: exacto y corto.
pub fn rangos<T: Copy + Ord + Into<u32>>(valores: &[T], texto: impl Fn(T) -> String) -> String {
    let mut valores = valores.to_vec();
    valores.sort_unstable();
    valores.dedup();
    valores
        .chunk_by(|a, b| (*a).into().checked_add(1) == Some((*b).into()))
        .map(|tramo| match tramo {
            [solo] => texto(*solo),
            [primero, .., ultimo] => format!("{}-{}", texto(*primero), texto(*ultimo)),
            [] => String::new(),
        })
        .collect::<Vec<_>>()
        .join(", ")
}

/// Direcciones en rangos. Lo que no es una IPv4 va al final, tal cual.
pub fn direcciones<'a>(ips: impl Iterator<Item = &'a str>) -> String {
    let (mut validas, mut otras) = (Vec::new(), Vec::new());
    for ip in ips {
        match ip.trim().parse::<std::net::Ipv4Addr>() {
            Ok(ip) => validas.push(ip),
            Err(_) => otras.push(ip),
        }
    }
    let mut partes = Vec::new();
    if !validas.is_empty() {
        partes.push(rangos(&validas, |ip| ip.to_string()));
    }
    partes.extend(otras.into_iter().map(String::from));
    partes.join(", ")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::carpeta::tests::Temporal;

    #[test]
    fn rota_y_conserva_los_ultimos() {
        let dir = Temporal::new();
        let ruta = dir.0.join("collector.log");
        let mut archivo = Archivo::abrir(&ruta, 10).unwrap();
        for n in 0..9 {
            archivo.escribir(&format!("linea {n} larga")).unwrap();
        }
        drop(archivo);
        let leer = |nombre: &str| fs::read_to_string(dir.0.join(nombre)).unwrap();
        assert_eq!(leer("collector.log"), "linea 8 larga\n");
        assert_eq!(leer("collector.log.1"), "linea 7 larga\n");
        assert_eq!(leer("collector.log.5"), "linea 3 larga\n");
        assert!(!dir.0.join("collector.log.6").exists());
        // Al reabrir sigue donde estaba
        let mut archivo = Archivo::abrir(&ruta, 1000).unwrap();
        archivo.escribir("otra").unwrap();
        assert_eq!(leer("collector.log"), "linea 8 larga\notra\n");
    }

    #[test]
    fn resume_sin_perder_nada() {
        let puertos = [443u16, 80, 8001, 8000, 8002, 80, 65535];
        assert_eq!(
            rangos(&puertos, |p| p.to_string()),
            "80, 443, 8000-8002, 65535"
        );
        assert_eq!(
            direcciones(["10.0.0.2", "10.0.0.1", "fe80::1", "10.0.1.9"].into_iter()),
            "10.0.0.1-10.0.0.2, 10.0.1.9, fe80::1"
        );
    }

    #[test]
    fn un_mensaje_es_una_linea() {
        assert!(armar("a\r\nb").ends_with("Z a  b"));
    }
}
