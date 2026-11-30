import json
import os
from datetime import date
from src.config.parametros import ConfiguracionGlobal
from src.models import Cartera
from src.models.excepciones import ErrorEnLeerJSON

# Ruta base del archivo JSON de persistencia ubicado en la carpeta `data/` del proyecto.
DIRECTORIO = os.path.dirname(os.path.abspath(__file__))
RUTA_JSON = os.path.join(DIRECTORIO, "..", "data", "base_dato.json")


def iniciar_tasa():
  """Obtiene la tasa BCV desde el módulo correspondiente y retorna el valor numérico."""
  from src.bcv import obtener_tasa_bcv

  try:
    tasa = obtener_tasa_bcv()

    if tasa is not None:
      return tasa[0]
    else:
      return None
  except Exception as e:
    print(f"fallo: {e}")
    return None


def iniciar_config():
  """Inicializa `ConfiguracionGlobal` con la tasa actual; devuelve `False` si no hay tasa."""
  tasa = iniciar_tasa()
  if tasa is None:
    return False
  else:
    return ConfiguracionGlobal(tasa)


def verificar_ruta(ruta: str = RUTA_JSON):
  """Asegura que el directorio destino del archivo JSON exista antes de leer o escribir."""
  try:
    carpeta = os.path.dirname(ruta)
    if carpeta:
      os.makedirs(carpeta, exist_ok=True)
    return True
  except OSError:
    return False


def escribir_datos(cartera: Cartera):
  """Serializa una instancia de `Cartera` a JSON en `RUTA_JSON` y devuelve `True` si tiene éxito."""
  if not verificar_ruta():
    return False
  try:
    datos_dict = cartera.to_dict()
    if not datos_dict:
      return False
    with open(RUTA_JSON, "w", encoding="utf-8") as w:
      json.dump(datos_dict, w, indent=4, ensure_ascii=False)
    return True
  except (OSError, TypeError, AttributeError) as e:
    print(f"Error al guardar JSON: {e}")
    return False


def leer_datos():
  """Carga `data/base_dato.json` y reconstruye `Cartera` con su configuración global."""
  config = iniciar_config()
  if not config:
    raise ErrorEnLeerJSON

  cartera = Cartera(config)
  if not verificar_ruta() or not os.path.exists(RUTA_JSON):
    print(f"AVISO: No existe el archivo en {RUTA_JSON}")
    return cartera

  try:
    with open(RUTA_JSON, "r", encoding="utf-8") as r:
      d = json.load(r)
      return cartera.from_dict(d, configuracion=config)
  except (FileNotFoundError, json.JSONDecodeError, OSError) as e:
    print(f"Error al leer el JSON {e}")
    return cartera



