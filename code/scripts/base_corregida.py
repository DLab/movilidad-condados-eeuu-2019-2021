"""
Arma la base CORREGIDA de viajes entre condados (datos anonimos y agregados de movilidad de Cuebiq) en un paso
(17-12-2026).

La correccion de los condados sin datos en 2020 en 2020 se guarda en archivos aparte, para no sobrescribir nunca
el dato original. Este script los combina, igual que construir_red_nacional.py (seccion 1):

  Viajes DENTRO de cada estado (BASE/estados/<AB>/):
    fn_<AB>_2019_2021.parquet            base original                                   -> tipo observado
      menos las filas de reemplazo_<AB>.csv (si existe)
    fn_<AB>_redistribuido.parquet        reparto en los receptores                       -> tipo reparto
    fn_<AB>_estimados_latc.parquet       estimacion LATC (si no existe, fn_<AB>_estimados.parquet, hibrido)
      sin las filas de faltantes ya cubiertos por el reparto (redistribucion_resumen.csv) -> tipo estimado
  Viajes ENTRE estados (con --entre_estados):
    BASE/entre_estados/fn_entre_estados_corregido_2019_2021.parquet (ya corregido; trae su columna tipo)

Columnas de salida: fecha, fips_a, county_name_a, fips_b, county_name_b, salidas_a_b, llegadas_b_a,
                    total_salidas_a, total_llegadas_a, tipo (observado / reparto / estimado), metodo
                    (observado / reparto / latc / hibrido / entre_estados)

Uso (en el servidor, con el entorno activado):
  python base_corregida.py --estados CO                                   (Colorado, 2019-2021)
  python base_corregida.py --estados CO,VA --inicio 2020-01-01 --fin 2020-06-30
  python base_corregida.py --estados TODOS --entre_estados --inicio 2020-01-01 --fin 2020-12-31 --memoria 48GB
  python base_corregida.py --estados TX --solo_resumen                    (solo muestra el resumen, no guarda)
Salida (por defecto): BASE/base_corregida/base_corregida_<estados>_<inicio>_<fin>.parquet

Los datos de Cuebiq, tambien la base corregida, son de uso interno del laboratorio (contrato con Cuebiq,
clausula 2.2): no se publican ni se entregan a terceros.
"""
import argparse, os, time
import duckdb, pandas as pd

ap = argparse.ArgumentParser(description="Base corregida de viajes entre condados (uso interno)")
ap.add_argument("--estados", required=True, help="abreviaturas separadas por coma (p. ej. CO,VA) o TODOS")
ap.add_argument("--inicio", default="2019-01-01")
ap.add_argument("--fin", default="2021-12-31")
ap.add_argument("--entre_estados", action="store_true", help="agregar los viajes entre estados (base corregida nacional)")
ap.add_argument("--salida", default="", help="ruta del Parquet de salida (por defecto en BASE/base_corregida/)")
ap.add_argument("--solo_resumen", action="store_true", help="no guardar; solo mostrar filas y viajes por tipo")
ap.add_argument("--memoria", default="16GB")
ap.add_argument("--hilos", type=int, default=8)
args = ap.parse_args()

from config import BASE  # rutas en config.py / config_local.py
try:
    from estados import ESTADOS
except ImportError:
    ESTADOS = None

t0 = time.time()
DIR_EST = os.path.join(BASE, "estados")
if args.estados.upper() == "TODOS":
    pedidos = sorted(ESTADOS) if ESTADOS else sorted(d for d in os.listdir(DIR_EST) if os.path.isdir(os.path.join(DIR_EST, d)))
else:
    pedidos = [e.strip().upper() for e in args.estados.split(",") if e.strip()]
ini, fin = pd.Timestamp(args.inicio).date(), pd.Timestamp(args.fin).date()
if ini > fin:
    raise SystemExit("--inicio es posterior a --fin")

TMP = os.path.join(BASE, "tmp_duckdb"); os.makedirs(TMP, exist_ok=True)
con = duckdb.connect()
con.execute(f"SET threads = {args.hilos}; SET memory_limit = '{args.memoria}'; SET preserve_insertion_order = false;")
con.execute(f"SET temp_directory = '{TMP}'")

COLS = ("fecha::DATE AS fecha, fips_a::INTEGER AS fips_a, county_name_a, fips_b::INTEGER AS fips_b, county_name_b, "
        "salidas_a_b, llegadas_b_a, total_salidas_a, total_llegadas_a")
VENT = f"fecha::DATE BETWEEN DATE '{ini}' AND DATE '{fin}'"

