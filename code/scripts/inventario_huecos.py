"""
Inventario de huecos de la base nacional de flow_network (2019-2021).

Que hace:
  1. Lee la base nacional (un Parquet por estado) y calcula, para cada condado y cada mes,
     cuantos dias tiene datos.
  2. Clasifica los huecos en cuatro tipos:
       dia_nacional     fecha que falta para todo el pais
       condado_ausente  condado de la lista oficial que nunca aparece
       mes_sin_datos    condado sin ningun dato en un mes, teniendo datos en otros meses
       dias_sueltos     condado con algunos dias faltantes en un mes (detalle aparte)
  3. Para los condados con mes_sin_datos, consulta la tabla cmi de la base MariaDB "cuebiq"
     (solo lectura) y cuenta cuantos dias de cmi tiene cada uno en esos meses.
  4. Escribe:
       BASE/estados/huecos_base_nacional.csv   (tipos 1-3, con tratamiento propuesto)
       BASE/estados/huecos_dias_sueltos.csv    (tipo 4, detalle por condado y mes)

Uso (en el servidor, con el entorno activado):
  python inventario_huecos.py
  python inventario_huecos.py --sin_cmi        (si no hay acceso a MariaDB)
"""
import argparse
import glob
import os
import subprocess
import time

import duckdb
import pandas as pd

from config import BASE  # rutas en config.py / config_local.py

ap = argparse.ArgumentParser()
ap.add_argument("--sin_cmi", action="store_true", help="no consultar la tabla cmi")
ap.add_argument("--memoria", default="60GB")
ap.add_argument("--hilos", type=int, default=16)
args = ap.parse_args()

t0 = time.time()
patron = os.path.join(BASE, "estados", "*", "fn_*_2019_2021.parquet")
n_arch = len(glob.glob(patron))
print(f"Archivos de la base: {n_arch}", flush=True)
if n_arch == 0:
    raise SystemExit("No se encontraron archivos de la base nacional.")

con = duckdb.connect()
con.execute(f"SET memory_limit = '{args.memoria}'; SET threads = {args.hilos};")

pob = pd.read_csv(BASE + "poblacion_condados_EEUU_2019.csv")
pob["fips"] = pob["fips"].astype(int)
con.register("pob", pob)

# ---------------------------------------------------------------- 1. presencia condado x dia
con.execute(f"""
CREATE TEMP TABLE presencia AS
SELECT DISTINCT fips, fecha FROM (
    SELECT fips_a AS fips, fecha FROM read_parquet('{patron}')
    UNION ALL
    SELECT fips_b AS fips, fecha FROM read_parquet('{patron}'))
WHERE fips IS NOT NULL AND fecha IS NOT NULL""")
print(f"1. Presencia condado-dia calculada ({time.time()-t0:.0f} s)", flush=True)

con.execute("""
CREATE TEMP TABLE calendario AS
SELECT d::DATE AS fecha FROM range(DATE '2019-01-01', DATE '2022-01-01', INTERVAL 1 DAY) t(d)""")

# fechas que faltan para todo el pais
nac = con.execute("""
SELECT c.fecha FROM calendario c
WHERE c.fecha NOT IN (SELECT DISTINCT fecha FROM presencia) ORDER BY 1""").df()
con.register("nac", nac)
print(f"   Fechas sin datos a nivel nacional: {len(nac)}", flush=True)

# dias esperados por mes (descontando las fechas nacionales: esas se tratan aparte)
con.execute("""
CREATE TEMP TABLE esperados AS
SELECT strftime(fecha, '%Y-%m') AS mes, COUNT(*) AS dias_esperados
FROM calendario WHERE fecha NOT IN (SELECT fecha FROM nac) GROUP BY 1""")

# dias presentes por condado y mes
con.execute("""
CREATE TEMP TABLE pres_mes AS
SELECT fips, strftime(fecha, '%Y-%m') AS mes, COUNT(*) AS dias_con_datos
FROM presencia GROUP BY 1, 2""")

condados_base = con.execute("SELECT DISTINCT fips FROM presencia").df()
con.register("condados_base", condados_base)

