"""Pruebas del cliente de la API externa: reintentos, errores y no filtrar el token."""
import pytest
import requests

from app.ingestion.client import ExternalAPIError, TMDBClient
from tests.fakes import FakeResponse, ScriptedSession


def make_client(script, **kwargs):
    session = ScriptedSession(script)
    sleeps = []
    client = TMDBClient("http://api.test/3", "token-secreto", session=session, sleep=sleeps.append, **kwargs)
    return client, session, sleeps


def test_respuesta_correcta_envia_token_y_timeout():
    client, session, _ = make_client([FakeResponse(200, {"genres": [{"id": 18, "name": "Drama"}]})])
    assert client.get_genres() == {18: "Drama"}
    call = session.calls[0]
    assert call["headers"]["Authorization"] == "Bearer token-secreto"
    assert call["timeout"] == client.timeout
    assert call["url"] == "http://api.test/3/genre/movie/list"


def test_reintenta_ante_503_y_se_recupera():
    client, session, sleeps = make_client([FakeResponse(503), FakeResponse(200, {"genres": []})])
    assert client.get_genres() == {}
    assert len(session.calls) == 2 and len(sleeps) == 1


def test_reintenta_ante_timeout_y_agota_intentos():
    client, session, sleeps = make_client([requests.Timeout()] * 3, max_retries=2)
    with pytest.raises(ExternalAPIError, match="no disponible tras 3 intentos"):
        client.get_genres()
    assert len(session.calls) == 3 and len(sleeps) == 2


def test_respeta_retry_after_en_429():
    client, _, sleeps = make_client([FakeResponse(429, headers={"Retry-After": "7"}), FakeResponse(200, {"genres": []})])
    client.get_genres()
    assert sleeps == [7.0]


def test_401_no_se_reintenta_y_no_filtra_el_token():
    client, session, _ = make_client([FakeResponse(401)])
    with pytest.raises(ExternalAPIError) as exc:
        client.get_genres()
    assert len(session.calls) == 1
    assert "token-secreto" not in str(exc.value)
    assert "TMDB_API_TOKEN" in str(exc.value)


def test_json_invalido():
    client, _, _ = make_client([FakeResponse(200, json_error=True)])
    with pytest.raises(ExternalAPIError, match="no es JSON"):
        client.get_genres()


def test_formato_inesperado():
    client, _, _ = make_client([FakeResponse(200, [1, 2, 3])])
    with pytest.raises(ExternalAPIError, match="formato inesperado"):
        client.get_genres()


def test_respeta_el_intervalo_minimo_entre_peticiones():
    session = ScriptedSession([FakeResponse(200, {"genres": []}), FakeResponse(200, {"genres": []})])
    sleeps = []
    client = TMDBClient("http://api.test/3", "t", session=session, sleep=sleeps.append,
                        min_interval=0.5, clock=lambda: 100.0)   # el reloj no avanza: la 2ª petición debe esperar
    client.get_genres()
    assert sleeps == []                                  # la primera no espera
    client.get_genres()
    assert sleeps == [0.5]


def test_sin_intervalo_minimo_no_espera():
    session = ScriptedSession([FakeResponse(200, {"genres": []})] * 2)
    sleeps = []
    client = TMDBClient("http://api.test/3", "t", session=session, sleep=sleeps.append, clock=lambda: 1.0)
    client.get_genres(); client.get_genres()
    assert sleeps == []
