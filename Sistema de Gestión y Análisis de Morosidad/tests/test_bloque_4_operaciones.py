"""Pruebas unitarias para el Bloque 4: Operaciones de Negocio (Gestión de Cartera).

Verifica el funcionamiento integral de ``OperacionesNegocio`` sobre ``Cartera``
y ``ConfiguracionGlobal``:
- Alta y actualización de clientes con normalización.
- Registro de cargos fiados, cálculo en Bs/USD y control de límite de crédito.
- Registro de abonos parciales, abonos totales y liquidación exacta en Bs.
- Consulta de estado de cuenta detallado con cupo disponible y días sin abono.
- Borrado lógico (archivado/reactivación) sin pérdida del historial previo.
"""

import unittest
from datetime import datetime, timedelta

from src.config.parametros import ConfiguracionGlobal
from src.models.cartera import Cartera
from src.models.cliente import (
    ESTADO_ACTIVO,
    ESTADO_ARCHIVADO,
    ESTADO_SOLVENTE,
)
from src.models.excepciones import (
    CedulaDuplicadaError,
    ClienteNoEncontradoError,
    LimiteCreditoExcedidoError,
    OperacionNoPermitidaError,
)
from src.services.operaciones_negocio import OperacionesNegocio


class TestOperacionesNegocio(unittest.TestCase):
    """Suite de pruebas para los casos de uso del Bloque 4."""

    def setUp(self) -> None:
        """Prepara una configuración base (Tasa 50 Bs/USD, límite $100) y cartera vacía."""
        self.config = ConfiguracionGlobal(
            tasa_bcv=50.0,
            limite_credito_usd=100.0,
            umbral_dias_sin_abono=15,
            nombre_comercio="Bodega El Samán",
        )
        self.cartera = Cartera(configuracion=self.config)
        self.ops = OperacionesNegocio(cartera=self.cartera)

    def test_registrar_y_actualizar_cliente(self) -> None:
        """Debe registrar un cliente como Solvente y permitir actualizar sus datos."""
        res = self.ops.registrar_cliente("v-12345678", "  maría pérez ", "04141234567")
        self.assertEqual(res["cliente"]["cedula"], "V-12345678")
        self.assertEqual(res["cliente"]["nombre"], "María Pérez")
        self.assertEqual(res["cliente"]["telefono"], "0414-1234567")
        self.assertEqual(res["cliente"]["estado"], ESTADO_SOLVENTE)
        self.assertTrue(res["cliente"]["esta_solvente"])

        # No debe permitir cédula duplicada
        with self.assertRaises(CedulaDuplicadaError):
            self.ops.registrar_cliente("V-12345678", "Otra Persona", "0412-9998877")

        # Actualización de teléfono
        act = self.ops.actualizar_datos_cliente("V-12345678", telefono="+58 424 765 4321")
        self.assertEqual(act["cliente"]["telefono"], "0424-7654321")

    def test_registrar_cargos_y_limite_credito(self) -> None:
        """Debe registrar cargos, actualizar saldo en USD/Bs y frenar exceso de cupo."""
        self.ops.registrar_cliente("V-20111222", "Carlos Gómez", "0412-5551122")

        # Cargo de Bs 2.500 a tasa 50 -> $50.00 USD
        res_cargo = self.ops.registrar_cargo(
            cedula="V-20111222",
            monto_bs=2500.0,
            descripcion="Harina, arroz y aceite",
        )
        self.assertEqual(res_cargo["movimiento"]["monto_usd"], 50.0)
        self.assertEqual(res_cargo["cliente"]["saldo_usd"], 50.0)
        self.assertEqual(res_cargo["cliente"]["saldo_bs"], 2500.0)
        self.assertEqual(res_cargo["cliente"]["estado"], ESTADO_ACTIVO)
        self.assertFalse(res_cargo["limite_excedido"])

        # Intentar cargar Bs 3.000 adicionales ($60 USD) supera el límite de $100 USD
        with self.assertRaises(LimiteCreditoExcedidoError):
            self.ops.registrar_cargo("V-20111222", monto_bs=3000.0, descripcion="Exceso")

        # Si el comerciante autoriza expresamente exceder el límite, debe registrarse
        res_exceso = self.ops.registrar_cargo(
            "V-20111222",
            monto_bs=3000.0,
            descripcion="Exceso autorizado",
            permitir_exceder_limite=True,
        )
        self.assertTrue(res_exceso["limite_excedido"])
        self.assertEqual(res_exceso["cliente"]["saldo_usd"], 110.0)

    def test_abono_parcial_y_liquidacion_total_con_variacion_tasa(self) -> None:
        """Debe respetar la triada cambiaria y pasar a Solvente al liquidar deuda."""
        self.ops.registrar_cliente("V-15888999", "Ana Rodríguez", "0416-3334455")

        # 1. Cargo inicial: Bs 2.000 @ 50 Bs/USD = $40.00 USD
        self.ops.registrar_cargo("V-15888999", monto_bs=2000.0, descripcion="Mercado semanal")

        # 2. Sube la tasa BCV a 60 Bs/USD
        self.config.actualizar_tasa_bcv(60.0)

        # 3. Abono parcial: Bs 900 @ 60 Bs/USD = $15.00 USD (quedan $25.00 USD)
        res_abono = self.ops.registrar_abono(
            "V-15888999",
            monto_bs=900.0,
            descripcion="Pago Móvil parcial",
        )
        self.assertFalse(res_abono["deuda_liquidada"])
        self.assertEqual(res_abono["cliente"]["saldo_usd"], 25.0)
        self.assertEqual(res_abono["cliente"]["saldo_bs"], 1500.0)  # 25 * 60
        self.assertEqual(res_abono["cliente"]["estado"], ESTADO_ACTIVO)

        # 4. Liquidación total del saldo restante ($25.00 USD * 60 = Bs 1.500)
        res_liq = self.ops.liquidar_deuda_total("V-15888999")
        self.assertTrue(res_liq["deuda_liquidada"])
        self.assertEqual(res_liq["cliente"]["saldo_usd"], 0.0)
        self.assertEqual(res_liq["cliente"]["saldo_bs"], 0.0)
        self.assertEqual(res_liq["cliente"]["estado"], ESTADO_SOLVENTE)

    def test_consultar_estado_cuenta_detallado(self) -> None:
        """Debe devolver el estado de cuenta completo con cupo, antigüedad e historial."""
        fecha_cargo = datetime(2026, 11, 1, 10, 0)
        fecha_corte = fecha_cargo + timedelta(days=20)

        self.ops.registrar_cliente("E-81234567", "Luis Mendoza", "0426-1112233")
        self.ops.registrar_cargo(
            "E-81234567",
            monto_bs=1500.0,  # $30.00 USD @ 50
            descripcion="Charcutería",
            fecha=fecha_cargo,
        )

        estado = self.ops.consultar_estado_cuenta("E-81234567", fecha_referencia=fecha_corte)
        resumen = estado["resumen_financiero"]

        self.assertEqual(estado["cliente"]["cedula"], "E-81234567")
        self.assertEqual(resumen["saldo_pendiente_usd"], 30.0)
        self.assertEqual(resumen["saldo_pendiente_bs"], 1500.0)
        self.assertEqual(resumen["credito_disponible_usd"], 70.0)
        self.assertEqual(resumen["porcentaje_cupo_utilizado"], 30.0)
        self.assertEqual(resumen["dias_sin_abono"], 20)
        self.assertTrue(resumen["en_mora_por_tiempo"])
        self.assertEqual(len(estado["historial_movimientos"]), 1)

    def test_borrado_logico_archivado_y_reactivacion(self) -> None:
        """Debe impedir archivar con deuda por defecto y conservar historial al archivar."""
        self.ops.registrar_cliente("V-18444555", "Elena Torres", "0414-8887766")
        self.ops.registrar_cargo("V-18444555", monto_bs=1000.0, descripcion="Víveres")

        # Bloqueado mientras tenga deuda pendiente
        with self.assertRaises(OperacionNoPermitidaError):
            self.ops.cerrar_o_archivar_cuenta("V-18444555")

        # Liquidamos y luego archivamos
        self.ops.liquidar_deuda_total("V-18444555")
        res_arch = self.ops.cerrar_o_archivar_cuenta("V-18444555")
        self.assertEqual(res_arch["cliente"]["estado"], ESTADO_ARCHIVADO)
        self.assertEqual(res_arch["cliente"]["cantidad_movimientos"], 2)

        # No aparece en listado activo por defecto, pero sí al incluir archivados
        self.assertEqual(len(self.ops.listar_clientes(incluir_archivados=False)), 0)
        self.assertEqual(len(self.ops.listar_clientes(incluir_archivados=True)), 1)

        # No permite nuevos cargos estando archivada
        with self.assertRaises(OperacionNoPermitidaError):
            self.ops.registrar_cargo("V-18444555", monto_bs=500.0)

        # Reactivación restaura estado Solvente y mantiene historial intacto
        res_reac = self.ops.reactivar_cuenta("V-18444555")
        self.assertEqual(res_reac["cliente"]["estado"], ESTADO_SOLVENTE)
        self.assertEqual(res_reac["cliente"]["cantidad_movimientos"], 2)

    def test_cliente_inexistente_lanza_error(self) -> None:
        """Debe propagar ClienteNoEncontradoError ante cédulas no registradas."""
        with self.assertRaises(ClienteNoEncontradoError):
            self.ops.consultar_estado_cuenta("V-99999999")


if __name__ == "__main__":
    unittest.main()
