"""Comprobador de la conexión a Supabase.

Usa la misma conexión que el resto de la app (database.get_connection),
así no hay dos formas distintas de conectarse.
Uso:  python -m backend.db.conexion_supabase
"""
from backend.db.database import get_connection

if __name__ == "__main__":
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1")
        print("Conexion correcta a Supabase")
    except Exception as error:
        print("Error de conexion:", type(error).__name__)