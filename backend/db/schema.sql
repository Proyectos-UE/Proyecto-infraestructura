-- Esquema de la base de datos del Movie Recommender (PostgreSQL / Supabase).
-- Es idempotente: se puede ejecutar varias veces sin borrar ni duplicar nada.
-- Orden: movies y users primero, porque favorites depende de las dos.

CREATE TABLE IF NOT EXISTS movies (
    id            INTEGER PRIMARY KEY,           -- id de TMDB
    title         VARCHAR(255) NOT NULL,
    overview      TEXT,
    vote_average  DECIMAL(4,2),
    poster_path   TEXT,
    release_date  DATE,
    popularity    FLOAT
);

CREATE TABLE IF NOT EXISTS users (
    id             SERIAL PRIMARY KEY,
    email          VARCHAR(255) UNIQUE NOT NULL,
    password_hash  TEXT NOT NULL,                -- nunca la contraseña en claro
    role           VARCHAR(20) NOT NULL DEFAULT 'user',
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK (role IN ('user', 'admin'))
);

CREATE TABLE IF NOT EXISTS favorites (
    user_id     INTEGER NOT NULL,
    movie_id    INTEGER NOT NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, movie_id),             -- una película solo una vez por usuario
    FOREIGN KEY (user_id)  REFERENCES users(id)  ON DELETE CASCADE,
    FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE
);