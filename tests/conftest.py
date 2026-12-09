"""Configuración común de los tests: entorno aislado (BD temporal y secretos de prueba)."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ADMIN_KEY = "clave-admin-solo-para-tests-0123456789"


@pytest.fixture(autouse=True)
def test_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", ADMIN_KEY)
    monkeypatch.setenv("TMDB_API_TOKEN", "token-de-prueba")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TMDB_MIN_INTERVAL", "0")          # los tests no esperan entre peticiones
    for name in ("RATE_LIMIT_GENERAL", "RATE_LIMIT_USER_CREATION", "RATE_LIMIT_INGEST"):
        monkeypatch.delenv(name, raising=False)           # valores por defecto salvo que el test los fije
    from app import database
    from app.ratelimit import limiter
    limiter.reset()                                       # el contador de peticiones no se arrastra entre tests
    database.init_db()
    yield


@pytest.fixture
def db():
    from app import database
    conn = database.connect()
    yield conn
    conn.close()
