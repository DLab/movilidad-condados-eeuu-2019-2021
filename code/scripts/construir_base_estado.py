"""
Construye la base diaria de viajes entre condados (flow_network de Cuebiq, 2019-2021) para uno o varios estados.
Generaliza extraer_ny.py + completar_ny_2021.py + recuperar_9_dias_ny.py.

Pasos (los mismos que se validaron con Nueva York)
  1. 2019, 2020 y 2021 hasta el 13-04: archivos anuales fn_AAAA (con FIPS).
  2. 2021 desde el 14-04: descargas diarias de Cuebiq (traen FIPS; el archivo anual los pierde desde esa fecha).
  3. Fechas de 2021 que siguen faltando: se recuperan del archivo anual fn_2021 asignando el FIPS por
     (estado, nombre del condado), con una tabla de equivalencias construida con los propios datos.
     Se usa el par (estado, nombre) porque hay nombres repetidos entre estados (p. ej. Washington).
  4. Se guarda un Parquet por estado y se informan filas, fechas y condados por anio, y fechas faltantes.

Alcance: solo viajes con origen y destino dentro del mismo estado (como en Nueva York).
  Con --entre_estados se guardan tambien los viajes entre los estados pedidos (p. ej. NY-NJ-CT).
  Con --solo_entre_estados (14-12-2026) se guardan SOLO los viajes entre estados distintos, en un unico
  archivo nacional, sin tocar las bases por estado: BASE/entre_estados/fn_entre_estados_2019_2021.parquet.
  Incluye a DC (un solo condado, sin viajes dentro de su "estado"). Paso previo al metaSEIR nacional.

Uso
  python construir_base_estado.py --estados CT,RI,MA
  python construir_base_estado.py --estados NY           # prueba de regresion: debe reproducir la base de NY
  python construir_base_estado.py --estados TODOS        # los 50 estados y DC
  python construir_base_estado.py --estados TODOS --solo_entre_estados --memoria 48GB
Salida: BASE/estados/<AB>/fn_<AB>_2019_2021.parquet
"""
import os, sys, glob, time, argparse
import duckdb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from estados import estado
from config import BASE, FN_RAW, DOWN  # rutas en config.py / config_local.py

ap = argparse.ArgumentParser()
ap.add_argument("--estados", required=True, help="abreviaturas separadas por coma (p. ej. CT,RI,MA) o TODOS")
ap.add_argument("--entre_estados", action="store_true", help="guardar tambien viajes entre los estados pedidos")
ap.add_argument("--solo_entre_estados", action="store_true",
                help="guardar solo viajes entre estados distintos, en un archivo nacional (BASE/entre_estados/)")
ap.add_argument("--hilos", type=int, default=16)
ap.add_argument("--memoria", default="16GB")
args = ap.parse_args()

from estados import ESTADOS
lista_ab = sorted(ESTADOS) if args.estados.strip().upper() == "TODOS" else [a for a in args.estados.split(",") if a.strip()]
EST = [estado(a) for a in lista_ab]
PREF = sorted({p for _, p, _ in EST})
NOMBRES = {p: n for _, p, n in EST}
t_total = time.time()
con = duckdb.connect()
con.execute(f"SET threads = {args.hilos}; SET memory_limit = '{args.memoria}'; SET preserve_insertion_order = false;")
TMP = os.path.join(BASE, "tmp_duckdb"); os.makedirs(TMP, exist_ok=True)
con.execute(f"SET temp_directory = '{TMP}'")                    # lo que no cabe en memoria va a disco
if args.solo_entre_estados and args.entre_estados:
    raise SystemExit("Usar --entre_estados o --solo_entre_estados, no ambos")

lista_pref = ", ".join(str(p) for p in PREF)
mismo = ("AND fips_a // 1000 <> fips_b // 1000" if args.solo_entre_estados
         else "" if args.entre_estados else "AND fips_a // 1000 = fips_b // 1000")
COLS = """
    TRY_CAST(reference_date AS DATE)                          AS fecha,
    TRY_CAST(fips_code_county_a AS INTEGER)                   AS fips_a,
    county_name_a,
    TRY_CAST(fips_code_county_b AS INTEGER)                   AS fips_b,
    county_name_b,
    TRY_CAST(arrivals_from_county_b_to_county_a AS BIGINT)   AS llegadas_b_a,
    TRY_CAST(total_arrivals_to_county_a AS BIGINT)           AS total_llegadas_a,
    TRY_CAST(departures_from_county_a_to_county_b AS BIGINT) AS salidas_a_b,
    TRY_CAST(total_departures_from_county_a AS BIGINT)       AS total_salidas_a"""

