# Movie Recommender

Proyecto de la asignatura de Infraestructura en la Nube orientado al desarrollo de un sistema de recomendación de películas. La aplicación permite consultar películas populares, realizar búsquedas, registrar usuarios y gestionar sus favoritos. También dispone de un proceso de ingesta de datos desde The Movie Database (TMDB) hacia una base de datos PostgreSQL alojada en Supabase.

El objetivo final es utilizar las películas almacenadas como conjunto de datos para entrenar un modelo de Machine Learning e integrar sus recomendaciones en la aplicación. En la versión actual, la consulta de películas, la ingesta, el almacenamiento y la gestión de usuarios y favoritos están implementados. El entrenamiento del modelo y el endpoint de recomendaciones están pendientes de desarrollo.

## 1. Tecnologías utilizadas

| Tecnología | Función en el proyecto |
|---|---|
| Python | Desarrollo del backend y procesamiento de datos. |
| FastAPI | Implementación de la API REST y documentación OpenAPI. |
| Uvicorn | Ejecución del servidor ASGI. |
| Jinja2, HTML, CSS y JavaScript | Interfaz web e interacción con los endpoints. |
| TMDB API | Fuente externa de información sobre películas. |
| PostgreSQL | Almacenamiento relacional de películas, usuarios y favoritos. |
| Supabase | Alojamiento gestionado de PostgreSQL en la nube. |
| Psycopg 3 | Conexión y ejecución de consultas SQL desde Python. |
| Pydantic | Definición y validación de los modelos de respuesta. |
| Requests | Peticiones HTTP a TMDB. |
| pwdlib / Argon2 | Hash y verificación de contraseñas. |
| Pytest y HTTPX | Pruebas automatizadas de la aplicación. |

## 2. Arquitectura y flujo de datos

La arquitectura separa el consumo de información en tiempo real del proceso de ingesta y almacenamiento. FastAPI actúa como intermediario entre el usuario, TMDB y PostgreSQL. El navegador no necesita disponer de las credenciales de ninguno de estos servicios.

```mermaid
flowchart LR
    U[Usuario / navegador] <-->|HTTP| API[FastAPI]
    API -->|Renderiza páginas HTML| WEB[Plantillas Jinja2]
    WEB --> U
    API <-->|HTTPS / consultas y búsquedas| TMDB[API externa TMDB]
    API <-->|SQL mediante Psycopg| DB[(PostgreSQL / Supabase)]
    TMDB --> ING[Proceso de ingesta]
    API -->|POST /admin/ingest| ING
    ING --> VAL[Validación y transformación]
    VAL --> DB
    DB -.-> ML[Entrenamiento del modelo pendiente]
    ML -.-> REC[Recomendaciones pendientes]
    REC -.-> API
```

Las líneas discontinuas representan funcionalidades previstas que todavía no están implementadas.

### 2.1. Consulta de películas en tiempo real

Cuando el usuario accede a la página principal o busca una película, el backend realiza una petición a TMDB y presenta los resultados obtenidos. Las consultas de películas populares y búsquedas no necesitan que las películas estén almacenadas previamente en PostgreSQL.

1. El usuario accede a `/` o envía una búsqueda mediante `/movies/search`.
2. FastAPI ejecuta `get_movies()` o `search_movies(title)`, definidas en `backend/tmdb/api.py`.
3. El cliente realiza una petición HTTPS a TMDB utilizando el token configurado en el entorno.
4. Se comprueba que la respuesta sea un objeto que contenga una lista `results` y se validan sus elementos con el modelo Pydantic `Movie`, descartando los registros que no lo cumplan.
5. FastAPI entrega los datos a las plantillas `home.html` o `search.html`, que generan la interfaz HTML.

El endpoint `GET /movies` también consulta directamente TMDB, pero devuelve una lista JSON ajustada al modelo Pydantic `Movie`, en lugar de una página HTML.

```mermaid
sequenceDiagram
    participant U as Usuario
    participant F as FastAPI
    participant T as TMDB API
    U->>F: GET / o GET /movies/search?title=Interstellar
    F->>T: Petición HTTPS con token Bearer
    T-->>F: Respuesta JSON con results
    F->>F: Comprobación de estructura
    F-->>U: Página HTML con películas
```

### 2.2. Consulta de películas almacenadas

El endpoint `GET /movies/stored` tiene una finalidad diferente: consultar el catálogo persistido en PostgreSQL. Utiliza la función `get_stored_movies()` de `backend/db/movies.py` y el modelo `StoredMovie`.

Los resultados se ordenan por popularidad descendente, dejando los valores nulos al final y, en caso de empate, por identificador. Se admite paginación mediante `limit` (entre 1 y 100, por defecto 20) y `offset` (entero no negativo, por defecto 0).

