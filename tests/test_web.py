"""Pruebas de la interfaz web (/web): páginas, sesión por cookie y favoritas desde el navegador."""
import re

import pytest
from fastapi.testclient import TestClient

from app import database
from app.ingestion.service import run_ingestion
from app.main import app
from tests.fakes import MockTMDBClient


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def catalog(db):
    run_ingestion(db, MockTMDBClient(), pages=3)


def register(client, username="ana_web"):
    response = client.post("/web/login", data=dict(action="register", username=username))
    assert response.status_code == 201
    api_key = re.search(r"<code>(mk_[^<]+)</code>", response.text).group(1)
    return api_key


def first_movie_id(db):
    return database.search_movies(db, None, None, None, 1, 1)[1][0]["id"]


def test_raiz_redirige_a_la_web(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307 and response.headers["location"] == "/web"


def test_home_muestra_el_catalogo(client, catalog):
    response = client.get("/web")
    assert response.status_code == 200
    assert "movie-card" in response.text and "Mostrando" in response.text


def test_home_con_catalogo_vacio(client):
    assert "El catálogo está vacío" in client.get("/web").text


def test_busqueda_valida_la_longitud(client, catalog):
    assert client.get("/web/search", params=dict(title="a")).status_code == 422
    assert client.get("/web/search", params=dict(title="zzzz-no-existe")).status_code == 200


def test_web_no_aparece_en_openapi(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert not any(path.startswith("/web") for path in paths) and "/" not in paths


def test_paginas_privadas_redirigen_a_login(client):
    for path in ("/web/favorites", "/web/recommendations"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/web/login"
    response = client.post("/web/favorites/1", follow_redirects=False)
    assert response.headers["location"] == "/web/login"


def test_registro_muestra_la_clave_una_vez_y_deja_cookie_httponly(client):
    response = client.post("/web/login", data=dict(action="register", username="ana_web"))
    assert response.status_code == 201
    cookie = response.headers["set-cookie"].lower()
    assert "mr_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie


def test_registro_con_nombre_invalido_o_repetido(client):
    assert client.post("/web/login", data=dict(action="register", username="a!")).status_code == 422
    register(client)
    client.cookies.clear()
    assert client.post("/web/login", data=dict(action="register", username="ana_web")).status_code == 409


def test_login_con_clave_correcta_e_incorrecta(client):
    api_key = register(client)
    client.cookies.clear()
    assert client.post("/web/login", data=dict(action="login", api_key="mk_falsa")).status_code == 401
    response = client.post("/web/login", data=dict(action="login", api_key=api_key), follow_redirects=False)
    assert response.status_code == 303 and "mr_session" in response.headers["set-cookie"]


def test_flujo_favoritas_y_recomendaciones(client, catalog, db):
    register(client)
    movie_id = first_movie_id(db)

    assert "Añade al menos una película" in client.get("/web/recommendations").text

    response = client.post(f"/web/favorites/{movie_id}", headers=dict(referer="http://testserver/web"),
                           follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/web?msg=fav_added"
    # repetir no da error en la web (la API devolvería 409)
    assert client.post(f"/web/favorites/{movie_id}", follow_redirects=False).status_code == 303

    page = client.get("/web/favorites").text
    assert "Quitar de favoritas" in page and "1 película" in page
    assert "Similitud" in client.get("/web/recommendations").text

    client.post(f"/web/favorites/{movie_id}/delete")
    assert "Todavía no tienes favoritas" in client.get("/web/favorites").text


def test_redireccion_solo_a_paginas_propias(client, catalog, db):
    register(client)
    response = client.post(f"/web/favorites/{first_movie_id(db)}",
                           headers=dict(referer="https://malicioso.example/web"), follow_redirects=False)
    assert response.headers["location"] == "/web?msg=fav_added"


def test_logout_borra_la_cookie(client):
    register(client)
    response = client.post("/web/logout", follow_redirects=False)
    assert response.status_code == 303 and 'mr_session=""' in response.headers["set-cookie"]