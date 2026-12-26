"""Publica cada test fallido como anotacion del PR, con el final de su error.
Se ven sin iniciar sesion, a diferencia de los logs. Uso: anotar_fallas.py reporte.xml"""
import sys
import xml.etree.ElementTree as ET

LIMITE = 3500  # GitHub corta los mensajes cerca de los 4 KB


def escapar(texto: str) -> str:
  return texto.replace("%", "%25").replace("\r", "").replace("\n", "%0A")


# GitHub muestra hasta 10 errores por paso
fallas = [
  (caso, falla) for caso in ET.parse(sys.argv[1]).iter("testcase")
  for falla in caso if falla.tag in ("failure", "error")
]
for caso, falla in fallas[:10]:
  nombre = f"{caso.get('classname')}.{caso.get('name')}"
  print(f"::error title=Test fallido::{escapar(nombre + chr(10) + (falla.text or '')[-LIMITE:])}")
