//! Carpeta de datos del colector: identidad, redes permitidas, última
//! configuración y mediciones pendientes.

use std::fs::{self, File, OpenOptions};
use std::io::{ErrorKind, Write};
use std::net::SocketAddrV4;
use std::path::{Path, PathBuf};

use aws_lc_rs::signature::Ed25519KeyPair;
use serde::{Deserialize, Serialize};

use crate::protocolo::{Config, de_hex};
use crate::redes::Redes;
use crate::relay;
use crate::salida::Salidas;

const IDENTIDAD: &str = "identidad.json";
const REDES: &str = "redes.txt";
const SALIDA: &str = "salida.txt";
const RELAY: &str = "relay.txt";
const MEMORIA: &str = "memoria.json";
const SITUACION: &str = "estado.json";

/// Quién es este colector y a qué servidor se conecta. Contiene la clave privada.
#[derive(Debug, Deserialize, PartialEq, Serialize)]
pub struct Identidad {
    pub servidor: String,
    pub huella: String,
    pub tenant_id: u32,
    pub collector_id: u32,
    pub clave_privada: String,
}

impl Identidad {
    pub fn clave(&self) -> Result<Ed25519KeyPair, String> {
        de_hex(&self.clave_privada)
            .and_then(|bytes| Ed25519KeyPair::from_pkcs8(&bytes).ok())
            .ok_or_else(|| "la clave privada está dañada: repetir el alta".into())
    }
}

/// Lo último que mandó el servidor, para medir aunque se arranque sin conexión.
#[derive(Debug, Default, Deserialize, Serialize)]
pub struct Memoria {
    pub desfase_ms: i64,
    pub config: Option<Config>,
}

/// Cómo está el que corre con esta carpeta, para `status` y el instalador.
#[derive(Clone, Debug, Default, Deserialize, PartialEq, Serialize)]
pub struct Situacion {
    pub hora: String,
    pub conectado: bool,
    /// Por qué no hay conexión.
    pub detalle: String,
    /// Por qué no puede hacer ping.
    pub ping: Option<String>,
}

pub struct Carpeta(PathBuf);

impl Carpeta {
    pub fn por_defecto() -> PathBuf {
        if cfg!(windows) {
            let base = std::env::var_os("ProgramData").unwrap_or_else(|| r"C:\ProgramData".into());
            Path::new(&base).join("IPControllerCollector")
        } else {
            "/var/lib/ipcontroller-collector".into()
        }
    }

    /// Crea la carpeta si no existe, con acceso solo para administradores.
    pub fn crear(ruta: &Path) -> Result<Self, String> {
        let error =
            |e: &dyn std::fmt::Display| format!("No se pudo preparar {}: {e}", ruta.display());
        fs::create_dir_all(ruta).map_err(|e| error(&e))?;
        proteger(ruta).map_err(|e| error(&e))?;
        Ok(Carpeta(ruta.to_path_buf()))
    }

    pub fn abrir(ruta: &Path) -> Self {
        Carpeta(ruta.to_path_buf())
    }

    pub fn pendientes(&self) -> PathBuf {
        self.0.join("pendientes")
    }

    pub fn registro(&self) -> PathBuf {
        self.0.join("collector.log")
    }

    pub fn guardar_identidad(&self, identidad: &Identidad) -> Result<(), String> {
        self.guardar(IDENTIDAD, &a_json(identidad))
    }

    pub fn identidad(&self) -> Result<Identidad, String> {
        let ruta = self.0.join(IDENTIDAD);
        let texto = fs::read_to_string(&ruta).map_err(|e| {
            format!(
                "No se pudo leer {} ({e}). ¿Se hizo el alta?",
                ruta.display()
            )
        })?;
        serde_json::from_str(&texto).map_err(|e| format!("{} está dañado: {e}", ruta.display()))
    }

    pub fn guardar_redes(&self, redes: &str) -> Result<(), String> {
        let texto = format!(
            "# Redes que este colector puede medir, una por línea. Reiniciar al cambiarlas.\n{}\n",
            redes.replace(',', "\n")
        );
        self.guardar(REDES, &texto)
    }

    pub fn redes(&self) -> Result<Redes, String> {
        let ruta = self.0.join(REDES);
        let texto = fs::read_to_string(&ruta).map_err(|e| format!("{}: {e}", ruta.display()))?;
        Redes::leer(&texto).map_err(|e| format!("{}: {e}", ruta.display()))
    }

