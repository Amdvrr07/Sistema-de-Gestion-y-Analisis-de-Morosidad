"""Bloque 6: Generación de visualizaciones de cartera y morosidad (Matplotlib + Seaborn).

Cada función retorna una instancia ``matplotlib.figure.Figure`` lista para:
1. Exportarse a PNG de alta resolución en ``reports/`` (para PPT y documentación).
2. Renderizarse directamente en Streamlit (``st.pyplot(fig)``) o ventanas locales.
"""

from __future__ import annotations

from datetime import datetime
import os
from typing import Any

import matplotlib
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
import numpy as np
import pandas as pd
import seaborn as sns

from src.config.parametros import ConfiguracionGlobal
from src.models.cartera import Cartera
from src.models.cliente import ESTADO_ARCHIVADO
from src.services.motor_riesgo import (
    SEMAFORO_AMARILLO,
    SEMAFORO_ROJO,
    SEMAFORO_SIN_DEUDA,
    SEMAFORO_VERDE,
    MotorRiesgo,
)
from src.analytics.indicadores import (
    calcular_indicadores_cartera,
    exportar_reporte_excel,
    resumen_evolucion_temporal,
    resumen_top_morosos,
)
from src.analytics.transformacion import (
    construir_dataframe_clientes,
    construir_dataframe_movimientos,
)

# Paleta corporativa inspirada en Samsung Innovation Campus + semáforo de riesgo
COLOR_NAVY = "#0D2554"
COLOR_SAMSUNG = "#1428A0"
COLOR_AZUL_SUAVE = "#3B82F6"
PALETA_RIESGO: dict[str, str] = {
    SEMAFORO_ROJO: "#DC2626",
    SEMAFORO_AMARILLO: "#D97706",
    SEMAFORO_VERDE: "#16A34A",
    SEMAFORO_SIN_DEUDA: "#2563EB",
    ESTADO_ARCHIVADO: "#64748B",
}

DIRECTORIO_ACTUAL = os.path.dirname(os.path.abspath(__file__))
CARPETA_REPORTES_DEFAULT = os.path.normpath(
    os.path.join(DIRECTORIO_ACTUAL, "..", "..", "reports")
)


def _aplicar_estilo_base() -> None:
    """Configura un estilo visual limpio y consistente con Seaborn."""
    sns.set_theme(style="whitegrid", context="notebook")
    matplotlib.rcParams["axes.edgecolor"] = "#CBD5E1"
    matplotlib.rcParams["grid.color"] = "#E2E8F0"
    matplotlib.rcParams["font.sans-serif"] = ["DejaVu Sans", "Segoe UI", "Arial"]


def _guardar_si_aplica(fig: Figure, ruta_salida: str | None) -> None:
    """Exporta la figura a disco en PNG (150 DPI) si se proporciona ``ruta_salida``."""
    if not ruta_salida:
        return
    carpeta = os.path.dirname(os.path.abspath(ruta_salida))
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    fig.savefig(ruta_salida, dpi=150, bbox_inches="tight", facecolor="white")


def _figura_sin_datos(titulo: str, mensaje: str) -> Figure:
    """Genera una figura limpia informando ausencia de registros para graficar."""
    _aplicar_estilo_base()
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.text(
        0.5,
        0.5,
        mensaje,
        ha="center",
        va="center",
        fontsize=11,
        color="#475569",
        bbox={"boxstyle": "round,pad=0.6", "facecolor": "#F8FAFC", "edgecolor": "#CBD5E1"},
    )
    ax.set_title(titulo, fontsize=12.5, fontweight="bold", color=COLOR_NAVY, pad=12)
    ax.axis("off")
    return fig


