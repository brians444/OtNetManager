//! Código de alta que muestra la web: tenant, secreto de un solo uso y el
//! comienzo de la huella del servidor, en base32.

use crate::tls::Huella;

const LARGO_SECRETO: usize = 10;
const LARGO_HUELLA: usize = 16;
const LARGO: usize = 4 + LARGO_SECRETO + LARGO_HUELLA;

#[derive(Debug, PartialEq)]
pub struct Codigo {
    pub tenant_id: u32,
    pub secreto: [u8; LARGO_SECRETO],
    pub huella: Huella,
}

/// Acepta minúsculas, espacios y guiones en cualquier lugar.
pub fn leer(texto: &str) -> Result<Codigo, String> {
    let mut bytes = Vec::with_capacity(LARGO);
    let (mut acumulado, mut bits) = (0u32, 0);
    for c in texto.chars().filter(|c| !c.is_whitespace() && *c != '-') {
        let valor = match c.to_ascii_uppercase() {
            c @ 'A'..='Z' => c as u32 - 'A' as u32,
            c @ '2'..='7' => c as u32 - '2' as u32 + 26,
            _ => return Err(format!("El código tiene un carácter inválido: '{c}'")),
        };
        acumulado = (acumulado << 5 | valor) & 0xfff;
        bits += 5;
        if bits >= 8 {
            bits -= 8;
            bytes.push((acumulado >> bits) as u8);
        }
    }
    if bytes.len() != LARGO || bits != 0 {
        return Err("El código está incompleto: son 12 grupos de 4 caracteres".into());
    }
    let (tenant, resto) = bytes.split_at(4);
    let (secreto, huella) = resto.split_at(LARGO_SECRETO);
    Ok(Codigo {
        tenant_id: u32::from_be_bytes(tenant.try_into().expect("son 4 bytes")),
        secreto: secreto.try_into().expect("largo ya validado"),
        huella: Huella::parcial(huella),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Generado con base64.b32encode de Python, como el servidor:
    /// tenant 7, secreto 0..9 y huella 0xf0..0xff.
    const CODIGO: &str = "AAAA-ABYA-AEBA-GBAF-AYDQ-QCPQ-6HZP-H5HV-6337-R6P2-7P6P-37X7";

    #[test]
    fn codigo_del_servidor() {
        let codigo = leer(&CODIGO.to_lowercase().replacen('-', " ", 3)).unwrap();
        assert_eq!(codigo.tenant_id, 7);
        assert_eq!(codigo.secreto, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
        let huella: Vec<u8> = (0xf0..=0xff).collect();
        assert_eq!(codigo.huella, Huella::parcial(&huella));
    }

    #[test]
    fn codigos_invalidos() {
        for malo in ["", "AAAA", &CODIGO[5..], &CODIGO.replace('A', "1")] {
            assert!(leer(malo).is_err(), "{malo}");
        }
    }
}
