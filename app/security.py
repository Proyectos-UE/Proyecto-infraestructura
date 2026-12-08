"""Autenticación y autorización.

Autenticación: token Bearer en la cabecera Authorization. Hay dos tipos:
  * ADMIN_API_KEY (variable de entorno)  -> rol "admin"  (lanza ingestas)
  * api_key personal de cada usuario     -> rol "user"   (solo sus propios datos)
    La api_key se genera al crear el usuario, se muestra una sola vez y en la
    base de datos solo se guarda su hash SHA-256.

Autorización:
  * sin token o token inválido           -> 401
  * token válido pero sin permiso        -> 403
"""
import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import database
from app.config import get_settings
from app.errors import forbidden, unauthorized

bearer_scheme = HTTPBearer(
    auto_error=False,  # así devolvemos 401 con nuestro formato de error
    description="Token Bearer: la api_key personal del usuario o la ADMIN_API_KEY.",
)


@dataclass(frozen=True)
class Principal:
    role: str  # "admin" | "user"
    user_id: Optional[int] = None


def generate_api_key() -> str:
    return "mk_" + secrets.token_urlsafe(32)


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def get_principal(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    conn: sqlite3.Connection = Depends(database.get_db),
) -> Principal:
    if credentials is None or not credentials.credentials:
        raise unauthorized("Falta el token: envía la cabecera 'Authorization: Bearer <token>'")
    token = credentials.credentials
    if hmac.compare_digest(token.encode("utf-8"), get_settings().admin_api_key.encode("utf-8")):
        return Principal(role="admin")
    user = database.get_user_by_key_hash(conn, hash_api_key(token))
    if user is None:
        raise unauthorized("Token inválido")
    return Principal(role="user", user_id=user["id"])


def require_admin(principal: Principal = Depends(get_principal)) -> Principal:
    if principal.role != "admin":
        raise forbidden("Esta operación requiere permisos de administrador")
    return principal


def require_owner(user_id: int = Path(..., ge=1), principal: Principal = Depends(get_principal)) -> Principal:
    """El usuario solo puede acceder a sus propios recursos (/users/{user_id}/...)."""
    if principal.role != "user" or principal.user_id != user_id:
        raise forbidden("No tienes permiso para acceder a los recursos de este usuario")
    return principal
