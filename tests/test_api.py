"""Pruebas de la API: casos correctos, inválidos y de acceso no autorizado.

Requieren FastAPI + httpx (ver requirements-dev.txt).
"""
import pytest
from fastapi.testclient import TestClient

from app import database
from app.ingestion.service import run_ingestion
from app.main import app
from app.routers.admin import get_tmdb_client
from tests.conftest import ADMIN_KEY
from tests.fakes import MockTMDBClient

ADMIN = {"Authorization": f"Bearer {ADMIN_KEY}"}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client():
    app.dependency_overrides[get_tmdb_client] = lambda: MockTMDBClient()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def catalog(db):
    run_ingestion(db, MockTMDBClient(), pages=3)


def new_user(client, username="ana_cine"):
    response = client.post("/users", json={"username": username})
    assert response.status_code == 201
    body = response.json()
    return body["id"], bearer(body["api_key"])


def assert_error(response, status, code):
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


# ----------------------------------------------------------- sistema y OpenAPI
def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200 and response.json()["status"] == "ok"


def test_openapi_documenta_seguridad_y_endpoints(client):
    spec = client.get("/openapi.json").json()
    assert "HTTPBearer" in spec["components"]["securitySchemes"]
    for path in ("/movies", "/movies/{movie_id}", "/users", "/users/{user_id}/favorites",
                 "/users/{user_id}/recommendations", "/admin/ingest"):
        assert path in spec["paths"]


def test_openapi_documenta_los_errores_de_cada_operacion(client):
    paths = client.get("/openapi.json").json()["paths"]

    def codes(method, path):
        return set(paths[path][method]["responses"])

    # endpoints públicos: NO documentan 401/403
    assert {"201", "409", "422"} <= codes("post", "/users")
    for method, path in [("post", "/users"), ("get", "/movies"), ("get", "/movies/{movie_id}"),
                         ("get", "/genres"), ("get", "/health")]:
        assert not {"401", "403"} & codes(method, path), (method, path)
    # cada operación documenta los errores que de verdad puede devolver
    assert {"404", "422"} <= codes("get", "/movies/{movie_id}")
    assert {"401", "403", "404", "409", "422"} <= codes("post", "/users/{user_id}/favorites")
    assert {"401", "403", "404", "422"} <= codes("delete", "/users/{user_id}/favorites/{movie_id}")
    assert {"401", "403", "409"} <= codes("get", "/users/{user_id}/recommendations")
    assert {"401", "403", "422", "502", "503"} <= codes("post", "/admin/ingest")
    assert "503" in codes("get", "/health")
    # el límite general de peticiones puede dar 429 en cualquier operación
    for path, operations in paths.items():
        for method, operation in operations.items():
            assert "429" in operation["responses"], (method, path)


def test_ruta_inexistente_usa_formato_de_error(client):
    assert_error(client.get("/no-existe"), 404, "not_found")


# ----------------------------------------------------------------- catálogo
def test_listar_y_filtrar_peliculas(client, catalog):
    body = client.get("/movies", params={"page_size": 5}).json()
    assert body["total"] == 36 and len(body["results"]) == 5
    popularity = [m["popularity"] for m in body["results"]]
    assert popularity == sorted(popularity, reverse=True)
    terror = client.get("/movies", params={"genre": "terror"}).json()
    assert terror["total"] > 0 and all("Terror" in m["genres"] for m in terror["results"])
    assert client.get("/movies", params={"q": "faro"}).json()["total"] >= 1


def test_detalle_de_pelicula(client, catalog):
    assert client.get("/movies/101").status_code == 200
    assert_error(client.get("/movies/99999"), 404, "not_found")


@pytest.mark.parametrize("params", [
    {"page": 0}, {"page_size": 500}, {"min_rating": 11}, {"q": "a"}, {"page": "abc"},
])
def test_parametros_de_busqueda_invalidos(client, params):
    assert_error(client.get("/movies", params=params), 422, "validation_error")


def test_id_de_pelicula_invalido(client):
    assert_error(client.get("/movies/0"), 422, "validation_error")
    assert_error(client.get("/movies/abc"), 422, "validation_error")


def test_busqueda_con_caracteres_especiales_no_rompe(client, catalog):
    # los comodines LIKE y las comillas se tratan como texto literal
    for q in ["%%", "__", "' OR 1=1 --"]:
        response = client.get("/movies", params={"q": q})
        assert response.status_code == 200 and response.json()["total"] == 0


# ----------------------------------------------------------------- usuarios
def test_crear_usuario_devuelve_api_key_y_no_se_guarda_en_claro(client, db):
    response = client.post("/users", json={"username": "ana_cine"})
    assert response.status_code == 201
    api_key = response.json()["api_key"]
    stored = db.execute("SELECT api_key_hash FROM users").fetchone()[0]
    assert api_key not in stored and len(stored) == 64


def test_usuario_duplicado(client):
    new_user(client)
    assert_error(client.post("/users", json={"username": "ana_cine"}), 409, "conflict")


