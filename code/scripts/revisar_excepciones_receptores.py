"""
Validacion independiente del receptor de cada condado sin datos, con dos medidas que no se usaron para elegirlo
(buscar_receptores.py compara perfiles de destino), en las dos semanas antes y despues del fin del periodo sin
datos (21-abr a 5-may vs 6 a 20-may de 2020), relativas al resto del estado:
  salto_fout    = cambio del fraction_out del candidato
  cambio_viajes = cambio de sus salidas hacia otros condados
Candidatos: condados a <= --radio_km del condado sin datos (centroides del Censo 2020).

Uso:
    python revisar_excepciones_receptores.py                     (condados indicados en --faltantes)
    python revisar_excepciones_receptores.py --faltantes todos   (todos los condados sin datos)
Salida: BASE/estados/revision_excepciones_receptores.csv
"""
import argparse, os, time
import duckdb, numpy as np, pandas as pd

from config import BASE, DOWN  # rutas en config.py / config_local.py
from estados import ESTADOS                                          # {abbr: (prefijo_fips, nombre)}

ap = argparse.ArgumentParser()
ap.add_argument("--faltantes", default="51019,51095,29137")
ap.add_argument("--radio_km", type=float, default=80.0)
args = ap.parse_args()
t0 = time.time()
TF = f"{DOWN}/total_flows/total_flows-20220306.csv000.gz"
A0, CORTE, A1 = pd.Timestamp("2020-04-21"), pd.Timestamp("2020-05-06"), pd.Timestamp("2020-05-20")
pref_ab = {v[0]: k for k, v in ESTADOS.items()}

inv = pd.read_csv(os.path.join(BASE, "estados", "huecos_base_nacional.csv"))
falt_todos = set(inv.loc[inv["tipo"] == "mes_sin_datos", "fips"].dropna().astype(int))
rr = pd.read_csv(os.path.join(BASE, "estados", "redistribucion_resumen.csv"), dtype={"faltantes": str})
asignado = {}
for _, f in rr.iterrows():
    for x in str(f["faltantes"]).split(","):
        if x.strip() and x.strip() != "nan":
            asignado[int(x)] = int(f["receptor"])
rec_todos = set(asignado.values())
rh = os.path.join(BASE, "estados", "receptores_huecos.csv")
busqueda = pd.read_csv(rh).set_index("fips") if os.path.exists(rh) else pd.DataFrame()
falt = sorted(falt_todos) if args.faltantes == "todos" else [int(x) for x in args.faltantes.split(",")]
problema = falt_todos | rec_todos

geo = pd.read_csv(BASE + "geo/2020_Gaz_counties_national.txt", sep="\t", dtype={"GEOID": str})
geo.columns = geo.columns.str.strip()
geo["fips"] = geo["GEOID"].astype(int)
geo = geo.set_index("fips")
def km(a, b):
    la1, lo1, la2, lo2 = map(np.radians, [geo.at[a, "INTPTLAT"], geo.at[a, "INTPTLONG"], geo.at[b, "INTPTLAT"], geo.at[b, "INTPTLONG"]])
    return 6371 * 2 * np.arcsin(np.sqrt(np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2))

