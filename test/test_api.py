def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

def test_movies(client, monkeypatch):
    monkeypatch.setattr(
        "backend.routes.get_movies",
        lambda: {
            "results": [
                {
                    "id": 1,
                    "title": "Test Movie",
                    "overview": "Test description",
                    "vote_average": 8.5,
                    "poster_path": None,
                }
            ]
        },
    )

    response = client.get("/movies")

    assert response.status_code == 200
    assert isinstance(response.json(), list)
    assert response.json()[0]["title"] == "Test Movie"

def test_stored_movies(client, monkeypatch):
    # /movies lee las películas guardadas en PostgreSQL (simulado aquí).
    calls = []

    def fake_stored_movies(limit, offset):
        calls.append((limit, offset))
        return [
            {
                "id": 1,
                "title": "Test Movie",
                "overview": "Test description",
                "vote_average": 8.5,
                "poster_path": None,
                "release_date": None,
                "popularity": 12.5,
            }
        ]

    monkeypatch.setattr("backend.routes.get_stored_movies", fake_stored_movies)

    response = client.get("/movies/stored")

    assert response.status_code == 200
    assert isinstance(response.json(), list)
    assert response.json()[0]["title"] == "Test Movie"
    assert calls == [(20, 0)]


def test_endpoint_not_found(client):
    response = client.get("/movies/random")

    assert response.status_code == 404


def test_admin_without_credentials(client):
    response = client.get("/admin/status")

    assert response.status_code == 401


def test_search_without_title(client):
    response = client.get("/movies/search")

    assert response.status_code == 422

def test_movies_tmdb_unavailable(client, monkeypatch):
    monkeypatch.setattr(
        "backend.routes.get_movies",
        lambda: None
    )

    response = client.get("/movies")

    assert response.status_code == 503
def test_movie_service_unavailable(client, monkeypatch):
    monkeypatch.setattr(
        "backend.routes.get_movies",
        lambda: None
    )
    response = client.get("/movies")
    assert response.status_code == 503

def test_home_service_unavailable(client, monkeypatch):
    monkeypatch.setattr(
        "backend.routes.get_movies",
        lambda: None
    )

    response = client.get("/")

    assert response.status_code == 503

def test_add_favorite_unauthorized(client):
    response = client.post("/users/me/favorites/1")

    assert response.status_code == 401


def test_delete_favorite_unauthorized(client):
    response = client.delete("/users/me/favorites/1")

    assert response.status_code == 401


def test_add_favorite(client, monkeypatch):
    # Simula la autenticación y la escritura en PostgreSQL.
    monkeypatch.setattr(
        "backend.routes.authenticate_user", lambda email, password: 1
    )

    calls = []

    def fake_add_favorite(user_id, movie_id):
        calls.append((user_id, movie_id))
        return True

    monkeypatch.setattr("backend.routes.add_favorite", fake_add_favorite)

    login = client.post(
        "/login",
        data={
            "email": "test@example.com",
            "password": "test1234",
            "action": "login",
        },
        follow_redirects=False,
    )
    assert login.status_code == 303

    response = client.post("/users/me/favorites/1")

    assert response.status_code == 201
    assert calls == [(1, 1)]


def test_delete_favorite(client, monkeypatch):
    # Simula la autenticación y la eliminación en PostgreSQL.
    monkeypatch.setattr(
        "backend.routes.authenticate_user", lambda email, password: 1
    )

    calls = []

    def fake_delete_favorite(user_id, movie_id):
        calls.append((user_id, movie_id))
        return True

    monkeypatch.setattr("backend.routes.delete_favorite", fake_delete_favorite)

    login = client.post(
        "/login",
        data={
            "email": "test@example.com",
            "password": "test1234",
            "action": "login",
        },
        follow_redirects=False,
    )
    assert login.status_code == 303

    response = client.delete("/users/me/favorites/1")

    assert response.status_code == 204
    assert response.content == b""
    assert calls == [(1, 1)]

def test_movies_rechaza_registros_invalidos(
    client,
    monkeypatch
):

    monkeypatch.setattr(
        "backend.routes.get_movies",
        lambda: {
            "results": [
                {
                    "id": 1,
                    "title": "Valid Movie",
                    "overview": "Description",
                    "vote_average": 8.5,
                    "poster_path": None
                },
                {
                    "id": "abc",
                    "title": "Invalid Movie"
                }
            ]
        }
    )

    response = client.get("/movies")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == 1
