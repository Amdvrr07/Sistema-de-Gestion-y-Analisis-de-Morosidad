"""Bloque 6: Interfaz de usuario interactiva por consola (CLI).

Orquesta de forma desacoplada:
- Bloque 1 y 2 (`ConfiguracionGlobal`, `Cartera`)
- Bloque 3 (`write_load`, `bcv`)
- Bloque 4 (`OperacionesNegocio`)
- Bloque 6A (`src.analytics`: DataFrames enriquecidos, KPIs y gráficos)

Mantiene entrada/salida inyectable (`input_fn`, `output_fn`) para facilitar
pruebas unitarias automatizadas sin bloquear por teclado.
"""

from __future__ import annotations

from datetime import datetime
import os
from typing import Any, Callable

import matplotlib
import matplotlib.pyplot as plt

from src.analytics import (
    calcular_indicadores_cartera,
    construir_dataframe_clientes,
    construir_dataframe_movimientos,
    generar_paquete_reportes,
    resumen_evolucion_temporal,
    resumen_top_morosos,
)
from src.bcv import obtener_tasa_bcv
from src.models.cartera import Cartera
from src.models.excepciones import FiaoSmartError, LimiteCreditoExcedidoError
from src.services.motor_riesgo import (
    SEMAFORO_AMARILLO,
    SEMAFORO_ROJO,
    SEMAFORO_VERDE,
    MotorRiesgo,
)
from src.services.operaciones_negocio import OperacionesNegocio
from src.write_load import escribir_datos

ANCHO_LINEA = 78


