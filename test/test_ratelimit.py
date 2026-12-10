"""Límite de peticiones (429 + Retry-After) y comprobación de origen (CSRF)."""
from backend.ratelimit import RateLimiter

ADMIN = {"X-API-Key": "test-admin-key"}


# ----------------------------------------------------------- el limitador en sí
def test_limitador_permite_hasta_el_limite_y_luego_bloquea():
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])

    assert [limiter.check("ip", 3, 60) for _ in range(3)] == [None, None, None]
    assert limiter.check("ip", 3, 60) == 60


def test_limitador_se_libera_al_pasar_la_ventana_y_separa_claves():
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    for _ in range(2):
        limiter.check("a", 2, 10)

    assert limiter.check("a", 2, 10) is not None
    assert limiter.check("b", 2, 10) is None  # otra IP no se ve afectada
    now[0] = 11
    assert limiter.check("a", 2, 10) is None


# ------------------------------------------------------------- límite en la API
def test_limite_general_devuelve_429_con_retry_after(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_GENERAL", "3")

    codes = [client.get("/health").status_code for _ in range(4)]

    assert codes == [200, 200, 200, 429]
    blocked = client.get("/health")
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert "detail" in blocked.json()


def test_limite_de_login_es_mas_estricto(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_AUTH", "2")
    monkeypatch.setattr("backend.routes.authenticate_user", lambda e, p: None)
    data = {"email": "a@example.com", "password": "12345678", "action": "login"}

    codes = [client.post("/login", data=data).status_code for _ in range(3)]

    assert codes == [401, 401, 429]
    assert client.get("/health").status_code == 200  # el resto de la API sigue funcionando
    assert client.get("/login").status_code == 200   # y abrir el formulario no cuenta


def test_limite_de_ingesta(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_INGEST", "2")
    monkeypatch.setattr(
        "backend.routes.ingest_movies",
        lambda pages: {"recibidas": 0, "insertadas": 0, "duplicadas": 0, "rechazadas": 0},
    )

    codes = [client.post("/admin/ingest", headers=ADMIN).status_code for _ in range(3)]

    assert codes == [200, 200, 429]


def test_peticiones_sin_permiso_no_consumen_la_cuota_de_ingesta(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_INGEST", "1")
    monkeypatch.setattr(
        "backend.routes.ingest_movies",
        lambda pages: {"recibidas": 0, "insertadas": 0, "duplicadas": 0, "rechazadas": 0},
    )

    for _ in range(3):
        assert client.post("/admin/ingest").status_code == 401

    assert client.post("/admin/ingest", headers=ADMIN).status_code == 200


def test_limite_cero_desactiva_el_limite(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_GENERAL", "0")

    assert all(client.get("/health").status_code == 200 for _ in range(150))


# ---------------------------------------------------------------- CSRF / origen
def test_post_favorito_desde_otro_origen_403(client, login, monkeypatch):
    login(1)
    monkeypatch.setattr("backend.routes.add_favorite", lambda u, m: True)

    response = client.post("/users/me/favorites/1", headers={"Origin": "https://sitio-malicioso.example"})

    assert response.status_code == 403


def test_delete_favorito_desde_otro_origen_403(client, login, monkeypatch):
    login(1)
    monkeypatch.setattr("backend.routes.delete_favorite", lambda u, m: True)

    response = client.delete("/users/me/favorites/1", headers={"Origin": "https://sitio-malicioso.example"})

    assert response.status_code == 403


def test_favorito_desde_el_mismo_origen_es_valido(client, login, monkeypatch):
    login(1)
    monkeypatch.setattr("backend.routes.add_favorite", lambda u, m: True)

    response = client.post("/users/me/favorites/1", headers={"Origin": "http://testserver"})

    assert response.status_code == 201


def test_login_desde_otro_origen_403(client):
    response = client.post(
        "/login",
        data={"email": "a@example.com", "password": "12345678", "action": "login"},
        headers={"Origin": "https://sitio-malicioso.example"},
    )

    assert response.status_code == 403


def test_cookie_de_sesion_httponly_y_samesite(client, monkeypatch):
    monkeypatch.setattr("backend.routes.authenticate_user", lambda e, p: 1)

    response = client.post(
        "/login",
        data={"email": "a@example.com", "password": "12345678", "action": "login"},
        follow_redirects=False,
    )
    cookie = response.headers["set-cookie"].lower()

    assert "httponly" in cookie
    assert "samesite=lax" in cookie