def graficar_top_morosos(
    df_clientes: pd.DataFrame,
    config: ConfiguracionGlobal,
    top_n: int = 10,
    ruta_salida: str | None = None,
) -> Figure:
    """Gráfico 1: Top N clientes con mayor deuda pendiente en USD + techo de crédito."""
    titulo = f"Top {top_n} Clientes con Mayor Deuda Pendiente ({config.nombre_comercio})"
    top = resumen_top_morosos(df_clientes, top_n=top_n, ordenar_por="saldo_usd")

    if top.empty:
        fig = _figura_sin_datos(titulo, "No hay clientes con deuda pendiente actualmente.")
        _guardar_si_aplica(fig, ruta_salida)
        return fig

    _aplicar_estilo_base()
    top_plot = top.iloc[::-1].reset_index(drop=True)
    colores = [PALETA_RIESGO.get(n, COLOR_SAMSUNG) for n in top_plot["semaforo"]]

    fig, ax = plt.subplots(figsize=(10.5, max(4.8, 0.52 * len(top_plot) + 1.6)))
    barras = ax.barh(
        top_plot["nombre"],
        top_plot["saldo_usd"],
        color=colores,
        edgecolor="#FFFFFF",
        height=0.66,
    )

    # Línea de referencia del límite máximo de crédito configurado
    limite = config.limite_credito_usd
    ax.axvline(
        limite,
        color="#FACC15",
        linestyle="--",
        linewidth=2.6,
        zorder=5,
        label=f"Límite de crédito (${limite:,.2f} USD)",
    )

    max_val = max(float(top_plot["saldo_usd"].max()), limite)
    ax.set_xlim(0, max_val * 1.32)

    for barra, (_, fila) in zip(barras, top_plot.iterrows()):
        valor_usd = fila["saldo_usd"]
        dias = int(fila["dias_sin_abono"])
        ax.text(
            valor_usd + (max_val * 0.015),
            barra.get_y() + barra.get_height() / 2.0,
            f"${valor_usd:,.2f} USD  |  Bs {fila['saldo_bs']:,.0f}  ({dias}d)",
            va="center",
            ha="left",
            fontsize=8.6,
            color="#0F172A",
            fontweight="bold",
        )

    ax.set_title(titulo, fontsize=12.5, fontweight="bold", color=COLOR_NAVY, pad=12)
    ax.set_xlabel(f"Saldo Pendiente en USD (Tasa BCV: {config.tasa_bcv:,.2f} Bs/USD)", fontsize=9.8)
    ax.set_ylabel("")
    ax.legend(loc="lower right", frameon=True, facecolor="white")
    sns.despine(ax=ax, left=False, bottom=False)
    fig.tight_layout()
    _guardar_si_aplica(fig, ruta_salida)
    return fig