Por ejemplo:

```text
GET /movies/stored?limit=20&offset=0
```

Este endpoint permite consultar el resultado de la ingesta y verificar qué películas están disponibles en la base de datos, sin realizar una nueva petición a TMDB.

### 2.3. Justificación de la separación de los flujos

Se ha decidido mantener TMDB como fuente de las consultas y búsquedas de la web, mientras que PostgreSQL se utiliza para almacenar usuarios, favoritos y un catálogo de películas destinado, entre otros usos, a la preparación del futuro modelo de recomendación.

De esta forma, la web puede consultar el catálogo de TMDB sin estar limitada a las páginas descargadas durante una ingesta. Al mismo tiempo, se dispone de un conjunto de datos persistente que puede utilizarse para el entrenamiento sin depender de una consulta externa cada vez que se necesiten los datos.

Esta decisión tiene dos limitaciones: la consulta en tiempo real depende de la disponibilidad de TMDB y el catálogo almacenado puede no coincidir con los resultados actuales de la API externa. Además, las películas deben existir en PostgreSQL para poder añadirse a favoritos.

## 3. Adquisición e ingesta de datos

La ingesta es un proceso independiente de la visualización de películas. Su finalidad es obtener información desde una API externa, comprobar su validez y almacenarla de forma estructurada en PostgreSQL.

### 3.1. Archivos que intervienen

| Archivo | Responsabilidad |
|---|---|
| `backend/tmdb/api.py` | Comunicación con TMDB y comprobación de la estructura de sus respuestas. |
| `backend/tmdb/validation.py` | Validación y normalización de cada película. |
| `backend/tmdb/ingestion.py` | Coordinación de la descarga, validación e inserción de películas. |
| `backend/db/database.py` | Obtención de la conexión a PostgreSQL. |
| `backend/db/schema.sql` | Definición de las tablas de la base de datos. |
| `backend/routes.py` | Exposición del proceso mediante `POST /admin/ingest`. |
| `backend/models.py` | Modelo `IngestSummary` para la respuesta de la ingesta. |

### 3.2. Extracción

La fuente de datos es The Movie Database (TMDB). Para la ingesta se utiliza su endpoint de películas populares:

```text
GET https://api.themoviedb.org/3/movie/popular?page=1&language=es-ES
```

La autenticación se realiza mediante un token Bearer almacenado en `TMDB_API_TOKEN`. La función `get_movies(page)` permite recuperar sucesivas páginas de resultados. La URL base se puede configurar mediante `TMDB_BASE_URL`.

El cliente HTTP dispone de un tiempo de espera de 10 segundos por petición y de hasta tres reintentos adicionales ante un HTTP 429 de TMDB. Cuando está disponible, utiliza la cabecera `Retry-After` (con una espera máxima de 30 segundos); en su ausencia o si no se puede interpretar, utiliza una espera creciente. También controla errores de conexión, respuestas HTTP incorrectas y JSON inválido.

### 3.3. Validación y transformación

Cada elemento de la lista `results` se procesa mediante `validate_movie(raw)`. La función devuelve una película normalizada y una lista vacía de errores si el registro es correcto; en caso contrario, devuelve `None` y los errores encontrados.

| Campo | Regla de validación y transformación |
|---|---|
| `id` | Entero positivo entre 1 y 2 147 483 647, compatible con `INTEGER` de PostgreSQL. Se admiten cadenas convertibles a entero. |
| `title` | Texto no vacío de hasta 255 caracteres después de eliminar espacios exteriores. |
| `overview` | Texto; puede estar vacío. Se eliminan los espacios exteriores. |
| `vote_average` | Número finito entre 0 y 10. |
| `poster_path` | Texto o valor nulo. |
| `release_date` | Fecha interpretable mediante `date.fromisoformat()`; si es nula o vacía, se transforma en `None`. |
| `popularity` | Número finito no negativo. |

Los registros que incumplen las reglas se descartan y se contabilizan como rechazados. El validador comprueba también que el registro sea un objeto. Si no es un diccionario, la ingesta registra el rechazo sin intentar acceder a su identificador y continúa con el siguiente elemento.

### 3.4. Carga en PostgreSQL

Las películas válidas se almacenan mediante una sentencia `INSERT` parametrizada. Se utiliza el identificador de TMDB como clave primaria de `movies`.

```sql
INSERT INTO movies (
    id, title, overview, vote_average,
    poster_path, release_date, popularity
)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (id) DO NOTHING
RETURNING id;
```

El uso de `ON CONFLICT (id) DO NOTHING` impide que una misma película se inserte varias veces. Así, la ingesta puede repetirse sin duplicar registros. En esta versión, las películas que ya existen se conservan sin actualizar sus atributos.

