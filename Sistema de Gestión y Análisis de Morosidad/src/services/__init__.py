"""Paquete de servicios y lógica de aplicación (Bloques 4 y 5).

Expone ``OperacionesNegocio`` (Bloque 4) y ``MotorRiesgo`` (Bloque 5) para
gestionar cartera, riesgo y alertas de manera desacoplada respecto a la UI.
"""

from .motor_riesgo import (
    SEMAFORO_AMARILLO,
    SEMAFORO_ROJO,
    SEMAFORO_SIN_DEUDA,
    SEMAFORO_VERDE,
    EvaluacionRiesgo,
    MotorRiesgo,
)
from .operaciones_negocio import OperacionesNegocio

__all__ = [
    "OperacionesNegocio",
    "MotorRiesgo",
    "EvaluacionRiesgo",
    "SEMAFORO_ROJO",
    "SEMAFORO_AMARILLO",
    "SEMAFORO_VERDE",
    "SEMAFORO_SIN_DEUDA",
]
