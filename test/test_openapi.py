"""Swagger (/docs) y /openapi.json: rutas, seguridad y códigos HTTP documentados."""


def get_spec(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    return response.json()


def test_docs_disponibles(client):
    assert client.get("/docs").status_code == 200


def test_rutas_documentadas(client):
    paths = get_spec(client)["paths"]

    assert set(paths) >= {
        "/health", "/admin/status", "/admin/ingest", "/movies", "/movies/search",
        "/login", "/users/me/favorites","/movies/stored", "/users/me/favorites/{movie_id}",
    }
    assert "post" in paths["/admin/ingest"]
    assert set(paths["/users/me/favorites/{movie_id}"]) == {"post", "delete"}


def test_ingesta_documenta_clave_parametro_y_errores(client):
    operation = get_spec(client)["paths"]["/admin/ingest"]["post"]

    pages = next(p for p in operation["parameters"] if p["name"] == "pages")
    assert pages["schema"]["minimum"] == 1
    assert pages["schema"]["maximum"] == 10
    assert operation["security"]  # exige X-API-Key
    assert {"200", "401", "422", "429", "502", "503"} <= set(operation["responses"])


def test_favoritos_documentan_sus_codigos(client):
    ops = get_spec(client)["paths"]["/users/me/favorites/{movie_id}"]

    assert {"201", "401", "403", "404", "409", "422", "503"} <= set(ops["post"]["responses"])
    assert {"204", "401", "403", "404", "422", "503"} <= set(ops["delete"]["responses"])


def test_stored_movies_documenta_el_modelo_y_el_503(client):
    operation = get_spec(client)["paths"]["/movies/stored"]["get"]

    assert {"200", "422", "429", "503"} <= set(
        operation["responses"]
    )

    schema = operation["responses"]["200"]["content"][
        "application/json"
    ]["schema"]

    assert schema["items"]["$ref"].endswith("/StoredMovie")


def test_movies_documenta_el_modelo_y_el_503(client):
    operation = get_spec(client)["paths"]["/movies"]["get"]

    assert {"200", "429", "503"} <= set(
        operation["responses"]
    )

    schema = operation["responses"]["200"]["content"][
        "application/json"
    ]["schema"]

    assert schema["items"]["$ref"].endswith("/Movie")

def test_admin_status_documenta_401_y_429(client):
    assert {"200", "401", "429"} <= set(get_spec(client)["paths"]["/admin/status"]["get"]["responses"])


def test_la_web_no_enlaza_a_la_watchlist_inexistente(client, login, monkeypatch):
    movie = {"id": 1, "title": "Fight Club", "overview": "", "vote_average": 8.4,
             "poster_path": None, "release_date": "1999-10-15", "popularity": 1.0}
    monkeypatch.setattr("backend.routes.get_movies", lambda: {"results": [movie]})
    monkeypatch.setattr("backend.routes.get_favorites", lambda user_id: [movie])
    login(1)

    home = client.get("/").text
    favorites = client.get("/users/me/favorites").text

    assert "/users/me/watchlist" not in home
    assert "/users/me/watchlist" not in favorites
    assert "/users/me/watchlist" not in get_spec(client)["paths"]
    # y las páginas sí tienen los controles de favoritos
    assert 'data-movie-id="1"' in home
    assert "remove-btn" in favorites