def graficar_matriz_riesgo(
    df_clientes: pd.DataFrame,
    config: ConfiguracionGlobal,
    ruta_salida: str | None = None,
) -> Figure:
    """Gráfico 2: Diagrama de dispersión Días sin abono vs. Saldo USD (4 cuadrantes)."""
    titulo = "Matriz de Riesgo Crediticio: Antigüedad vs. Saldo Pendiente"
    deudores = (
        df_clientes[df_clientes["saldo_usd"] > 0.0].copy()
        if not df_clientes.empty
        else pd.DataFrame()
    )

    if deudores.empty:
        fig = _figura_sin_datos(titulo, "No hay deudores activos para construir la matriz de riesgo.")
        _guardar_si_aplica(fig, ruta_salida)
        return fig

    _aplicar_estilo_base()
    fig, ax = plt.subplots(figsize=(10, 6))

    sns.scatterplot(
        data=deudores,
        x="dias_sin_abono",
        y="saldo_usd",
        hue="semaforo",
        palette=PALETA_RIESGO,
        size="indice_riesgo",
        sizes=(80, 280),
        alpha=0.88,
        edgecolor="#0F172A",
        linewidth=0.7,
        ax=ax,
    )

    umbral_dias = config.umbral_dias_sin_abono
    limite_usd = config.limite_credito_usd

    ax.axvline(
        umbral_dias,
        color="#B45309",
        linestyle="--",
        linewidth=1.5,
        label=f"Umbral mora ({umbral_dias} días)",
    )
    ax.axhline(
        limite_usd,
        color="#B91C1C",
        linestyle="--",
        linewidth=1.5,
        label=f"Límite crédito (${limite_usd:,.0f} USD)",
    )

    max_x = max(float(deudores["dias_sin_abono"].max()), umbral_dias * 1.4) * 1.12
    max_y = max(float(deudores["saldo_usd"].max()), limite_usd * 1.25) * 1.12
    ax.set_xlim(-1, max_x)
    ax.set_ylim(0, max_y)

    # Sombreado suave del cuadrante sano (abajo-izq) y del cuadrante crítico (arriba-der)
    ax.axvspan(-1, umbral_dias, ymin=0.0, ymax=limite_usd / max_y, color="#DCFCE7", alpha=0.32)
    ax.axvspan(umbral_dias, max_x, ymin=limite_usd / max_y, ymax=1.0, color="#FEE2E2", alpha=0.35)

    # Etiquetas de los 4 cuadrantes para lectura directa en presentaciones
    ax.text(
        umbral_dias + (max_x - umbral_dias) * 0.03,
        max_y * 0.96,
        "ZONA CRÍTICA\n(Cobro prioritario)",
        ha="left",
        va="top",
        fontsize=8.6,
        fontweight="bold",
        color="#991B1B",
        bbox={"boxstyle": "round,pad=0.3", "facecolor": "#FEF2F2", "edgecolor": "#FCA5A5", "alpha": 0.9},
    )
    ax.text(
        -0.3,
        max_y * 0.96,
        "ALTO MONTO\nRECIENTE",
        ha="left",
        va="top",
        fontsize=7.8,
        fontweight="bold",
        color="#92400E",
        bbox={"boxstyle": "round,pad=0.25", "facecolor": "#FFFBEB", "edgecolor": "#FCD34D", "alpha": 0.85},
    )
    ax.text(
        max_x * 0.98,
        limite_usd * 0.14,
        "MORA PROLONGADA\n(Recordatorio)",
        ha="right",
        va="bottom",
        fontsize=7.8,
        fontweight="bold",
        color="#9A3412",
        bbox={"boxstyle": "round,pad=0.25", "facecolor": "#FFF7ED", "edgecolor": "#FDBA74", "alpha": 0.85},
    )
    ax.text(
        -0.3,
        limite_usd * 0.14,
        "CARTERA SANA",
        ha="left",
        va="bottom",
        fontsize=7.8,
        fontweight="bold",
        color="#166534",
        bbox={"boxstyle": "round,pad=0.25", "facecolor": "#F0FDF4", "edgecolor": "#86EFAC", "alpha": 0.85},
    )

    # Etiquetar los 6 clientes con mayor índice de riesgo evitando solapamientos en puntos cercanos
    etiquetar = deudores.nlargest(6, "indice_riesgo")
    posiciones_previas: list[tuple[float, float]] = []
    offsets_disponibles = [(7, 6), (7, -13), (-82, 6), (-82, -13), (7, 16), (-82, 16)]
    for _, fila in etiquetar.iterrows():
        px = float(fila["dias_sin_abono"])
        py = float(fila["saldo_usd"])
        cercanos = sum(
            1
            for ox, oy in posiciones_previas
            if abs(px - ox) <= max_x * 0.06 and abs(py - oy) <= max_y * 0.06
        )
        dx, dy = offsets_disponibles[cercanos % len(offsets_disponibles)]
        if px > max_x * 0.80 and dx > 0:
            dx = -82
        primer_nombre = str(fila["nombre"]).split()[0]
        ax.annotate(
            f"{primer_nombre} (${py:.0f})",
            (px, py),
            textcoords="offset points",
            xytext=(dx, dy),
            fontsize=8.2,
            color="#0F172A",
            fontweight="bold",
        )
        posiciones_previas.append((px, py))

    ax.set_title(titulo, fontsize=12.5, fontweight="bold", color=COLOR_NAVY, pad=12)
    ax.set_xlabel("Días transcurridos sin abono", fontsize=9.8)
    ax.set_ylabel("Saldo Pendiente (USD)", fontsize=9.8)
    ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1), frameon=True, facecolor="white", title="Riesgo y Umbrales")
    sns.despine(ax=ax)
    fig.tight_layout()
    _guardar_si_aplica(fig, ruta_salida)
    return fig


