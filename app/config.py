"""Configuración de la aplicación.

Todos los secretos se leen de variables de entorno (o de un fichero .env que
NO se sube al repositorio). No existe ningún valor por defecto para los
secretos: si falta alguno, la aplicación se niega a arrancar (fail-fast).
"""
import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()  # no sobrescribe variables ya definidas en el entorno

MIN_ADMIN_KEY_LENGTH = 16


class ConfigError(RuntimeError):
    """Configuración ausente o insegura."""


@dataclass(frozen=True)
class Settings:
    # repr=False evita que los secretos acaben en logs o trazas
    admin_api_key: str = field(repr=False)
    tmdb_api_token: str = field(repr=False)
    tmdb_base_url: str
    database_path: str
    tmdb_timeout: float
    tmdb_max_retries: int
    tmdb_min_interval: float
    ingest_language: str
    rate_limit_general: int
    rate_limit_user_creation: int
    rate_limit_ingest: int
    database_url: str = field(default="", repr=False)


def get_settings() -> Settings:
    """Lee la configuración del entorno en cada llamada (barato y fácil de testear)."""
    admin_key = os.getenv("ADMIN_API_KEY", "").strip()
    if len(admin_key) < MIN_ADMIN_KEY_LENGTH or admin_key.upper().startswith("REEMPLAZAR"):
        raise ConfigError(
            "ADMIN_API_KEY no está definida, es demasiado corta (mínimo "
            f"{MIN_ADMIN_KEY_LENGTH} caracteres) o es el valor de ejemplo. "
            "Defínela en el fichero .env (ver .env.example)."
        )
    try:
        timeout = float(os.getenv("TMDB_TIMEOUT", "10"))
        retries = int(os.getenv("TMDB_MAX_RETRIES", "3"))
        min_interval = float(os.getenv("TMDB_MIN_INTERVAL", "0.25"))
        rate_general = int(os.getenv("RATE_LIMIT_GENERAL", "120"))
        rate_users = int(os.getenv("RATE_LIMIT_USER_CREATION", "5"))
        rate_ingest = int(os.getenv("RATE_LIMIT_INGEST", "10"))
    except ValueError as exc:
        raise ConfigError("TMDB_* y RATE_LIMIT_* deben ser numéricos") from exc
    if timeout <= 0 or retries < 0 or min_interval < 0:
        raise ConfigError("TMDB_TIMEOUT debe ser > 0; TMDB_MAX_RETRIES y TMDB_MIN_INTERVAL >= 0")
    if min(rate_general, rate_users, rate_ingest) < 0:
        raise ConfigError("RATE_LIMIT_* deben ser >= 0 (0 desactiva ese límite)")

    return Settings(
        admin_api_key=admin_key,
        tmdb_api_token=os.getenv("TMDB_API_TOKEN", "").strip(),
        tmdb_base_url=os.getenv("TMDB_BASE_URL", "http://127.0.0.1:9000/3").rstrip("/"),
        database_path=os.getenv("DATABASE_PATH", "data/movies.db"),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        tmdb_timeout=timeout,
        tmdb_max_retries=retries,
        tmdb_min_interval=min_interval,
        ingest_language=os.getenv("INGEST_LANGUAGE", "es-ES"),
        rate_limit_general=rate_general,
        rate_limit_user_creation=rate_users,
        rate_limit_ingest=rate_ingest,
    )
