use super::*;
use crate::carpeta::Identidad;
use crate::codigo::Codigo;
use crate::protocolo::{ClienteAutorizado, CodigoAutorizado, Firmante, codigo_para_relay};
use crate::salida::{Conexion, Salidas, texto_de_relay};
use crate::tls::Huella;
use aws_lc_rs::digest;
use aws_lc_rs::signature::{Ed25519KeyPair, KeyPair};

const SECRETO: [u8; 10] = [7; 10];
const NONCE: [u8; 32] = [5; 32];
const NADIE: &str = "198.51.100.1:1";

fn acceso(id: u32) -> Acceso {
    let clave = Ed25519KeyPair::generate().unwrap();
    let identidad = Identidad {
        servidor: NADIE.into(),
        huella: "ab".repeat(32),
        tenant_id: 1,
        collector_id: id,
        clave_privada: a_hex(clave.to_pkcs8().unwrap().as_ref()),
    };
    Acceso::new(identidad, Salidas::directo()).unwrap()
}

fn por(relay: &str, acceso: Acceso) -> Acceso {
    Acceso {
        salidas: Salidas::leer(relay).unwrap(),
        ..acceso
    }
}

fn autorizar(clientes: &[&Acceso]) -> Autorizados {
    let clients = clientes.iter().map(|acceso| ClienteAutorizado {
        id: acceso.identidad.collector_id,
        name: format!("C{}", acceso.identidad.collector_id),
        public_key: a_hex(acceso.clave.public_key().as_ref()),
    });
    let codigo = digest::digest(&digest::SHA256, &SECRETO);
    Autorizados {
        clients: clients.collect(),
        codes: vec![CodigoAutorizado {
            name: "nuevo".into(),
            hash: a_hex(&codigo_para_relay(codigo.as_ref())),
        }],
    }
}

/// Relay corriendo hasta que termine el proceso de test.
fn levantar(
    acceso: Acceso,
    autorizados: impl Fn() -> Autorizados + Send + Sync + 'static,
) -> String {
    let escucha = TcpListener::bind("127.0.0.1:0").unwrap();
    let direccion = escucha.local_addr().unwrap().to_string();
    let texto = texto_de_relay(&direccion, acceso.clave.public_key().as_ref());
    thread::spawn(move || Relay::new(&acceso, autorizados).unwrap().atender(&escucha));
    texto
}

/// Último de la cadena: hace de servidor con el saludo de un relay. Manda
/// `mensajes` y devuelve cada cosa que recibe dentro de un `ack`. Con "chau"
/// cierra.
fn servidor(mensajes: &'static [&'static str]) -> String {
    let acceso = acceso(99);
    let escucha = TcpListener::bind("127.0.0.1:0").unwrap();
    let direccion = escucha.local_addr().unwrap().to_string();
    let texto = texto_de_relay(&direccion, acceso.clave.public_key().as_ref());
    let config = tls::servidor_con_clave(&acceso.identidad.clave_privada).unwrap();
    thread::spawn(move || {
        for tcp in escucha.incoming() {
            let config = config.clone();
            thread::spawn(move || -> Result<(), Fallo> {
                let mut enlace = Enlace::con_colector(tls::aceptar(tcp.unwrap(), config, TIMEOUT)?);
                enlace.identificado();
                let nonce = a_hex(&NONCE);
                enviar(
                    &mut enlace,
                    &DelRelay::Hello {
                        nonce: nonce.clone(),
                    },
                )?;
                let _: Presentacion = enlace.esperar(TIMEOUT)?;
                let server_fingerprint = "ab".repeat(32);
                let listo = DelRelay::Ready {
                    collector_id: 99,
                    server_fingerprint,
                };
                enviar(&mut enlace, &listo)?;
                enviar(&mut enlace, &DelServidor::Challenge { nonce })?;
                for mensaje in mensajes {
                    enlace.enviar(mensaje.to_string())?;
                }
                loop {
                    let Some(texto) = enlace.recibir()? else {
                        continue;
                    };
                    if texto.contains("chau") {
                        enlace.cerrar(4001, "Colector no autorizado");
                        return Ok(());
                    }
                    let resumen = digest::digest(&digest::SHA256, texto.as_bytes());
                    let batch = a_hex(resumen.as_ref());
                    enviar(&mut enlace, &DelServidor::Ack { batch })?;
                }
            });
        }
    });
    texto
}

/// Manda un texto y comprueba que al servidor llegue exactamente ese.
fn llega_igual(conexion: &mut Conexion, texto: String) {
    let resumen = digest::digest(&digest::SHA256, texto.as_bytes());
    conexion.enlace.enviar(texto).unwrap();
    let DelServidor::Ack { batch } = conexion.enlace.esperar(TIMEOUT).unwrap() else {
        panic!("no es un ack");
    };
    assert_eq!(batch, a_hex(resumen.as_ref()));
}

