"""Bloque 6 (Parte A): Analítica financiera y visualización de resultados.

Expone la capa de transformación a DataFrames enriquecidos, cálculo de KPIs con
Pandas/NumPy y generación de gráficos con Matplotlib/Seaborn desacoplados de la
interfaz de usuario (reutilizables en consola CLI, reportes PNG y exportación Excel/CSV).
"""

from .graficos import (
    generar_paquete_reportes,
    graficar_evolucion_temporal,
    graficar_impacto_cambiario,
    graficar_matriz_riesgo,
    graficar_salud_cartera,
    graficar_top_morosos,
)
from .indicadores import (
    calcular_indicadores_cartera,
    exportar_reporte_excel,
    resumen_evolucion_temporal,
    resumen_top_morosos,
)
from .transformacion import (
    construir_dataframe_clientes,
    construir_dataframe_movimientos,
)

__all__ = [
    "construir_dataframe_clientes",
    "construir_dataframe_movimientos",
    "calcular_indicadores_cartera",
    "exportar_reporte_excel",
    "resumen_top_morosos",
    "resumen_evolucion_temporal",
    "graficar_top_morosos",
    "graficar_matriz_riesgo",
    "graficar_salud_cartera",
    "graficar_evolucion_temporal",
    "graficar_impacto_cambiario",
    "generar_paquete_reportes",
]
