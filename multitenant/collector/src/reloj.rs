//! Hora del servidor. Las mediciones se guardan con ella para que un equipo con
//! la hora mal no ensucie el historial. Entre sincronizaciones avanza con el
//! reloj monótono, que no salta si alguien cambia la hora del equipo.

use std::time::{Instant, SystemTime, UNIX_EPOCH};

pub struct Reloj {
    sincronizado: Option<(Instant, i64)>,
    /// Servidor menos equipo, en ms. Sirve al arrancar sin conexión.
    desfase: i64,
}

impl Reloj {
    pub fn new(desfase: i64) -> Self {
        Reloj {
            sincronizado: None,
            desfase,
        }
    }

    pub fn sincronizar(&mut self, servidor_ms: i64) {
        self.sincronizado = Some((Instant::now(), servidor_ms));
        self.desfase = servidor_ms - equipo_ms();
    }

    pub fn ahora_ms(&self) -> i64 {
        match self.sincronizado {
            Some((instante, ms)) => ms + instante.elapsed().as_millis() as i64,
            None => equipo_ms() + self.desfase,
        }
    }

    pub fn desfase(&self) -> i64 {
        self.desfase
    }
}

fn equipo_ms() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_millis() as i64)
}

/// Mensaje al registro, con la hora UTC del equipo.
pub fn registrar(mensaje: &str) {
    eprintln!("{} {mensaje}", formato_utc(equipo_ms() / 1000));
}

/// `2026-12-26 14:05:09Z`. Algoritmo civil_from_days de Howard Hinnant.
fn formato_utc(segundos: i64) -> String {
    let (dias, resto) = (segundos.div_euclid(86_400), segundos.rem_euclid(86_400));
    let z = dias + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let dia = doy - (153 * mp + 2) / 5 + 1;
    let mes = if mp < 10 { mp + 3 } else { mp - 9 };
    let anio = yoe + era * 400 + i64::from(mes <= 2);
    format!(
        "{anio:04}-{mes:02}-{dia:02} {:02}:{:02}:{:02}Z",
        resto / 3600,
        resto / 60 % 60,
        resto % 60
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fechas() {
        assert_eq!(formato_utc(0), "1970-01-01 00:00:00Z");
        assert_eq!(formato_utc(951_782_400), "2000-02-29 00:00:00Z");
        assert_eq!(formato_utc(1_798_293_909), "2026-12-26 14:05:09Z");
    }

    #[test]
    fn usa_la_hora_del_servidor() {
        let mut reloj = Reloj::new(3_600_000);
        assert!((reloj.ahora_ms() - equipo_ms() - 3_600_000).abs() < 1000);
        reloj.sincronizar(5_000);
        assert!((5_000..6_000).contains(&reloj.ahora_ms()));
        assert!((reloj.desfase() + equipo_ms() - 5_000).abs() < 1000);
    }
}
