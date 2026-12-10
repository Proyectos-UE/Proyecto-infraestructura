import os

import psycopg
from dotenv import load_dotenv

load_dotenv()


def get_connection():
    """Conexión a PostgreSQL (Supabase) usando DATABASE_URL del .env."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL no está configurada en el .env")
    return psycopg.connect(url, connect_timeout=10, sslmode="require")