def graficar_salud_cartera(
    df_clientes: pd.DataFrame,
    ruta_salida: str | None = None,
) -> Figure:
    """Gráfico 3: Figura doble con distribución de clientes y monto USD por nivel de riesgo."""
    titulo = "Salud de la Cartera por Nivel de Riesgo"
    if df_clientes.empty:
        fig = _figura_sin_datos(titulo, "No existen clientes registrados en la cartera.")
        _guardar_si_aplica(fig, ruta_salida)
        return fig

    _aplicar_estilo_base()
    orden = [SEMAFORO_SIN_DEUDA, SEMAFORO_VERDE, SEMAFORO_AMARILLO, SEMAFORO_ROJO, ESTADO_ARCHIVADO]
    resumen = (
        df_clientes.groupby("semaforo", as_index=False)
        .agg(cantidad=("cedula", "count"), deuda_usd=("saldo_usd", "sum"))
    )
    resumen["orden"] = resumen["semaforo"].apply(
        lambda x: orden.index(x) if x in orden else len(orden)
    )
    resumen = resumen.sort_values("orden").reset_index(drop=True)
    colores = [PALETA_RIESGO.get(n, COLOR_SAMSUNG) for n in resumen["semaforo"]]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.9))

    # Panel izquierdo: gráfico de dona por cantidad de clientes
    wedges, texts, autotexts = ax1.pie(
        resumen["cantidad"],
        labels=resumen["semaforo"],
        colors=colores,
        autopct=lambda pct: f"{pct:.1f}%" if pct >= 4 else "",
        startangle=140,
        pctdistance=0.78,
        wedgeprops={"width": 0.42, "edgecolor": "white", "linewidth": 2},
    )
    for autotext in autotexts:
        autotext.set_color("white")
        autotext.set_fontweight("bold")
        autotext.set_fontsize(8.8)

    ax1.text(
        0,
        0,
        f"{int(resumen['cantidad'].sum())}\nClientes",
        ha="center",
        va="center",
        fontsize=11,
        fontweight="bold",
        color=COLOR_NAVY,
    )
    ax1.set_title("Distribución de Clientes", fontsize=11, fontweight="bold", color=COLOR_NAVY)

    # Panel derecho: barras de deuda pendiente USD por categoría de riesgo
    con_deuda = resumen[resumen["deuda_usd"] > 0].reset_index(drop=True)
    if con_deuda.empty:
        ax2.text(0.5, 0.5, "Sin deuda pendiente", ha="center", va="center", color="#475569")
        ax2.axis("off")
    else:
        colores_deuda = [PALETA_RIESGO.get(n, COLOR_SAMSUNG) for n in con_deuda["semaforo"]]
        barras = ax2.bar(con_deuda["semaforo"], con_deuda["deuda_usd"], color=colores_deuda, width=0.55)
        max_deuda = float(con_deuda["deuda_usd"].max())
        ax2.set_ylim(0, max_deuda * 1.2)
        for barra, monto in zip(barras, con_deuda["deuda_usd"]):
            ax2.text(
                barra.get_x() + barra.get_width() / 2.0,
                monto + max_deuda * 0.03,
                f"${monto:,.2f}",
                ha="center",
                va="bottom",
                fontsize=9.2,
                fontweight="bold",
                color="#0F172A",
            )
        ax2.set_ylabel("Deuda Pendiente (USD)", fontsize=9.5)
        ax2.set_title("Exposición Monetaria por Riesgo (USD)", fontsize=11, fontweight="bold", color=COLOR_NAVY)
        sns.despine(ax=ax2)

    fig.suptitle(titulo, fontsize=13, fontweight="bold", color=COLOR_NAVY, y=1.02)
    fig.tight_layout()
    _guardar_si_aplica(fig, ruta_salida)
    return fig


