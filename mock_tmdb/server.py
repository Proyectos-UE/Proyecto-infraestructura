"""API EXTERNA SIMULADA con el mismo contrato que TMDB v3.

Es una aplicación independiente (otro proceso, otro puerto) a la que nuestra API
accede por HTTP, igual que accedería a TMDB real. Se arranca con:

    uvicorn mock_tmdb.server:app --port 9000

Exige un token Bearer (variable MOCK_TMDB_TOKEN; por defecto 'mock-token-local',
que es solo el token del simulador, no un secreto real). Contiene a propósito
registros inválidos y duplicados para demostrar las reglas de validación.
"""
import os
import secrets
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from mock_tmdb import data

app = FastAPI(title="TMDB simulado", version="1.0", description="API externa simulada para la ingesta")
_bearer = HTTPBearer(auto_error=False)


def _check_token(credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> None:
    expected = os.getenv("MOCK_TMDB_TOKEN", "mock-token-local")
    if credentials is None or not secrets.compare_digest(credentials.credentials, expected):
        raise HTTPException(status_code=401, detail="Invalid API key: You must be granted a valid key.")


@app.get("/3/genre/movie/list", dependencies=[Depends(_check_token)])
def genre_list(language: str = "es-ES"):
    return data.genres()


@app.get("/3/movie/popular", dependencies=[Depends(_check_token)])
def popular(page: int = Query(1, ge=1, le=500), language: str = "es-ES"):
    return data.popular_page(page)
