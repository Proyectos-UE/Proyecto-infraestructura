"""Pruebas de la API: ingesta de administrador, validaciones, favoritos y códigos HTTP documentados.

PostgreSQL y TMDB se simulan: ninguna prueba toca la base de datos compartida.
"""
import psycopg
import pytest

ADMIN = {"X-API-Key": "test-admin-key"}
SUMMARY = {"recibidas": 20, "insertadas": 18, "duplicadas": 1, "rechazadas": 1}


# ------------------------------------------------------------ POST /admin/ingest
def test_ingest_requires_admin_key(client, monkeypatch):
    called = []
    monkeypatch.setattr("backend.routes.ingest_movies", lambda pages: called.append(pages))

    assert client.post("/admin/ingest").status_code == 401
    assert client.post("/admin/ingest", headers={"X-API-Key": "incorrecta"}).status_code == 401
    assert called == []  # sin permiso no se llega a ejecutar la ingesta


def test_ingest_ok_devuelve_resumen(client, monkeypatch):
    calls = []

    def fake_ingest(pages):
        calls.append(pages)
        return SUMMARY

    monkeypatch.setattr("backend.routes.ingest_movies", fake_ingest)

    response = client.post("/admin/ingest?pages=3", headers=ADMIN)

    assert response.status_code == 200
    assert response.json() == SUMMARY
    assert calls == [3]


def test_ingest_pages_por_defecto_es_1(client, monkeypatch):
    calls = []
    monkeypatch.setattr("backend.routes.ingest_movies", lambda pages: calls.append(pages) or SUMMARY)

    assert client.post("/admin/ingest", headers=ADMIN).status_code == 200
    assert calls == [1]


@pytest.mark.parametrize("pages", ["0", "11", "-1", "abc", "1.5"])
def test_ingest_pages_fuera_de_rango_422(client, monkeypatch, pages):
    monkeypatch.setattr("backend.routes.ingest_movies", lambda pages: SUMMARY)

    response = client.post(f"/admin/ingest?pages={pages}", headers=ADMIN)

    assert response.status_code == 422


def test_ingest_tmdb_falla_502(client, monkeypatch):
    # get_movies() devuelve None si TMDB falla; la ingesta lo propaga como TypeError.
    def fake_ingest(pages):
        raise TypeError("'NoneType' object is not subscriptable")

    monkeypatch.setattr("backend.routes.ingest_movies", fake_ingest)

    response = client.post("/admin/ingest", headers=ADMIN)

    assert response.status_code == 502
    assert "NoneType" not in response.text  # no se filtra información interna


@pytest.mark.parametrize("error", [psycopg.OperationalError("password=secreto"), RuntimeError("DATABASE_URL")])
def test_ingest_postgres_falla_503(client, monkeypatch, error):
    def fake_ingest(pages):
        raise error

    monkeypatch.setattr("backend.routes.ingest_movies", fake_ingest)

    response = client.post("/admin/ingest", headers=ADMIN)

    assert response.status_code == 503
    assert "secreto" not in response.text and "DATABASE_URL" not in response.text


# ------------------------------------------------------------------ GET /movies
def test_movies_base_de_datos_vacia(client, monkeypatch):
    monkeypatch.setattr("backend.routes.get_stored_movies", lambda limit, offset: [])

    response = client.get("/movies")

    assert response.status_code == 200
    assert response.json() == []


def test_movies_postgres_caido_503(client, monkeypatch):
    def fake(limit, offset):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr("backend.routes.get_stored_movies", fake)

    assert client.get("/movies").status_code == 503


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "limit=abc"])
def test_movies_parametros_invalidos_422(client, monkeypatch, query):
    monkeypatch.setattr("backend.routes.get_stored_movies", lambda limit, offset: [])

    assert client.get(f"/movies?{query}").status_code == 422


def test_movies_acepta_fecha_y_pelicula_sin_sinopsis(client, monkeypatch):
    # PostgreSQL puede devolver fecha (date), sinopsis nula o puntuación nula.
    import datetime

    monkeypatch.setattr(
        "backend.routes.get_stored_movies",
        lambda limit, offset: [
            {"id": 2, "title": "Sin datos", "overview": None, "vote_average": None,
             "poster_path": None, "release_date": datetime.date(1999, 10, 15), "popularity": 3.0}
        ],
    )

    response = client.get("/movies?limit=5&offset=10")

    assert response.status_code == 200
    assert response.json()[0]["release_date"] == "1999-10-15"


# ---------------------------------------------------------------- GET /movies/search
@pytest.mark.parametrize("title", ["", "   ", "x" * 51])
def test_search_titulo_invalido_422(client, title):
    assert client.get("/movies/search", params={"title": title}).status_code == 422


def test_search_tmdb_caido_503(client, monkeypatch):
    monkeypatch.setattr("backend.routes.search_movies", lambda title: None)

    assert client.get("/movies/search", params={"title": "matrix"}).status_code == 503


# -------------------------------------------------------------------------- /login
def post_login(client, **data):
    return client.post("/login", data=data, follow_redirects=False)


