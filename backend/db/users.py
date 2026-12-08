from backend.db.database import get_connection
from pwdlib import PasswordHash

password_hasher = PasswordHash.recommended()


def register_user(email, password):

    hashed_password = password_hasher.hash(password)

    with get_connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute("""
                INSERT INTO users (email, password_hash)
                VALUES (%s, %s)
                ON CONFLICT (email) DO NOTHING
                RETURNING id;
            """, (email, hashed_password))

            return cursor.fetchone() is not None


def authenticate_user(email, password):

    with get_connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute("""
                SELECT id, password_hash
                FROM users
                WHERE email = %s;
            """, (email,))

            user = cursor.fetchone()

    if user is None:
        return None

    if password_hasher.verify(password, user[1]):
        return user[0]

    return None