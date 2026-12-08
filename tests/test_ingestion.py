"""Pruebas del proceso de ingesta completo (API simulada -> validación -> BD)."""
import pytest

from app import database
from app.ingestion.client import ExternalAPIError
from app.ingestion.service import run_ingestion
from tests.fakes import FailingClient, MockTMDBClient


def test_ingesta_completa_con_rechazos(db):
    report = run_ingestion(db, MockTMDBClient(), pages=3)
    assert report["received"] == 44
    assert report["inserted"] == 36            # películas válidas únicas
    assert report["updated"] == 0
    assert report["rejected"] == 8             # 7 inválidas (incluye id "abc") + 1 duplicada
    assert report["status"] == "partial"
    assert database.count_movies(db) == 36
    assert "abc" in [r["id"] for r in report["rejected_records"]]   # caso reportado por el profesor
    reasons = " ".join(" ".join(r["reasons"]) for r in report["rejected_records"])
    for rule in ("R2", "R3", "R4", "R5", "R6", "R9", "R10"):
        assert rule in reasons


def test_ingesta_es_idempotente(db):
    run_ingestion(db, MockTMDBClient(), pages=3)
    second = run_ingestion(db, MockTMDBClient(), pages=3)
    assert second["inserted"] == 0 and second["updated"] == 36
    assert database.count_movies(db) == 36


def test_se_detiene_en_la_ultima_pagina(db):
    report = run_ingestion(db, MockTMDBClient(), pages=5)
    assert report["pages_fetched"] == 3        # total_pages=3 aunque se pidieran 5


def test_fallo_a_mitad_conserva_lo_cargado_y_lo_registra(db):
    with pytest.raises(ExternalAPIError):
        run_ingestion(db, FailingClient(), pages=3)
    assert database.count_movies(db) > 0       # la página 1 quedó confirmada
    run = database.list_runs(db)[0]
    assert run["status"] == "failed" and "503" in run["detail"]["error"]


def test_las_ejecuciones_quedan_auditadas(db):
    run_ingestion(db, MockTMDBClient(), pages=1)
    run_ingestion(db, MockTMDBClient(), pages=1)
    runs = database.list_runs(db)
    assert len(runs) == 2 and runs[0]["id"] > runs[1]["id"]


def test_generos_se_guardan_como_nombres(db):
    run_ingestion(db, MockTMDBClient(), pages=1)
    assert "Ciencia ficción" in database.list_genres(db)


class WeirdIdsClient(MockTMDBClient):
    """API externa que envía identificadores de todo tipo (el caso límite de la corrección 1)."""
    WEIRD = ["abc", None, [1, 2], {"a": 1}, 10**30, 1.5, True, "x" * 500, -7]

    def get_popular_page(self, page):
        base = {"title": "Algo", "overview": "Una sinopsis suficientemente larga para ser válida.",
                "genre_ids": [18], "release_date": "2020-01-01",
                "vote_average": 5.0, "vote_count": 1, "popularity": 1.0}
        results = [dict(base, id=value) for value in self.WEIRD] + [{"title": "sin id"}, "no soy un objeto", 42, None]
        return {"page": 1, "results": results, "total_pages": 1}


def test_ids_raros_nunca_rompen_el_informe(db):
    import json
    report = run_ingestion(db, WeirdIdsClient(), pages=1)
    assert report["inserted"] == 0 and report["rejected"] == len(WeirdIdsClient.WEIRD) + 4
    for item in report["rejected_records"]:
        assert item["id"] is None or isinstance(item["id"], (int, str))   # lo que admite RejectedRecord
        assert not isinstance(item["id"], bool)
        assert isinstance(item["id"], int) or item["id"] is None or len(item["id"]) <= 60
    json.dumps(report)                                  # serializable a JSON
    run = database.list_runs(db)[0]                     # y el historial guardado también
    assert run["rejected"] == report["rejected"]
