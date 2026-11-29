"""Bloque 2: Entidad Movimiento (cargo o abono) con triada cambiaria inmutable.

Cada movimiento conserva de forma inmutable el monto en bolívares, la tasa BCV
aplicada en el momento de la operación y su equivalente congelado en dólares
estadounidenses (USD), evitando distorsiones contables por variación cambiaria.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from .excepciones import FormatoInvalidoError
from .validadores import (
    calcular_equivalente_usd,
    validar_fecha,
    validar_monto_positivo,
    validar_tasa_bcv,
)

TIPO_CARGO = "cargo"
TIPO_ABONO = "abono"
TIPOS_MOVIMIENTO_VALIDOS = (TIPO_CARGO, TIPO_ABONO)


class Movimiento:
    """Representa una transacción individual (cargo o abono) en la cuenta de un cliente.

    La triada ``(monto_bs, tasa_bcv, monto_usd)`` queda congelada e inmutable tras
    la creación de la instancia.
    """

    def __init__(
        self,
        tipo: str,
        monto_bs: float,
        tasa_bcv: float,
        descripcion: str = "",
        fecha: datetime | str | None = None,
        id_movimiento: str | None = None,
        monto_usd: float | None = None,
    ) -> None:
        """Crea un movimiento financiero validado.

        Args:
            tipo: Tipo de operación (``"cargo"`` o ``"abono"``).
            monto_bs: Monto de la transacción en bolívares (> 0).
            tasa_bcv: Tasa BCV aplicada en la fecha de la operación (> 0).
            descripcion: Nota opcional del producto o pago.
            fecha: Fecha y hora del movimiento (por defecto ``datetime.now()``).
            id_movimiento: Identificador único opcional (se autogenera si es ``None``).
            monto_usd: Equivalente congelado en USD (usado al reconstruir desde disco;
                si es ``None``, se calcula y congela automáticamente desde ``monto_bs / tasa_bcv``).
        """
        if not isinstance(tipo, str):
            raise FormatoInvalidoError("El tipo de movimiento debe ser 'cargo' o 'abono'.")

        tipo_norm = tipo.strip().lower()
        if tipo_norm not in TIPOS_MOVIMIENTO_VALIDOS:
            raise FormatoInvalidoError(
                f"Tipo de movimiento inválido: '{tipo}'. Valores permitidos: {TIPOS_MOVIMIENTO_VALIDOS}."
            )

        if id_movimiento is None:
            id_limpio = uuid4().hex[:12]
        elif isinstance(id_movimiento, str) and id_movimiento.strip():
            id_limpio = id_movimiento.strip()
        else:
            raise FormatoInvalidoError("El id_movimiento debe ser una cadena no vacía.")

        if not isinstance(descripcion, str):
            raise FormatoInvalidoError("La descripción del movimiento debe ser texto.")

        self._id_movimiento: str = id_limpio
        self._fecha: datetime = validar_fecha(fecha)
        self._tipo: str = tipo_norm
        self._monto_bs: float = validar_monto_positivo(
            monto_bs, nombre_campo="monto_bs", decimales=2
        )
        self._tasa_bcv: float = validar_tasa_bcv(tasa_bcv)
        self._monto_usd: float = (
            calcular_equivalente_usd(self._monto_bs, self._tasa_bcv)
            if monto_usd is None
            else validar_monto_positivo(monto_usd, nombre_campo="monto_usd", decimales=2)
        )
        self._descripcion: str = " ".join(descripcion.strip().split())

    @property
    def id_movimiento(self) -> str:
        """Identificador único del movimiento."""
        return self._id_movimiento

    @property
    def fecha(self) -> datetime:
        """Fecha y hora en que se registró el movimiento."""
        return self._fecha

    @property
    def tipo(self) -> str:
        """Tipo de movimiento: ``'cargo'`` o ``'abono'``."""
        return self._tipo

    @property
    def monto_bs(self) -> float:
        """Monto histórico registrado en bolívares (inmutable)."""
        return self._monto_bs

    @property
    def tasa_bcv(self) -> float:
        """Tasa BCV aplicada en la fecha del movimiento (inmutable)."""
        return self._tasa_bcv

    @property
    def monto_usd(self) -> float:
        """Equivalente congelado en USD (inmutable)."""
        return self._monto_usd

    @property
    def descripcion(self) -> str:
        """Descripción o detalle opcional de la operación."""
        return self._descripcion

    def to_dict(self) -> dict[str, Any]:
        """Serializa el movimiento a un diccionario listo para JSON/CSV."""
        return {
            "id_movimiento": self._id_movimiento,
            "fecha": self._fecha.isoformat(),
            "tipo": self._tipo,
            "monto_bs": self._monto_bs,
            "tasa_bcv": self._tasa_bcv,
            "monto_usd": self._monto_usd,
            "descripcion": self._descripcion,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Movimiento:
        """Reconstruye un ``Movimiento`` desde un diccionario preservando su triada congelada."""
        if not isinstance(data, dict):
            raise FormatoInvalidoError("Los datos del movimiento deben ser un diccionario.")

        try:
            tipo = data["tipo"]
            monto_bs = data["monto_bs"]
            tasa_bcv = data["tasa_bcv"]
        except KeyError as exc:
            raise FormatoInvalidoError(
                f"Falta la clave obligatoria en movimiento: {exc}"
            ) from exc

        return cls(
            tipo=tipo,
            monto_bs=monto_bs,
            tasa_bcv=tasa_bcv,
            descripcion=data.get("descripcion", ""),
            fecha=data.get("fecha"),
            id_movimiento=data.get("id_movimiento"),
            monto_usd=data.get("monto_usd"),
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Movimiento):
            return NotImplemented
        return (
            self._id_movimiento == other._id_movimiento
            and self._fecha == other._fecha
            and self._tipo == other._tipo
            and self._monto_bs == other._monto_bs
            and self._tasa_bcv == other._tasa_bcv
            and self._monto_usd == other._monto_usd
            and self._descripcion == other._descripcion
        )

    def __str__(self) -> str:
        signo = "+" if self._tipo == TIPO_CARGO else "-"
        fecha_fmt = self._fecha.strftime("%Y-%m-%d %H:%M")
        detalle = f" | {self._descripcion}" if self._descripcion else ""
        return (
            f"[{fecha_fmt}] {self._tipo.upper():5s} | "
            f"{signo}${self._monto_usd:.2f} USD "
            f"(Bs {self._monto_bs:,.2f} @ {self._tasa_bcv:.2f}){detalle}"
        )

    def __repr__(self) -> str:
        return (
            f"Movimiento(id_movimiento={self._id_movimiento!r}, tipo={self._tipo!r}, "
            f"monto_bs={self._monto_bs!r}, tasa_bcv={self._tasa_bcv!r}, "
            f"monto_usd={self._monto_usd!r}, fecha={self._fecha!r})"
        )


# Alias semántico para facilitar integración con otros módulos si lo requieren.
Transaccion = Movimiento
