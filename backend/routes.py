import re
import psycopg
from fastapi import APIRouter, Request, HTTPException, Depends, Query, Path
from fastapi.responses import Response, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from backend.db.movies import get_stored_movies
from backend import openapi_responses as docs
from backend.db.favorites import get_favorites, add_favorite, delete_favorite
from backend.db.users import register_user, authenticate_user
from backend.models import Movie, StoredMovie, IngestSummary, Message
from backend.security import (
    require_admin_key,
    require_same_origin,
    limit_general,
    limit_auth,
    limit_ingest,
)
from backend.tmdb.api import get_movies, search_movies
from backend.tmdb.ingestion import (ingest_movies, TMDBResponseError)
from pydantic import ValidationError

# El límite general se aplica a todas las rutas de este router.
rutas = APIRouter(dependencies=[Depends(limit_general)])

templates = Jinja2Templates(directory="frontend/templates")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
MAX_PASSWORD = 128


def movie_service_error():
    raise HTTPException(status_code=503, detail="Movie service is currently unavailable")

def valid_movies(data):

    if not isinstance(data, dict):
        movie_service_error()

    results = data.get("results")

    if not isinstance(results, list):
        movie_service_error()

    valid = []

    for raw in results:
        try:
            Movie.model_validate(raw)
            valid.append(raw)

        except ValidationError:
            continue

    return valid

def tmdb_call(func, *args):

    try:
        return valid_movies(func(*args))

    except RuntimeError:
        movie_service_error()

def db_call(func, *args):
    """Ejecuta una operación de base de datos. Si PostgreSQL falla, devuelve 503 sin detalles internos."""
    try:
        return func(*args)
    except (psycopg.Error, RuntimeError):
        raise HTTPException(status_code=503, detail="Database is currently unavailable")


def current_user_id(request: Request) -> int:
    """ID del usuario de la sesión. Sin sesión, 401."""
    user_id = request.session.get("user_id")
    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Please log in to access this feature."
        )
    return user_id


@rutas.get("/health", tags=["System"], description="Comprueba que nuestra API funciona", responses={**docs.RATE_LIMIT})
def health():
    """ Comprueba que nuestra API funciona"""
    return {"status": "ok"}


@rutas.get(
    "/admin/status",
    tags=["System"],
    dependencies=[Depends(require_admin_key)],
    responses={**docs.UNAUTHORIZED, **docs.RATE_LIMIT},
)
def admin_status():
    return {
        "status": "ok",
        "service": "Movie Recommender"
    }


@rutas.post(
    "/admin/ingest",
    tags=["Admin"],
    response_model=IngestSummary,
    summary="Ingesta de películas desde TMDB",
    description=(
        "Descarga las páginas indicadas de películas populares de TMDB, valida cada película, "
        "rechaza las no válidas y guarda las correctas en PostgreSQL sin crear duplicados. "
        "Requiere la cabecera X-API-Key."
    ),
    # Primero la clave de administrador: una petición sin permiso no consume la cuota de ingesta.
    dependencies=[Depends(require_admin_key), Depends(limit_ingest)],
    responses={**docs.UNAUTHORIZED, **docs.RATE_LIMIT, **docs.BAD_GATEWAY, **docs.UNAVAILABLE},
)
async def admin_ingest(
    pages: int = Query(default=1, ge=1, le=10, description="Número de páginas de TMDB (1 a 10)")
):
    try:
        return await run_in_threadpool(ingest_movies, pages)

    except TMDBResponseError:
        raise HTTPException(
            status_code=502,
            detail="TMDB returned an invalid response"
        )

    except (psycopg.Error, RuntimeError):
        raise HTTPException(
            status_code=503,
            detail="Ingestion service is currently unavailable"
        )


@rutas.get(
    "/",
    response_class=HTMLResponse,
    responses={**docs.UNAVAILABLE, **docs.RATE_LIMIT},
)
def home(request: Request):
    """
    Home con get movies y search movies
    """
    movies = tmdb_call(get_movies)

    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={"movies": movies}
    )


@rutas.get(
    "/movies",
    tags=["Movies"],
    description="Consulta las películas populares de TMDB",
    response_model=list[Movie],
    responses={**docs.UNAVAILABLE, **docs.RATE_LIMIT},
)
def movies():
   return tmdb_call(get_movies)


@rutas.get(
    "/movies/stored",
    tags=["Movies"],
    description="Devuelve las películas almacenadas en PostgreSQL",
    response_model=list[StoredMovie],
    responses={**docs.UNAVAILABLE, **docs.RATE_LIMIT},
)
def stored_movies(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return db_call(get_stored_movies, limit, offset)

@rutas.get(
    "/movies/search",
    tags=["Movies"],
    description="Hace una búsqueda de películas en base al título proporcionado",
    response_class=HTMLResponse,
    responses={**docs.UNAVAILABLE, **docs.RATE_LIMIT},
)
def search(request: Request, title: str = Query(min_length=1, max_length=50)):
    title = title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="The title cannot be empty")

    result_search = tmdb_call(search_movies, title)

    return templates.TemplateResponse(
        request=request,
        name="search.html",
        context={
            "movies": result_search,
            "title": title
        }
    )