    pub fn guardar_salidas(&self, salidas: &Salidas) -> Result<(), String> {
        let texto = format!(
            "# Por dónde llega al servidor: 'directo' o HUELLA@IP:PUERTO de un relay,\n\
             # en orden de preferencia. Reiniciar al cambiarlo.\n{}\n",
            salidas.to_string().replace(", ", "\n")
        );
        self.guardar(SALIDA, &texto)
    }

    /// Sin el archivo sale directo, como antes de que hubiera relays.
    pub fn salidas(&self) -> Result<Salidas, String> {
        match self.leer_opcional(SALIDA)? {
            None => Ok(Salidas::directo()),
            Some(texto) => Salidas::leer(&texto).map_err(|e| format!("{SALIDA}: {e}")),
        }
    }

    pub fn guardar_relay(&self, direccion: SocketAddrV4) -> Result<(), String> {
        self.guardar(RELAY, &format!("{direccion}\n"))
    }

    pub fn quitar_relay(&self) -> Result<(), String> {
        self.borrar(RELAY)
    }

    fn borrar(&self, nombre: &str) -> Result<(), String> {
        match fs::remove_file(self.0.join(nombre)) {
            Err(e) if e.kind() != ErrorKind::NotFound => {
                Err(format!("No se pudo borrar {nombre}: {e}"))
            }
            _ => Ok(()),
        }
    }

    /// Dónde escuchar a otros colectores. Sin el archivo, no es relay.
    pub fn relay(&self) -> Result<Option<SocketAddrV4>, String> {
        self.leer_opcional(RELAY)?
            .map(|texto| relay::leer_direccion(&texto).map_err(|e| format!("{RELAY}: {e}")))
            .transpose()
    }

    fn leer_opcional(&self, nombre: &str) -> Result<Option<String>, String> {
        match fs::read_to_string(self.0.join(nombre)) {
            Ok(texto) => Ok(Some(texto)),
            Err(e) if e.kind() == ErrorKind::NotFound => Ok(None),
            Err(e) => Err(format!("{nombre}: {e}")),
        }
    }

    /// Si falta o está dañada no es grave: el servidor la vuelve a mandar.
    pub fn memoria(&self) -> Memoria {
        fs::read_to_string(self.0.join(MEMORIA))
            .ok()
            .and_then(|texto| serde_json::from_str(&texto).ok())
            .unwrap_or_default()
    }

    pub fn guardar_memoria(&self, memoria: &Memoria) -> Result<(), String> {
        self.guardar(MEMORIA, &a_json(memoria))
    }

    pub fn situacion(&self) -> Option<Situacion> {
        let texto = fs::read_to_string(self.0.join(SITUACION)).ok()?;
        serde_json::from_str(&texto).ok()
    }

    pub fn guardar_situacion(&self, situacion: &Situacion) -> Result<(), String> {
        self.guardar(SITUACION, &a_json(situacion))
    }

    pub fn borrar_situacion(&self) -> Result<(), String> {
        self.borrar(SITUACION)
    }

    /// Impide que corran dos a la vez. Se libera al soltar el archivo.
    pub fn bloquear(&self) -> Result<File, String> {
        let ruta = self.0.join("bloqueo");
        let archivo = OpenOptions::new()
            .create(true)
            .truncate(false)
            .write(true)
            .open(&ruta)
            .map_err(|e| format!("{}: {e}", ruta.display()))?;
        archivo
            .try_lock()
            .map_err(|_| "Ya hay un colector corriendo con esta carpeta".to_string())?;
        Ok(archivo)
    }

    fn guardar(&self, nombre: &str, texto: &str) -> Result<(), String> {
        let temporal = self.0.join(format!("{nombre}.tmp"));
        self.borrar(&format!("{nombre}.tmp"))?;
        let guardar = || {
            // Nuevo sí o sí: en la carpeta escribe el servicio, y un enlace puesto
            // ahí haría que un administrador pise otro archivo
            let mut archivo = File::create_new(&temporal)?;
            mismo_dueno(&self.0, &archivo)?;
            archivo.write_all(texto.as_bytes())?;
            archivo.sync_all()?;
            drop(archivo);
            fs::rename(&temporal, self.0.join(nombre))
        };
        guardar().map_err(|e| format!("No se pudo guardar {nombre}: {e}"))
    }
}

fn a_json(valor: &impl Serialize) -> String {
    serde_json::to_string_pretty(valor).expect("siempre se puede serializar")
}

