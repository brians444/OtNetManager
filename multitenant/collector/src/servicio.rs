//! El colector como servicio: arranca con el equipo y se reinicia si falla. Corre
//! con una cuenta propia, sin más permisos que su carpeta de datos y el ping.

use std::path::{Path, PathBuf};
use std::process::Command;
use std::thread;
use std::time::{Duration, Instant};

use crate::carpeta::{Carpeta, Situacion};

#[cfg(unix)]
#[path = "servicio/linux.rs"]
mod sistema;
#[cfg(windows)]
#[path = "servicio/windows.rs"]
mod sistema;

#[cfg(windows)]
pub use sistema::{abrir_firewall, atender};
pub use sistema::{comprobar_permisos, desinstalar};

/// Lo que tarda en conectarse, con margen para una cadena de relays.
const ESPERA_CONEXION: Duration = Duration::from_secs(30);
/// Windows da el servicio por detenido un momento antes de que termine su proceso,
/// que mientras tanto conserva el bloqueo de la carpeta y el ejecutable en uso.
const ESPERA_CIERRE: Duration = Duration::from_secs(10);

#[derive(Clone, Copy, PartialEq)]
pub enum Cuenta {
    /// La del servicio, sin privilegios.
    Propia,
    /// SYSTEM o root, si en ese sistema el ping no funciona con la propia.
    Sistema,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Estado {
    NoInstalado,
    Detenido,
    Corriendo,
}

impl std::fmt::Display for Estado {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Estado::NoInstalado => "no instalado",
            Estado::Detenido => "detenido",
            Estado::Corriendo => "en marcha",
        })
    }
}

pub fn estado() -> Estado {
    sistema::estado()
}

/// Copia el ejecutable, registra el servicio y lo arranca. Si ya estaba, lo
/// actualiza. Devuelve cómo quedó, o `None` si todavía no informó nada.
pub fn instalar(ruta: &Path, cuenta: Cuenta) -> Result<Option<Situacion>, String> {
    let carpeta = Carpeta::abrir(ruta);
    sistema::detener()?;
    // Con otro abierto en una consola, el servicio no podría arrancar
    drop(insistir(ESPERA_CIERRE, || carpeta.bloquear()).map_err(|e| {
        format!("{e}. Cerrar la consola donde se ejecutó 'run' y repetir 'install'")
    })?);
    let ejecutable = copiar_ejecutable()?;
    carpeta.borrar_situacion()?;
    sistema::registrar(&ejecutable, ruta, cuenta)?;
    sistema::arrancar()?;
    Ok(esperar(&carpeta))
}

/// Para que tome un cambio. `false` si no hay un servicio que use esta carpeta.
pub fn reiniciar(ruta: &Path) -> Result<bool, String> {
    if sistema::estado() == Estado::NoInstalado || !sistema::usa(ruta) {
        return Ok(false);
    }
    sistema::detener()?;
    let carpeta = Carpeta::abrir(ruta);
    drop(insistir(ESPERA_CIERRE, || carpeta.bloquear())?);
    carpeta.borrar_situacion()?;
    sistema::arrancar()?;
    Ok(true)
}

/// Repite hasta que salga bien; pasado el plazo, devuelve el último error.
fn insistir<T, E>(plazo: Duration, mut intento: impl FnMut() -> Result<T, E>) -> Result<T, E> {
    let limite = Instant::now() + plazo;
    loop {
        match intento() {
            Err(_) if Instant::now() < limite => thread::sleep(Duration::from_millis(200)),
            resultado => return resultado,
        }
    }
}

fn esperar(carpeta: &Carpeta) -> Option<Situacion> {
    let limite = Instant::now() + ESPERA_CONEXION;
    loop {
        let situacion = carpeta.situacion();
        let lista = situacion
            .as_ref()
            .is_some_and(|s| s.conectado || s.ping.is_some());
        if lista || Instant::now() > limite {
            return situacion;
        }
        thread::sleep(Duration::from_millis(500));
    }
}

/// A una carpeta donde solo escriben administradores: si no, cualquiera podría
/// cambiar lo que ejecuta el servicio.
fn copiar_ejecutable() -> Result<PathBuf, String> {
    let actual = std::env::current_exe().map_err(|e| e.to_string())?;
    let destino = sistema::ejecutable();
    let error = |e| format!("No se pudo copiar a {}: {e}", destino.display());
    if let (Ok(a), Ok(b)) = (actual.canonicalize(), destino.canonicalize())
        && a == b
    {
        return Ok(destino);
    }
    std::fs::create_dir_all(destino.parent().expect("es una ruta completa")).map_err(error)?;
    // Al lado y después renombrar: un corte no deja un ejecutable a medias
    let nuevo = destino.with_extension("nuevo");
    std::fs::copy(&actual, &nuevo).map_err(error)?;
    insistir(ESPERA_CIERRE, || std::fs::rename(&nuevo, &destino)).map_err(error)?;
    Ok(destino)
}

/// Ejecuta un programa del sistema y devuelve lo que escribió.
fn ejecutar(comando: &mut Command) -> Result<String, String> {
    let programa = Path::new(comando.get_program()).display().to_string();
    let salida = comando.output().map_err(|e| format!("{programa}: {e}"))?;
    let texto = String::from_utf8_lossy(&salida.stdout).trim().to_string();
    if salida.status.success() {
        return Ok(texto);
    }
    let detalle = String::from_utf8_lossy(&salida.stderr).trim().to_string();
    Err(format!(
        "{programa}: {}",
        if detalle.is_empty() { texto } else { detalle }
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn insiste_hasta_que_sale_o_vence_el_plazo() {
        let mut veces = 0;
        let resultado = insistir(Duration::from_secs(5), || {
            veces += 1;
            if veces < 3 { Err("en uso") } else { Ok(veces) }
        });
        assert_eq!(resultado, Ok(3));
        let vencido: Result<(), _> = insistir(Duration::ZERO, || Err("en uso"));
        assert_eq!(vencido, Err("en uso"));
    }
}