La conexión se abre mediante `get_connection()` y se utiliza una transacción por página. Si una operación de base de datos falla, se revierte la transacción de esa página y se interrumpe el proceso; las páginas anteriores confirmadas permanecen almacenadas.

### 3.5. Resumen de ejecución

Al terminar, la función `ingest_movies()` devuelve cuatro contadores:

| Contador | Significado |
|---|---|
| `recibidas` | Número total de películas recibidas de TMDB. |
| `insertadas` | Películas nuevas almacenadas en PostgreSQL. |
| `duplicadas` | Películas que ya existían en la base de datos. |
| `rechazadas` | Películas descartadas por no superar la validación. |

Ejemplo ilustrativo de respuesta:

```json
{
  "recibidas": 20,
  "insertadas": 15,
  "duplicadas": 3,
  "rechazadas": 2
}
```

Los valores dependen de la respuesta de TMDB y del contenido previo de la base de datos; no representan una ejecución real documentada.

```mermaid
flowchart TD
    A[Iniciar ingesta] --> B[Descargar página de TMDB]
    B --> C{Respuesta con results válida}
    C -->|No| X[Interrumpir ingesta e informar del fallo]
    C -->|Sí| D[Validar siguiente registro]
    D --> E{Registro válido}
    E -->|No| F[Contabilizar rechazo]
    E -->|Sí| G[INSERT con ON CONFLICT DO NOTHING]
    G --> H{Película insertada}
    H -->|Sí| I[Contabilizar inserción]
    H -->|No| J[Contabilizar duplicado]
    F --> K{Quedan registros de la página}
    I --> K
    J --> K
    K -->|Sí| D
    K -->|No| L[Confirmar transacción de página]
    L --> M{Quedan páginas}
    M -->|Sí| B
    M -->|No| N[Devolver resumen de ingesta]
```

El diagrama representa el flujo de ingesta implementado. Los registros inválidos se descartan sin interrumpir el procesamiento. Si la respuesta de TMDB no es válida o se produce un fallo de base de datos, la ingesta se interrumpe y el endpoint devuelve un error controlado.

### 3.6. Cómo ejecutar la ingesta

Una vez configurado el entorno, creada la base de datos y arrancado el servidor, se puede ejecutar desde Swagger:

1. Acceder a `http://127.0.0.1:8000/docs`.
2. Pulsar **Authorize** e introducir la clave de administrador (`ADMIN_API_KEY`).
3. Seleccionar `POST /admin/ingest` y pulsar **Try it out**.
4. Indicar el número de páginas (`pages`, entre 1 y 10).
5. Pulsar **Execute** y comprobar el resumen.

También puede ejecutarse mediante una petición HTTP:

```bash
curl -X POST "http://127.0.0.1:8000/admin/ingest?pages=5" -H "X-API-Key: TU_CLAVE_DE_ADMINISTRADOR"
```

En PowerShell, utilizar `curl.exe` si `curl` es un alias de otro comando.

Como alternativa local, desde la raíz del proyecto:

```bash
python -c "from backend.tmdb.ingestion import ingest_movies; ingest_movies(pages=5)"
```

La ejecución directa es una operación de mantenimiento realizada desde la terminal; no pasa por la autenticación ni por los límites HTTP de FastAPI.

Para comprobar los resultados, consultar `GET /movies/stored` o ejecutar en PostgreSQL:

```sql
SELECT COUNT(*) AS total_peliculas FROM movies;

SELECT id, title, vote_average, release_date, popularity
FROM movies
ORDER BY popularity DESC NULLS LAST, id
LIMIT 10;
```

## 4. Base de datos

### 4.1. Elección de PostgreSQL y Supabase

Se utiliza PostgreSQL como sistema gestor de bases de datos relacional porque las películas, los usuarios y sus favoritos tienen relaciones definidas que requieren integridad referencial y restricciones de unicidad.

Supabase proporciona una instancia PostgreSQL gestionada y accesible de forma remota. Esto permite que los integrantes del equipo trabajen con una base de datos compartida sin depender de que el ordenador de otro miembro esté encendido.

La aplicación accede a PostgreSQL mediante Psycopg 3 y una cadena de conexión `DATABASE_URL` almacenada en el entorno. En `backend/db/database.py` se centraliza el acceso mediante `get_connection()`, que establece un tiempo de espera de conexión de 10 segundos y exige SSL (`sslmode="require"`). El navegador no se conecta directamente a PostgreSQL.

### 4.2. Modelo entidad-relación

La base de datos definida en `backend/db/schema.sql` está formada por tres tablas: `movies`, `users` y `favorites`.

