import sqlite3

from fastapi import APIRouter, Depends, Query

from app import database
from app.config import Settings, get_settings
from app.errors import AppError
from app.ingestion.client import ExternalAPIError, TMDBClient
from app.ingestion.service import run_ingestion
from app.limits import limit_ingest
from app.openapi_responses import errors
from app.schemas import IngestReport, IngestRequest, IngestRun
from app.security import require_admin

router = APIRouter(prefix="/admin", tags=["Administración"], dependencies=[Depends(require_admin)])


def get_tmdb_client() -> TMDBClient:
    """Dependencia sustituible en los tests (app.dependency_overrides)."""
    settings: Settings = get_settings()
    if not settings.tmdb_api_token:
        raise AppError(503, "ingestion_not_configured", "La ingesta no está configurada: falta TMDB_API_TOKEN")
    return TMDBClient.from_settings(settings)


@router.post(
    "/ingest",
    response_model=IngestReport,
    summary="Ejecutar la ingesta desde la API externa",
    description=(
        "Descarga películas de la API externa, valida cada registro y guarda las válidas. "
        "Los registros inválidos se devuelven en `rejected_records` con el motivo y NO provocan error. "
        "Limitado por RATE_LIMIT_INGEST para proteger la cuota de la API externa."
    ),
    dependencies=[Depends(limit_ingest)],
    responses=errors(401, 403, 422, 502, 503),
)
def ingest(
    body: IngestRequest = IngestRequest(),
    client: TMDBClient = Depends(get_tmdb_client),
    conn: sqlite3.Connection = Depends(database.get_db),
):
    try:
        return run_ingestion(conn, client, body.pages)
    except ExternalAPIError as exc:
        raise AppError(502, "external_api_error", f"Fallo en la API externa: {exc}")


@router.get("/ingest/runs", response_model=list[IngestRun], summary="Historial de ingestas",
            responses=errors(401, 403, 422))
def ingest_runs(limit: int = Query(20, ge=1, le=100), conn: sqlite3.Connection = Depends(database.get_db)):
    return database.list_runs(conn, limit)
