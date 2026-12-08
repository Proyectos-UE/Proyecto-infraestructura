"""Prueba de CONTRATO contra la API REAL de TMDB (opcional).

No se ejecuta por defecto: necesita un token real y red. Para lanzarla:

    PowerShell:  $env:TMDB_REAL_TOKEN="<tu API Read Access Token>"; pytest -m real_tmdb -v
    Bash:        TMDB_REAL_TOKEN=<tu token> pytest -m real_tmdb -v

Comprueba que la respuesta real de TMDB cumple lo que espera nuestra ingesta
(formato de campos, reglas de validación) y que la ingesta completa funciona con datos reales.
"""
import os

import pytest

from app import database
from app.ingestion.client import ExternalAPIError, TMDBClient
from app.ingestion.service import run_ingestion
from app.ingestion.validation import validate_movie

REAL_TOKEN = os.getenv("TMDB_REAL_TOKEN", "")
REAL_URL = "https://api.themoviedb.org/3"

pytestmark = [
    pytest.mark.real_tmdb,
    pytest.mark.skipif(not REAL_TOKEN, reason="define TMDB_REAL_TOKEN para probar contra TMDB real"),
]


@pytest.fixture
def real_client():
    return TMDBClient(REAL_URL, REAL_TOKEN, language="es-ES", min_interval=0.3)


def test_generos_reales(real_client):
    genres = real_client.get_genres()
    assert len(genres) >= 10 and 28 in genres and all(isinstance(name, str) for name in genres.values())


def test_contrato_de_peliculas_populares(real_client):
    page = real_client.get_popular_page(1)
    assert isinstance(page["results"], list) and len(page["results"]) > 0
    assert isinstance(page["total_pages"], int) and page["total_pages"] >= 1
    genres = real_client.get_genres()
    valid = sum(validate_movie(raw, genres)[0] is not None for raw in page["results"])
    # algunas películas reales pueden tener sinopsis vacía (R4); la inmensa mayoría debe ser válida
    assert valid / len(page["results"]) >= 0.8


def test_ingesta_completa_con_datos_reales(real_client, db):
    report = run_ingestion(db, real_client, pages=1)
    assert report["status"] in ("ok", "partial")
    assert report["received"] > 0 and report["inserted"] > 0
    assert database.count_movies(db) == report["inserted"]


def test_token_invalido_se_rechaza():
    client = TMDBClient(REAL_URL, "token-invalido", max_retries=0)
    with pytest.raises(ExternalAPIError, match="credenciales"):
        client.get_genres()