def graficar_evolucion_temporal(
    df_movimientos: pd.DataFrame,
    frecuencia: str = "ME",
    ruta_salida: str | None = None,
) -> Figure:
    """Gráfico 4: Serie temporal comparando créditos otorgados vs. abonos cobrados (USD)."""
    etiqueta_freq = "Mensual" if frecuencia in ("ME", "M") else "Semanal"
    titulo = f"Evolución {etiqueta_freq}: Créditos Otorgados vs. Abonos Recuperados (USD)"
    evol = resumen_evolucion_temporal(df_movimientos, frecuencia=frecuencia)

    if evol.empty:
        fig = _figura_sin_datos(titulo, "No hay movimientos históricos suficientes para la serie temporal.")
        _guardar_si_aplica(fig, ruta_salida)
        return fig

    _aplicar_estilo_base()
    fig, ax = plt.subplots(figsize=(10.2, 5.0))

    x = np.arange(len(evol))
    ancho = 0.36
    barras_cargo = ax.bar(
        x - ancho / 2,
        evol["cargos_usd"],
        width=ancho,
        label="Créditos otorgados (Cargos)",
        color=COLOR_SAMSUNG,
        alpha=0.9,
    )
    barras_abono = ax.bar(
        x + ancho / 2,
        evol["abonos_usd"],
        width=ancho,
        label="Pagos recibidos (Abonos)",
        color="#16A34A",
        alpha=0.9,
    )

    # Línea de deuda neta acumulada
    ax.plot(
        x,
        evol["deuda_neta_acumulada_usd"],
        color="#DC2626",
        marker="o",
        linewidth=2.2,
        label="Brecha acumulada (USD)",
    )

    for barra in barras_cargo:
        h = barra.get_height()
        if h > 0:
            ax.text(barra.get_x() + barra.get_width() / 2, h + 15, f"${h:,.0f}", ha="center", va="bottom", fontsize=8)
    for barra in barras_abono:
        h = barra.get_height()
        if h > 0:
            ax.text(barra.get_x() + barra.get_width() / 2, h + 15, f"${h:,.0f}", ha="center", va="bottom", fontsize=8)

    max_y = max(
        float(evol["cargos_usd"].max()),
        float(evol["abonos_usd"].max()),
        float(evol["deuda_neta_acumulada_usd"].max()),
        1.0,
    )
    ax.set_ylim(0, max_y * 1.18)
    ax.set_xticks(x)
    ax.set_xticklabels(evol["periodo"], rotation=20 if len(evol) > 6 else 0)
    ax.set_ylabel("Monto en USD", fontsize=9.8)
    ax.set_title(titulo, fontsize=12.5, fontweight="bold", color=COLOR_NAVY, pad=12)
    ax.legend(loc="upper right", frameon=True, facecolor="white")
    sns.despine(ax=ax)
    fig.tight_layout()
    _guardar_si_aplica(fig, ruta_salida)
    return fig


def graficar_impacto_cambiario(
    cartera: Cartera,
    df_movimientos: pd.DataFrame,
    ruta_salida: str | None = None,
    indicadores: dict[str, Any] | None = None,
) -> Figure:
    """Gráfico 5 (Bonus Venezuela): Valor de cartera sin anclaje USD vs. anclado a tasa BCV."""
    titulo = "Protección de Capital: Control Tradicional en Bs vs. Anclaje en USD (Tasa BCV)"
    if indicadores is None:
        indicadores = calcular_indicadores_cartera(cartera, df_movimientos=df_movimientos)
    impacto = indicadores["impacto_cambiario"]

    if indicadores["deuda_total_usd"] <= 0:
        fig = _figura_sin_datos(titulo, "Sin deuda activa para evaluar impacto cambiario.")
        _guardar_si_aplica(fig, ruta_salida)
        return fig

    _aplicar_estilo_base()
    fig, ax = plt.subplots(figsize=(9.5, 4.8))

    categorias = [
        f"Sin anclaje USD\n(Tasa prom. histórica: {impacto['tasa_promedio_historica']:,.2f} Bs)",
        f"Con Anclaje USD\n(Tasa BCV vigente: {indicadores['tasa_bcv_vigente']:,.2f} Bs)",
    ]
    valores = [impacto["valor_sin_anclaje_bs"], impacto["valor_actualizado_bs"]]
    colores = ["#94A3B8", COLOR_SAMSUNG]

    barras = ax.bar(categorias, valores, color=colores, width=0.48)
    max_bs = max(valores) if valores else 1.0
    ax.set_ylim(0, max_bs * 1.24)

    for barra, val in zip(barras, valores):
        ax.text(
            barra.get_x() + barra.get_width() / 2.0,
            val + max_bs * 0.03,
            f"Bs {val:,.2f}",
            ha="center",
            va="bottom",
            fontsize=10.5,
            fontweight="bold",
            color=COLOR_NAVY,
        )

    ahorro = impacto["capital_protegido_bs"]
    if ahorro > 0:
        ax.annotate(
            f"Capital protegido por anclaje en USD:\n+ Bs {ahorro:,.2f}  (+{impacto['variacion_cambiaria_pct']:.1f} %)",
            xy=(0.5, 0.87),
            xycoords="axes fraction",
            ha="center",
            va="center",
            fontsize=9.5,
            fontweight="bold",
            color="#166534",
            bbox={"boxstyle": "round,pad=0.5", "facecolor": "#F0FDF4", "edgecolor": "#86EFAC"},
        )

    ax.set_ylabel("Valor de la Cartera Activa (Bolívares)", fontsize=9.8)
    ax.set_title(titulo, fontsize=12, fontweight="bold", color=COLOR_NAVY, pad=12)
    sns.despine(ax=ax)
    fig.tight_layout()
    _guardar_si_aplica(fig, ruta_salida)
    return fig


