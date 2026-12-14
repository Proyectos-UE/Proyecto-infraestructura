from backend.db.database import get_connection
import psycopg
from psycopg.rows import dict_row


def get_favorites(user_id):

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT movies.*
                FROM favorites
                JOIN movies
                    ON favorites.movie_id = movies.id
                WHERE favorites.user_id = %s;
            """, (user_id,))

            return cursor.fetchall()
        
def add_favorite(user_id, movie_id):

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:

                cursor.execute("""
                    SELECT id FROM movies
                    WHERE id = %s;
                """, (movie_id,))

                if cursor.fetchone() is None:
                    return None

                cursor.execute("""
                    INSERT INTO favorites (user_id, movie_id)
                    VALUES (%s, %s)
                    ON CONFLICT (user_id, movie_id) DO NOTHING;
                """, (user_id, movie_id))

                return cursor.rowcount > 0

    except (psycopg.Error, RuntimeError) as error:
        print("ERROR EN FAVORITOS:", error)
        print("TIPO DE ERROR:", type(error).__name__)
        raise

def delete_favorite(user_id, movie_id):

    with get_connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute("""
                DELETE FROM favorites
                WHERE user_id = %s AND movie_id = %s;
            """, (user_id, movie_id))

            return cursor.rowcount > 0