```mermaid
erDiagram
    USERS ||--o{ FAVORITES : tiene
    MOVIES ||--o{ FAVORITES : aparece_en
    USERS {
        integer id PK
        varchar email UK
        text password_hash
        varchar role
        timestamp created_at
    }
    MOVIES {
        integer id PK
        varchar title
        text overview
        decimal vote_average
        text poster_path
        date release_date
        float popularity
    }
    FAVORITES {
        integer user_id PK, FK
        integer movie_id PK, FK
        timestamp created_at
    }
```

`PK` identifica una clave primaria, `FK` una clave foránea y `UK` una restricción de unicidad.

### 4.3. Tabla `movies`

Contiene las películas obtenidas durante la ingesta. Su identificador coincide con el de TMDB, lo que facilita relacionar las películas consultadas en tiempo real con los datos almacenados.

| Campo | Tipo PostgreSQL | Descripción |
|---|---|---|
| `id` | `INTEGER` | Clave primaria; identificador de TMDB. |
| `title` | `VARCHAR(255)` | Título obligatorio. |
| `overview` | `TEXT` | Sinopsis. |
| `vote_average` | `DECIMAL(4,2)` | Valoración media. |
| `poster_path` | `TEXT` | Ruta del póster en TMDB. |
| `release_date` | `DATE` | Fecha de estreno. |
| `popularity` | `FLOAT` | Indicador de popularidad de TMDB. |

La validación de los rangos de puntuación y popularidad se realiza en el código de ingesta; el esquema SQL actual no incorpora restricciones `CHECK` para esos dos campos.

### 4.4. Tabla `users`

Contiene la información necesaria para registrar e identificar a los usuarios de la aplicación.

| Campo | Tipo PostgreSQL | Descripción |
|---|---|---|
| `id` | `SERIAL` | Clave primaria autoincremental. |
| `email` | `VARCHAR(255)` | Correo electrónico obligatorio y único. |
| `password_hash` | `TEXT` | Hash de la contraseña, obligatorio. |
| `role` | `VARCHAR(20)` | Rol obligatorio; `user` por defecto. Admite `user` o `admin`. |
| `created_at` | `TIMESTAMP` | Fecha de creación, con valor predeterminado `CURRENT_TIMESTAMP`. |

Aunque la tabla contempla un campo `role`, la autorización de los endpoints administrativos actualmente se realiza mediante `X-API-Key`, no mediante el rol almacenado.

### 4.5. Tabla `favorites`

Relaciona los usuarios con sus películas favoritas. Representa una relación muchos a muchos: un usuario puede marcar varias películas y una película puede ser favorita de varios usuarios.

| Campo | Tipo PostgreSQL | Descripción |
|---|---|---|
| `user_id` | `INTEGER` | Clave foránea hacia `users.id`. |
| `movie_id` | `INTEGER` | Clave foránea hacia `movies.id`. |
| `created_at` | `TIMESTAMP` | Fecha en que se añade el favorito; por defecto, la fecha actual. |

La clave primaria compuesta `(user_id, movie_id)` evita que un usuario añada dos veces la misma película. Las claves foráneas utilizan `ON DELETE CASCADE`, por lo que, si se elimina un usuario o una película, se eliminan sus registros relacionados en `favorites`.

### 4.6. Flujo de registro y gestión de favoritos

Al registrarse, el usuario introduce su correo y contraseña. El backend valida los datos, genera un hash mediante `pwdlib` y almacena el correo junto al hash. Durante el inicio de sesión, se verifica la contraseña y se guarda el identificador del usuario en la sesión.

Cuando un usuario autenticado añade una película a favoritos:

```mermaid
sequenceDiagram
    participant U as Usuario
    participant F as FastAPI
    participant D as PostgreSQL
    U->>F: POST /users/me/favorites/{movie_id}
    F->>F: Comprobar sesión y origen
    F->>D: Consultar película por ID
    alt Película no almacenada
        D-->>F: No existe
        F-->>U: HTTP 404
    else Película almacenada
        F->>D: INSERT del favorito sin duplicados
        alt Favorito nuevo
            D-->>F: Inserción correcta
            F-->>U: HTTP 201
        else Favorito existente
            D-->>F: Sin inserción
            F-->>U: HTTP 409
        end
    end
```

Para consultar favoritos se realiza un `JOIN` entre `favorites` y `movies`, filtrando por el identificador del usuario de la sesión. Al eliminar un favorito se utilizan conjuntamente `user_id` y `movie_id`, evitando que un usuario elimine los favoritos de otra persona.

