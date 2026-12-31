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
    drop(carpeta.bloquear().map_err(|e| {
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
    Carpeta::abrir(ruta).borrar_situacion()?;
    sistema::arrancar()?;
    Ok(true)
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
    std::fs::rename(&nuevo, &destino).map_err(error)?;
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
