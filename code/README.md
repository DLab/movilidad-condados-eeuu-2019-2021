# Code

**English** · [Español](README.es.md)

Python 3.8 scripts (DuckDB, NumPy, pandas), in `code/scripts/`. Paths are defined in `config.py` through a local
`config_local.py` file (not included) or the environment variables `CUEBIQ_BASE`, `CUEBIQ_FN_RAW` and `CUEBIQ_DOWN`.

## Execution order

| Step | Script | Output |
|---|---|---|
| 1. State databases | `construir_base_estado.py` | Trips within each state, 2019–2021 |
| 2. Counties without data | `inventario_huecos.py` | List of counties and dates without data |
| 3. Reference counties | `buscar_receptores.py` | Neighbouring reference county for each county without data |
| 3b. Initial estimate | `estimar_huecos.py` | Hybrid estimate of the missing counties (input to LATC) |
| 4. Redistribution | `redistribuir_receptores.py` | Trips rebuilt from the reference county |
| 5. LATC | `completar_latc.py` | Estimates for counties without a reliable reference county |
| 6. Validation | `revisar_fraction_out.py`, `revisar_salto_receptores.py`, `revisar_excepciones_receptores.py` | Independent validation of the reference counties with `total_flows` |
| 7. Interstate trips | `construir_base_estado.py --solo_entre_estados`, `corregir_entre_estados.py` | Corrected national database of interstate trips |
| 7b. State models (optional) | `od_modelos_estado.py` | Daily matrices with OO and OPS models per state |
| 7c. Corrected database | `base_corregida.py` | Combines the original database and the corrections into one file (internal use) |
| 8. National network | `construir_red_nacional.py` | Daily 3,142 × 3,142 matrices for the chosen period |

Script and column names are in Spanish, the working language of the project.

Steps 2 and 3b query Cuebiq's `cmi` table (`inventario_huecos.py --sin_cmi` skips it).

## Computing requirements

The interstate database (662 million rows) was processed with DuckDB using 48–64 GB of memory. Each national matrix
(3,142 × 3,142 × 113 days, float32) takes about 4.5 GB on disk.

## Third-party code

`completar_latc.py` adapts the LATC code by Xinyu Chen (repository `xinychen/transdim`, MIT licence,
Copyright 2018 Xinyu Chen). Its original licence is included in `code/LICENSE-transdim`.
