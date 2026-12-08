"""Reglas de validación de la ingesta.

Cada registro que llega de la API externa se valida ANTES de tocar la base de
datos. Un registro inválido se rechaza (con el motivo) pero no detiene la
ingesta: el resto del lote se procesa con normalidad.

Reglas (documentadas también en el README):
  R1  el registro debe ser un objeto JSON
  R2  id: entero entre 1 y 2^63-1 (cualquier otra cosa, p. ej. "abc", se rechaza)
  R3  title: texto no vacío, máx. 300 caracteres
  R4  overview: texto de al menos 20 caracteres (el recomendador se basa en la sinopsis)
  R5  release_date: vacía o fecha real con formato AAAA-MM-DD
  R6  vote_average: número entre 0 y 10
  R7  vote_count: entero entre 0 y 2^63-1
  R8  popularity: número finito >= 0
  R9  genre_ids: lista de enteros (los ids desconocidos se descartan)
  R10 un mismo id no puede aparecer dos veces en la misma ingesta (lo comprueba el servicio)
"""
import math
import re
from datetime import date
from typing import Any, Optional

MAX_INT = 2**63 - 1  # límite de INTEGER en SQLite
MIN_OVERVIEW_LENGTH = 20
MAX_TITLE_LENGTH = 300
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    # finito: descarta NaN e infinito (no se pueden serializar a JSON)
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_movie(raw: Any, genre_map: dict[int, str]) -> tuple[Optional[dict[str, Any]], list[str]]:
    """Devuelve (película_limpia, []) si es válida o (None, [motivos]) si no."""
    if not isinstance(raw, dict):
        return None, ["R1: el registro no es un objeto JSON"]

    errors: list[str] = []

    movie_id = raw.get("id")
    if not _is_int(movie_id) or not 0 < movie_id <= MAX_INT:
        errors.append("R2: id debe ser un entero positivo")

    title = raw.get("title")
    if not isinstance(title, str) or not _clean_text(title):
        errors.append("R3: title vacío o ausente")
        title = ""
    else:
        title = _clean_text(title)
        if len(title) > MAX_TITLE_LENGTH:
            errors.append(f"R3: title supera {MAX_TITLE_LENGTH} caracteres")

    overview = raw.get("overview")
    if not isinstance(overview, str) or len(_clean_text(overview)) < MIN_OVERVIEW_LENGTH:
        errors.append(f"R4: overview ausente o con menos de {MIN_OVERVIEW_LENGTH} caracteres")
        overview = ""
    else:
        overview = _clean_text(overview)

    release_date = raw.get("release_date")
    if release_date in (None, ""):
        release_date = None
    elif not isinstance(release_date, str) or not _DATE_RE.match(release_date):
        errors.append("R5: release_date debe tener formato AAAA-MM-DD")
    else:
        try:
            date.fromisoformat(release_date)
        except ValueError:
            errors.append("R5: release_date no es una fecha real")

    vote_average = raw.get("vote_average")
    if not _is_number(vote_average) or not 0 <= vote_average <= 10:
        errors.append("R6: vote_average debe ser un número entre 0 y 10")

    vote_count = raw.get("vote_count")
    if not _is_int(vote_count) or not 0 <= vote_count <= MAX_INT:
        errors.append("R7: vote_count debe ser un entero >= 0")

    popularity = raw.get("popularity")
    if not _is_number(popularity) or popularity < 0:
        errors.append("R8: popularity debe ser un número >= 0")

    genre_ids = raw.get("genre_ids")
    genres: list[str] = []
    if not isinstance(genre_ids, list) or not all(_is_int(g) for g in genre_ids):
        errors.append("R9: genre_ids debe ser una lista de enteros")
    else:
        genres = sorted({genre_map[g] for g in genre_ids if g in genre_map})

    if errors:
        return None, errors

    return {
        "id": movie_id,
        "title": title,
        "overview": overview,
        "release_date": release_date,
        "vote_average": float(vote_average),
        "vote_count": vote_count,
        "popularity": float(popularity),
        "genres": genres,
    }, []
