//! Servicio de Windows.

use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::{OnceLock, mpsc};
use std::thread;
use std::time::{Duration, Instant};

use windows_service::service::{
    Service, ServiceAccess, ServiceAction, ServiceActionType, ServiceControl, ServiceControlAccept,
    ServiceErrorControl, ServiceExitCode, ServiceFailureActions, ServiceFailureResetPeriod,
    ServiceInfo, ServiceStartType, ServiceState, ServiceStatus, ServiceType,
};
use windows_service::service_control_handler::{self, ServiceControlHandlerResult};
use windows_service::service_manager::{ServiceManager, ServiceManagerAccess};
use windows_service::{define_windows_service, service_dispatcher};

use super::{Cuenta, Estado, ejecutar};

const NOMBRE: &str = "IPControllerCollector";
/// Cuenta virtual: la crea Windows con el servicio y no tiene contraseña.
const CUENTA: &str = r"NT SERVICE\IPControllerCollector";
const REGLA: &str = "Colector relay";
const ESPERA: Duration = Duration::from_secs(30);
const ACCESO_DENEGADO: i32 = 5;
const YA_ESTA_CORRIENDO: i32 = 1056;
const NO_EXISTE: i32 = 1060;
const NO_ACEPTA_PEDIDOS: i32 = 1061;
const NO_ESTA_CORRIENDO: i32 = 1062;
const MARCADO_PARA_BORRAR: i32 = 1072;

type Resultado<T> = Result<T, windows_service::Error>;

fn codigo(error: &windows_service::Error) -> Option<i32> {
    match error {
        windows_service::Error::Winapi(e) => e.raw_os_error(),
        _ => None,
    }
}

fn explicar(error: windows_service::Error) -> String {
    match (codigo(&error), &error) {
        (Some(ACCESO_DENEGADO), _) => {
            "falta permiso: abrir la consola con 'Ejecutar como administrador'".into()
        }
        (Some(MARCADO_PARA_BORRAR), _) => {
            "el servicio anterior se está borrando: cerrar la ventana Servicios y repetir".into()
        }
        (_, windows_service::Error::Winapi(e)) => format!("servicio de Windows: {e}"),
        _ => format!("servicio de Windows: {error}"),
    }
}

fn administrador(acceso: ServiceManagerAccess) -> Resultado<ServiceManager> {
    ServiceManager::local_computer(None::<&str>, ServiceManagerAccess::CONNECT | acceso)
}

/// `None` si no está instalado.
fn abrir(acceso: ServiceAccess) -> Resultado<Option<Service>> {
    let servicios = administrador(ServiceManagerAccess::empty())?;
    match servicios.open_service(NOMBRE, ServiceAccess::QUERY_STATUS | acceso) {
        Ok(servicio) => Ok(Some(servicio)),
        Err(e) if codigo(&e) == Some(NO_EXISTE) => Ok(None),
        Err(e) => Err(e),
    }
}

pub fn comprobar_permisos() -> Result<(), String> {
    administrador(ServiceManagerAccess::CREATE_SERVICE)
        .map(drop)
        .map_err(explicar)
}

pub fn estado() -> Estado {
    let estado = abrir(ServiceAccess::empty())
        .ok()
        .flatten()
        .map(|servicio| servicio.query_status().map(|s| s.current_state));
    match estado {
        None => Estado::NoInstalado,
        Some(Ok(ServiceState::Running | ServiceState::StartPending)) => Estado::Corriendo,
        Some(_) => Estado::Detenido,
    }
}

pub fn usa(ruta: &Path) -> bool {
    abrir(ServiceAccess::QUERY_CONFIG)
        .ok()
        .flatten()
        .and_then(|servicio| servicio.query_config().ok())
        .is_some_and(|config| {
            let comando = config.executable_path.to_string_lossy().to_lowercase();
            comando.contains(&ruta.to_string_lossy().to_lowercase())
        })
}

