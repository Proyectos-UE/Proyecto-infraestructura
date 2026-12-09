"""Crea las tablas del proyecto ejecutando schema.sql.

Uso:  python -m backend.db.crear_tablas
Usa IF NOT EXISTS: si las tablas ya existen, no toca nada.
"""
from pathlib import Path

from backend.db.database import get_connection

SCHEMA = Path(__file__).with_name("schema.sql")

if __name__ == "__main__":
    with get_connection() as conn:
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
    print("Tablas comprobadas/creadas: movies, users, favorites")