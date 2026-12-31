//! Funcionamiento continuo: un hilo mide y guarda en disco, otro envía. Medir
//! no depende de que haya conexión.

use std::path::Path;
use std::sync::{Condvar, Mutex, MutexGuard};
use std::thread;
use std::time::{Duration, Instant};

use crate::carpeta::{Carpeta, Memoria, Situacion};
use crate::cola::{self, Cola};
use crate::conexion::{self, Colector};
use crate::enlace::Fallo;
use crate::medidor::{self, Ronda};
use crate::ping;
use crate::protocolo::{
    Autorizados, CIERRE_NO_AUTORIZADO, CIERRE_REEMPLAZADO, Config, DelColector,
};
use crate::redes::Redes;
use crate::registro::{self, anotar, registrar};
use crate::relay::Relay;
use crate::reloj::{self, Reloj};
use crate::salida::Acceso;

const ESPERA_MAXIMA: Duration = Duration::from_secs(60);

struct Estado {
    config: Option<Config>,
    reloj: Reloj,
}

struct Compartido {
    carpeta: Carpeta,
    estado: Mutex<Estado>,
    cambio: Condvar,
    cola: Mutex<Cola>,
}

fn tomar<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    // Solo se envenena si otro hilo falló, y en ese caso el proceso ya termina.
    mutex.lock().expect("falló otro hilo")
}

/// Como servicio no hay consola: si no puede ni empezar, el motivo tiene que quedar
/// en el registro. Solo vuelve en ese caso.
pub fn iniciar(ruta: &Path) {
    let _ = registro::iniciar(&Carpeta::abrir(ruta).registro());
    if let Err(e) = correr(ruta) {
        registrar(&e);
    }
}

fn correr(ruta: &Path) -> Result<(), String> {
    let carpeta = Carpeta::abrir(ruta);
    let acceso = Acceso::new(carpeta.identidad()?, carpeta.salidas()?)?;
    let redes = carpeta.redes()?;
    let escucha = carpeta.relay()?;
    let _bloqueo = carpeta.bloquear()?;
    let cola = Cola::abrir(&carpeta.pendientes(), cola::LIMITE)
        .map_err(|e| format!("No se pudieron leer las mediciones pendientes: {e}"))?;
    let memoria = carpeta.memoria();
    registro::iniciar(&carpeta.registro())?;
    registrar(&format!(
        "Colector {} | servidor {} | {} mediciones por enviar",
        env!("CARGO_PKG_VERSION"),
        acceso.identidad.servidor,
        cola.len()
    ));
    registrar(&format!("Redes permitidas: {redes}"));
    registrar(&format!("Salida: {}", acceso.salidas));
    registrar(&format!("Registro en {}", carpeta.registro().display()));
    let impedimento = ping::impedimento();
    if let Some(motivo) = &impedimento {
        registrar(&format!("Ping: {motivo}"));
    }
    let informar = |conectado, detalle: &str| {
        let guardado = carpeta.guardar_situacion(&Situacion {
            hora: reloj::ahora_utc(),
            conectado,
            detalle: detalle.into(),
            ping: impedimento.clone(),
        });
        if let Err(e) = guardado {
            registrar(&e);
        }
    };
    informar(false, "conectando");
    let compartido = Compartido {
        carpeta: Carpeta::abrir(ruta),
        estado: Mutex::new(Estado {
            config: memoria.config,
            reloj: Reloj::new(memoria.desfase_ms),
        }),
        cambio: Condvar::new(),
        cola: Mutex::new(cola),
    };

    let relay = Relay::new(&acceso, || compartido.autorizados())?;
    let direccion = escucha.map(|d| d.to_string());
    thread::scope(|hilos| {
        if let Some(escucha) = escucha {
            hilos.spawn(move || relay.escuchar(escucha));
        }
        let medidor = hilos.spawn(|| medir_siempre(&compartido, &redes));
        let conexion = hilos.spawn(|| {
            let mut espera = Duration::ZERO;
            loop {
                let mut conecto = false;
                let fallo =
                    conexion::atender(&acceso, &redes, direccion.as_deref(), &&compartido, || {
                        registrar("Conectado");
                        informar(true, "");
                        conecto = true;
                    });
                if let Fallo::Cerrada(CIERRE_NO_AUTORIZADO, _) = fallo {
                    compartido.dejar_de_medir();
                }
                registrar(&format!("Sin conexión: {fallo}"));
                informar(false, &fallo.to_string());
                espera = proxima_espera(if conecto { Duration::ZERO } else { espera }, &fallo);
                thread::sleep(espera + espera.mul_f64(azar() / 2.0));
            }
        });
        // Ninguno termina salvo por un error de programación: en ese caso hay
        // que salir, para que el servicio se reinicie en lugar de quedar a medias.
        while !medidor.is_finished() && !conexion.is_finished() {
            thread::sleep(Duration::from_secs(1));
        }
        std::process::exit(1);
    })
}

