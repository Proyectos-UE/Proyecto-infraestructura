"""Respuestas de error reutilizables para documentar los endpoints en Swagger (/docs)."""
from backend.models import ErrorDetail


def _r(description):
    return {"model": ErrorDetail, "description": description}


UNAUTHORIZED = {401: _r("No autenticado: falta la sesión o la clave de administrador es incorrecta.")}
FORBIDDEN = {403: _r("Petición rechazada por proceder de otro origen.")}
NOT_FOUND = {404: _r("El recurso no existe.")}
CONFLICT = {409: _r("El recurso ya existe.")}
RATE_LIMIT = {429: _r("Demasiadas peticiones. La cabecera Retry-After indica cuándo reintentar.")}
BAD_GATEWAY = {502: _r("TMDB ha devuelto una respuesta no válida o no está disponible.")}
UNAVAILABLE = {503: _r("Servicio externo (TMDB) o base de datos PostgreSQL no disponible.")}