@pytest.mark.parametrize("body", [
    {}, {"username": "ab"}, {"username": "con espacios"}, {"username": "x" * 31},
    {"username": "ana", "extra": 1}, {"username": 123}, "no-json",
])
def test_usuario_invalido(client, body):
    response = client.post("/users", json=body)
    assert_error(response, 422, "validation_error")


# ------------------------------------------------ autenticación y autorización
@pytest.mark.parametrize("method,path", [
    ("get", "/users/1/favorites"), ("post", "/users/1/favorites"), ("delete", "/users/1/favorites/101"),
    ("get", "/users/1/preferences"), ("put", "/users/1/preferences"),
    ("get", "/users/1/recommendations"), ("post", "/admin/ingest"), ("get", "/admin/ingest/runs"),
])
def test_sin_token_devuelve_401(client, method, path):
    response = getattr(client, method)(path)
    assert_error(response, 401, "not_authenticated")
    assert response.headers["www-authenticate"] == "Bearer"


def test_token_invalido_devuelve_401(client):
    assert_error(client.get("/users/1/favorites", headers=bearer("token-falso")), 401, "not_authenticated")


def test_un_usuario_no_accede_a_los_datos_de_otro(client, catalog):
    _, headers_ana = new_user(client, "ana_cine")
    id_luis, _ = new_user(client, "luis_cine")
    assert_error(client.get(f"/users/{id_luis}/favorites", headers=headers_ana), 403, "forbidden")
    assert_error(client.post(f"/users/{id_luis}/favorites", json={"movie_id": 101}, headers=headers_ana), 403, "forbidden")
    assert_error(client.get(f"/users/{id_luis}/recommendations", headers=headers_ana), 403, "forbidden")


def test_la_clave_de_admin_no_da_acceso_a_datos_de_usuario(client):
    user_id, _ = new_user(client)
    assert_error(client.get(f"/users/{user_id}/favorites", headers=ADMIN), 403, "forbidden")


def test_un_usuario_normal_no_puede_ingestar(client):
    _, headers = new_user(client)
    assert_error(client.post("/admin/ingest", headers=headers), 403, "forbidden")
    assert_error(client.get("/admin/ingest/runs", headers=headers), 403, "forbidden")


# ------------------------------------------------------------------ favoritas
def test_flujo_de_favoritas(client, catalog):
    user_id, headers = new_user(client)
    base = f"/users/{user_id}/favorites"
    assert client.get(base, headers=headers).json() == []
    added = client.post(base, json={"movie_id": 101}, headers=headers)
    assert added.status_code == 201 and added.json()["id"] == 101
    assert_error(client.post(base, json={"movie_id": 101}, headers=headers), 409, "conflict")
    assert [m["id"] for m in client.get(base, headers=headers).json()] == [101]
    assert client.delete(f"{base}/101", headers=headers).status_code == 204
    assert_error(client.delete(f"{base}/101", headers=headers), 404, "not_found")


def test_favorita_inexistente_o_cuerpo_invalido(client, catalog):
    user_id, headers = new_user(client)
    base = f"/users/{user_id}/favorites"
    assert_error(client.post(base, json={"movie_id": 99999}, headers=headers), 404, "not_found")
    for body in ({"movie_id": 0}, {"movie_id": "x"}, {}, {"movie_id": 1, "otro": 2}):
        assert_error(client.post(base, json=body, headers=headers), 422, "validation_error")


# ---------------------------------------------------------------- preferencias
def test_preferencias_correctas_e_invalidas(client):
    user_id, headers = new_user(client)
    url = f"/users/{user_id}/preferences"
    assert client.get(url, headers=headers).json() == {"genres": [], "min_rating": 0.0}
    ok = client.put(url, json={"genres": ["Terror", "Misterio"], "min_rating": 6.5}, headers=headers)
    assert ok.status_code == 200 and ok.json() == {"genres": ["Misterio", "Terror"], "min_rating": 6.5}
    for body in ({"min_rating": 11}, {"min_rating": -1}, {"genres": ["x"]}, {"genres": ["g" * 41]},
                 {"genres": ["Terror"] * 11}, {"genres": "Terror"}):
        assert_error(client.put(url, json=body, headers=headers), 422, "validation_error")


# -------------------------------------------------------------- recomendaciones
def test_recomendaciones(client, catalog):
    user_id, headers = new_user(client)
    url = f"/users/{user_id}/recommendations"
    assert_error(client.get(url, headers=headers), 409, "no_favorites")
    client.post(f"/users/{user_id}/favorites", json={"movie_id": 101}, headers=headers)
    response = client.get(url, params={"limit": 5}, headers=headers)
    assert response.status_code == 200
    items = response.json()
    assert 0 < len(items) <= 5
    assert all(item["movie"]["id"] != 101 and 0 < item["score"] <= 1 for item in items)
    assert_error(client.get(url, params={"limit": 0}, headers=headers), 422, "validation_error")