# todas las combinaciones condado (presente en la base) x mes
tabla = con.execute("""
SELECT c.fips, e.mes, e.dias_esperados, COALESCE(p.dias_con_datos, 0) AS dias_con_datos
FROM condados_base c CROSS JOIN esperados e
LEFT JOIN pres_mes p ON p.fips = c.fips AND p.mes = e.mes""").df()
tabla["dias_faltantes"] = tabla["dias_esperados"] - tabla["dias_con_datos"]
tabla = tabla.merge(pob, on="fips", how="left")

# ---------------------------------------------------------------- 2. clasificacion
filas = []

for f in nac["fecha"]:
    f = pd.Timestamp(f).date()
    filas.append(dict(tipo="dia_nacional", fips=None, condado="(todos)", estado="(todos)", poblacion=None,
                      periodo=str(f), dias_faltantes=1, dias_esperados=1,
                      tratamiento="Interpolar: dia suelto entre dias vecinos estables"))

motivos_ausente = {
    11001: "DC es un solo condado: sin flujos dentro del estado. Aparece solo con flujos entre estados (--entre_estados)",
    2063: "Creado en 2019 al dividirse Valdez-Cordova; Cuebiq no lo reporta por separado",
    2066: "Creado en 2019 al dividirse Valdez-Cordova; Cuebiq no lo reporta por separado",
}
ausentes = pob[~pob["fips"].isin(condados_base["fips"])]
for _, r in ausentes.iterrows():
    filas.append(dict(tipo="condado_ausente", fips=int(r.fips), condado=r.county, estado=r.state,
                      poblacion=r.population, periodo="2019-01 a 2021-12", dias_faltantes=None, dias_esperados=None,
                      tratamiento=motivos_ausente.get(int(r.fips), "Revisar: condado sin datos en todo el periodo")))

meses_vacios = tabla[tabla["dias_con_datos"] == 0].copy()

# ---------------------------------------------------------------- 3. cobertura de cmi en esos condados
cmi = pd.DataFrame(columns=["fips", "mes", "dias_cmi"])
cmi_ok = False
if not args.sin_cmi and len(meses_vacios):
    lista = sorted(meses_vacios["fips"].unique())
    codigos = ",".join(f"'{int(x):05d}','{int(x)}'" for x in lista)
    sql = (f"SELECT county_fips_code, DATE_FORMAT(ref_dt,'%Y-%m'), COUNT(DISTINCT DATE(ref_dt)) "
           f"FROM cmi WHERE county_fips_code IN ({codigos}) GROUP BY 1, 2;")
    try:
        out = subprocess.run(["mariadb", "cuebiq", "-N", "-B", "-e", sql],
                             capture_output=True, text=True, check=True).stdout
        filas_cmi = [l.split("\t") for l in out.strip().splitlines() if l.strip()]
        cmi = pd.DataFrame(filas_cmi, columns=["fips", "mes", "dias_cmi"])
        cmi["fips"] = cmi["fips"].astype(int)
        cmi["dias_cmi"] = cmi["dias_cmi"].astype(int)
        cmi = cmi.groupby(["fips", "mes"], as_index=False)["dias_cmi"].max()
        cmi_ok = True
        print(f"3. cmi consultado para {len(lista)} condados ({time.time()-t0:.0f} s)", flush=True)
    except Exception as e:  # sin acceso o sin cliente: se informa y se sigue
        print(f"3. No se pudo consultar cmi ({e}). Se sigue sin esa columna.", flush=True)
        cmi = pd.DataFrame(columns=["fips", "mes", "dias_cmi"])

meses_vacios = meses_vacios.merge(cmi, on=["fips", "mes"], how="left")
for _, r in meses_vacios.iterrows():
    dc = r.get("dias_cmi")
    if pd.isna(dc):
        trat = ("Marcar faltante (NaN, no cero). cmi sin datos en este mes: "
                "estimar con otra fuente o dejar faltante" if cmi_ok else
                "Marcar faltante (NaN, no cero). Cobertura de cmi no consultada")
    elif dc >= r.dias_esperados:
        trat = ("Marcar faltante (NaN, no cero). Estimar = flujo de feb-2020 x (1 - sip_mes)/(1 - sip_feb) "
                "con cmi del propio condado (hipotesis, pendiente de validar). Marcar como estimado")
    else:
        trat = f"Marcar faltante (NaN, no cero). cmi incompleto ({int(dc)} de {r.dias_esperados} dias): revisar"
    filas.append(dict(tipo="mes_sin_datos", fips=int(r.fips), condado=r.county, estado=r.state,
                      poblacion=r.population, periodo=r.mes, dias_faltantes=int(r.dias_faltantes),
                      dias_esperados=int(r.dias_esperados), dias_cmi=None if pd.isna(dc) else int(dc),
                      tratamiento=trat))

