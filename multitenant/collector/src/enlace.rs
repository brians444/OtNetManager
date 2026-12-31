//! Mensajes de texto sobre una conexión TLS, con el servidor o con otro colector.

use std::io::{ErrorKind, Read, Write};
use std::net::TcpStream;
use std::thread;
use std::time::{Duration, Instant};

use rustls::StreamOwned;
use serde::de::DeserializeOwned;
use tungstenite::protocol::frame::CloseFrame;
use tungstenite::protocol::{Role, WebSocketConfig};
use tungstenite::{Error as WsError, Message, WebSocket};

/// El servidor manda algo cada 15 s: pasado esto, la conexión está muerta.
const SILENCIO: Duration = Duration::from_secs(60);
/// Igual que en `backend/app/api/collector_ws.py`.
const MENSAJE_MAXIMO: usize = 4 * 1024 * 1024;
/// Antes de saber quién es.
const SALUDO_MAXIMO: usize = 4 * 1024;
/// Pausa cuando no hay nada para leer, en modo no bloqueante.
pub const PAUSA_CORTA: Duration = Duration::from_millis(20);

#[derive(Debug)]
pub enum Fallo {
    /// Lo cerró la otra punta, con su código y motivo.
    Cerrada(u16, String),
    Otro(String),
}

impl std::fmt::Display for Fallo {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Fallo::Cerrada(codigo, motivo) => write!(f, "el servidor cerró: {motivo} ({codigo})"),
            Fallo::Otro(e) => f.write_str(e),
        }
    }
}

impl From<String> for Fallo {
    fn from(e: String) -> Self {
        Fallo::Otro(e)
    }
}

fn limites(maximo: usize) -> WebSocketConfig {
    WebSocketConfig::default()
        .max_message_size(Some(maximo))
        .max_frame_size(Some(maximo))
}

pub struct Enlace<S> {
    ws: WebSocket<S>,
    ultimo: Instant,
    bloqueante: bool,
    /// Quedó algo sin terminar de enviar (solo en modo no bloqueante).
    pendiente: bool,
}

impl<S: Read + Write> Enlace<S> {
    fn new(ws: WebSocket<S>) -> Self {
        Enlace {
            ws,
            ultimo: Instant::now(),
            bloqueante: true,
            pendiente: false,
        }
    }

    /// Con el servidor, que habla WebSocket sobre HTTP.
    pub fn con_servidor(canal: S, url: String) -> Result<Self, Fallo> {
        let config = Some(limites(MENSAJE_MAXIMO));
        let (ws, _) = tungstenite::client::client_with_config(url, canal, config)
            .map_err(|e| format!("el servidor no aceptó la conexión: {e}"))?;
        Ok(Enlace::new(ws))
    }

    /// Entre colectores no hace falta HTTP: solo el formato de los mensajes.
    pub fn con_relay(canal: S) -> Self {
        let config = Some(limites(MENSAJE_MAXIMO));
        Enlace::new(WebSocket::from_raw_socket(canal, Role::Client, config))
    }

    /// Del lado del relay. Solo acepta mensajes cortos hasta `identificado`.
    pub fn con_colector(canal: S) -> Self {
        let config = Some(limites(SALUDO_MAXIMO));
        Enlace::new(WebSocket::from_raw_socket(canal, Role::Server, config))
    }

    pub fn identificado(&mut self) {
        self.ws.set_config(|c| *c = limites(MENSAJE_MAXIMO));
    }

    pub fn enviar(&mut self, texto: String) -> Result<(), Fallo> {
        let resultado = self.ws.send(Message::text(texto));
        self.enviado(resultado)
    }

    fn enviado(&mut self, resultado: Result<(), WsError>) -> Result<(), Fallo> {
        self.pendiente = match resultado {
            Ok(()) => false,
            Err(WsError::Io(e)) if !self.bloqueante && e.kind() == ErrorKind::WouldBlock => true,
            Err(e) => return Err(Fallo::Otro(format!("no se pudo enviar: {e}"))),
        };
        Ok(())
    }

    /// Si se puede mandar otro mensaje. Termina de enviar lo que haya quedado.
    pub fn libre(&mut self) -> Result<bool, Fallo> {
        if self.pendiente {
            let resultado = self.ws.flush();
            self.enviado(resultado)?;
        }
        Ok(!self.pendiente)
    }

    /// El próximo mensaje, o `None` si por ahora no hay.
    pub fn recibir(&mut self) -> Result<Option<String>, Fallo> {
        match self.ws.read() {
            Ok(Message::Text(texto)) => {
                self.ultimo = Instant::now();
                Ok(Some(texto.to_string()))
            }
            Ok(Message::Close(motivo)) => {
                let _ = self.ws.flush(); // contesta el cierre
                Err(match motivo {
                    Some(m) => Fallo::Cerrada(m.code.into(), m.reason.to_string()),
                    None => Fallo::Otro("la otra punta cerró la conexión".into()),
                })
            }
            Ok(_) => Ok(None),
            Err(WsError::Io(e))
                if matches!(e.kind(), ErrorKind::WouldBlock | ErrorKind::TimedOut) =>
            {
                if self.ultimo.elapsed() > SILENCIO {
                    return Err(Fallo::Otro("la otra punta dejó de responder".into()));
                }
                Ok(None)
            }
            Err(e) => Err(Fallo::Otro(format!("se cortó la conexión: {e}"))),
        }
    }

    /// Para el saludo inicial, donde siempre hay un próximo mensaje.
    pub fn esperar<T: DeserializeOwned>(&mut self, plazo: Duration) -> Result<T, Fallo> {
        let limite = Instant::now() + plazo;
        while Instant::now() < limite {
            if let Some(texto) = self.recibir()? {
                return serde_json::from_str(&texto)
                    .map_err(|e| Fallo::Otro(format!("mensaje inválido: {e}")));
            }
            if !self.bloqueante {
                thread::sleep(PAUSA_CORTA);
            }
        }
        Err(Fallo::Otro("no contestó a tiempo".into()))
    }

    /// Avisa el motivo y espera un momento a que llegue.
    pub fn cerrar(&mut self, codigo: u16, motivo: &str) {
        let marco = CloseFrame {
            code: codigo.into(),
            reason: motivo.chars().take(30).collect::<String>().into(),
        };
        let _ = self.ws.close(Some(marco));
        let limite = Instant::now() + Duration::from_secs(2);
        while Instant::now() < limite {
            match self.ws.read() {
                Ok(_) => {}
                Err(WsError::Io(e)) if e.kind() == ErrorKind::WouldBlock => {
                    thread::sleep(PAUSA_CORTA);
                }
                Err(_) => return,
            }
        }
    }
}

impl<C> Enlace<StreamOwned<C, TcpStream>>
where
    StreamOwned<C, TcpStream>: Read + Write,
{
    pub fn tcp(&self) -> &TcpStream {
        &self.ws.get_ref().sock
    }

    /// Para atender dos conexiones desde un solo hilo.
    pub fn no_bloquear(&mut self) -> Result<(), Fallo> {
        self.tcp()
            .set_nonblocking(true)
            .map_err(|e| e.to_string())?;
        self.bloqueante = false;
        Ok(())
    }
}
