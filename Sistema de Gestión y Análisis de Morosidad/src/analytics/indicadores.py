"""Bloque 6: Cálculo de indicadores clave (KPIs) y estadística descriptiva (Pandas + NumPy).

Genera métricas listas para ser mostradas tanto en consola como en un dashboard
interactivo (Streamlit) o en el reporte ejecutivo del proyecto SIC 2026.
"""

from __future__ import annotations

from datetime import datetime
import os
from typing import Any

import numpy as np
import pandas as pd

from src.models.cartera import Cartera
from src.models.cliente import ESTADO_ARCHIVADO
from src.models.movimiento import TIPO_ABONO, TIPO_CARGO
from src.services.motor_riesgo import SEMAFORO_AMARILLO, SEMAFORO_ROJO
from src.analytics.transformacion import (
    construir_dataframe_clientes,
    construir_dataframe_movimientos,
)


def calcular_indicadores_cartera(
    cartera: Cartera,
    df_clientes: pd.DataFrame | None = None,
    df_movimientos: pd.DataFrame | None = None,
    fecha_referencia: datetime | str | None = None,
) -> dict[str, Any]:
    """Calcula el conjunto completo de KPIs financieros y de morosidad de la cartera.

    Args:
        cartera: Instancia válida de ``Cartera``.
        df_clientes: DataFrame enriquecido opcional (se construye si es ``None``).
        df_movimientos: DataFrame de movimientos opcional (se construye si es ``None``).
        fecha_referencia: Fecha de corte para antigüedad de deuda.

    Returns:
        Diccionario estructurado con totales, tasas, percentiles NumPy,
        concentración Top 5 y ahorro cambiario por anclaje en USD.
    """
    if df_clientes is None:
        df_clientes = construir_dataframe_clientes(cartera, fecha_referencia=fecha_referencia)
    if df_movimientos is None:
        df_movimientos = construir_dataframe_movimientos(cartera)

    config = cartera.configuracion
    deuda_total_usd = float(cartera.deuda_total_usd(incluir_archivados=False))
    deuda_total_bs = float(cartera.deuda_total_bs(incluir_archivados=False))

    total_clientes = int(len(df_clientes))
    resumen_movs = cartera.resumen_movimientos_por_tipo()
    total_cargos_usd = float(resumen_movs.get(TIPO_CARGO, {}).get("total_usd", 0.0))
    total_abonos_usd = float(resumen_movs.get(TIPO_ABONO, {}).get("total_usd", 0.0))
    tasa_recuperacion_pct = (
        round((total_abonos_usd / total_cargos_usd) * 100.0, 2)
        if total_cargos_usd > 0
        else 0.0
    )

    if df_clientes.empty:
        conteo_semaforo: dict[str, int] = {}
        conteo_estado: dict[str, int] = {}
        deudores = df_clientes
        clientes_en_riesgo = df_clientes
        clientes_criticos = df_clientes
    else:
        operativos = df_clientes[df_clientes["estado"] != ESTADO_ARCHIVADO]
        conteo_semaforo = {
            str(k): int(v) for k, v in df_clientes["semaforo"].value_counts().items()
        }
        conteo_estado = {
            str(k): int(v) for k, v in df_clientes["estado"].value_counts().items()
        }
        deudores = operativos[operativos["saldo_usd"] > 0.0]
        clientes_en_riesgo = operativos[
            operativos["semaforo"].isin([SEMAFORO_ROJO, SEMAFORO_AMARILLO])
        ]
        clientes_criticos = operativos[operativos["semaforo"] == SEMAFORO_ROJO]

    # Cartera en riesgo (Rojo + Amarillo, alineado con MotorRiesgo) y crítica (solo Rojo)
    cartera_riesgo_usd = (
        round(float(clientes_en_riesgo["saldo_usd"].sum()), 2)
        if not clientes_en_riesgo.empty
        else 0.0
    )
    cartera_riesgo_pct = (
        round((cartera_riesgo_usd / deuda_total_usd) * 100.0, 2)
        if deuda_total_usd > 0
        else 0.0
    )
    cartera_critica_rojo_usd = (
        round(float(clientes_criticos["saldo_usd"].sum()), 2)
        if not clientes_criticos.empty
        else 0.0
    )
    cartera_critica_rojo_pct = (
        round((cartera_critica_rojo_usd / deuda_total_usd) * 100.0, 2)
        if deuda_total_usd > 0
        else 0.0
    )

    # Estadísticas descriptivas con NumPy sobre clientes con deuda activa
    if not deudores.empty:
        saldos_arr = deudores["saldo_usd"].to_numpy(dtype=float)
        dias_arr = deudores["dias_sin_abono"].to_numpy(dtype=float)
        promedio_deuda = round(float(np.mean(saldos_arr)), 2)
        mediana_deuda = round(float(np.median(saldos_arr)), 2)
        desviacion_std = round(float(np.std(saldos_arr)), 2)
        percentil_75 = round(float(np.percentile(saldos_arr, 75)), 2)
        percentil_90 = round(float(np.percentile(saldos_arr, 90)), 2)
        max_deuda = round(float(np.max(saldos_arr)), 2)
        promedio_dias = round(float(np.mean(dias_arr)), 1)
        max_dias = int(np.max(dias_arr))

        # Concentración Pareto: cuánto representan los 5 mayores deudores
        top5_usd = float(deudores.nlargest(5, "saldo_usd")["saldo_usd"].sum())
        concentracion_top5_pct = (
            round((top5_usd / deuda_total_usd) * 100.0, 2)
            if deuda_total_usd > 0
            else 0.0
        )
    else:
        promedio_deuda = mediana_deuda = desviacion_std = 0.0
        percentil_75 = percentil_90 = max_deuda = 0.0
        promedio_dias = 0.0
        max_dias = 0
        concentracion_top5_pct = 0.0

    # Impacto cambiario: deuda activa valuada a tasa promedio histórica de cargos vs. tasa BCV actual
    cargos_df = (
        df_movimientos[df_movimientos["tipo"] == TIPO_CARGO]
        if not df_movimientos.empty
        else pd.DataFrame()
    )
    if not cargos_df.empty and deuda_total_usd > 0:
        tasa_promedio_historica = round(float(cargos_df["tasa_bcv"].mean()), 2)
        valor_sin_anclaje_bs = round(deuda_total_usd * tasa_promedio_historica, 2)
        capital_protegido_bs = round(max(0.0, deuda_total_bs - valor_sin_anclaje_bs), 2)
        variacion_cambiaria_pct = (
            round(((config.tasa_bcv - tasa_promedio_historica) / tasa_promedio_historica) * 100.0, 2)
            if tasa_promedio_historica > 0
            else 0.0
        )
    else:
        tasa_promedio_historica = float(config.tasa_bcv)
        valor_sin_anclaje_bs = deuda_total_bs
        capital_protegido_bs = 0.0
        variacion_cambiaria_pct = 0.0

    return {
        "comercio": config.nombre_comercio,
        "tasa_bcv_vigente": float(config.tasa_bcv),
        "limite_credito_usd": float(config.limite_credito_usd),
        "umbral_dias_sin_abono": int(config.umbral_dias_sin_abono),
        "total_clientes": total_clientes,
        "clientes_con_deuda": int(len(deudores)),
        "clientes_en_riesgo": int(len(clientes_en_riesgo)),
        "clientes_criticos": int(len(clientes_criticos)),
        "conteo_por_estado": conteo_estado,
        "conteo_por_semaforo": conteo_semaforo,
        "deuda_total_usd": deuda_total_usd,
        "deuda_total_bs": deuda_total_bs,
        "total_cargos_usd": total_cargos_usd,
        "total_abonos_usd": total_abonos_usd,
        "tasa_recuperacion_pct": tasa_recuperacion_pct,
        "cartera_en_riesgo_usd": cartera_riesgo_usd,
        "cartera_en_riesgo_pct": cartera_riesgo_pct,
        "cartera_critica_rojo_usd": cartera_critica_rojo_usd,
        "cartera_critica_rojo_pct": cartera_critica_rojo_pct,
        "concentracion_top5_pct": concentracion_top5_pct,
        "estadisticas_deuda_usd": {
            "promedio": promedio_deuda,
            "mediana": mediana_deuda,
            "desviacion_std": desviacion_std,
            "percentil_75": percentil_75,
            "percentil_90": percentil_90,
            "maximo": max_deuda,
        },
        "estadisticas_mora_dias": {
            "promedio_dias_sin_abono": promedio_dias,
            "max_dias_sin_abono": max_dias,
        },
        "impacto_cambiario": {
            "tasa_promedio_historica": tasa_promedio_historica,
            "valor_sin_anclaje_bs": valor_sin_anclaje_bs,
            "valor_actualizado_bs": deuda_total_bs,
            "capital_protegido_bs": capital_protegido_bs,
            "variacion_cambiaria_pct": variacion_cambiaria_pct,
        },
    }


