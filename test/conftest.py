import pytest
from fastapi.testclient import TestClient

from backend.ratelimit import limiter


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    """Cada prueba empieza con los contadores de peticiones a cero."""
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def client(monkeypatch):
    # Credenciales ficticias para las pruebas, sin usar secretos reales.
    monkeypatch.setenv("SESSION_SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    monkeypatch.setenv("TMDB_API_TOKEN", "test-tmdb-token")

    from backend.main import app

    with TestClient(app) as client:
        yield client


@pytest.fixture
def login(client, monkeypatch):
    """Devuelve una función que inicia sesión como el usuario indicado (autenticación simulada)."""

    def _login(user_id):
        monkeypatch.setattr(
            "backend.routes.authenticate_user", lambda email, password: user_id
        )
        response = client.post(
            "/login",
            data={"email": "a@example.com", "password": "test1234", "action": "login"},
            follow_redirects=False,
        )
        assert response.status_code == 303

    return _login
