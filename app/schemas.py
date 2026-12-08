"""Esquemas Pydantic: validación de entrada y contrato de salida (se reflejan en OpenAPI)."""
from typing import Annotated, Any, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

GenreName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]


class _StrictInput(BaseModel):
    """Los cuerpos de entrada rechazan campos desconocidos (-> 422)."""
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------- errores
class ErrorBody(BaseModel):
    code: str = Field(examples=["not_found"])
    message: str = Field(examples=["La película 999 no existe"])
    details: Optional[list[Any]] = None


class ErrorResponse(BaseModel):
    error: ErrorBody


# ------------------------------------------------------------------ películas
class Movie(BaseModel):
    id: int = Field(examples=[101])
    title: str = Field(examples=["Horizonte de Cristal"])
    overview: str
    genres: list[str] = Field(examples=[["Ciencia ficción", "Suspense"]])
    release_date: Optional[str] = Field(default=None, examples=["2021-06-18"])
    vote_average: float = Field(examples=[7.4])
    vote_count: int = Field(examples=[2310])
    popularity: float = Field(examples=[182.5])


class MoviePage(BaseModel):
    total: int
    page: int
    page_size: int
    results: list[Movie]


# ------------------------------------------------------------------- usuarios
class UserCreate(_StrictInput):
    username: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_]{3,30}$")] = Field(
        description="3-30 caracteres: letras, números o guion bajo", examples=["ana_cine"]
    )


class UserCreated(BaseModel):
    id: int
    username: str
    created_at: str
    api_key: str = Field(description="Token Bearer personal. Se muestra UNA sola vez; guárdalo.")


class Preferences(_StrictInput):
    genres: list[GenreName] = Field(default_factory=list, max_length=10, examples=[["Ciencia ficción", "Suspense"]])
    min_rating: float = Field(default=0.0, ge=0, le=10, examples=[6.5])


class FavoriteCreate(_StrictInput):
    movie_id: int = Field(gt=0, examples=[101])


# ------------------------------------------------------------ recomendaciones
class Recommendation(BaseModel):
    movie: Movie
    score: float = Field(description="Similitud con el perfil del usuario (0-1)")


# ------------------------------------------------------------------- ingesta
class IngestRequest(_StrictInput):
    pages: int = Field(default=3, ge=1, le=5, description="Páginas a descargar (20 películas por página)")


class RejectedRecord(BaseModel):
    # El id de un registro rechazado puede ser CUALQUIER cosa que mande la API externa
    # ("abc", un objeto...); el servicio lo sanea a texto para que la respuesta nunca falle.
    id: Optional[Union[int, str]] = Field(default=None, examples=[9001, "abc"])
    reasons: list[str]


class IngestReport(BaseModel):
    run_id: int
    status: str = Field(description="ok | partial (hubo registros rechazados)")
    source: str
    pages_requested: int
    pages_fetched: int
    received: int
    inserted: int
    updated: int
    rejected: int
    rejected_records: list[RejectedRecord]


class IngestRun(BaseModel):
    id: int
    started_at: str
    finished_at: Optional[str] = None
    source: str
    status: str
    pages_fetched: int
    received: int
    inserted: int
    updated: int
    rejected: int
    detail: Optional[Any] = None