/// El servicio corre con otro usuario y tiene que poder leer lo que configura root.
#[cfg(unix)]
fn mismo_dueno(carpeta: &Path, archivo: &File) -> std::io::Result<()> {
    use std::os::unix::fs::{MetadataExt, fchown};
    let (carpeta, propio) = (fs::metadata(carpeta)?, archivo.metadata()?);
    if carpeta.uid() == propio.uid() {
        return Ok(());
    }
    fchown(archivo, Some(carpeta.uid()), Some(carpeta.gid()))
}

/// En Windows los permisos se heredan de la carpeta.
#[cfg(windows)]
fn mismo_dueno(_: &Path, _: &File) -> std::io::Result<()> {
    Ok(())
}

#[cfg(unix)]
fn proteger(ruta: &Path) -> std::io::Result<()> {
    use std::os::unix::fs::PermissionsExt;
    fs::set_permissions(ruta, fs::Permissions::from_mode(0o700))
}

/// En ProgramData cualquier usuario del equipo puede leer: se deja a
/// SYSTEM (S-1-5-18), Administradores (S-1-5-32-544) y quien hace el alta.
#[cfg(windows)]
fn proteger(ruta: &Path) -> std::io::Result<()> {
    let variable = |nombre| std::env::var(nombre).unwrap_or_default();
    let usuario = format!(r"{}\{}", variable("USERDOMAIN"), variable("USERNAME"));
    let icacls = Path::new(&variable("SystemRoot")).join(r"System32\icacls.exe");
    let salida = std::process::Command::new(icacls)
        .arg(ruta)
        .args(["/inheritance:r", "/grant:r"])
        .args(["*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"])
        .arg(format!("{usuario}:(OI)(CI)F"))
        .output()?;
    if salida.status.success() {
        return Ok(());
    }
    let detalle = String::from_utf8_lossy(&salida.stderr);
    Err(std::io::Error::other(format!("icacls: {}", detalle.trim())))
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU32, Ordering};

    /// Carpeta que se borra al terminar el test.
    pub struct Temporal(pub PathBuf);

    impl Temporal {
        pub fn new() -> Self {
            static NUMERO: AtomicU32 = AtomicU32::new(0);
            let n = NUMERO.fetch_add(1, Ordering::Relaxed);
            let ruta = std::env::temp_dir().join(format!("colector-{}-{n}", std::process::id()));
            fs::create_dir_all(&ruta).unwrap();
            Temporal(ruta)
        }
    }

    impl Drop for Temporal {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn guarda_y_lee() {
        let dir = Temporal::new();
        let carpeta = Carpeta::crear(&dir.0.join("datos")).unwrap();
        assert!(carpeta.identidad().is_err());
        assert!(carpeta.memoria().config.is_none());
        assert_eq!(carpeta.situacion(), None);
        carpeta.borrar_situacion().unwrap();
        let situacion = Situacion {
            conectado: true,
            ..Default::default()
        };
        carpeta.guardar_situacion(&situacion).unwrap();
        assert_eq!(carpeta.situacion(), Some(situacion));
        let identidad = Identidad {
            servidor: "srv:8006".into(),
            huella: "aa".into(),
            tenant_id: 1,
            collector_id: 2,
            clave_privada: "bb".into(),
        };
        carpeta.guardar_identidad(&identidad).unwrap();
        assert_eq!(carpeta.identidad().unwrap(), identidad);
        carpeta.guardar_redes("10.0.0.0/8,192.168.1.0/24").unwrap();
        assert!(carpeta.redes().unwrap().permite([192, 168, 1, 9].into()));

        assert_eq!(carpeta.salidas().unwrap(), Salidas::directo());
        let salidas =
            Salidas::leer("0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a@10.0.0.5:8007,directo").unwrap();
        carpeta.guardar_salidas(&salidas).unwrap();
        assert_eq!(carpeta.salidas().unwrap(), salidas);
        assert_eq!(carpeta.relay().unwrap(), None);
        carpeta.quitar_relay().unwrap();
        let direccion = "10.0.0.5:8007".parse().unwrap();
        carpeta.guardar_relay(direccion).unwrap();
        assert_eq!(carpeta.relay().unwrap(), Some(direccion));
        carpeta.quitar_relay().unwrap();
        assert_eq!(carpeta.relay().unwrap(), None);
    }

    #[test]
    fn no_corren_dos_a_la_vez() {
        let dir = Temporal::new();
        let carpeta = Carpeta::abrir(&dir.0);
        let bloqueo = carpeta.bloquear().unwrap();
        assert!(carpeta.bloquear().is_err());
        drop(bloqueo);
        assert!(carpeta.bloquear().is_ok());
    }
}