def resumen_top_morosos(
    df_clientes: pd.DataFrame,
    top_n: int = 10,
    ordenar_por: str = "saldo_usd",
) -> pd.DataFrame:
    """Retorna el ranking Top N de clientes con deuda activa ordenados en O(n log n).

    Args:
        df_clientes: DataFrame enriquecido de clientes.
        top_n: Cantidad máxima de clientes a devolver.
        ordenar_por: Columna principal de ranking (``'saldo_usd'``, ``'dias_sin_abono'``,
            ``'dias_deuda'`` o ``'indice_riesgo'``).
    """
    if df_clientes.empty:
        return df_clientes.copy()

    columnas_validas = {"saldo_usd", "dias_sin_abono", "dias_deuda", "indice_riesgo"}
    criterio = ordenar_por if ordenar_por in columnas_validas else "saldo_usd"

    deudores = df_clientes[
        (df_clientes["saldo_usd"] > 0.0) & (df_clientes["estado"] != ESTADO_ARCHIVADO)
    ].copy()
    if deudores.empty:
        return deudores

    return (
        deudores.sort_values(
            by=[criterio, "saldo_usd", "dias_sin_abono"],
            ascending=[False, False, False],
        )
        .head(max(1, int(top_n)))
        .reset_index(drop=True)
    )


