# Sistema de Gestión y Análisis de Morosidad · Inteligencia Financiera y Control de Riesgo para Microcomercios


`Sistema de Gestión y Análisis de Morosidad` es una herramienta modular en Python diseñada para que microcomercios venezolanos (bodegas, víveres, carnicerías, ferreterías) sustituyan el cuaderno de cuentas fiadas por un sistema con control cambiario BCV, prevención de morosidad y analítica financiera.

---

## Arquitectura en Cascada (6 Bloques Independientes)

| Bloque | Responsabilidad | Rol | Estado |
| :--- | :--- | :--- | :--- |
| **1** | **Configuración y Parámetros Globales** (`ConfiguracionGlobal`) | Rol 1 | Implementado y probado |
| **2** | **Modelo de Entidades y Validación** (`Movimiento`, `Cliente`, `Cartera`, validadores y excepciones) | Rol 1 | Implementado y probado |
| **3** | Persistencia de Datos y Tasa BCV (JSON/CSV + consulta BCV) | Rol 2 | Por integrar |
| **4** | Operaciones de Cartera (flujos de negocio y casos de uso) | Rol 3 | Por integrar |
| **5** | Motor de Riesgo y Alertas (scoring y detección de mora) | Rol 3 | Por integrar |
| **6** | Analítica, Gráficos (Pandas/NumPy/Matplotlib/Seaborn) e Interfaz | Roles 4 y 5 | Por integrar |

---

## Estructura del Repositorio

```text
Sistema de Gestión y Análisis de Morosidad/
├── data/                         # Datasets sintéticos y archivos JSON/CSV (Rol 2)
│   └── .gitkeep
├── src/
│   ├── __init__.py
│   ├── config/
│   │   ├── __init__.py
│   │   └── parametros.py         # Bloque 1: ConfiguracionGlobal
│   └── models/
│       ├── __init__.py
│       ├── excepciones.py        # Jerarquía FiaoSmartError
│       ├── validadores.py        # Validación con re, limpieza de strings y Decimal
│       ├── movimiento.py         # Bloque 2: Movimiento con triada inmutable
│       ├── cliente.py            # Bloque 2: Cliente con saldo anclado en USD y borrado lógico
│       └── cartera.py            # Bloque 2: Cartera O(1) por cédula y defaultdict
├── tests/
│   ├── __init__.py
│   └── test_bloques_1_2.py       # Suite unittest completa para Bloques 1 y 2
└── README.md
```

---

## Reglas de Negocio Garantizadas (Bloques 1 y 2)

1. **Sin distorsión contable por tasa BCV:**
   - El saldo de cada `Cliente` está **anclado en USD** (`cliente.saldo_usd`).
   - Cada `Movimiento` congela la triada inmutable `(monto_bs, tasa_bcv, monto_usd)` con redondeo contable a 2 decimales usando `Decimal`.
   - Solo el saldo pendiente actual se recalcula dinámicamente a bolívares mediante `cliente.calcular_saldo_bs(tasa_bcv_actual)`.
2. **Borrado lógico (nunca eliminación física):**
   - Estados explícitos: `Activo`, `En Alerta`, `Solvente`, `Archivado`.
   - Al liquidar la deuda (`saldo_usd == 0.0`), el cliente pasa automáticamente a `Solvente` conservando su historial cronológico íntegro.
   - `archivar()` cambia el estado a `Archivado` sin borrar registros ni claves del diccionario.
3. **Validaciones estrictas:**
   - Cédula venezolana única (`V-12345678` o `E-12345678`) validada con `re` y usada como clave en tabla hash `dict` para búsqueda $O(1)$.
   - Teléfono venezolano normalizado a `0XXX-XXXXXXX` (`0412`, `0414`, `0416`, `0424`, `0426` y fijos `02XX`).
   - Montos y tasas estrictamente positivos; verificación de límite global en USD y umbral de días sin abono.

---

