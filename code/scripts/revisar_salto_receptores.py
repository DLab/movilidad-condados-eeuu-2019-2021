"""
Validacion de los receptores con total_flows: compara, para cada receptor, su fraction_out relativo a la mediana de
su estado en las dos semanas antes y despues del fin del periodo sin datos (21-abr a 5-may vs 6 a 20-may de 2020).
Control: el mismo cambio en los demas condados de esos estados. Los resultados se usan para ajustar el fraction_out
de los receptores en ese periodo.

Entrada : DOWN/total_flows/total_flows-20220306.csv000.gz (solo lectura)
Salida  : BASE/estados/revision_salto_receptores.csv
Uso     : python revisar_salto_receptores.py
"""
import os, time
import duckdb, numpy as np, pandas as pd

from config import BASE, DOWN  # rutas en config.py / config_local.py
TF = f"{DOWN}/total_flows/total_flows-20220306.csv000.gz"
t0 = time.time()

inv = pd.read_csv(os.path.join(BASE, "estados", "huecos_base_nacional.csv"))
falt = set(inv.loc[inv["tipo"] == "mes_sin_datos", "fips"].dropna().astype(int))
rr = pd.read_csv(os.path.join(BASE, "estados", "redistribucion_resumen.csv"), dtype={"faltantes": str})
grupos = {}
for _, f in rr.iterrows():
    grupos.setdefault(int(f["receptor"]), set()).update(
        int(x) for x in str(f["faltantes"]).split(",") if x.strip() and x.strip() != "nan")
receptores = set(grupos)
estados = sorted({f // 1000 for f in receptores})

con = duckdb.connect()
lista = ",".join(str(e) for e in estados)
tf = con.execute(f"""
    SELECT TRY_CAST(local_date AS DATE) AS fecha, TRY_CAST(county_code AS INTEGER) AS fips,
           TRY_CAST(fraction_out AS DOUBLE) AS f_out
    FROM read_csv('{TF}', header = true, all_varchar = true)
    WHERE country = 'US' AND CAST(floor(TRY_CAST(county_code AS INTEGER) / 1000) AS INTEGER) IN ({lista})
      AND TRY_CAST(local_date AS DATE) BETWEEN DATE '2020-04-21' AND DATE '2020-05-20'
""").df().dropna()
tf["fecha"] = pd.to_datetime(tf["fecha"])
tf = tf.groupby(["fecha", "fips"], as_index=False)["f_out"].mean()
tf["estado"] = tf["fips"] // 1000
# mediana del estado por dia, sin los condados del problema (faltantes y receptores)
limpio = tf[~tf["fips"].isin(falt | receptores)]
med = limpio.groupby(["estado", "fecha"])["f_out"].median().rename("mediana")
tf = tf.join(med, on=["estado", "fecha"])
tf["razon"] = tf["f_out"] / tf["mediana"]
corte = pd.Timestamp("2020-05-06")
tf["periodo"] = np.where(tf["fecha"] < corte, "antes", "despues")
r = tf.groupby(["fips", "periodo"])["razon"].mean().unstack()
r = r.dropna()
r["cambio"] = r["despues"] / r["antes"] - 1

ctrl = r[~r.index.isin(falt | receptores)]["cambio"]
q05, q50, q95 = ctrl.quantile([0.05, 0.5, 0.95])
rec = r[r.index.isin(receptores)].copy()
rec["percentil_en_control"] = [round((ctrl < c).mean() * 100, 1) for c in rec["cambio"]]
rec["faltantes"] = [",".join(str(x) for x in sorted(grupos[f])) for f in rec.index]
rec = rec.sort_values("cambio", ascending=False)

salida = os.path.join(BASE, "estados", "revision_salto_receptores.csv")
rec.to_csv(salida)
pd.set_option("display.width", 200)
print(f"total_flows 21-abr a 20-may 2020: {len(tf):,} filas, {len(estados)} estados ({time.time()-t0:.0f} s)")
print("\nrazon = fraction_out / mediana del estado; cambio = razon(6-20 may) / razon(21 abr-5 may) - 1")
print(rec[["antes", "despues", "cambio", "percentil_en_control", "faltantes"]].to_string(
    float_format=lambda x: f"{x:.3f}"))
print(f"\nControl ({len(ctrl)} condados sin hueco): cambio mediano {q50:+.1%} | percentil 5 {q05:+.1%} | percentil 95 {q95:+.1%}")
print(f"Receptores con cambio sobre el percentil 95 del control: {int((rec['cambio'] > q95).sum())} de {len(rec)}")
print(f"Cambio mediano de los receptores: {rec['cambio'].median():+.1%}")
print(f"\nGuardado: {salida}")
