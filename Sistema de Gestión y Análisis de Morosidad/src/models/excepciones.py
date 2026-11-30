"""Excepciones de dominio personalizadas para Sistema de Gestión y Análisis de Morosidad.

Define una jerarquía clara de errores de negocio para que los distintos bloques
del sistema (configuración, entidades, persistencia, operaciones, riesgo e UI)
puedan capturar y reportar fallos de forma precisa y desacoplada.
"""


class FiaoSmartError(Exception):
    """Excepción base para todos los errores de dominio en FiaoSmart."""


class FormatoInvalidoError(FiaoSmartError):
    """Se lanza cuando un dato textual (cédula, teléfono, nombre, fecha) no cumple el formato."""


class MontoInvalidoError(FiaoSmartError):
    """Se lanza cuando un monto monetario es nulo, no numérico, negativo o cero."""


class TasaBCVInvalidaError(MontoInvalidoError):
    """Se lanza cuando la tasa de cambio BCV es inválida (<= 0 o no numérica)."""


class ConfiguracionInvalidaError(FiaoSmartError):
    """Se lanza cuando un parámetro de configuración global está fuera de rango."""


class CedulaDuplicadaError(FiaoSmartError):
    """Se lanza al intentar registrar una cédula que ya existe en la cartera."""


class ClienteNoEncontradoError(FiaoSmartError):
    """Se lanza al consultar u operar sobre una cédula no registrada en la cartera."""


class LimiteCreditoExcedidoError(FiaoSmartError):
    """Se lanza cuando un nuevo cargo supera el límite de crédito global en USD."""


class OperacionNoPermitidaError(FiaoSmartError):
    """Se lanza ante operaciones inválidas según el estado o saldo del cliente."""

class ErrorEnLeerJSON(FiaoSmartError):
    """Se lanza ante un error en la lectura del archivo JSON."""
