from pydantic import BaseModel, Field
from datetime import date

class Movie(BaseModel):
    id: int = Field(
        description="Id de la película de TMDB",
        gt=0
    )
    title: str = Field(
        description="Título de la película",
        min_length=1
    )
    overview: str = Field(description="Sinopsis")
    vote_average: float = Field(
        description="Puntuación media de la película",
        ge=0,
        le=10
    )
    poster_path: str | None = Field(
        default=None,
        description="Ruta del póster en TMDB"
    )

class StoredMovie(BaseModel):
    id: int = Field(description="Id de la película de TMDB", gt=0)
    title: str = Field(description="Título de la película", min_length=1)
    overview: str | None = Field(default="", description="Sinopsis")
    vote_average: float | None = Field(
        default=None, description="Puntuación media de la película", ge=0, le=10
    )
    poster_path: str | None = Field(
        default=None,
        description="Ruta del póster en TMDB"
    )
    release_date: date | None = Field(
        default=None, description="Fecha de estreno (solo en películas guardadas en PostgreSQL)"
    )
    popularity: float | None = Field(
        default=None, ge=0, description="Popularidad (solo en películas guardadas en PostgreSQL)"
    )


class IngestSummary(BaseModel):
    recibidas: int = Field(description="Películas recibidas de TMDB", ge=0)
    insertadas: int = Field(description="Películas nuevas guardadas", ge=0)
    duplicadas: int = Field(description="Películas que ya existían", ge=0)
    rechazadas: int = Field(description="Películas rechazadas por la validación", ge=0)


class Message(BaseModel):
    message: str


class ErrorDetail(BaseModel):
    detail: str