def filtro(tabla):
    return f"""SELECT * FROM {tabla}
               WHERE fips_a // 1000 IN ({lista_pref}) AND fips_b // 1000 IN ({lista_pref}) {mismo}"""

# ---------------------------------------------------------------- 1. archivos anuales
con.execute("""CREATE TEMP TABLE base (fecha DATE, fips_a INTEGER, county_name_a VARCHAR, fips_b INTEGER,
    county_name_b VARCHAR, llegadas_b_a BIGINT, total_llegadas_a BIGINT, salidas_a_b BIGINT, total_salidas_a BIGINT)""")
for y in (2019, 2020, 2021):
    t0 = time.time()
    hasta = "AND fecha <= DATE '2021-04-13'" if y == 2021 else ""
    con.execute(f"""
        INSERT INTO base
        SELECT * FROM ({filtro(f"(SELECT {COLS} FROM read_csv('{FN_RAW.format(y)}', header = true, all_varchar = true))")})
        WHERE fecha IS NOT NULL {hasta}
    """)
    n = con.execute(f"SELECT COUNT(*) FROM base WHERE year(fecha) = {y}").fetchone()[0]
    print(f"1. fn_{y}: {n:,} filas de los estados pedidos | {time.time()-t0:.0f} s", flush=True)

# ---------------------------------------------------------------- 2. descargas diarias desde el 14-04-2021
archivos = sorted(f for f in glob.glob(f"{DOWN}/flow_network/flow_network-*.csv000.gz")
                  if os.path.basename(f)[13:21] >= "20210417")
if not archivos:
    raise SystemExit(f"No se encontraron descargas diarias en {DOWN}/flow_network")
t0 = time.time()
lista = "[" + ",".join(f"'{a}'" for a in archivos) + "]"
con.execute(f"""
    CREATE TEMP TABLE diarios AS
    SELECT * FROM ({filtro(f"(SELECT {COLS}, filename AS archivo FROM read_csv({lista}, header = true, all_varchar = true, filename = true))")})
    WHERE fecha BETWEEN DATE '2021-04-14' AND DATE '2021-12-31'
""")
dup = con.execute("SELECT COUNT(*) FROM (SELECT fecha FROM diarios GROUP BY fecha HAVING COUNT(DISTINCT archivo) > 1)").fetchone()[0]
n = con.execute("SELECT COUNT(*), COUNT(DISTINCT fecha) FROM diarios").fetchone()
print(f"2. Descargas diarias: {len(archivos)} archivos | {n[0]:,} filas en {n[1]} fechas | "
      f"fechas en mas de un archivo: {dup} | {time.time()-t0:.0f} s", flush=True)
if dup:
    raise SystemExit("Hay fechas repetidas entre archivos diarios: revisar antes de continuar.")
con.execute("INSERT INTO base SELECT * EXCLUDE (archivo) FROM diarios")

# ---------------------------------------------------------------- 3. fechas de 2021 que faltan -> fn_2021 por nombre
faltan = [r[0] for r in con.execute("""
    SELECT d::DATE FROM range(DATE '2021-04-14', DATE '2022-01-01', INTERVAL 1 DAY) t(d)
    WHERE d::DATE NOT IN (SELECT DISTINCT fecha FROM base)""").fetchall()]
