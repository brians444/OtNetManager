//! Rondas medidas que el servidor todavía no confirmó: un archivo por ronda.
//! Sobreviven a un corte de red, a un reinicio y a un corte de luz.

use std::collections::VecDeque;
use std::fs::{self, File};
use std::io::{self, Write};
use std::path::{Path, PathBuf};

use crate::registro::registrar;

/// Con 500 equipos medidos cada 5 minutos alcanza para más de 2 meses.
pub const LIMITE: u64 = 200 * 1024 * 1024;

pub struct Cola {
    carpeta: PathBuf,
    limite: u64,
    total: u64,
    /// Nombre (sin extensión) y tamaño, de la más vieja a la más nueva.
    rondas: VecDeque<(String, u64)>,
}

impl Cola {
    pub fn abrir(carpeta: &Path, limite: u64) -> io::Result<Self> {
        fs::create_dir_all(carpeta)?;
        let mut rondas = Vec::new();
        for entrada in fs::read_dir(carpeta)? {
            let entrada = entrada?;
            let nombre = entrada.file_name().to_string_lossy().into_owned();
            if let Some(ronda) = nombre.strip_suffix(".json") {
                rondas.push((ronda.to_string(), entrada.metadata()?.len()));
            } else if nombre.ends_with(".tmp") {
                fs::remove_file(entrada.path())?; // corte a mitad de la escritura
            }
        }
        rondas.sort();
        Ok(Cola {
            carpeta: carpeta.to_path_buf(),
            limite,
            total: rondas.iter().map(|(_, largo)| largo).sum(),
            rondas: rondas.into(),
        })
    }

    pub fn len(&self) -> usize {
        self.rondas.len()
    }

    /// Guarda una ronda. `armar` recibe el identificador que le toca.
    pub fn agregar(&mut self, ms: i64, armar: impl Fn(&str) -> String) -> io::Result<()> {
        let id = (0..)
            .map(|n| format!("{ms:015}-{n}"))
            .find(|id| !self.archivo(id).exists())
            .expect("siempre hay un número libre");
        let texto = armar(&id);
        let temporal = self.carpeta.join(format!("{id}.tmp"));
        let mut archivo = File::create(&temporal)?;
        archivo.write_all(texto.as_bytes())?;
        archivo.sync_all()?;
        drop(archivo);
        // El nombre definitivo aparece recién con el contenido completo.
        fs::rename(&temporal, self.archivo(&id))?;

        self.total += texto.len() as u64;
        self.rondas.push_back((id, texto.len() as u64));
        self.recortar();
        Ok(())
    }

    fn recortar(&mut self) {
        let mut borradas = 0;
        while self.total > self.limite && self.rondas.len() > 1 {
            let (id, _) = self.rondas[0].clone();
            self.quitar(&id);
            borradas += 1;
        }
        if borradas > 0 {
            registrar(&format!(
                "Se llenó el espacio para mediciones sin enviar: se borraron las {borradas} más viejas"
            ));
        }
    }

    /// La más vieja, con su contenido.
    pub fn primera(&mut self) -> Option<(String, String)> {
        while let Some((id, _)) = self.rondas.front().cloned() {
            match fs::read_to_string(self.archivo(&id)) {
                Ok(texto) if serde_json::from_str::<serde_json::Value>(&texto).is_ok() => {
                    return Some((id, texto));
                }
                _ => {
                    registrar(&format!("Medición {id} dañada: se descarta"));
                    self.quitar(&id);
                }
            }
        }
        None
    }

    pub fn quitar(&mut self, id: &str) {
        if let Some(i) = self.rondas.iter().position(|(ronda, _)| ronda == id) {
            let (_, largo) = self.rondas.remove(i).expect("la posición existe");
            self.total -= largo;
        }
        // Si no se puede borrar se reenviará al reiniciar: el servidor no la duplica.
        if let Err(e) = fs::remove_file(self.archivo(id))
            && e.kind() != io::ErrorKind::NotFound
        {
            registrar(&format!("No se pudo borrar la medición {id}: {e}"));
        }
    }

    fn archivo(&self, id: &str) -> PathBuf {
        self.carpeta.join(format!("{id}.json"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::carpeta::tests::Temporal;

    fn ids(cola: &Cola) -> Vec<&str> {
        cola.rondas.iter().map(|(id, _)| id.as_str()).collect()
    }

    #[test]
    fn conserva_el_orden_al_reabrir() {
        let dir = Temporal::new();
        let mut cola = Cola::abrir(&dir.0, LIMITE).unwrap();
        for ms in [2, 1, 1] {
            cola.agregar(ms, |id| format!("\"{id}\"")).unwrap();
        }
        fs::write(dir.0.join("x.tmp"), "a medias").unwrap();
        let mut cola = Cola::abrir(&dir.0, LIMITE).unwrap();
        assert_eq!(
            ids(&cola),
            [
                "000000000000001-0",
                "000000000000001-1",
                "000000000000002-0"
            ]
        );
        let (id, texto) = cola.primera().unwrap();
        assert_eq!(texto, format!("\"{id}\""));
        cola.quitar(&id);
        assert_eq!(Cola::abrir(&dir.0, LIMITE).unwrap().len(), 2);
        assert!(!dir.0.join("x.tmp").exists());
    }

    #[test]
    fn al_llenarse_borra_lo_mas_viejo() {
        let dir = Temporal::new();
        let mut cola = Cola::abrir(&dir.0, 25).unwrap();
        for ms in 1..=4 {
            cola.agregar(ms, |_| "\"12345678\"".into()).unwrap();
        }
        assert_eq!(ids(&cola), ["000000000000003-0", "000000000000004-0"]);
        assert_eq!(cola.total, 20);
    }

    #[test]
    fn saltea_archivos_danados() {
        let dir = Temporal::new();
        let mut cola = Cola::abrir(&dir.0, LIMITE).unwrap();
        cola.agregar(1, |_| "{cortado".into()).unwrap();
        cola.agregar(2, |_| "{}".into()).unwrap();
        assert_eq!(cola.primera().unwrap().1, "{}");
        assert_eq!(cola.len(), 1);
    }
}
