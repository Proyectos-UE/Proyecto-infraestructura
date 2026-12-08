# Movie Recommender API — Entrega 2

Proyecto de **Infraestructura y Computación en la Nube**: API de recomendación de películas basada en datos de TMDB.
Integrantes: Andrea Belaunzaran, Iñigo Erce, Ashley Harris, Anastasia Lagüera.
Esta entrega incorpora: API con recursos coherentes, documentación OpenAPI, validación, errores controlados,
autenticación y autorización, gestión segura de secretos y un **proceso de ingesta** que consume una API externa
(TMDB real o simulada), con **límite de peticiones** y pruebas de integración HTTP de extremo a extremo.

> **Versión corregida tras la revisión del profesor.** Los 5 puntos de la revisión y cómo se han resuelto están en la
> sección [8](#8-correcciones-de-la-revisión-y-cambios). El fichero `.env` de entrega va incluido en el zip.

## 1. Qué hay en el proyecto

```
app/
  main.py            API FastAPI, manejadores de errores, /health
  config.py          configuración y secretos desde variables de entorno (fail-fast)
  security.py        autenticación Bearer + autorización (admin / dueño del recurso)
  ratelimit.py       limitador de peticiones en memoria (ventana deslizante)
  limits.py          dependencias que aplican los límites (429 + Retry-After)
  openapi_responses.py  errores documentados en OpenAPI por operación
  schemas.py         esquemas Pydantic (validación de entrada, contrato de salida)
  database.py        acceso a datos (SQLite y PostgreSQL, SQL parametrizado)
  recommender.py     recomendador por contenido (TF-IDF + coseno)
  routers/           movies.py · users.py · admin.py
  ingestion/         client.py (API externa) · validation.py (reglas) · service.py (proceso) · __main__.py (CLI)
mock_tmdb/           API EXTERNA SIMULADA (mismo contrato que TMDB v3), proceso independiente
tests/               pruebas: correctos, inválidos, no autorizados, límites, integración HTTP, TMDB real (opcional)
requests.http        peticiones de ejemplo (extensión REST Client de VS Code)
.env                 configuración de ENTREGA lista para ejecutar (claves solo de entrega; no va a Git)
.env.example         plantilla de configuración con todas las variables
```

## 2. Instalación (Python 3.10 o superior)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

**Configuración:** el zip ya incluye un fichero **`.env` listo para usar** (no hace falta copiar ni editar nada).
Contiene la `ADMIN_API_KEY` de la entrega y apunta a la API externa simulada. Esas claves se generaron solo para esta
entrega y para el simulador: **no hay ningún token real de TMDB** en el fichero.

Para usarlo con claves propias (o si el `.env` no está), copia la plantilla y rellénala:

```bash
cp .env.example .env               # Windows: copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"   # genera una ADMIN_API_KEY
```

> **La aplicación no arranca** si `ADMIN_API_KEY` falta, es corta o sigue siendo el valor de ejemplo.
> No hay ningún secreto por defecto en el código, y `.env` está en `.gitignore`: se entrega en el zip, **no se sube a Git**.

Variables de configuración (todas en `.env.example`):

| Variable | Defecto | Descripción |
|---|---|---|
| `ADMIN_API_KEY` | *(obligatoria)* | token del administrador, mínimo 16 caracteres |
| `TMDB_BASE_URL` / `TMDB_API_TOKEN` | simulador local | API externa (simulada o TMDB real) |
| `TMDB_TIMEOUT` / `TMDB_MAX_RETRIES` | 10 s / 3 | timeout y reintentos con la API externa |
| `TMDB_MIN_INTERVAL` | 0.25 s | pausa mínima entre peticiones a la API externa |
| `RATE_LIMIT_GENERAL` | 120 | peticiones por minuto y por IP (toda la API) |
| `RATE_LIMIT_USER_CREATION` | 5 | altas de usuario por hora y por IP |
| `RATE_LIMIT_INGEST` | 10 | ingestas por hora |
| `DATABASE_PATH` | `data/movies.db` | fichero SQLite |
| `DATABASE_URL` | — | URL de conexión PostgreSQL; si se configura, tiene prioridad sobre `DATABASE_PATH` |

## 3. Ejecución local (3 terminales)

**Terminal 1 — API externa simulada** (puerto 9000):

```bash
uvicorn mock_tmdb.server:app --port 9000
```

**Terminal 2 — nuestra API** (puerto 8000):

```bash
uvicorn app.main:app --reload
```

Documentación interactiva (OpenAPI/Swagger): <http://127.0.0.1:8000/docs> · esquema: `/openapi.json`.
En Swagger, pulsa **Authorize** e introduce el token Bearer para probar los endpoints protegidos.

**Terminal 3 — ingesta** (ver sección 5), por ejemplo:

```bash
python -m app.ingestion --pages 3
```

## 4. API: recursos, endpoints y permisos

| Método y ruta | Acceso | Descripción |
|---|---|---|
| `GET /health` | público | Estado del servicio y nº de películas |
| `GET /movies` | público | Buscar: `q`, `genre`, `min_rating`, `page`, `page_size` |
| `GET /movies/{movie_id}` | público | Detalle de película (404 si no existe) |
| `GET /genres` | público | Géneros disponibles |
| `POST /users` | público | Crea usuario; devuelve su `api_key` **una sola vez** |
| `GET/PUT /users/{id}/preferences` | dueño | Géneros preferidos y nota mínima |
| `GET/POST /users/{id}/favorites` | dueño | Listar / marcar favorita (`{"movie_id": 101}`) |
| `DELETE /users/{id}/favorites/{movie_id}` | dueño | Quitar favorita (204) |
| `GET /users/{id}/recommendations` | dueño | Recomendaciones (`limit` 1-50) |
| `POST /admin/ingest` | admin | Ejecuta la ingesta (`{"pages": 1-5}`) |
| `GET /admin/ingest/runs` | admin | Historial de ingestas |

### Autenticación y autorización

- Cabecera `Authorization: Bearer <token>`.
- **Admin:** token = `ADMIN_API_KEY` (del `.env`). Solo puede usar `/admin/...`.
- **Usuario:** token = `api_key` devuelta por `POST /users`. En la base de datos solo se guarda su **hash SHA-256**
  (la clave en claro no se puede recuperar). Cada usuario solo accede a **sus** recursos `/users/{su_id}/...`.
- Códigos: **401** sin token o token inválido (con `WWW-Authenticate: Bearer`) · **403** token válido pero sin permiso
  (otro usuario, o un usuario normal en `/admin`).
- La comparación de la clave de admin es de tiempo constante (`hmac.compare_digest`).

### Errores controlados

Todas las respuestas de error tienen el mismo formato:

```json
{"error": {"code": "validation_error", "message": "Los datos enviados no son válidos",
           "details": [{"field": "body.username", "message": "...", "type": "string_pattern_mismatch"}]}}
```

| Código HTTP | `code` | Cuándo |
|---|---|---|
| 401 | `not_authenticated` | falta token o es inválido |
| 403 | `forbidden` | sin permiso sobre el recurso |
| 404 | `not_found` | película inexistente, favorita que no estaba, ruta inexistente |
| 409 | `conflict` / `no_favorites` / `empty_catalog` | usuario o favorita duplicados; recomendar sin favoritas o con catálogo vacío |
| 422 | `validation_error` | parámetros o cuerpo inválidos (también campos desconocidos) |
| 429 | `rate_limit_exceeded` | se superó un límite de peticiones (cabecera `Retry-After` con los segundos de espera) |
| 502 | `external_api_error` | falla la API externa durante la ingesta |
| 503 | `ingestion_not_configured` | falta `TMDB_API_TOKEN` |
| 500 | `internal_error` | error inesperado (el detalle va al log, nunca al cliente) |

**OpenAPI coherente con la realidad:** cada operación documenta *solo* los errores que puede devolver
(p. ej. `POST /users` → 201, 409, 422, 429, y **no** 401/403 porque es público; `POST /favorites` → 401, 403, 404, 409, 422;
`POST /admin/ingest` → 401, 403, 422, 502, 503). Todas incluyen 429 por el límite general. Un test lo comprueba
(`test_openapi_documenta_los_errores_de_cada_operacion`).

### Límites de peticiones (anti-abuso)

| Límite | Dónde | Por defecto | Por qué |
|---|---|---|---|
| General | toda la API, por IP | 120 / minuto | frenar ráfagas y bots |
| Creación de usuarios | `POST /users` (público), por IP | 5 / hora | es el único endpoint que cualquiera puede llamar para crear datos; los intentos inválidos también cuentan |
| Ingesta | `POST /admin/ingest` | 10 / hora | cada ingesta llama a la API externa; protege su cuota |
| Ritmo hacia la API externa | cliente HTTP | 0,25 s entre peticiones | no saturar TMDB; además respeta `Retry-After` en 429 |

Al superar un límite: `429` con `{"error": {"code": "rate_limit_exceeded", ...}}` y la cabecera `Retry-After`.
Las peticiones sin autenticar a `/admin/ingest` se rechazan (401) **antes** de contar para el límite de ingesta, así que
un anónimo no puede agotar el cupo del administrador. Poniendo una variable `RATE_LIMIT_*` a `0` se desactiva ese límite.
Es un limitador en memoria (suficiente para una sola instancia; con varias réplicas habría que compartir el contador).

## 5. Proceso de ingesta (reproducible)

**Flujo:** API externa (TMDB) → cliente HTTP con timeout y reintentos → **validación por reglas** → upsert en la base de datos → informe + registro de auditoría.

### Reproducir con la API simulada (sin cuenta, sin internet)

1. Deja `.env` como en `.env.example` (`TMDB_BASE_URL=http://127.0.0.1:9000/3`, `TMDB_API_TOKEN=mock-token-local`).
2. Arranca el simulador: `uvicorn mock_tmdb.server:app --port 9000`.
3. Ejecuta la ingesta por **una** de estas dos vías:

```bash
# a) línea de comandos
python -m app.ingestion --pages 3

# b) endpoint de administración (con la API arrancada)
curl -X POST http://127.0.0.1:8000/admin/ingest \
     -H "Authorization: Bearer $ADMIN_API_KEY" -H "Content-Type: application/json" -d '{"pages": 3}'
```

Resultado esperado con el simulador (44 registros: 36 válidos y 8 rechazados a propósito, incluido un `"id": "abc"`):

```
Ingesta #1 (partial) desde http://127.0.0.1:9000/3
  recibidas=44 nuevas=36 actualizadas=0 rechazadas=8
  - rechazado id=9001: R3: title vacío o ausente
  - rechazado id=abc: R2: id debe ser un entero positivo
  - rechazado id=9002: R6: vote_average debe ser un número entre 0 y 10
  - rechazado id=9003: R5: release_date no es una fecha real
  - rechazado id=9004: R4: overview ausente o con menos de 20 caracteres
  - rechazado id=None: R2: id debe ser un entero positivo
  - rechazado id=9006: R9: genre_ids debe ser una lista de enteros
  - rechazado id=124: R10: id duplicado en la misma ingesta
```

Si repites la ingesta, las 36 películas pasan a `actualizadas` y `nuevas=0` (**idempotente**).

### Usar TMDB real

Crea una cuenta en <https://www.themoviedb.org>, copia tu *API Read Access Token* y en `.env` pon
`TMDB_BASE_URL=https://api.themoviedb.org/3` y `TMDB_API_TOKEN=<tu token>`. No hace falta arrancar el simulador.
(Si lo haces, no incluyas ese `.env` con token real en el zip.)

Hay una **prueba de contrato contra TMDB real** (`tests/test_real_tmdb.py`) que comprueba que el formato real de TMDB
cumple lo que espera nuestra ingesta y que la ingesta completa funciona con datos reales. Es opcional (necesita red y un
token propio), por eso se omite si no defines `TMDB_REAL_TOKEN`:

```powershell
$env:TMDB_REAL_TOKEN="<tu API Read Access Token>"; pytest -m real_tmdb -v      # PowerShell
```
```bash
TMDB_REAL_TOKEN=<tu token> pytest -m real_tmdb -v                               # Bash
```

### Reglas de validación

| Regla | Condición | Si no se cumple |
|---|---|---|
| R1 | el registro es un objeto JSON | rechazado |
| R2 | `id` entero entre 1 y 2^63-1 (`"abc"`, `null`, listas, floats... se rechazan) | rechazado, **sin errores en la respuesta** (el `id` se devuelve como texto saneado) |
| R3 | `title` no vacío, ≤ 300 caracteres | rechazado |
| R4 | `overview` de al menos 20 caracteres (el recomendador se apoya en la sinopsis) | rechazado |
| R5 | `release_date` vacía o fecha real `AAAA-MM-DD` | rechazado |
| R6 | `vote_average` número entre 0 y 10 | rechazado |
| R7 | `vote_count` entero entre 0 y 2^63-1 | rechazado |
| R8 | `popularity` número finito ≥ 0 (sin NaN ni infinito) | rechazado |
| R9 | `genre_ids` lista de enteros (ids desconocidos se descartan) | rechazado |
| R10 | un `id` no puede repetirse en la misma ingesta | el duplicado se rechaza |

Un registro rechazado **no detiene** la ingesta. Textos normalizados (espacios colapsados).

### Garantías del proceso

- **Idempotente** (upsert por `id`), **confirma por página** y, si la API externa cae a mitad, lo ya cargado se conserva.
- **Reintentos** con espera exponencial ante fallos de red, 429 y 5xx (respeta `Retry-After`); **timeout** en cada petición.
- 401/403 de la API externa no se reintentan y el mensaje nunca incluye el token.
- Cada ejecución queda registrada en la tabla `ingestion_runs` (consultable en `GET /admin/ingest/runs`).
- Límite de 1-5 páginas por ejecución (20 películas por página) y pausa mínima entre peticiones a la API externa.
- **Un registro rechazado nunca rompe la respuesta:** el `id` de los rechazados se sanea (entero se conserva; cualquier otra cosa
  pasa a texto corto), de modo que `POST /admin/ingest` devuelve 200 con el informe aunque la API externa envíe basura.

## 6. Ejemplos de peticiones (flujo completo)

> Con la API y el simulador arrancados y la ingesta hecha. En PowerShell usa `curl.exe` (no `curl`) o,
> más cómodo, el fichero `requests.http` (extensión REST Client de VS Code) o Swagger en `/docs`.

```bash
# Público
curl "http://127.0.0.1:8000/movies?genre=Terror&min_rating=6&page_size=3"
curl http://127.0.0.1:8000/movies/101

# Crear usuario -> guarda "id" y "api_key" de la respuesta
curl -X POST http://127.0.0.1:8000/users -H "Content-Type: application/json" -d '{"username":"ana_cine"}'

# Con el token del usuario (supón id=1)
KEY=mk_...   # la api_key recibida
curl -X POST http://127.0.0.1:8000/users/1/favorites -H "Authorization: Bearer $KEY" \
     -H "Content-Type: application/json" -d '{"movie_id":101}'
curl -X PUT http://127.0.0.1:8000/users/1/preferences -H "Authorization: Bearer $KEY" \
     -H "Content-Type: application/json" -d '{"genres":["Ciencia ficción"],"min_rating":6}'
curl "http://127.0.0.1:8000/users/1/recommendations?limit=5" -H "Authorization: Bearer $KEY"
```

Casos de error:

```bash
curl -i http://127.0.0.1:8000/users/1/favorites                                   # 401 sin token
curl -i -X POST http://127.0.0.1:8000/admin/ingest -H "Authorization: Bearer $KEY" # 403 usuario normal en /admin
curl -i -X POST http://127.0.0.1:8000/users -H "Content-Type: application/json" -d '{"username":"a"}'  # 422
curl -i http://127.0.0.1:8000/movies/999999                                        # 404
```

## 7. Pruebas

```bash
pytest -v                 # toda la batería (las pruebas contra TMDB real se omiten sin TMDB_REAL_TOKEN)
pytest tests/test_integration.py -v      # solo las de integración HTTP
```

| Fichero | Qué cubre |
|---|---|
| `test_validation.py` | cada regla R1-R9 con casos válidos e inválidos (incluye `id` no numérico, infinitos, enteros enormes) |
| `test_client.py` | reintentos, 429/Retry-After, 401 sin reintento, JSON inválido, el token no se filtra, ritmo mínimo entre peticiones |
| `test_ingestion.py` | ingesta completa, rechazos, idempotencia, fallo a mitad, auditoría, **ids de todo tipo sin romper el informe** |
| `test_recommender.py` | similitud, exclusión de favoritas, filtros de nota y género, límite |
| `test_ratelimit.py` | lógica del limitador (límite, `Retry-After`, ventana, claves independientes) |
| `test_api.py` | **correctos**, **inválidos** (422, 404, 409), **no autorizados** (401/403), OpenAPI por operación, **límites 429**, id `"abc"` sin 500 |
| `test_integration.py` | **integración HTTP real** (ver abajo) |
| `test_real_tmdb.py` | contrato e ingesta contra **TMDB real** (opcional, con `TMDB_REAL_TOKEN`) |

**Pruebas de integración (`test_integration.py`):** no usan clientes simulados ni `dependency_overrides`. Levantan dos servidores
reales con uvicorn (la API externa simulada y nuestra API) y hacen peticiones HTTP reales:

```
requests ──HTTP──> nuestra API ──HTTP──> API externa simulada
                        └──> validación ──> SQLite / PostgreSQL
```

Comprueban el flujo completo (petición → descarga HTTP → validación → base de datos → consulta por la API), la idempotencia,
el flujo de un usuario (alta, favoritas, recomendaciones), y los fallos: credenciales rechazadas por la API externa (502),
API externa caída (502) e ingesta sin token configurado (503). Los demás tests no usan red y trabajan con una base temporal
y secretos de prueba, sin tocar tu base de datos real.

## 8. Correcciones de la revisión y cambios

### Correcciones pedidas por el profesor

| # | Corrección | Qué se ha hecho |
|---|---|---|
| 1 | Un `id` no numérico (`"abc"`) en un registro rechazado provocaba un **500** en `POST /admin/ingest` (`RejectedRecord.id` esperaba un entero) | El servicio **sanea el id** de todo registro rechazado (entero → se conserva; cualquier otra cosa → texto corto) y `RejectedRecord.id` admite `int` o `str`. Además se endurecieron R2/R7/R8 (enteros enormes e infinitos, que también habrían roto la base de datos o el JSON). El simulador incluye ahora un registro con `"id": "abc"`. Tests: `test_validation`, `test_ingestion` (9 tipos de id raros), `test_api` y `test_integration`. |
| 2 | Faltaban pruebas de integración HTTP del proceso completo y con TMDB real | `tests/test_integration.py` (dos servidores uvicorn reales, sin dobles de prueba: HTTP → validación → BD → consulta) y `tests/test_real_tmdb.py` (contrato e ingesta contra TMDB real, opcional con `TMDB_REAL_TOKEN`). Ver sección 7. |
| 3 | OpenAPI inconsistente: 401/403 en endpoints públicos y faltaban 404, 409, 502, 503 | Cada operación declara solo los errores que devuelve (`app/openapi_responses.py`); `POST /users` ya no documenta 401/403 y se añaden 404, 409, 502, 503, 429 donde corresponde. Un test recorre el `openapi.json` y lo verifica. |
| 4 | Faltaba el `.env` con las claves para ejecutar la app | El zip incluye `.env` listo para ejecutar (clave de administrador generada solo para la entrega y token del simulador; ningún token real). Sigue en `.gitignore` para no subirlo a Git, y `.env.example` documenta todas las variables. |
| 5 | Ampliar la seguridad con limitación de peticiones | Limitador por IP en toda la API, más estricto en `POST /users` (público) y en `POST /admin/ingest`, y ritmo mínimo hacia la API externa (sección 4). Respuesta `429` con `Retry-After`, configurable por variables de entorno. |

### Cambios de la entrega anterior (se mantienen)

- Las películas dejan de estar *hardcodeadas*: ahora vienen de la API externa vía ingesta y se guardan en base de datos.
- Se elimina el secreto por defecto en el código (`SECRET_API_KEY`): ahora es obligatorio definirlo en `.env`.
- `requirements.txt` completo; `.gitignore` y `.env.example` añadidos; sin ficheros `.pyc` en la entrega.
- Un único proyecto unificado: la API REST de la entrega anterior pasa a ser la base. Se retiran por ahora las páginas HTML con plantillas (la propuesta deja el frontend fuera del MVP); el foco es la API.
- Se corrige la doble petición redundante de `search_movies` (la búsqueda es ahora un endpoint de nuestra API sobre el catálogo propio).
- Autorización por recurso (cada usuario solo ve lo suyo), validación estricta, formato de error único y OpenAPI documentado.

## 9. Decisiones y limitaciones

- **SQLite y PostgreSQL** como motores de base de datos. SQLite se utiliza por defecto para ejecutar el proyecto sin instalar un servidor; PostgreSQL se activa configurando `DATABASE_URL`. El acceso a datos está centralizado en `database.py` para mantener ambos motores compatibles.
- El recomendador recalcula TF-IDF en cada petición: suficiente para cientos de películas; para miles habría que precalcular y cachear (riesgo ya identificado en la propuesta).
- No se ingieren reparto ni director (la propuesta los menciona como opcionales): solo título, sinopsis, géneros, fecha y métricas.
- El limitador de peticiones es en memoria y por IP directa (una sola instancia); sin caducidad/rotación de `api_key`. Ambas cosas se plantean para la fase de despliegue.
- El simulador `mock_tmdb` usa un token fijo de demostración (`mock-token-local`); no es un secreto real. La `ADMIN_API_KEY` del `.env` incluido es solo de entrega: para cualquier otro uso, genera una nueva.
- La prueba contra TMDB real es opcional (requiere token propio y red): no se ha ejecutado en la entrega, pero está lista para lanzarla con `pytest -m real_tmdb`.
