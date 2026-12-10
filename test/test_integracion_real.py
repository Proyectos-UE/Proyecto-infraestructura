"""Prueba HTTP real: FastAPI -> TMDB -> PostgreSQL -> FastAPI.

Copiar a test/test_integracion_real.py. Solo se ejecuta si se configura
TEST_DATABASE_URL (base PostgreSQL exclusiva de pruebas, con TLS) y TMDB_REAL_TOKEN.
No borra tablas ni registros. No usar la base compartida del proyecto.
"""
import contextlib
import os
import socket
import threading
import time
from pathlib import Path

import psycopg
import pytest
import requests
import uvicorn
from dotenv import dotenv_values


@contextlib.contextmanager
def serve(app):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started and time.monotonic() < deadline:
                time.sleep(0.05)
            if not server.started:
                pytest.fail("No arrancó el servidor HTTP de pruebas")
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def test_ingesta_real_http(client, monkeypatch):
    test_url = os.getenv("TEST_DATABASE_URL")
    token = os.getenv("TMDB_REAL_TOKEN")
    if not test_url or not token:
        pytest.skip("Configura TEST_DATABASE_URL y TMDB_REAL_TOKEN para la prueba real")

    root = Path(__file__).resolve().parents[1]
    shared_urls = {os.getenv("DATABASE_URL"), dotenv_values(root / ".env").get("DATABASE_URL")}
    if test_url in shared_urls:
        pytest.fail("TEST_DATABASE_URL debe apuntar a una base independiente de pruebas")

    # La URL debe corresponder a una base de pruebas exclusiva, aunque las cadenas sean distintas.
    monkeypatch.setenv("DATABASE_URL", test_url)
    from backend.tmdb import api
    monkeypatch.setattr(api, "TMDB_API_TOKEN", token)
    monkeypatch.setattr(api, "TMDB_BASE_URL", "https://api.themoviedb.org/3")

    with psycopg.connect(test_url, connect_timeout=10, sslmode="require") as conn:
        conn.execute((root / "backend/db/schema.sql").read_text(encoding="utf-8"))
        before = conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]

    with serve(client.app) as url:
        response = requests.post(f"{url}/admin/ingest", params={"pages": 1},
                                 headers={"X-API-Key": "test-admin-key"}, timeout=180)
        assert response.status_code == 200
        report = response.json()
        assert report["recibidas"] > 0
        assert report["insertadas"] + report["duplicadas"] > 0
        assert report["recibidas"] == (report["insertadas"] + report["duplicadas"] + report["rechazadas"])

        with psycopg.connect(test_url, connect_timeout=10, sslmode="require") as conn:
            after = conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
            assert after == before + report["insertadas"]
            ids = {row[0] for row in conn.execute("SELECT id FROM movies")}

        stored = requests.get(f"{url}/movies/stored", params={"limit": 20}, timeout=20)
        assert stored.status_code == 200
        assert stored.json()
        assert all(movie["id"] in ids for movie in stored.json())