estados = sorted({f // 1000 for f in falt})
con = duckdb.connect()
lista = ",".join(str(e) for e in estados)
tf = con.execute(f"""
    SELECT TRY_CAST(local_date AS DATE) AS fecha, TRY_CAST(county_code AS INTEGER) AS fips,
           TRY_CAST(fraction_out AS DOUBLE) AS f_out
    FROM read_csv('{TF}', header = true, all_varchar = true)
    WHERE country = 'US' AND CAST(floor(TRY_CAST(county_code AS INTEGER) / 1000) AS INTEGER) IN ({lista})
      AND TRY_CAST(local_date AS DATE) BETWEEN DATE '{A0.date()}' AND DATE '{A1.date()}'
""").df().dropna()
tf["fecha"] = pd.to_datetime(tf["fecha"])
tf = tf.groupby(["fecha", "fips"], as_index=False)["f_out"].mean()
tf["estado"] = tf["fips"] // 1000
med = tf[~tf["fips"].isin(problema)].groupby(["estado", "fecha"])["f_out"].median().rename("med")
tf = tf.join(med, on=["estado", "fecha"])
tf["razon"] = tf["f_out"] / tf["med"]
tf["p"] = np.where(tf["fecha"] < CORTE, "a", "d")
rf = tf.groupby(["fips", "p"])["razon"].mean().unstack()
salto_fout = (rf["d"] / rf["a"] - 1).to_dict()

cambio_viajes = {}
for e in estados:
    AB = pref_ab[e]
    arch = os.path.join(BASE, "estados", AB, f"fn_{AB}_2019_2021.parquet")
    fn = duckdb.sql(f"""SELECT fecha, fips_a, SUM(salidas_a_b) AS s FROM '{arch}'
                        WHERE fecha BETWEEN DATE '{A0.date()}' AND DATE '{A1.date()}' AND fips_a <> fips_b
                        GROUP BY 1, 2""").df()
    fn["fecha"] = pd.to_datetime(fn["fecha"])
    fn["fips_a"] = fn["fips_a"].astype(int)
    tot = fn[~fn["fips_a"].isin(problema)].groupby("fecha")["s"].sum().rename("tot")
    fn = fn.join(tot, on="fecha")
    fn["cuota"] = fn["s"] / fn["tot"]
    fn["p"] = np.where(fn["fecha"] < CORTE, "a", "d")
    cv = fn.groupby(["fips_a", "p"])["cuota"].mean().unstack()
    cambio_viajes.update((cv["d"] / cv["a"] - 1).to_dict())
print(f"Datos 21-abr a 20-may 2020 de {len(estados)} estados ({time.time()-t0:.0f} s)", flush=True)

filas = []
for g in falt:
    cands = [k for k in geo.index if k // 1000 == g // 1000 and k != g and k not in falt_todos and km(g, k) <= args.radio_km]
    for k in cands:
        filas.append(dict(faltante=g, nombre_faltante=geo.at[g, "NAME"], candidato=k, nombre_candidato=geo.at[k, "NAME"],
                          km=round(km(g, k)), salto_fout=salto_fout.get(k, np.nan), cambio_viajes=cambio_viajes.get(k, np.nan),
                          asignado=asignado.get(g) == k))
res = pd.DataFrame(filas)
# puntaje: sube fraction_out y bajan sus salidas (ambos en la direccion esperada)
res["puntaje"] = res["salto_fout"].fillna(0) - res["cambio_viajes"].fillna(0)
res = res.sort_values(["faltante", "puntaje"], ascending=[True, False])
salida = os.path.join(BASE, "estados", "revision_excepciones_receptores.csv")
res.to_csv(salida, index=False)

pd.set_option("display.width", 220)
resumen = []
for g, sub in res.groupby("faltante", sort=False):
    top = sub.iloc[0]
    a = asignado.get(g)
    clase = busqueda.at[g, "clase"] if len(busqueda) and g in busqueda.index and "clase" in busqueda.columns else None
    resumen.append(dict(faltante=g, nombre=top.nombre_faltante, clase_busqueda=clase,
                        receptor_asignado=a, receptor_corte_6may=int(top.candidato), nombre_corte=top.nombre_candidato,
                        salto_fout=round(top.salto_fout, 3), cambio_viajes=round(top.cambio_viajes, 3),
                        coincide=(a == top.candidato) if a else None))
    if args.faltantes != "todos":
        print(f"\n--- {g} {top.nombre_faltante} (receptor asignado: {a}) ---")
        print(sub.head(6)[["candidato", "nombre_candidato", "km", "salto_fout", "cambio_viajes", "puntaje", "asignado"]]
              .to_string(index=False, float_format=lambda x: f"{x:+.3f}"))
rs = pd.DataFrame(resumen)
print("\n================ RECEPTOR SEGUN LA VALIDACION INDEPENDIENTE vs ASIGNADO ================")
print("salto_fout: cambio de fraction_out (esperado +); cambio_viajes: cambio de sus salidas (esperado -)")
print(rs.to_string(index=False))
con_asig = rs[rs["receptor_asignado"].notna()]
if len(con_asig):
    print(f"\nCoinciden {int(con_asig['coincide'].sum())} de {len(con_asig)} faltantes con receptor asignado")
print(f"\nGuardado: {salida} | {time.time()-t0:.0f} s")
