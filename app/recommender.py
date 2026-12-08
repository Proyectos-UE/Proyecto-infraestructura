"""Recomendador basado en contenido (TF-IDF + similitud del coseno).

Cada película se representa con su título, sinopsis y géneros (los géneros se
repiten para darles más peso). El perfil del usuario es la media de los
vectores de sus películas favoritas; se recomiendan las películas del catálogo
más parecidas a ese perfil, excluyendo las favoritas.

Los vectores se calculan en cada petición: con el tamaño de catálogo del
proyecto es instantáneo (ver 'Limitaciones' en el README).
"""
import unicodedata
from typing import Any, Optional

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

GENRE_WEIGHT = 3


def _slug(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return normalized.lower().strip().replace(" ", "_")


def _document(movie: dict[str, Any]) -> str:
    genre_tokens = " ".join(f"genero_{_slug(g)}" for g in movie["genres"])
    return f"{movie['title']} {movie['overview']} " + (genre_tokens + " ") * GENRE_WEIGHT


def recommend(
    movies: list[dict[str, Any]],
    favorite_ids: list[int],
    min_rating: float = 0.0,
    genres: Optional[list[str]] = None,
    limit: int = 10,
) -> list[tuple[dict[str, Any], float]]:
    """Devuelve [(película, puntuación)] ordenadas de mayor a menor similitud."""
    if not movies or not favorite_ids:
        return []
    index = {m["id"]: i for i, m in enumerate(movies)}
    favorites = set(favorite_ids)
    favorite_rows = [index[i] for i in favorite_ids if i in index]
    if not favorite_rows:
        return []

    matrix = TfidfVectorizer(sublinear_tf=True, strip_accents="unicode").fit_transform(
        [_document(m) for m in movies]
    )
    profile = np.asarray(matrix[favorite_rows].mean(axis=0))
    similarities = cosine_similarity(profile, matrix)[0]

    wanted = {_slug(g) for g in (genres or [])}
    result: list[tuple[dict[str, Any], float]] = []
    for i in np.argsort(-similarities, kind="stable"):
        score = float(similarities[i])
        if score <= 0:
            break  # ordenadas: el resto no tiene ninguna similitud
        movie = movies[i]
        if movie["id"] in favorites or movie["vote_average"] < min_rating:
            continue
        if wanted and not wanted & {_slug(g) for g in movie["genres"]}:
            continue
        result.append((movie, round(score, 4)))
        if len(result) >= limit:
            break
    return result
