"""Dependencias de FastAPI que aplican los límites de peticiones (respuesta 429 + Retry-After).

  * general        : todas las rutas, por IP, ventana de 1 minuto
  * creación de usuarios : POST /users, por IP, ventana de 1 hora (endpoint público)
  * ingesta        : POST /admin/ingest, global, ventana de 1 hora (protege la cuota de la API externa)

Valor 0 en la variable de entorno correspondiente = límite desactivado.
Se usa la IP del cliente directo; detrás de un proxy inverso habría que configurar sus cabeceras.
"""
from fastapi import Request

from app.config import get_settings
from app.errors import AppError
from app.ratelimit import limiter


def _client_id(request: Request) -> str:
    return request.client.host if request.client else "desconocido"


def _enforce(key: str, limit: int, window: float) -> None:
    if limit <= 0:
        return
    retry_after = limiter.check(key, limit, window)
    if retry_after is not None:
        raise AppError(
            429,
            "rate_limit_exceeded",
            f"Demasiadas peticiones: vuelve a intentarlo en {retry_after} s",
            headers={"Retry-After": str(retry_after)},
        )


def limit_general(request: Request) -> None:
    _enforce(f"general:{_client_id(request)}", get_settings().rate_limit_general, 60)


def limit_user_creation(request: Request) -> None:
    _enforce(f"users:{_client_id(request)}", get_settings().rate_limit_user_creation, 3600)


def limit_ingest() -> None:
    _enforce("ingest", get_settings().rate_limit_ingest, 3600)
