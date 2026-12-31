//! Servicio de systemd.

use std::fs;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::process::Command;

use super::{Cuenta, Estado, ejecutar};

const NOMBRE: &str = "ipcontroller-collector";
const UNIDAD: &str = "/etc/systemd/system/ipcontroller-collector.service";

fn systemctl(args: &[&str]) -> Result<String, String> {
    ejecutar(Command::new("systemctl").args(args))
}

pub fn comprobar_permisos() -> Result<(), String> {
    if !fs::metadata("/proc/self").is_ok_and(|yo| yo.uid() == 0) {
        return Err("falta permiso: ejecutar con sudo".into());
    }
    if !Path::new("/run/systemd/system").exists() {
        return Err(
            "este Linux no usa systemd: ejecutar 'run' desde su propio sistema \
                    de arranque"
                .into(),
        );
    }
    Ok(())
}

pub fn estado() -> Estado {
    if !Path::new(UNIDAD).exists() {
        return Estado::NoInstalado;
    }
    // Sale con error si no está activo, así que importa el texto y no el código
    match systemctl(&["is-active", NOMBRE]) {
        Ok(_) => Estado::Corriendo,
        Err(_) => Estado::Detenido,
    }
}

pub fn usa(ruta: &Path) -> bool {
    fs::read_to_string(UNIDAD)
        .is_ok_and(|unidad| unidad.contains(&format!("--dir \"{}\"\n", ruta.display())))
}

pub fn ejecutable() -> PathBuf {
    Path::new("/usr/local/bin").join(NOMBRE)
}

pub fn detener() -> Result<(), String> {
    match estado() {
        Estado::NoInstalado => Ok(()),
        _ => systemctl(&["stop", NOMBRE]).map(drop),
    }
}

pub fn arrancar() -> Result<(), String> {
    // Lo que se haya creado como root (con 'run' o al configurar) también es suyo
    let unidad = fs::read_to_string(UNIDAD).map_err(|e| format!("{UNIDAD}: {e}"))?;
    if let Some(ruta) = unidad
        .lines()
        .find_map(|l| l.strip_prefix("ReadWritePaths="))
        && unidad.contains(&format!("\nUser={NOMBRE}\n"))
    {
        let dueno = format!("{NOMBRE}:{NOMBRE}");
        ejecutar(Command::new("chown").args(["-R", &dueno, "--", ruta.trim_matches('"')]))?;
    }
    systemctl(&["reset-failed", NOMBRE]).ok();
    systemctl(&["start", NOMBRE]).map(drop)
}

pub fn registrar(ejecutable: &Path, ruta: &Path, cuenta: Cuenta) -> Result<(), String> {
    let texto = unidad(ejecutable, ruta, cuenta)?;
    if cuenta == Cuenta::Propia && ejecutar(Command::new("id").arg(NOMBRE)).is_err() {
        ejecutar(
            Command::new("useradd")
                .args(["--system", "--user-group", "--no-create-home"])
                .args([
                    "--home-dir",
                    "/nonexistent",
                    "--shell",
                    "/bin/false",
                    NOMBRE,
                ]),
        )?;
    }
    fs::write(UNIDAD, texto).map_err(|e| format!("{UNIDAD}: {e}"))?;
    systemctl(&["daemon-reload"])?;
    systemctl(&["enable", NOMBRE]).map(drop)
}

/// Aunque alguien tome el control del proceso: no puede escribir fuera de su
/// carpeta ni ganar permisos. Las dos capacidades son para el ping y para
/// escuchar en un puerto menor a 1024 si es relay.
fn unidad(ejecutable: &Path, ruta: &Path, cuenta: Cuenta) -> Result<String, String> {
    let ruta = ruta.display().to_string();
    // systemd interpreta estos caracteres
    if ruta.contains(['"', '\\', '%', '$', '\n']) {
        return Err(format!("La carpeta tiene un carácter no admitido: {ruta}"));
    }
    let usuario = match cuenta {
        Cuenta::Propia => format!("User={NOMBRE}\n"),
        Cuenta::Sistema => String::new(),
    };
    Ok(format!(
        "[Unit]\n\
         Description=IP Controller - Colector\n\
         After=network-online.target\n\
         Wants=network-online.target\n\
         \n\
         [Service]\n\
         {usuario}\
         ExecStart={} run --dir \"{ruta}\"\n\
         Restart=always\n\
         RestartSec=10\n\
         AmbientCapabilities=CAP_NET_RAW CAP_NET_BIND_SERVICE\n\
         CapabilityBoundingSet=CAP_NET_RAW CAP_NET_BIND_SERVICE\n\
         NoNewPrivileges=true\n\
         ProtectSystem=strict\n\
         ProtectHome=read-only\n\
         PrivateDevices=true\n\
         ReadWritePaths=\"{ruta}\"\n\
         \n\
         [Install]\n\
         WantedBy=multi-user.target\n",
        ejecutable.display()
    ))
}

/// `false` si no estaba instalado.
pub fn desinstalar() -> Result<bool, String> {
    if estado() == Estado::NoInstalado {
        return Ok(false);
    }
    systemctl(&["disable", "--now", NOMBRE])?;
    fs::remove_file(UNIDAD).map_err(|e| format!("{UNIDAD}: {e}"))?;
    systemctl(&["daemon-reload"])?;
    let _ = fs::remove_file(ejecutable());
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unidad_de_systemd() {
        let exe = ejecutable();
        let propia = unidad(&exe, Path::new("/var/lib/x y"), Cuenta::Propia).unwrap();
        assert!(propia.contains("\nUser=ipcontroller-collector\n"));
        assert!(propia.contains("/ipcontroller-collector run --dir \"/var/lib/x y\"\n"));
        let root = unidad(&exe, Path::new("/x"), Cuenta::Sistema).unwrap();
        assert!(!root.contains("User="));
        assert!(unidad(&exe, Path::new("/x\"\nUser=root"), Cuenta::Propia).is_err());
    }
}
