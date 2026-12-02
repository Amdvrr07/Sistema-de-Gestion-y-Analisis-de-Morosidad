import json
import shutil
import os
from src.config.parametros import ConfiguracionGlobal
from src.models import Cartera
from src.models.excepciones import ErrorEnLeerJSON

# Ruta base del archivo JSON de persistencia ubicado en la carpeta `data/` del proyecto.
DIRECTORIO = os.path.dirname(os.path.abspath(__file__))
RUTA_JSON = os.path.join(DIRECTORIO, "..", "data", "base_dato.json")

def crear_respaldo_bak():
    """Crea un respaldo del archivo JSON de persistencia con extensión `.bak`."""
    if not os.path.exists(RUTA_JSON) or os.path.getsize(RUTA_JSON) == 0:
        return False
    try:
        with open(RUTA_JSON, "r", encoding="utf-8") as r:
            json.load(r)  # Verifica que el JSON sea válido antes de respaldar.
        ruta_bak = RUTA_JSON + ".bak"
        shutil.copy2(RUTA_JSON, ruta_bak)
        return True
    except (OSError, json.JSONDecodeError):
        return False
    
def iniciar_tasa():
    """Obtiene la tasa BCV desde el módulo correspondiente y retorna el valor numérico."""
    from src.bcv import obtener_tasa_bcv

    try:
        resultado = obtener_tasa_bcv()
        if resultado is not None:
            return resultado[0], resultado[1]
        return None, None
    except Exception:
        return None, None


def iniciar_config(tasa: float | None = None):
    """Inicializa `ConfiguracionGlobal` con la tasa actual; devuelve `False` si no hay tasa."""

    if tasa is None:
        tasa, fecha_bcv = iniciar_tasa()

    tasa_valida = isinstance(tasa, (int, float)) and not isinstance(tasa, bool) and tasa > 0
    fecha_valida = isinstance(fecha_bcv, str) and bool(fecha_bcv.strip())

    if tasa_valida and fecha_valida:
        return ConfiguracionGlobal(tasa_bcv=tasa, fecha_actualizacion=fecha_bcv)

    return False

def verificar_ruta(ruta: str | None = None):
    """Asegura que el directorio destino del archivo JSON exista antes de leer o escribir."""
    ruta_objetivo = ruta if ruta is not None else RUTA_JSON
    try:
        carpeta = os.path.dirname(ruta_objetivo)
        if carpeta:
            os.makedirs(carpeta, exist_ok=True)
        return True
    except OSError:
        return False


def escribir_datos(cartera: Cartera):
    """Serializa una instancia de `Cartera` a JSON en `RUTA_JSON` y devuelve `True` si tiene éxito."""
    if not isinstance(cartera, Cartera):
        return False
    if not verificar_ruta(RUTA_JSON):
        return False

    ruta_temp = RUTA_JSON + ".tmp"
    try:
        datos_dict = cartera.to_dict()
        if not datos_dict:
            return False
        
        contenido = json.dumps(datos_dict, indent=4, ensure_ascii=False)
        if not contenido.strip():
            return False 

        crear_respaldo_bak()  # Crea un respaldo antes de sobrescribir el archivo JSON.
        
        with open(ruta_temp, "w", encoding="utf-8") as w:
            w.write(contenido)
            w.flush()
            os.fsync(w.fileno())

        os.replace(ruta_temp, RUTA_JSON)
        return True
    except (OSError, TypeError, AttributeError):
        try:
            if os.path.exists(ruta_temp):
                os.remove(ruta_temp)
        except OSError:
            pass
        return False

def resolver_config_base(tasa_actual, fecha_actual: str |None):
    """Construye una ConfiguracionGlobal base válida o lanza ErrorEnLeerJSON."""
    from datetime import datetime

    fecha_a_usar = (
        fecha_actual.strip()
        if isinstance(fecha_actual, str) and fecha_actual.strip()
        else datetime.now().strftime("%Y-%m-%d")
    )
    if isinstance(tasa_actual, (int, float)) and not isinstance(tasa_actual, bool) and tasa_actual > 0:
        config = ConfiguracionGlobal(tasa_bcv=tasa_actual, fecha_actualizacion=fecha_a_usar)
    else:
        config = iniciar_config(tasa_actual)

    if not config or isinstance(config, bool):
        raise ErrorEnLeerJSON("No se pudo inicializar ConfiguracionGlobal.")

    return config


def leer_datos(sincronizar_bcv: bool = False):
    """Carga data/base_dato.json y reconstruye Cartera preservando su configuración."""
    tasa_actual = iniciar_tasa() if sincronizar_bcv else None

    if not verificar_ruta(RUTA_JSON) or not os.path.exists(RUTA_JSON):
        config = resolver_config_base(tasa_actual)
        return Cartera(config)

    try:
        with open(RUTA_JSON, "r", encoding="utf-8") as r:
            d = json.load(r)
    except (FileNotFoundError, json.JSONDecodeError, OSError) as e:
        raise ErrorEnLeerJSON(f"Error al leer el archivo JSON: {e}") from e

    if not isinstance(d, dict):
        raise ErrorEnLeerJSON("Estructura inválida en el archivo JSON.")

    if "configuracion" in d and isinstance(d["configuracion"], dict):
        config = ConfiguracionGlobal.from_dict(d["configuracion"])
        if (
            isinstance(tasa_actual, (int, float))
            and not isinstance(tasa_actual, bool)
            and tasa_actual > 0
        ):
            config.actualizar_tasa_bcv(tasa_actual)
    else:
        config = resolver_config_base(tasa_actual)

    try:
        return Cartera.from_dict(d, configuracion=config)
    except (KeyError, TypeError, ValueError) as e:
        raise ErrorEnLeerJSON(f"Error al reconstruir Cartera: {e}") from e
 