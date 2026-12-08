import sqlite3

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app import database, recommender, security
from app.errors import AppError, conflict, not_found
from app.limits import limit_user_creation
from app.openapi_responses import errors
from app.schemas import FavoriteCreate, Movie, Preferences, Recommendation, UserCreate, UserCreated

router = APIRouter(prefix="/users", tags=["Usuarios"])

# Dependencia común: 401 si no hay token válido, 403 si el token no es de este usuario
OwnerOnly = Depends(security.require_owner)


@router.post(
    "",
    response_model=UserCreated,
    status_code=status.HTTP_201_CREATED,
    summary="Crear usuario (devuelve su api_key una sola vez)",
    description="Endpoint público (no requiere token) y por eso limitado por IP (ver RATE_LIMIT_USER_CREATION).",
    dependencies=[Depends(limit_user_creation)],
    responses=errors(409, 422),
)
def create_user(body: UserCreate, conn: sqlite3.Connection = Depends(database.get_db)):
    api_key = security.generate_api_key()
    try:
        user = database.create_user(conn, body.username, security.hash_api_key(api_key))
    except sqlite3.IntegrityError:
        raise conflict(f"El nombre de usuario '{body.username}' ya existe")
    return {**user, "api_key": api_key}


@router.get("/{user_id}/preferences", response_model=Preferences, dependencies=[OwnerOnly],
            summary="Ver preferencias", responses=errors(401, 403, 422))
def get_preferences(user_id: int = Path(..., ge=1), conn: sqlite3.Connection = Depends(database.get_db)):
    return database.get_preferences(conn, user_id)


@router.put("/{user_id}/preferences", response_model=Preferences, dependencies=[OwnerOnly],
            summary="Sustituir preferencias (géneros y nota mínima)", responses=errors(401, 403, 422))
def put_preferences(
    body: Preferences, user_id: int = Path(..., ge=1), conn: sqlite3.Connection = Depends(database.get_db)
):
    database.set_preferences(conn, user_id, sorted(set(body.genres)), body.min_rating)
    return database.get_preferences(conn, user_id)


@router.get("/{user_id}/favorites", response_model=list[Movie], dependencies=[OwnerOnly],
            summary="Listar películas favoritas", responses=errors(401, 403, 422))
def list_favorites(user_id: int = Path(..., ge=1), conn: sqlite3.Connection = Depends(database.get_db)):
    return database.favorite_movies(conn, user_id)


@router.post("/{user_id}/favorites", response_model=Movie, status_code=status.HTTP_201_CREATED,
             dependencies=[OwnerOnly], summary="Marcar una película como favorita",
             responses=errors(401, 403, 404, 409, 422))
def add_favorite(
    body: FavoriteCreate, user_id: int = Path(..., ge=1), conn: sqlite3.Connection = Depends(database.get_db)
):
    movie = database.get_movie(conn, body.movie_id)
    if movie is None:
        raise not_found(f"La película {body.movie_id} no existe")
    if not database.add_favorite(conn, user_id, body.movie_id):
        raise conflict(f"La película {body.movie_id} ya estaba en favoritas")
    return movie


@router.delete("/{user_id}/favorites/{movie_id}", status_code=status.HTTP_204_NO_CONTENT,
               dependencies=[OwnerOnly], summary="Quitar una película de favoritas",
               responses=errors(401, 403, 404, 422))
def remove_favorite(
    user_id: int = Path(..., ge=1),
    movie_id: int = Path(..., ge=1),
    conn: sqlite3.Connection = Depends(database.get_db),
):
    if not database.remove_favorite(conn, user_id, movie_id):
        raise not_found(f"La película {movie_id} no estaba en favoritas")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{user_id}/recommendations", response_model=list[Recommendation], dependencies=[OwnerOnly],
            summary="Recomendaciones personalizadas según las favoritas y preferencias",
            responses=errors(401, 403, 409, 422))
def get_recommendations(
    user_id: int = Path(..., ge=1),
    limit: int = Query(10, ge=1, le=50),
    conn: sqlite3.Connection = Depends(database.get_db),
):
    favorites = database.favorite_ids(conn, user_id)
    if not favorites:
        raise AppError(409, "no_favorites", "Añade al menos una película a favoritas para recibir recomendaciones")
    movies = database.all_movies(conn)
    if not movies:
        raise AppError(409, "empty_catalog", "El catálogo está vacío: un administrador debe ejecutar la ingesta")
    prefs = database.get_preferences(conn, user_id)
    ranked = recommender.recommend(movies, favorites, prefs["min_rating"], prefs["genres"], limit)
    return [{"movie": movie, "score": score} for movie, score in ranked]
