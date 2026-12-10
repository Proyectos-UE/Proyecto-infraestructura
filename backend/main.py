import os

from dotenv import load_dotenv
from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from backend.routes import rutas

load_dotenv()

app = FastAPI(
    title="Movie Recommender API",
    description="API para consultar películas, realizar búsquedas, gestionar favoritos "
                "y cargar películas de TMDB en PostgreSQL",
    version="1.0.0",
)

# La cookie de sesión es HttpOnly (Starlette) y SameSite=Lax: el navegador no la envía en
# POST/DELETE iniciados desde otros sitios. Con HTTPS, poner SESSION_HTTPS_ONLY=true en el .env.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SESSION_SECRET_KEY"],
    same_site="lax",
    https_only=os.getenv("SESSION_HTTPS_ONLY", "false").lower() == "true",
)

app.include_router(rutas)
