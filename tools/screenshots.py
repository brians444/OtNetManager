"""Capturas del README contra la base demo (backend/seed_demo.py).

Requisitos: backend demo en :8006 y frontend en :3000 (ver docs/README de
desarrollo), y Playwright en el venv del backend:
  backend\\venv\\Scripts\\pip install playwright

Uso (desde la raiz del repo):
  backend\\venv\\Scripts\\python tools\\screenshots.py [--theme light|dark]

Usa el Microsoft Edge instalado (channel="msedge"): no descarga navegadores.
"""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

FRONT = "http://localhost:3000"
OUT_DIR = Path(__file__).resolve().parent.parent / ".screenshots"
VIEWPORT = {"width": 1440, "height": 900}

# Indicador de Next.js en modo dev: no va en las capturas
HIDE_DEV_UI = "nextjs-portal, [data-nextjs-dev-tools-button] { display: none !important; }"


def pick_subnet(page) -> None:
  """IPAM arranca vacio: elegir una subred para mostrar el mapa de IPs."""
  page.get_by_text("Seleccione una subred").first.click()
  page.get_by_role("option", name="PN-Control").first.click()
  page.wait_for_load_state("networkidle")
  page.wait_for_timeout(1000)


# (archivo, ruta, texto visible antes de capturar, accion previa opcional)
PAGES = [
  ("dashboard", "/dashboard", "PLC"),
  ("devices", "/devices", "PLC-PN-01"),
  ("subnets", "/subnets", "PN-Control"),
  ("ipam", "/ipam", None, pick_subnet),
  ("monitoring", "/monitoring", "RTU-YE-201"),
  ("alerts", "/alerts", "RTU-YE-201"),
  ("locations", "/locations-sectors", "Planta Norte"),
  ("switches-vlans", "/switches-vlans", "SW-PN-CORE"),
  ("asset-types", "/asset-types", "Variador"),
]


def main() -> None:
  parser = argparse.ArgumentParser()
  parser.add_argument("--theme", choices=("light", "dark"), default="light")
  parser.add_argument("--user", default="admin")
  parser.add_argument("--password", default="Demo1234!")
  parser.add_argument(
    "--api", default=None,
    help="URL de un backend demo distinto del que usa el frontend (p. ej. "
         "http://127.0.0.1:8016), para no cambiar el backend real que esta corriendo",
  )
  args = parser.parse_args()
  OUT_DIR.mkdir(exist_ok=True)

  with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")
    page = browser.new_page(viewport=VIEWPORT, device_scale_factor=1)
    page.add_init_script(f"try{{localStorage.setItem('theme','{args.theme}')}}catch(e){{}}")
    if args.api:
      # runtime-config.js no puede pisar este valor (no es writable)
      page.add_init_script(
        "Object.defineProperty(window, '__RUNTIME_CONFIG__', "
        f"{{ value: {{ apiUrl: '{args.api}' }}, writable: false }});"
      )

    page.goto(f"{FRONT}/login")
    page.wait_for_load_state("networkidle")
    page.add_style_tag(content=HIDE_DEV_UI)
    page.get_by_text("Backend disponible").first.wait_for(timeout=15000)
    page.screenshot(path=OUT_DIR / "login.png")
    page.fill("input[name=username], #username", args.user)
    page.fill("input[type=password]", args.password)
    page.keyboard.press("Enter")
    page.wait_for_url(lambda url: "/login" not in url, timeout=15000)

    for name, path, marker, *action in PAGES:
      page.goto(f"{FRONT}{path}")
      page.wait_for_load_state("networkidle")
      page.add_style_tag(content=HIDE_DEV_UI)
      if marker:
        page.get_by_text(marker).first.wait_for(timeout=15000)
      if action:
        action[0](page)
      page.wait_for_timeout(800)  # animaciones de graficos
      page.screenshot(path=OUT_DIR / f"{name}.png")
      print(f"  {name}.png")
    browser.close()
  print(f"Capturas en {OUT_DIR}")


if __name__ == "__main__":
  main()
