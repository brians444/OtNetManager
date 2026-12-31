//! Lo que se puede hacer sobre este colector, desde los comandos o el asistente.
//! Cada acción devuelve qué contarle a quien la pidió.

use std::path::{Path, PathBuf};

use aws_lc_rs::signature::KeyPair;

use crate::carpeta::Carpeta;
use crate::codigo::{self, Codigo};
use crate::conexion::{self, separar_destino};
use crate::redes::Redes;
use crate::relay;
use crate::salida::{self, Salidas};
use crate::servicio::{self, Cuenta, Estado};

/// Datos del alta, ya revisados.
pub struct Alta {
    servidor: String,
    codigo: Codigo,
    redes: String,
    salidas: Salidas,
}

impl Alta {
    pub fn leer(
        servidor: &str,
        codigo: &str,
        redes: &str,
        via: Option<&str>,
    ) -> Result<Self, String> {
        separar_destino(servidor)?;
        Redes::leer(redes)?;
        Ok(Alta {
            servidor: servidor.into(),
            codigo: codigo::leer(codigo)?,
            redes: redes.into(),
            salidas: via.map_or_else(|| Ok(Salidas::directo()), Salidas::leer)?,
        })
    }
}

pub fn dar_de_alta(ruta: &Path, alta: &Alta) -> Result<String, String> {
    // Antes de gastar el código, comprobar que se va a poder guardar.
    let carpeta = Carpeta::crear(ruta)?;
    carpeta.guardar_redes(&alta.redes)?;
    carpeta.guardar_salidas(&alta.salidas)?;
    let (identidad, nombre) = conexion::alta(&alta.servidor, &alta.salidas, &alta.codigo)
        .map_err(|e| format!("No se pudo dar de alta: {e}"))?;
    carpeta.guardar_identidad(&identidad)?;
    Ok(format!(
        "Alta completa: este equipo es el colector '{nombre}'\nDatos en {}",
        ruta.display()
    ))
}

pub enum Instalacion {
    Lista(String),
    /// Quedó instalado, pero con esa cuenta no puede hacer ping.
    SinPing(String),
}

/// Con `alta`, primero la hace: así alcanza con un solo comando.
pub fn instalar(ruta: &Path, alta: Option<&Alta>, cuenta: Cuenta) -> Result<Instalacion, String> {
    // Lo primero, para no gastar el código si después no se puede instalar
    servicio::comprobar_permisos()?;
    match alta {
        Some(alta) => println!("{}", dar_de_alta(ruta, alta)?),
        None => drop(Carpeta::abrir(ruta).identidad()?),
    }
    println!("Instalando el servicio...");
    let situacion = servicio::instalar(ruta, cuenta)?;
    Ok(match situacion {
        Some(s) if s.ping.is_some() => Instalacion::SinPing(s.ping.unwrap_or_default()),
        Some(s) if s.conectado => Instalacion::Lista(
            "Listo: el colector está conectado y arranca solo con el equipo.".into(),
        ),
        // Lo primero que hace al arrancar es informar cómo está
        None => {
            return Err(format!(
                "El servicio quedó instalado pero no arranca: {}",
                ultimo_registro(ruta)
            ));
        }
        Some(s) => Instalacion::Lista(format!(
            "El servicio quedó instalado, pero todavía sin conexión: {}.\n\
             Sigue intentando solo. Para ver cómo está: status",
            s.detalle
        )),
    })
}

fn ultimo_registro(ruta: &Path) -> String {
    let registro = ruta_del_registro(ruta);
    std::fs::read_to_string(&registro)
        .ok()
        .and_then(|texto| texto.lines().next_back().map(String::from))
        .unwrap_or_else(|| format!("no hay nada en {}", registro.display()))
}

pub fn desinstalar(ruta: &Path) -> Result<String, String> {
    servicio::comprobar_permisos()?;
    Ok(if servicio::desinstalar()? {
        format!(
            "Servicio desinstalado. El alta y los datos quedan en {}: 'install' lo vuelve \
             a poner sin otro código. Para quitarlo del todo, borrar esa carpeta y \
             eliminarlo en la web.",
            ruta.display()
        )
    } else {
        "El servicio no está instalado.".into()
    })
}

pub fn cambiar_servidor(ruta: &Path, servidor: &str) -> Result<String, String> {
    separar_destino(servidor)?;
    let carpeta = Carpeta::abrir(ruta);
    let mut identidad = carpeta.identidad()?;
    // La clave del servidor sigue siendo la misma: otro en esa dirección no sirve
    identidad.servidor = servidor.into();
    carpeta.guardar_identidad(&identidad)?;
    Ok(aplicar(ruta, &format!("Servidor: {servidor}")))
}

