import os
import requests
import time
from dotenv import load_dotenv

load_dotenv()

TMDB_API_TOKEN = os.getenv("TMDB_API_TOKEN")
TMDB_BASE_URL = os.getenv(
    "TMDB_BASE_URL",
    "https://api.themoviedb.org/3"
).rstrip("/")
TMDB_TIMEOUT = 10

def hacer_request(url, params=None):
    if not TMDB_API_TOKEN:
        raise RuntimeError("TMDB_API_TOKEN no está configurado")
        
    headers = {
        "Authorization": f"Bearer {TMDB_API_TOKEN}",
        "accept": "application/json"
    }

    max_reintentos = 3
    
    try:
        for intento in range(max_reintentos + 1):
            response = requests.get(
                url,
                headers=headers,
                params=params,
                timeout=TMDB_TIMEOUT
            )

            if response.status_code == 429 and intento < max_reintentos:
                retry_after = response.headers.get("Retry-After")

                try:
                    espera = max(0, min(float(retry_after), 30)) if retry_after else 2 ** intento
                except ValueError:
                    espera = 2 ** intento

                print(f"TMDB ha limitado las peticiones. Reintentando en {espera} segundos...")
                time.sleep(espera)
                continue

            response.raise_for_status()
            return response.json()
    
    except requests.Timeout:
        print("Error: tiempo de espera agotado.")
        return None
    except requests.HTTPError as exc:
        print("HTTP error:", exc.response.status_code)
        return None
    except requests.exceptions.JSONDecodeError:
        print("Error: respuesta JSON inválida.")
        return None
    except requests.RequestException as exc:
        print(f"Error de conexión: {exc}")
        return None

        
def get_movies(page=1):
    """
    Devuelve las películas populares de TMDB.
    Permite seleccionar la página que se quiere consultar.
    """
    url = f"{TMDB_BASE_URL}/movie/popular"
    params = {
        "page": page,
        "language": "es-ES"
    }

    data = hacer_request(url, params)

    if not isinstance(data, dict):
        return None

    if not isinstance(data.get("results"), list):
        print("Error: la respuesta de TMDB no contiene una lista de películas.")
        return None

    return data


def search_movies(title):
    """
    Sirve para que el usuario pueda buscar una película
    """
    url = f"{TMDB_BASE_URL}/search/movie"
    params = {
        "query": title,
        "language": "es-ES"
    }

    data = hacer_request(url, params)

    if not isinstance(data, dict):
        return None

    if not isinstance(data.get("results"), list):
        print("Error: la respuesta de TMDB no contiene una lista de películas.")
        return None

    return data