def generar_paquete_reportes(
    cartera: Cartera,
    carpeta_salida: str | None = None,
    fecha_referencia: datetime | str | None = None,
    motor_riesgo: MotorRiesgo | None = None,
    frecuencia_evolucion: str = "ME",
) -> dict[str, Any]:
    """Genera y exporta KPIs, CSV analítico, libro Excel multi-hoja y los 5 gráficos PNG.

    Args:
        cartera: Instancia válida de ``Cartera``.
        carpeta_salida: Carpeta destino (por defecto ``reports/`` en la raíz del proyecto).
        fecha_referencia: Fecha de corte opcional para el cálculo de mora.
        motor_riesgo: Instancia opcional de ``MotorRiesgo`` (Bloque 5).
        frecuencia_evolucion: Periodicidad del gráfico temporal (``'ME'`` mensual o ``'W'`` semanal).

    Returns:
        Diccionario con ``indicadores``, ``carpeta_salida``, ``csv_clientes``,
        ``excel_reporte`` y ``graficos``.
    """
    carpeta = carpeta_salida or CARPETA_REPORTES_DEFAULT
    os.makedirs(carpeta, exist_ok=True)
    freq = frecuencia_evolucion if frecuencia_evolucion in ("ME", "W") else "ME"

    df_clientes = construir_dataframe_clientes(
        cartera,
        fecha_referencia=fecha_referencia,
        motor_riesgo=motor_riesgo,
    )
    df_movimientos = construir_dataframe_movimientos(cartera)
    indicadores = calcular_indicadores_cartera(
        cartera,
        df_clientes=df_clientes,
        df_movimientos=df_movimientos,
        fecha_referencia=fecha_referencia,
    )

    ruta_csv = os.path.join(carpeta, "resumen_clientes_analitico.csv")
    df_clientes.to_csv(ruta_csv, index=False, encoding="utf-8")

    ruta_excel = exportar_reporte_excel(
        df_clientes,
        df_movimientos,
        indicadores,
        os.path.join(carpeta, "reporte_morosidad.xlsx"),
    )

    rutas_graficos = {
        "top_morosos": os.path.join(carpeta, "01_top_morosos.png"),
        "matriz_riesgo": os.path.join(carpeta, "02_matriz_riesgo.png"),
        "salud_cartera": os.path.join(carpeta, "03_salud_cartera.png"),
        "evolucion_temporal": os.path.join(carpeta, "04_evolucion_temporal.png"),
        "impacto_cambiario": os.path.join(carpeta, "05_impacto_cambiario.png"),
    }

    figuras = [
        graficar_top_morosos(df_clientes, cartera.configuracion, ruta_salida=rutas_graficos["top_morosos"]),
        graficar_matriz_riesgo(df_clientes, cartera.configuracion, ruta_salida=rutas_graficos["matriz_riesgo"]),
        graficar_salud_cartera(df_clientes, ruta_salida=rutas_graficos["salud_cartera"]),
        graficar_evolucion_temporal(df_movimientos, frecuencia=freq, ruta_salida=rutas_graficos["evolucion_temporal"]),
        graficar_impacto_cambiario(
            cartera,
            df_movimientos,
            ruta_salida=rutas_graficos["impacto_cambiario"],
            indicadores=indicadores,
        ),
    ]

    for fig in figuras:
        plt.close(fig)

    return {
        "carpeta_salida": carpeta,
        "csv_clientes": ruta_csv,
        "excel_reporte": ruta_excel,
        "graficos": rutas_graficos,
        "indicadores": indicadores,
    }
