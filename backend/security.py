"""Seguridad de la API: clave de administrador, límite de peticiones y comprobación de origen.

Se utilizan tres mecanismos:
  * ``require_admin_key``: protege los endpoints de administración con la cabecera X-API-Key.
  * ``limit_general`` / ``limit_auth`` / ``limit_ingest``: límite de peticiones (429 + Retry-After).
  * ``require_same_origin``: defensa CSRF adicional para las operaciones que modifican datos
    con la cookie de sesión (la cookie ya lleva SameSite=Lax).
"""
import os
import secrets
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from backend.ratelimit import limiter

load_dotenv()

ADMIN_API_KEY = os.getenv("ADMIN_API_KEY")

if not ADMIN_API_KEY:
    raise RuntimeError("ADMIN_API_KEY is required")

key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False
)


def require_admin_key(
    key: str | None = Security(key_header)
) -> None:

    if key is None or not secrets.compare_digest(
        key,
        ADMIN_API_KEY
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "APIKey"}
        )


# ---------------------------------------------------------------- límites
# Valor 0 en la variable de entorno = límite desactivado.
# (variable, valor por defecto, ventana en segundos)
LIMITS = {
    "general": ("RATE_LIMIT_GENERAL", 120, 60),      # todas las rutas, por IP
    "auth": ("RATE_LIMIT_AUTH", 10, 300),            # login y registro, por IP
    "ingest": ("RATE_LIMIT_INGEST", 5, 3600),        # ingesta, global (cuota de TMDB)
}


def _client_id(request: Request) -> str:
    return request.client.host if request.client else "desconocido"


def _enforce(name: str, key: str) -> None:
    env_var, default, window = LIMITS[name]
    try:
        limit = int(os.getenv(env_var, default))
    except ValueError:
        limit = default
    if limit <= 0:
        return
    retry_after = limiter.check(f"{name}:{key}", limit, window)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail=f"Too many requests. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )


def limit_general(request: Request) -> None:
    _enforce("general", _client_id(request))


def limit_auth(request: Request) -> None:
    _enforce("auth", _client_id(request))


def limit_ingest() -> None:
    _enforce("ingest", "global")


# ------------------------------------------------------------------- CSRF
def require_same_origin(request: Request) -> None:
    """Rechaza peticiones que modifican datos y vienen de otro sitio web.

    Los navegadores envían la cabecera Origin en las peticiones POST/DELETE. Si existe y no coincide
    con el host al que se llama, se rechaza (403). Las herramientas sin navegador (curl, pruebas)
    no la envían y no se ven afectadas.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return
    if urlsplit(origin).netloc != request.headers.get("host", request.url.netloc):
        raise HTTPException(status_code=403, detail="Cross-site request rejected")
