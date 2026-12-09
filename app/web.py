"""Interfaz web (HTML) del recomendador, a partir del diseño web de Ashley.

La web NO duplica lógica: llama a las mismas funciones que los endpoints REST
de app/routers/. Sesión: la api_key va en una cookie HttpOnly y SameSite=Lax;
en la base de datos sigue habiendo solo el hash SHA-256 de la clave.
"""
import inspect
from pathlib import Path as FilePath
from typing import Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Form, Path, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from app import database, security
from app.errors import AppError
from app.limits import limit_user_creation
from app.routers import users as users_api
from app.schemas import FavoriteCreate, UserCreate

router = APIRouter(prefix="/web", include_in_schema=False)
templates = Jinja2Templates(directory=str(FilePath(__file__).parent / "templates"))

COOKIE = "mr_session"
MESSAGES = {
    "fav_added": ("Película añadida a favoritas.", ""),
    "fav_removed": ("Película quitada de favoritas.", ""),
    "logged_out": ("Has cerrado la sesión.", ""),
}


def current_user(request: Request, conn=Depends(database.get_db)) -> Optional[dict]:
    """Usuario de la cookie de sesión, o None si no hay sesión válida."""
    api_key = request.cookies.get(COOKIE)
    if not api_key:
        return None
    row = database.get_user_by_key_hash(conn, security.hash_api_key(api_key))
    return {"id": row["id"], "username": row["username"]} if row else None


def render(request: Request, name: str, user, status_code: int = 200, **context) -> HTMLResponse:
    flash = context.pop("flash", None)
    msg = MESSAGES.get(request.query_params.get("msg", ""))
    if flash is None and msg:
        flash = {"text": msg[0], "kind": msg[1]}
    return templates.TemplateResponse(
        request, name, {"user": user, "flash": flash, **context}, status_code=status_code
    )


def back_to(request: Request, default: str = "/web") -> str:
    """Vuelve a la página anterior solo si es de la propia web (evita redirecciones abiertas)."""
    referer = urlsplit(request.headers.get("referer", ""))
    if referer.path.startswith("/web") and referer.netloc in ("", request.url.netloc):
        return referer.path
    return default


def login_required() -> RedirectResponse:
    return RedirectResponse("/web/login", status_code=303)


def redirect(url: str, msg: str) -> RedirectResponse:
    return RedirectResponse(f"{url}?msg={msg}", status_code=303)


# ------------------------------------------------------------------ catálogo
@router.get("", response_class=HTMLResponse)
def home(request: Request, user=Depends(current_user), conn=Depends(database.get_db)):
    total, movies = database.search_movies(conn, None, None, None, 1, 24)
    return render(request, "home.html", user, movies=movies, total=total)


@router.get("/search", response_class=HTMLResponse)
def search(
    request: Request,
    title: str = Query(..., min_length=2, max_length=100),
    user=Depends(current_user),
    conn=Depends(database.get_db),
):
    title = title.strip()
    total, movies = database.search_movies(conn, title, None, None, 1, 48)
    return render(request, "search.html", user, movies=movies, total=total, title=title)


# ---------------------------------------------------------- sesión y registro
def error_flash(text):
    return dict(text=text, kind="error")


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user=Depends(current_user)):
    return render(request, "login.html", user)


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    action: str = Form(...),
    api_key: str = Form(""),
    username: str = Form(""),
    conn=Depends(database.get_db),
):
    if action == "register":
        try:
            body = UserCreate(username=username)
        except ValidationError:
            return render(request, "login.html", None, 422,
                          flash=error_flash("Nombre no válido: 3-30 letras, números o guion bajo."))
        limit_user_creation(request)  # mismo límite por IP que POST /users
        try:
            created = users_api.create_user(body, conn)
        except AppError as exc:
            return render(request, "login.html", None, exc.status_code, flash=error_flash(exc.message))
        api_key = created["api_key"]
        flash = dict(text=f"Usuario {created['username']} creado. Guarda tu clave: solo se muestra esta vez.",
                     kind="", code=api_key)
        response = render(request, "login.html", dict(id=created["id"], username=created["username"]),
                          201, flash=flash)
    elif action == "login":
        row = database.get_user_by_key_hash(conn, security.hash_api_key(api_key.strip()))
        if row is None:
            return render(request, "login.html", None, 401, flash=error_flash("Clave incorrecta."))
        response = RedirectResponse("/web", status_code=303)
        api_key = api_key.strip()
    else:
        return render(request, "login.html", None, 422, flash=error_flash("Acción no válida."))

    response.set_cookie(COOKIE, api_key, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", max_age=7 * 24 * 3600)
    return response


@router.post("/logout")
def logout():
    response = redirect("/web", "logged_out")
    response.delete_cookie(COOKIE)
    return response


# ----------------------------------------------------------------- favoritas
@router.get("/favorites", response_class=HTMLResponse)
def favorites(request: Request, user=Depends(current_user), conn=Depends(database.get_db)):
    if user is None:
        return login_required()
    movies = users_api.list_favorites(user_id=user["id"], conn=conn)
    return render(request, "favorites.html", user, movies=movies)


@router.post("/favorites/{movie_id}")
def add_favorite(request: Request, movie_id: int = Path(..., ge=1),
                 user=Depends(current_user), conn=Depends(database.get_db)):
    if user is None:
        return login_required()
    try:
        users_api.add_favorite(FavoriteCreate(movie_id=movie_id), user_id=user["id"], conn=conn)
    except AppError as exc:
        if exc.status_code != 409:  # 409 = ya estaba en favoritas: no es un error para la web
            raise
    return redirect(back_to(request), "fav_added")


@router.post("/favorites/{movie_id}/delete")
def remove_favorite(request: Request, movie_id: int = Path(..., ge=1),
                    user=Depends(current_user), conn=Depends(database.get_db)):
    if user is None:
        return login_required()
    try:
        users_api.remove_favorite(user_id=user["id"], movie_id=movie_id, conn=conn)
    except AppError as exc:
        if exc.status_code != 404:  # ya no estaba: el resultado es el mismo
            raise
    return redirect("/web/favorites", "fav_removed")


# ----------------------------------------------------------- recomendaciones
@router.get("/recommendations", response_class=HTMLResponse)
def recommendations(request: Request, user=Depends(current_user), conn=Depends(database.get_db)):
    if user is None:
        return login_required()
    kwargs = dict(user_id=user["id"], limit=12, conn=conn)
    if "response" in inspect.signature(users_api.get_recommendations).parameters:
        kwargs["response"] = Response()  # la versión con caché escribe ahí la cabecera X-Cache
    try:
        items = users_api.get_recommendations(**kwargs)
    except AppError as exc:
        return render(request, "recommendations.html", user, items=[], reason=exc.message)
    return render(request, "recommendations.html", user, items=items, reason="")