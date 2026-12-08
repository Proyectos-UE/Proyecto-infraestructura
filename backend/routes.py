from fastapi import APIRouter, Request, HTTPException, Depends, Query
from fastapi.templating import Jinja2Templates
from backend.tmdb.api import get_movies, search_movies
from backend.security import require_admin_key
from backend.models import Movie
from backend.db.database import get_connection
from fastapi.responses import Response, HTMLResponse, RedirectResponse
from pwdlib import PasswordHash
from backend.db.users import register_user, authenticate_user
from starlette.concurrency import run_in_threadpool
from backend.db.favorites import (get_favorites, add_favorite, delete_favorite)
from fastapi import Path

password_hasher = PasswordHash.recommended()

rutas = APIRouter()

templates = Jinja2Templates(directory="frontend/templates")

def movie_service_error():
    raise HTTPException(status_code=503, detail="Movie service is currently unavailable")

@rutas.get("/health", tags=["System"], description = "Comprueba que nuestra API funciona")
def health():
    """ Comprueba que nuestra API funciona"""
    return {"status": "ok"}

#para comprobar que nuestro end point esta protegido, se cambiará/modificará en un futuro para que la función tenga utilidad
@rutas.get("/admin/status", tags=["System"], dependencies=[Depends(require_admin_key)])
def admin_status():
    return {
        "status": "ok",
        "service": "Movie Recommender"
    } 

@rutas.get("/", response_class=HTMLResponse)
def home(request: Request):
    """
    Home con get movies y search movies
    """
    movies = get_movies()
    if movies is None:
        movie_service_error()
    
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={"movies": movies["results"]}
    )

@rutas.get("/movies", tags=["Movies"], description="Consulta la API de TMDB y devuelve una lista de películas populares", response_model=list[Movie])
def movies():
    """
    Lista con todas las peliculas más busqueda
    """
    movies = get_movies() 
    if movies is None:
        movie_service_error()

    return movies["results"]

@rutas.get("/movies/search", tags=["Movies"], description="Hace una búsqueda de películas en base al título proporcionado", response_class=HTMLResponse)
def search(request: Request, title: str=Query(max_length = 50)):
    title = title.strip()
    result_search = search_movies(title)

    if result_search is None:
        movie_service_error()

    return templates.TemplateResponse(
        request=request,
        name="search.html",
        context={
            "movies": result_search["results"],
            "title": title
        }
    )

@rutas.get(
    "/login",
    tags=["Users"],
    response_class=HTMLResponse
)
@rutas.post(
    "/login",
    tags=["Users"],
    response_class=HTMLResponse,
    responses={
        303: {"description": "Successful login. Redirect to home."}
    }
)
async def manage_users(request: Request):
    """
    Recibe los datos del formulario HTML y permite
    registrar o autenticar usuarios en PostgreSQL.
    """

    user_email = None
    mensaje = None

    if request.method == "POST":

        form = await request.form()

        user_email = form.get("email", "").strip().lower()
        user_password = form.get("password", "")
        action = form.get("action")

        if not user_email or not user_password:

            mensaje = "Completa todos los campos"

        elif action == "register":

            if len(user_password) < 8:
                mensaje = "La contraseña debe tener al menos 8 caracteres"

            elif await run_in_threadpool(
                register_user, user_email, user_password
            ):
                mensaje = "Usuario registrado correctamente"

            else:
                mensaje = "El usuario ya existe"

        elif action == "login":

            user_id = await run_in_threadpool(
                authenticate_user, user_email, user_password
            )

            if user_id is not None:

                request.session.clear()
                request.session["user_id"] = user_id

                return RedirectResponse(
                    url="/",
                    status_code=303
                )


            else:
                mensaje = "Correo o contraseña incorrectos"

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "email": user_email,
            "mensaje": mensaje
        }
    )  

@rutas.get("/users/me/favorites", tags=["Favorites"], response_class=HTMLResponse)
def favorites(request: Request):

    user_id = request.session.get("user_id")

    movies = []
    mensaje = None

    if user_id is None:
        mensaje = "Please log in to access this feature."

    else:
        movies = get_favorites(user_id)

    return templates.TemplateResponse(
        request=request,
        name="favorites.html",
        context={
            "movies": movies,
            "mensaje": mensaje,
            "user_id": user_id
        }
    ) 
@rutas.post("/users/me/favorites/{movie_id}", tags=["Favorites"], status_code=201)
def create_favorite(
    request: Request,
    movie_id: int = Path(gt=0)):
    """
    Añade una película a los favoritos del usuario.
    """

    user_id = request.session.get("user_id")

    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Please log in to access this feature."
        )

    result = add_favorite(user_id, movie_id)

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

@rutas.delete("/users/me/favorites/{movie_id}", tags=["Favorites"], status_code=204)
def remove_favorite(request: Request, movie_id: int = Path(gt=0)):
    """
    Elimina una película de los favoritos del usuario.
    """

    user_id = request.session.get("user_id")

    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Please log in to access this feature.")

    deleted = delete_favorite(user_id, movie_id)

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Favorite not found")

    return Response(status_code=204)