from datetime import datetime
import json
import os
from src.config.parametros import ConfiguracionGlobal
from src.models.excepciones import TasaBCVInvalidaError

# Nombre del archivo local usado como respaldo sin conexión para la tasa BCV.
DIRECTORIO = os.path.dirname(os.path.abspath(__file__))
DATOS_CACHE = os.path.join(DIRECTORIO, "..", "data", "tasa_bcv.json")



def obtener_tasa_bcv():
  """Consulta la tasa oficial en cascada (DolarApi -> pyBCV -> caché local) y retorna `(tasa, fecha, origen)`."""
  # Intento 1: consultar el endpoint oficial en DolarApi con tiempo de espera acotado.
  try:
    import requests

    url = "https://ve.dolarapi.com/v1/dolares"
    respuesta = requests.get(url, timeout=5)
    dato = respuesta.json()
    oficial = next(
        item for item in dato if item.get("fuente") == "oficial"
    )
    tasa_bcv = round(float(oficial["promedio"]), 2)
    fecha = oficial["fechaActualizacion"][:10]

    guardar_cache(tasa_bcv, fecha)
    return (tasa_bcv, fecha, "DolarApi")

  except Exception:
    pass

  # Intento 2: respaldo usando pyBCV si DolarApi falla o no responde.
  try:
    from pyBCV import Currency

    meses = {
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

    currency = Currency()

    tasa_bcv = round(
        float(currency.get_rate(currency_code="USD", prettify=False)), 2
    )
    partes = currency.get_rate(currency_code="Fecha").lower().split()
    fecha = f"{int(partes[5])}-{meses[partes[3]]:02d}-{int(partes[1]):02d}"
    origen = "pyBCV"
    guardar_cache(tasa_bcv, fecha)
    return (tasa_bcv, fecha, origen)

  except Exception:
    pass

  # Intento 3: respaldo sin conexión desde el archivo de caché local.
  try:
    with open(DATOS_CACHE, "r", encoding="utf-8") as f:
      cache = json.load(f)
    return (cache["tasa"], cache["fecha"], "offline (caché)")
  except (json.JSONDecodeError, FileNotFoundError, KeyError, OSError):
    return (None, None, "sin datos")


def guardar_cache(tasa, fecha):
  """Guarda en disco la última tasa y fecha válidas para uso sin conexión."""
  try:
    carpeta = os.path.dirname(DATOS_CACHE)
    if carpeta:
      os.makedirs(carpeta, exist_ok=True)
    with open(DATOS_CACHE, "w", encoding="utf-8") as f:
      json.dump({"tasa": tasa, "fecha": fecha}, f)
  except (OSError, TypeError):
    return "Archivo no encontardao"

def calcular_usd_a_bcv(monto_abono, tasa_info):
  """Convierte un monto positivo en USD a bolívares usando `(tasa, fecha, origen)`."""
  tasa, fecha, origen = tasa_info

  if tasa is None:
    print("Error: No hay tasa disponible ni conexión a internet.")
    return None

  if monto_abono > 0:
    pago_bolivares = monto_abono * tasa
    print(
        f"Monto: ${monto_abono} | Tasa: {tasa} Bs ({fecha} - {origen}) |"
        f" Total: {pago_bolivares:.2f} Bs"
    )
    return pago_bolivares
  else:
    return None


def sincronizar_tasa_bcv(config: ConfiguracionGlobal | None = None):
  """Obtiene la tasa vigente y actualiza (o crea) la instancia de `ConfiguracionGlobal`."""
  tasa, fecha, origen = obtener_tasa_bcv()

  if tasa is None or tasa <= 0:
    return None

  try:
    if config is None:
        config = ConfiguracionGlobal(tasa)
    config.actualizar_tasa_bcv(tasa, fecha)
  except TasaBCVInvalidaError:
     return None
  except Exception:
    return None
  return config


