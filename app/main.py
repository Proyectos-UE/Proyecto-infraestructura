"""Punto de entrada de la API.   uvicorn app.main:app --reload"""
import logging
import sqlite3
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import database
from app.config import get_settings
from app.errors import AppError
from app.limits import limit_general
from app.openapi_responses import errors
from app import web
from app.routers import admin, movies, users

logger = logging.getLogger("app")

DESCRIPTION = """
API de recomendación de películas (proyecto de Infraestructura en la Nube).

**Autenticación:** pulsa *Authorize* e introduce un token Bearer.
* Los endpoints de `/users/{id}/...` usan la `api_key` que devuelve `POST /users`.
* Los endpoints de `/admin/...` usan la `ADMIN_API_KEY` del fichero `.env`.

**Errores:** siempre con el formato `{"error": {"code", "message", "details"}}`.
Cada operación documenta únicamente los errores que puede devolver.

**Límites de peticiones:** por IP en toda la API; más estrictos en `POST /users` (público)
y en `POST /admin/ingest`. Al superarlos se responde `429` con la cabecera `Retry-After`.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()  # fail-fast: si la configuración es insegura, no arrancamos
    database.init_db()
    yield


app = FastAPI(
    title="Movie Recommender API",
    version="2.0.0",
    description=DESCRIPTION,
    lifespan=lifespan,
    dependencies=[Depends(limit_general)],  # límite general por IP en todas las rutas
    responses=errors(429),
)


def _error(status_code: int, code: str, message: str, details=None, headers=None) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "details": details}}
    return JSONResponse(status_code=status_code, content=body, headers=headers)


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    return _error(exc.status_code, exc.code, exc.message, exc.details, exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    details = [
        {"field": ".".join(str(p) for p in err["loc"]), "message": err["msg"], "type": err["type"]}
        for err in exc.errors()
    ]
    return _error(422, "validation_error", "Los datos enviados no son válidos", details)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    codes = {404: "not_found", 405: "method_not_allowed"}
    message = exc.detail if isinstance(exc.detail, str) else "Error HTTP"
    return _error(exc.status_code, codes.get(exc.status_code, "http_error"), message, headers=exc.headers)


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    # El detalle (con posible información sensible) va al log, nunca al cliente
    logger.exception("Error no controlado en %s %s", request.method, request.url.path)
    return _error(500, "internal_error", "Error interno del servidor")

@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/web")

@app.get("/health", tags=["Sistema"], summary="Estado del servicio", responses=errors(503))
def health(conn: sqlite3.Connection = Depends(database.get_db)):
    try:
        return {"status": "ok", "database": "ok", "movies": database.count_movies(conn)}
    except sqlite3.Error:
        return _error(503, "database_unavailable", "La base de datos no responde")


app.include_router(movies.router)
app.include_router(users.router)
app.include_router(admin.router)
app.include_router(web.router)  # interfaz HTML en /web (fuera de OpenAPI)
