"""Pruebas unitarias para los Bloques 1 y 2 del Sistema de Gestión y Análisis de Morosidad (Rol 1).

Cubre configuración global, validadores, excepciones de dominio, inmutabilidad
cambiaria en Movimiento, lógica contable en USD de Cliente, borrado lógico,
gestión O(1) en Cartera y serialización JSON para integración con el Rol 2.

Nota de privacidad: Todos los datos utilizados son 100% ficticios.
"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta

from src.config.parametros import ConfiguracionGlobal
from src.models.cartera import Cartera
from src.models.cliente import (
    ESTADO_ACTIVO,
    ESTADO_ARCHIVADO,
    ESTADO_EN_ALERTA,
    ESTADO_SOLVENTE,
    Cliente,
)
from src.models.excepciones import (
    CedulaDuplicadaError,
    ClienteNoEncontradoError,
    ConfiguracionInvalidaError,
    FormatoInvalidoError,
    LimiteCreditoExcedidoError,
    MontoInvalidoError,
    OperacionNoPermitidaError,
    TasaBCVInvalidaError,
)
from src.models.movimiento import TIPO_ABONO, TIPO_CARGO, Movimiento
from src.models.validadores import (
    validar_monto_positivo,
    validar_y_normalizar_cedula,
    validar_y_normalizar_nombre,
    validar_y_normalizar_telefono,
)


class TestBloque1ConfiguracionGlobal(unittest.TestCase):
    """Pruebas del Bloque 1: ConfiguracionGlobal."""

    def test_creacion_y_actualizacion_parametros(self) -> None:
        fecha_inicial = datetime(2026, 11, 1, 9, 0)
        config = ConfiguracionGlobal(
            tasa_bcv=42.50,
            limite_credito_usd=150.0,
            umbral_dias_sin_abono=20,
            nombre_comercio="  Bodega La Esperanza  ",
            fecha_actualizacion=fecha_inicial,
        )

        self.assertEqual(config.tasa_bcv, 42.50)
        self.assertEqual(config.limite_credito_usd, 150.0)
        self.assertEqual(config.umbral_dias_sin_abono, 20)
        self.assertEqual(config.nombre_comercio, "Bodega La Esperanza")
        self.assertEqual(config.fecha_actualizacion, fecha_inicial)

        nueva_fecha = datetime(2026, 11, 10, 14, 30)
        config.actualizar_tasa_bcv(45.1234, fecha=nueva_fecha)
        self.assertEqual(config.tasa_bcv, 45.1234)
        self.assertEqual(config.fecha_actualizacion, nueva_fecha)

        config.actualizar_limite_credito(200.0)
        config.actualizar_umbral_dias(30)
        self.assertEqual(config.limite_credito_usd, 200.0)
        self.assertEqual(config.umbral_dias_sin_abono, 30)

    def test_conversiones_monetarias_globales(self) -> None:
        config = ConfiguracionGlobal(tasa_bcv=40.0)
        self.assertEqual(config.convertir_bs_a_usd(400.0), 10.0)
        self.assertEqual(config.convertir_usd_a_bs(10.0), 400.0)
        self.assertEqual(config.convertir_usd_a_bs(0.0), 0.0)

    def test_rechaza_parametros_invalidos(self) -> None:
        with self.assertRaises(TasaBCVInvalidaError):
            ConfiguracionGlobal(tasa_bcv=0)
        with self.assertRaises(TasaBCVInvalidaError):
            ConfiguracionGlobal(tasa_bcv=-36.5)
        with self.assertRaises(TasaBCVInvalidaError):
            ConfiguracionGlobal(tasa_bcv="no_numerico")  # type: ignore[arg-type]
        with self.assertRaises(TasaBCVInvalidaError):
            ConfiguracionGlobal(tasa_bcv=True)  # type: ignore[arg-type]

        config = ConfiguracionGlobal(tasa_bcv=40.0)
        with self.assertRaises(MontoInvalidoError):
            config.actualizar_limite_credito(-10.0)
        with self.assertRaises(ConfiguracionInvalidaError):
            config.actualizar_umbral_dias(0)
        with self.assertRaises(ConfiguracionInvalidaError):
            config.actualizar_umbral_dias(7.5)  # type: ignore[arg-type]

    def test_serializacion_configuracion(self) -> None:
        config = ConfiguracionGlobal(
            tasa_bcv=46.75,
            limite_credito_usd=120.0,
            umbral_dias_sin_abono=14,
            nombre_comercio="Víveres El Centro",
            fecha_actualizacion=datetime(2026, 11, 20, 8, 15),
        )
        reconstruida = ConfiguracionGlobal.from_dict(config.to_dict())
        self.assertEqual(reconstruida.tasa_bcv, config.tasa_bcv)
        self.assertEqual(reconstruida.limite_credito_usd, config.limite_credito_usd)
        self.assertEqual(reconstruida.umbral_dias_sin_abono, config.umbral_dias_sin_abono)
        self.assertEqual(reconstruida.nombre_comercio, config.nombre_comercio)
        self.assertEqual(reconstruida.fecha_actualizacion, config.fecha_actualizacion)


class TestValidadores(unittest.TestCase):
    """Pruebas de validación y normalización con regex y limpieza de strings."""

    def test_cedulas_validas_e_invalidas(self) -> None:
        self.assertEqual(validar_y_normalizar_cedula(" v-12345678 "), "V-12345678")
        self.assertEqual(validar_y_normalizar_cedula("e-82123456"), "E-82123456")
        self.assertEqual(validar_y_normalizar_cedula("V-950123"), "V-950123")

        invalidas = ["12345678", "J-12345678", "V12345678", "V-123", "V-1234567890", "V-ABC123", ""]
        for cedula in invalidas:
            with self.subTest(cedula=cedula):
                with self.assertRaises(FormatoInvalidoError):
                    validar_y_normalizar_cedula(cedula)

    def test_telefonos_validos_e_invalidos(self) -> None:
        self.assertEqual(validar_y_normalizar_telefono("04141234567"), "0414-1234567")
        self.assertEqual(validar_y_normalizar_telefono(" +58 412 987 6543 "), "0412-9876543")
        self.assertEqual(validar_y_normalizar_telefono("0212-5551234"), "0212-5551234")
        self.assertEqual(validar_y_normalizar_telefono("0426 111 2233"), "0426-1112233")

        invalidos = ["0512-1234567", "0414-12345", "4141234567", "0414-abcdefg", ""]
        for telefono in invalidos:
            with self.subTest(telefono=telefono):
                with self.assertRaises(FormatoInvalidoError):
                    validar_y_normalizar_telefono(telefono)

    def test_nombres_y_montos(self) -> None:
        self.assertEqual(
            validar_y_normalizar_nombre("   maría   josé  pérez  "),
            "María José Pérez",
        )
        with self.assertRaises(FormatoInvalidoError):
            validar_y_normalizar_nombre("Juan 123")
        with self.assertRaises(FormatoInvalidoError):
            validar_y_normalizar_nombre("A")

        self.assertEqual(validar_monto_positivo(" 125.456 "), 125.46)
        for invalido in (0, -5, "-10", "abc", None, True, float("nan")):
            with self.subTest(monto=invalido):
                with self.assertRaises(MontoInvalidoError):
                    validar_monto_positivo(invalido)


class TestBloque2MovimientoYCliente(unittest.TestCase):
    """Pruebas de Movimiento, precisión cambiaria en Cliente y estados lógicos."""

    def test_movimiento_triada_inmutable_y_serializacion(self) -> None:
        fecha = datetime(2026, 11, 5, 10, 0)
        mov = Movimiento(
            tipo=TIPO_CARGO,
            monto_bs=360.0,
            tasa_bcv=36.0,
            descripcion="  Harina y arroz  ",
            fecha=fecha,
        )
        self.assertEqual(mov.monto_bs, 360.0)
        self.assertEqual(mov.tasa_bcv, 36.0)
        self.assertEqual(mov.monto_usd, 10.0)
        self.assertEqual(mov.descripcion, "Harina y arroz")
        self.assertIn("CARGO", str(mov))

        # Verificar inmutabilidad de la triada mediante propiedades de solo lectura
        with self.assertRaises(AttributeError):
            mov.monto_usd = 999.0  # type: ignore[misc]
        with self.assertRaises(AttributeError):
            mov.tasa_bcv = 50.0  # type: ignore[misc]

        copia = Movimiento.from_dict(mov.to_dict())
        self.assertEqual(copia, mov)

    def test_precision_cambiaria_y_transicion_a_solvente(self) -> None:
        """Verifica que la variación de tasa BCV no distorsione la deuda anclada en USD."""
        cliente = Cliente(
            cedula="v-20111222",
            nombre="  carlos   mendoza ",
            telefono="04141234567",
        )
        self.assertEqual(cliente.estado, ESTADO_SOLVENTE)
        self.assertEqual(len(cliente), 0)

        # Día 1: Cargo de 360 Bs a tasa BCV 36.00 -> deuda congelada = $10.00 USD
        dia_1 = datetime(2026, 11, 1, 9, 0)
        cargo = Movimiento(TIPO_CARGO, monto_bs=360.0, tasa_bcv=36.0, fecha=dia_1)
        cliente.registrar_movimiento(cargo, limite_credito_usd=50.0)

        self.assertEqual(cliente.estado, ESTADO_ACTIVO)
        self.assertEqual(cliente.saldo_usd, 10.0)
        self.assertEqual(cliente.fecha_inicio_deuda, dia_1)

        # Día 5: Tasa BCV sube a 45.00 -> saldo pendiente actual en Bs = 450.00 Bs
        self.assertEqual(cliente.calcular_saldo_bs(45.0), 450.0)

        # Cliente abona 225.00 Bs a tasa 45.00 -> abono congelado = $5.00 USD
        dia_5 = dia_1 + timedelta(days=4)
        abono_parcial = Movimiento(TIPO_ABONO, monto_bs=225.0, tasa_bcv=45.0, fecha=dia_5)
        cliente.registrar_movimiento(abono_parcial)

        self.assertEqual(cliente.saldo_usd, 5.0)
        self.assertEqual(cliente.estado, ESTADO_ACTIVO)
        self.assertEqual(cliente.calcular_saldo_bs(45.0), 225.0)

        # Día 10: Tasa BCV sube a 50.00 -> saldo restante en Bs = 250.00 Bs
        self.assertEqual(cliente.calcular_saldo_bs(50.0), 250.0)
        dia_10 = dia_1 + timedelta(days=9)
        abono_final = Movimiento(TIPO_ABONO, monto_bs=250.0, tasa_bcv=50.0, fecha=dia_10)
        cliente.registrar_movimiento(abono_final)

        # Al liquidar la deuda, pasa a Solvente conservando sus 3 movimientos históricos
        self.assertEqual(cliente.saldo_usd, 0.0)
        self.assertTrue(cliente.esta_solvente)
        self.assertEqual(cliente.estado, ESTADO_SOLVENTE)
        self.assertIsNone(cliente.fecha_inicio_deuda)
        self.assertEqual(len(cliente), 3)
        self.assertEqual(cliente.movimientos[0].tasa_bcv, 36.0)
        self.assertEqual(cliente.movimientos[1].tasa_bcv, 45.0)
        self.assertEqual(cliente.movimientos[2].tasa_bcv, 50.0)

    def test_limite_credito_y_errores_de_operacion(self) -> None:
        cliente = Cliente("V-18555444", "Ana Gómez", "0424-7778899")

        # No se puede abonar sin deuda
        with self.assertRaises(OperacionNoPermitidaError):
            cliente.registrar_movimiento(Movimiento(TIPO_ABONO, monto_bs=40.0, tasa_bcv=40.0))

        # Cargo que supera el límite de crédito de $20.00 USD
        with self.assertRaises(LimiteCreditoExcedidoError):
            cliente.registrar_movimiento(
                Movimiento(TIPO_CARGO, monto_bs=1000.0, tasa_bcv=40.0),
                limite_credito_usd=20.0,
            )

        # Cargo válido de $10.00 y abono excesivo de $15.00
        cliente.registrar_movimiento(
            Movimiento(TIPO_CARGO, monto_bs=400.0, tasa_bcv=40.0),
            limite_credito_usd=20.0,
        )
        with self.assertRaises(OperacionNoPermitidaError):
            cliente.registrar_movimiento(Movimiento(TIPO_ABONO, monto_bs=600.0, tasa_bcv=40.0))

    def test_dias_sin_abono_y_borrado_logico(self) -> None:
        cliente = Cliente("E-81222333", "Luis Rojas", "0416-3332211")
        inicio = datetime(2026, 11, 1, 10, 0)
        cliente.registrar_movimiento(Movimiento(TIPO_CARGO, 800.0, 40.0, fecha=inicio))

        self.assertEqual(cliente.dias_sin_abono(inicio + timedelta(days=12)), 12)

        fecha_abono = inicio + timedelta(days=10)
        cliente.registrar_movimiento(Movimiento(TIPO_ABONO, 400.0, 40.0, fecha=fecha_abono))
        self.assertEqual(cliente.dias_sin_abono(inicio + timedelta(days=15)), 5)

        cliente.marcar_en_alerta()
        self.assertEqual(cliente.estado, ESTADO_EN_ALERTA)

        # Borrado lógico: archiva sin perder historial y bloquea nuevos cargos
        cliente.archivar()
        self.assertEqual(cliente.estado, ESTADO_ARCHIVADO)
        self.assertEqual(len(cliente), 2)
        with self.assertRaises(OperacionNoPermitidaError):
            cliente.registrar_movimiento(Movimiento(TIPO_CARGO, 40.0, 40.0))

        cliente.reactivar()
        self.assertEqual(cliente.estado, ESTADO_ACTIVO)


class TestBloque2Cartera(unittest.TestCase):
    """Pruebas del gestor Cartera (indexación O(1), defaultdict y serialización)."""

    def setUp(self) -> None:
        self.config = ConfiguracionGlobal(
            tasa_bcv=40.0,
            limite_credito_usd=100.0,
            umbral_dias_sin_abono=15,
            nombre_comercio="Bodega El Sol",
        )
        self.cartera = Cartera(self.config)

    def test_registro_o1_y_prevencion_duplicados(self) -> None:
        cliente = self.cartera.registrar_cliente("v-15444333", "pedro pérez", "04125556677")
        self.assertIn("V-15444333", self.cartera)
        self.assertEqual(self.cartera.obtener_cliente(" V-15444333 "), cliente)
        self.assertEqual(len(self.cartera), 1)

        with self.assertRaises(CedulaDuplicadaError):
            self.cartera.registrar_cliente("V-15444333", "Otro Nombre", "04141112233")

        with self.assertRaises(ClienteNoEncontradoError):
            self.cartera.obtener_cliente("V-99999999")

    def test_operaciones_cartera_resumenes_defaultdict_y_json(self) -> None:
        self.cartera.registrar_cliente("V-11111111", "Sofía Briceño", "0414-1112233")
        self.cartera.registrar_cliente("V-22222222", "Mateo Silva", "0424-4445566")
        self.cartera.registrar_cliente("E-80333444", "Elena Torres", "0416-7778899")

        # Sofía: cargo $25, queda Activa
        self.cartera.registrar_cargo("V-11111111", monto_bs=1000.0, descripcion="Víveres")
        # Mateo: cargo $10 y abono total $10 al cambiar tasa a 50, queda Solvente
        self.cartera.registrar_cargo("V-22222222", monto_bs=400.0, descripcion="Charcutería")
        self.config.actualizar_tasa_bcv(50.0)
        self.cartera.registrar_abono("V-22222222", monto_bs=500.0, descripcion="Pago móvil")
        # Elena: cargo $10 y se archiva (borrado lógico)
        self.cartera.registrar_cargo("E-80333444", monto_bs=500.0, descripcion="Ferretería")
        self.cartera.archivar_cliente("E-80333444")

        # Deuda activa excluye archivados por defecto ($25.00 USD * 50 Bs/USD = 1250.00 Bs)
        self.assertEqual(self.cartera.deuda_total_usd(), 25.0)
        self.assertEqual(self.cartera.deuda_total_bs(), 1250.0)
        self.assertEqual(self.cartera.deuda_total_usd(incluir_archivados=True), 35.0)

        resumen_estados = self.cartera.resumen_por_estado()
        self.assertEqual(resumen_estados[ESTADO_ACTIVO]["cantidad_clientes"], 1)
        self.assertEqual(resumen_estados[ESTADO_ACTIVO]["deuda_total_usd"], 25.0)
        self.assertEqual(resumen_estados[ESTADO_SOLVENTE]["cantidad_clientes"], 1)
        self.assertEqual(resumen_estados[ESTADO_ARCHIVADO]["cantidad_clientes"], 1)

        resumen_movs = self.cartera.resumen_movimientos_por_tipo()
        self.assertEqual(resumen_movs[TIPO_CARGO]["cantidad"], 3)
        self.assertEqual(resumen_movs[TIPO_CARGO]["total_usd"], 45.0)
        self.assertEqual(resumen_movs[TIPO_ABONO]["cantidad"], 1)
        self.assertEqual(resumen_movs[TIPO_ABONO]["total_usd"], 10.0)

        # Simular persistencia JSON completa (contrato con Rol 2)
        payload_json = json.dumps(self.cartera.to_dict(), ensure_ascii=False)
        cartera_recuperada = Cartera.from_dict(json.loads(payload_json))

        self.assertEqual(len(cartera_recuperada), 3)
        self.assertEqual(cartera_recuperada.configuracion.tasa_bcv, 50.0)
        self.assertEqual(cartera_recuperada.deuda_total_usd(), 25.0)
        self.assertEqual(
            len(cartera_recuperada.obtener_cliente("V-22222222")),
            2,
        )


if __name__ == "__main__":
    unittest.main()
