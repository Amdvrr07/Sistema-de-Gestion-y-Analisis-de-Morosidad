"""Bloque 6: Transformación de entidades POO a DataFrames analíticos (Pandas + NumPy).

Actúa como puente limpio entre ``Cartera`` (Bloque 2), ``ConfiguracionGlobal``
(Bloque 1) y el futuro ``MotorRiesgo`` (Bloque 5), construyendo tablas planas,
tipadas y enriquecidas listas para indicadores financieros y visualizaciones.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from src.models.cartera import Cartera
from src.models.cliente import ESTADO_ARCHIVADO, ESTADO_SOLVENTE
from src.models.validadores import validar_fecha

COLUMNAS_CLIENTES = [
    "cedula",
    "nombre",
    "telefono",
    "estado",
    "saldo_usd",
    "saldo_bs",
    "total_cargos_usd",
    "total_abonos_usd",
    "porcentaje_cupo",
    "dias_sin_abono",
    "cantidad_movimientos",
    "fecha_registro",
    "fecha_inicio_deuda",
    "excede_limite",
    "en_mora_tiempo",
    "score_riesgo",
    "nivel_riesgo",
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
    evaluacion_riesgo: dict[str, dict[str, Any]] | None = None,
) -> pd.DataFrame:
    """Construye un DataFrame enriquecido con una fila por cliente de la cartera.

    Si se proporciona ``evaluacion_riesgo`` (proveniente del Bloque 5, indexado
    por cédula con claves ``score_riesgo`` y ``nivel_riesgo``), se utiliza de
    forma directa; en caso contrario, se calcula de forma vectorizada con NumPy
    a partir del porcentaje de cupo utilizado y los días sin abono.

    Args:
        cartera: Instancia válida de ``Cartera``.
        fecha_referencia: Fecha de corte para calcular ``dias_sin_abono``.
        evaluacion_riesgo: Mapa opcional ``{cedula: {"score_riesgo", "nivel_riesgo"}}``.

    Returns:
        ``pd.DataFrame`` con el esquema ``COLUMNAS_CLIENTES``.
    """
    if not isinstance(cartera, Cartera):
        raise TypeError("Se requiere una instancia válida de Cartera.")

    ref = validar_fecha(fecha_referencia)
    config = cartera.configuracion
    tasa_vigente = config.tasa_bcv
    limite_usd = config.limite_credito_usd
    umbral_dias = config.umbral_dias_sin_abono

    filas: list[dict[str, Any]] = []
    for cliente in cartera:
        saldo_usd = cliente.saldo_usd
        saldo_bs = cliente.calcular_saldo_bs(tasa_vigente)
        dias = cliente.dias_sin_abono(fecha_referencia=ref)
        porcentaje_cupo = (
            round((saldo_usd / limite_usd) * 100.0, 2) if limite_usd > 0 else 0.0
        )

        filas.append(
            {
                "cedula": cliente.cedula,
                "nombre": cliente.nombre,
                "telefono": cliente.telefono,
                "estado": cliente.estado,
                "saldo_usd": float(saldo_usd),
                "saldo_bs": float(saldo_bs),
                "total_cargos_usd": float(cliente.total_cargos_usd),
                "total_abonos_usd": float(cliente.total_abonos_usd),
                "porcentaje_cupo": float(porcentaje_cupo),
                "dias_sin_abono": int(dias),
                "cantidad_movimientos": int(len(cliente)),
                "fecha_registro": cliente.fecha_registro,
                "fecha_inicio_deuda": cliente.fecha_inicio_deuda,
                "excede_limite": bool(saldo_usd > limite_usd),
                "en_mora_tiempo": bool(saldo_usd > 0 and dias > umbral_dias),
            }
        )

    if not filas:
        return pd.DataFrame(columns=COLUMNAS_CLIENTES)

    df = pd.DataFrame(filas)
    df["fecha_registro"] = pd.to_datetime(df["fecha_registro"], errors="coerce")
    df["fecha_inicio_deuda"] = pd.to_datetime(df["fecha_inicio_deuda"], errors="coerce")

    # Cálculo vectorizado con NumPy del score de riesgo (0 a 100) y semáforo.
    # Combina 50 % utilización de cupo (tope en 150 % para reflejar sobregiros) y
    # 50 % ratio de antigüedad respecto al umbral configurado.
    ratio_cupo = np.clip(df["porcentaje_cupo"].to_numpy(dtype=float) / 100.0, 0.0, 1.5)
    ratio_tiempo = (
        np.clip(df["dias_sin_abono"].to_numpy(dtype=float) / max(umbral_dias, 1), 0.0, 2.0)
    )
    score_base = np.where(
        (df["saldo_usd"].to_numpy(dtype=float) <= 0.0)
        | (df["estado"].to_numpy() == ESTADO_ARCHIVADO),
        0.0,
        np.clip(((ratio_cupo / 1.5) * 50.0) + ((ratio_tiempo / 2.0) * 50.0), 0.0, 100.0),
    )
    df["score_riesgo"] = np.round(score_base, 2)

    condiciones_nivel = [
        df["estado"] == ESTADO_ARCHIVADO,
        (df["saldo_usd"] <= 0.0) | (df["estado"] == ESTADO_SOLVENTE),
        (df["excede_limite"]) | (df["en_mora_tiempo"]) | (df["score_riesgo"] >= 65.0),
        (df["porcentaje_cupo"] >= 70.0)
        | (df["dias_sin_abono"] >= max(1, int(umbral_dias * 0.6)))
        | (df["score_riesgo"] >= 35.0),
    ]
    etiquetas_nivel = [ESTADO_ARCHIVADO, ESTADO_SOLVENTE, "Rojo", "Amarillo"]
    df["nivel_riesgo"] = np.select(condiciones_nivel, etiquetas_nivel, default="Verde")

    # Acoplamiento opcional con Bloque 5 (MotorRiesgo): sobrescribe si está disponible.
    if evaluacion_riesgo:
        for idx, cedula in df["cedula"].items():
            datos_riesgo = evaluacion_riesgo.get(cedula)
            if isinstance(datos_riesgo, dict):
                if "score_riesgo" in datos_riesgo:
                    df.at[idx, "score_riesgo"] = float(datos_riesgo["score_riesgo"])
                if "nivel_riesgo" in datos_riesgo:
                    df.at[idx, "nivel_riesgo"] = str(datos_riesgo["nivel_riesgo"])

    return df[COLUMNAS_CLIENTES].sort_values(
        by=["score_riesgo", "saldo_usd", "dias_sin_abono"],
        ascending=[False, False, False],
    ).reset_index(drop=True)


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