Actualmente, si una película se encuentra mediante TMDB pero no ha sido almacenada durante la ingesta, no se puede añadir a favoritos. La aplicación informa de esta situación y no crea referencias a películas inexistentes.

### 4.7. Uso previsto de los datos para el modelo

La tabla `movies` proporcionará un conjunto de datos persistente para el entrenamiento del sistema de recomendación. Según el algoritmo elegido, la tabla `favorites` también podrá aportar información sobre las preferencias de los usuarios.

El flujo previsto es:

```mermaid
flowchart LR
    DB[(PostgreSQL)] --> EX[Extracción de datos]
    EX --> PRE[Preprocesamiento]
    PRE --> TRAIN[Entrenamiento del modelo]
    TRAIN --> MODEL[Modelo entrenado]
    MODEL --> PRED[Predicción / recomendaciones]
    PRED --> API[FastAPI]
    API --> U[Usuario]
```

La extracción, el entrenamiento y la integración de las predicciones todavía están pendientes. La carpeta `backend/model/` está reservada para este desarrollo. El algoritmo y las variables definitivas se decidirán en función del modelo seleccionado. No se almacenan actualmente géneros, actores, directores ni palabras clave en el esquema SQL, por lo que sería necesario ampliar la ingesta si el modelo requiriese esos atributos.

## 5. Estructura del proyecto

```text
Proyecto-infraestructura/
├── backend/
│   ├── db/
│   │   ├── database.py            # Conexión PostgreSQL
│   │   ├── conexion_supabase.py   # Comprobación de conexión
│   │   ├── crear_tablas.py        # Inicialización del esquema SQL
│   │   ├── schema.sql             # Tablas y restricciones
│   │   ├── movies.py              # Consulta del catálogo almacenado
│   │   ├── users.py               # Registro y autenticación
│   │   ├── favorites.py           # Gestión de favoritos
│   │   └── gestionar_db.ipynb     # Notebook de trabajo con la BD
│   ├── tmdb/
│   │   ├── api.py                 # Cliente de TMDB
│   │   ├── validation.py          # Validación de películas
│   │   └── ingestion.py           # Ingesta y almacenamiento
│   ├── model/
│   │   └── model.txt              # Modelo pendiente de desarrollo
│   ├── main.py                    # Aplicación FastAPI
│   ├── routes.py                  # Endpoints y rutas web
│   ├── models.py                  # Modelos Pydantic
│   ├── security.py                # Autorización y protección de peticiones
│   ├── ratelimit.py               # Limitador de peticiones
│   └── openapi_responses.py       # Documentación de errores HTTP
├── frontend/
│   └── templates/
│       ├── home.html
│       ├── search.html
│       ├── login.html
│       └── favorites.html
├── test/
│   ├── conftest.py
│   ├── test_api.py
│   ├── test_endpoints.py
│   ├── test_ingestion.py
│   ├── test_integracion_real.py
│   ├── test_openapi.py
│   └── test_ratelimit.py
├── docs/
│   └── Diagrama_AWS.png          # Propuesta de despliegue en AWS
├── requirements.txt
├── .gitignore
└── README.md
```

Se muestran los principales archivos de ejecución y pruebas. También existen archivos auxiliares de trabajo en el repositorio.

## 6. Instalación y ejecución local

### 6.1. Requisitos

- Python 3.10 o superior (recomendado 3.11).
- Acceso a Internet para las consultas a TMDB y a Supabase.
- Token de lectura de la API de TMDB.
- Una base de datos PostgreSQL accesible mediante SSL y credenciales autorizadas.

### 6.2. Instalar dependencias

Desde la raíz del repositorio:

```bash
python -m pip install -r requirements.txt
```

Se recomienda utilizar un entorno virtual o Conda para aislar las dependencias.

### 6.3. Configurar el entorno

Crear un archivo `.env` en la raíz del proyecto. Sustituir los valores de ejemplo por las credenciales autorizadas para el entorno de ejecución.

```dotenv
TMDB_API_TOKEN=TU_TOKEN_DE_LECTURA_TMDB
TMDB_BASE_URL=https://api.themoviedb.org/3
DATABASE_URL=postgresql://USUARIO:CONTRASENA@HOST:5432/postgres
ADMIN_API_KEY=TU_CLAVE_DE_ADMINISTRADOR
SESSION_SECRET_KEY=TU_CLAVE_SECRETA_DE_SESION
SESSION_HTTPS_ONLY=false
RATE_LIMIT_GENERAL=120
RATE_LIMIT_AUTH=10
RATE_LIMIT_INGEST=5
```

`DATABASE_URL` debe ser la cadena de conexión correspondiente a la instancia de PostgreSQL o al pooler de Supabase que utilicéis. Si la contraseña contiene caracteres reservados de URL, debe estar codificada correctamente en la cadena de conexión.

