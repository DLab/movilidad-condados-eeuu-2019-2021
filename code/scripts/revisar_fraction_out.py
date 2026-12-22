"""
Cuenta, por mes (enero a junio de 2020), cuantos dias con fraction_out (tabla total_flows) tienen los condados sin
datos en flow_network y sus receptores, y como control, el resto de los condados de esos estados.

Entrada : DOWN/total_flows/total_flows-20220306.csv000.gz (solo lectura)
Salida  : BASE/estados/revision_fraction_out.csv
Uso     : python revisar_fraction_out.py
"""
import os, time
import duckdb, pandas as pd

from config import BASE, DOWN  # rutas en config.py / config_local.py
TF = f"{DOWN}/total_flows/total_flows-20220306.csv000.gz"
t0 = time.time()

inv = pd.read_csv(os.path.join(BASE, "estados", "huecos_base_nacional.csv"))
falt = sorted(set(inv.loc[inv["tipo"] == "mes_sin_datos", "fips"].dropna().astype(int)))
rr = pd.read_csv(os.path.join(BASE, "estados", "redistribucion_resumen.csv"), dtype={"faltantes": str})
recep = {}
for _, f in rr.iterrows():
    for x in str(f["faltantes"]).split(","):
        if x.strip() and x.strip() != "nan":
            recep[int(x)] = int(f["receptor"])
estados = sorted({f // 1000 for f in falt})

con = duckdb.connect()
con.execute("SET threads = 8; SET memory_limit = '8GB';")
lista = ",".join(str(e) for e in estados)
tf = con.execute(f"""
    SELECT TRY_CAST(local_date AS DATE) AS fecha, TRY_CAST(county_code AS INTEGER) AS fips,
           TRY_CAST(fraction_out AS DOUBLE) AS f_out
    FROM read_csv('{TF}', header = true, all_varchar = true)
    WHERE country = 'US' AND CAST(floor(TRY_CAST(county_code AS INTEGER) / 1000) AS INTEGER) IN ({lista})
      AND TRY_CAST(local_date AS DATE) BETWEEN DATE '2020-01-01' AND DATE '2020-06-30'
""").df()
tf = tf.dropna(subset=["fecha", "fips", "f_out"])
tf["fecha"] = pd.to_datetime(tf["fecha"])
tf["mes"] = tf["fecha"].dt.strftime("%m")
print(f"total_flows: {len(tf):,} filas de {len(estados)} estados ({time.time()-t0:.0f} s)", flush=True)

dias_mes = {"01": 31, "02": 29, "03": 31, "04": 30, "05": 31, "06": 30}
tabla = tf.groupby(["fips", "mes"])["fecha"].nunique().unstack(fill_value=0).reindex(columns=list(dias_mes), fill_value=0)

def fila(f, rol):
    d = tabla.loc[f] if f in tabla.index else pd.Series(0, index=list(dias_mes))
    r = dict(fips=f, estado=f // 1000, rol=rol, receptor=recep.get(f))
    r.update({f"dias_{m}": int(d[m]) for m in dias_mes})
    r["dias_ene_may"] = int(sum(d[m] for m in ("01", "02", "03", "04", "05")))
    return r

filas = [fila(f, "faltante") for f in falt]
filas += [fila(r, "receptor") for r in sorted(set(recep.values()))]
res = pd.DataFrame(filas)
res["hueco_ene_abr"] = (res["dias_01"] < 31) | (res["dias_03"] < 31) | (res["dias_04"] < 30)

# control: resto de condados de los mismos estados
otros = [f for f in tabla.index if f not in set(falt) and f not in set(recep.values())]
ctrl = pd.DataFrame([fila(f, "control") for f in otros])
ctrl["hueco_ene_abr"] = (ctrl["dias_01"] < 31) | (ctrl["dias_03"] < 31) | (ctrl["dias_04"] < 30)

salida = os.path.join(BASE, "estados", "revision_fraction_out.csv")
pd.concat([res, ctrl], ignore_index=True).to_csv(salida, index=False)

pd.set_option("display.width", 200)
print("\n================ fraction_out en los condados sin datos (dias con dato por mes, 2020) ================")
print(res.drop(columns=["estado"]).to_string(index=False))
print(f"\nFaltantes con hueco en ene, mar o abr: {int(res.loc[res.rol == 'faltante', 'hueco_ene_abr'].sum())} de "
      f"{int((res.rol == 'faltante').sum())}")
print(f"Receptores con hueco en ene, mar o abr: {int(res.loc[res.rol == 'receptor', 'hueco_ene_abr'].sum())} de "
      f"{int((res.rol == 'receptor').sum())}")
print(f"Control (resto de condados de esos estados) con hueco en ene, mar o abr: "
      f"{int(ctrl['hueco_ene_abr'].sum())} de {len(ctrl)}")
print(f"\nGuardado: {salida} | {time.time()-t0:.0f} s")