/// Crece hasta un minuto, para no castigar a un servidor que está volviendo.
fn proxima_espera(anterior: Duration, fallo: &Fallo) -> Duration {
    match fallo {
        Fallo::Cerrada(CIERRE_NO_AUTORIZADO | CIERRE_REEMPLAZADO, _) => ESPERA_MAXIMA,
        _ => (anterior * 2).clamp(Duration::from_secs(1), ESPERA_MAXIMA),
    }
}

/// Entre 0 y 1: evita que todos los colectores reconecten a la vez.
fn azar() -> f64 {
    let mut byte = [0u8];
    let _ = aws_lc_rs::rand::fill(&mut byte);
    f64::from(byte[0]) / 255.0
}

fn medir_siempre(compartido: &Compartido, redes: &Redes) {
    let mut ultima: Option<Instant> = None;
    let mut ultimo_error = None;
    let mut destinos = Vec::new();
    loop {
        let (config, medido_en) = esperar_turno(compartido, ultima);
        ultima = Some(Instant::now());
        // Las direcciones, solo cuando cambian: cada ronda va a las mismas
        if config.targets != destinos {
            // Lo no permitido no se mide: acá solo va lo que sale a la red
            let ips = config.targets.iter().map(|d| d.ip.as_str());
            let ips = ips.filter(|ip| ip.trim().parse().is_ok_and(|ip| redes.permite(ip)));
            anotar(&format!(
                "Monitoreo cada {} s de: {}",
                config.interval_seconds,
                registro::direcciones(ips)
            ));
            destinos = config.targets.clone();
        }
        let ronda = medidor::medir(&config, redes, &ping::ping);
        let responden = ronda.resultados.iter().filter(|r| r.1.is_some()).count();
        anotar(&format!(
            "Monitoreo: ping a {} equipos, responden {responden}",
            config.targets.len() - ronda.denegadas
        ));
        if ronda.error != ultimo_error {
            registrar(ronda.error.as_deref().unwrap_or("Ping: funciona otra vez"));
            ultimo_error = ronda.error.clone();
        }
        guardar(compartido, medido_en, &ronda);
    }
}

/// Espera a que haya equipos para medir y pase el intervalo desde el comienzo
/// de la ronda anterior. Devuelve también la hora de la ronda.
fn esperar_turno(compartido: &Compartido, ultima: Option<Instant>) -> (Config, i64) {
    let mut estado = tomar(&compartido.estado);
    loop {
        let falta = match &estado.config {
            Some(config) if !config.targets.is_empty() => {
                let intervalo = Duration::from_secs(config.interval_seconds.max(1).into());
                ultima.map_or(Duration::ZERO, |t| intervalo.saturating_sub(t.elapsed()))
            }
            _ => Duration::MAX,
        };
        if falta.is_zero() {
            let config = estado.config.clone().expect("recién se comprobó");
            return (config, estado.reloj.ahora_ms());
        }
        estado = if falta == Duration::MAX {
            compartido.cambio.wait(estado).expect("falló otro hilo")
        } else {
            let espera = compartido.cambio.wait_timeout(estado, falta);
            espera.expect("falló otro hilo").0
        };
    }
}

