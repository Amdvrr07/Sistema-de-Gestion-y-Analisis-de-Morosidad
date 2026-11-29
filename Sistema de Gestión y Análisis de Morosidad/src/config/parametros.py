"""Bloque 1: Configuración y Parámetros Globales de Sistema de Gestión y Análisis de Morosidad.

Centraliza la tasa de cambio BCV vigente, la fecha de última actualización,
el límite máximo de deuda en USD por cliente y el umbral de días sin abono
para la detección de morosidad en microcomercios.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.models.excepciones import ConfiguracionInvalidaError
from src.models.validadores import (
    calcular_equivalente_bs,
    calcular_equivalente_usd,
    validar_entero_positivo,
    validar_fecha,
    validar_monto_positivo,
    validar_tasa_bcv,
    validar_texto_comercio,
)


class ConfiguracionGlobal:
    """Gestor de parámetros globales del Sistema de Gestión y Análisis de Morosidad (Bloque 1).

    Mantiene encapsulados los parámetros financieros y de riesgo del comercio,
    garantizando que toda actualización pase por validaciones estrictas antes
    de ser utilizada por la cartera o el motor de riesgo.
    """

    def __init__(
        self,
        tasa_bcv: float,
        limite_credito_usd: float = 100.0,
        umbral_dias_sin_abono: int = 15,
        nombre_comercio: str = "Mi Microcomercio",
        fecha_actualizacion: datetime | str | None = None,
    ) -> None:
        """Inicializa la configuración global del comercio.

        Args:
            tasa_bcv: Tasa oficial BCV vigente (Bs por 1 USD). Debe ser > 0.
            limite_credito_usd: Tope máximo de deuda permitida por cliente en USD.
            umbral_dias_sin_abono: Días máximos sin recibir abonos antes de alertar.
            nombre_comercio: Nombre identificador del negocio.
            fecha_actualizacion: Fecha de vigencia de la tasa BCV (por defecto ahora).
        """
        self._nombre_comercio: str = validar_texto_comercio(nombre_comercio)
        self._tasa_bcv: float = validar_tasa_bcv(tasa_bcv)
        self._fecha_actualizacion: datetime = validar_fecha(fecha_actualizacion)
        self._limite_credito_usd: float = validar_monto_positivo(
            limite_credito_usd, nombre_campo="limite_credito_usd", decimales=2
        )
        self._umbral_dias_sin_abono: int = validar_entero_positivo(
            umbral_dias_sin_abono, nombre_campo="umbral_dias_sin_abono"
        )

    @property
    def nombre_comercio(self) -> str:
        return self._nombre_comercio

    @nombre_comercio.setter
    def nombre_comercio(self, nuevo_nombre: str) -> None:
        self._nombre_comercio = validar_texto_comercio(nuevo_nombre)

    @property
    def tasa_bcv(self) -> float:
        return self._tasa_bcv

    @tasa_bcv.setter
    def tasa_bcv(self, nueva_tasa: float) -> None:
        self.actualizar_tasa_bcv(nueva_tasa)

    @property
    def fecha_actualizacion(self) -> datetime:
        return self._fecha_actualizacion

    @property
    def limite_credito_usd(self) -> float:
        return self._limite_credito_usd

    @limite_credito_usd.setter
    def limite_credito_usd(self, nuevo_limite: float) -> None:
        self.actualizar_limite_credito(nuevo_limite)

    @property
    def umbral_dias_sin_abono(self) -> int:
        return self._umbral_dias_sin_abono

    @umbral_dias_sin_abono.setter
    def umbral_dias_sin_abono(self, nuevo_umbral: int) -> None:
        self.actualizar_umbral_dias(nuevo_umbral)

    def actualizar_tasa_bcv(
        self,
        nueva_tasa: float,
        fecha: datetime | str | None = None,
    ) -> None:
        """Actualiza la tasa BCV vigente y su marca temporal de actualización.

        Args:
            nueva_tasa: Nueva tasa oficial en Bs/USD (> 0).
            fecha: Fecha de actualización (por defecto ``datetime.now()``).
        """
        self._tasa_bcv = validar_tasa_bcv(nueva_tasa)
        self._fecha_actualizacion = validar_fecha(fecha)

    def actualizar_limite_credito(self, nuevo_limite_usd: float) -> None:
        """Actualiza el límite máximo de crédito por cliente en USD."""
        self._limite_credito_usd = validar_monto_positivo(
            nuevo_limite_usd, nombre_campo="limite_credito_usd", decimales=2
        )

    def actualizar_umbral_dias(self, nuevo_umbral: int) -> None:
        """Actualiza el umbral máximo de días sin abono."""
        self._umbral_dias_sin_abono = validar_entero_positivo(
            nuevo_umbral, nombre_campo="umbral_dias_sin_abono"
        )

    def convertir_bs_a_usd(self, monto_bs: float) -> float:
        """Convierte un monto positivo en Bs a USD usando la tasa BCV vigente."""
        return calcular_equivalente_usd(monto_bs, self._tasa_bcv)

    def convertir_usd_a_bs(self, monto_usd: float) -> float:
        """Convierte un monto o saldo en USD (>= 0) a Bs usando la tasa BCV vigente."""
        return calcular_equivalente_bs(monto_usd, self._tasa_bcv)

    def to_dict(self) -> dict[str, Any]:
        """Serializa la configuración global a diccionario compatible con JSON."""
        return {
            "nombre_comercio": self._nombre_comercio,
            "tasa_bcv": self._tasa_bcv,
            "fecha_actualizacion": self._fecha_actualizacion.isoformat(),
            "limite_credito_usd": self._limite_credito_usd,
            "umbral_dias_sin_abono": self._umbral_dias_sin_abono,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ConfiguracionGlobal:
        """Reconstruye una instancia de ``ConfiguracionGlobal`` desde un diccionario."""
        if not isinstance(data, dict):
            raise ConfiguracionInvalidaError(
                "Los datos de configuración deben proporcionarse como un diccionario."
            )
        try:
            tasa_bcv = data["tasa_bcv"]
        except KeyError as exc:
            raise ConfiguracionInvalidaError(
                f"Falta la clave obligatoria en configuración: {exc}"
            ) from exc

        return cls(
            tasa_bcv=tasa_bcv,
            limite_credito_usd=data.get("limite_credito_usd", 100.0),
            umbral_dias_sin_abono=data.get("umbral_dias_sin_abono", 15),
            nombre_comercio=data.get("nombre_comercio", "Mi Microcomercio"),
            fecha_actualizacion=data.get("fecha_actualizacion"),
        )

    def __str__(self) -> str:
        fecha_fmt = self._fecha_actualizacion.strftime("%Y-%m-%d %H:%M")
        return (
            f"ConfiguracionGlobal('{self._nombre_comercio}' | "
            f"Tasa BCV: {self._tasa_bcv:.2f} Bs/USD [{fecha_fmt}] | "
            f"Límite: ${self._limite_credito_usd:.2f} | "
            f"Umbral mora: {self._umbral_dias_sin_abono} días)"
        )

    def __repr__(self) -> str:
        return (
            f"ConfiguracionGlobal(tasa_bcv={self._tasa_bcv!r}, "
            f"limite_credito_usd={self._limite_credito_usd!r}, "
            f"umbral_dias_sin_abono={self._umbral_dias_sin_abono!r}, "
            f"nombre_comercio={self._nombre_comercio!r}, "
            f"fecha_actualizacion={self._fecha_actualizacion!r})"
        )
