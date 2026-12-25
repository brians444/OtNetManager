"""IP real del cliente detras de un proxy inverso (server.trusted_proxies)."""
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.core.config import ServerSettings
from app.main import add_proxy_headers

FORWARDED = {"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"}


def make_client(trusted_proxies: list[str]) -> TestClient:
  app = FastAPI()

  @app.get("/ip")
  def ip(request: Request) -> dict:
    return {"ip": request.client.host, "scheme": request.url.scheme}

  add_proxy_headers(app, trusted_proxies)
  return TestClient(app)


def test_without_trusted_proxies_ignores_forwarded_headers():
  data = make_client([]).get("/ip", headers=FORWARDED).json()
  assert data["ip"] == "testclient"
  assert data["scheme"] == "http"


def test_trusted_proxy_uses_forwarded_ip_and_scheme():
  data = make_client(["testclient"]).get("/ip", headers=FORWARDED).json()
  assert data == {"ip": "203.0.113.7", "scheme": "https"}


def test_untrusted_proxy_cannot_spoof_ip():
  data = make_client(["10.0.0.5"]).get("/ip", headers=FORWARDED).json()
  assert data["ip"] == "testclient"


def test_trusted_proxies_defaults_to_empty():
  settings = ServerSettings(host="0.0.0.0", port=8006, cors_origins=[])
  assert settings.trusted_proxies == []