inv = pd.DataFrame(filas)
if "dias_cmi" not in inv:
    inv["dias_cmi"] = None
for c in ["fips", "poblacion", "dias_faltantes", "dias_esperados", "dias_cmi"]:
    inv[c] = pd.to_numeric(inv[c]).astype("Int64")
inv = inv[["tipo", "fips", "condado", "estado", "poblacion", "periodo",
           "dias_faltantes", "dias_esperados", "dias_cmi", "tratamiento"]]
orden = {"dia_nacional": 0, "condado_ausente": 1, "mes_sin_datos": 2}
inv = inv.sort_values(["tipo", "periodo", "poblacion"], key=lambda s: s.map(orden) if s.name == "tipo" else s,
                      ascending=[True, True, False])
salida = os.path.join(BASE, "estados", "huecos_base_nacional.csv")
inv.to_csv(salida, index=False)

sueltos = tabla[(tabla["dias_con_datos"] > 0) & (tabla["dias_faltantes"] > 0)].copy()
sueltos = sueltos[["fips", "county", "state", "population", "mes", "dias_esperados", "dias_con_datos", "dias_faltantes"]]
sueltos = sueltos.sort_values(["dias_faltantes", "population"], ascending=[False, False])
salida2 = os.path.join(BASE, "estados", "huecos_dias_sueltos.csv")
sueltos.to_csv(salida2, index=False)

# ---------------------------------------------------------------- 4. resumen en pantalla
pob_total = pob["population"].sum()
print("\n================ RESUMEN DEL INVENTARIO ================")
print(f"Fechas sin datos a nivel nacional: {len(nac)} -> {', '.join(str(pd.Timestamp(f).date()) for f in nac['fecha'])}")
print(f"\nCondados de la lista oficial ausentes en toda la base: {len(ausentes)}")
if len(ausentes):
    print(ausentes[["fips", "county", "state", "population"]].to_string(index=False))

print(f"\nMeses sin datos (condado x mes): {len(meses_vacios)} | condados distintos: {meses_vacios['fips'].nunique()}")
if len(meses_vacios):
    pm = (meses_vacios.groupby("mes")
          .agg(condados=("fips", "nunique"), poblacion=("population", "sum"))
          .reset_index())
    pm["pct_poblacion"] = (100 * pm["poblacion"] / pob_total).round(2)
    print(pm.to_string(index=False))
    if "dias_cmi" in meses_vacios and meses_vacios["dias_cmi"].notna().any():
        completo = (meses_vacios["dias_cmi"] >= meses_vacios["dias_esperados"]).sum()
        print(f"\n   cmi completo en {completo} de {len(meses_vacios)} condado-mes sin flujos")
        incompletos = meses_vacios[~(meses_vacios["dias_cmi"] >= meses_vacios["dias_esperados"])]
        if len(incompletos):
            print("   condado-mes con cmi incompleto o ausente:")
            print(incompletos[["fips", "county", "state", "mes", "dias_esperados", "dias_cmi"]].to_string(index=False))
    print("\n   10 condados con hueco mas poblados:")
    top = (meses_vacios.groupby(["fips", "county", "state", "population"])["mes"]
           .apply(lambda s: ", ".join(sorted(s))).reset_index()
           .sort_values("population", ascending=False).head(10))
    print(top.to_string(index=False))

print(f"\nCondado-mes con algunos dias sueltos faltantes: {len(sueltos)} "
      f"(condados distintos: {sueltos['fips'].nunique()})")
print(f"   de ellos, con mas de 7 dias faltantes en el mes: {(sueltos['dias_faltantes'] > 7).sum()}")

print(f"\nGuardado: {salida}")
print(f"Guardado: {salida2}")
print(f"Tiempo total: {time.time()-t0:.0f} s")