Para generar un secreto de sesión aleatorio:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

| Variable | Función |
|---|---|
| `TMDB_API_TOKEN` | Token Bearer para acceder a TMDB. |
| `TMDB_BASE_URL` | URL base de TMDB; la indicada es el valor predeterminado. |
| `DATABASE_URL` | Cadena de conexión a PostgreSQL. |
| `ADMIN_API_KEY` | Clave para proteger los endpoints de administración. |
| `SESSION_SECRET_KEY` | Secreto para firmar las cookies de sesión. |
| `SESSION_HTTPS_ONLY` | Debe ser `true` en despliegues HTTPS; `false` permite las pruebas locales por HTTP. |
| `RATE_LIMIT_GENERAL` | Peticiones por IP y minuto (120 por defecto). |
| `RATE_LIMIT_AUTH` | Peticiones de autenticación por IP cada 5 minutos (10 por defecto). |
| `RATE_LIMIT_INGEST` | Peticiones de ingesta globales por hora (5 por defecto). |

El archivo `.env` está excluido del repositorio mediante `.gitignore`. No se deben publicar credenciales reales en GitHub. Se deben utilizar secretos distintos de los ejemplos y facilitar al profesor las credenciales de evaluación por el canal privado de entrega indicado.

### 6.4. Comprobar la conexión y crear las tablas

```bash
python -m backend.db.conexion_supabase
python -m backend.db.crear_tablas
```

El primer comando ejecuta `SELECT 1` para comprobar la conexión. El segundo ejecuta `schema.sql` y crea las tablas si no existen. `CREATE TABLE IF NOT EXISTS` no elimina las tablas existentes, pero tampoco modifica su estructura si ya fueron creadas con otro esquema; en ese caso se debe comprobar su compatibilidad.

### 6.5. Arrancar la aplicación

```bash
python -m uvicorn backend.main:app --reload
```

Direcciones disponibles:

| Dirección | Contenido |
|---|---|
| http://127.0.0.1:8000/ | Aplicación web. |
| http://127.0.0.1:8000/docs | Swagger UI. |
| http://127.0.0.1:8000/redoc | Documentación ReDoc. |
| http://127.0.0.1:8000/openapi.json | Especificación OpenAPI. |

Después del arranque, ejecutar una ingesta siguiendo el apartado 3.6 para disponer de películas en PostgreSQL y probar la gestión de favoritos.

## 7. Endpoints de la aplicación

| Método | Endpoint | Funcionalidad | Acceso |
|---|---|---|---|
| GET | `/` | Página principal con películas populares de TMDB. | Público |
| GET | `/health` | Comprueba que la API responde; no verifica la BD. | Público |
| GET | `/movies` | Devuelve películas populares de TMDB en JSON. | Público |
| GET | `/movies/stored` | Consulta paginada del catálogo PostgreSQL. | Público |
| GET | `/movies/search?title=...` | Busca películas en TMDB y muestra los resultados en HTML. | Público |
| GET | `/login` | Formulario de registro e inicio de sesión. | Público |
| POST | `/login` | Registra o autentica usuarios según `action`. | Público |
| GET | `/users/me/favorites` | Página de favoritos del usuario. | Sesión |
| POST | `/users/me/favorites/{movie_id}` | Añade una película almacenada a favoritos. | Sesión |
| DELETE | `/users/me/favorites/{movie_id}` | Elimina un favorito propio. | Sesión |
| GET | `/admin/status` | Consulta el estado administrativo. | `X-API-Key` |
| POST | `/admin/ingest?pages=...` | Ejecuta el proceso de ingesta. | `X-API-Key` |

### Ejemplos de peticiones

Consultar películas populares:

```bash
curl "http://127.0.0.1:8000/movies"
```

Consultar las películas almacenadas:

```bash
curl "http://127.0.0.1:8000/movies/stored?limit=5&offset=0"
```

Consultar el estado administrativo:

```bash
curl "http://127.0.0.1:8000/admin/status" -H "X-API-Key: TU_CLAVE_DE_ADMINISTRADOR"
```

El registro, el inicio de sesión y las operaciones de favoritos se pueden comprobar desde la interfaz web, que gestiona automáticamente la cookie de sesión.

## 8. Seguridad y tratamiento de errores

La aplicación utiliza sesiones firmadas mediante `SessionMiddleware`, cookies HttpOnly y SameSite=Lax. Las contraseñas se almacenan como hashes; la autenticación compara la contraseña introducida con el hash existente. Los endpoints administrativos requieren la cabecera `X-API-Key` y las operaciones de favoritos obtienen la identidad del usuario de su sesión, no de un identificador de usuario suministrado en la URL.

