"""Capa de acceso a datos (SQLite).

La propuesta inicial contempla PostgreSQL; para que la entrega sea ejecutable
en local sin instalar nada se usa SQLite con SQL estándar y consultas
parametrizadas (nunca se concatenan valores del usuario en el SQL), de modo
que el cambio a PostgreSQL afecta solo a este módulo.
"""
import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

from app.config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS movies (
    id            INTEGER PRIMARY KEY,
    title         TEXT NOT NULL,
    overview      TEXT NOT NULL,
    release_date  TEXT,
    vote_average  REAL NOT NULL CHECK (vote_average BETWEEN 0 AND 10),
    vote_count    INTEGER NOT NULL CHECK (vote_count >= 0),
    popularity    REAL NOT NULL CHECK (popularity >= 0),
    ingested_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS movie_genres (
    movie_id INTEGER NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    genre    TEXT NOT NULL,
    PRIMARY KEY (movie_id, genre)
);
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    api_key_hash  TEXT NOT NULL UNIQUE,
    min_rating    REAL NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_genres (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    genre   TEXT NOT NULL,
    PRIMARY KEY (user_id, genre)
);
CREATE TABLE IF NOT EXISTS favorites (
    user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    movie_id INTEGER NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    added_at TEXT NOT NULL,
    PRIMARY KEY (user_id, movie_id)
);
CREATE TABLE IF NOT EXISTS ingestion_runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    source         TEXT NOT NULL,
    status         TEXT NOT NULL,
    pages_fetched  INTEGER NOT NULL DEFAULT 0,
    received       INTEGER NOT NULL DEFAULT 0,
    inserted       INTEGER NOT NULL DEFAULT 0,
    updated        INTEGER NOT NULL DEFAULT 0,
    rejected       INTEGER NOT NULL DEFAULT 0,
    detail         TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    path = get_settings().database_path
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    # check_same_thread=False: FastAPI puede ejecutar la dependencia y el endpoint
    # en hilos distintos; cada petición usa su propia conexión de forma secuencial.
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> Iterator[sqlite3.Connection]:
    """Dependencia de FastAPI: una conexión por petición. Cada función de escritura hace su commit."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


# ----------------------------------------------------------------- películas
def _genres_map(conn: sqlite3.Connection) -> dict[int, list[str]]:
    result: dict[int, list[str]] = {}
    for row in conn.execute("SELECT movie_id, genre FROM movie_genres ORDER BY genre"):
        result.setdefault(row["movie_id"], []).append(row["genre"])
    return result


def _movie_dict(row: sqlite3.Row, genres: dict[int, list[str]]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "overview": row["overview"],
        "genres": genres.get(row["id"], []),
        "release_date": row["release_date"],
        "vote_average": row["vote_average"],
        "vote_count": row["vote_count"],
        "popularity": row["popularity"],
    }


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def upsert_movie(conn: sqlite3.Connection, movie: dict[str, Any]) -> bool:
    """Inserta o actualiza una película ya validada. Devuelve True si era nueva.

    No hace commit: lo hace quien llama (la ingesta confirma por páginas).
    """
    existed = conn.execute("SELECT 1 FROM movies WHERE id = ?", (movie["id"],)).fetchone() is not None
    conn.execute(
        """
        INSERT INTO movies (id, title, overview, release_date, vote_average, vote_count, popularity, ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            title = excluded.title, overview = excluded.overview,
            release_date = excluded.release_date, vote_average = excluded.vote_average,
            vote_count = excluded.vote_count, popularity = excluded.popularity,
            ingested_at = excluded.ingested_at
        """,
        (
            movie["id"], movie["title"], movie["overview"], movie["release_date"],
            movie["vote_average"], movie["vote_count"], movie["popularity"], now_iso(),
        ),
    )
    conn.execute("DELETE FROM movie_genres WHERE movie_id = ?", (movie["id"],))
    conn.executemany(
        "INSERT INTO movie_genres (movie_id, genre) VALUES (?, ?)",
        [(movie["id"], g) for g in movie["genres"]],
    )
    return not existed


def get_movie(conn: sqlite3.Connection, movie_id: int) -> Optional[dict[str, Any]]:
    row = conn.execute("SELECT * FROM movies WHERE id = ?", (movie_id,)).fetchone()
    if row is None:
        return None
    genres = [
        r["genre"]
        for r in conn.execute("SELECT genre FROM movie_genres WHERE movie_id = ? ORDER BY genre", (movie_id,))
    ]
    return _movie_dict(row, {movie_id: genres})


def all_movies(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    genres = _genres_map(conn)
    rows = conn.execute("SELECT * FROM movies ORDER BY id").fetchall()
    return [_movie_dict(r, genres) for r in rows]


def search_movies(
    conn: sqlite3.Connection,
    q: Optional[str],
    genre: Optional[str],
    min_rating: Optional[float],
    page: int,
    page_size: int,
) -> tuple[int, list[dict[str, Any]]]:
    where: list[str] = []
    params: list[Any] = []
    if q:
        where.append("m.title LIKE ? ESCAPE '\\'")
        params.append(f"%{_escape_like(q)}%")
    if genre:
        where.append(
            "EXISTS (SELECT 1 FROM movie_genres g WHERE g.movie_id = m.id AND g.genre = ? COLLATE NOCASE)"
        )
        params.append(genre)
    if min_rating is not None:
        where.append("m.vote_average >= ?")
        params.append(min_rating)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM movies m {clause}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT m.* FROM movies m {clause} ORDER BY m.popularity DESC, m.id ASC LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    genres = _genres_map(conn)
    return total, [_movie_dict(r, genres) for r in rows]


def list_genres(conn: sqlite3.Connection) -> list[str]:
    return [r["genre"] for r in conn.execute("SELECT DISTINCT genre FROM movie_genres ORDER BY genre")]


def count_movies(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]


# ------------------------------------------------------------------ usuarios
def create_user(conn: sqlite3.Connection, username: str, api_key_hash: str) -> dict[str, Any]:
    """Lanza sqlite3.IntegrityError si el nombre de usuario ya existe."""
    created = now_iso()
    cur = conn.execute(
        "INSERT INTO users (username, api_key_hash, created_at) VALUES (?, ?, ?)",
        (username, api_key_hash, created),
    )
    conn.commit()
    return {"id": cur.lastrowid, "username": username, "created_at": created}


def get_user_by_key_hash(conn: sqlite3.Connection, key_hash: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM users WHERE api_key_hash = ?", (key_hash,)).fetchone()


def get_preferences(conn: sqlite3.Connection, user_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT min_rating FROM users WHERE id = ?", (user_id,)).fetchone()
    genres = [r["genre"] for r in conn.execute(
        "SELECT genre FROM user_genres WHERE user_id = ? ORDER BY genre", (user_id,))]
    return {"genres": genres, "min_rating": row["min_rating"] if row else 0.0}


def set_preferences(conn: sqlite3.Connection, user_id: int, genres: list[str], min_rating: float) -> None:
    conn.execute("UPDATE users SET min_rating = ? WHERE id = ?", (min_rating, user_id))
    conn.execute("DELETE FROM user_genres WHERE user_id = ?", (user_id,))
    conn.executemany(
        "INSERT INTO user_genres (user_id, genre) VALUES (?, ?)", [(user_id, g) for g in genres]
    )
    conn.commit()


# ------------------------------------------------------------------ favoritas
def add_favorite(conn: sqlite3.Connection, user_id: int, movie_id: int) -> bool:
    """True si se añadió; False si ya estaba."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO favorites (user_id, movie_id, added_at) VALUES (?, ?, ?)",
        (user_id, movie_id, now_iso()),
    )
    conn.commit()
    return cur.rowcount == 1


def remove_favorite(conn: sqlite3.Connection, user_id: int, movie_id: int) -> bool:
    cur = conn.execute("DELETE FROM favorites WHERE user_id = ? AND movie_id = ?", (user_id, movie_id))
    conn.commit()
    return cur.rowcount == 1


def favorite_ids(conn: sqlite3.Connection, user_id: int) -> list[int]:
    return [r["movie_id"] for r in conn.execute(
        "SELECT movie_id FROM favorites WHERE user_id = ? ORDER BY added_at, movie_id", (user_id,))]


def favorite_movies(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    ids = favorite_ids(conn, user_id)
    wanted = set(ids)
    movies = {m["id"]: m for m in all_movies(conn) if m["id"] in wanted}
    return [movies[i] for i in ids if i in movies]


# ------------------------------------------------------------------- ingestas
def start_run(conn: sqlite3.Connection, source: str) -> int:
    cur = conn.execute(
        "INSERT INTO ingestion_runs (started_at, source, status) VALUES (?, ?, 'running')",
        (now_iso(), source),
    )
    conn.commit()
    return cur.lastrowid


def finish_run(conn: sqlite3.Connection, run_id: int, status: str, stats: dict[str, int], detail: Any) -> None:
    conn.execute(
        """UPDATE ingestion_runs SET finished_at = ?, status = ?, pages_fetched = ?, received = ?,
           inserted = ?, updated = ?, rejected = ?, detail = ? WHERE id = ?""",
        (
            now_iso(), status, stats["pages_fetched"], stats["received"], stats["inserted"],
            stats["updated"], stats["rejected"], json.dumps(detail, ensure_ascii=False), run_id,
        ),
    )
    conn.commit()


def list_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM ingestion_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["detail"] = json.loads(item["detail"]) if item["detail"] else None
        result.append(item)
    return result