print(f"3. Fechas de 2021 sin datos tras los pasos 1-2: {len(faltan)} -> {[str(f) for f in faltan]}", flush=True)
if faltan:
    t0 = time.time()
    estados_txt = ", ".join(f"'{n}'" for n in NOMBRES.values())
    con.execute(f"""
        CREATE TEMP TABLE mapa AS
        SELECT DISTINCT fips_a // 1000 AS pref, county_name_a AS nombre, fips_a AS fips FROM base
        UNION SELECT DISTINCT fips_b // 1000, county_name_b, fips_b FROM base""")
    amb = con.execute("SELECT pref, nombre FROM mapa GROUP BY 1, 2 HAVING COUNT(DISTINCT fips) > 1").fetchall()
    if amb:
        # Ciudades independientes con el mismo nombre que un condado (p. ej. Baltimore city y Baltimore County):
        # Cuebiq escribe ambos igual, asi que el nombre no permite saber a cual corresponde la fila.
        # Esas filas no se recuperan; esos dias quedan sin datos para esos condados y se interpolan despues.
        print(f"   Nombres ambiguos dentro de un estado (no se recuperan por nombre): {amb}", flush=True)
        con.execute("DELETE FROM mapa WHERE (pref, nombre) IN (SELECT pref, nombre FROM mapa GROUP BY 1, 2 HAVING COUNT(DISTINCT fips) > 1)")
    amb_txt = " OR ".join(f"(ESTADO = {p} AND NOMBRE = '{n.replace(chr(39), chr(39) * 2)}')" for p, n in amb) or "FALSE"
    pref_de = " ".join(f"WHEN '{n}' THEN {p}" for p, n in NOMBRES.items())
    fechas_txt = ", ".join(f"DATE '{f}'" for f in faltan)
    con.execute(f"""
        CREATE TEMP TABLE recuperados AS
        SELECT TRY_CAST(r.reference_date AS DATE) AS fecha, ma.fips AS fips_a, r.county_name_a,
               mb.fips AS fips_b, r.county_name_b,
               TRY_CAST(r.arrivals_from_county_b_to_county_a AS BIGINT)   AS llegadas_b_a,
               TRY_CAST(r.total_arrivals_to_county_a AS BIGINT)           AS total_llegadas_a,
               TRY_CAST(r.departures_from_county_a_to_county_b AS BIGINT) AS salidas_a_b,
               TRY_CAST(r.total_departures_from_county_a AS BIGINT)       AS total_salidas_a,
               (CASE r.state_name_a {pref_de} END) AS pref_a, (CASE r.state_name_b {pref_de} END) AS pref_b
        FROM read_csv('{FN_RAW.format(2021)}', header = true, all_varchar = true) r
        LEFT JOIN mapa ma ON ma.pref = (CASE r.state_name_a {pref_de} END) AND ma.nombre = r.county_name_a
        LEFT JOIN mapa mb ON mb.pref = (CASE r.state_name_b {pref_de} END) AND mb.nombre = r.county_name_b
        WHERE r.state_name_a IN ({estados_txt}) AND r.state_name_b IN ({estados_txt})
          {"AND r.state_name_a <> r.state_name_b" if args.solo_entre_estados
           else "" if args.entre_estados else "AND r.state_name_a = r.state_name_b"}
          AND TRY_CAST(r.reference_date AS DATE) IN ({fechas_txt})""")
    # Filas sin FIPS: si se deben a un nombre ambiguo se descartan; cualquier otra es un error real
    amb_a = amb_txt.replace("ESTADO", "pref_a").replace("NOMBRE", "county_name_a")
    amb_b = amb_txt.replace("ESTADO", "pref_b").replace("NOMBRE", "county_name_b")
    descartadas = con.execute(f"SELECT COUNT(*) FROM recuperados WHERE (fips_a IS NULL AND ({amb_a})) OR (fips_b IS NULL AND ({amb_b}))").fetchone()[0]
    con.execute(f"DELETE FROM recuperados WHERE (fips_a IS NULL AND ({amb_a})) OR (fips_b IS NULL AND ({amb_b}))")
    sin = con.execute("SELECT county_name_a, county_name_b, COUNT(*) FROM recuperados WHERE fips_a IS NULL OR fips_b IS NULL GROUP BY 1, 2 LIMIT 10").fetchall()
    if sin:
        raise SystemExit(f"Filas recuperadas sin FIPS (nombres sin equivalencia): {sin}")
    if amb:
        print(f"   Filas descartadas por nombre ambiguo: {descartadas:,}", flush=True)
    con.execute("ALTER TABLE recuperados DROP COLUMN pref_a; ALTER TABLE recuperados DROP COLUMN pref_b")
    n = con.execute("SELECT COUNT(*), COUNT(DISTINCT fecha) FROM recuperados").fetchone()
    con.execute("INSERT INTO base SELECT * FROM recuperados")
    print(f"   Recuperadas desde fn_2021: {n[0]:,} filas en {n[1]} fechas | {time.time()-t0:.0f} s", flush=True)

