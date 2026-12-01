import unittest
from datetime import datetime, timedelta

import importlib
import pkgutil
import src
from src.models import cartera as _mod_cartera

ConfiguracionGlobal = getattr(_mod_cartera, "ConfiguracionGlobal", None)
if ConfiguracionGlobal is None:
    for _, _nombre, _ in pkgutil.walk_packages(src.__path__, "src."):
        try:
            _m = importlib.import_module(_nombre)
            if hasattr(_m, "ConfiguracionGlobal"):
                ConfiguracionGlobal = _m.ConfiguracionGlobal
                break
        except Exception:
            pass

from src.models.cartera import Cartera
from src.models.cliente import ESTADO_EN_ALERTA
from src.models.excepciones import OperacionNoPermitidaError
from src.services.motor_riesgo import (
    SEMAFORO_AMARILLO,
    SEMAFORO_ROJO,
    SEMAFORO_SIN_DEUDA,
    SEMAFORO_VERDE,
    MotorRiesgo,
)
from src.services.operaciones_negocio import OperacionesNegocio


class TestMotorRiesgo(unittest.TestCase):
    def setUp(self):
        self.hoy = datetime(2026, 12, 1, 12, 0)
        self.config = ConfiguracionGlobal(
            tasa_bcv=45.0,
            limite_credito_usd=100.0,
            umbral_dias_sin_abono=15,
            nombre_comercio="Bodega La Esquina",
        )
        self.cartera = Cartera(self.config)
        self.ops = OperacionesNegocio(self.cartera)
        self.motor = MotorRiesgo(self.ops)

        # Cliente en Rojo: $80 USD y 20 días sin abono
        self.ops.registrar_cliente("V-11111111", "Carlos Perez", "0414-1111111")
        self.ops.registrar_cargo(
            "V-11111111",
            monto_bs=3600.0,
            descripcion="Mercado",
            fecha=self.hoy - timedelta(days=20),
        )

        # Cliente en Amarillo: $75 USD (75% del límite) y 5 días sin abono
        self.ops.registrar_cliente("V-22222222", "Maria Gomez", "0412-2222222")
        self.ops.registrar_cargo(
            "V-22222222",
            monto_bs=3375.0,
            descripcion="Viveres",
            fecha=self.hoy - timedelta(days=5),
        )

        # Cliente en Verde: $20 USD y 2 días sin abono
        self.ops.registrar_cliente("V-33333333", "Luis Diaz", "0424-3333333")
        self.ops.registrar_cargo(
            "V-33333333",
            monto_bs=900.0,
            descripcion="Panaderia",
            fecha=self.hoy - timedelta(days=2),
        )

        # Cliente solvente sin deuda
        self.ops.registrar_cliente("V-44444444", "Ana Rojas", "0416-4444444")

    def test_clasificacion_semaforo(self):
        self.assertEqual(
            self.motor.evaluar_por_cedula("V-11111111", self.hoy).semaforo,
            SEMAFORO_ROJO,
        )
        self.assertEqual(
            self.motor.evaluar_por_cedula("V-22222222", self.hoy).semaforo,
            SEMAFORO_AMARILLO,
        )
        self.assertEqual(
            self.motor.evaluar_por_cedula("V-33333333", self.hoy).semaforo,
            SEMAFORO_VERDE,
        )
        self.assertEqual(
            self.motor.evaluar_por_cedula("V-44444444", self.hoy).semaforo,
            SEMAFORO_SIN_DEUDA,
        )

    def test_sincronizacion_estados_en_alerta(self):
        cambios = self.motor.sincronizar_estados(self.hoy)
        self.assertIn("V-11111111", cambios["marcados_en_alerta"])
        self.assertEqual(
            self.cartera.obtener_cliente("V-11111111").estado,
            ESTADO_EN_ALERTA,
        )

    def test_ranking_y_filtros(self):
        ranking = self.motor.ranking_morosos(criterio="riesgo", fecha_referencia=self.hoy)
        self.assertEqual(ranking[0].cedula, "V-11111111")
        rojos = self.motor.filtrar_morosos(semaforo="rojo", fecha_referencia=self.hoy)
        self.assertEqual(len(rojos), 1)

    def test_busqueda_parcial(self):
        encontrados = self.motor.buscar_clientes("maria")
        self.assertEqual(len(encontrados), 1)
        self.assertEqual(encontrados[0].cedula, "V-22222222")

    def test_recordatorio_whatsapp(self):
        wa = self.motor.generar_recordatorio_whatsapp("V-11111111", self.hoy)
        self.assertTrue(wa["enlace_whatsapp"].startswith("https://wa.me/584141111111"))

        with self.assertRaises(OperacionNoPermitidaError):
            self.motor.generar_recordatorio_whatsapp("V-44444444", self.hoy)

    def test_integracion_bloque_4_y_archivado(self):
        estado = self.motor.consultar_estado_con_riesgo("V-11111111", self.hoy)
        self.assertIn("resumen_financiero", estado)
        self.assertEqual(estado["evaluacion_riesgo"]["semaforo"], SEMAFORO_ROJO)

        self.ops.cerrar_o_archivar_cuenta("V-33333333", permitir_con_deuda=True)
        with self.assertRaises(OperacionNoPermitidaError):
            self.motor.generar_recordatorio_whatsapp("V-33333333", self.hoy)

    def test_exportar_tabla_para_bloque_6(self):
        tabla = self.motor.exportar_tabla_riesgo(incluir_solventes=True, fecha_referencia=self.hoy)
        self.assertEqual(len(tabla), 4)
        self.assertIn("semaforo", tabla[0])


if __name__ == "__main__":
    unittest.main()
