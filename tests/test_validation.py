"""Pruebas de las reglas de validación de la ingesta (R1-R9)."""
import pytest

from app.ingestion.validation import validate_movie

GENRES = {18: "Drama", 35: "Comedia"}


def valid_record(**overrides):
    record = {
        "id": 1, "title": "  Una   película ", "overview": "Una sinopsis suficientemente larga para ser válida.",
        "genre_ids": [18, 35, 999], "release_date": "2020-02-29",
        "vote_average": 7.5, "vote_count": 100, "popularity": 12.5,
    }
    record.update(overrides)
    return record


def test_registro_valido_se_normaliza():
    movie, errors = validate_movie(valid_record(), GENRES)
    assert errors == []
    assert movie["title"] == "Una película"          # espacios colapsados
    assert movie["genres"] == ["Comedia", "Drama"]    # id 999 desconocido descartado, orden estable
    assert movie["release_date"] == "2020-02-29"


def test_fecha_vacia_es_valida():
    movie, errors = validate_movie(valid_record(release_date=""), GENRES)
    assert errors == [] and movie["release_date"] is None


@pytest.mark.parametrize("overrides,rule", [
    ({"id": 0}, "R2"), ({"id": -4}, "R2"), ({"id": "7"}, "R2"), ({"id": True}, "R2"),
    ({"id": "abc"}, "R2"), ({"id": None}, "R2"), ({"id": [1]}, "R2"), ({"id": {"a": 1}}, "R2"),
    ({"id": 10**30}, "R2"), ({"id": 1.5}, "R2"),
    ({"title": "   "}, "R3"), ({"title": None}, "R3"), ({"title": "x" * 301}, "R3"),
    ({"overview": "corta"}, "R4"), ({"overview": None}, "R4"),
    ({"release_date": "2020-13-45"}, "R5"), ({"release_date": "20/02/2020"}, "R5"), ({"release_date": 2020}, "R5"),
    ({"vote_average": 15}, "R6"), ({"vote_average": -1}, "R6"), ({"vote_average": "8"}, "R6"),
    ({"vote_average": float("nan")}, "R6"),
    ({"vote_count": -1}, "R7"), ({"vote_count": 1.5}, "R7"),
    ({"popularity": -0.1}, "R8"), ({"popularity": None}, "R8"),
    ({"popularity": float("inf")}, "R8"), ({"vote_count": 10**30}, "R7"),
    ({"genre_ids": "drama"}, "R9"), ({"genre_ids": [18, "x"]}, "R9"), ({"genre_ids": None}, "R9"),
])
def test_registros_invalidos_se_rechazan(overrides, rule):
    movie, errors = validate_movie(valid_record(**overrides), GENRES)
    assert movie is None
    assert any(e.startswith(rule) for e in errors)


def test_registro_que_no_es_objeto():
    movie, errors = validate_movie(["no", "soy", "un", "dict"], GENRES)
    assert movie is None and errors[0].startswith("R1")


def test_se_acumulan_varios_errores():
    movie, errors = validate_movie(valid_record(id=0, vote_average=99), GENRES)
    assert movie is None and len(errors) == 2