# ---------------------------------------------------------------- 4. un Parquet por estado + resumen
if args.solo_entre_estados:
    carpeta = os.path.join(BASE, "entre_estados"); os.makedirs(carpeta, exist_ok=True)
    salida = os.path.join(carpeta, "fn_entre_estados_2019_2021.parquet")
    con.execute(f"COPY (SELECT * FROM base ORDER BY fecha, fips_a, fips_b) TO '{salida}' (FORMAT parquet, COMPRESSION zstd)")
    print(f"\nViajes entre estados -> {salida} ({os.path.getsize(salida)/1e6:.1f} MB)")
    dups = con.execute(f"SELECT COUNT(*) FROM (SELECT fecha, fips_a, fips_b FROM '{salida}' GROUP BY 1, 2, 3 HAVING COUNT(*) > 1)").fetchone()[0]
    for row in con.execute(f"""
        SELECT year(fecha), COUNT(*), COUNT(DISTINCT fecha), COUNT(DISTINCT fips_a), SUM(salidas_a_b)
        FROM '{salida}' GROUP BY 1 ORDER BY 1""").fetchall():
        print(f"  {row[0]}: {row[1]:,} filas | {row[2]} fechas | {row[3]} condados de origen | {row[4]:,} viajes")
    sin_fecha = con.execute(f"""
        SELECT d::DATE FROM range(DATE '2019-01-01', DATE '2022-01-01', INTERVAL 1 DAY) t(d)
        WHERE d::DATE NOT IN (SELECT DISTINCT fecha FROM '{salida}')""").fetchall()
    print(f"  Fechas faltantes 2019-2021: {len(sin_fecha)} -> {[str(f[0]) for f in sin_fecha[:10]]}"
          + (" ..." if len(sin_fecha) > 10 else "") + f" | filas duplicadas (fecha, origen, destino): {dups}")
    dc = con.execute(f"SELECT COUNT(*), COUNT(DISTINCT fecha) FROM '{salida}' WHERE fips_a = 11001").fetchone()
    print(f"  DC (11001) como origen: {dc[0]:,} filas en {dc[1]} fechas")
    print("\n  Pares de estados con mas viajes (feb 2020, promedio diario):")
    for row in con.execute(f"""
        SELECT fips_a // 1000 AS ea, fips_b // 1000 AS eb, SUM(salidas_a_b) / 29.0 AS v FROM '{salida}'
        WHERE fecha BETWEEN DATE '2020-02-01' AND DATE '2020-02-29' GROUP BY 1, 2 ORDER BY v DESC LIMIT 10""").fetchall():
        print(f"    {NOMBRES.get(row[0], row[0])} -> {NOMBRES.get(row[1], row[1])}: {row[2]:,.0f}")
    print(f"\nTiempo total: {time.time()-t_total:.0f} s")
    raise SystemExit
for ab, pref, nombre in EST:
    carpeta = os.path.join(BASE, "estados", ab); os.makedirs(carpeta, exist_ok=True)
    salida = os.path.join(carpeta, f"fn_{ab}_2019_2021.parquet")
    cond = f"fips_a // 1000 = {pref}" + ("" if args.entre_estados else f" AND fips_b // 1000 = {pref}")
    con.execute(f"COPY (SELECT * FROM base WHERE {cond} ORDER BY fecha, fips_a, fips_b) TO '{salida}' (FORMAT parquet, COMPRESSION zstd)")
    print(f"\n{nombre} ({ab}) -> {salida} ({os.path.getsize(salida)/1e6:.1f} MB)")
    dups = con.execute(f"SELECT COUNT(*) FROM (SELECT fecha, fips_a, fips_b FROM '{salida}' GROUP BY 1, 2, 3 HAVING COUNT(*) > 1)").fetchone()[0]
    for row in con.execute(f"""
        SELECT year(fecha), COUNT(*), COUNT(DISTINCT fecha), COUNT(DISTINCT fips_a), COUNT(DISTINCT fips_b)
        FROM '{salida}' GROUP BY 1 ORDER BY 1""").fetchall():
        print(f"  {row[0]}: {row[1]:,} filas | {row[2]} fechas | {row[3]} condados origen, {row[4]} destino")
    sin_fecha = con.execute(f"""
        SELECT d::DATE FROM range(DATE '2019-01-01', DATE '2022-01-01', INTERVAL 1 DAY) t(d)
        WHERE d::DATE NOT IN (SELECT DISTINCT fecha FROM '{salida}')""").fetchall()
    print(f"  Fechas faltantes 2019-2021: {len(sin_fecha)} -> {[str(f[0]) for f in sin_fecha[:10]]}"
          + (" ..." if len(sin_fecha) > 10 else "") + f" | filas duplicadas (fecha, origen, destino): {dups}")
if len(EST) > 1:
    tot = con.execute("SELECT COUNT(*), COUNT(DISTINCT fips_a), COUNT(DISTINCT fecha) FROM base").fetchone()
    print(f"\nTotal {len(EST)} estados: {tot[0]:,} filas | {tot[1]:,} condados de origen | {tot[2]} fechas")
print(f"\nTiempo total: {time.time()-t_total:.0f} s")
