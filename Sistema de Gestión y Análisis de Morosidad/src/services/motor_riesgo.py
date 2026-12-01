from __future__ import annotations

from dataclasses import asdict, dataclass
from urllib.parse import quote

from src.models.cartera import Cartera
from src.models.cliente import (
    ESTADO_ACTIVO,
    ESTADO_ARCHIVADO,
    ESTADO_EN_ALERTA,
)
from src.models.excepciones import FormatoInvalidoError, OperacionNoPermitidaError
from src.models.validadores import validar_fecha
from src.services.operaciones_negocio import OperacionesNegocio

# Niveles del semáforo de morosidad
SEMAFORO_ROJO = "Rojo"
SEMAFORO_AMARILLO = "Amarillo"
SEMAFORO_VERDE = "Verde"
SEMAFORO_SIN_DEUDA = "Sin Deuda"
SEMAFOROS_VALIDOS = (SEMAFORO_ROJO, SEMAFORO_AMARILLO, SEMAFORO_VERDE, SEMAFORO_SIN_DEUDA)


@dataclass
class EvaluacionRiesgo:
    cedula: str
    nombre: str
    telefono: str
    estado: str
    saldo_usd: float
    saldo_bs: float
    dias_deuda: int
    dias_sin_abono: int
    porcentaje_limite: float
    porcentaje_dias: float
    indice_riesgo: float
    semaforo: str
    motivos: list

    def to_dict(self):
        return asdict(self)


