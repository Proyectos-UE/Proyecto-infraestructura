"""Pruebas de INTEGRACIÓN de extremo a extremo, sin dobles de prueba ni dependency_overrides.

Se levantan DOS servidores reales (uvicorn, en hilos, en puertos libres):
    - la API externa simulada (mock_tmdb)
    - nuestra API (app)
y se hacen peticiones HTTP reales:

    requests ──HTTP──> nuestra API ──HTTP (cliente requests)──> API externa simulada
                            │
                            └──> validación ──> base de datos SQLite

Así se comprueba la comunicación HTTP completa, desde la petición hasta el almacenamiento.
"""
import contextlib
import socket
import threading
import time
from types import SimpleNamespace

import pytest
import requests
import uvicorn

from app import database
from app.main import app
from mock_tmdb.server import app as mock_app
from tests.conftest import ADMIN_KEY

ADMIN = {"Authorization": f"Bearer {ADMIN_KEY}"}
TIMEOUT = 30


@contextlib.contextmanager
def serve(asgi_app):
    """Arranca una app ASGI con uvicorn en un hilo y devuelve su URL base."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(asgi_app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("el servidor de pruebas no arrancó")
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


@pytest.fixture
def stack(monkeypatch):
    monkeypatch.setenv("MOCK_TMDB_TOKEN", "token-integracion")
    monkeypatch.setenv("TMDB_API_TOKEN", "token-integracion")
    monkeypatch.setenv("TMDB_MAX_RETRIES", "1")
    app.dependency_overrides.clear()                      # nada sustituido: se usa el cliente real
    with serve(mock_app) as mock_url, serve(app) as api_url:
        monkeypatch.setenv("TMDB_BASE_URL", f"{mock_url}/3")
        yield SimpleNamespace(api=api_url, mock=mock_url, monkeypatch=monkeypatch)


def post(url, **kwargs):
    return requests.post(url, timeout=TIMEOUT, **kwargs)


def get(url, **kwargs):
    return requests.get(url, timeout=TIMEOUT, **kwargs)


def test_ingesta_de_extremo_a_extremo(stack):
    # 1) petición HTTP real a nuestra API -> descarga HTTP real de la API externa -> validación -> BD
    response = post(f"{stack.api}/admin/ingest", json={"pages": 3}, headers=ADMIN)
    assert response.status_code == 200
    report = response.json()
    assert report["source"].startswith(stack.mock)       # de verdad habló con el servidor externo
    assert (report["received"], report["inserted"], report["rejected"]) == (44, 36, 8)
    assert report["status"] == "partial"
    rejected_ids = [item["id"] for item in report["rejected_records"]]
    assert "abc" in rejected_ids                           # el id no numérico no provoca un 500

    # 2) los datos están realmente en la base de datos
    conn = database.connect()
    try:
        assert database.count_movies(conn) == 36
        assert database.get_movie(conn, 101)["genres"]
        assert database.list_runs(conn)[0]["status"] == "partial"
    finally:
        conn.close()

    # 3) y se sirven por la API
    assert get(f"{stack.api}/health").json()["movies"] == 36
    assert get(f"{stack.api}/movies", params={"page_size": 50}).json()["total"] == 36
    assert get(f"{stack.api}/movies/101").status_code == 200

    # 4) repetir la ingesta no duplica nada
    again = post(f"{stack.api}/admin/ingest", json={"pages": 3}, headers=ADMIN).json()
    assert (again["inserted"], again["updated"]) == (0, 36)
    runs = get(f"{stack.api}/admin/ingest/runs", headers=ADMIN).json()
    assert len(runs) == 2


def test_flujo_de_usuario_completo_por_http(stack):
    post(f"{stack.api}/admin/ingest", json={"pages": 3}, headers=ADMIN)
    created = post(f"{stack.api}/users", json={"username": "ana_cine"}).json()
    headers = {"Authorization": f"Bearer {created['api_key']}"}
    base = f"{stack.api}/users/{created['id']}"
    assert post(f"{base}/favorites", json={"movie_id": 101}, headers=headers).status_code == 201
    recommendations = get(f"{base}/recommendations", params={"limit": 5}, headers=headers)
    assert recommendations.status_code == 200 and 0 < len(recommendations.json()) <= 5
    assert get(f"{base}/favorites").status_code == 401     # sin token, por HTTP real
    assert post(f"{stack.api}/admin/ingest", headers=headers).status_code == 403


def test_la_api_externa_rechaza_nuestras_credenciales(stack):
    stack.monkeypatch.setenv("TMDB_API_TOKEN", "tok-erroneo-xyz")
    response = post(f"{stack.api}/admin/ingest", json={"pages": 1}, headers=ADMIN)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "external_api_error"
    assert "tok-erroneo-xyz" not in response.text and "token-integracion" not in response.text
    runs = get(f"{stack.api}/admin/ingest/runs", headers=ADMIN).json()
    assert runs[0]["status"] == "failed"                   # el fallo queda auditado
    assert get(f"{stack.api}/health").json()["movies"] == 0


def test_la_api_externa_no_responde(stack):
    with socket.socket() as sock:                          # puerto libre en el que no escucha nadie
        sock.bind(("127.0.0.1", 0))
        closed_port = sock.getsockname()[1]
    stack.monkeypatch.setenv("TMDB_BASE_URL", f"http://127.0.0.1:{closed_port}/3")
    stack.monkeypatch.setenv("TMDB_MAX_RETRIES", "0")
    response = post(f"{stack.api}/admin/ingest", json={"pages": 1}, headers=ADMIN)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "external_api_error"


def test_ingesta_sin_token_configurado_devuelve_503(stack):
    stack.monkeypatch.setenv("TMDB_API_TOKEN", "")
    response = post(f"{stack.api}/admin/ingest", json={"pages": 1}, headers=ADMIN)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ingestion_not_configured"
