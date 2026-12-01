# Sistema de Gestión y Análisis de Morosidad · Inteligencia Financiera y Control de Riesgo para Microcomercios


`Sistema de Gestión y Análisis de Morosidad` es una herramienta modular en Python diseñada para que microcomercios venezolanos (bodegas, víveres, carnicerías, ferreterías) sustituyan el cuaderno de cuentas fiadas por un sistema con control cambiario BCV, prevención de morosidad y analítica financiera.

---

## Arquitectura en Cascada (6 Bloques Independientes)

| Bloque | Responsabilidad | Rol | Estado |
| :--- | :--- | :--- | :--- |
| **1** | **Configuración y Parámetros Globales** (`ConfiguracionGlobal`) | Rol 1 | Implementado y probado |
| **2** | **Modelo de Entidades y Validación** (`Movimiento`, `Cliente`, `Cartera`, validadores y excepciones) | Rol 1 | Implementado y probado |
| **3** | **Persistencia de Datos y Tasa BCV** (`write_load.py`, `bcv.py`, `datos.py`, `data/`) | Rol 2 | Implementado y probado |
| **4** | **Operaciones de Cartera** (`src/services/operaciones_negocio.py`) | Rol 3 | Implementado y probado |
| **5** | **Motor de Riesgo y Alertas** (`src/services/motor_riesgo.py`) | Rol 3 | Implementado y probado |
| **6** | **Analítica, Gráficos e Interfaz de Consola** (`src/analytics/`, `src/ui/consola.py`, `main.py`) | Roles 4 y 5 | Implementado y probado |

---

## Estructura del Repositorio

```text
Sistema de Gestión y Análisis de Morosidad/
├── data/
│   ├── base_dato.json                # Dataset sintético (31 clientes, 68 movimientos)
│   └── tasa_bcv.json                 # Caché offline de la última tasa BCV
├── reports/                          # Gráficos PNG (150 DPI) y CSV analítico exportados
├── src/
│   ├── __init__.py
│   ├── bcv.py                        # Bloque 3: Consulta BCV en cascada (DolarApi -> pyBCV -> caché)
│   ├── datos.py                      # Bloque 3: Exportación CSV básica
│   ├── write_load.py                 # Bloque 3: Persistencia JSON de Cartera y ConfiguracionGlobal
│   ├── config/
│   │   ├── __init__.py
│   │   └── parametros.py             # Bloque 1: ConfiguracionGlobal
│   ├── models/
│   │   ├── __init__.py
│   │   ├── excepciones.py            # Jerarquía FiaoSmartError
│   │   ├── validadores.py            # Validación con re, limpieza de strings y Decimal
│   │   ├── movimiento.py             # Bloque 2: Movimiento con triada inmutable
│   │   ├── cliente.py                # Bloque 2: Cliente con saldo anclado en USD y borrado lógico
│   │   └── cartera.py                # Bloque 2: Cartera O(1) por cédula y defaultdict
│   ├── services/
│   │   ├── __init__.py
│   │   ├── operaciones_negocio.py    # Bloque 4: OperacionesNegocio (casos de uso)
│   │   └── motor_riesgo.py           # Bloque 5: MotorRiesgo (semáforo, ranking, alertas, WhatsApp)
│   ├── analytics/                    # Bloque 6A: Ciencia de Datos y Visualización
│   │   ├── __init__.py
│   │   ├── transformacion.py         # DataFrames enriquecidos desde MotorRiesgo (Pandas)
│   │   ├── indicadores.py            # KPIs, percentiles NumPy, protección BCV y Excel
│   │   └── graficos.py               # 5 gráficos Matplotlib/Seaborn + exportador
│   └── ui/                           # Bloque 6B: Interfaz de Consola
│       ├── __init__.py
│       └── consola.py                # Menú interactivo CLI integrado con MotorRiesgo
├── tests/
│   ├── test_bloques_1_2.py
│   ├── test_bloque_3.py
│   ├── test_bloque_4_operaciones.py
│   ├── test_bloque_5.py
│   ├── test_bloque_6_analitica.py
│   └── test_bloque_6_consola.py
├── main.py                           # Punto de entrada principal (consola / --offline / --reportes)
├── requirements.txt                  # Dependencias del proyecto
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

- ## Reglas y Garantías de Persistencia, Tasa BCV y Exportación (Bloque 3)

1. **Integridad de persistencia JSON (`src/write_load.py`):**
  - Resuelve la ruta del archivo en `data/base_dato.json` de forma independiente al directorio de trabajo y asegura que la carpeta destino exista antes de operar.
  - Reconstruye el estado completo mediante `Cartera.from_dict(datos, configuracion=config)` tras inicializar `ConfiguracionGlobal`, lanzando `ErrorEnLeerJSON` si no es posible obtener una configuración válida.
  - Guarda la información serializando con `cartera.to_dict()`, validando que el diccionario resultante no esté vacío y capturando errores de E/S, tipo o atributos sin corromper el flujo.

2. **Resiliencia y sincronización de tasa BCV (`src/bcv.py`):**
  - Consulta la tasa oficial en cascada (`DolarApi` con `timeout=5` -> `pyBCV` -> caché local en `data/tasa_bcv.json`), exigiendo valores numéricos estrictamente positivos y retornando `(tasa, fecha, origen)`.
  - Persiste la última tasa y fecha válidas en `data/tasa_bcv.json` para operación sin conexión y calcula conversiones de USD a Bs mediante `calcular_usd_a_bcv()`.
  - Sincroniza `ConfiguracionGlobal` invocando `config.actualizar_tasa_bcv(tasa, fecha=fecha)` y controlando `TasaBCVInvalidaError` cuando la tasa no cumple las reglas.

3. **Vistas tabulares, exportación CSV y pruebas unitarias:**
  - Construye `pandas.DataFrame` a partir de `Cartera`, `Cliente.to_dict()` y `Movimiento.to_dict()`, preservando listas de movimientos vacías y valores nulos esperados del dominio (como `fecha_inicio_deuda` vacía/nula en clientes `Solvente`), con soporte para exportación a CSV.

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

## Ejecución del Programa y Pruebas Unitarias

Desde la raíz del proyecto (`Sistema de Gestión y Análisis de Morosidad/`):

```bash
# 1. Instalar dependencias
pip install -r requirements.txt

# 2. Ejecutar la interfaz de consola (sincronizando tasa BCV)
python main.py

# 3. Ejecutar en modo offline (usa la última tasa guardada en data/base_dato.json)
python main.py --offline

# 4. Generar automáticamente los 5 gráficos PNG y el CSV analítico en reports/
python main.py --offline --reportes

# 5. Ejecutar toda la suite de pruebas unitarias
python -m unittest discover -s tests -v
```

> **Nota de privacidad:** Todos los ejemplos y pruebas utilizan exclusivamente datos ficticios y anonimizados.
