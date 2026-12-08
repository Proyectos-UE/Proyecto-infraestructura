"""Ingesta desde línea de comandos:  python -m app.ingestion --pages 3"""
import argparse
import sys

from app import database
from app.config import ConfigError, get_settings
from app.ingestion.client import ExternalAPIError, TMDBClient
from app.ingestion.service import run_ingestion


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingesta de películas desde la API externa (TMDB o simulada)")
    parser.add_argument("--pages", type=int, default=3, help="páginas a descargar (1-5, 20 películas por página)")
    args = parser.parse_args()
    if not 1 <= args.pages <= 5:
        print("--pages debe estar entre 1 y 5", file=sys.stderr)
        return 2
    try:
        settings = get_settings()
        if not settings.tmdb_api_token:
            print("Falta TMDB_API_TOKEN en el entorno / .env", file=sys.stderr)
            return 2
        database.init_db()
        client = TMDBClient.from_settings(settings)
        conn = database.connect()
        try:
            report = run_ingestion(conn, client, args.pages)
        finally:
            conn.close()
    except ConfigError as exc:
        print(f"Error de configuración: {exc}", file=sys.stderr)
        return 2
    except ExternalAPIError as exc:
        print(f"La ingesta falló: {exc}", file=sys.stderr)
        return 1

    print(f"Ingesta #{report['run_id']} ({report['status']}) desde {report['source']}")
    print(f"  recibidas={report['received']} nuevas={report['inserted']} "
          f"actualizadas={report['updated']} rechazadas={report['rejected']}")
    for item in report["rejected_records"]:
        print(f"  - rechazado id={item['id']}: {'; '.join(item['reasons'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
