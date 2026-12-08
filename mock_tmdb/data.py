"""Datos y paginación del TMDB simulado (compartido por el servidor mock y los tests)."""
import json
from pathlib import Path

PAGE_SIZE = 20
_DATA = json.loads((Path(__file__).parent / "movies.json").read_text(encoding="utf-8"))


def genres() -> dict:
    return {"genres": _DATA["genres"]}


def popular_page(page: int) -> dict:
    movies = _DATA["movies"]
    total_pages = max(1, -(-len(movies) // PAGE_SIZE))
    start = (page - 1) * PAGE_SIZE
    return {
        "page": page,
        "results": movies[start:start + PAGE_SIZE] if page <= total_pages else [],
        "total_pages": total_pages,
        "total_results": len(movies),
    }
