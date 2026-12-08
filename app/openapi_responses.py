"""Respuestas de error documentadas en OpenAPI: cada operación declara SOLO las que puede devolver."""
from app.schemas import ErrorResponse

_DESCRIPTIONS = {
    401: "No autenticado: falta el token Bearer o es inválido",
    403: "Sin permiso: el token es válido pero no autoriza esta operación",
    404: "El recurso solicitado no existe",
    409: "Conflicto con el estado actual (duplicado o precondición no cumplida)",
    422: "Datos de entrada inválidos (parámetros o cuerpo)",
    429: "Demasiadas peticiones: se ha superado el límite (cabecera Retry-After)",
    502: "La API externa falló o respondió de forma inválida",
    503: "Servicio no disponible o sin configurar",
}


def errors(*codes: int) -> dict:
    return {code: {"model": ErrorResponse, "description": _DESCRIPTIONS[code]} for code in codes}