pub fn ejecutable() -> PathBuf {
    let base = std::env::var_os("ProgramFiles").unwrap_or_else(|| r"C:\Program Files".into());
    Path::new(&base).join(NOMBRE).join("collector.exe")
}

pub fn detener() -> Result<(), String> {
    let Some(servicio) = abrir(ServiceAccess::STOP).map_err(explicar)? else {
        return Ok(());
    };
    let limite = Instant::now() + ESPERA;
    loop {
        match servicio.stop() {
            Ok(_) => break,
            Err(e) if codigo(&e) == Some(NO_ESTA_CORRIENDO) => return Ok(()),
            // Está arrancando: todavía no acepta pedidos
            Err(e) if codigo(&e) == Some(NO_ACEPTA_PEDIDOS) && Instant::now() < limite => {
                thread::sleep(Duration::from_millis(200));
            }
            Err(e) => return Err(explicar(e)),
        }
    }
    while servicio.query_status().map_err(explicar)?.current_state != ServiceState::Stopped {
        if Instant::now() > limite {
            return Err("el servicio no se detuvo".into());
        }
        thread::sleep(Duration::from_millis(200));
    }
    Ok(())
}

pub fn arrancar() -> Result<(), String> {
    let servicio = abrir(ServiceAccess::START)
        .map_err(explicar)?
        .ok_or("el servicio no está instalado")?;
    let limite = Instant::now() + ESPERA;
    loop {
        match servicio.start(&[] as &[&str]) {
            // Windows pudo reiniciarlo por su cuenta, con la configuración de antes, o
            // el proceso anterior no terminó de cerrarse: se detiene y se insiste
            Err(e) if codigo(&e) == Some(YA_ESTA_CORRIENDO) => {
                if Instant::now() > limite {
                    let estado = servicio.query_status().map_err(explicar)?;
                    return Err(format!(
                        "{} ({:?}, proceso {:?})",
                        explicar(e),
                        estado.current_state,
                        estado.process_id
                    ));
                }
                detener()?;
                thread::sleep(Duration::from_millis(500));
            }
            resultado => return resultado.map_err(explicar),
        }
    }
}

pub fn registrar(ejecutable: &Path, ruta: &Path, cuenta: Cuenta) -> Result<(), String> {
    let info = ServiceInfo {
        name: NOMBRE.into(),
        display_name: "IP Controller - Colector".into(),
        service_type: ServiceType::OWN_PROCESS,
        start_type: ServiceStartType::AutoStart,
        error_control: ServiceErrorControl::Normal,
        executable_path: ejecutable.to_path_buf(),
        launch_arguments: vec!["service".into(), "--dir".into(), ruta.into()],
        dependencies: vec![],
        account_name: Some(match cuenta {
            Cuenta::Propia => CUENTA.into(),
            Cuenta::Sistema => "LocalSystem".into(),
        }),
        account_password: None,
    };
    let acceso = ServiceAccess::CHANGE_CONFIG | ServiceAccess::START;
    let servicio = match abrir(acceso).map_err(explicar)? {
        Some(servicio) => servicio.change_config(&info).map(|()| servicio),
        None => administrador(ServiceManagerAccess::CREATE_SERVICE)
            .and_then(|servicios| servicios.create_service(&info, acceso)),
    }
    .map_err(explicar)?;
    configurar(&servicio).map_err(explicar)?;
    // La cuenta existe recién ahora
    if cuenta == Cuenta::Propia {
        let permiso = format!("{CUENTA}:(OI)(CI)M");
        ejecutar(
            del_sistema("icacls.exe")
                .arg(ruta)
                .args(["/grant:r", &permiso]),
        )?;
    }
    Ok(())
}