@pytest.mark.parametrize(
    "data",
    [
        {"email": "", "password": "12345678", "action": "login"},
        {"email": "a@example.com", "password": "", "action": "login"},
        {"email": "no-es-un-correo", "password": "12345678", "action": "login"},
        {"email": "a@example.com", "password": "12345678", "action": "borrar"},
        {"email": "a@example.com", "password": "12345678"},
        {"email": "a@example.com", "password": "corta", "action": "register"},
        {"email": "a@example.com", "password": "x" * 129, "action": "register"},
    ],
)
def test_login_datos_invalidos_400(client, monkeypatch, data):
    monkeypatch.setattr("backend.routes.register_user", lambda e, p: pytest.fail("no debe registrar"))
    monkeypatch.setattr("backend.routes.authenticate_user", lambda e, p: pytest.fail("no debe autenticar"))

    assert post_login(client, **data).status_code == 400


def test_login_credenciales_incorrectas_401(client, monkeypatch):
    monkeypatch.setattr("backend.routes.authenticate_user", lambda e, p: None)

    response = post_login(client, email="a@example.com", password="12345678", action="login")

    assert response.status_code == 401
    assert client.get("/users/me/favorites", follow_redirects=False).status_code == 303  # sin sesión


def test_registro_ok_201_y_duplicado_409(client, monkeypatch):
    monkeypatch.setattr("backend.routes.register_user", lambda e, p: True)
    ok = post_login(client, email="A@Example.com", password="12345678", action="register")
    assert ok.status_code == 201

    monkeypatch.setattr("backend.routes.register_user", lambda e, p: False)
    dup = post_login(client, email="a@example.com", password="12345678", action="register")
    assert dup.status_code == 409


def test_login_normaliza_el_correo(client, monkeypatch):
    seen = []
    monkeypatch.setattr("backend.routes.authenticate_user", lambda e, p: seen.append(e) or 7)

    assert post_login(client, email="  A@Example.COM ", password="12345678", action="login").status_code == 303
    assert seen == ["a@example.com"]


def test_login_postgres_caido_503(client, monkeypatch):
    def fake(e, p):
        raise psycopg.OperationalError("down")

    monkeypatch.setattr("backend.routes.authenticate_user", fake)

    response = post_login(client, email="a@example.com", password="12345678", action="login")

    assert response.status_code == 503


def test_boton_de_login_tiene_la_etiqueta_correcta(client):
    html = client.get("/login").text

    assert "Sign Up" not in html
    assert "Log in" in html


# ---------------------------------------------------------------------- favoritos
def test_favoritos_web_sin_sesion_redirige_al_login(client):
    response = client.get("/users/me/favorites", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_favoritos_web_con_sesion_lista_las_del_usuario(client, login, monkeypatch):
    login(5)
    seen = []
    monkeypatch.setattr(
        "backend.routes.get_favorites",
        lambda user_id: seen.append(user_id) or [
            {"id": 1, "title": "Fight Club", "overview": "", "vote_average": 8.4,
             "poster_path": None, "release_date": None, "popularity": 1.0}
        ],
    )

    response = client.get("/users/me/favorites")

    assert response.status_code == 200
    assert "Fight Club" in response.text
    assert seen == [5]


def test_favorito_duplicado_409_e_inexistente_404(client, login, monkeypatch):
    login(1)

    monkeypatch.setattr("backend.routes.add_favorite", lambda u, m: False)
    assert client.post("/users/me/favorites/1").status_code == 409

    monkeypatch.setattr("backend.routes.add_favorite", lambda u, m: None)
    assert client.post("/users/me/favorites/999999").status_code == 404

    monkeypatch.setattr("backend.routes.delete_favorite", lambda u, m: False)
    assert client.delete("/users/me/favorites/1").status_code == 404


@pytest.mark.parametrize("movie_id", ["0", "-5", "abc", "1.5"])
def test_favorito_id_invalido_422(client, login, movie_id):
    login(1)

    assert client.post(f"/users/me/favorites/{movie_id}").status_code == 422
    assert client.delete(f"/users/me/favorites/{movie_id}").status_code == 422


def test_favoritos_postgres_caido_503(client, login, monkeypatch):
    login(1)

    def fake(u, m):
        raise psycopg.OperationalError("down")

    monkeypatch.setattr("backend.routes.add_favorite", fake)

    assert client.post("/users/me/favorites/1").status_code == 503


def test_aislamiento_entre_usuarios(client, monkeypatch):
    """Cada usuario solo opera sobre sus favoritos: el user_id sale de la sesión, nunca de la URL."""
    from fastapi.testclient import TestClient

    from backend.main import app

    store = {}  # user_id -> set(movie_id)

    def fake_add(user_id, movie_id):
        movies = store.setdefault(user_id, set())
        if movie_id in movies:
            return False
        movies.add(movie_id)
        return True

    def fake_delete(user_id, movie_id):
        movies = store.setdefault(user_id, set())
        if movie_id in movies:
            movies.remove(movie_id)
            return True
        return False

    monkeypatch.setattr("backend.routes.add_favorite", fake_add)
    monkeypatch.setattr("backend.routes.delete_favorite", fake_delete)
    monkeypatch.setattr("backend.routes.authenticate_user", lambda email, password: {"ana": 1, "bea": 2}[email.split("@")[0]])

    def session_for(name):
        c = TestClient(app)
        r = c.post("/login", data={"email": f"{name}@example.com", "password": "12345678", "action": "login"},
                   follow_redirects=False)
        assert r.status_code == 303
        return c

    ana, bea = session_for("ana"), session_for("bea")

    assert ana.post("/users/me/favorites/10").status_code == 201
    # Bea no tiene la película 10: no puede borrar la de Ana
    assert bea.delete("/users/me/favorites/10").status_code == 404
    assert store == {1: {10}, 2: set()}
    # Ana sí puede borrarla
    assert ana.delete("/users/me/favorites/10").status_code == 204
