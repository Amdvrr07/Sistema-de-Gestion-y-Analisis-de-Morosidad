"""Bloque 2: Gestor de Cartera indexado en O(1) por cédula.

Centraliza la colección de clientes utilizando una tabla hash (``dict``) indexada
por cédula normalizada para garantizar acceso en tiempo constante O(1), impedir
duplicados, aplicar borrado lógico y generar resúmenes agrupados con
``collections.defaultdict``.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import TYPE_CHECKING, Any, Iterator

from .cliente import ESTADO_ARCHIVADO, ESTADO_SOLVENTE, Cliente
from .excepciones import (
    CedulaDuplicadaError,
    ClienteNoEncontradoError,
    FormatoInvalidoError,
)
from .movimiento import TIPO_ABONO, TIPO_CARGO, Movimiento
from .validadores import validar_y_normalizar_cedula

if TYPE_CHECKING:
    from src.config.parametros import ConfiguracionGlobal


class Cartera:
    """Contenedor principal de clientes y movimientos indexado por cédula en O(1)."""

    def __init__(self, configuracion: ConfiguracionGlobal) -> None:
        """Inicializa la cartera inyectando la configuración global del Bloque 1."""
        from src.config.parametros import ConfiguracionGlobal

        if not isinstance(configuracion, ConfiguracionGlobal):
            raise TypeError("Se requiere una instancia válida de ConfiguracionGlobal.")

        self._configuracion: ConfiguracionGlobal = configuracion
        # Tabla hash O(1): clave = cédula normalizada ('V-12345678'), valor = Cliente
        self._clientes: dict[str, Cliente] = {}

    @property
    def configuracion(self) -> ConfiguracionGlobal:
        """Referencia a la configuración global asociada a la cartera."""
        return self._configuracion

    def registrar_cliente(
        self,
        cedula: str,
        nombre: str,
        telefono: str,
        estado_inicial: str = ESTADO_SOLVENTE,
    ) -> Cliente:
        """Crea y registra un nuevo cliente verificando que su cédula no esté duplicada.

        Raises:
            CedulaDuplicadaError: Si la cédula ya existe en la cartera.
            FormatoInvalidoError: Si cédula, nombre, teléfono o estado son inválidos.
        """
        cliente = Cliente(
            cedula=cedula,
            nombre=nombre,
            telefono=telefono,
            estado=estado_inicial,
        )
        self.agregar_cliente(cliente)
        return cliente

    def agregar_cliente(self, cliente: Cliente) -> None:
        """Agrega una instancia ``Cliente`` existente evitando duplicados por cédula."""
        if not isinstance(cliente, Cliente):
            raise TypeError("Se esperaba una instancia de Cliente.")

        if cliente.cedula in self._clientes:
            raise CedulaDuplicadaError(
                f"Ya existe un cliente registrado con la cédula {cliente.cedula}."
            )
        self._clientes[cliente.cedula] = cliente

    def obtener_cliente(self, cedula: str) -> Cliente:
        """Busca y retorna un cliente por su cédula en tiempo O(1).

        Raises:
            FormatoInvalidoError: Si la cédula no cumple el formato válido.
            ClienteNoEncontradoError: Si no existe ningún cliente con esa cédula.
        """
        cedula_norm = validar_y_normalizar_cedula(cedula)
        try:
            return self._clientes[cedula_norm]
        except KeyError as exc:
            raise ClienteNoEncontradoError(
                f"No se encontró ningún cliente con la cédula {cedula_norm}."
            ) from exc

    def existe_cliente(self, cedula: str) -> bool:
        """Verifica en O(1) si la cédula está registrada; retorna ``False`` si es inválida."""
        try:
            cedula_norm = validar_y_normalizar_cedula(cedula)
        except FormatoInvalidoError:
            return False
        else:
            return cedula_norm in self._clientes

    def actualizar_datos_cliente(
        self,
        cedula: str,
        nombre: str | None = None,
        telefono: str | None = None,
    ) -> Cliente:
        """Actualiza nombre y/o teléfono de un cliente existente."""
        cliente = self.obtener_cliente(cedula)
        if nombre is not None:
            cliente.nombre = nombre
        if telefono is not None:
            cliente.telefono = telefono
        return cliente

    def archivar_cliente(self, cedula: str) -> Cliente:
        """Aplica borrado lógico al cliente sin eliminarlo del diccionario ni perder historial."""
        cliente = self.obtener_cliente(cedula)
        cliente.archivar()
        return cliente

    def reactivar_cliente(self, cedula: str) -> Cliente:
        """Reactiva un cliente previamente archivado."""
        cliente = self.obtener_cliente(cedula)
        cliente.reactivar()
        return cliente

    def listar_clientes(
        self,
        incluir_archivados: bool = True,
        estado: str | None = None,
    ) -> list[Cliente]:
        """Retorna una lista de clientes filtrada opcionalmente por estado."""
        resultado: list[Cliente] = []
        for cliente in self._clientes.values():
            if not incluir_archivados and cliente.estado == ESTADO_ARCHIVADO:
                continue
            if estado is not None and cliente.estado != estado:
                continue
            resultado.append(cliente)
        return resultado

    def registrar_cargo(
        self,
        cedula: str,
        monto_bs: float,
        descripcion: str = "",
        tasa_bcv: float | None = None,
        fecha: datetime | str | None = None,
        permitir_exceder_limite: bool = False,
    ) -> Movimiento:
        """Registra un cargo (venta fiada) usando la tasa BCV y el límite global vigentes."""
        cliente = self.obtener_cliente(cedula)
        tasa_aplicada = (
            self._configuracion.tasa_bcv if tasa_bcv is None else tasa_bcv
        )
        movimiento = Movimiento(
            tipo=TIPO_CARGO,
            monto_bs=monto_bs,
            tasa_bcv=tasa_aplicada,
            descripcion=descripcion,
            fecha=fecha,
        )
        limite = (
            None if permitir_exceder_limite else self._configuracion.limite_credito_usd
        )
        cliente.registrar_movimiento(
            movimiento,
            limite_credito_usd=limite,
        )
        return movimiento

    def registrar_abono(
        self,
        cedula: str,
        monto_bs: float,
        descripcion: str = "",
        tasa_bcv: float | None = None,
        fecha: datetime | str | None = None,
    ) -> Movimiento:
        """Registra un abono (pago) congelando su equivalente USD a la tasa aplicada."""
        cliente = self.obtener_cliente(cedula)
        tasa_aplicada = (
            self._configuracion.tasa_bcv if tasa_bcv is None else tasa_bcv
        )
        movimiento = Movimiento(
            tipo=TIPO_ABONO,
            monto_bs=monto_bs,
            tasa_bcv=tasa_aplicada,
            descripcion=descripcion,
            fecha=fecha,
        )
        cliente.registrar_movimiento(movimiento)
        return movimiento

    def deuda_total_usd(self, incluir_archivados: bool = False) -> float:
        """Calcula la suma total de saldos pendientes en USD."""
        total = Decimal("0.00")
        for cliente in self._clientes.values():
            if not incluir_archivados and cliente.estado == ESTADO_ARCHIVADO:
                continue
            total += Decimal(str(cliente.saldo_usd))
        return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    def deuda_total_bs(self, incluir_archivados: bool = False) -> float:
        """Convierte la deuda total pendiente en USD a bolívares a la tasa BCV vigente."""
        return self._configuracion.convertir_usd_a_bs(
            self.deuda_total_usd(incluir_archivados=incluir_archivados)
        )

    def resumen_por_estado(self) -> dict[str, dict[str, Any]]:
        """Agrupa clientes y deuda pendiente por estado usando ``collections.defaultdict``."""
        agrupado: defaultdict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "cantidad_clientes": 0,
                "deuda_total_usd": Decimal("0.00"),
                "deuda_total_bs": 0.0,
                "cedulas": [],
            }
        )

        for cliente in self._clientes.values():
            grupo = agrupado[cliente.estado]
            grupo["cantidad_clientes"] += 1
            grupo["deuda_total_usd"] += Decimal(str(cliente.saldo_usd))
            grupo["cedulas"].append(cliente.cedula)

        resultado: dict[str, dict[str, Any]] = {}
        for estado, datos in agrupado.items():
            deuda_usd = float(
                datos["deuda_total_usd"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            )
            resultado[estado] = {
                "cantidad_clientes": datos["cantidad_clientes"],
                "deuda_total_usd": deuda_usd,
                "deuda_total_bs": self._configuracion.convertir_usd_a_bs(deuda_usd),
                "cedulas": datos["cedulas"],
            }
        return resultado

    def resumen_movimientos_por_tipo(self) -> dict[str, dict[str, Any]]:
        """Agrupa todos los movimientos de la cartera por tipo usando ``defaultdict``."""
        agrupado: defaultdict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "cantidad": 0,
                "total_usd": Decimal("0.00"),
                "total_bs_historico": Decimal("0.00"),
            }
        )

        for cliente in self._clientes.values():
            for mov in cliente.movimientos:
                grupo = agrupado[mov.tipo]
                grupo["cantidad"] += 1
                grupo["total_usd"] += Decimal(str(mov.monto_usd))
                grupo["total_bs_historico"] += Decimal(str(mov.monto_bs))

        resultado: dict[str, dict[str, Any]] = {}
        for tipo, datos in agrupado.items():
            resultado[tipo] = {
                "cantidad": datos["cantidad"],
                "total_usd": float(
                    datos["total_usd"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                ),
                "total_bs_historico": float(
                    datos["total_bs_historico"].quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                ),
            }
        return resultado

    def to_dict(self) -> dict[str, Any]:
        """Serializa toda la cartera (configuración + clientes) para persistencia en Rol 2."""
        return {
            "configuracion": self._configuracion.to_dict(),
            "clientes": {
                cedula: cliente.to_dict() for cedula, cliente in self._clientes.items()
            },
        }

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        configuracion: ConfiguracionGlobal | None = None,
    ) -> Cartera:
        """Reconstruye una ``Cartera`` completa desde un diccionario serializado."""
        from src.config.parametros import ConfiguracionGlobal

        if not isinstance(data, dict):
            raise FormatoInvalidoError("Los datos de la cartera deben ser un diccionario.")

        if configuracion is None:
            if "configuracion" not in data:
                raise FormatoInvalidoError(
                    "Falta la sección 'configuracion' para reconstruir la cartera."
                )
            config_obj = ConfiguracionGlobal.from_dict(data["configuracion"])
        else:
            config_obj = configuracion

        cartera = cls(configuracion=config_obj)
        clientes_raw = data.get("clientes", {})

        if isinstance(clientes_raw, dict):
            items_clientes = clientes_raw.values()
        elif isinstance(clientes_raw, list):
            items_clientes = clientes_raw
        else:
            raise FormatoInvalidoError(
                "El campo 'clientes' debe ser un diccionario indexado por cédula o una lista."
            )

        for cliente_data in items_clientes:
            cliente = Cliente.from_dict(cliente_data)
            cartera.agregar_cliente(cliente)

        return cartera

    def __len__(self) -> int:
        """Retorna el total de clientes registrados (incluyendo archivados)."""
        return len(self._clientes)

    def __contains__(self, cedula: object) -> bool:
        """Permite verificar pertenencia en O(1) con ``'V-12345678' in cartera``."""
        if not isinstance(cedula, str):
            return False
        return self.existe_cliente(cedula)

    def __iter__(self) -> Iterator[Cliente]:
        """Permite iterar directamente sobre los objetos ``Cliente`` de la cartera."""
        return iter(self._clientes.values())

    def __str__(self) -> str:
        return (
            f"Cartera('{self._configuracion.nombre_comercio}' | "
            f"Clientes: {len(self)} | "
            f"Deuda activa: ${self.deuda_total_usd():.2f} USD / "
            f"Bs {self.deuda_total_bs():,.2f})"
        )