# faltantes cubiertos por el reparto (no se usan sus estimaciones, igual que construir_red_nacional.py)
rr = os.path.join(DIR_EST, "redistribucion_resumen.csv")
rep_falt = set()
if os.path.exists(rr):
    for f in pd.read_csv(rr, dtype={"faltantes": str})["faltantes"].dropna():
        rep_falt |= {int(x) for x in str(f).split(",") if x.strip()}
lrf = ",".join(map(str, sorted(rep_falt))) or "-1"

partes, uso = [], []
for ab in pedidos:
    d = os.path.join(DIR_EST, ab, "")
    base = d + f"fn_{ab}_2019_2021.parquet"
    if not os.path.exists(base):
        uso.append((ab, "sin base (se omite)")); continue
    rem, red = d + f"reemplazo_{ab}.csv", d + f"fn_{ab}_redistribuido.parquet"
    if os.path.exists(red) and os.path.exists(rem):
        partes.append(f"""SELECT {COLS}, 'observado' AS tipo, 'observado' AS metodo FROM '{base}' b WHERE {VENT}
            AND NOT EXISTS (SELECT 1 FROM read_csv_auto('{rem}') r
                            WHERE r.fecha::DATE = b.fecha::DATE AND r.fips_a = b.fips_a AND r.fips_b = b.fips_b)""")
        partes.append(f"SELECT {COLS}, 'reparto', 'reparto' FROM '{red}' WHERE {VENT}")
        fuente = "reparto"
    else:
        partes.append(f"SELECT {COLS}, 'observado', 'observado' FROM '{base}' WHERE {VENT}")
        fuente = "observado"
    est = d + f"fn_{ab}_estimados_latc.parquet"
    if not os.path.exists(est):
        est = d + f"fn_{ab}_estimados.parquet"
    if os.path.exists(est):
        met = "COALESCE(metodo, 'hibrido')" if est.endswith("_latc.parquet") else "'hibrido'"
        partes.append(f"""SELECT {COLS}, 'estimado', {met} FROM '{est}' WHERE {VENT}
            AND fips_a NOT IN ({lrf}) AND fips_b NOT IN ({lrf})""")
        fuente += " + " + ("LATC" if est.endswith("_latc.parquet") else "hibrido")
    uso.append((ab, fuente))

if args.entre_estados:
    ENTRE = os.path.join(BASE, "entre_estados", "fn_entre_estados_corregido_2019_2021.parquet")
    if not os.path.exists(ENTRE):
        raise SystemExit(f"No existe {ENTRE} (correr corregir_entre_estados.py)")
    filtro = ""
    if args.estados.upper() != "TODOS" and ESTADOS:
        pref = ",".join(str(int(ESTADOS[e][0])) for e in pedidos if e in ESTADOS)
        filtro = f"AND (fips_a::INTEGER // 1000 IN ({pref}) OR fips_b::INTEGER // 1000 IN ({pref}))"
    partes.append(f"SELECT {COLS}, tipo, 'entre_estados' FROM '{ENTRE}' WHERE {VENT} {filtro}")
    uso.append(("entre estados", "corregido"))

if not partes:
    raise SystemExit("Nada que combinar: revisar --estados y BASE")
consulta = " UNION ALL ".join(partes)
print("Fuentes: " + "; ".join(f"{a}: {f}" for a, f in uso), flush=True)

# control: ningun par (fecha, a, b) debe venir de dos fuentes
dup = con.execute(f"SELECT COUNT(*) FROM (SELECT fecha, fips_a, fips_b FROM ({consulta}) GROUP BY 1, 2, 3 HAVING COUNT(*) > 1)").fetchone()[0]
res = con.execute(f"""SELECT year(fecha) AS anio, tipo, COUNT(*) AS filas, SUM(salidas_a_b) AS viajes
                      FROM ({consulta}) GROUP BY 1, 2 ORDER BY 1, 2""").df()
print(f"\nPeriodo {ini} a {fin} | pares duplicados entre fuentes: {dup:,}"
      + ("  <- REVISAR: no deberia haber" if dup else ""))
print(res.to_string(index=False, formatters={"filas": "{:,.0f}".format, "viajes": "{:,.0f}".format}))

if not args.solo_resumen:
    if args.salida:
        sal = args.salida
    else:
        etiq = "TODOS" if args.estados.upper() == "TODOS" else "_".join(pedidos)
        etiq += "_entre" if args.entre_estados else ""
        sal = os.path.join(BASE, "base_corregida", f"base_corregida_{etiq}_{ini}_{fin}.parquet")
    os.makedirs(os.path.dirname(os.path.abspath(sal)), exist_ok=True)
    con.execute(f"COPY ({consulta}) TO '{sal}' (FORMAT parquet)")
    print(f"\nGuardado: {sal} ({os.path.getsize(sal) / 1e6:,.1f} MB)")
print(f"Tiempo: {time.time() - t0:.0f} s")