def resumen_evolucion_temporal(
    df_movimientos: pd.DataFrame,
    frecuencia: str = "ME",
) -> pd.DataFrame:
    """Agrupa cargos y abonos en USD por período mensual (``'ME'``) o semanal (``'W'``).

    Returns:
        DataFrame con columnas ``periodo``, ``cargos_usd``, ``abonos_usd``,
        ``flujo_neto_usd`` y ``deuda_neta_acumulada_usd``.
    """
    columnas = [
        "periodo",
        "cargos_usd",
        "abonos_usd",
        "flujo_neto_usd",
        "deuda_neta_acumulada_usd",
    ]
    if df_movimientos.empty:
        return pd.DataFrame(columns=columnas)

    df = df_movimientos.dropna(subset=["fecha"]).copy()
    if df.empty:
        return pd.DataFrame(columns=columnas)

    df = df.set_index("fecha")
    cargos = (
        df[df["tipo"] == TIPO_CARGO]["monto_usd"]
        .resample(frecuencia)
        .sum()
        .rename("cargos_usd")
    )
    abonos = (
        df[df["tipo"] == TIPO_ABONO]["monto_usd"]
        .resample(frecuencia)
        .sum()
        .rename("abonos_usd")
    )

    tabla = pd.concat([cargos, abonos], axis=1).fillna(0.0).sort_index()
    tabla["flujo_neto_usd"] = (tabla["cargos_usd"] - tabla["abonos_usd"]).round(2)
    tabla["deuda_neta_acumulada_usd"] = tabla["flujo_neto_usd"].cumsum().clip(lower=0.0).round(2)
    tabla["cargos_usd"] = tabla["cargos_usd"].round(2)
    tabla["abonos_usd"] = tabla["abonos_usd"].round(2)

    formato = "%Y-%m" if frecuencia in ("ME", "M") else "%Y-%m-%d"
    tabla.insert(0, "periodo", tabla.index.strftime(formato))
    return tabla.reset_index(drop=True)[columnas]


def _quitar_zona_horaria_fechas(df: pd.DataFrame) -> pd.DataFrame:
    """Normaliza columnas datetime eliminando tzinfo para compatibilidad con Excel."""
    copia = df.copy()
    for col in copia.columns:
        if isinstance(copia[col].dtype, pd.DatetimeTZDtype):
            copia[col] = copia[col].dt.tz_localize(None)
    return copia