Se utilizan consultas SQL parametrizadas. Las peticiones que modifican datos asociados a sesiones comprueban además la cabecera `Origin` cuando está presente. Este mecanismo complementa la configuración de cookies y no constituye una protección CSRF completa por sí solo.

La aplicación aplica límites de peticiones en memoria para las rutas del router, la autenticación y la ingesta. Si se supera el límite, devuelve HTTP 429 con la cabecera `Retry-After`. Los contadores son locales al proceso del servidor y no se comparten entre varias instancias.

Los principales códigos HTTP utilizados son:

| Código | Situación |
|---|---|
| 200 | Petición correcta. |
| 201 | Usuario o favorito creado correctamente. |
| 204 | Favorito eliminado correctamente. |
| 303 | Redirección tras iniciar sesión o al acceder a favoritos sin sesión. |
| 400 | Formulario inválido. |
| 401 | Credenciales incorrectas o ausencia de autenticación. |
| 403 | Petición de modificación rechazada por su origen. |
| 404 | Película o favorito inexistente. |
| 409 | Usuario o favorito duplicado. |
| 422 | Parámetros de petición inválidos. |
| 429 | Límite de peticiones superado. |
| 502 | Respuesta externa inválida durante la ingesta, según los errores capturados. |
| 503 | Servicio externo o base de datos no disponible, según los errores capturados. |

Las respuestas reutilizables para OpenAPI se definen en `backend/openapi_responses.py`. En las consultas a TMDB, una respuesta no válida se traduce en HTTP 503. Durante la ingesta, `TMDBResponseError` se traduce en HTTP 502, mientras que los errores de PostgreSQL o de configuración capturados se traducen en HTTP 503, sin devolver detalles internos al usuario. Los identificadores de favoritos deben ser enteros positivos; en la versión revisada queda por aplicarles también el límite superior de `INTEGER` de PostgreSQL. Asimismo, queda por completar la documentación de HTTP 429 en `GET /health` y `GET /login`, documentar el cuerpo del formulario de `POST /login` en OpenAPI y ajustar la comparación de la clave de administrador para entradas no ASCII.

## 9. Pruebas

Las pruebas automatizadas se encuentran en `test/`. Para ejecutarlas desde la raíz del proyecto:

```bash
python -m pytest -v
```

| Archivo | Casos que comprueba |
|---|---|
| `test_api.py` | Respuestas de la API, consultas de películas y errores. |
| `test_endpoints.py` | Endpoints de ingesta, catálogo, usuarios y favoritos, incluyendo accesos y errores. |
| `test_ingestion.py` | Inserción, detección de duplicados y rechazo de películas inválidas. |
| `test_integracion_real.py` | Prueba HTTP real de la ingesta desde TMDB hasta PostgreSQL y de la consulta del catálogo almacenado. |
| `test_openapi.py` | Disponibilidad de la documentación, rutas, modelos y códigos HTTP. |
| `test_ratelimit.py` | Funcionamiento de los límites de peticiones. |

Las pruebas habituales utilizan `TestClient`, credenciales ficticias y simulaciones (`monkeypatch`) de operaciones externas y de base de datos. Estas permiten comprobar el comportamiento de la aplicación de forma aislada y reproducible sin realizar ingestas sobre la base de datos compartida.

### 9.1. Prueba de integración real

Además de las pruebas con simulaciones, `test_integracion_real.py` comprueba la comunicación entre FastAPI, la API real de TMDB y PostgreSQL. La prueba inicia un servidor HTTP local, ejecuta una ingesta de una página, comprueba los contadores de la respuesta y verifica que las películas almacenadas se pueden consultar mediante `/movies/stored`.

Para ejecutarla se necesitan dos variables de entorno: `TEST_DATABASE_URL`, que debe apuntar a una base PostgreSQL independiente y exclusiva de pruebas, y `TMDB_REAL_TOKEN`, un token de lectura válido de TMDB. No se debe utilizar la base compartida del proyecto. Si faltan estas variables, Pytest omite la prueba automáticamente.

Ejemplo en PowerShell:

```powershell
$env:TEST_DATABASE_URL = "postgresql://USUARIO:CONTRASENA@HOST:5432/BASE_PRUEBAS"
$env:TMDB_REAL_TOKEN = "TU_TOKEN_DE_LECTURA_TMDB"
python -m pytest test/test_integracion_real.py -v
```

La prueba crea las tablas si no existen y puede insertar películas en la base de pruebas; no elimina tablas ni registros. Para ejecutar únicamente las pruebas habituales:

```bash
python -m pytest -v --ignore=test/test_integracion_real.py
```

