"""Paquete de servicios y lógica de aplicación (Bloque 4).

Expone la clase ``OperacionesNegocio`` para gestionar las operaciones de cartera
de manera desacoplada respecto a la interfaz de usuario y la persistencia.
"""

from .operaciones_negocio import OperacionesNegocio

__all__ = ["OperacionesNegocio"]