def exportar_reporte_excel(
    df_clientes: pd.DataFrame,
    df_movimientos: pd.DataFrame,
    indicadores: dict[str, Any],
    ruta_salida: str,
) -> str | None:
    """Exporta un libro Excel multi-hoja (`Clientes`, `Movimientos`, `KPIs`) con openpyxl.

    Returns:
        Ruta generada si la exportación tuvo éxito, o ``None`` si falta ``openpyxl``
        u ocurre un error de escritura.
    """
    carpeta = os.path.dirname(os.path.abspath(ruta_salida))
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)

    est = indicadores.get("estadisticas_deuda_usd", {})
    mora = indicadores.get("estadisticas_mora_dias", {})
    imp = indicadores.get("impacto_cambiario", {})

    filas_kpis = [
        ("Comercio", indicadores.get("comercio", "")),
        ("Tasa BCV vigente (Bs/USD)", indicadores.get("tasa_bcv_vigente", 0.0)),
        ("Límite de crédito (USD)", indicadores.get("limite_credito_usd", 0.0)),
        ("Umbral días sin abono", indicadores.get("umbral_dias_sin_abono", 0)),
        ("Total clientes", indicadores.get("total_clientes", 0)),
        ("Clientes con deuda", indicadores.get("clientes_con_deuda", 0)),
        ("Clientes en riesgo (Rojo+Amarillo)", indicadores.get("clientes_en_riesgo", 0)),
        ("Clientes críticos (solo Rojo)", indicadores.get("clientes_criticos", 0)),
        ("Deuda total activa (USD)", indicadores.get("deuda_total_usd", 0.0)),
        ("Deuda total activa (Bs)", indicadores.get("deuda_total_bs", 0.0)),
        ("Total fiado histórico (USD)", indicadores.get("total_cargos_usd", 0.0)),
        ("Total cobrado histórico (USD)", indicadores.get("total_abonos_usd", 0.0)),
        ("Tasa de recuperación (%)", indicadores.get("tasa_recuperacion_pct", 0.0)),
        ("Cartera en riesgo Rojo+Amarillo (USD)", indicadores.get("cartera_en_riesgo_usd", 0.0)),
        ("Cartera en riesgo Rojo+Amarillo (%)", indicadores.get("cartera_en_riesgo_pct", 0.0)),
        ("Cartera crítica solo Rojo (USD)", indicadores.get("cartera_critica_rojo_usd", 0.0)),
        ("Cartera crítica solo Rojo (%)", indicadores.get("cartera_critica_rojo_pct", 0.0)),
        ("Concentración Top 5 (%)", indicadores.get("concentracion_top5_pct", 0.0)),
        ("Deuda promedio (USD)", est.get("promedio", 0.0)),
        ("Deuda mediana (USD)", est.get("mediana", 0.0)),
        ("Desviación estándar deuda (USD)", est.get("desviacion_std", 0.0)),
        ("Percentil 75 deuda (USD)", est.get("percentil_75", 0.0)),
        ("Percentil 90 deuda (USD)", est.get("percentil_90", 0.0)),
        ("Deuda máxima (USD)", est.get("maximo", 0.0)),
        ("Promedio días sin abono", mora.get("promedio_dias_sin_abono", 0.0)),
        ("Máximo días sin abono", mora.get("max_dias_sin_abono", 0)),
        ("Tasa promedio histórica (Bs/USD)", imp.get("tasa_promedio_historica", 0.0)),
        ("Valor sin anclaje (Bs)", imp.get("valor_sin_anclaje_bs", 0.0)),
        ("Capital protegido BCV (Bs)", imp.get("capital_protegido_bs", 0.0)),
        ("Variación cambiaria (%)", imp.get("variacion_cambiaria_pct", 0.0)),
    ]
    df_kpis = pd.DataFrame(filas_kpis, columns=["Indicador", "Valor"])

    df_cli_xlsx = _quitar_zona_horaria_fechas(df_clientes)
    df_mov_xlsx = _quitar_zona_horaria_fechas(df_movimientos)

    try:
        with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
            df_cli_xlsx.to_excel(writer, sheet_name="Clientes", index=False)
            df_mov_xlsx.to_excel(writer, sheet_name="Movimientos", index=False)
            df_kpis.to_excel(writer, sheet_name="KPIs", index=False)
        return ruta_salida
    except (ImportError, OSError, ValueError):
        return None
