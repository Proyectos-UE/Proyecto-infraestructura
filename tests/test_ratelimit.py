"""Pruebas del limitador de peticiones (lógica pura, reloj simulado)."""
from app.ratelimit import RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_permite_hasta_el_limite_y_bloquea_despues():
    limiter = RateLimiter(clock=FakeClock())
    assert [limiter.check("ip1", 3, 60) for _ in range(3)] == [None, None, None]
    assert limiter.check("ip1", 3, 60) == 60          # 4ª petición: bloqueada, reintentar en 60 s


def test_retry_after_decrece_con_el_tiempo():
    clock = FakeClock()
    limiter = RateLimiter(clock=clock)
    limiter.check("k", 1, 60)
    clock.now += 45
    assert limiter.check("k", 1, 60) == 15


def test_la_ventana_se_libera():
    clock = FakeClock()
    limiter = RateLimiter(clock=clock)
    for _ in range(2):
        limiter.check("k", 2, 60)
    assert limiter.check("k", 2, 60) is not None
    clock.now += 61
    assert limiter.check("k", 2, 60) is None


def test_claves_independientes():
    limiter = RateLimiter(clock=FakeClock())
    limiter.check("ip1", 1, 60)
    assert limiter.check("ip1", 1, 60) is not None
    assert limiter.check("ip2", 1, 60) is None


def test_reset():
    limiter = RateLimiter(clock=FakeClock())
    limiter.check("k", 1, 60)
    limiter.reset()
    assert limiter.check("k", 1, 60) is None
