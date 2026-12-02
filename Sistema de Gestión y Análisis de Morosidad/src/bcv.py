import json
import os
import queue
import threading
from pyBCV import Currency

# Ruta del archivo local usado como respaldo sin conexión para la tasa BCV.
DIRECTORIO = os.path.dirname(os.path.abspath(__file__))
DATOS_CACHE = os.path.join(DIRECTORIO, "..", "data", "tasa_bcv.json")


MESES = {
            "enero": 1,
            "febrero": 2,
            "marzo": 3,
            "abril": 4,
            "mayo": 5,
            "junio": 6,
            "julio": 7,
            "agosto": 8,
            "septiembre": 9,
            "octubre": 10,
            "noviembre": 11,
            "diciembre": 12,
        }
TIMEOUT_PYBCV = 5

 

def guardar_cache(tasa, fecha) -> bool:
    """Guarda en disco la última tasa y fecha válidas para uso sin conexión."""
    try:
        carpeta = os.path.dirname(DATOS_CACHE)
        if carpeta:
            os.makedirs(carpeta, exist_ok=True)
        with open(DATOS_CACHE, "w", encoding="utf-8") as f:
            json.dump({"tasa": tasa, "fecha": fecha}, f)
        return True
    except (OSError, TypeError):
        return False

def consultar_DolarApi():
    """Consulta DolarApi y retorna `(tasa, fecha, origen)` o `None` si falla."""
    try:
        import requests

        url = "https://ve.dolarapi.com/v1/dolares"
        respuesta = requests.get(url, timeout=5, verify=True)
        respuesta.raise_for_status()
        dato = respuesta.json()
        oficial = next(item for item in dato if item.get("fuente") == "oficial")
        tasa_bcv = round(float(oficial["promedio"]), 2)
        fecha = oficial["fechaActualizacion"][:10]
        guardar_cache(tasa_bcv, fecha)
        return (tasa_bcv, fecha, "DolarApi")

    except Exception:
        return None

def consultar_pyBCV():
    """Consulta pyBCV y retorna `None` si falla o tarda más de 5 segundos."""
    resultados = queue.Queue(maxsize=1)
   
    def consultar():
      
        try:
            currency = Currency()

            tasa_bcv = round(
                float(currency.get_rate(currency_code="USD", prettify=False)), 2
            )
            partes = currency.get_rate(currency_code="Fecha").lower().split()
            fecha = f"{int(partes[5])}-{MESES[partes[3]]:02d}-{int(partes[1]):02d}"
            if tasa_bcv > 0 and fecha and not resultados.full():
                guardar_cache(tasa_bcv, fecha)
                resultados.put((tasa_bcv, fecha, "pyBCV"))
        except Exception:
            if not resultados.full():
                resultados.put(None)

    threading.Thread(target=consultar, daemon=True).start()
    try:
        return resultados.get(timeout=TIMEOUT_PYBCV)
    except queue.Empty:
        return None


def consultar_cache_local():
    """Lee la última tasa guardada y retorna `None` si no existe o es inválida."""
    try:
        with open(DATOS_CACHE, "r", encoding="utf-8") as f:
            cache = json.load(f)
        return (cache["tasa"], cache["fecha"], "offline (caché)")
    except (json.JSONDecodeError, FileNotFoundError, KeyError, OSError, TypeError):
        return None


def obtener_tasa_bcv():
    """Obtiene la tasa en cascada: DolarApi, pyBCV y, por último, caché local."""
    for consultar in (consultar_DolarApi, consultar_pyBCV, consultar_cache_local):
        try:
            resultado = consultar()
        except Exception:
            resultado = None

        if resultado is None:
            continue

        tasa, fecha, origen = resultado
        if origen != "offline (caché)":
            guardar_cache(tasa, fecha)
        return (tasa, fecha, origen)

 