class InterfazConsola:
    """Menú interactivo de consola con panel de alertas tempranas y reportes."""

    def __init__(
        self,
        cartera: Cartera,
        guardar_callback: Callable[[Cartera], bool] | None = escribir_datos,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
        carpeta_reportes: str | None = None,
        abrir_reportes: bool | None = None,
    ) -> None:
        if not isinstance(cartera, Cartera):
            raise TypeError("Se requiere una instancia válida de Cartera.")
        self._cartera: Cartera = cartera
        self._operaciones: OperacionesNegocio = OperacionesNegocio(cartera)
        self._motor_riesgo: MotorRiesgo = MotorRiesgo(self._operaciones)
        self._guardar_callback = guardar_callback
        self._input = input_fn
        self._output = output_fn
        self._carpeta_reportes = carpeta_reportes
        self._abrir_reportes: bool = (
            (input_fn is input) if abrir_reportes is None else abrir_reportes
        )

    # ------------------------------------------------------------------
    # UTILIDADES DE ENTRADA / SALIDA Y PERSISTENCIA
    # ------------------------------------------------------------------

    def _linea(self, caracter: str = "-") -> None:
        self._output(caracter * ANCHO_LINEA)

    def _titulo(self, texto: str) -> None:
        self._output("")
        self._linea("=")
        self._output(f"  {texto}")
        self._linea("=")

    def _pedir_texto(self, mensaje: str, permitir_vacio: bool = False) -> str:
        while True:
            valor = self._input(mensaje).strip()
            if valor or permitir_vacio:
                return valor
            self._output("[AVISO] Este campo no puede quedar vacío.")

    def _pedir_float_positivo(self, mensaje: str) -> float:
        while True:
            crudo = self._input(mensaje).strip().replace(",", ".")
            try:
                numero = float(crudo)
                if numero <= 0:
                    raise ValueError
                return numero
            except ValueError:
                self._output("[AVISO] Ingresa un número positivo válido (ej. 25.50).")

    def _pedir_entero_positivo(self, mensaje: str) -> int:
        while True:
            crudo = self._input(mensaje).strip()
            try:
                numero = int(crudo)
                if numero <= 0:
                    raise ValueError
                return numero
            except ValueError:
                self._output("[AVISO] Ingresa un número entero positivo válido.")

    def _persistir_cambios(self) -> None:
        if self._guardar_callback is None:
            return
        ok = self._guardar_callback(self._cartera)
        if ok:
            self._output("[OK] Cambios guardados en archivo local.")
        else:
            self._output("[AVISO] No se pudieron guardar los cambios en disco.")

    def _resolver_cedula_cliente(
        self,
        mensaje: str = "Cedula, nombre o telefono del cliente: ",
        incluir_archivados: bool = False,
    ) -> str:
        """Permite ubicar un cliente por cédula exacta O(1) o por búsqueda parcial."""
        entrada = self._pedir_texto(mensaje)
        if self._cartera.existe_cliente(entrada):
            return entrada

        coincidencias = self._motor_riesgo.buscar_clientes(
            entrada, incluir_archivados=incluir_archivados
        )
        if not coincidencias:
            return entrada
        if len(coincidencias) == 1:
            cliente = coincidencias[0]
            self._output(f"  [INFO] Cliente seleccionado: {cliente.nombre} ({cliente.cedula})")
            return cliente.cedula

        self._output(f"  Se encontraron {len(coincidencias)} coincidencias:")
        for idx, cliente in enumerate(coincidencias, start=1):
            self._output(
                f"   [{idx}] {cliente.nombre} ({cliente.cedula}) | "
                f"Estado: {cliente.estado} | Saldo: ${cliente.saldo_usd:,.2f} USD"
            )
        while True:
            sel = self._input(f"Elige un cliente [1-{len(coincidencias)}]: ").strip()
            try:
                pos = int(sel)
                if 1 <= pos <= len(coincidencias):
                    return coincidencias[pos - 1].cedula
            except ValueError:
                pass
            self._output(f"[AVISO] Selecciona un numero entre 1 y {len(coincidencias)}.")

    # ------------------------------------------------------------------
    # PANEL INICIAL DE ALERTAS Y MENÚ PRINCIPAL
    # ------------------------------------------------------------------

    def mostrar_panel_inicio(self) -> None:
        """Muestra el resumen ejecutivo y las alertas de MotorRiesgo al arrancar."""
        config = self._cartera.configuracion
        # Sincroniza 'En Alerta' solo en memoria; el JSON se guarda al operar.
        panel = self._motor_riesgo.resumen_panel_alertas()
        df_cli = construir_dataframe_clientes(
            self._cartera, motor_riesgo=self._motor_riesgo
        )
        df_mov = construir_dataframe_movimientos(self._cartera)
        kpis = calcular_indicadores_cartera(self._cartera, df_cli, df_mov)

        self._titulo(
            f"SISTEMA DE GESTION Y ANALISIS DE MOROSIDAD - {config.nombre_comercio.upper()}"
        )
        self._output(
            f"  Tasa BCV vigente: Bs {config.tasa_bcv:,.2f}/USD  |  "
            f"Limite credito: ${config.limite_credito_usd:,.2f} USD  |  "
            f"Umbral mora: {config.umbral_dias_sin_abono} dias"
        )
        self._linea("-")
        self._output(
            f"  Clientes: {kpis['total_clientes']} "
            f"(Con deuda: {panel['total_con_deuda']} | "
            f"Rojo: {panel['en_rojo']} | Amarillo: {panel['en_amarillo']} | Verde: {panel['en_verde']})"
        )
        self._output(
            f"  Deuda total activa: ${kpis['deuda_total_usd']:,.2f} USD  "
            f"(Bs {kpis['deuda_total_bs']:,.2f})"
        )
        self._output(
            f"  En riesgo (Rojo+Amarillo): ${panel['deuda_en_riesgo_usd']:,.2f} USD  |  "
            f"Tasa recuperacion: {kpis['tasa_recuperacion_pct']:.1f}%  |  "
            f"Protegido BCV: +Bs {kpis['impacto_cambiario']['capital_protegido_bs']:,.2f}"
        )

        alertas = panel["alertas"]
        if alertas:
            self._linea("-")
            self._output(
                f"  [ALERTAS ACTIVAS: {len(alertas)} cliente(s) en riesgo Rojo/Amarillo]"
            )
            for ev in alertas[:5]:
                motivos_txt = " | ".join(ev["motivos"]) if ev["motivos"] else "RIESGO ALTO"
                self._output(
                    f"   * [{ev['semaforo'].upper()}] {ev['nombre']} ({ev['cedula']}) -> "
                    f"${ev['saldo_usd']:,.2f} USD (Bs {ev['saldo_bs']:,.2f}) "
                    f"[{motivos_txt}]"
                )
            if len(alertas) > 5:
                self._output(
                    f"   ... y {len(alertas) - 5} cliente(s) mas (ver opcion 7: Ranking y alertas)."
                )
        else:
            self._linea("-")
            self._output("  [OK] No hay clientes en alerta (Rojo/Amarillo) actualmente.")

    def _mostrar_menu_principal(self) -> None:
        self._output("")
        self._linea("-")
        self._output("  MENU PRINCIPAL")
        self._linea("-")
        self._output("   1. Registrar nuevo cliente")
        self._output("   2. Registrar cargo (venta fiada)")
        self._output("   3. Registrar abono / liquidar deuda")
        self._output("   4. Consultar estado de cuenta y recordatorio WhatsApp")
        self._output("   5. Listar clientes")
        self._output("   6. Archivar o reactivar cliente (borrado logico)")
        self._output("   7. Ranking de morosidad y alertas")
        self._output("   8. Panel de indicadores financieros (KPIs)")
        self._output("   9. Generar y exportar graficos, CSV y Excel (reports/)")
        self._output("  10. Configuracion global y tasa BCV")
        self._output("  11. Actualizar datos de cliente (nombre / telefono)")
        self._output("   0. Salir")
        self._linea("-")

    def ejecutar(self) -> None:
        """Inicia el bucle interactivo principal hasta que el usuario seleccione Salir."""
        self.mostrar_panel_inicio()

        acciones: dict[str, Callable[[], None]] = {
            "1": self.opcion_registrar_cliente,
            "2": self.opcion_registrar_cargo,
            "3": self.opcion_registrar_abono,
            "4": self.opcion_consultar_estado_cuenta,
            "5": self.opcion_listar_clientes,
            "6": self.opcion_archivar_o_reactivar,
            "7": self.opcion_ranking_y_alertas,
            "8": self.opcion_panel_kpis,
            "9": self.opcion_exportar_reportes,
            "10": self.opcion_configuracion_y_bcv,
            "11": self.opcion_actualizar_cliente,
        }

        while True:
            self._mostrar_menu_principal()
            try:
                opcion = self._input("Selecciona una opcion [0-11]: ").strip()
            except (KeyboardInterrupt, EOFError):
                self._output("\n[INFO] Cerrando el sistema...")
                break

            if opcion == "0":
                self._output("[INFO] Hasta pronto. Datos al dia.")
                break

            accion = acciones.get(opcion)
            if accion is None:
                self._output("[AVISO] Opcion no valida. Elige un numero entre 0 y 11.")
                continue

            try:
                accion()
            except FiaoSmartError as exc:
                self._output(f"[ERROR DE NEGOCIO] {exc}")
            except (KeyboardInterrupt, EOFError):
                self._output("\n[INFO] Operacion cancelada por el usuario.")
                break
            except Exception as exc:
                self._output(f"[ERROR INESPERADO] {exc}")

    # ------------------------------------------------------------------
    # OPCIONES DE OPERACIONES DE CARTERA (BLOQUE 4)
    # ------------------------------------------------------------------

    def opcion_registrar_cliente(self) -> None:
        self._titulo("1. REGISTRAR NUEVO CLIENTE")
        cedula = self._pedir_texto("Cedula (ej. V-12345678): ")
        nombre = self._pedir_texto("Nombre completo: ")
        telefono = self._pedir_texto("Telefono (ej. 0414-1234567): ")

        res = self._operaciones.registrar_cliente(cedula, nombre, telefono)
        self._output(f"[OK] {res['mensaje']}")
        self._persistir_cambios()

    def opcion_actualizar_cliente(self) -> None:
        self._titulo("11. ACTUALIZAR DATOS DE CLIENTE")
        cedula = self._resolver_cedula_cliente(
            "Cedula, nombre o telefono del cliente a editar: ",
            incluir_archivados=True,
        )
        cliente = self._cartera.obtener_cliente(cedula)
        self._output(
            f"  Actual -> {cliente.nombre} ({cliente.cedula}) | "
            f"Tel: {cliente.telefono} | Estado: {cliente.estado}"
        )
        nuevo_nombre = self._pedir_texto(
            "Nuevo nombre (Enter para conservar actual): ",
            permitir_vacio=True,
        )
        nuevo_telefono = self._pedir_texto(
            "Nuevo telefono (Enter para conservar actual): ",
            permitir_vacio=True,
        )
        if not nuevo_nombre and not nuevo_telefono:
            self._output("[INFO] No se realizaron cambios en los datos del cliente.")
            return

        res = self._operaciones.actualizar_datos_cliente(
            cedula=cedula,
            nombre=nuevo_nombre or None,
            telefono=nuevo_telefono or None,
        )
        self._output(f"[OK] {res['mensaje']}")
        self._persistir_cambios()

    def opcion_registrar_cargo(self) -> None:
        self._titulo("2. REGISTRAR CARGO (VENTA FIADA)")
        cedula = self._resolver_cedula_cliente("Cedula, nombre o telefono del cliente: ")
        moneda = self._input("Ingresar monto en [1] Bolivares (Bs) o [2] Dolares (USD) [1]: ").strip() or "1"

        tasa = self._cartera.configuracion.tasa_bcv
        if moneda == "2":
            monto_usd = self._pedir_float_positivo("Monto de la venta en USD: ")
            monto_bs = self._cartera.configuracion.convertir_usd_a_bs(monto_usd)
            self._output(f"  -> Equivalente a tasa BCV ({tasa:,.2f}): Bs {monto_bs:,.2f}")
        else:
            monto_bs = self._pedir_float_positivo("Monto de la venta en Bs: ")

        descripcion = self._pedir_texto("Descripcion (opcional, Enter para omitir): ", permitir_vacio=True)

        try:
            res = self._operaciones.registrar_cargo(
                cedula=cedula,
                monto_bs=monto_bs,
                descripcion=descripcion,
            )
        except LimiteCreditoExcedidoError as exc:
            self._output(f"[ALERTA DE CREDITO] {exc}")
            confirmar = (
                self._input("Deseas autorizar este cargo por encima del limite? [s/N]: ")
                .strip()
                .lower()
            )
            if confirmar not in ("s", "si", "sí"):
                self._output("[INFO] Cargo cancelado. No se registro ningun movimiento.")
                return
            res = self._operaciones.registrar_cargo(
                cedula=cedula,
                monto_bs=monto_bs,
                descripcion=descripcion,
                permitir_exceder_limite=True,
            )

        self._motor_riesgo.sincronizar_estados()
        self._output(f"[OK] {res['mensaje']}")
        if res.get("limite_excedido"):
            self._output("[AVISO] Cargo autorizado por encima del limite global de credito.")
        cli = self._cartera.obtener_cliente(cedula)
        self._output(
            f"     Saldo actualizado: ${cli.saldo_usd:,.2f} USD "
            f"(Bs {cli.calcular_saldo_bs(tasa):,.2f}) | Estado: {cli.estado}"
        )
        self._persistir_cambios()

    def opcion_registrar_abono(self) -> None:
        self._titulo("3. REGISTRAR ABONO / LIQUIDAR DEUDA")
        cedula = self._resolver_cedula_cliente("Cedula, nombre o telefono del cliente: ")
        estado_previo = self._operaciones.consultar_estado_cuenta(cedula)
        fin = estado_previo["resumen_financiero"]
        self._output(
            f"  Cliente: {estado_previo['cliente']['nombre']} | "
            f"Saldo actual: ${fin['saldo_pendiente_usd']:,.2f} USD "
            f"(Bs {fin['saldo_pendiente_bs']:,.2f})"
        )

        if fin["saldo_pendiente_usd"] <= 0:
            self._output("[INFO] Este cliente esta solvente y no tiene deuda pendiente.")
            return

        modo = self._input("Tipo de pago: [1] Abono parcial | [2] Liquidar deuda total [1]: ").strip() or "1"
        descripcion = self._pedir_texto(
            "Referencia/descripcion del pago (ej. Pago Movil #1234): ",
            permitir_vacio=True,
        )

        if modo == "2":
            res = self._operaciones.liquidar_deuda_total(
                cedula=cedula,
                descripcion=descripcion or "Liquidacion total de deuda",
            )
        else:
            moneda = self._input("Monto en [1] Bolivares (Bs) o [2] Dolares (USD) [1]: ").strip() or "1"
            if moneda == "2":
                monto_usd = self._pedir_float_positivo("Monto del abono en USD: ")
                monto_bs = self._cartera.configuracion.convertir_usd_a_bs(monto_usd)
            else:
                monto_bs = self._pedir_float_positivo("Monto del abono en Bs: ")
            res = self._operaciones.registrar_abono(
                cedula=cedula,
                monto_bs=monto_bs,
                descripcion=descripcion,
            )

        self._motor_riesgo.sincronizar_estados()
        self._output(f"[OK] {res['mensaje']}")
        self._persistir_cambios()

    def opcion_consultar_estado_cuenta(self) -> None:
        self._titulo("4. ESTADO DE CUENTA DETALLADO")
        cedula = self._resolver_cedula_cliente(
            "Cedula, nombre o telefono del cliente: ", incluir_archivados=True
        )
        detalle = self._motor_riesgo.consultar_estado_con_riesgo(cedula)
        cli = detalle["cliente"]
        fin = detalle["resumen_financiero"]
        ev = detalle["evaluacion_riesgo"]

        self._linea("-")
        self._output(f"  Cliente : {cli['nombre']} ({cli['cedula']})")
        self._output(
            f"  Telefono: {cli['telefono']}  |  Estado: {cli['estado']}  |  "
            f"Semaforo: {ev['semaforo']} (Indice: {ev['indice_riesgo']:.1f}/100)"
        )
        self._output(
            f"  Saldo   : ${fin['saldo_pendiente_usd']:,.2f} USD  "
            f"(Bs {fin['saldo_pendiente_bs']:,.2f} @ {detalle['tasa_bcv_vigente']:,.2f} Bs/USD)"
        )
        self._output(
            f"  Cupo    : {fin['porcentaje_cupo_utilizado']:.1f}% usado  |  "
            f"Disponible: ${fin['credito_disponible_usd']:,.2f} USD"
        )
        self._output(
            f"  Mora    : {fin['dias_sin_abono']} dias sin abono "
            f"(Antiguedad deuda: {ev['dias_deuda']} d | Umbral: {fin['umbral_dias_mora']} d)"
        )
        if ev["motivos"]:
            self._output(f"  Alertas : {' | '.join(ev['motivos'])}")
        self._output(
            f"  Historico: Cargos ${fin['total_cargos_historicos_usd']:,.2f} USD  |  "
            f"Abonos ${fin['total_abonos_historicos_usd']:,.2f} USD"
        )
        self._linea("-")
        self._output(f"  MOVIMIENTOS ({fin['cantidad_movimientos']}):")
        if not detalle["historial_movimientos"]:
            self._output("   (Sin movimientos registrados)")
        else:
            for mov in detalle["historial_movimientos"]:
                signo = "+" if mov["tipo"] == "cargo" else "-"
                fecha_corta = str(mov["fecha"])[:16].replace("T", " ")
                desc = f" | {mov['descripcion']}" if mov["descripcion"] else ""
                self._output(
                    f"   [{fecha_corta}] {mov['tipo'].upper():5s} "
                    f"{signo}${mov['monto_usd']:,.2f} USD "
                    f"(Bs {mov['monto_bs']:,.2f} @ {mov['tasa_bcv']:,.2f}){desc}"
                )

        if fin["saldo_pendiente_usd"] > 0 and cli["estado"] != "Archivado":
            generar_msg = self._input("\nGenerar recordatorio de pago para WhatsApp? [s/N]: ").strip().lower()
            if generar_msg == "s":
                wa = self._motor_riesgo.generar_recordatorio_whatsapp(cli["cedula"])
                self._linea("-")
                self._output("  MENSAJE LISTO PARA COPIAR A WHATSAPP:")
                self._output(wa["mensaje"])
                self._output(f"  ENLACE DIRECTO: {wa['enlace_whatsapp']}")
                self._linea("-")

    def opcion_listar_clientes(self) -> None:
        self._titulo("5. LISTADO DE CLIENTES")
        self._output("  Filtro: [1] Operativos (sin archivados) | [2] Solo con deuda | [3] Solo Solventes | [4] Todos")
        filtro = self._input("Elige filtro [1]: ").strip() or "1"

        if filtro == "3":
            clientes = self._operaciones.listar_clientes(incluir_archivados=False, estado="Solvente")
        elif filtro == "4":
            clientes = self._operaciones.listar_clientes(incluir_archivados=True)
        else:
            clientes = self._operaciones.listar_clientes(incluir_archivados=False)
            if filtro == "2":
                clientes = [c for c in clientes if c["saldo_usd"] > 0]

        if not clientes:
            self._output("  (No hay clientes que coincidan con el filtro seleccionado)")
            return

        self._output(f"  Total mostrados: {len(clientes)}")
        self._linea("-")
        self._output(f"  {'CEDULA':12s} {'NOMBRE':26s} {'ESTADO':10s} {'SALDO USD':>11s} {'SALDO BS':>13s}")
        self._linea("-")
        for c in clientes:
            nombre_corto = c["nombre"][:25]
            self._output(
                f"  {c['cedula']:12s} {nombre_corto:26s} {c['estado']:10s} "
                f"${c['saldo_usd']:>10,.2f} {c['saldo_bs']:>13,.2f}"
            )

    def opcion_archivar_o_reactivar(self) -> None:
        self._titulo("6. ARCHIVAR O REACTIVAR CLIENTE (BORRADO LOGICO)")
        accion = self._input("[1] Archivar cliente | [2] Reactivar cliente archivado: ").strip()
        cedula = self._resolver_cedula_cliente(
            "Cedula, nombre o telefono del cliente: ",
            incluir_archivados=(accion == "2"),
        )

        if accion == "1":
            res = self._operaciones.cerrar_o_archivar_cuenta(cedula, permitir_con_deuda=False)
            self._output(f"[OK] {res['mensaje']}")
            self._persistir_cambios()
        elif accion == "2":
            res = self._operaciones.reactivar_cuenta(cedula)
            self._motor_riesgo.sincronizar_estados()
            self._output(f"[OK] {res['mensaje']}")
            self._persistir_cambios()
        else:
            self._output("[AVISO] Accion no reconocida.")

    # ------------------------------------------------------------------
    # OPCIONES DE RIESGO, ANALÍTICA Y GRÁFICOS (BLOQUES 5 Y 6)
    # ------------------------------------------------------------------

    def opcion_ranking_y_alertas(self) -> None:
        self._titulo("7. RANKING DE MOROSIDAD Y SEMAFORO DE RIESGO (BLOQUE 5)")
        self._output(
            "  Ordenar por: [1] Mayor deuda USD/Bs | [2] Mas dias sin abono | "
            "[3] Mayor indice de riesgo | [4] Mayor antiguedad total"
        )
        sel = self._input("Criterio [1]: ").strip() or "1"
        mapa_criterio = {
            "1": "monto",
            "2": "dias_sin_abono",
            "3": "riesgo",
            "4": "antiguedad",
        }
        criterio = mapa_criterio.get(sel, "monto")

        self._output("  Filtrar semaforo: [1] Todos | [2] Rojo | [3] Amarillo | [4] Verde")
        filtro_sem = self._input("Filtro [1]: ").strip() or "1"
        mapa_semaforo = {
            "2": SEMAFORO_ROJO,
            "3": SEMAFORO_AMARILLO,
            "4": SEMAFORO_VERDE,
        }
        semaforo_sel = mapa_semaforo.get(filtro_sem)

        if semaforo_sel is not None:
            evaluaciones = self._motor_riesgo.filtrar_morosos(semaforo=semaforo_sel)[:15]
        else:
            evaluaciones = self._motor_riesgo.ranking_morosos(criterio=criterio, top=15)

        if not evaluaciones:
            self._output("  [OK] No hay clientes con deuda que coincidan con el filtro.")
            return

        self._linea("-")
        self._output(
            f"  {'#':>2s} {'SEMAFORO':9s} {'NOMBRE':22s} {'USD':>9s} {'SIN AB.':>7s} {'DEUDA':>6s} {'CUPO%':>7s} {'INDICE':>7s}"
        )
        self._linea("-")
        for i, ev in enumerate(evaluaciones, start=1):
            nombre_corto = ev.nombre[:21]
            self._output(
                f"  {i:>2d} {ev.semaforo.upper():9s} {nombre_corto:22s} "
                f"${ev.saldo_usd:>8,.2f} {ev.dias_sin_abono:>6d}d {ev.dias_deuda:>5d}d "
                f"{ev.porcentaje_limite:>6.1f}% {ev.indice_riesgo:>7.1f}"
            )

    def opcion_panel_kpis(self) -> None:
        self._titulo("8. PANEL DE INDICADORES FINANCIEROS (PANDAS + NUMPY)")
        df_cli = construir_dataframe_clientes(
            self._cartera, motor_riesgo=self._motor_riesgo
        )
        df_mov = construir_dataframe_movimientos(self._cartera)
        kpis = calcular_indicadores_cartera(self._cartera, df_cli, df_mov)
        est = kpis["estadisticas_deuda_usd"]
        mora = kpis["estadisticas_mora_dias"]
        imp = kpis["impacto_cambiario"]

        self._output(f"  Comercio               : {kpis['comercio']}")
        self._output(
            f"  Clientes registrados   : {kpis['total_clientes']} "
            f"(Con deuda: {kpis['clientes_con_deuda']} | En riesgo: {kpis['clientes_en_riesgo']})"
        )
        self._output(f"  Semaforo (Bloque 5)    : {kpis['conteo_por_semaforo']}")
        self._linea("-")
        self._output(f"  Deuda total activa     : ${kpis['deuda_total_usd']:,.2f} USD  /  Bs {kpis['deuda_total_bs']:,.2f}")
        self._output(f"  Total fiado historico  : ${kpis['total_cargos_usd']:,.2f} USD")
        self._output(f"  Total cobrado          : ${kpis['total_abonos_usd']:,.2f} USD")
        self._output(f"  Tasa de recuperacion   : {kpis['tasa_recuperacion_pct']:.2f} %")
        self._output(
            f"  En riesgo (Rojo+Amar.) : ${kpis['cartera_en_riesgo_usd']:,.2f} USD "
            f"({kpis['cartera_en_riesgo_pct']:.2f} %)"
        )
        self._output(
            f"  Critica (solo Rojo)    : ${kpis['cartera_critica_rojo_usd']:,.2f} USD "
            f"({kpis['cartera_critica_rojo_pct']:.2f} %)"
        )
        self._output(f"  Concentracion Top 5    : {kpis['concentracion_top5_pct']:.2f} % de la deuda total")
        self._linea("-")
        self._output("  ESTADISTICAS DE DEUDA ACTIVA (NumPy):")
        self._output(
            f"   Promedio: ${est['promedio']:,.2f} | Mediana: ${est['mediana']:,.2f} | "
            f"Desv. Std: ${est['desviacion_std']:,.2f}"
        )
        self._output(
            f"   Percentil 75: ${est['percentil_75']:,.2f} | Percentil 90: ${est['percentil_90']:,.2f} | "
            f"Maximo: ${est['maximo']:,.2f}"
        )
        self._output(
            f"   Dias sin abono -> Promedio: {mora['promedio_dias_sin_abono']:.1f} d | "
            f"Maximo: {mora['max_dias_sin_abono']} d"
        )
        self._linea("-")
        self._output("  PROTECCION CAMBIARIA (Anclaje USD vs. Bolivar historico):")
        self._output(f"   Tasa prom. historica : Bs {imp['tasa_promedio_historica']:,.2f}/USD")
        self._output(f"   Valor sin anclaje    : Bs {imp['valor_sin_anclaje_bs']:,.2f}")
        self._output(f"   Valor actualizado BCV: Bs {imp['valor_actualizado_bs']:,.2f}")
        self._output(
            f"   Capital protegido    : +Bs {imp['capital_protegido_bs']:,.2f} "
            f"(+{imp['variacion_cambiaria_pct']:.1f} %)"
        )

        evol = resumen_evolucion_temporal(df_mov, frecuencia="ME")
        if not evol.empty:
            self._linea("-")
            self._output("  EVOLUCION MENSUAL (USD):")
            self._output(f"   {'PERIODO':10s} {'CARGOS USD':>12s} {'ABONOS USD':>12s} {'BRECHA ACUM.':>14s}")
            for _, fila in evol.iterrows():
                self._output(
                    f"   {fila['periodo']:10s} ${fila['cargos_usd']:>11,.2f} "
                    f"${fila['abonos_usd']:>11,.2f} ${fila['deuda_neta_acumulada_usd']:>13,.2f}"
                )

    def _abrir_carpeta_reportes(self, ruta_carpeta: str) -> bool:
        """Abre la carpeta de reportes en el explorador del sistema (Windows)."""
        ruta_abs = os.path.abspath(ruta_carpeta)
        if not os.path.isdir(ruta_abs):
            return False
        if hasattr(os, "startfile"):
            try:
                os.startfile(ruta_abs)
                self._output(f"[INFO] Carpeta abierta automaticamente: {ruta_abs}")
                return True
            except OSError as exc:
                self._output(f"[AVISO] No se pudo abrir la carpeta automaticamente: {exc}")
        return False

    def opcion_exportar_reportes(self) -> None:
        self._titulo("9. GENERAR Y EXPORTAR GRAFICOS + REPORTE ANALITICO")
        sel = self._input("Frecuencia evolucion temporal: [1] Mensual | [2] Semanal [1]: ").strip() or "1"
        freq = "W" if sel == "2" else "ME"

        matplotlib.use("Agg")
        resultado = generar_paquete_reportes(
            self._cartera,
            carpeta_salida=self._carpeta_reportes,
            motor_riesgo=self._motor_riesgo,
            frecuencia_evolucion=freq,
        )
        self._output(f"[OK] Reportes exportados en: {resultado['carpeta_salida']}")
        self._output(f"   - CSV analitico : {resultado['csv_clientes']}")
        if resultado.get("excel_reporte"):
            self._output(f"   - Reporte Excel : {resultado['excel_reporte']}")
        for nombre, ruta in resultado["graficos"].items():
            self._output(f"   - Grafico ({nombre}): {ruta}")
        plt.close("all")
        if self._abrir_reportes:
            self._abrir_carpeta_reportes(resultado["carpeta_salida"])

    # ------------------------------------------------------------------
    # CONFIGURACIÓN GLOBAL Y TASA BCV (BLOQUES 1 Y 3)
    # ------------------------------------------------------------------

    def opcion_configuracion_y_bcv(self) -> None:
        self._titulo("10. CONFIGURACION GLOBAL Y TASA BCV")
        config = self._cartera.configuracion
        self._output(f"  Actual -> {config}")
        self._output("   1. Sincronizar tasa BCV automaticamente (DolarApi / pyBCV / cache)")
        self._output("   2. Actualizar tasa BCV manualmente")
        self._output("   3. Cambiar limite maximo de credito (USD)")
        self._output("   4. Cambiar umbral de dias sin abono")
        self._output("   5. Cambiar nombre del comercio")
        self._output("   0. Volver")

        sub = self._input("Elige opcion [0-5]: ").strip()
        if sub == "0" or not sub:
            return
        elif sub == "1":
            tasa, fecha, origen = obtener_tasa_bcv()
            if tasa is None or tasa <= 0:
                self._output("[AVISO] No se pudo obtener tasa BCV automaticamente.")
                return
            config.actualizar_tasa_bcv(tasa, fecha=fecha)
            self._output(f"[OK] Tasa BCV actualizada a Bs {tasa:,.2f}/USD ({fecha} | {origen}).")
            self._persistir_cambios()
        elif sub == "2":
            nueva_tasa = self._pedir_float_positivo("Nueva tasa BCV (Bs por 1 USD): ")
            config.actualizar_tasa_bcv(nueva_tasa, fecha=datetime.now())
            self._output(f"[OK] Tasa BCV actualizada manualmente a Bs {nueva_tasa:,.2f}/USD.")
            self._persistir_cambios()
        elif sub == "3":
            nuevo_limite = self._pedir_float_positivo("Nuevo limite maximo de credito en USD: ")
            config.actualizar_limite_credito(nuevo_limite)
            self._output(f"[OK] Limite de credito actualizado a ${nuevo_limite:,.2f} USD.")
            self._persistir_cambios()
        elif sub == "4":
            nuevo_umbral = self._pedir_entero_positivo("Nuevo umbral de dias sin abono: ")
            config.actualizar_umbral_dias(nuevo_umbral)
            self._output(f"[OK] Umbral de mora actualizado a {nuevo_umbral} dias.")
            self._persistir_cambios()
        elif sub == "5":
            nuevo_nombre = self._pedir_texto("Nuevo nombre del comercio: ")
            config.nombre_comercio = nuevo_nombre
            self._output(f"[OK] Nombre del comercio actualizado a '{config.nombre_comercio}'.")
            self._persistir_cambios()
        else:
            self._output("[AVISO] Opcion no reconocida.")


def ejecutar_consola(
    cartera: Cartera,
    guardar_callback: Callable[[Cartera], bool] | None = escribir_datos,
) -> None:
    """Función auxiliar para iniciar la interfaz de consola sobre una cartera cargada."""
    app = InterfazConsola(cartera=cartera, guardar_callback=guardar_callback)
    app.ejecutar()