def test_recomendaciones_con_catalogo_vacio(client):
    user_id, headers = new_user(client)
    # sin catálogo no se puede ni marcar favorita (404), así que se fuerza la situación en BD
    conn = database.connect()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("INSERT INTO favorites (user_id, movie_id, added_at) VALUES (?, 1, 'x')", (user_id,))
    conn.commit()
    conn.close()
    assert_error(client.get(f"/users/{user_id}/recommendations", headers=headers), 409, "empty_catalog")


# ----------------------------------------------------------------------- ingesta
def test_ingesta_via_api(client):
    response = client.post("/admin/ingest", json={"pages": 3}, headers=ADMIN)
    assert response.status_code == 200
    report = response.json()
    assert report["inserted"] == 36 and report["rejected"] == 8 and report["status"] == "partial"
    runs = client.get("/admin/ingest/runs", headers=ADMIN).json()
    assert len(runs) == 1 and runs[0]["id"] == report["run_id"]
    assert client.get("/health").json()["movies"] == 36


@pytest.mark.parametrize("body", [{"pages": 0}, {"pages": 6}, {"pages": "tres"}, {"otro": 1}])
def test_ingesta_con_parametros_invalidos(client, body):
    assert_error(client.post("/admin/ingest", json=body, headers=ADMIN), 422, "validation_error")


def test_ingesta_sin_cuerpo_usa_valores_por_defecto(client):
    assert client.post("/admin/ingest", headers=ADMIN).status_code == 200


def test_fallo_de_la_api_externa_devuelve_502(client):
    from tests.fakes import FailingClient
    app.dependency_overrides[get_tmdb_client] = lambda: FailingClient()
    response = client.post("/admin/ingest", json={"pages": 3}, headers=ADMIN)
    assert_error(response, 502, "external_api_error")
    assert "token-de-prueba" not in response.text  # el secreto nunca viaja en el error


def test_ingesta_con_id_no_numerico_no_da_500(client):
    """Corrección 1: la API externa envía "id": "abc" -> se rechaza y la respuesta sigue siendo 200."""
    response = client.post("/admin/ingest", json={"pages": 1}, headers=ADMIN)
    assert response.status_code == 200
    rejected = {str(item["id"]): item["reasons"] for item in response.json()["rejected_records"]}
    assert "abc" in rejected and rejected["abc"][0].startswith("R2")
    assert client.get("/admin/ingest/runs", headers=ADMIN).status_code == 200


def test_ingesta_con_ids_de_todo_tipo_no_da_500(client):
    from tests.test_ingestion import WeirdIdsClient
    app.dependency_overrides[get_tmdb_client] = lambda: WeirdIdsClient()
    response = client.post("/admin/ingest", json={"pages": 1}, headers=ADMIN)
    assert response.status_code == 200
    body = response.json()
    assert body["inserted"] == 0 and body["rejected"] == len(WeirdIdsClient.WEIRD) + 4
    assert client.get("/admin/ingest/runs", headers=ADMIN).status_code == 200


# ------------------------------------------------------- límite de peticiones (429)
def test_creacion_de_usuarios_esta_limitada(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_USER_CREATION", "3")
    for i in range(3):
        assert client.post("/users", json={"username": f"usuario_{i}"}).status_code == 201
    response = client.post("/users", json={"username": "usuario_extra"})
    assert_error(response, 429, "rate_limit_exceeded")
    assert int(response.headers["retry-after"]) >= 1


def test_los_intentos_invalidos_tambien_cuentan_en_la_creacion_de_usuarios(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_USER_CREATION", "2")
    for _ in range(2):
        assert_error(client.post("/users", json={"username": "a"}), 422, "validation_error")
    assert_error(client.post("/users", json={"username": "usuario_ok"}), 429, "rate_limit_exceeded")


def test_limite_general_por_ip(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_GENERAL", "5")
    assert all(client.get("/health").status_code == 200 for _ in range(5))
    assert_error(client.get("/health"), 429, "rate_limit_exceeded")


def test_ingesta_limitada(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_INGEST", "2")
    for _ in range(2):
        assert client.post("/admin/ingest", json={"pages": 1}, headers=ADMIN).status_code == 200
    assert_error(client.post("/admin/ingest", json={"pages": 1}, headers=ADMIN), 429, "rate_limit_exceeded")


def test_peticiones_sin_autenticar_no_gastan_el_cupo_de_ingesta(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_INGEST", "1")
    for _ in range(3):
        assert_error(client.post("/admin/ingest"), 401, "not_authenticated")
    assert client.post("/admin/ingest", json={"pages": 1}, headers=ADMIN).status_code == 200


def test_limite_desactivado_con_cero(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_USER_CREATION", "0")
    for i in range(8):   # el valor por defecto (5) ya habría bloqueado
        assert client.post("/users", json={"username": f"usuario_{i}"}).status_code == 201
