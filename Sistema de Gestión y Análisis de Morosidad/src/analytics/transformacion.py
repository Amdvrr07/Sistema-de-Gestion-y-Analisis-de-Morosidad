"""Bloque 6: Transformación de entidades POO y evaluaciones del Bloque 5 a DataFrames.

Actúa como puente limpio entre ``Cartera`` (Bloque 2), ``ConfiguracionGlobal``
(Bloque 1) y ``MotorRiesgo`` (Bloque 5), construyendo tablas planas, tipadas y
enriquecidas listas para indicadores financieros y visualizaciones.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from src.models.cartera import Cartera
from src.models.cliente import ESTADO_ARCHIVADO
from src.models.validadores import validar_fecha
from src.services.motor_riesgo import MotorRiesgo

COLUMNAS_CLIENTES = [
    "cedula",
    "nombre",
    "telefono",
    "estado",
    "saldo_usd",
    "saldo_bs",
    "total_cargos_usd",
    "total_abonos_usd",
    "porcentaje_limite",
    "dias_deuda",
    "dias_sin_abono",
    "porcentaje_dias",
    "cantidad_movimientos",
    "fecha_registro",
    "fecha_inicio_deuda",
    "excede_limite",
    "en_mora_tiempo",
    "indice_riesgo",
    "semaforo",
    "motivos",
]

COLUMNAS_MOVIMIENTOS = [
    "id_movimiento",
    "fecha",
    "mes",
    "semana",
    "tipo",
    "monto_bs",
    "tasa_bcv",
    "monto_usd",
    "descripcion",
    "cedula",
    "nombre",
    "estado",
]


def construir_dataframe_clientes(
    cartera: Cartera,
    fecha_referencia: datetime | str | None = None,
    motor_riesgo: MotorRiesgo | None = None,
) -> pd.DataFrame:
    """Construye un DataFrame enriquecido usando ``MotorRiesgo`` como fuente única de verdad.

    Las cuentas con borrado lógico (``Archivado``) conservan su historial pero se
    etiquetan como ``'Archivado'`` en la columna ``semaforo`` con ``indice_riesgo=0.0``
    para separarlas de la cartera operativa y de las alertas activas.

    Args:
        cartera: Instancia válida de ``Cartera``.
        fecha_referencia: Fecha de corte para calcular ``dias_deuda`` y ``dias_sin_abono``.
        motor_riesgo: Instancia opcional de ``MotorRiesgo`` (si es ``None`` se crea una).

    Returns:
        ``pd.DataFrame`` con el esquema ``COLUMNAS_CLIENTES``.
    """
    if not isinstance(cartera, Cartera):
        raise TypeError("Se requiere una instancia válida de Cartera.")

    ref = validar_fecha(fecha_referencia)
    motor = motor_riesgo if motor_riesgo is not None else MotorRiesgo(cartera)
    config = cartera.configuracion
    limite_usd = config.limite_credito_usd
    umbral_dias = config.umbral_dias_sin_abono

    filas: list[dict[str, Any]] = []
    for cliente in cartera:
        ev = motor.evaluar_cliente(cliente, fecha_referencia=ref)
        es_archivado = cliente.estado == ESTADO_ARCHIVADO

        filas.append(
            {
                "cedula": ev.cedula,
                "nombre": ev.nombre,
                "telefono": ev.telefono,
                "estado": ev.estado,
                "saldo_usd": float(ev.saldo_usd),
                "saldo_bs": float(ev.saldo_bs),
                "total_cargos_usd": float(cliente.total_cargos_usd),
                "total_abonos_usd": float(cliente.total_abonos_usd),
                "porcentaje_limite": float(ev.porcentaje_limite),
                "dias_deuda": int(ev.dias_deuda),
                "dias_sin_abono": int(ev.dias_sin_abono),
                "porcentaje_dias": float(ev.porcentaje_dias),
                "cantidad_movimientos": int(len(cliente)),
                "fecha_registro": cliente.fecha_registro,
                "fecha_inicio_deuda": cliente.fecha_inicio_deuda,
                "excede_limite": False if es_archivado else bool(ev.saldo_usd > limite_usd),
                "en_mora_tiempo": (
                    False if es_archivado else bool(ev.saldo_usd > 0 and ev.dias_sin_abono > umbral_dias)
                ),
                "indice_riesgo": 0.0 if es_archivado else float(ev.indice_riesgo),
                "semaforo": ESTADO_ARCHIVADO if es_archivado else str(ev.semaforo),
                "motivos": "" if es_archivado else " | ".join(ev.motivos),
            }
        )

    if not filas:
        return pd.DataFrame(columns=COLUMNAS_CLIENTES)

    df = pd.DataFrame(filas)
    df["fecha_registro"] = pd.to_datetime(df["fecha_registro"], errors="coerce")
    df["fecha_inicio_deuda"] = pd.to_datetime(df["fecha_inicio_deuda"], errors="coerce")

    return (
        df[COLUMNAS_CLIENTES]
        .sort_values(
            by=["indice_riesgo", "saldo_usd", "dias_sin_abono"],
            ascending=[False, False, False],
        )
        .reset_index(drop=True)
    )


def construir_dataframe_movimientos(cartera: Cartera) -> pd.DataFrame:
    """Construye un DataFrame cronológico plano con todos los movimientos de la cartera.

    Args:
        cartera: Instancia válida de ``Cartera``.

    Returns:
        ``pd.DataFrame`` con el esquema ``COLUMNAS_MOVIMIENTOS`` ordenado por fecha.
    """
    if not isinstance(cartera, Cartera):
        raise TypeError("Se requiere una instancia válida de Cartera.")

    filas: list[dict[str, Any]] = []
    for cliente in cartera:
        for mov in cliente.movimientos:
            fila = mov.to_dict()
            fila["cedula"] = cliente.cedula
            fila["nombre"] = cliente.nombre
            fila["estado"] = cliente.estado
            filas.append(fila)

    if not filas:
        return pd.DataFrame(columns=COLUMNAS_MOVIMIENTOS)

    df = pd.DataFrame(filas)
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df["monto_bs"] = pd.to_numeric(df["monto_bs"], errors="coerce").fillna(0.0)
    df["tasa_bcv"] = pd.to_numeric(df["tasa_bcv"], errors="coerce").fillna(0.0)
    df["monto_usd"] = pd.to_numeric(df["monto_usd"], errors="coerce").fillna(0.0)
    df["mes"] = df["fecha"].dt.strftime("%Y-%m")
    df["semana"] = df["fecha"].dt.to_period("W").astype(str)

    return df[COLUMNAS_MOVIMIENTOS].sort_values(by="fecha", ascending=True).reset_index(drop=True)
