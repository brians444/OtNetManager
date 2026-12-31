//! Asistente en la consola: instalar y configurar sin conocer los comandos.

use std::io::{self, IsTerminal, Write};
use std::path::Path;

use crate::acciones::{self, Alta};
use crate::servicio::{self, Cuenta, Estado};
use crate::{Argumentos, comando_instalar, encabezado, informar};

const ULTIMAS_LINEAS: usize = 20;

/// `None` si se cerró la entrada.
fn leer(pregunta: &str) -> Option<String> {
    print!("{pregunta} ");
    io::stdout().flush().ok()?;
    let mut linea = String::new();
    match io::stdin().read_line(&mut linea) {
        Ok(0) | Err(_) => None,
        Ok(_) => Some(linea.trim().to_string()),
    }
}

/// Vacío cancela.
fn pedir(pregunta: &str) -> Option<String> {
    leer(pregunta).filter(|texto| !texto.is_empty())
}

/// Sin nadie en la consola, no.
pub fn confirmar(pregunta: &str) -> bool {
    io::stdin().is_terminal()
        && leer(&format!("{pregunta} [s/N]"))
            .is_some_and(|r| matches!(r.to_lowercase().as_str(), "s" | "si" | "sí" | "y" | "yes"))
}

pub fn iniciar(dir: &Path) -> bool {
    encabezado();
    if let Err(e) = servicio::comprobar_permisos() {
        println!("Para instalar o configurar, {e}.");
        println!("Los comandos disponibles se ven con: collector --help");
        // Abierto con doble clic, la ventana se cierra al terminar
        leer("Enter para salir.");
        return false;
    }
    if !acciones::dado_de_alta(dir) {
        println!("\nEste equipo todavía no está dado de alta.");
        while !acciones::dado_de_alta(dir) {
            let Some(alta) = pedir_alta() else {
                return false;
            };
            match alta {
                Ok(alta) => drop(comando_instalar(dir, Some(alta), Cuenta::Propia)),
                Err(e) => println!("{e}\n"),
            }
        }
    }
    menu(dir);
    true
}

fn pedir_alta() -> Option<Result<Alta, String>> {
    println!(
        "En la web, Colectores > Nuevo colector: copiar el comando y pegarlo acá.\n\
         También sirve solo el código. Enter para salir."
    );
    let texto = pedir(">")?;
    if texto.contains("--codigo") {
        return Some(alta_pegada(&texto));
    }
    let servidor = pedir("Dirección del servidor (HOST:PUERTO):")?;
    let redes = pedir("Redes que va a medir (ej. 10.20.0.0/16,192.168.1.0/24):")?;
    let via = leer("Si sale por otro colector, su texto HUELLA@IP:PUERTO; si no, Enter:")?;
    let via = Some(via.as_str()).filter(|v| !v.is_empty());
    Some(Alta::leer(&servidor, &texto, &redes, via))
}

/// El comando como lo muestra la web, con lo que tenga adelante.
fn alta_pegada(texto: &str) -> Result<Alta, String> {
    let partes = texto.split_whitespace().map(|p| p.replace(['"', '\''], ""));
    let args = Argumentos::leer(partes.skip_while(|p| p != "install" && p != "alta"))?;
    match args.comando.as_slice() {
        [_, servidor] => args.alta(servidor),
        _ => Err("No se reconoce el comando: copiarlo completo de la web".into()),
    }
}

fn menu(dir: &Path) {
    loop {
        println!("\n{}\n", acciones::resumen(dir));
        let instalado = servicio::estado() != Estado::NoInstalado;
        println!(
            "  1  {}\n  2  Cambiar las redes que puede medir\n  \
             3  Cambiar la dirección del servidor\n  4  Cambiar por dónde sale\n  \
             5  Usarlo como relay de otros colectores\n  6  Ver el registro",
            if instalado {
                "Reinstalar o actualizar el servicio"
            } else {
                "Instalar como servicio"
            }
        );
        if instalado {
            println!("  7  Desinstalar el servicio");
        }
        println!("  0  Salir");
        let Some(opcion) = leer("Opción:") else {
            return;
        };
        println!();
        match opcion.as_str() {
            "0" => return,
            "1" => drop(comando_instalar(dir, None, Cuenta::Propia)),
            "2" => cambiar("Redes, separadas por comas:", |t| {
                acciones::cambiar_redes(dir, t)
            }),
            "3" => cambiar("Dirección del servidor (HOST:PUERTO):", |t| {
                acciones::cambiar_servidor(dir, t)
            }),
            "4" => cambiar(
                "'directo', o el texto HUELLA@IP:PUERTO del relay que muestra la web:",
                |t| acciones::cambiar_salida(dir, t),
            ),
            "5" => relay(dir),
            "6" => mostrar_registro(dir),
            "7" if instalado && confirmar("¿Desinstalar el servicio? Los datos se conservan.") => {
                informar(acciones::desinstalar(dir));
            }
            _ => {}
        }
    }
}

fn cambiar(pregunta: &str, accion: impl Fn(&str) -> Result<String, String>) {
    println!("Enter para dejarlo como está.");
    if let Some(texto) = pedir(pregunta) {
        informar(accion(&texto));
    }
}

fn relay(dir: &Path) {
    let propias = acciones::direcciones_propias(dir);
    if !propias.is_empty() {
        println!("Direcciones de este equipo: {}", propias.join(", "));
    }
    println!("Enter para dejarlo como está.");
    let Some(texto) = pedir("IP propia y puerto donde escuchar (ej. 10.20.0.5:8007), o 'no':")
    else {
        return;
    };
    let activado = informar(acciones::cambiar_relay(dir, &texto));
    #[cfg(windows)]
    if activado && let Ok(direccion) = crate::relay::leer_direccion(&texto) {
        firewall(direccion.port());
    }
    #[cfg(not(windows))]
    let _ = activado;
}

#[cfg(windows)]
fn firewall(puerto: u16) {
    if !confirmar(&format!(
        "¿Permitir el puerto {puerto} en el firewall de Windows?"
    )) {
        return;
    }
    let Some(desde) = leer("Solo desde esta IP o red (recomendado); Enter = desde cualquiera:")
    else {
        return;
    };
    let desde = Some(desde.as_str()).filter(|d| !d.is_empty());
    informar(servicio::abrir_firewall(puerto, desde).map(|()| "Puerto permitido.".into()));
}

fn mostrar_registro(dir: &Path) {
    let ruta = acciones::ruta_del_registro(dir);
    println!("{}", ruta.display());
    match std::fs::read(&ruta) {
        Ok(bytes) => {
            let texto = String::from_utf8_lossy(&bytes);
            let lineas: Vec<_> = texto.lines().collect();
            println!(
                "{}",
                lineas[lineas.len().saturating_sub(ULTIMAS_LINEAS)..].join("\n")
            );
        }
        Err(e) => println!("{e}"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn comando_pegado_de_la_web() {
        let codigo = "AAAA-".repeat(12);
        let codigo = codigo.trim_end_matches('-');
        for inicio in [
            r".\collector.exe install",
            "sudo ./collector-linux install",
            "alta",
        ] {
            let texto = format!("{inicio} srv:8006 --codigo {codigo} --redes \"10.0.0.0/8\"");
            assert!(alta_pegada(&texto).is_ok(), "{texto}");
        }
        assert!(alta_pegada("--codigo AAAA").is_err());
        assert!(alta_pegada("install srv --codigo AAAA --redes 10.0.0.0/8").is_err());
    }
}
