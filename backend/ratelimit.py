"""Limitador de peticiones en memoria (ventana deslizante).

Adaptado de app/ratelimit.py de la rama test.

Sin dependencias externas. Es suficiente para una instancia única de la API; si se
desplegasen varias réplicas habría que moverlo a un almacén compartido (p. ej. Redis).
"""
import math
import threading
import time
from collections import defaultdict, deque
from typing import Callable, Optional

_PURGE_THRESHOLD = 10_000   # nº de claves a partir del cual se limpian las inactivas
_PURGE_IDLE_SECONDS = 3600


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window: float) -> Optional[int]:
        """Registra una petición. Devuelve None si se permite o los segundos que faltan para poder reintentar."""
        now = self._clock()
        with self._lock:
            if len(self._hits) > _PURGE_THRESHOLD:
                self._purge(now)
            hits = self._hits[key]
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= limit:
                return max(1, math.ceil(hits[0] + window - now))
            hits.append(now)
            return None

    def _purge(self, now: float) -> None:
        for key in [k for k, q in self._hits.items() if not q or q[-1] <= now - _PURGE_IDLE_SECONDS]:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()
