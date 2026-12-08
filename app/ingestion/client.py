"""Cliente de la API externa (TMDB real o simulada con mock_tmdb).

- El token viaja solo en la cabecera Authorization; nunca se escribe en logs ni errores.
- Timeout en todas las peticiones.
- Ritmo mínimo entre peticiones (TMDB_MIN_INTERVAL) para no saturar la API externa.
- Reintentos con espera exponencial ante fallos de red, 429 y 5xx (respeta Retry-After).
- Cualquier fallo no recuperable se convierte en ExternalAPIError con un mensaje seguro.
"""
import time
from typing import Any, Callable, Optional

import requests

from app.config import Settings

MAX_BACKOFF_SECONDS = 30.0


class ExternalAPIError(Exception):
    """La API externa no respondió de forma utilizable."""


class TMDBClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        language: str = "es-ES",
        timeout: float = 10.0,
        max_retries: int = 3,
        backoff: float = 0.5,
        min_interval: float = 0.0,
        session: Optional[Any] = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.base_url = base_url.rstrip("/")
        self.language = language
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.min_interval = min_interval
        self.session = session or requests.Session()
        self.sleep = sleep
        self.clock = clock
        self._last_request: Optional[float] = None
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    @classmethod
    def from_settings(cls, settings: Settings) -> "TMDBClient":
        return cls(
            base_url=settings.tmdb_base_url,
            token=settings.tmdb_api_token,
            language=settings.ingest_language,
            timeout=settings.tmdb_timeout,
            max_retries=settings.tmdb_max_retries,
            min_interval=settings.tmdb_min_interval,
        )

    @property
    def source(self) -> str:
        return self.base_url

    def _throttle(self) -> None:
        """Espera lo necesario para respetar el intervalo mínimo entre peticiones."""
        if self.min_interval > 0 and self._last_request is not None:
            wait = self.min_interval - (self.clock() - self._last_request)
            if wait > 0:
                self.sleep(wait)
        self._last_request = self.clock()

    def _get(self, path: str, params: Optional[dict] = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        last_problem = "sin respuesta"
        for attempt in range(self.max_retries + 1):
            delay = min(self.backoff * (2 ** attempt), MAX_BACKOFF_SECONDS)
            self._throttle()
            try:
                response = self.session.get(url, headers=self._headers, params=params, timeout=self.timeout)
            except (requests.Timeout, requests.ConnectionError) as exc:
                last_problem = f"error de red ({type(exc).__name__})"
            else:
                status = response.status_code
                if status == 200:
                    try:
                        data = response.json()
                    except ValueError as exc:
                        raise ExternalAPIError("la API externa devolvió una respuesta que no es JSON") from exc
                    if not isinstance(data, dict):
                        raise ExternalAPIError("la API externa devolvió un JSON con formato inesperado")
                    return data
                if status in (401, 403):
                    raise ExternalAPIError(
                        f"la API externa rechazó las credenciales (HTTP {status}); revisa TMDB_API_TOKEN"
                    )
                if status == 404:
                    raise ExternalAPIError(f"recurso no encontrado en la API externa ({path})")
                if status == 429 or status >= 500:
                    last_problem = f"HTTP {status}"
                    retry_after = response.headers.get("Retry-After") if response.headers else None
                    if retry_after and retry_after.isdigit():
                        delay = min(float(retry_after), MAX_BACKOFF_SECONDS)
                else:
                    raise ExternalAPIError(f"respuesta inesperada de la API externa (HTTP {status})")
            if attempt < self.max_retries:
                self.sleep(delay)
        raise ExternalAPIError(
            f"API externa no disponible tras {self.max_retries + 1} intentos ({last_problem})"
        )

    def get_genres(self) -> dict[int, str]:
        data = self._get("/genre/movie/list", {"language": self.language})
        genres = data.get("genres")
        if not isinstance(genres, list):
            raise ExternalAPIError("lista de géneros con formato inesperado")
        return {
            g["id"]: g["name"]
            for g in genres
            if isinstance(g, dict) and isinstance(g.get("id"), int) and isinstance(g.get("name"), str)
        }

    def get_popular_page(self, page: int) -> dict[str, Any]:
        return self._get("/movie/popular", {"language": self.language, "page": page})
