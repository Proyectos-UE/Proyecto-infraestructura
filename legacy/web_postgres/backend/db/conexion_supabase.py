import psycopg2
from dotenv import dotenv_values
from pathlib import Path

# Localizar el archivo .env
env_path = Path(__file__).resolve().parents[2] / ".env"

# Obtener las credenciales
config = dotenv_values(env_path)
DATABASE_URL = config.get("DATABASE_URL")


def get_connection():
    if not DATABASE_URL:
        raise ValueError("DATABASE_URL no encontrada en el .env")

    return psycopg2.connect(
        DATABASE_URL,
        sslmode="require",
        connect_timeout=10
    )


# Comprobar la conexión
if __name__ == "__main__":
    try:
        conn = get_connection()
        print("Conexion correcta a Supabase")
        conn.close()

    except Exception as error:
        print("Error de conexion:", error)