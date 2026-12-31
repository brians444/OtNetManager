//! Conexión TLS 1.3 que acepta un único certificado: el de la huella indicada.

use std::fmt;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use aws_lc_rs::digest;
use rustls::client::danger::{HandshakeSignatureValid, ServerCertVerified, ServerCertVerifier};
use rustls::crypto::{CryptoProvider, verify_tls13_signature, verify_tls13_signature_with_raw_key};
use rustls::pki_types::{
    CertificateDer, PrivatePkcs8KeyDer, ServerName, SubjectPublicKeyInfoDer, UnixTime,
};
use rustls::server::{AlwaysResolvesServerRawPublicKeys, ParsedCertificate};
use rustls::sign::CertifiedKey;
use rustls::{
    CertificateError, ClientConfig, ClientConnection, DigitallySignedStruct, PeerIncompatible,
    ServerConfig, ServerConnection, SignatureScheme, StreamOwned,
};

use crate::protocolo::{a_hex, de_hex};

/// SHA-256 de la clave pública del certificado (SubjectPublicKeyInfo). Es de la
/// clave y no del certificado para poder renovarlo sin tocar los colectores.
/// El código de alta trae solo los primeros 16 bytes.
#[derive(Clone, Debug, PartialEq)]
pub struct Huella(Vec<u8>);

impl Huella {
    pub fn parcial(bytes: &[u8]) -> Self {
        assert!(bytes.len() >= 16, "menos de 128 bits no identifica a nadie");
        Huella(bytes.to_vec())
    }

    pub fn bytes(&self) -> &[u8] {
        &self.0
    }

    pub fn corresponde_a(&self, completa: &Huella) -> bool {
        completa.0.starts_with(&self.0)
    }
}

impl fmt::Display for Huella {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&a_hex(&self.0))
    }
}

/// Acepta mayúsculas y los `:` que agrega openssl.
pub fn leer_huella(texto: &str) -> Result<Huella, String> {
    de_hex(&texto.replace(':', ""))
        .filter(|bytes| bytes.len() == 32)
        .map(Huella)
        .ok_or_else(|| "La huella debe ser un SHA-256: 64 dígitos hexadecimales".into())
}

#[derive(Debug)]
pub enum Error {
    /// No se esperaba esta huella, o no se indicó ninguna.
    Huella {
        recibida: Huella,
    },
    Otro(String),
}

pub struct Info {
    pub version: String,
    pub cifrado: String,
    pub respuesta: String,
}

/// Compara la huella en lugar de validar la cadena, el nombre y el vencimiento:
/// el servidor interno usa un certificado autofirmado. La firma del handshake
/// sí se verifica: prueba que el servidor tiene la clave privada.
#[derive(Debug)]
struct Verificador {
    esperada: Option<Huella>,
    identificacion: Identificacion,
    recibida: Mutex<Option<Huella>>,
    proveedor: Arc<CryptoProvider>,
}

