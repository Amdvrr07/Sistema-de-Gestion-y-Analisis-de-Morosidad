"""Módulo de entidades de dominio, validadores y cartera (Bloque 2)."""

from .cartera import Cartera
from .cliente import (
    ESTADO_ACTIVO,
    ESTADO_ARCHIVADO,
    ESTADO_EN_ALERTA,
    ESTADO_SOLVENTE,
    ESTADOS_VALIDOS,
    Cliente,
)
from .excepciones import (
    CedulaDuplicadaError,
    ClienteNoEncontradoError,
    ConfiguracionInvalidaError,
    FiaoSmartError,
    FormatoInvalidoError,
    LimiteCreditoExcedidoError,
    MontoInvalidoError,
    OperacionNoPermitidaError,
    TasaBCVInvalidaError,
)
from .movimiento import TIPO_ABONO, TIPO_CARGO, TIPOS_MOVIMIENTO_VALIDOS, Movimiento

__all__ = [
    "Cartera",
    "Cliente",
    "Movimiento",
    "ESTADO_ACTIVO",
    "ESTADO_EN_ALERTA",
    "ESTADO_SOLVENTE",
    "ESTADO_ARCHIVADO",
    "ESTADOS_VALIDOS",
    "TIPO_CARGO",
    "TIPO_ABONO",
    "TIPOS_MOVIMIENTO_VALIDOS",
    "FiaoSmartError",
    "FormatoInvalidoError",
    "MontoInvalidoError",
    "TasaBCVInvalidaError",
    "CedulaDuplicadaError",
    "ClienteNoEncontradoError",
    "LimiteCreditoExcedidoError",
    "OperacionNoPermitidaError",
    "ConfiguracionInvalidaError",
]
