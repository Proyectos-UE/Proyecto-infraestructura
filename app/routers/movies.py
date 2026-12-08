import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, Path, Query

from app import database
from app.errors import not_found
from app.openapi_responses import errors
from app.schemas import Movie, MoviePage

router = APIRouter(tags=["Catálogo"])


@router.get("/movies", response_model=MoviePage, summary="Buscar películas del catálogo",
            responses=errors(422))
def list_movies(
    q: Optional[str] = Query(None, min_length=2, max_length=100, description="Texto contenido en el título"),
    genre: Optional[str] = Query(None, min_length=2, max_length=40, description="Nombre exacto del género"),
    min_rating: Optional[float] = Query(None, ge=0, le=10, description="Nota media mínima"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    conn: sqlite3.Connection = Depends(database.get_db),
):
    total, results = database.search_movies(conn, q, genre, min_rating, page, page_size)
    return {"total": total, "page": page, "page_size": page_size, "results": results}


@router.get("/movies/{movie_id}", response_model=Movie, summary="Detalle de una película",
            responses=errors(404, 422))
def get_movie(movie_id: int = Path(..., ge=1), conn: sqlite3.Connection = Depends(database.get_db)):
    movie = database.get_movie(conn, movie_id)
    if movie is None:
        raise not_found(f"La película {movie_id} no existe")
    return movie


@router.get("/genres", response_model=list[str], summary="Géneros disponibles en el catálogo")
def list_genres(conn: sqlite3.Connection = Depends(database.get_db)):
    return database.list_genres(conn)
