import json
import os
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
        return None
    except Exception:
        return None


def iniciar_config():
    """Inicializa `ConfiguracionGlobal` con la tasa actual; devuelve `False` si no hay tasa."""
    tasa = iniciar_tasa()
    if tasa is None:
        return False
    return ConfiguracionGlobal(tasa)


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
    try:
        datos_dict = cartera.to_dict()
        if not datos_dict:
            return False
        with open(RUTA_JSON, "w", encoding="utf-8") as w:
            json.dump(datos_dict, w, indent=4, ensure_ascii=False)
        return True
    except (OSError, TypeError, AttributeError):
        return False


def leer_datos(sincronizar_bcv: bool = True):
    """Carga `data/base_dato.json` y reconstruye `Cartera` preservando su configuración guardada.

    Si el archivo existe, restaura `nombre_comercio`, `limite_credito_usd` y
    `umbral_dias_sin_abono` desde el JSON y, opcionalmente, sincroniza solo la
    tasa BCV vigente si hay una disponible.
    """
    tasa_actual = iniciar_tasa() if sincronizar_bcv else None

    if not verificar_ruta(RUTA_JSON) or not os.path.exists(RUTA_JSON):
        config = (
            ConfiguracionGlobal(tasa_actual)
            if tasa_actual is not None
            else iniciar_config()
        )
        if not config:
            raise ErrorEnLeerJSON
        return Cartera(config)

    try:
        with open(RUTA_JSON, "r", encoding="utf-8") as r:
            d = json.load(r)

        if isinstance(d, dict) and "configuracion" in d:
            config = ConfiguracionGlobal.from_dict(d["configuracion"])
            if tasa_actual is not None and tasa_actual > 0:
                config.actualizar_tasa_bcv(tasa_actual)
        else:
            config = (
                ConfiguracionGlobal(tasa_actual)
                if tasa_actual is not None
                else iniciar_config()
            )
            if not config:
                raise ErrorEnLeerJSON

        return Cartera.from_dict(d, configuracion=config)
    except (FileNotFoundError, json.JSONDecodeError, OSError) as e:
        config = (
            ConfiguracionGlobal(tasa_actual)
            if tasa_actual is not None
            else iniciar_config()
        )
        if not config:
            raise ErrorEnLeerJSON from e
        return Cartera(config)
