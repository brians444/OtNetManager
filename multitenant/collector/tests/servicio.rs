//! Instala el servicio de verdad: necesita administrador o root, y un equipo sin
//! colector. Solo corre si se pide con COLECTOR_PROBAR_SERVICIO=1 (lo hace el CI).

use std::fs;
use std::net::TcpStream;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::thread;
use std::time::{Duration, Instant};

use aws_lc_rs::signature::Ed25519KeyPair;

fn carpeta() -> PathBuf {
    if cfg!(windows) {
        Path::new(&std::env::var_os("ProgramData").unwrap()).join("IPControllerCollector")
    } else {
        "/var/lib/ipcontroller-collector".into()
    }
}

fn collector(args: &[&str]) -> String {
    let salida = Command::new(env!("CARGO_BIN_EXE_collector"))
        .args(args)
        .output()
        .unwrap();
    let texto = String::from_utf8_lossy(&salida.stdout).to_string();
    println!(
        "--- {args:?}\n{texto}{}",
        String::from_utf8_lossy(&salida.stderr)
    );
    if !salida.status.success() && cfg!(windows) {
        println!("{}", sistema("sc", &["queryex", "IPControllerCollector"]));
        println!(
            "{}",
            sistema("tasklist", &["/FI", "IMAGENAME eq collector.exe"])
        );
        let registro = fs::read_to_string(carpeta().join("collector.log"));
        let registro = registro.unwrap_or_default();
        let desde = registro.lines().count().saturating_sub(8);
        for linea in registro.lines().skip(desde) {
            println!("{linea}");
        }
        // Al final: el CI muestra solo las últimas líneas
        println!("{texto}{}", String::from_utf8_lossy(&salida.stderr));
    }
    assert!(salida.status.success(), "falló {args:?}");
    texto
}

fn sistema(programa: &str, args: &[&str]) -> String {
    let salida = Command::new(programa).args(args).output().unwrap();
    String::from_utf8_lossy(&salida.stdout).to_string()
}

fn esperar(que: &str, listo: impl Fn() -> bool) {
    let limite = Instant::now() + Duration::from_secs(40);
    while !listo() {
        if Instant::now() > limite {
            let registro = fs::read_to_string(carpeta().join("collector.log"));
            panic!("no pasó: {que}\n{}", registro.unwrap_or_default());
        }
        thread::sleep(Duration::from_millis(500));
    }
}

/// Alguna medición guardada donde el equipo respondió al ping.
fn midio() -> bool {
    let Ok(archivos) = fs::read_dir(carpeta().join("pendientes")) else {
        return false;
    };
    archivos.flatten().any(|archivo| {
        let texto = fs::read_to_string(archivo.path()).unwrap_or_default();
        serde_json::from_str::<serde_json::Value>(&texto)
            .is_ok_and(|v| v["results"].to_string().contains("7,") && v["error"].is_null())
            && !texto.contains("null]")
    })
}

#[test]
fn se_instala_mide_y_se_desinstala() {
    if std::env::var_os("COLECTOR_PROBAR_SERVICIO").is_none() {
        return;
    }
    let dir = carpeta();
    assert!(!dir.exists(), "este equipo ya tiene un colector");
    fs::create_dir_all(&dir).unwrap();
    let clave = Ed25519KeyPair::generate().unwrap().to_pkcs8().unwrap();
    let clave: String = clave.as_ref().iter().map(|b| format!("{b:02x}")).collect();
    // Un servidor que no existe: mide igual y guarda en el disco
    let identidad = serde_json::json!({
        "servidor": "127.0.0.1:1", "huella": "ab".repeat(32),
        "tenant_id": 1, "collector_id": 1, "clave_privada": clave,
    });
    let memoria = serde_json::json!({"desfase_ms": 0, "config": {
        "interval_seconds": 1, "timeout_seconds": 1, "attempts": 1,
        "targets": [{"id": 7, "ip": "127.0.0.1"}],
    }});
    fs::write(dir.join("identidad.json"), identidad.to_string()).unwrap();
    fs::write(dir.join("memoria.json"), memoria.to_string()).unwrap();
    fs::write(dir.join("redes.txt"), "127.0.0.0/8").unwrap();

    // Si no puede arrancar, lo dice y explica por qué
    let danada = identidad.to_string().replace("abab", "");
    fs::write(dir.join("identidad.json"), danada).unwrap();
    let salida = Command::new(env!("CARGO_BIN_EXE_collector"))
        .arg("install")
        .output()
        .unwrap();
    let texto = String::from_utf8_lossy(&salida.stdout);
    assert!(
        !salida.status.success() && texto.contains("La huella debe ser"),
        "{texto}"
    );
    fs::write(dir.join("identidad.json"), identidad.to_string()).unwrap();

    collector(&["install"]);
    assert!(collector(&["status"]).contains("en marcha"));
    esperar("ping con la cuenta limitada", midio);
    let cuenta = if cfg!(windows) {
        sistema("sc", &["qc", "IPControllerCollector"])
    } else {
        sistema(
            "systemctl",
            &["show", "-p", "User", "ipcontroller-collector"],
        )
    };
    assert!(
        cuenta.contains(r"NT SERVICE\IPControllerCollector")
            || cuenta.contains("User=ipcontroller-collector"),
        "{cuenta}"
    );

    // Un cambio de configuración lo reinicia, y puede escuchar en el 443
    assert!(collector(&["relay", "127.0.0.1:443"]).contains("se reinició"));
    esperar("relay en el 443", || {
        TcpStream::connect("127.0.0.1:443").is_ok()
    });

    // Si se cae, vuelve solo
    if cfg!(windows) {
        sistema("taskkill", &["/F", "/IM", "collector.exe"]);
    } else {
        sistema(
            "systemctl",
            &["kill", "-s", "KILL", "ipcontroller-collector"],
        );
    }
    esperar("se cayó", || TcpStream::connect("127.0.0.1:443").is_err());
    esperar("volvió solo", || {
        TcpStream::connect("127.0.0.1:443").is_ok()
    });

    // Actualizar es volver a instalar
    collector(&["install"]);
    collector(&["uninstall"]);
    assert!(collector(&["status"]).contains("no instalado"));
    assert!(dir.join("identidad.json").exists());
    fs::remove_dir_all(&dir).unwrap();
}
