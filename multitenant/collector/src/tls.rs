//! Conexión TLS 1.3 que acepta un único certificado: el de la huella indicada.

use std::fmt;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use aws_lc_rs::digest;
use rustls::client::danger::{HandshakeSignatureValid, ServerCertVerified, ServerCertVerifier};
use rustls::crypto::{CryptoProvider, verify_tls13_signature};
use rustls::pki_types::{CertificateDer, ServerName, UnixTime};
use rustls::{
    CertificateError, ClientConfig, ClientConnection, DigitallySignedStruct, PeerIncompatible,
    SignatureScheme, StreamOwned,
};

/// SHA-256 del certificado completo (DER), igual que
/// `openssl x509 -fingerprint -sha256`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Huella([u8; 32]);

impl fmt::Display for Huella {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.0.iter().try_for_each(|b| write!(f, "{b:02x}"))
    }
}

/// Acepta mayúsculas y los `:` que agrega openssl.
pub fn leer_huella(texto: &str) -> Result<Huella, String> {
    let hex: Vec<u8> = texto.bytes().filter(|b| *b != b':').collect();
    let mut bytes = [0u8; 32];
    if hex.len() != 64 || !hex.iter().all(u8::is_ascii_hexdigit) {
        return Err("La huella debe ser un SHA-256: 64 dígitos hexadecimales".into());
    }
    for (byte, par) in bytes.iter_mut().zip(hex.as_chunks::<2>().0) {
        let par = std::str::from_utf8(par).expect("ya se validó que es ASCII");
        *byte = u8::from_str_radix(par, 16).expect("ya se validó que es hexadecimal");
    }
    Ok(Huella(bytes))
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
        let hash = digest::digest(&digest::SHA256, certificado);
        let huella = Huella(hash.as_ref().try_into().expect("SHA-256 son 32 bytes"));
        *self.recibida.lock().unwrap() = Some(huella);
        if self.esperada == Some(huella) {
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
        verify_tls13_signature(
            mensaje,
            certificado,
            firma,
            &self.proveedor.signature_verification_algorithms,
        )
    }

    fn supported_verify_schemes(&self) -> Vec<SignatureScheme> {
        self.proveedor
            .signature_verification_algorithms
            .supported_schemes()
    }
}

/// Conecta, verifica la huella y hace un pedido HTTP para comprobar que los
/// datos van y vuelven por el túnel.
pub fn probar(
    host: &str,
    puerto: u16,
    esperada: Option<Huella>,
    timeout: Duration,
) -> Result<Info, Error> {
    let otro = |e: &dyn fmt::Display| Error::Otro(e.to_string());

    let proveedor = Arc::new(rustls::crypto::aws_lc_rs::default_provider());
    let verificador = Arc::new(Verificador {
        esperada,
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
    let mut tcp = conectar(host, puerto, timeout).map_err(|e| otro(&e))?;

    while conexion.is_handshaking() {
        if let Err(e) = conexion.complete_io(&mut tcp) {
            return Err(match *verificador.recibida.lock().unwrap() {
                Some(recibida) if esperada != Some(recibida) => Error::Huella { recibida },
                _ => otro(&e),
            });
        }
    }
    let version = format!("{:?}", conexion.protocol_version().expect("ya negociada"));
    let cifrado = conexion.negotiated_cipher_suite().expect("ya negociado");
    let cifrado = format!("{:?}", cifrado.suite());

    let mut canal = StreamOwned::new(conexion, tcp);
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
fn conectar(host: &str, puerto: u16, timeout: Duration) -> std::io::Result<TcpStream> {
    let mut ultimo = std::io::Error::other("el nombre no tiene direcciones");
    for direccion in (host, puerto).to_socket_addrs()? {
        match TcpStream::connect_timeout(&direccion, timeout) {
            Ok(tcp) => {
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