fn guardar(compartido: &Compartido, medido_en: i64, ronda: &Ronda) {
    let guardado = tomar(&compartido.cola).agregar(medido_en, |id| {
        DelColector::Results {
            batch: id.into(),
            measured_at: medido_en,
            results: (&ronda.resultados).into(),
            denied: ronda.denegadas,
            error: ronda.error.as_deref().map(Into::into),
        }
        .a_json()
    });
    if let Err(e) = guardado {
        registrar(&format!("Se perdió una medición, no se pudo guardar: {e}"));
    }
}

impl Compartido {
    fn autorizados(&self) -> Autorizados {
        let estado = tomar(&self.estado);
        let config = estado.config.as_ref();
        config.map_or_else(Autorizados::default, |config| config.relay.clone())
    }

    /// Lo dieron de baja: no es un corte, así que no tiene que seguir midiendo, ni
    /// ser relay de otros. Si lo vuelven a aceptar, recibe la configuración de nuevo.
    fn dejar_de_medir(&self) {
        let mut estado = tomar(&self.estado);
        if let Some(config) = &mut estado.config
            && (config.relay != Autorizados::default() || !config.targets.is_empty())
        {
            config.relay = Autorizados::default();
            config.targets.clear();
            self.recordar(&estado);
        }
    }

    fn recordar(&self, estado: &Estado) {
        let memoria = Memoria {
            desfase_ms: estado.reloj.desfase(),
            config: estado.config.clone(),
        };
        if let Err(e) = self.carpeta.guardar_memoria(&memoria) {
            registrar(&e);
        }
    }
}

impl Colector for &Compartido {
    fn hora_del_servidor(&self, ms: i64) {
        let mut estado = tomar(&self.estado);
        let anterior = estado.reloj.desfase();
        estado.reloj.sincronizar(ms);
        if (estado.reloj.desfase() - anterior).abs() > 1000 {
            self.recordar(&estado);
        }
    }

    fn nueva_config(&self, config: Config) {
        let mut estado = tomar(&self.estado);
        if estado.config.as_ref() == Some(&config) {
            return;
        }
        registrar(&format!(
            "Configuración: {} equipos cada {} s",
            config.targets.len(),
            config.interval_seconds
        ));
        if estado.config.as_ref().map(|c| &c.relay.clients) != Some(&config.relay.clients)
            && !config.relay.clients.is_empty()
        {
            let nombres: Vec<_> = config.relay.clients.iter().map(|c| &*c.name).collect();
            registrar(&format!(
                "Autorizados a salir por acá: {}",
                nombres.join(", ")
            ));
        }
        estado.config = Some(config);
        self.recordar(&estado);
        self.cambio.notify_all();
    }

    fn pendiente(&self) -> Option<(String, String)> {
        tomar(&self.cola).primera()
    }

    fn confirmada(&self, id: &str) {
        tomar(&self.cola).quitar(id);
    }

    fn rechazada(&self, id: &str) {
        registrar(&format!(
            "El servidor rechazó la medición {id}: se descarta"
        ));
        tomar(&self.cola).quitar(id);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn la_espera_crece_hasta_un_minuto() {
        let corte = Fallo::Otro("corte".into());
        let mut espera = Duration::ZERO;
        let esperas: Vec<_> = (0..8)
            .map(|_| {
                espera = proxima_espera(espera, &corte);
                espera.as_secs()
            })
            .collect();
        assert_eq!(esperas, [1, 2, 4, 8, 16, 32, 60, 60]);
        let revocado = Fallo::Cerrada(CIERRE_NO_AUTORIZADO, String::new());
        assert_eq!(proxima_espera(Duration::ZERO, &revocado), ESPERA_MAXIMA);
    }
}
