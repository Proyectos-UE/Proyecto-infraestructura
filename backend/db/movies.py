from psycopg.rows import dict_row

from backend.db.database import get_connection


def get_stored_movies(limit=20, offset=0):
    """Películas guardadas en PostgreSQL, las más populares primero."""

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT id, title, overview, vote_average::float AS vote_average,
                       poster_path, release_date, popularity
                FROM movies
                ORDER BY popularity DESC NULLS LAST, id
                LIMIT %s OFFSET %s;
            """, (limit, offset))

            return cursor.fetchall()
