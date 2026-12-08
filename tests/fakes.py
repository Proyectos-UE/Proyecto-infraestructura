"""Dobles de prueba para la API externa (sin red)."""
import requests

from mock_tmdb import data


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None, json_error=False):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("no es JSON")
        return self._payload


class ScriptedSession:
    """Devuelve (o lanza) las respuestas indicadas, en orden, y guarda las peticiones."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "params": params, "timeout": timeout})
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class MockTMDBClient:
    """Cliente que sirve los datos del TMDB simulado sin pasar por HTTP."""
    source = "mock-sin-red"

    def get_genres(self):
        return {g["id"]: g["name"] for g in data.genres()["genres"]}

    def get_popular_page(self, page):
        return data.popular_page(page)


class FailingClient(MockTMDBClient):
    """Sirve la página 1 y falla en la 2 (API caída a mitad de ingesta)."""

    def get_popular_page(self, page):
        from app.ingestion.client import ExternalAPIError
        if page >= 2:
            raise ExternalAPIError("API externa no disponible tras 4 intentos (HTTP 503)")
        return super().get_popular_page(page)


TIMEOUT = requests.Timeout("timeout simulado")
