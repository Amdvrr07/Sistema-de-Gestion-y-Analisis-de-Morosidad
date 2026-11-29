"""Bloque 2: Entidad Cliente con saldo anclado en USD y borrado lógico.

Modela la cuenta de crédito de un cliente de microcomercio manteniendo:
- Identificación única por cédula venezolana.
- Encapsulación con ``@property`` y validadores estrictos.
- Historial cronológico de ``Movimiento`` con saldo base anclado en USD.
- Recálculo dinámico a bolívares solo sobre el saldo pendiente actual.
- Estados explícitos (``Activo``, ``En Alerta``, ``Solvente``, ``Archivado``).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from .excepciones import (
    FormatoInvalidoError,
    LimiteCreditoExcedidoError,
    OperacionNoPermitidaError,
)
from .movimiento import TIPO_ABONO, TIPO_CARGO, Movimiento
from .validadores import (
    calcular_equivalente_bs,
    validar_fecha,
    validar_monto_positivo,
    validar_y_normalizar_cedula,
    validar_y_normalizar_nombre,
    validar_y_normalizar_telefono,
)

ESTADO_ACTIVO = "Activo"
ESTADO_EN_ALERTA = "En Alerta"
ESTADO_SOLVENTE = "Solvente"
ESTADO_ARCHIVADO = "Archivado"
ESTADOS_VALIDOS = (ESTADO_ACTIVO, ESTADO_EN_ALERTA, ESTADO_SOLVENTE, ESTADO_ARCHIVADO)


class Cliente:
    """Entidad de dominio que representa a un cliente con cuenta fiada en FiaoSmart."""

    def __init__(
        self,
        cedula: str,
        nombre: str,
        telefono: str,
        estado: str = ESTADO_SOLVENTE,
        fecha_registro: datetime | str | None = None,
        fecha_inicio_deuda: datetime | str | None = None,
        movimientos: list[Movimiento] | None = None,
    ) -> None:
        """Inicializa un cliente validando sus datos de identificación y contacto.

        Args:
            cedula: Cédula venezolana única (``V-12345678`` o ``E-12345678``).
            nombre: Nombre completo del cliente (limpiado con ``.strip().title()``).
            telefono: Número telefónico venezolano válido.
            estado: Estado inicial (por defecto ``"Solvente"``).
            fecha_registro: Fecha de alta en el sistema.
            fecha_inicio_deuda: Fecha en que inició el ciclo actual de deuda, si existe.
            movimientos: Lista opcional de movimientos históricos al deserializar.
        """
        self._cedula: str = validar_y_normalizar_cedula(cedula)
        self._nombre: str = validar_y_normalizar_nombre(nombre)
        self._telefono: str = validar_y_normalizar_telefono(telefono)
        self._estado: str = self._validar_estado(estado)
        self._fecha_registro: datetime = validar_fecha(fecha_registro)
        self._fecha_inicio_deuda: datetime | None = (
            validar_fecha(fecha_inicio_deuda) if fecha_inicio_deuda is not None else None
        )
        self._movimientos: list[Movimiento] = []

        if movimientos:
            for mov in movimientos:
                if not isinstance(mov, Movimiento):
                    raise FormatoInvalidoError(
                        "Todos los elementos de 'movimientos' deben ser instancias de Movimiento."
                    )
                self._movimientos.append(mov)
            self._movimientos.sort(key=lambda m: m.fecha)

    @staticmethod
    def _validar_estado(estado: Any) -> str:
        """Valida que el estado pertenezca al catálogo oficial."""
        if not isinstance(estado, str):
            raise FormatoInvalidoError("El estado del cliente debe ser una cadena de texto.")
        estado_limpio = " ".join(estado.strip().split()).title()
        if estado_limpio not in ESTADOS_VALIDOS:
            raise FormatoInvalidoError(
                f"Estado inválido: '{estado}'. Estados válidos: {ESTADOS_VALIDOS}."
            )
        return estado_limpio

    @property
    def cedula(self) -> str:
        """Cédula única del cliente (identificador inmutable)."""
        return self._cedula

    @property
    def nombre(self) -> str:
        """Nombre completo normalizado del cliente."""
        return self._nombre

    @nombre.setter
    def nombre(self, nuevo_nombre: str) -> None:
        self._nombre = validar_y_normalizar_nombre(nuevo_nombre)

    @property
    def telefono(self) -> str:
        """Teléfono venezolano normalizado (``0XXX-XXXXXXX``)."""
        return self._telefono

    @telefono.setter
    def telefono(self, nuevo_telefono: str) -> None:
        self._telefono = validar_y_normalizar_telefono(nuevo_telefono)

    @property
    def estado(self) -> str:
        """Estado actual de la cuenta (Activo, En Alerta, Solvente, Archivado)."""
        return self._estado

    @estado.setter
    def estado(self, nuevo_estado: str) -> None:
        self._estado = self._validar_estado(nuevo_estado)

    @property
    def fecha_registro(self) -> datetime:
        """Fecha de registro del cliente en el sistema."""
        return self._fecha_registro

    @property
    def fecha_inicio_deuda(self) -> datetime | None:
        """Fecha de inicio del ciclo de deuda actual, o ``None`` si está solvente."""
        return self._fecha_inicio_deuda

    @property
    def movimientos(self) -> list[Movimiento]:
        """Copia del historial cronológico de movimientos para proteger encapsulación."""
        return list(self._movimientos)

    @property
    def total_cargos_usd(self) -> float:
        """Suma histórica de cargos en USD."""
        total = sum(
            (Decimal(str(m.monto_usd)) for m in self._movimientos if m.tipo == TIPO_CARGO),
            Decimal("0.00"),
        )
        return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    @property
    def total_abonos_usd(self) -> float:
        """Suma histórica de abonos en USD."""
        total = sum(
            (Decimal(str(m.monto_usd)) for m in self._movimientos if m.tipo == TIPO_ABONO),
            Decimal("0.00"),
        )
        return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    @property
    def saldo_usd(self) -> float:
        """Saldo pendiente actual anclado en USD (cargos - abonos)."""
        cargos = sum(
            (Decimal(str(m.monto_usd)) for m in self._movimientos if m.tipo == TIPO_CARGO),
            Decimal("0.00"),
        )
        abonos = sum(
            (Decimal(str(m.monto_usd)) for m in self._movimientos if m.tipo == TIPO_ABONO),
            Decimal("0.00"),
        )
        neto = (cargos - abonos).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if neto < Decimal("0.00"):
            return 0.0
        return float(neto)

    @property
    def esta_solvente(self) -> bool:
        """Indica si el cliente no posee deuda pendiente (saldo USD == 0)."""
        return self.saldo_usd == 0.0

    @property
    def ultimo_movimiento(self) -> Movimiento | None:
        """Último movimiento cronológico registrado, o ``None`` si no hay historial."""
        return self._movimientos[-1] if self._movimientos else None

    @property
    def ultimo_abono(self) -> Movimiento | None:
        """Último abono cronológico registrado, o ``None`` si nunca ha abonado."""
        for mov in reversed(self._movimientos):
            if mov.tipo == TIPO_ABONO:
                return mov
        return None

    def calcular_saldo_bs(self, tasa_bcv_actual: float) -> float:
        """Recalcula dinámicamente el saldo pendiente actual a bolívares.

        Args:
            tasa_bcv_actual: Tasa BCV vigente en el sistema.

        Returns:
            Saldo pendiente en Bs al tipo de cambio vigente (0.0 si está solvente).
        """
        return calcular_equivalente_bs(self.saldo_usd, tasa_bcv_actual)

    def dias_sin_abono(self, fecha_referencia: datetime | str | None = None) -> int:
        """Calcula los días transcurridos sin recibir abono durante la deuda vigente.

        Considera la fecha más reciente entre el inicio de la deuda actual y el último
        abono recibido, para no arrastrar fechas de ciclos de deuda ya liquidados.
        """
        if self.saldo_usd == 0.0 or self._fecha_inicio_deuda is None:
            return 0

        ref = validar_fecha(fecha_referencia)
        fecha_base = self._fecha_inicio_deuda
        ultimo_ab = self.ultimo_abono
        if ultimo_ab is not None and ultimo_ab.fecha > fecha_base:
            fecha_base = ultimo_ab.fecha

        dias = (ref - fecha_base).days
        return max(0, dias)

    def registrar_movimiento(
        self,
        movimiento: Movimiento,
        limite_credito_usd: float | None = None,
    ) -> None:
        """Registra un cargo o abono actualizando el saldo, ciclo de deuda y estado.

        Args:
            movimiento: Instancia válida de ``Movimiento``.
            limite_credito_usd: Tope máximo de deuda permitido en USD (para cargos).

        Raises:
            OperacionNoPermitidaError: Si el cliente está archivado o el abono excede la deuda.
            LimiteCreditoExcedidoError: Si un cargo supera ``limite_credito_usd``.
        """
        if not isinstance(movimiento, Movimiento):
            raise FormatoInvalidoError("Se esperaba una instancia de Movimiento.")

        if self._estado == ESTADO_ARCHIVADO:
            raise OperacionNoPermitidaError(
                f"El cliente {self._cedula} está Archivado; reactívelo antes de registrar movimientos."
            )

        saldo_actual = Decimal(str(self.saldo_usd))
        monto_mov = Decimal(str(movimiento.monto_usd))

        if movimiento.tipo == TIPO_CARGO:
            nuevo_saldo = saldo_actual + monto_mov
            if limite_credito_usd is not None:
                limite_dec = Decimal(
                    str(
                        validar_monto_positivo(
                            limite_credito_usd,
                            nombre_campo="limite_credito_usd",
                            decimales=2,
                        )
                    )
                )
                if nuevo_saldo > limite_dec:
                    raise LimiteCreditoExcedidoError(
                        f"El cargo de ${monto_mov:.2f} excede el límite de crédito de "
                        f"${limite_dec:.2f} USD para {self._cedula} (saldo proyectado: ${nuevo_saldo:.2f})."
                    )

            if saldo_actual == Decimal("0.00"):
                self._fecha_inicio_deuda = movimiento.fecha

            self._movimientos.append(movimiento)
            self._movimientos.sort(key=lambda m: m.fecha)

            if self._estado == ESTADO_SOLVENTE:
                self._estado = ESTADO_ACTIVO

        elif movimiento.tipo == TIPO_ABONO:
            if saldo_actual == Decimal("0.00"):
                raise OperacionNoPermitidaError(
                    f"El cliente {self._cedula} está solvente; no posee deuda pendiente para abonar."
                )
            if monto_mov > saldo_actual:
                raise OperacionNoPermitidaError(
                    f"El abono de ${monto_mov:.2f} USD supera el saldo pendiente de "
                    f"${saldo_actual:.2f} USD del cliente {self._cedula}."
                )

            self._movimientos.append(movimiento)
            self._movimientos.sort(key=lambda m: m.fecha)

            # Regla de negocio: al liquidar la deuda (saldo = 0), pasa a Solvente
            # conservando íntegramente su historial de movimientos.
            if self.saldo_usd == 0.0:
                self._estado = ESTADO_SOLVENTE
                self._fecha_inicio_deuda = None

    def marcar_en_alerta(self) -> None:
        """Cambia el estado a ``En Alerta`` si el cliente tiene deuda activa."""
        if self._estado == ESTADO_ARCHIVADO:
            raise OperacionNoPermitidaError(
                f"No se puede poner en alerta al cliente archivado {self._cedula}."
            )
        if self.saldo_usd == 0.0:
            raise OperacionNoPermitidaError(
                f"El cliente {self._cedula} está solvente; no aplica estado 'En Alerta'."
            )
        self._estado = ESTADO_EN_ALERTA

    def archivar(self) -> None:
        """Aplica borrado lógico cambiando el estado a ``Archivado`` sin eliminar historial."""
        self._estado = ESTADO_ARCHIVADO

    def reactivar(self) -> None:
        """Reactiva un cliente archivado asignando ``Solvente`` o ``Activo`` según su saldo."""
        if self._estado != ESTADO_ARCHIVADO:
            return
        self._estado = ESTADO_SOLVENTE if self.saldo_usd == 0.0 else ESTADO_ACTIVO

    def to_dict(self) -> dict[str, Any]:
        """Serializa el cliente y su historial completo a diccionario JSON-compatible."""
        return {
            "cedula": self._cedula,
            "nombre": self._nombre,
            "telefono": self._telefono,
            "estado": self._estado,
            "fecha_registro": self._fecha_registro.isoformat(),
            "fecha_inicio_deuda": (
                self._fecha_inicio_deuda.isoformat()
                if self._fecha_inicio_deuda is not None
                else None
            ),
            "movimientos": [mov.to_dict() for mov in self._movimientos],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Cliente:
        """Reconstruye una instancia de ``Cliente`` y sus movimientos desde un diccionario."""
        if not isinstance(data, dict):
            raise FormatoInvalidoError("Los datos del cliente deben ser un diccionario.")

        try:
            cedula = data["cedula"]
            nombre = data["nombre"]
            telefono = data["telefono"]
        except KeyError as exc:
            raise FormatoInvalidoError(
                f"Falta la clave obligatoria en cliente: {exc}"
            ) from exc

        movimientos_raw = data.get("movimientos", [])
        if not isinstance(movimientos_raw, list):
            raise FormatoInvalidoError("El campo 'movimientos' debe ser una lista.")

        movimientos = [Movimiento.from_dict(item) for item in movimientos_raw]

        return cls(
            cedula=cedula,
            nombre=nombre,
            telefono=telefono,
            estado=data.get("estado", ESTADO_SOLVENTE),
            fecha_registro=data.get("fecha_registro"),
            fecha_inicio_deuda=data.get("fecha_inicio_deuda"),
            movimientos=movimientos,
        )

    def __len__(self) -> int:
        """Retorna la cantidad total de movimientos registrados para el cliente."""
        return len(self._movimientos)

    def __str__(self) -> str:
        return (
            f"{self._nombre} ({self._cedula}) | Tel: {self._telefono} | "
            f"Estado: {self._estado} | Saldo: ${self.saldo_usd:.2f} USD "
            f"({len(self)} movs)"
        )

    def __repr__(self) -> str:
        return (
            f"Cliente(cedula={self._cedula!r}, nombre={self._nombre!r}, "
            f"telefono={self._telefono!r}, estado={self._estado!r}, "
            f"saldo_usd={self.saldo_usd!r})"
        )
