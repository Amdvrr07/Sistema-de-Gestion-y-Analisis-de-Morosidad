"""Pruebas unitarias automatizadas para la interfaz de consola integrada con Bloque 5 (MotorRiesgo)."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from src.config.parametros import ConfiguracionGlobal
from src.models.cartera import Cartera
from src.models.cliente import ESTADO_EN_ALERTA
from src.ui.consola import InterfazConsola


class TestBloque6Consola(unittest.TestCase):
    """Simula sesiones completas de usuario inyectando `input_fn` y `output_fn`."""

    def _ejecutar_sesion(
        self,
        cartera: Cartera,
        entradas: list[str],
        carpeta_reportes: str | None = None,
        abrir_reportes: bool | None = None,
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
            abrir_reportes=abrir_reportes,
        )
        app.ejecutar()
        return "\n".join(salidas), guardados["contador"]

    def test_flujo_completo_con_busqueda_por_nombre_whatsapp_wa_me_y_archivado(self) -> None:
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
            # 2. Registrar cargo buscando por nombre parcial ("carlos")
            "2", "carlos", "2", "40", "Harina y aceite",
            # 4. Consultar estado de cuenta por telefono parcial y generar WhatsApp con enlace
            "4", "04141234567", "s",
            # 3. Registrar abono parcial en Bs (1500 Bs = $15 USD) por cedula
            "3", "V-12345678", "1", "Pago Movil 001", "1", "1500",
            # 3. Liquidar deuda total restante ($25 USD = 2500 Bs)
            "3", "V-12345678", "2", "Pago final",
            # 6. Archivar cliente ya solvente (borrado logico)
            "6", "1", "Carlos",
            # 0. Salir
            "0",
        ]

        salida, num_guardados = self._ejecutar_sesion(cartera, entradas)

        self.assertIn("registrado exitosamente", salida)
        self.assertIn("Cliente seleccionado: Carlos Perez (V-12345678)", salida)
        self.assertIn("MENSAJE LISTO PARA COPIAR A WHATSAPP", salida)
        self.assertIn("https://wa.me/584141234567", salida)
        self.assertIn("Deuda liquidada", salida)
        self.assertIn("borrado lógico", salida)
        self.assertEqual(num_guardados, 5)
        self.assertEqual(cartera.obtener_cliente("V-12345678").estado, "Archivado")
        self.assertEqual(cartera.obtener_cliente("V-12345678").saldo_usd, 0.0)

    def test_sincronizacion_en_memoria_ranking_filtro_kpis_y_exportacion(self) -> None:
        config = ConfiguracionGlobal(
            tasa_bcv=100.0,
            limite_credito_usd=100.0,
            umbral_dias_sin_abono=15,
            nombre_comercio="Ferreteria Test",
        )
        cartera = Cartera(config)
        cartera.registrar_cliente("V-20000001", "Ana Morosa", "0424-7654321")
        cartera.registrar_cargo("V-20000001", 8000.0, descripcion="Cemento", fecha="2026-10-01")

        # Solo arrancar y salir: debe sincronizar 'En Alerta' en memoria pero NO guardar en disco
        salida_inicio, guardados_solo_inicio = self._ejecutar_sesion(cartera, ["0"])
        self.assertIn("ALERTAS ACTIVAS", salida_inicio)
        self.assertEqual(cartera.obtener_cliente("V-20000001").estado, ESTADO_EN_ALERTA)
        self.assertEqual(guardados_solo_inicio, 0)

        with tempfile.TemporaryDirectory() as tmp:
            entradas = [
                # Opcion invalida
                "99",
                # Error de negocio controlado (cliente inexistente al consultar)
                "4", "V-99999999",
                # 5. Listar clientes con deuda
                "5", "2",
                # 7. Ranking por antiguedad total (opcion 4) filtrando solo Rojo (opcion 2)
                "7", "4", "2",
                # 8. Panel de KPIs (Bloque 5 + Pandas/NumPy)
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
            self.assertIn("En riesgo (Rojo+Amar.)", salida)
            self.assertIn("Critica (solo Rojo)", salida)
            self.assertIn("Reportes exportados en:", salida)
            self.assertIn("Reporte Excel :", salida)
            self.assertEqual(cartera.configuracion.limite_credito_usd, 150.0)
            self.assertEqual(num_guardados, 1)
            self.assertTrue(os.path.exists(os.path.join(tmp, "01_top_morosos.png")))
            self.assertTrue(os.path.exists(os.path.join(tmp, "resumen_clientes_analitico.csv")))
            self.assertTrue(os.path.exists(os.path.join(tmp, "reporte_morosidad.xlsx")))

    def test_limite_credito_alarma_confirmable_y_actualizar_datos_cliente(self) -> None:
        config = ConfiguracionGlobal(
            tasa_bcv=100.0,
            limite_credito_usd=100.0,
            umbral_dias_sin_abono=15,
            nombre_comercio="Bodega Alarma",
        )
        cartera = Cartera(config)
        cartera.registrar_cliente("V-15000111", "Maria Lopez", "0414-1112233")

        # 1) Cargo sobre limite rechazado con 'n' -> no debe registrar ni guardar
        entradas_rechazo = [
            "2", "V-15000111", "2", "120", "Compra grande", "n",
            "0",
        ]
        salida_rej, guardados_rej = self._ejecutar_sesion(cartera, entradas_rechazo)
        self.assertIn("[ALERTA DE CREDITO]", salida_rej)
        self.assertIn("Cargo cancelado", salida_rej)
        self.assertEqual(guardados_rej, 0)
        self.assertEqual(cartera.obtener_cliente("V-15000111").saldo_usd, 0.0)

        # 2) Cargo sobre limite confirmado con 's' + edicion via opcion 11
        entradas_ok = [
            "2", "Maria", "2", "120", "Compra autorizada", "s",
            # Opcion 11: conservar nombre (Enter) y cambiar telefono
            "11", "Maria", "", "0424-9998877",
            # Opcion 11: cambiar ambos datos
            "11", "V-15000111", "Maria Lopez de Perez", "0412-5556677",
            "0",
        ]
        salida_ok, guardados_ok = self._ejecutar_sesion(cartera, entradas_ok)
        cliente = cartera.obtener_cliente("V-15000111")
        self.assertIn("Cargo autorizado por encima del limite", salida_ok)
        self.assertEqual(cliente.saldo_usd, 120.0)
        self.assertEqual(cliente.estado, ESTADO_EN_ALERTA)
        self.assertEqual(cliente.nombre, "Maria Lopez De Perez")
        self.assertEqual(cliente.telefono, "0412-5556677")
        self.assertEqual(guardados_ok, 3)

    def test_exportar_reportes_abre_carpeta_automaticamente(self) -> None:
        config = ConfiguracionGlobal(tasa_bcv=100.0, nombre_comercio="Bodega Reports")
        cartera = Cartera(config)
        cartera.registrar_cliente("V-19000111", "Pedro Test", "0414-0001122")
        cartera.registrar_cargo("V-19000111", 5000.0, descripcion="Arroz")

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("src.ui.consola.os.startfile", create=True) as mock_startfile:
                salida, _ = self._ejecutar_sesion(
                    cartera,
                    ["9", "1", "0"],
                    carpeta_reportes=tmp,
                    abrir_reportes=True,
                )
            mock_startfile.assert_called_once_with(os.path.abspath(tmp))
            self.assertIn("Carpeta abierta automaticamente:", salida)


if __name__ == "__main__":
    unittest.main()