Los resultados de la ejecución deben comprobarse en el entorno de evaluación. La existencia de la prueba de integración no implica que se haya ejecutado correctamente con servicios reales.

## 10. Propuesta de despliegue en AWS

Para desplegar Movie Recommender en AWS, proponemos utilizar Amazon EC2 para ejecutar la aplicación y Amazon RDS para almacenar los datos. Se trata de una propuesta teórica; actualmente la aplicación utiliza PostgreSQL alojado en Supabase y no se ha desplegado en AWS.

![Diagrama de despliegue de Movie Recommender en AWS](docs/Diagrama_AWS.png)

### 10.1. Servicios y funcionamiento

- **Amazon EC2:** máquina virtual en la que ejecutaríamos el backend desarrollado con FastAPI y el frontend con Jinja2.
- **Amazon RDS:** servicio que nos permitiría alojar PostgreSQL en AWS, sustituyendo Supabase y conservando el esquema de películas, usuarios y favoritos.
- **Amazon VPC:** red dentro de AWS que permite conectar la aplicación con la base de datos.
- **Security Groups:** reglas que utilizaríamos para controlar las conexiones al servidor y permitir el acceso a PostgreSQL únicamente desde la aplicación.

El usuario accedería a la aplicación desde su navegador mediante HTTPS. FastAPI se comunicaría con PostgreSQL a través del puerto 5432 y seguiría realizando peticiones HTTPS a la API externa de TMDB para las consultas de películas y la ingesta de datos.

Hemos elegido estos servicios porque permiten trasladar el proyecto a AWS manteniendo su estructura y reutilizando la mayor parte del código actual.

### 10.2. Pasos para realizar el despliegue

1. Crear una instancia Linux en Amazon EC2 y una base de datos PostgreSQL en Amazon RDS dentro de la misma VPC.
2. Configurar los permisos de red: permitir HTTPS hacia EC2, limitar el acceso de administración (SSH) a las direcciones autorizadas y permitir el puerto 5432 de RDS únicamente desde EC2. La base de datos no sería accesible públicamente.
3. Descargar el proyecto desde GitHub en EC2 e instalar las dependencias con `python -m pip install -r requirements.txt`.
4. Crear el archivo `.env` con las credenciales de TMDB, la nueva `DATABASE_URL` de RDS y los secretos de administración y sesión. Configurar `SESSION_HTTPS_ONLY=true` para el acceso mediante HTTPS.
5. Crear las tablas mediante `python -m backend.db.crear_tablas`. Si fuera necesario conservar los usuarios, favoritos y películas actuales, migraríamos los datos desde Supabase a RDS de forma segura.
6. Ejecutar FastAPI con Uvicorn y configurar un servidor web que gestione HTTPS con un certificado válido y redirija las peticiones a la aplicación. Mantener el proceso de la aplicación en ejecución en EC2.
7. Realizar la ingesta inicial si fuera necesaria y comprobar las consultas a TMDB, el registro, el inicio de sesión y la gestión de favoritos. Revisar también el funcionamiento de los endpoints y las pruebas.

## 11. Estado actual, limitaciones y roadmap

- La web consulta películas directamente a TMDB; el catálogo de PostgreSQL se consulta mediante `/movies/stored`.
- La ingesta incorpora validación y control de duplicados. No actualiza películas previamente almacenadas.
- Los favoritos solo pueden asociarse a películas ya presentes en PostgreSQL.
- La disponibilidad del catálogo en tiempo real depende de TMDB y la de usuarios, favoritos y catálogo almacenado depende de PostgreSQL.
- El entrenamiento del modelo y la devolución de recomendaciones aún no están implementados en esta versión.

### 11.1. Mejoras futuras

Nuestra prioridad sería desarrollar, entrenar e integrar un modelo de Machine Learning para generar recomendaciones. Para ello, utilizaríamos el catálogo almacenado y valoraríamos qué información adicional necesitamos incorporar a la ingesta según el algoritmo elegido.

Después, podríamos automatizar la ingesta y la actualización de películas existentes, ampliar las opciones de búsqueda, permitir guardar películas que todavía no estén almacenadas y mejorar la interfaz web. También planteamos ampliar las pruebas, optimizar el rendimiento y la seguridad, y realizar el despliegue real en AWS descrito en el apartado anterior.

La documentación de desarrollo y del uso de IA por parte de cada integrante se documentará en la memoria del proyecto, que se prepara por separado. El modelo de recomendación y el despliegue real en AWS forman parte del trabajo futuro.

## 12. Equipo

- Andrea Belaunzaran
- Ashley Harris
- Anastasia Lagüera
- Iñigo Erce

Repositorio: https://github.com/Proyectos-UE/Proyecto-infraestructura
