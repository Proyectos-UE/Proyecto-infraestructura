"""Proceso de ingesta: API externa -> validación -> base de datos.

Propiedades:
  * Idempotente: se puede ejecutar varias veces; las películas existentes se actualizan (upsert).
  * Se confirma por página: si falla la API a mitad, lo ya cargado se conserva y el resultado
    queda registrado como 'failed' en ingestion_runs.
  * Los registros inválidos se rechazan con el motivo y no detienen la ingesta.
  * Cada ejecución queda auditada en la tabla ingestion_runs.
"""
import sqlite3
from typing import Any

from app import database
from app.ingestion.client import ExternalAPIError
from app.ingestion.validation import validate_movie

MAX_REJECTED_IN_REPORT = 50
MAX_REJECTED_ID_LENGTH = 60


def _safe_id(raw: Any) -> Any:
    """Identificador de un registro rechazado, apto para JSON y para el esquema de respuesta.

    La API externa puede enviar cualquier cosa como id ("abc", null, listas, objetos...): un entero
    se conserva y cualquier otro valor se convierte en texto corto. Así un registro rechazado
    nunca puede provocar un error al construir la respuesta.
    """
    if raw is None:
        return None
    if isinstance(raw, int) and not isinstance(raw, bool) and abs(raw) <= 2**63 - 1:
        return raw
    return str(raw)[:MAX_REJECTED_ID_LENGTH]


def run_ingestion(conn: sqlite3.Connection, client: Any, pages: int) -> dict[str, Any]:
    """Ejecuta la ingesta. Lanza ExternalAPIError si la API externa falla (tras registrar la ejecución)."""
    run_id = database.start_run(conn, getattr(client, "source", "desconocida"))
    stats = {"pages_fetched": 0, "received": 0, "inserted": 0, "updated": 0, "rejected": 0}
    rejected: list[dict[str, Any]] = []
    seen: set[int] = set()

    try:
        genre_map = client.get_genres()
        for page in range(1, pages + 1):
            payload = client.get_popular_page(page)
            results = payload.get("results")
            if not isinstance(results, list):
                raise ExternalAPIError("la respuesta de la API externa no contiene una lista 'results'")
            stats["pages_fetched"] += 1
            stats["received"] += len(results)

            for raw in results:
                movie, errors = validate_movie(raw, genre_map)
                if movie is None:
                    stats["rejected"] += 1
                    rejected.append({"id": _safe_id(raw.get("id")) if isinstance(raw, dict) else None, "reasons": errors})
                    continue
                if movie["id"] in seen:  # R10
                    stats["rejected"] += 1
                    rejected.append({"id": movie["id"], "reasons": ["R10: id duplicado en la misma ingesta"]})
                    continue
                seen.add(movie["id"])
                if database.upsert_movie(conn, movie):
                    stats["inserted"] += 1
                else:
                    stats["updated"] += 1
            conn.commit()  # confirmación por página

            total_pages = payload.get("total_pages")
            if not results or (isinstance(total_pages, int) and page >= total_pages):
                break
    except ExternalAPIError as exc:
        conn.rollback()
        database.finish_run(conn, run_id, "failed", stats, {"error": str(exc), "rejected": rejected})
        raise

    status = "partial" if stats["rejected"] else "ok"
    database.finish_run(conn, run_id, status, stats, {"rejected": rejected})
    return {
        "run_id": run_id,
        "status": status,
        "source": getattr(client, "source", "desconocida"),
        "pages_requested": pages,
        **stats,
        "rejected_records": rejected[:MAX_REJECTED_IN_REPORT],
    }
