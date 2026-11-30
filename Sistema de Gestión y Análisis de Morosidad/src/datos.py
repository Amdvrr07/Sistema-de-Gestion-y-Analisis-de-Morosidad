import pandas as pd
import os
from src.write_load import leer_datos

DIRECTORIO = os.path.dirname(os.path.abspath(__file__))
CARPETA_DATA = os.path.join(DIRECTORIO, "..", "data")


def crear_dataframe_clientes(datos=None) -> pd.DataFrame:
  """Construye y retorna un DataFrame con los datos de clientes de la cartera."""
  if datos is None:
    datos = leer_datos()

  datos_dict = datos.to_dict() if hasattr(datos, "to_dict") else datos
  if not isinstance(datos_dict, dict):
    return pd.DataFrame()

  clientes = datos_dict.get("clientes", {})
  if not clientes:
    return pd.DataFrame()

  return pd.DataFrame(list(clientes.values()))


def crear_dataframe_movimientos(cartera=None) -> pd.DataFrame:
  """Construye un DataFrame plano con los movimientos asociados a cada cliente."""
  if cartera is None:
    cartera = leer_datos()

  filas = []
  clientes_iter = (
      cartera.values() if isinstance(cartera, dict) else getattr(cartera, "clientes", cartera)
  )

  if not clientes_iter:
    return pd.DataFrame()

  for cliente in clientes_iter:
    cliente_dict = cliente.to_dict() if hasattr(cliente, "to_dict") else {}
    cedula = cliente_dict.get("cedula")
    nombre = cliente_dict.get("nombre")
    estado = cliente_dict.get("estado")

    for mov in getattr(cliente, "movimientos", []):
      fila = mov.to_dict() if hasattr(mov, "to_dict") else dict(mov)
      fila["cedula"] = cedula
      fila["nombre"] = nombre
      fila["estado"] = estado
      filas.append(fila)

  return pd.DataFrame(filas)

def exportar_dataframe_csv(df: pd.DataFrame, nombre_archivo: str) -> bool:
  """Guarda un DataFrame como CSV dentro de la carpeta `data/` del proyecto."""
  try:
    if not nombre_archivo.endswith(".csv"):
      nombre_archivo = f"{nombre_archivo}.csv"

    if os.path.dirname(nombre_archivo) == "":
      ruta_final = os.path.join(CARPETA_DATA, nombre_archivo)
    else:
      ruta_final = nombre_archivo

    carpeta = os.path.dirname(ruta_final)
    if carpeta and not os.path.exists(carpeta):
      os.makedirs(carpeta)

    df.to_csv(ruta_final, index=False, encoding="utf-8")
    return True
  except (OSError, ValueError, TypeError) as e:
    print(f"Error al exportar CSV: {e}")
    return False

  
if __name__ == "__main__":
  df_clientes = crear_dataframe_clientes()
  df_movimientos = crear_dataframe_movimientos()
  y = exportar_dataframe_csv(df_movimientos, 'dato')
  print(df_clientes.info())
  print(f"Total movimientos en tabla: {len(df_movimientos)}")
  print(y)
