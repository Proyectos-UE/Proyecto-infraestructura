"""Pruebas del recomendador (TF-IDF + coseno)."""
from app import database
from app.ingestion.service import run_ingestion
from app.recommender import recommend
from tests.fakes import MockTMDBClient


def load_catalog(db):
    run_ingestion(db, MockTMDBClient(), pages=3)
    return database.all_movies(db)


def by_title(movies, title):
    return next(m for m in movies if m["title"] == title)


def test_recomienda_peliculas_del_mismo_estilo(db):
    movies = load_catalog(db)
    fav = by_title(movies, "Horizonte de Cristal")           # ciencia ficción
    ranked = recommend(movies, [fav["id"]], limit=5)
    assert ranked, "debe haber recomendaciones"
    assert fav["id"] not in [m["id"] for m, _ in ranked]     # nunca recomienda la favorita
    assert sum("Ciencia ficción" in m["genres"] for m, _ in ranked[:3]) >= 2
    scores = [s for _, s in ranked]
    assert scores == sorted(scores, reverse=True) and all(0 < s <= 1 for s in scores)


def test_sin_favoritas_no_recomienda(db):
    assert recommend(load_catalog(db), []) == []


def test_filtro_nota_minima(db):
    movies = load_catalog(db)
    fav = by_title(movies, "La Casa del Faro")
    ranked = recommend(movies, [fav["id"]], min_rating=8.0, limit=20)
    assert all(m["vote_average"] >= 8.0 for m, _ in ranked)


def test_filtro_generos_preferidos(db):
    movies = load_catalog(db)
    fav = by_title(movies, "Horizonte de Cristal")
    ranked = recommend(movies, [fav["id"]], genres=["Romance"], limit=20)
    assert all("Romance" in m["genres"] for m, _ in ranked)


def test_respeta_el_limite(db):
    movies = load_catalog(db)
    assert len(recommend(movies, [movies[0]["id"]], limit=3)) <= 3
