import os
import tempfile
import unittest
import pandas as pd

import src.write_load as write_load
from src.config.parametros import ConfiguracionGlobal
from src.models.cartera import Cartera


class TestBloque3Persistencia(unittest.TestCase):

  def setUp(self):
    self.temp_dir = tempfile.TemporaryDirectory()
    self.ruta_original = write_load.RUTA_JSON
    write_load.RUTA_JSON = os.path.join(self.temp_dir.name, "base_dato.json")

  def tearDown(self):
    write_load.RUTA_JSON = self.ruta_original
    self.temp_dir.cleanup()

  def test_escribir_y_leer_cartera(self):
    config = ConfiguracionGlobal(40.0)
    cartera = Cartera(config)
    self.assertFalse(write_load.escribir_datos({'u':'o'}))
    self.assertTrue(write_load.escribir_datos(cartera))

    
    self.assertTrue(os.path.exists(write_load.RUTA_JSON))

  def test_dataframe_con_movimientos_vacio(self):
    config = ConfiguracionGlobal(40.0)
    cartera = Cartera(config)
    filas = [
        m.to_dict() for cliente in cartera for m in cliente.movimientos
    ]  #[span_5](start_span)[span_5](end_span)
    df = pd.DataFrame(filas)
    self.assertIsInstance(df, pd.DataFrame)


if __name__ == "__main__":
  unittest.main()