class MotorRiesgo:
    def __init__(self, fuente: Cartera | OperacionesNegocio):
        # Acepta tanto Cartera directa como OperacionesNegocio del Bloque 4
        if isinstance(fuente, OperacionesNegocio):
            self.operaciones = fuente
            self.cartera = fuente.cartera
        elif isinstance(fuente, Cartera):
            self.cartera = fuente
            self.operaciones = OperacionesNegocio(fuente)
        else:
            raise TypeError("Se necesita una instancia de Cartera o OperacionesNegocio.")

    def calcular_dias_deuda(self, cliente, fecha_referencia=None):
        if cliente.esta_solvente or cliente.fecha_inicio_deuda is None:
            return 0
        ref = validar_fecha(fecha_referencia)
        return max(0, (ref - cliente.fecha_inicio_deuda).days)

    def evaluar_cliente(self, cliente, fecha_referencia=None):
        ref = validar_fecha(fecha_referencia)
        cfg = self.cartera.configuracion
        saldo_usd = cliente.saldo_usd
        saldo_bs = cliente.calcular_saldo_bs(cfg.tasa_bcv)
        dias_deuda = self.calcular_dias_deuda(cliente, ref)
        dias_sin_abono = cliente.dias_sin_abono(ref)

        # Si el cliente está solvente no hace falta calcular porcentajes
        if cliente.esta_solvente:
            return EvaluacionRiesgo(
                cliente.cedula, cliente.nombre, cliente.telefono, cliente.estado,
                0.0, 0.0, 0, 0, 0.0, 0.0, 0.0, SEMAFORO_SIN_DEUDA, []
            )

        pct_limite = (
            round((saldo_usd / cfg.limite_credito_usd) * 100, 2)
            if cfg.limite_credito_usd > 0
            else 0.0
        )
        pct_dias = (
            round((dias_sin_abono / cfg.umbral_dias_sin_abono) * 100, 2)
            if cfg.umbral_dias_sin_abono > 0
            else 0.0
        )
        # Se le da más peso al tiempo sin abonar (60%) que al monto acumulado (40%)
        indice = round(min(100.0, 0.4 * pct_limite + 0.6 * pct_dias), 2)

        # Se guardan las razones exactas para mostrarlas en las alertas
        motivos = []
        if pct_limite >= 100:
            motivos.append(f"Alcanzó el límite de crédito (${cfg.limite_credito_usd:.2f})")
        elif pct_limite >= 70:
            motivos.append(f"Uso alto del límite ({pct_limite:.1f}%)")

        # Alineado con en_mora_por_tiempo del Bloque 4 (estrictamente mayor al umbral)
        en_mora_por_tiempo = dias_sin_abono > cfg.umbral_dias_sin_abono
        if en_mora_por_tiempo:
            motivos.append(f"Superó los {cfg.umbral_dias_sin_abono} días sin abono ({dias_sin_abono} días)")
        elif dias_sin_abono == cfg.umbral_dias_sin_abono:
            motivos.append(f"Alcanzó el umbral de mora ({dias_sin_abono}/{cfg.umbral_dias_sin_abono} días)")
        elif pct_dias >= 70:
            motivos.append(f"Cerca del umbral de mora ({dias_sin_abono}/{cfg.umbral_dias_sin_abono} días)")

        # Reglas del semáforo: con superar un tope ya pasa a Rojo
        if pct_limite >= 100 or en_mora_por_tiempo or indice >= 80:
            semaforo = SEMAFORO_ROJO
        elif pct_limite >= 70 or pct_dias >= 70 or indice >= 50:
            semaforo = SEMAFORO_AMARILLO
        else:
            semaforo = SEMAFORO_VERDE

        return EvaluacionRiesgo(
            cliente.cedula, cliente.nombre, cliente.telefono, cliente.estado,
            saldo_usd, saldo_bs, dias_deuda, dias_sin_abono,
            pct_limite, pct_dias, indice, semaforo, motivos
        )

    def evaluar_por_cedula(self, cedula, fecha_referencia=None):
        return self.evaluar_cliente(self.cartera.obtener_cliente(cedula), fecha_referencia)

    def consultar_estado_con_riesgo(self, cedula, fecha_referencia=None):
        # Une el estado de cuenta del Bloque 4 con la evaluación del Bloque 5
        ref = validar_fecha(fecha_referencia)
        estado_cuenta = self.operaciones.consultar_estado_cuenta(cedula, fecha_referencia=ref)
        evaluacion = self.evaluar_por_cedula(cedula, fecha_referencia=ref)
        estado_cuenta["evaluacion_riesgo"] = evaluacion.to_dict()
        return estado_cuenta

    def evaluar_cartera(self, incluir_solventes=False, incluir_archivados=False, fecha_referencia=None):
        ref = validar_fecha(fecha_referencia)
        clientes = self.cartera.listar_clientes(incluir_archivados=incluir_archivados)
        evaluaciones = [self.evaluar_cliente(c, ref) for c in clientes]
        if not incluir_solventes:
            evaluaciones = list(filter(lambda ev: ev.saldo_usd > 0, evaluaciones))
        return evaluaciones

    def sincronizar_estados(self, fecha_referencia=None):
        # OperacionesNegocio maneja Solvente/Activo/Archivado; aquí se sincroniza En Alerta
        ref = validar_fecha(fecha_referencia)
        en_alerta, normalizados = [], []

        for cliente in self.cartera.listar_clientes(incluir_archivados=False):
            ev = self.evaluar_cliente(cliente, ref)
            if ev.semaforo == SEMAFORO_ROJO:
                if cliente.estado != ESTADO_EN_ALERTA:
                    cliente.marcar_en_alerta()
                    en_alerta.append(cliente.cedula)
            # Si ya abonó y bajó el riesgo, vuelve a Activo
            elif cliente.estado == ESTADO_EN_ALERTA and not cliente.esta_solvente:
                cliente.estado = ESTADO_ACTIVO
                normalizados.append(cliente.cedula)

        return {"marcados_en_alerta": en_alerta, "normalizados_a_activo": normalizados}

    def ranking_morosos(self, criterio="riesgo", top=None, fecha_referencia=None):
        # Tuplas de ordenamiento con desempate incluido
        criterios = {
            "riesgo": lambda ev: (ev.indice_riesgo, ev.dias_sin_abono, ev.saldo_usd),
            "monto": lambda ev: (ev.saldo_usd, ev.indice_riesgo),
            "antiguedad": lambda ev: (ev.dias_deuda, ev.saldo_usd),
            "dias_sin_abono": lambda ev: (ev.dias_sin_abono, ev.saldo_usd),
        }
        clave = criterio.strip().lower()
        if clave not in criterios:
            raise FormatoInvalidoError(f"Criterio inválido: '{criterio}'.")
        if top is not None and (not isinstance(top, int) or top <= 0):
            raise FormatoInvalidoError("'top' debe ser un entero positivo.")

        evaluaciones = self.evaluar_cartera(fecha_referencia=fecha_referencia)
        ordenadas = sorted(evaluaciones, key=criterios[clave], reverse=True)
        return ordenadas[:top] if top else ordenadas

    def filtrar_morosos(self, semaforo=None, monto_min_usd=None, dias_min_sin_abono=None, fecha_referencia=None):
        evaluaciones = self.evaluar_cartera(fecha_referencia=fecha_referencia)

        if semaforo is not None:
            sem = " ".join(semaforo.strip().split()).title()
            if sem not in SEMAFOROS_VALIDOS:
                raise FormatoInvalidoError(f"Semáforo inválido: '{semaforo}'.")
            evaluaciones = list(filter(lambda ev: ev.semaforo == sem, evaluaciones))

        if monto_min_usd is not None:
            evaluaciones = list(filter(lambda ev: ev.saldo_usd >= monto_min_usd, evaluaciones))
        if dias_min_sin_abono is not None:
            evaluaciones = list(filter(lambda ev: ev.dias_sin_abono >= dias_min_sin_abono, evaluaciones))

        return sorted(evaluaciones, key=lambda ev: (ev.indice_riesgo, ev.saldo_usd), reverse=True)

    def buscar_por_cedula(self, cedula):
        return self.cartera.obtener_cliente(cedula)

    def buscar_clientes(self, termino, incluir_archivados=False):
        # Búsqueda flexible por nombre, cédula o teléfono (sin importar guiones)
        if not isinstance(termino, str) or not termino.strip():
            return []
        q = termino.strip().lower()
        q_num = q.replace("-", "").replace(" ", "")

        resultados = [
            c for c in self.cartera.listar_clientes(incluir_archivados=incluir_archivados)
            if q in c.nombre.lower() or q in c.cedula.lower() or q_num in c.telefono.replace("-", "")
        ]
        return sorted(resultados, key=lambda c: c.nombre)

    def generar_alertas(self, incluir_amarillo=True, sincronizar=True, fecha_referencia=None):
        ref = validar_fecha(fecha_referencia)
        if sincronizar:
            self.sincronizar_estados(ref)

        niveles = {SEMAFORO_ROJO, SEMAFORO_AMARILLO} if incluir_amarillo else {SEMAFORO_ROJO}
        alertas = [ev for ev in self.evaluar_cartera(fecha_referencia=ref) if ev.semaforo in niveles]
        # Primero los casos en Rojo y luego ordenados de mayor a menor riesgo
        return sorted(alertas, key=lambda ev: (ev.semaforo != SEMAFORO_ROJO, -ev.indice_riesgo, -ev.saldo_usd))

    def resumen_panel_alertas(self, fecha_referencia=None):
        # Datos listos para mostrar el panel de inicio en consola o Streamlit
        ref = validar_fecha(fecha_referencia)
        self.sincronizar_estados(ref)
        evaluaciones = self.evaluar_cartera(fecha_referencia=ref)

        rojos = sum(1 for ev in evaluaciones if ev.semaforo == SEMAFORO_ROJO)
        amarillos = sum(1 for ev in evaluaciones if ev.semaforo == SEMAFORO_AMARILLO)
        verdes = sum(1 for ev in evaluaciones if ev.semaforo == SEMAFORO_VERDE)
        deuda_riesgo = round(
            sum(ev.saldo_usd for ev in evaluaciones if ev.semaforo in (SEMAFORO_ROJO, SEMAFORO_AMARILLO)), 2
        )
        alertas = self.generar_alertas(incluir_amarillo=True, sincronizar=False, fecha_referencia=ref)

        return {
            "fecha_corte": ref.strftime("%Y-%m-%d %H:%M"),
            "total_con_deuda": len(evaluaciones),
            "en_rojo": rojos,
            "en_amarillo": amarillos,
            "en_verde": verdes,
            "deuda_en_riesgo_usd": deuda_riesgo,
            "deuda_en_riesgo_bs": self.cartera.configuracion.convertir_usd_a_bs(deuda_riesgo),
            "alertas": [a.to_dict() for a in alertas],
        }

    def generar_recordatorio_whatsapp(self, cedula, fecha_referencia=None):
        ref = validar_fecha(fecha_referencia)
        cliente = self.cartera.obtener_cliente(cedula)

        if cliente.estado == ESTADO_ARCHIVADO:
            raise OperacionNoPermitidaError(
                f"{cliente.cedula} está archivado; reactívalo antes de enviar recordatorios."
            )

        ev = self.evaluar_cliente(cliente, ref)
        if cliente.esta_solvente:
            raise OperacionNoPermitidaError(f"{cliente.cedula} está solvente, no requiere recordatorio.")

        # Se cambia el 0 inicial del teléfono normalizado por el código 58 para el link de WhatsApp
        digitos = cliente.telefono.replace("-", "").replace(" ", "")
        tel_wa = f"58{digitos[1:]}" if digitos.startswith("0") else digitos
        cfg = self.cartera.configuracion

        mensaje = (
            f"Hola {cliente.nombre}, te escribimos de {cfg.nombre_comercio}. "
            f"Te recordamos que tienes un saldo pendiente de ${ev.saldo_usd:.2f} USD "
            f"(Bs {ev.saldo_bs:,.2f} a tasa BCV {cfg.tasa_bcv:.2f}), con {ev.dias_sin_abono} días sin abono. "
            f"Cuando puedas nos avisas para coordinar el pago. ¡Gracias!"
        )
        return {
            "cedula": cliente.cedula,
            "nombre": cliente.nombre,
            "telefono_whatsapp": tel_wa,
            "mensaje": mensaje,
            "enlace_whatsapp": f"https://wa.me/{tel_wa}?text={quote(mensaje)}",
        }

    def exportar_tabla_riesgo(self, incluir_solventes=True, fecha_referencia=None):
        # Devuelve una lista de diccionarios para pasarla directo a Pandas en el Bloque 6
        evaluaciones = self.evaluar_cartera(incluir_solventes=incluir_solventes, fecha_referencia=fecha_referencia)
        ordenadas = sorted(evaluaciones, key=lambda ev: (ev.indice_riesgo, ev.saldo_usd), reverse=True)
        return [ev.to_dict() for ev in ordenadas]