fn auth(id: u32) -> String {
    format!(
        r#"{{"type":"auth","tenant_id":1,"collector_id":{id},"version":"x","platform":"x","host":{{"hostname":"h","os":"o","ips":[]}},"via":null,"relay":null}}"#
    )
}

fn firmante<'a>(acceso: &'a Acceso, conexion: &Conexion) -> Firmante<'a> {
    Firmante {
        clave: &acceso.clave,
        huella: conexion.huella.clone(),
        nonce: conexion.nonce.clone(),
        seq: 0,
    }
}

fn error_de(resultado: Result<Conexion, Fallo>) -> String {
    resultado.err().expect("tenía que fallar").to_string()
}

#[test]
fn repite_lo_conocido_a_traves_de_dos_relays() {
    // Lo desconocido, lo roto y los campos de más quedan en el primer relay
    let servidor = servidor(&[
        r#"{"type":"run","command":"format c:"}"#,
        "no es json",
        r#"{"type":"ping","id":1,"ips":["10.0.0.1","x; rm"],"timeout_seconds":1,"attempts":1}"#,
        r#"{"type":"ports","id":2,"ip":"10.0.0.1","ports":[80],"host":"10.9.9.9","command":"x"}"#,
    ]);
    let (b, c) = (acceso(2), acceso(3));
    let permiso = autorizar(&[&b]);
    let relay_a = levantar(por(&servidor, acceso(1)), move || permiso.clone());
    let permiso = autorizar(&[&c]);
    let relay_b = levantar(por(&relay_a, b), move || permiso.clone());

    let c = por(&relay_b, c);
    let mut conexion = c.abrir(1).unwrap();
    assert_eq!((conexion.via, &conexion.nonce[..]), (Some(2), &NONCE[..]));
    let pedido: serde_json::Value = conexion.enlace.esperar(TIMEOUT).unwrap();
    assert_eq!(
        pedido,
        serde_json::json!({
            "type": "ports", "id": 2, "ip": "10.0.0.1", "ports": [80], "requested_by": null,
        })
    );
    let mut firmante = firmante(&c, &conexion);
    llega_igual(&mut conexion, firmante.firmar(&auth(3)));
    llega_igual(&mut conexion, firmante.firmar(r#"{"type":"alive"}"#));
    // Una medición grande, que no entra de una vez en los buffers del sistema
    let resultados = "[1,2.5],".repeat(200_000);
    llega_igual(
        &mut conexion,
        firmante.firmar(&format!(
            r#"{{"type":"results","batch":"b","measured_at":1,"results":[{}[2,null]],"denied":0,"error":null}}"#,
            resultados
        )),
    );
    // El cierre del servidor llega con su código
    let chau =
        r#"{"type":"results","batch":"chau","measured_at":1,"results":[],"denied":0,"error":null}"#;
    conexion.enlace.enviar(firmante.firmar(chau)).unwrap();
    let fallo = conexion.enlace.esperar::<DelServidor>(TIMEOUT).unwrap_err();
    assert!(matches!(fallo, Fallo::Cerrada(4001, m) if m == "Colector no autorizado"));

    // Tres pasos ya son demasiados con los que faltan
    assert!(c.abrir(2).is_ok());
    assert!(error_de(c.abrir(3)).contains("demasiados relays"));
    assert!(error_de(c.abrir(4)).contains("demasiados relays"));
}

#[test]
fn alta_solo_con_el_codigo() {
    let permiso = autorizar(&[]);
    let relay = levantar(por(&servidor(&[]), acceso(1)), move || permiso.clone());
    let salidas = Salidas::leer(&relay).unwrap();
    let codigo = |secreto, huella: u8| Codigo {
        tenant_id: 1,
        secreto,
        huella: Huella::parcial(&[huella; 16]),
    };
    let entrar = |codigo| salida::abrir_con_codigo(NADIE, &salidas, &codigo);
    let mut conexion = entrar(codigo(SECRETO, 0xab)).unwrap();
    let alta = DelColector::Enroll {
        tenant_id: 1,
        public_key: "aa".into(),
        proof: "bb".into(),
        signature: "cc".into(),
        version: "x".into(),
        platform: "x".into(),
    };
    llega_igual(&mut conexion, alta.a_json());
    assert!(error_de(entrar(codigo([8; 10], 0xab))).contains("no lo tiene autorizado"));
    assert!(error_de(entrar(codigo(SECRETO, 0xac))).contains("otro servidor"));
}

#[test]
fn solo_pasa_lo_que_corresponde() {
    let sesion = |quien, por_otro| Sesion {
        quien,
        nombre: String::new(),
        por_otro,
    };
    let c3 = || Quien::Colector {
        id: 3,
        nombre: "C3".into(),
        clave: "aa".into(),
    };
    let (colector, relay) = (sesion(c3(), false), sesion(c3(), true));
    let nuevo = Quien::Alta {
        nombre: "nuevo".into(),
        codigo: "aa".into(),
    };
    let alta = sesion(nuevo, false);
    let firmado = |body: &str| {
        serde_json::json!({"type": "signed", "seq": 1, "body": body, "signature": "00"}).to_string()
    };
    let enroll = r#"{"type":"enroll","tenant_id":1,"public_key":"a","proof":"b","signature":"c","version":"x","platform":"x"}"#;
    let vivo = r#"{"type":"alive"}"#;
    for (quien, ya_ingreso, texto, pasa) in [
        (&colector, false, firmado(&auth(3)), true),
        (&colector, false, firmado(&auth(4)), false), // en nombre de otro
        (&colector, true, firmado(&auth(3)), false),
        (&colector, false, firmado(vivo), false),
        (&colector, true, firmado(vivo), true),
        (&colector, true, vivo.into(), false), // sin firma
        (&colector, true, firmado(&firmado(vivo)), false),
        (&colector, true, firmado(r#"{"type":"otro"}"#), false),
        (&colector, true, firmado("GET / HTTP/1.1"), false),
        (&colector, false, enroll.into(), false),
        (&relay, false, firmado(&auth(4)), true),
        (&relay, false, enroll.into(), true),
        (&relay, false, vivo.into(), false),
        (&alta, false, enroll.into(), true),
        (&alta, false, firmado(&auth(3)), false),
    ] {
        let mut ingreso = ya_ingreso;
        let resultado = para_servidor(&texto, quien, &mut ingreso);
        assert_eq!(resultado.is_ok(), pasa, "{texto}");
    }
}

#[test]
fn rechaza_a_los_demas() {
    let (cliente, otro, ajeno) = (acceso(2), acceso(2), acceso(3));
    let autorizados = autorizar(&[&cliente]);
    let presentar = |quien: &Acceso, huella: &[u8], nonce: &[u8]| {
        let presentacion = Presentacion::Collector {
            collector_id: quien.identidad.collector_id,
            signature: a_hex(quien.clave.sign(&firma_relay(huella, nonce)).as_ref()),
            hops: 1,
        };
        reconocer(&presentacion, &[1; 32], &[0xab; 32], &autorizados).is_some()
    };
    assert!(presentar(&cliente, &[0xab; 32], &[1; 32]));
    assert!(!presentar(&otro, &[0xab; 32], &[1; 32]), "otra clave");
    assert!(!presentar(&ajeno, &[0xab; 32], &[1; 32]), "no autorizado");
    assert!(!presentar(&cliente, &[0xab; 32], &[2; 32]), "firma vieja");
    assert!(!presentar(&cliente, &[0; 32], &[1; 32]), "otro servidor");
}

#[test]
fn no_acepta_otro_relay_en_su_lugar() {
    let cliente = acceso(2);
    let permiso = autorizar(&[&cliente]);
    let relay = levantar(por(&servidor(&[]), acceso(1)), move || permiso.clone());
    let (_, direccion) = relay.split_once('@').unwrap();
    let cambiado = texto_de_relay(direccion, acceso(1).clave.public_key().as_ref());
    assert!(error_de(por(&cambiado, cliente).abrir(1)).contains("la clave no es la esperada"));
}

#[test]
fn al_quitar_la_autorizacion_se_corta() {
    let cliente = acceso(2);
    let permiso = autorizar(&[&cliente]);
    static QUITADA: AtomicUsize = AtomicUsize::new(0);
    let relay = levantar(por(&servidor(&[]), acceso(1)), move || {
        match QUITADA.load(Ordering::Relaxed) {
            0 => permiso.clone(),
            _ => Autorizados::default(),
        }
    });
    let cliente = por(&relay, cliente);
    let mut conexion = cliente.abrir(1).unwrap();
    QUITADA.store(1, Ordering::Relaxed);
    let fallo = conexion.enlace.esperar::<DelServidor>(REVISION * 3);
    assert!(fallo.unwrap_err().to_string().contains("autorizado"));
    assert!(error_de(cliente.abrir(1)).contains("no lo tiene autorizado"));
}

#[test]
fn direccion_concreta() {
    assert!(leer_direccion("10.20.0.5:8007\n").is_ok());
    for mala in ["0.0.0.0:8007", "10.20.0.5", "10.20.0.5:0", "equipo:8007"] {
        assert!(leer_direccion(mala).is_err(), "{mala}");
    }
}
