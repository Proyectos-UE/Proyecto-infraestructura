from backend.tmdb.api import get_movies
from backend.tmdb.validation import validate_movie
from backend.db.database import get_connection

class TMDBResponseError(Exception):
    pass

def ingest_movies(pages=1):
    """
    Descarga películas de TMDB, las valida y las guarda en PostgreSQL.
    """
    recibidas = 0
    insertadas = 0
    duplicadas = 0
    rechazadas = 0

    for page in range(1, pages + 1):
        datos = get_movies(page=page)

        if not isinstance(datos, dict):
            raise TMDBResponseError(
                f"No se ha podido obtener la página {page} de TMDB"
            )

        if not isinstance(datos.get("results"), list):
            raise TMDBResponseError(
                f"Respuesta inválida en la página {page}"
            )

        peliculas = datos["results"]

        try:
            with get_connection() as conexion:
                with conexion.cursor() as cursor:

                    for raw in peliculas:
                        recibidas += 1

                        pelicula, errores = validate_movie(raw)

                        if errores:
                            rechazadas += 1
                            movie_id = raw.get("id") if isinstance(raw, dict) else None
                            print(f"Película rechazada (ID: {movie_id}): {errores}")
                            continue

                        cursor.execute(
                            """
                            INSERT INTO movies (
                                id,
                                title,
                                overview,
                                vote_average,
                                poster_path,
                                release_date,
                                popularity
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (id) DO NOTHING
                            RETURNING id
                            """,
                            (
                                pelicula["id"],
                                pelicula["title"],
                                pelicula["overview"],
                                pelicula["vote_average"],
                                pelicula["poster_path"],
                                pelicula["release_date"],
                                pelicula["popularity"]
                            )
                        )

                        resultado = cursor.fetchone()

                        if resultado:
                            insertadas += 1
                        else:
                            duplicadas += 1

        except Exception as error:
            print(
                f"Error procesando la página {page}: "
                f"{type(error).__name__}"
            )
            raise

        print(f"Página {page} procesada correctamente.")

    resumen = {
        "recibidas": recibidas,
        "insertadas": insertadas,
        "duplicadas": duplicadas,
        "rechazadas": rechazadas
    }

    print("\nResumen de ingesta:")
    print(resumen)

    return resumen