pub fn cambiar_redes(ruta: &Path, texto: &str) -> Result<String, String> {
    let redes = Redes::leer(texto)?;
    let carpeta = Carpeta::abrir(ruta);
    carpeta.identidad()?;
    carpeta.guardar_redes(texto)?;
    Ok(aplicar(ruta, &format!("Redes permitidas: {redes}")))
}

pub fn cambiar_salida(ruta: &Path, texto: &str) -> Result<String, String> {
    let salidas = Salidas::leer(texto)?;
    let carpeta = Carpeta::abrir(ruta);
    carpeta.identidad()?;
    carpeta.guardar_salidas(&salidas)?;
    Ok(aplicar(ruta, &format!("Salida: {salidas}")))
}

/// `IP:PUERTO` donde escuchar a otros colectores, o `no`.
pub fn cambiar_relay(ruta: &Path, texto: &str) -> Result<String, String> {
    let carpeta = Carpeta::abrir(ruta);
    let clave = carpeta.identidad()?.clave()?;
    if texto == "no" {
        carpeta.quitar_relay()?;
        return Ok(aplicar(ruta, "Este equipo deja de ser relay."));
    }
    let direccion = relay::leer_direccion(texto)?;
    carpeta.guardar_relay(direccion)?;
    let relay = salida::texto_de_relay(&direccion.to_string(), clave.public_key().as_ref());
    Ok(aplicar(
        ruta,
        &format!(
            "Relay activado. Para salir por acá, en el otro equipo se usa:\n  {relay}\n\
             Falta autorizarlo en la web y permitir el puerto en el firewall de este equipo."
        ),
    ))
}

fn aplicar(ruta: &Path, hecho: &str) -> String {
    let resultado = match servicio::reiniciar(ruta) {
        Ok(true) => "El servicio se reinició con el cambio.".into(),
        Ok(false) => "Si está abierto en una consola, cerrarlo y volver a ejecutar 'run'.".into(),
        Err(e) => format!("Quedó guardado, pero no se pudo reiniciar el servicio: {e}"),
    };
    format!("{hecho}\n{resultado}")
}

pub fn resumen(ruta: &Path) -> String {
    let carpeta = Carpeta::abrir(ruta);
    let estado = servicio::estado();
    let mut lineas = vec![format!("Servicio:  {estado}")];
    let identidad = match carpeta.identidad() {
        Ok(identidad) => identidad,
        Err(e) => {
            lineas.push(format!("Alta:      {e}"));
            return lineas.join("\n");
        }
    };
    let o_error = |texto: Result<String, String>| texto.unwrap_or_else(|e| e);
    // Quien tiene el bloqueo es el que escribe la situación
    let corriendo = estado == Estado::Corriendo || carpeta.bloquear().is_err();
    lineas.push(format!(
        "Conexión:  {}",
        match carpeta.situacion() {
            Some(s) if corriendo && s.conectado => format!("conectado desde {}", s.hora),
            Some(s) if corriendo => format!("sin conexión: {} ({})", s.detalle, s.hora),
            _ if corriendo => "arrancando".into(),
            _ => "no está corriendo".into(),
        }
    ));
    let impedimento = carpeta.situacion().and_then(|s| s.ping);
    if let Some(motivo) = impedimento.filter(|_| corriendo) {
        lineas.push(format!("Ping:      {motivo}"));
    }
    lineas.push(format!("Servidor:  {}", identidad.servidor));
    lineas.push(format!(
        "Redes:     {}",
        o_error(carpeta.redes().map(|r| r.to_string()))
    ));
    lineas.push(format!(
        "Salida:    {}",
        o_error(carpeta.salidas().map(|s| s.to_string()))
    ));
    lineas.push(format!(
        "Relay:     {}",
        o_error(
            carpeta
                .relay()
                .map(|r| r.map_or("no".into(), |d| format!("escucha en {d}")))
        )
    ));
    lineas.push(format!("Datos en:  {}", ruta.display()));
    // Parte viene del servidor: que no pueda mandar códigos a la terminal
    let limpias = lineas.iter().map(|l| l.replace(char::is_control, " "));
    limpias.collect::<Vec<_>>().join("\n")
}

/// Direcciones de este equipo hacia las redes que mide, para elegir la del relay.
pub fn direcciones_propias(ruta: &Path) -> Vec<String> {
    let redes = Carpeta::abrir(ruta).redes();
    redes.map_or_else(|_| vec![], |r| crate::equipo::datos(None, &r).ips)
}

pub fn ruta_del_registro(ruta: &Path) -> PathBuf {
    Carpeta::abrir(ruta).registro()
}

pub fn dado_de_alta(ruta: &Path) -> bool {
    Carpeta::abrir(ruta).identidad().is_ok()
}
