"""Punto de entrada principal del Sistema de Gestión y Análisis de Morosidad (SIC 2026).

Modos de ejecución desde la raíz del proyecto:
    python main.py              -> Carga datos, sincroniza tasa BCV y abre el menú en consola.
    python main.py --offline    -> Arranca usando la tasa guardada en JSON sin consultar internet.
    python main.py --reportes   -> Genera y exporta el paquete completo de 5 gráficos PNG + CSV en `reports/`.
"""

from __future__ import annotations

import argparse
import os
import sys

# Garantiza que `src` sea importable sin importar desde qué carpeta se ejecute `main.py`.
RAIZ_PROYECTO = os.path.dirname(os.path.abspath(__file__))
if RAIZ_PROYECTO not in sys.path:
    sys.path.insert(0, RAIZ_PROYECTO)

import matplotlib

from src.analytics import generar_paquete_reportes
from src.config.parametros import ConfiguracionGlobal
from src.models.cartera import Cartera
from src.models.excepciones import ErrorEnLeerJSON
from src.ui.consola import ejecutar_consola
from src.write_load import escribir_datos, leer_datos


def cargar_cartera_inicial(sincronizar_bcv: bool = True) -> Cartera:
    """Carga la cartera persistida en `data/base_dato.json` o crea una por defecto."""
    try:
        return leer_datos(sincronizar_bcv=sincronizar_bcv)
    except ErrorEnLeerJSON:
        print("[AVISO] No se pudo obtener tasa BCV inicial. Se usara tasa base 100.00 Bs/USD.")
        return Cartera(ConfiguracionGlobal(tasa_bcv=100.0))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sistema de Gestion y Analisis de Morosidad para Microcomercios (SIC 2026)."
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Inicia sin consultar la tasa BCV en internet (usa la configuracion guardada en disco).",
    )
    parser.add_argument(
        "--reportes",
        action="store_true",
        help="Genera automaticamente los 5 graficos PNG, el CSV y el Excel analitico en reports/ y finaliza.",
    )
    parser.add_argument(
        "--frecuencia",
        choices=["ME", "W"],
        default="ME",
        help="Periodicidad de evolucion temporal al exportar reportes ('ME' mensual o 'W' semanal).",
    )
    args = parser.parse_args(argv)

    cartera = cargar_cartera_inicial(sincronizar_bcv=not args.offline)

    if args.reportes:
        matplotlib.use("Agg")
        res = generar_paquete_reportes(cartera, frecuencia_evolucion=args.frecuencia)
        print(f"[OK] Paquete de reportes generado en: {res['carpeta_salida']}")
        print(f"     CSV analitico: {res['csv_clientes']}")
        if res.get("excel_reporte"):
            print(f"     Reporte Excel: {res['excel_reporte']}")
        for nombre, ruta in res["graficos"].items():
            print(f"     Grafico ({nombre}): {ruta}")
        return 0

    ejecutar_consola(cartera, guardar_callback=escribir_datos)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
