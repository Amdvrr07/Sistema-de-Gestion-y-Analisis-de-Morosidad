"""Bloque 4: Operaciones de Negocio (Gestión de Cartera).

Este módulo implementa la capa de servicios y casos de uso operativos del
Sistema de Gestión y Análisis de Morosidad (FiaoSmart), actuando como puente
entre el modelo de dominio (Bloques 1 y 2) y las capas superiores (Motor de
Riesgo del Bloque 5, Analítica e Interfaz de Usuario del Bloque 6).

Responsabilidades principales del Bloque 4:
1. Registrar nuevos clientes en el sistema validando identidad y contacto.
2. Añadir consumos fiados (cargos) verificando límites de crédito en USD y
   congelando la triada cambiaria (monto en Bs, tasa BCV del día, equivalente USD).
3. Procesar abonos parciales o totales (incluyendo liquidación exacta de deuda).
4. Consultar el estado de cuenta detallado de cada cliente en USD y en Bs a la
   tasa BCV vigente, junto con su historial cronológico y cupo disponible.
5. Cerrar o archivar deudas liquidadas mediante borrado lógico (sin eliminar
   registros históricos para preservar la trazabilidad y reputación del cliente).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from src.models.cartera import Cartera
from src.models.cliente import (
    ESTADO_ACTIVO,
    ESTADO_ARCHIVADO,
    ESTADO_EN_ALERTA,
    ESTADO_SOLVENTE,
    Cliente,
)
from src.models.excepciones import OperacionNoPermitidaError
from src.models.movimiento import Movimiento
from src.models.validadores import (
    calcular_equivalente_bs,
    validar_fecha,
    validar_tasa_bcv,
)


class OperacionesNegocio:
    """Orquestador de las operaciones de negocio sobre la cartera de clientes.

    Encapsula una instancia de "Cartera" (Bloque 2) (que a su vez contiene la
    "ConfiguracionGlobal" (Bloque 1)) y proporciona métodos estructurados que
    retornan diccionarios de respuesta listos para ser consumidos por consola,
    Streamlit o pruebas automatizadas, manteniendo la lógica libre de ``print()``
    o ``input()``.
    """

    def __init__(self, cartera: Cartera) -> None:
        """Inicializa el servicio inyectando la cartera de clientes.

        Args:
            cartera: Instancia válida de "Cartera" (Bloque 2).

        Errores:
            TypeError: Si el objeto recibido no es una instancia de "Cartera".
        """
        if not isinstance(cartera, Cartera):
            raise TypeError("Se requiere una instancia válida de Cartera.")
        self._cartera: Cartera = cartera

    @property
    def cartera(self) -> Cartera:
        """Retorna la referencia a la "Cartera" gestionada."""
        return self._cartera

    # ------------------------------------------------------------------
    # 1. GESTIÓN DE CLIENTES

    def registrar_cliente(
        self,
        cedula: str,
        nombre: str,
        telefono: str,
    ) -> dict[str, Any]:
        """Registra un nuevo cliente en la cartera con estado inicial "Solvente".

        Args:
            cedula: Cédula (ej. "V-12345678").
            nombre: Nombre completo del cliente.
            telefono: Número telefónico (ej. "0414-1234567").

        Returns:
            Diccionario con los datos del cliente registrado y resumen inicial.

        Errores:
            CedulaDuplicadaError: Si la cédula ya existe en la cartera.
            FormatoInvalidoError: Si algún campo incumple las reglas de formato.
        """
        cliente = self._cartera.registrar_cliente(
            cedula=cedula,
            nombre=nombre,
            telefono=telefono,
            estado_inicial=ESTADO_SOLVENTE,
        )
        return {
            "mensaje": f"Cliente {cliente.nombre} ({cliente.cedula}) registrado exitosamente.",
            "cliente": self._resumir_cliente(cliente),
        }

    def actualizar_datos_cliente(
        self,
        cedula: str,
        nombre: str | None = None,
        telefono: str | None = None,
    ) -> dict[str, Any]:
        """Actualiza el nombre y/o teléfono de un cliente existente.

        Args:
            cedula: Cédula del cliente a modificar.
            nombre: Nuevo nombre (En caso de ser None por error o algo, se mantiene el actual).
            telefono: Nuevo teléfono (El mismo caso que el nombre, si es None se mantiene el actual).

        Returns:
            Diccionario con la confirmación y los datos actualizados del cliente.

        Errores:
            ClienteNoEncontradoError: Si la cédula no está registrada.
            FormatoInvalidoError: Si los nuevos datos tienen formato inválido.
        """
        cliente = self._cartera.actualizar_datos_cliente(
            cedula=cedula,
            nombre=nombre,
            telefono=telefono,
        )
        return {
            "mensaje": f"Datos actualizados para {cliente.nombre} ({cliente.cedula}).",
            "cliente": self._resumir_cliente(cliente),
        }

    def listar_clientes(
        self,
        incluir_archivados: bool = False,
        estado: str | None = None,
    ) -> list[dict[str, Any]]:
        """Obtiene el listado resumido de clientes filtrados por visibilidad o estado.

        Por defecto excluye clientes con borrado lógico ("Archivado") para
        mostrar únicamente la cartera operativa activa/solvente.

        Args:
            incluir_archivados: Si es "True", incluye cuentas archivadas.
            estado: Filtro opcional por estado exacto (``Activo``, ``En Alerta``,
                ``Solvente`` o ``Archivado``).

        Returns:
            Lista de diccionarios con el resumen financiero de cada cliente.
        """
        clientes = self._cartera.listar_clientes(
            incluir_archivados=incluir_archivados,
            estado=estado,
        )
        return [self._resumir_cliente(c) for c in clientes]

    # ------------------------------------------------------------------
    # 2. OPERACIONES DE CRÉDITO: CARGOS FIADOS Y ABONOS
    
    def registrar_cargo(
        self,
        cedula: str,
        monto_bs: float,
        descripcion: str = "",
        tasa_bcv: float | None = None,
        fecha: datetime | str | None = None,
        permitir_exceder_limite: bool = False,
    ) -> dict[str, Any]:
        """Añade un consumo fiado (cargo) a la cuenta de un cliente.

        Flujo operativo:
        - Localiza al cliente por cédula.
        - Aplica la tasa BCV vigente de "ConfiguracionGlobal" (o una tasa
          específica si se indica manualmente).
        - Congela la triada "(monto_bs, tasa_bcv, monto_usd)" en el movimiento.
        - Verifica que el saldo resultante no exceda "limite_credito_usd"
          (salvo que ``permitir_exceder_limite=True`` tras confirmación).
        - Si el cliente estaba "Solvente", transiciona automáticamente a "Activo"
          e inicia el contador de fecha de deuda.

        Args:
            cedula: Cédula del cliente.
            monto_bs: Monto de la compra fiada en bolívares (> 0).
            descripcion: Detalle de los productos fiados.
            tasa_bcv: Tasa BCV (si es "None", usa la tasa global vigente).
            fecha: Fecha de la operación (por defecto fecha/hora actual).
            permitir_exceder_limite: Si es ``True``, autoriza el cargo aunque
                supere ``limite_credito_usd``.

        Returns:
            Diccionario con el detalle del movimiento creado, ``limite_excedido``
            y el nuevo saldo del cliente.

        Errores:
            ClienteNoEncontradoError: Si el cliente no existe.
            LimiteCreditoExcedidoError: Si supera el tope de crédito en USD y
                ``permitir_exceder_limite`` es ``False``.
            OperacionNoPermitidaError: Si el cliente está "Archivado".
            MontoInvalidoError / TasaBCVInvalidaError: Si monto o tasa son <= 0.
        """
        movimiento = self._cartera.registrar_cargo(
            cedula=cedula,
            monto_bs=monto_bs,
            descripcion=descripcion,
            tasa_bcv=tasa_bcv,
            fecha=fecha,
            permitir_exceder_limite=permitir_exceder_limite,
        )
        cliente = self._cartera.obtener_cliente(cedula)
        return {
            "mensaje": (
                f"Cargo registrado por Bs {movimiento.monto_bs:,.2f} "
                f"(${movimiento.monto_usd:.2f} USD) para {cliente.nombre}."
            ),
            "movimiento": movimiento.to_dict(),
            "cliente": self._resumir_cliente(cliente),
            "limite_excedido": cliente.saldo_usd
            > self._cartera.configuracion.limite_credito_usd,
        }

    def registrar_abono(
        self,
        cedula: str,
        monto_bs: float,
        descripcion: str = "",
        tasa_bcv: float | None = None,
        fecha: datetime | str | None = None,
    ) -> dict[str, Any]:
        """Procesa un abono parcial o total sobre la deuda pendiente de un cliente.

        Flujo operativo:
        - Convierte el abono en Bs a su equivalente congelado en USD usando la
          tasa BCV del día del pago, evitando distorsión contable por inflación.
        - Valida que el cliente tenga deuda activa y que el abono no exceda su
          saldo pendiente en USD.
        - Si el abono reduce el saldo pendiente a "$0.00 USD", la cuenta pasa
          automáticamente a estado "Solvente" conservando todo su historial.

        Args:
            cedula: Cédula del cliente.
            monto_bs: Monto abonado en bolívares (> 0).
            descripcion: Referencia o nota del pago (ej. "Pago Móvil #1234").
            tasa_bcv: Tasa BCV (si es "None", usa la tasa global vigente).
            fecha: Fecha del abono (por defecto fecha/hora actual).

        Returns:
            Diccionario con el comprobante del abono, indicador de liquidación
            total ("deuda_liquidada") y el estado actualizado del cliente.

        Errores:
            ClienteNoEncontradoError: Si el cliente no existe.
            OperacionNoPermitidaError: Si el cliente está solvente, archivado o
                el monto supera la deuda pendiente.
            MontoInvalidoError / TasaBCVInvalidaError: Si monto o tasa son <= 0.
        """
        movimiento = self._cartera.registrar_abono(
            cedula=cedula,
            monto_bs=monto_bs,
            descripcion=descripcion,
            tasa_bcv=tasa_bcv,
            fecha=fecha,
        )
        cliente = self._cartera.obtener_cliente(cedula)
        deuda_liquidada = cliente.esta_solvente

        if deuda_liquidada:
            mensaje = (
                f"Abono de Bs {movimiento.monto_bs:,.2f} (${movimiento.monto_usd:.2f} USD) "
                f"registrado. ¡Deuda liquidada! {cliente.nombre} ahora está Solvente."
            )
        else:
            mensaje = (
                f"Abono parcial de Bs {movimiento.monto_bs:,.2f} (${movimiento.monto_usd:.2f} USD) "
                f"registrado. Saldo restante: ${cliente.saldo_usd:.2f} USD."
            )

        return {
            "mensaje": mensaje,
            "deuda_liquidada": deuda_liquidada,
            "movimiento": movimiento.to_dict(),
            "cliente": self._resumir_cliente(cliente),
        }

    def liquidar_deuda_total(
        self,
        cedula: str,
        descripcion: str = "Liquidación total de deuda",
        tasa_bcv: float | None = None,
        fecha: datetime | str | None = None,
    ) -> dict[str, Any]:
        """Calcula el monto exacto en Bs de la deuda vigente y la liquida por completo.

        Este caso de uso evita errores de redondeo manual cuando el cliente desea
        pagar la totalidad de su cuenta en bolívares a la tasa BCV del día.

        Args:
            cedula: Cédula del cliente a liquidar.
            descripcion: Nota descriptiva del cierre de deuda.
            tasa_bcv: Tasa BCV (si es "None", usa la tasa global vigente).
            fecha: Fecha de liquidación.

        Returns:
            Diccionario con el movimiento de cierre y la ficha del cliente ya "Solvente".

        Errores:
            ClienteNoEncontradoError: Si el cliente no existe.
            OperacionNoPermitidaError: Si el cliente ya está solvente o archivado.
        """
        cliente = self._cartera.obtener_cliente(cedula)
        if cliente.estado == ESTADO_ARCHIVADO:
            raise OperacionNoPermitidaError(
                f"El cliente {cliente.cedula} está Archivado; reactívelo antes de operar."
            )
        if cliente.esta_solvente:
            raise OperacionNoPermitidaError(
                f"El cliente {cliente.cedula} ya está solvente, no tiene deuda por liquidar."
            )

        tasa_aplicada = (
            self._cartera.configuracion.tasa_bcv
            if tasa_bcv is None
            else validar_tasa_bcv(tasa_bcv)
        )
        monto_bs_exacto = calcular_equivalente_bs(cliente.saldo_usd, tasa_aplicada)

        return self.registrar_abono(
            cedula=cliente.cedula,
            monto_bs=monto_bs_exacto,
            descripcion=descripcion,
            tasa_bcv=tasa_aplicada,
            fecha=fecha,
        )

    # ------------------------------------------------------------------
    # 3. CONSULTA DE ESTADO DE CUENTA DETALLADO

    def consultar_estado_cuenta(
        self,
        cedula: str,
        fecha_referencia: datetime | str | None = None,
    ) -> dict[str, Any]:
        """Genera el estado de cuenta completo de un cliente en USD y Bs.

        Incluye tanto los saldos actuales (anclados en USD y recalculados a Bs
        a la tasa BCV vigente) como los acumulados históricos, el cupo de
        crédito disponible, los días sin abono y todo el historial cronológico
        de movimientos con su tasa histórica congelada.

        Args:
            cedula: Cédula del cliente a consultar.
            fecha_referencia: Fecha de corte para calcular "dias_sin_abono"
                (por defecto fecha/hora actual).

        Returns:
            Diccionario estructurado con la ficha financiera y el historial.

        Raises:
            ClienteNoEncontradoError: Si la cédula no está registrada.
            FormatoInvalidoError: Si la cédula o la fecha tienen formato inválido.
        """
        cliente = self._cartera.obtener_cliente(cedula)
        config = self._cartera.configuracion
        ref = validar_fecha(fecha_referencia)

        saldo_usd = cliente.saldo_usd
        saldo_bs_vigente = cliente.calcular_saldo_bs(config.tasa_bcv)
        limite_usd = config.limite_credito_usd

        # Cálculo exacto con Decimal del crédito disponible y porcentaje de uso
        disponible_dec = (
            Decimal(str(limite_usd)) - Decimal(str(saldo_usd))
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        credito_disponible_usd = max(0.0, float(disponible_dec))
        credito_disponible_bs = config.convertir_usd_a_bs(credito_disponible_usd)

        porcentaje_uso = round((saldo_usd / limite_usd) * 100, 2) if limite_usd > 0 else 0.0
        dias_sin_abono = cliente.dias_sin_abono(fecha_referencia=ref)

        return {
            "comercio": config.nombre_comercio,
            "fecha_consulta": ref.isoformat(),
            "tasa_bcv_vigente": config.tasa_bcv,
            "cliente": {
                "cedula": cliente.cedula,
                "nombre": cliente.nombre,
                "telefono": cliente.telefono,
                "estado": cliente.estado,
                "fecha_registro": cliente.fecha_registro.isoformat(),
                "fecha_inicio_deuda": (
                    cliente.fecha_inicio_deuda.isoformat()
                    if cliente.fecha_inicio_deuda is not None
                    else None
                ),
            },
            "resumen_financiero": {
                "saldo_pendiente_usd": saldo_usd,
                "saldo_pendiente_bs": saldo_bs_vigente,
                "total_cargos_historicos_usd": cliente.total_cargos_usd,
                "total_abonos_historicos_usd": cliente.total_abonos_usd,
                "limite_credito_usd": limite_usd,
                "credito_disponible_usd": credito_disponible_usd,
                "credito_disponible_bs": credito_disponible_bs,
                "porcentaje_cupo_utilizado": porcentaje_uso,
                "dias_sin_abono": dias_sin_abono,
                "umbral_dias_mora": config.umbral_dias_sin_abono,
                "en_mora_por_tiempo": dias_sin_abono > config.umbral_dias_sin_abono,
                "cantidad_movimientos": len(cliente),
            },
            "historial_movimientos": [mov.to_dict() for mov in cliente.movimientos],
        }

    # ------------------------------------------------------------------
    # 4. CIERRE / ARCHIVADO LÓGICO Y REACTIVACIÓN (SIN BORRAR HISTORIAL)

    def cerrar_o_archivar_cuenta(
        self,
        cedula: str,
        permitir_con_deuda: bool = False,
    ) -> dict[str, Any]:
        """Aplica borrado lógico ("Archivado") a un cliente preservando su historial.

        Por regla de integridad contable, por defecto solo permite archivar
        cuentas ya liquidadas ("saldo_usd == 0.0"), evitando ocultar deudas
        pendientes por error. Si se requiere archivar una cuenta incobrable o
        inactiva con saldo pendiente, debe indicarse "permitir_con_deuda=True".

        Args:
            cedula: Cédula del cliente a archivar.
            permitir_con_deuda: Si es "False" (por defecto), bloquea el archivado
                mientras exista saldo pendiente en USD.

        Returns:
            Diccionario con la confirmación del archivado y la cantidad de
            movimientos históricos conservados.

        Errores:
            ClienteNoEncontradoError: Si la cédula no existe.
            OperacionNoPermitidaError: Si tiene deuda activa y "permitir_con_deuda=False".
        """
        cliente = self._cartera.obtener_cliente(cedula)

        if not permitir_con_deuda and not cliente.esta_solvente:
            raise OperacionNoPermitidaError(
                f"No se puede archivar a {cliente.nombre} ({cliente.cedula}) porque "
                f"mantiene un saldo pendiente de ${cliente.saldo_usd:.2f} USD. "
                "Liquide la deuda primero o autorice el archivado con deuda."
            )

        self._cartera.archivar_cliente(cliente.cedula)
        return {
            "mensaje": (
                f"Cuenta de {cliente.nombre} ({cliente.cedula}) archivada mediante "
                f"borrado lógico. Se conservan {len(cliente)} movimientos históricos."
            ),
            "cliente": self._resumir_cliente(cliente),
        }

    def reactivar_cuenta(self, cedula: str) -> dict[str, Any]:
        """Reactiva una cuenta previamente archivada para volver a operar con ella.

        Al reactivar, el modelo asigna automáticamente "Solvente" (si saldo == 0)
        o "Activo" (si tenía saldo pendiente), manteniendo intacto el historial.

        Args:
            cedula: Cédula del cliente archivado.

        Returns:
            Diccionario con el estado restaurado del cliente.
        """
        cliente = self._cartera.reactivar_cliente(cedula)
        return {
            "mensaje": (
                f"Cuenta de {cliente.nombre} ({cliente.cedula}) reactivada "
                f"con estado '{cliente.estado}'."
            ),
            "cliente": self._resumir_cliente(cliente),
        }

    # ------------------------------------------------------------------
    # MÉTODOS AUXILIARES INTERNOS
    # ------------------------------------------------------------------

    def _resumir_cliente(self, cliente: Cliente) -> dict[str, Any]:
        """Construye una vista resumida y consistente de un cliente."""
        tasa_vigente = self._cartera.configuracion.tasa_bcv
        return {
            "cedula": cliente.cedula,
            "nombre": cliente.nombre,
            "telefono": cliente.telefono,
            "estado": cliente.estado,
            "saldo_usd": cliente.saldo_usd,
            "saldo_bs": cliente.calcular_saldo_bs(tasa_vigente),
            "esta_solvente": cliente.esta_solvente,
            "cantidad_movimientos": len(cliente),
        }