## Contrato de Integración para los Roles 2, 3, 4 y 5

### Para el Rol 2 (Bloque 3 · Persistencia JSON/CSV y Tasa BCV)
- **Guardar todo el sistema en JSON:**
  ```python
  datos: dict = cartera.to_dict()  # Incluye "configuracion" y "clientes" con sus "movimientos"
  ```
- **Cargar el sistema desde JSON:**
  ```python
  cartera = Cartera.from_dict(datos)
  # O pasando una ConfiguracionGlobal ya cargada:
  cartera = Cartera.from_dict(datos, configuracion=config)
  ```
- **Exportación tabular (CSV / DataFrames):**
  - `Movimiento.to_dict()` devuelve claves planas: `id_movimiento`, `fecha` (ISO-8601), `tipo`, `monto_bs`, `tasa_bcv`, `monto_usd`, `descripcion`.
  - `Cliente.to_dict()` devuelve: `cedula`, `nombre`, `telefono`, `estado`, `fecha_registro`, `fecha_inicio_deuda`, `movimientos`.
- **Actualización de tasa BCV:**
  - Usar `config.actualizar_tasa_bcv(nueva_tasa, fecha=...)` (lanza `TasaBCVInvalidaError` si es inválida).

### Para el Rol 3 (Bloques 4 y 5 · Operaciones de Cartera y Motor de Riesgo)
- **Acceso $O(1)$ y operaciones básicas en `Cartera`:**
  - `cartera.registrar_cliente(cedula, nombre, telefono)` -> `Cliente` (lanza `CedulaDuplicadaError`, `FormatoInvalidoError`).
  - `cartera.obtener_cliente(cedula)` -> `Cliente` (lanza `ClienteNoEncontradoError`).
  - `cartera.registrar_cargo(cedula, monto_bs, descripcion="", tasa_bcv=None, fecha=None)` -> `Movimiento` (valida `config.limite_credito_usd` y lanza `LimiteCreditoExcedidoError`).
  - `cartera.registrar_abono(cedula, monto_bs, descripcion="", tasa_bcv=None, fecha=None)` -> `Movimiento` (lanza `OperacionNoPermitidaError` si supera el saldo o el cliente está solvente/archivado).
  - `cartera.archivar_cliente(cedula)` / `cartera.reactivar_cliente(cedula)`.
- **Datos disponibles para el Motor de Riesgo (Bloque 5):**
  - `cliente.dias_sin_abono(fecha_referencia=...)` vs `config.umbral_dias_sin_abono`.
  - `cliente.saldo_usd` vs `config.limite_credito_usd` (porcentaje de utilización de crédito).
  - `cliente.marcar_en_alerta()` para transicionar a estado `En Alerta`.
- **Excepciones a capturar en la lógica de aplicación:** todas heredan de `FiaoSmartError` (`src/models/excepciones.py`).

### Para los Roles 4 y 5 (Bloque 6 · Analítica, Gráficos e Interfaz)
- **Resúmenes listos para KPIs y gráficos:**
  - `cartera.resumen_por_estado()` -> `dict[estado, {"cantidad_clientes", "deuda_total_usd", "deuda_total_bs", "cedulas"}]`.
  - `cartera.resumen_movimientos_por_tipo()` -> `dict[tipo, {"cantidad", "total_usd", "total_bs_historico"}]`.
  - `cartera.deuda_total_usd()` y `cartera.deuda_total_bs()`.
- **Construcción de DataFrames:** iterar directamente sobre `for cliente in cartera:` y `for mov in cliente.movimientos:` o usar `[m.to_dict() for m in cliente.movimientos]`.

---

## Ejecución de Pruebas Unitarias

Desde la raíz del proyecto (`Sistema de Gestión y Análisis de Morosidad/`):

```bash
python -m unittest discover -s tests -v
```

> **Nota de privacidad:** Todos los ejemplos y pruebas utilizan exclusivamente datos ficticios y anonimizados.