def render_login(request: Request, email, mensaje, status_code=200):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"email": email, "mensaje": mensaje},
        status_code=status_code,
    )


@rutas.get(
    "/login",
    tags=["Users"],
    response_class=HTMLResponse,
    responses={**docs.RATE_LIMIT}
)
@rutas.post(
    "/login",
    tags=["Users"],
    response_class=HTMLResponse,
    responses={
        201: {"description": "User registered successfully"},
        303: {"description": "Successful login. Redirect to home."},
        400: {"description": "Invalid form data (email, password or action)."},
        401: {"description": "Wrong email or password."},
        409: {"description": "The user already exists."},
        **docs.FORBIDDEN,
        **docs.RATE_LIMIT,
        **docs.UNAVAILABLE,
    }
)
async def manage_users(request: Request):
    """
    Recibe los datos del formulario HTML y permite
    registrar o autenticar usuarios en PostgreSQL.
    """

    if request.method != "POST":
        return render_login(request, None, None)

    require_same_origin(request)
    limit_auth(request)

    form = await request.form()

    user_email = str(form.get("email", "")).strip().lower()
    user_password = str(form.get("password", ""))
    action = form.get("action")

    if not user_email or not user_password:
        return render_login(request, user_email, "Completa todos los campos", 400)

    if len(user_email) > 255 or not EMAIL_RE.match(user_email):
        return render_login(request, user_email, "El correo electrónico no es válido", 400)

    if action not in ("login", "register"):
        return render_login(request, user_email, "Acción no válida", 400)

    if action == "register":

        if not MIN_PASSWORD <= len(user_password) <= MAX_PASSWORD:
            return render_login(
                request, user_email,
                f"La contraseña debe tener entre {MIN_PASSWORD} y {MAX_PASSWORD} caracteres", 400
            )

        created = await run_in_threadpool(db_call, register_user, user_email, user_password)

        if created:
            return render_login(request, user_email, "Usuario registrado correctamente", 201)

        return render_login(request, user_email, "El usuario ya existe", 409)

    # action == "login"
    if len(user_password) > MAX_PASSWORD:
        return render_login(request, user_email, "Correo o contraseña incorrectos", 401)

    user_id = await run_in_threadpool(db_call, authenticate_user, user_email, user_password)

    if user_id is None:
        return render_login(request, user_email, "Correo o contraseña incorrectos", 401)

    request.session.clear()
    request.session["user_id"] = user_id

    return RedirectResponse(url="/", status_code=303)


@rutas.get(
    "/users/me/favorites",
    tags=["Favorites"],
    response_class=HTMLResponse,
    responses={303: {"description": "Not logged in. Redirect to /login."}, **docs.UNAVAILABLE, **docs.RATE_LIMIT},
)
def favorites(request: Request):

    user_id = request.session.get("user_id")

    if user_id is None:
        return RedirectResponse(url="/login", status_code=303)

    movies = db_call(get_favorites, user_id)

    return templates.TemplateResponse(
        request=request,
        name="favorites.html",
        context={
            "movies": movies,
            "mensaje": None,
            "user_id": user_id
        }
    )


@rutas.post(
    "/users/me/favorites/{movie_id}",
    tags=["Favorites"],
    status_code=201,
    response_model=Message,
    dependencies=[Depends(require_same_origin)],
    responses={**docs.UNAUTHORIZED, **docs.FORBIDDEN, **docs.NOT_FOUND, **docs.CONFLICT, **docs.UNAVAILABLE, **docs.RATE_LIMIT},
)
def create_favorite(
    request: Request,
    movie_id: int = Path(gt=0)):
    """
    Añade una película a los favoritos del usuario de la sesión.
    La película debe existir en la base de datos (cargada mediante la ingesta).
    """

    user_id = current_user_id(request)

    result = db_call(add_favorite, user_id, movie_id)

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Movie not found"
        )

    if result is False:
        raise HTTPException(
            status_code=409,
            detail="Movie already in favorites"
        )

    return {"message": "Movie added to favorites"}


@rutas.delete(
    "/users/me/favorites/{movie_id}",
    tags=["Favorites"],
    status_code=204,
    dependencies=[Depends(require_same_origin)],
    responses={**docs.UNAUTHORIZED, **docs.FORBIDDEN, **docs.NOT_FOUND, **docs.UNAVAILABLE, **docs.RATE_LIMIT},
)
def remove_favorite(request: Request, movie_id: int = Path(gt=0)):
    """
    Elimina una película de los favoritos del usuario de la sesión.
    """

    user_id = current_user_id(request)

    deleted = db_call(delete_favorite, user_id, movie_id)

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Favorite not found")

    return Response(status_code=204)
