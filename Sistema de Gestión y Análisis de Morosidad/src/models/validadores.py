"""Funciones de validación y normalización de datos de entrada (Bloque 2).

Implementa validaciones estrictas mediante expresiones regulares (``re``),
limpieza de cadenas (``.strip()``, ``.title()``, ``.upper()``), aritmética
decimal exacta y manejo robusto de excepciones (``try / except / else / finally``).
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from .excepciones import (
    ConfiguracionInvalidaError,
    FormatoInvalidoError,
    MontoInvalidoError,
    TasaBCVInvalidaError,
)

# Patrón oficial de cédula venezolana: prefijo V o E, guion y entre 6 y 9 dígitos.
_PATRON_CEDULA = re.compile(r"^[VE]-\d{6,9}$")

# Patrón para teléfonos venezolanos: operadoras móviles (0412/0414/0416/0424/0426)
# o fijos nacionales (02XX), admitiendo prefijo +58, espacios o guiones opcionales.
_PATRON_TELEFONO = re.compile(
    r"^(?:\+58[\s-]?|0)(4(?:12|14|16|24|26)|2\d{2})[\s-]?(\d{3})[\s-]?(\d{4})$"
)

# Patrón para nombres y apellidos (letras latinas con acentos/ñ, espacios, guion o apóstrofe).
_PATRON_NOMBRE = re.compile(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+(?:[\s'\-][A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+)*$")


def validar_y_normalizar_cedula(cedula: Any) -> str:
    """Valida y normaliza una cédula venezolana al formato ``V-12345678`` o ``E-12345678``.

    Args:
        cedula: Cadena con la cédula a validar.

    Returns:
        Cédula limpia en mayúsculas con formato ``[VE]-XXXXXXX``.

    Raises:
        FormatoInvalidoError: Si no es una cadena válida o no cumple el patrón.
    """
    if not isinstance(cedula, str):
        raise FormatoInvalidoError(
            "La cédula debe ser una cadena de texto con formato 'V-12345678' o 'E-12345678'."
        )

    cedula_limpia = cedula.strip().upper()
    if not _PATRON_CEDULA.match(cedula_limpia):
        raise FormatoInvalidoError(
            f"Formato de cédula inválido: '{cedula}'. Use 'V-12345678' o 'E-12345678' (6 a 9 dígitos)."
        )
    return cedula_limpia


def validar_y_normalizar_telefono(telefono: Any) -> str:
    """Valida y normaliza un número telefónico venezolano al formato ``0XXX-XXXXXXX``.

    Acepta variantes comunes como ``04141234567``, ``0414-1234567``,
    ``+58 414 123 4567`` o teléfonos fijos ``0212-1234567``.

    Args:
        telefono: Cadena con el número telefónico.

    Returns:
        Teléfono normalizado en formato ``0XXX-XXXXXXX``.

    Raises:
        FormatoInvalidoError: Si el formato o código de operadora/área es inválido.
    """
    if not isinstance(telefono, str):
        raise FormatoInvalidoError("El teléfono debe ser una cadena de texto válida.")

    telefono_limpio = telefono.strip()
    coincidencia = _PATRON_TELEFONO.match(telefono_limpio)
    if not coincidencia:
        raise FormatoInvalidoError(
            f"Teléfono venezolano inválido: '{telefono}'. "
            "Ejemplo válido: '0414-1234567' o '+58 412 1234567'."
        )

    codigo_area, bloque_1, bloque_2 = coincidencia.groups()
    return f"0{codigo_area}-{bloque_1}{bloque_2}"


def validar_y_normalizar_nombre(nombre: Any, min_longitud: int = 2) -> str:
    """Limpia y valida el nombre de un cliente o comercio.

    Elimina espacios redundantes, aplica ``.title()`` y verifica que contenga
    únicamente caracteres alfabéticos válidos.

    Args:
        nombre: Nombre completo o razón social corta.
        min_longitud: Cantidad mínima de caracteres tras limpiar espacios.

    Returns:
        Nombre normalizado en formato Título.

    Raises:
        FormatoInvalidoError: Si el nombre está vacío, es muy corto o contiene dígitos/símbolos.
    """
    if not isinstance(nombre, str):
        raise FormatoInvalidoError("El nombre debe ser una cadena de texto.")

    nombre_limpio = " ".join(nombre.strip().split()).title()
    if len(nombre_limpio) < min_longitud or not _PATRON_NOMBRE.match(nombre_limpio):
        raise FormatoInvalidoError(
            f"Nombre inválido: '{nombre}'. Debe tener al menos {min_longitud} letras y sin números."
        )
    return nombre_limpio


def validar_texto_comercio(texto: Any, min_longitud: int = 2) -> str:
    """Limpia y valida el nombre de un microcomercio (permite dígitos y signos básicos)."""
    if not isinstance(texto, str):
        raise ConfiguracionInvalidaError("El nombre del comercio debe ser texto.")

    limpio = " ".join(texto.strip().split())
    if len(limpio) < min_longitud:
        raise ConfiguracionInvalidaError(
            f"El nombre del comercio debe tener al menos {min_longitud} caracteres."
        )
    return limpio


def _parsear_decimal_positivo(
    valor: Any,
    nombre_campo: str,
    clase_error: type[Exception],
) -> Decimal:
    """Convierte un valor numérico a ``Decimal`` positivo usando manejo explícito de excepciones."""
    if isinstance(valor, bool) or valor is None:
        raise clase_error(f"El campo '{nombre_campo}' debe ser un número positivo válido.")

    conversion_exitosa = False
    resultado: Decimal | None = None
    try:
        texto_valor = str(valor).strip()
        resultado = Decimal(texto_valor)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise clase_error(
            f"Valor no numérico para '{nombre_campo}': {valor!r}."
        ) from exc
    else:
        if not resultado.is_finite() or resultado <= Decimal("0"):
            raise clase_error(
                f"El campo '{nombre_campo}' debe ser estrictamente mayor que cero (recibido: {valor!r})."
            )
        conversion_exitosa = True
    finally:
        if not conversion_exitosa:
            resultado = None

    assert resultado is not None
    return resultado


def validar_monto_positivo(
    monto: Any,
    nombre_campo: str = "monto",
    decimales: int = 2,
) -> float:
    """Valida que un monto sea numérico, finito y estrictamente positivo.

    Args:
        monto: Valor numérico (``int``, ``float``, ``Decimal`` o cadena numérica).
        nombre_campo: Nombre descriptivo para el mensaje de error.
        decimales: Precisión decimal de redondeo (``ROUND_HALF_UP``).

    Returns:
        Monto redondeado como ``float``.

    Raises:
        MontoInvalidoError: Si el monto es inválido, negativo o cero.
    """
    cuantizador = Decimal(10) ** -decimales
    decimal_val = _parsear_decimal_positivo(monto, nombre_campo, MontoInvalidoError)
    redondeado = decimal_val.quantize(cuantizador, rounding=ROUND_HALF_UP)
    if redondeado <= Decimal("0"):
        raise MontoInvalidoError(
            f"El campo '{nombre_campo}' es demasiado pequeño tras redondear a {decimales} decimales."
        )
    return float(redondeado)


def validar_tasa_bcv(tasa: Any) -> float:
    """Valida la tasa de cambio BCV (Bs por 1 USD) permitiendo hasta 4 decimales."""
    decimal_val = _parsear_decimal_positivo(tasa, "tasa_bcv", TasaBCVInvalidaError)
    redondeado = decimal_val.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    if redondeado <= Decimal("0"):
        raise TasaBCVInvalidaError("La tasa BCV debe ser mayor que cero.")
    return float(redondeado)


def validar_entero_positivo(valor: Any, nombre_campo: str = "valor") -> int:
    """Valida que un parámetro de configuración sea un entero estrictamente positivo."""
    if isinstance(valor, bool) or valor is None:
        raise ConfiguracionInvalidaError(
            f"El campo '{nombre_campo}' debe ser un número entero positivo."
        )

    if isinstance(valor, float) and not valor.is_integer():
        raise ConfiguracionInvalidaError(
            f"El campo '{nombre_campo}' no admite decimales (recibido: {valor!r})."
        )

    try:
        entero = int(valor) if not isinstance(valor, str) else int(valor.strip())
    except (ValueError, TypeError) as exc:
        raise ConfiguracionInvalidaError(
            f"El campo '{nombre_campo}' debe ser un entero válido (recibido: {valor!r})."
        ) from exc
    else:
        if entero <= 0:
            raise ConfiguracionInvalidaError(
                f"El campo '{nombre_campo}' debe ser mayor o igual a 1 (recibido: {entero})."
            )
        return entero


def validar_fecha(fecha: datetime | str | None = None) -> datetime:
    """Valida y normaliza una fecha desde ``datetime``, cadena ISO-8601 o ``None``.

    Args:
        fecha: Objeto ``datetime``, cadena en formato ISO-8601 o ``None`` (usa fecha actual).

    Returns:
        Instancia ``datetime``.

    Raises:
        FormatoInvalidoError: Si la fecha tiene un tipo o formato no reconocido.
    """
    if fecha is None:
        return datetime.now()
    if isinstance(fecha, datetime):
        return fecha
    if isinstance(fecha, str):
        try:
            fecha_parseada = datetime.fromisoformat(fecha.strip())
        except ValueError as exc:
            raise FormatoInvalidoError(
                f"Formato de fecha ISO-8601 inválido: '{fecha}'."
            ) from exc
        else:
            return fecha_parseada

    raise FormatoInvalidoError(
        f"Tipo de fecha inválido: se esperaba datetime, str o None, no {type(fecha).__name__}."
    )


def calcular_equivalente_usd(monto_bs: float, tasa_bcv: float) -> float:
    """Calcula el equivalente en USD congelado con redondeo contable a 2 decimales."""
    bs_val = validar_monto_positivo(monto_bs, nombre_campo="monto_bs", decimales=2)
    tasa_val = validar_tasa_bcv(tasa_bcv)
    usd_decimal = (Decimal(str(bs_val)) / Decimal(str(tasa_val))).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    if usd_decimal <= Decimal("0"):
        raise MontoInvalidoError(
            "El monto en Bs es insuficiente para generar al menos $0.01 USD a la tasa BCV aplicada."
        )
    return float(usd_decimal)


def calcular_equivalente_bs(monto_usd: float, tasa_bcv: float) -> float:
    """Convierte un monto o saldo en USD a Bs usando una tasa BCV específica."""
    if isinstance(monto_usd, bool) or monto_usd is None:
        raise MontoInvalidoError("El monto en USD debe ser numérico.")

    try:
        usd_dec = Decimal(str(monto_usd))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise MontoInvalidoError(f"Monto en USD inválido: {monto_usd!r}.") from exc

    if usd_dec < Decimal("0"):
        raise MontoInvalidoError("El monto en USD no puede ser negativo.")

    tasa_val = validar_tasa_bcv(tasa_bcv)
    if usd_dec == Decimal("0"):
        return 0.0

    bs_dec = (usd_dec * Decimal(str(tasa_val))).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return float(bs_dec)
