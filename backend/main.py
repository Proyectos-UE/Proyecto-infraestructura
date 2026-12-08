from fastapi import FastAPI
from backend.routes import rutas
import os
from dotenv import load_dotenv
from starlette.middleware.sessions import SessionMiddleware

load_dotenv()

app = FastAPI(title="Movie Recommender API", description="API para consultar películas, realizar búsquedas y ofrecer recomendaciones personalizadas")
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SESSION_SECRET_KEY"]
)

app.include_router(rutas)