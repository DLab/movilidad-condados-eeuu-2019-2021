# Código

[English](README.md) · **Español**

Scripts en Python 3.8 (DuckDB, NumPy, pandas), en `code/scripts/`. Las rutas se definen en `config.py`, mediante un
archivo local `config_local.py` (no incluido) o las variables de entorno `CUEBIQ_BASE`, `CUEBIQ_FN_RAW` y `CUEBIQ_DOWN`.

## Orden de ejecución

| Paso | Script | Producto |
|---|---|---|
| 1. Bases por estado | `construir_base_estado.py` | Viajes dentro de cada estado, 2019–2021 |
| 2. Condados sin datos | `inventario_huecos.py` | Lista de condados y fechas sin datos |
| 3. Condados de referencia | `buscar_receptores.py` | Condado vecino de referencia de cada condado sin datos |
| 3b. Estimación inicial | `estimar_huecos.py` | Estimación híbrida de los faltantes (base para LATC) |
| 4. Reparto | `redistribuir_receptores.py` | Viajes reconstruidos desde el condado de referencia |
| 5. LATC | `completar_latc.py` | Estimación de los condados sin condado de referencia confiable |
| 6. Validación | `revisar_fraction_out.py`, `revisar_salto_receptores.py`, `revisar_excepciones_receptores.py` | Validación independiente de los condados de referencia con `total_flows` |
| 7. Viajes entre estados | `construir_base_estado.py --solo_entre_estados`, `corregir_entre_estados.py` | Base nacional de viajes entre estados, corregida |
| 7b. Modelos por estado (opcional) | `od_modelos_estado.py` | Matrices diarias con modelos OO y OPS por estado |
| 7c. Base corregida | `base_corregida.py` | Combina la base original con las correcciones en un solo archivo (uso interno) |
| 8. Red nacional | `construir_red_nacional.py` | Matrices diarias 3.142 × 3.142 para el periodo elegido |

Los pasos 2 y 3b consultan la tabla `cmi` de Cuebiq (`inventario_huecos.py --sin_cmi` permite omitirla).

## Requisitos de cómputo

La base entre estados (662 millones de filas) se procesó con DuckDB usando 48–64 GB de memoria. Cada matriz
nacional (3.142 × 3.142 × 113 días, float32) ocupa unos 4,5 GB en disco.

## Código de terceros

`completar_latc.py` adapta el código de LATC de Xinyu Chen (repositorio `xinychen/transdim`, licencia MIT,
Copyright 2018 Xinyu Chen). Su licencia original se incluye en `code/LICENSE-transdim`.
