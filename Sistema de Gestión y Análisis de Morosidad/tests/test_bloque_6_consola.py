"""Pruebas unitarias automatizadas para la interfaz de consola (Bloque 6B)."""

from __future__ import annotations

import os
import tempfile
import unittest

from src.config.parametros import ConfiguracionGlobal
from src.models.cartera import Cartera
from src.ui.consola import InterfazConsola


class TestBloque6Consola(unittest.TestCase):
    """Simula sesiones completas de usuario inyectando `input_fn` y `output_fn`."""

    def _ejecutar_sesion(
        self,
        cartera: Cartera,
        entradas: list[str],
        carpeta_reportes: str | None = None,
    ) -> tuple[str, int]:
        it_entradas = iter(entradas)
        salidas: list[str] = []
        guardados = {"contador": 0}

        def fake_input(_prompt: str) -> str:
            return next(it_entradas)

        def fake_output(texto: str) -> None:
            salidas.append(texto)

        def fake_guardar(_c: Cartera) -> bool:
            guardados["contador"] += 1
            return True

        app = InterfazConsola(
            cartera=cartera,
            guardar_callback=fake_guardar,
            input_fn=fake_input,
            output_fn=fake_output,
            carpeta_reportes=carpeta_reportes,
        )
        app.ejecutar()
        return "\n".join(salidas), guardados["contador"]

    def test_flujo_completo_cliente_cargo_abono_whatsapp_y_archivado(self) -> None:
        config = ConfiguracionGlobal(
            tasa_bcv=100.0,
            limite_credito_usd=100.0,
            umbral_dias_sin_abono=15,
            nombre_comercio="Bodega Test",
        )
        cartera = Cartera(config)

        entradas = [
            # 1. Registrar cliente
            "1", "V-12345678", "Carlos Perez", "0414-1234567",
            # 2. Registrar cargo de $40 USD (opcion moneda 2)
            "2", "V-12345678", "2", "40", "Harina y aceite",
            # 4. Consultar estado de cuenta y generar recordatorio WhatsApp
            "4", "V-12345678", "s",
            # 3. Registrar abono parcial en Bs (1500 Bs = $15 USD)
            "3", "V-12345678", "1", "Pago Movil 001", "1", "1500",
            # 3. Liquidar deuda total restante ($25 USD = 2500 Bs)
            "3", "V-12345678", "2", "Pago final",
            # 6. Archivar cliente ya solvente (borrado logico)
            "6", "1", "V-12345678",
            # 0. Salir
            "0",
        ]

        salida, num_guardados = self._ejecutar_sesion(cartera, entradas)

        self.assertIn("registrado exitosamente", salida)
        self.assertIn("MENSAJE LISTO PARA COPIAR A WHATSAPP", salida)
        self.assertIn("Deuda liquidada", salida)
        self.assertIn("borrado lógico", salida)
        self.assertEqual(num_guardados, 5)
        self.assertEqual(cartera.obtener_cliente("V-12345678").estado, "Archivado")
        self.assertEqual(cartera.obtener_cliente("V-12345678").saldo_usd, 0.0)

    def test_ranking_kpis_exportacion_y_manejo_errores_sin_caida(self) -> None:
        config = ConfiguracionGlobal(
            tasa_bcv=100.0,
            limite_credito_usd=100.0,
            umbral_dias_sin_abono=15,
            nombre_comercio="Ferreteria Test",
        )
        cartera = Cartera(config)
        cartera.registrar_cliente("V-20000001", "Ana Morosa", "0424-7654321")
        cartera.registrar_cargo("V-20000001", 8000.0, descripcion="Cemento", fecha="2026-10-01")

        with tempfile.TemporaryDirectory() as tmp:
            entradas = [
                # Opcion invalida
                "99",
                # Error de negocio controlado (cliente inexistente al consultar)
                "4", "V-99999999",
                # 5. Listar clientes con deuda
                "5", "2",
                # 7. Ranking por score de riesgo
                "7", "3",
                # 8. Panel de KPIs
                "8",
                # 9. Exportar graficos, CSV y Excel (frecuencia Mensual) a carpeta temporal
                "9", "1",
                # 10. Cambiar limite de credito a $150 USD
                "10", "3", "150",
                # 0. Salir
                "0",
            ]

            salida, num_guardados = self._ejecutar_sesion(
                cartera, entradas, carpeta_reportes=tmp
            )

            self.assertIn("ALERTAS ACTIVAS", salida)
            self.assertIn("Opcion no valida", salida)
            self.assertIn("[ERROR DE NEGOCIO]", salida)
            self.assertIn("PANEL DE INDICADORES FINANCIEROS", salida)
            self.assertIn("Reportes exportados en:", salida)
            self.assertIn("Reporte Excel :", salida)
            self.assertEqual(cartera.configuracion.limite_credito_usd, 150.0)
            self.assertEqual(num_guardados, 1)
            self.assertTrue(os.path.exists(os.path.join(tmp, "01_top_morosos.png")))
            self.assertTrue(os.path.exists(os.path.join(tmp, "resumen_clientes_analitico.csv")))
            self.assertTrue(os.path.exists(os.path.join(tmp, "reporte_morosidad.xlsx")))


if __name__ == "__main__":
    unittest.main()