impl ServerCertVerifier for Verificador {
    fn verify_server_cert(
        &self,
        certificado: &CertificateDer<'_>,
        _intermedios: &[CertificateDer<'_>],
        _nombre: &ServerName<'_>,
        _ocsp: &[u8],
        _ahora: UnixTime,
    ) -> Result<ServerCertVerified, rustls::Error> {
        let clave = match self.identificacion {
            Identificacion::Certificado => {
                ParsedCertificate::try_from(certificado)?.subject_public_key_info()
            }
            Identificacion::ClaveCruda => SubjectPublicKeyInfoDer::from(certificado.as_ref()),
        };
        let huella = Huella(digest::digest(&digest::SHA256, &clave).as_ref().to_vec());
        let coincide = self
            .esperada
            .as_ref()
            .is_some_and(|e| e.corresponde_a(&huella));
        *self.recibida.lock().unwrap() = Some(huella);
        if coincide {
            Ok(ServerCertVerified::assertion())
        } else {
            Err(CertificateError::ApplicationVerificationFailure.into())
        }
    }

    fn verify_tls12_signature(
        &self,
        _mensaje: &[u8],
        _certificado: &CertificateDer<'_>,
        _firma: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, rustls::Error> {
        Err(PeerIncompatible::Tls12NotOffered.into())
    }

    fn verify_tls13_signature(
        &self,
        mensaje: &[u8],
        certificado: &CertificateDer<'_>,
        firma: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, rustls::Error> {
        let algoritmos = &self.proveedor.signature_verification_algorithms;
        match self.identificacion {
            Identificacion::Certificado => {
                verify_tls13_signature(mensaje, certificado, firma, algoritmos)
            }
            Identificacion::ClaveCruda => verify_tls13_signature_with_raw_key(
                mensaje,
                &SubjectPublicKeyInfoDer::from(certificado.as_ref()),
                firma,
                algoritmos,
            ),
        }
    }

    fn requires_raw_public_keys(&self) -> bool {
        self.identificacion == Identificacion::ClaveCruda
    }

    fn supported_verify_schemes(&self) -> Vec<SignatureScheme> {
        self.proveedor
            .signature_verification_algorithms
            .supported_schemes()
    }
}

/// Cómo prueba quién es la otra punta.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Identificacion {
    /// El servidor.
    Certificado,
    /// Otro colector: su clave de siempre, sin certificado (RFC 7250).
    ClaveCruda,
}

/// Huella de la clave de un colector, igual que en `backend/app/core/collectors.py`.
pub fn huella_de_ed25519(publica: &[u8]) -> Huella {
    const CABECERA: &[u8] = b"\x30\x2a\x30\x05\x06\x03\x2b\x65\x70\x03\x21\x00";
    let clave = [CABECERA, publica].concat();
    Huella(digest::digest(&digest::SHA256, &clave).as_ref().to_vec())
}

pub type CanalDeColector = StreamOwned<ServerConnection, TcpStream>;

/// Configuración para recibir a otros colectores con la clave propia.
pub fn servidor_con_clave(privada: &str) -> Result<Arc<ServerConfig>, String> {
    let error = |e: rustls::Error| format!("No se pudo preparar el relay: {e}");
    let proveedor = Arc::new(rustls::crypto::aws_lc_rs::default_provider());
    let der = PrivatePkcs8KeyDer::from(de_hex(privada).unwrap_or_default());
    let clave = proveedor
        .key_provider
        .load_private_key(der.into())
        .map_err(error)?;
    let publica = clave
        .public_key()
        .ok_or("La clave no sirve para el relay")?;
    let publica = CertificateDer::from(publica.to_vec());
    let clave = Arc::new(CertifiedKey::new(vec![publica], clave));
    let config = ServerConfig::builder_with_provider(proveedor)
        .with_protocol_versions(&[&rustls::version::TLS13])
        .map_err(error)?
        .with_no_client_auth()
        .with_cert_resolver(Arc::new(AlwaysResolvesServerRawPublicKeys::new(clave)));
    Ok(Arc::new(config))
}

/// Recibe a otro colector. El plazo es para todo el saludo.
pub fn aceptar(
    mut tcp: TcpStream,
    config: Arc<ServerConfig>,
    plazo: Duration,
) -> Result<CanalDeColector, String> {
    let error = |e: &dyn fmt::Display| format!("no completó el saludo TLS ({e})");
    let limite = Instant::now() + plazo;
    let mut conexion = ServerConnection::new(config).map_err(|e| error(&e))?;
    tcp.set_nodelay(true).map_err(|e| error(&e))?;
    tcp.set_write_timeout(Some(plazo)).map_err(|e| error(&e))?;
    loop {
        while conexion.wants_write() {
            conexion.write_tls(&mut tcp).map_err(|e| error(&e))?;
        }
        if !conexion.is_handshaking() {
            return Ok(StreamOwned::new(conexion, tcp));
        }
        let falta = limite.saturating_duration_since(Instant::now());
        if falta.is_zero() {
            return Err(error(&"tardó demasiado"));
        }
        tcp.set_read_timeout(Some(falta)).map_err(|e| error(&e))?;
        if conexion.read_tls(&mut tcp).map_err(|e| error(&e))? == 0 {
            return Err(error(&"cerró la conexión"));
        }
        if let Err(e) = conexion.process_new_packets() {
            let _ = conexion.write_tls(&mut tcp); // le avisa el motivo
            return Err(error(&e));
        }
    }
}

pub type Canal = StreamOwned<ClientConnection, TcpStream>;

/// Verifica la huella sobre una conexión ya abierta. Devuelve también la huella
/// completa.
pub fn conectar(
    mut tcp: TcpStream,
    host: &str,
    esperada: Option<&Huella>,
    identificacion: Identificacion,
) -> Result<(Canal, Huella), Error> {
    let otro = |e: &dyn fmt::Display| Error::Otro(e.to_string());

    let proveedor = Arc::new(rustls::crypto::aws_lc_rs::default_provider());
    let verificador = Arc::new(Verificador {
        esperada: esperada.cloned(),
        identificacion,
        recibida: Mutex::new(None),
        proveedor: proveedor.clone(),
    });
    let config = ClientConfig::builder_with_provider(proveedor)
        .with_protocol_versions(&[&rustls::version::TLS13])
        .map_err(|e| otro(&e))?
        .dangerous()
        .with_custom_certificate_verifier(verificador.clone())
        .with_no_client_auth();

    let nombre = ServerName::try_from(host.to_string()).map_err(|e| otro(&e))?;
    let mut conexion = ClientConnection::new(Arc::new(config), nombre).map_err(|e| otro(&e))?;

    while conexion.is_handshaking() {
        if let Err(e) = conexion.complete_io(&mut tcp) {
            return Err(match verificador.recibida.lock().unwrap().take() {
                Some(recibida) if !esperada.is_some_and(|e| e.corresponde_a(&recibida)) => {
                    Error::Huella { recibida }
                }
                _ => otro(&e),
            });
        }
    }
    let recibida = verificador.recibida.lock().unwrap().take();
    let huella = recibida.expect("el handshake verificó el certificado");
    Ok((StreamOwned::new(conexion, tcp), huella))
}

/// Conecta y hace un pedido HTTP para comprobar que los datos van y vuelven por
/// el túnel.
pub fn probar(
    host: &str,
    puerto: u16,
    esperada: Option<&Huella>,
    timeout: Duration,
) -> Result<Info, Error> {
    let otro = |e: &dyn fmt::Display| Error::Otro(e.to_string());

    let tcp = conectar_tcp(host, puerto, timeout)
        .map_err(|e| Error::Otro(format!("no se pudo conectar a {host}:{puerto}: {e}")))?;
    let (mut canal, _) = conectar(tcp, host, esperada, Identificacion::Certificado)?;
    let version = format!("{:?}", canal.conn.protocol_version().expect("ya negociada"));
    let cifrado = canal.conn.negotiated_cipher_suite().expect("ya negociado");
    let cifrado = format!("{:?}", cifrado.suite());

    write!(
        canal,
        "GET / HTTP/1.1\r\nHost: {host}:{puerto}\r\nConnection: close\r\n\r\n"
    )
    .map_err(|e| otro(&e))?;
    let mut respuesta = String::new();
    BufReader::new(canal.take(1024))
        .read_line(&mut respuesta)
        .map_err(|e| otro(&e))?;
    let respuesta = respuesta.trim_end().to_string();
    if !respuesta.starts_with("HTTP/") {
        return Err(Error::Otro("el servidor no respondió HTTP".into()));
    }

    Ok(Info {
        version,
        cifrado,
        respuesta,
    })
}

/// Prueba cada dirección del nombre: `localhost` suele dar primero la IPv6.
pub fn conectar_tcp(host: &str, puerto: u16, timeout: Duration) -> std::io::Result<TcpStream> {
    let mut ultimo = std::io::Error::other("el nombre no tiene direcciones");
    for direccion in (host, puerto).to_socket_addrs()? {
        match TcpStream::connect_timeout(&direccion, timeout) {
            Ok(tcp) => {
                tcp.set_nodelay(true)?;
                tcp.set_read_timeout(Some(timeout))?;
                tcp.set_write_timeout(Some(timeout))?;
                return Ok(tcp);
            }
            Err(e) => ultimo = e,
        }
    }
    Err(ultimo)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn huella_ida_y_vuelta() {
        let limpia = "0a".repeat(32);
        let openssl = vec!["0A"; 32].join(":");
        assert_eq!(leer_huella(&openssl).unwrap().to_string(), limpia);
    }

    #[test]
    fn huella_invalida() {
        for mala in [
            "",
            "0a",
            &"zz".repeat(32),
            &"0a".repeat(33),
            &"ñ".repeat(32),
        ] {
            assert!(leer_huella(mala).is_err(), "{mala}");
        }
    }
}