fn configurar(servicio: &Service) -> Resultado<()> {
    servicio
        .set_description("Mide los equipos de la planta y manda los resultados al servidor.")?;
    let reintento = ServiceAction {
        action_type: ServiceActionType::Restart,
        delay: Duration::from_secs(10),
    };
    servicio.update_failure_actions(ServiceFailureActions {
        reset_period: ServiceFailureResetPeriod::After(Duration::from_secs(86400)),
        reboot_msg: None,
        command: None,
        actions: Some(vec![reintento; 3]),
    })?;
    servicio.set_failure_actions_on_non_crash_failures(true)
}

/// `false` si no estaba instalado.
pub fn desinstalar() -> Result<bool, String> {
    if estado() == Estado::NoInstalado {
        return Ok(false);
    }
    detener()?;
    if let Some(servicio) = abrir(ServiceAccess::DELETE).map_err(explicar)? {
        servicio.delete().map_err(explicar)?;
    }
    // Falla si se está ejecutando ese mismo archivo: queda, y no molesta
    let _ = std::fs::remove_file(ejecutable());
    Ok(true)
}

/// Permite la entrada al puerto del relay; reemplaza la regla anterior.
pub fn abrir_firewall(puerto: u16, desde: Option<&str>) -> Result<(), String> {
    let netsh = || {
        let mut comando = del_sistema("netsh.exe");
        comando.args(["advfirewall", "firewall"]);
        comando
    };
    let nombre = format!("name={REGLA}");
    let _ = ejecutar(netsh().args(["delete", "rule", &nombre]));
    ejecutar(
        netsh()
            .args([
                "add",
                "rule",
                &nombre,
                "dir=in",
                "action=allow",
                "protocol=TCP",
            ])
            .args([
                format!("localport={puerto}"),
                format!("remoteip={}", desde.unwrap_or("any")),
            ]),
    )
    .map(drop)
}

fn del_sistema(programa: &str) -> Command {
    let raiz = std::env::var_os("SystemRoot").unwrap_or_else(|| r"C:\Windows".into());
    Command::new(Path::new(&raiz).join("System32").join(programa))
}

static CARPETA: OnceLock<PathBuf> = OnceLock::new();

define_windows_service!(entrada, servicio);

/// Lo llama Windows al arrancar el servicio; no sirve desde una consola.
pub fn atender(ruta: &Path) -> Result<(), String> {
    let _ = CARPETA.set(ruta.to_path_buf());
    service_dispatcher::start(NOMBRE, entrada)
        .map_err(|_| "'service' lo usa Windows. Desde una consola: 'run' o 'install'".into())
}

fn servicio(_: Vec<OsString>) {
    let (avisar, aviso) = mpsc::channel();
    let detener = avisar.clone();
    let manejador = service_control_handler::register(NOMBRE, move |control| match control {
        ServiceControl::Stop | ServiceControl::Shutdown => {
            let _ = detener.send(true);
            ServiceControlHandlerResult::NoError
        }
        ServiceControl::Interrogate => ServiceControlHandlerResult::NoError,
        _ => ServiceControlHandlerResult::NotImplemented,
    });
    let Ok(manejador) = manejador else { return };
    let informar = |estado, salida| {
        let _ = manejador.set_service_status(ServiceStatus {
            service_type: ServiceType::OWN_PROCESS,
            current_state: estado,
            controls_accepted: ServiceControlAccept::STOP | ServiceControlAccept::SHUTDOWN,
            exit_code: salida,
            checkpoint: 0,
            wait_hint: Duration::ZERO,
            process_id: None,
        });
    };
    informar(ServiceState::Running, ServiceExitCode::NO_ERROR);
    thread::spawn(move || {
        crate::correr::iniciar(CARPETA.get().expect("se define antes de arrancar"));
        let _ = avisar.send(false);
    });
    // Se puede cortar en cualquier momento: cada medición ya está en el disco
    let pedido = aviso.recv().unwrap_or(false);
    informar(
        ServiceState::Stopped,
        if pedido {
            ServiceExitCode::NO_ERROR
        } else {
            ServiceExitCode::ServiceSpecific(1)
        },
    );
}
