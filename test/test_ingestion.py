
import pytest

from backend.tmdb.ingestion import ingest_movies


@pytest.fixture
def pelicula_valida():
    return {
        "id": 550,
        "title": "Fight Club",
        "overview": "Una película de prueba",
        "vote_average": 8.4,
        "poster_path": "/poster.jpg",
        "release_date": "1999-10-15",
        "popularity": 50.5
    }


def test_ingest_movie_insertada(monkeypatch, pelicula_valida):
    # Simulamos la respuesta de TMDB.
    monkeypatch.setattr(
        "backend.tmdb.ingestion.get_movies",
        lambda page: {"results": [pelicula_valida]}
    )

    # Simulamos PostgreSQL.
    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def execute(self, query, params):
            self.params = params

        def fetchone(self):
            return (550,)

    class Conexion:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def cursor(self):
            return Cursor()

    monkeypatch.setattr(
        "backend.tmdb.ingestion.get_connection",
        lambda: Conexion()
    )

    resultado = ingest_movies(pages=1)

    assert resultado["recibidas"] == 1
    assert resultado["insertadas"] == 1
    assert resultado["duplicadas"] == 0
    assert resultado["rechazadas"] == 0


def test_ingest_movie_duplicada(monkeypatch, pelicula_valida):
    monkeypatch.setattr(
        "backend.tmdb.ingestion.get_movies",
        lambda page: {"results": [pelicula_valida]}
    )

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def execute(self, query, params):
            pass

        def fetchone(self):
            return None

    class Conexion:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def cursor(self):
            return Cursor()

    monkeypatch.setattr(
        "backend.tmdb.ingestion.get_connection",
        lambda: Conexion()
    )

    resultado = ingest_movies(pages=1)

    assert resultado["recibidas"] == 1
    assert resultado["insertadas"] == 0
    assert resultado["duplicadas"] == 1
    assert resultado["rechazadas"] == 0

@pytest.mark.parametrize(
    "caso",
    [
        "titulo_vacio",
        "id_no_numerico",
        "id_demasiado_grande",
        "popularidad_infinita",
        "registro_invalido"
    ])

def test_ingest_movie_rechazada(
    monkeypatch,
    pelicula_valida,
    caso):

    pelicula_invalida = pelicula_valida.copy()

    if caso == "titulo_vacio":
        pelicula_invalida["title"] = ""

    elif caso == "id_no_numerico":
        pelicula_invalida["id"] = "abc"

    elif caso == "id_demasiado_grande":
        pelicula_invalida["id"] = 2 ** 40

    elif caso == "popularidad_infinita":
        pelicula_invalida["popularity"] = float("inf")

    elif caso == "registro_invalido":
        pelicula_invalida = None

    monkeypatch.setattr(
        "backend.tmdb.ingestion.get_movies",
        lambda page: {"results": [pelicula_invalida]}
    )

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def execute(self, query, params):
            pytest.fail("No debería intentarse insertar una película inválida")

        def fetchone(self):
            return None

    class Conexion:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def cursor(self):
            return Cursor()

    monkeypatch.setattr(
        "backend.tmdb.ingestion.get_connection",
        lambda: Conexion()
    )

    resultado = ingest_movies(pages=1)

    assert resultado["recibidas"] == 1
    assert resultado["insertadas"] == 0
    assert resultado["duplicadas"] == 0
    assert resultado["rechazadas"] == 1