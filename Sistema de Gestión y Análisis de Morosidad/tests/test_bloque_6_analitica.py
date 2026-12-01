"""Suite de pruebas unitarias y de integración para el Bloque 6 (Analítica y Gráficos)."""

from __future__ import annotations

from datetime import datetime
import os
import tempfile
import unittest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.analytics import (
    calcular_indicadores_cartera,
    construir_dataframe_clientes,
    construir_dataframe_movimientos,
    generar_paquete_reportes,
    graficar_evolucion_temporal,
    graficar_impacto_cambiario,
    graficar_matriz_riesgo,
    graficar_salud_cartera,
    graficar_top_morosos,
    resumen_evolucion_temporal,
    resumen_top_morosos,
)
from src.analytics.transformacion import COLUMNAS_CLIENTES, COLUMNAS_MOVIMIENTOS
from src.config.parametros import ConfiguracionGlobal
from src.models.cartera import Cartera
from src.services.motor_riesgo import (
    SEMAFORO_AMARILLO,
    SEMAFORO_ROJO,
    SEMAFORO_SIN_DEUDA,
    SEMAFORO_VERDE,
    MotorRiesgo,
)
from src.write_load import leer_datos


class TestBloque6Analitica(unittest.TestCase):
    """Valida transformación, KPIs, gráficos e integración real con `data/base_dato.json`."""

    def test_cartera_vacia_no_falla_y_conserva_esquema(self) -> None:
        config = ConfiguracionGlobal(tasa_bcv=100.0, limite_credito_usd=100.0, umbral_dias_sin_abono=15)
        cartera = Cartera(config)

        df_cli = construir_dataframe_clientes(cartera)
        df_mov = construir_dataframe_movimientos(cartera)
        self.assertTrue(df_cli.empty)
        self.assertTrue(df_mov.empty)
        self.assertEqual(list(df_cli.columns), COLUMNAS_CLIENTES)
        self.assertEqual(list(df_mov.columns), COLUMNAS_MOVIMIENTOS)

        kpis = calcular_indicadores_cartera(cartera, df_cli, df_mov)
        self.assertEqual(kpis["total_clientes"], 0)
        self.assertEqual(kpis["deuda_total_usd"], 0.0)
        self.assertEqual(kpis["tasa_recuperacion_pct"], 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            res = generar_paquete_reportes(cartera, carpeta_salida=tmp)
            self.assertTrue(os.path.exists(res["csv_clientes"]))
            for ruta_png in res["graficos"].values():
                self.assertTrue(os.path.exists(ruta_png))
                self.assertGreater(os.path.getsize(ruta_png), 0)

    def test_kpis_riesgo_y_acoplamiento_bloque_5(self) -> None:
        config = ConfiguracionGlobal(
            tasa_bcv=100.0,
            limite_credito_usd=100.0,
            umbral_dias_sin_abono=15,
            nombre_comercio="Abasto Prueba",
        )
        cartera = Cartera(config)
        cartera.registrar_cliente("V-11111111", "Pedro Solvente", "0414-1111111")
        cartera.registrar_cliente("V-22222222", "Luisa Al Dia", "0412-2222222")
        cartera.registrar_cliente("V-33333333", "Marcos Moroso", "0424-3333333")
        cartera.registrar_cliente("V-44444444", "Elena Alerta Amarilla", "0416-4444444")
        cartera.registrar_cliente("V-55555555", "Jose Archivado", "0426-5555555")

        # Pedro compra y paga todo -> Sin Deuda
        cartera.registrar_cargo("V-11111111", 5000.0, tasa_bcv=50.0, fecha="2026-10-01")
        cartera.registrar_abono("V-11111111", 5000.0, tasa_bcv=50.0, fecha="2026-10-05")

        # Luisa debe $30 desde hace 3 días -> Verde
        cartera.registrar_cargo("V-22222222", 3000.0, tasa_bcv=100.0, fecha="2026-11-28")

        # Marcos debe $90 desde hace 35 días -> Rojo por antigüedad
        cartera.registrar_cargo("V-33333333", 4500.0, tasa_bcv=50.0, fecha="2026-10-27")

        # Elena debe $75 (75% del cupo) desde hace 5 días -> Amarillo
        cartera.registrar_cargo("V-44444444", 7500.0, tasa_bcv=100.0, fecha="2026-11-26")

        # Jose Archivado tras pagar todo -> Archivado
        cartera.archivar_cliente("V-55555555")

        ref = datetime(2026, 12, 1)
        motor = MotorRiesgo(cartera)
        df_cli = construir_dataframe_clientes(cartera, fecha_referencia=ref, motor_riesgo=motor)
        df_mov = construir_dataframe_movimientos(cartera)

        semaforos = dict(zip(df_cli["cedula"], df_cli["semaforo"]))
        self.assertEqual(semaforos["V-11111111"], SEMAFORO_SIN_DEUDA)
        self.assertEqual(semaforos["V-22222222"], SEMAFORO_VERDE)
        self.assertEqual(semaforos["V-33333333"], SEMAFORO_ROJO)
        self.assertEqual(semaforos["V-44444444"], SEMAFORO_AMARILLO)
        self.assertEqual(semaforos["V-55555555"], "Archivado")

        # Verifica KPIs unificados con Bloque 5: Rojo+Amarillo en cartera_en_riesgo y Rojo en critica
        kpis = calcular_indicadores_cartera(cartera, df_cli, df_mov, fecha_referencia=ref)
        panel_b5 = motor.resumen_panel_alertas(fecha_referencia=ref)
        self.assertAlmostEqual(kpis["deuda_total_usd"], 195.0)
        self.assertAlmostEqual(kpis["cartera_en_riesgo_usd"], 165.0)
        self.assertAlmostEqual(kpis["cartera_en_riesgo_usd"], panel_b5["deuda_en_riesgo_usd"])
        self.assertAlmostEqual(kpis["cartera_critica_rojo_usd"], 90.0)
        self.assertEqual(kpis["clientes_con_deuda"], 3)
        self.assertEqual(kpis["clientes_en_riesgo"], 2)
        self.assertEqual(kpis["clientes_criticos"], 1)
        self.assertGreater(kpis["impacto_cambiario"]["capital_protegido_bs"], 0.0)

        top = resumen_top_morosos(df_cli, top_n=2, ordenar_por="dias_deuda")
        self.assertEqual(top.iloc[0]["cedula"], "V-33333333")

        evol = resumen_evolucion_temporal(df_mov, frecuencia="ME")
        self.assertGreaterEqual(len(evol), 2)

    def test_integracion_real_con_base_dato_json(self) -> None:
        cartera = leer_datos(sincronizar_bcv=False)
        self.assertGreaterEqual(len(cartera), 20)

        ref = datetime(2026, 12, 1)
        with tempfile.TemporaryDirectory() as tmp:
            resultado = generar_paquete_reportes(
                cartera,
                carpeta_salida=tmp,
                fecha_referencia=ref,
                frecuencia_evolucion="W",
            )

            kpis = resultado["indicadores"]
            self.assertEqual(kpis["total_clientes"], len(cartera))
            self.assertGreater(kpis["deuda_total_usd"], 0.0)
            self.assertGreater(kpis["tasa_recuperacion_pct"], 0.0)
            self.assertGreater(kpis["clientes_criticos"], 0)
            self.assertTrue(os.path.exists(resultado["csv_clientes"]))

            ruta_excel = resultado["excel_reporte"]
            self.assertIsNotNone(ruta_excel)
            self.assertTrue(os.path.exists(ruta_excel))
            hojas = pd.read_excel(ruta_excel, sheet_name=None)
            self.assertEqual(set(hojas.keys()), {"Clientes", "Movimientos", "KPIs"})
            self.assertEqual(len(hojas["Clientes"]), len(cartera))
            self.assertGreater(len(hojas["Movimientos"]), 0)
            self.assertGreater(len(hojas["KPIs"]), 15)

            for nombre, ruta in resultado["graficos"].items():
                self.assertTrue(os.path.exists(ruta), f"No se generó el gráfico {nombre}")
                self.assertGreater(os.path.getsize(ruta), 5000, f"Gráfico {nombre} vacío")

        # Verifica también que cada función devuelva una Figure reutilizable
        df_cli = construir_dataframe_clientes(cartera, fecha_referencia=ref)
        df_mov = construir_dataframe_movimientos(cartera)
        for fig in (
            graficar_top_morosos(df_cli, cartera.configuracion),
            graficar_matriz_riesgo(df_cli, cartera.configuracion),
            graficar_salud_cartera(df_cli),
            graficar_evolucion_temporal(df_mov, frecuencia="W"),
            graficar_impacto_cambiario(cartera, df_mov, indicadores=kpis),
        ):
            self.assertIsNotNone(fig)
            plt.close(fig)


if __name__ == "__main__":
    unittest.main()
