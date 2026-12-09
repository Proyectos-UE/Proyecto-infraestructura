from backend.db.database import get_connection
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
