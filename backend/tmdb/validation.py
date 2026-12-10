from datetime import date
import math

def validate_movie(raw):
    """
    Valida una película recibida desde TMDB.

    Devuelve:
        (pelicula_limpia, errores)
    """
    errores = []
    pelicula = {}

    if not isinstance(raw, dict):
        return None, ["El registro debe ser un objeto"]

    movie_id = raw.get("id")

    if isinstance(movie_id, bool):
        errores.append("El ID debe ser un entero positivo")
    elif isinstance(movie_id, int) or isinstance(movie_id, str):
        try:
            movie_id = int(movie_id)
            if movie_id <= 0 or movie_id > 2147483647:
                errores.append("El ID debe estar entre 1 y 2147483647")
            else:
                pelicula["id"] = movie_id
        except (ValueError, TypeError, OverflowError):
            errores.append("El ID debe ser un entero positivo")
    else:
        errores.append("El ID debe ser un entero positivo")

    title = raw.get("title")

    if not isinstance(title, str) or not title.strip():
        errores.append("El título debe ser un texto no vacío")
    elif len(title.strip()) > 255:
        errores.append("El título no puede superar los 255 caracteres")
    else:
        pelicula["title"] = title.strip()

    overview = raw.get("overview")

    if not isinstance(overview, str):
        errores.append("La sinopsis debe ser un texto")
    else:
        pelicula["overview"] = overview.strip()

    vote_average = raw.get("vote_average")

    if isinstance(vote_average, bool):
        errores.append("La puntuación debe ser un número entre 0 y 10")
    else:
        try:
            vote_average = float(vote_average)
            if not math.isfinite(vote_average) or not 0 <= vote_average <= 10:
                errores.append("La puntuación debe ser un número entre 0 y 10")
            else:
                pelicula["vote_average"] = vote_average
        except (ValueError, TypeError, OverflowError):
            errores.append("La puntuación debe ser un número entre 0 y 10")

    poster_path = raw.get("poster_path")

    if poster_path is not None and not isinstance(poster_path, str):
        errores.append("La ruta del cartel debe ser un texto o None")
    else:
        pelicula["poster_path"] = poster_path

    release_date = raw.get("release_date")

    if release_date in (None, ""):
        pelicula["release_date"] = None
    elif not isinstance(release_date, str):
        errores.append("La fecha de estreno debe ser válida o None")
    else:
        try:
            date.fromisoformat(release_date)
            pelicula["release_date"] = release_date
        except ValueError:
            errores.append("La fecha de estreno no es válida")

    popularity = raw.get("popularity")

    if isinstance(popularity, bool):
        errores.append("La popularidad debe ser un número no negativo")
    else:
        try:
            popularity = float(popularity)
            if not math.isfinite(popularity) or popularity < 0:
                errores.append("La popularidad debe ser un número no negativo")
            else:
                pelicula["popularity"] = popularity
        except (ValueError, TypeError, OverflowError):
            errores.append("La popularidad debe ser un número no negativo")

    if errores:
        return None, errores

    return pelicula, []
