"""
Completa por REPARTO los condados sin datos que tienen un condado vecino de referencia (receptor) confiable.

Para cada receptor k, sus condados sin datos g (receptores_huecos.csv) y cada dia sin datos:
  1. viajes k -> j y j -> k (j otro condado): se reparten entre k y cada g segun la proporcion de febrero de 2020
     de esos pares (salidas y llegadas por separado);
  2. viajes entre k y g: se estiman como F(feb) x R(t), con R(t) = viajes del estado ese dia / promedio diario
     de febrero (pares sin condados involucrados);
  3. total_llegadas_a y total_salidas_a de k se reparten segun la proporcion de febrero de esos totales.
Solo se usan receptores "claros" y "posibles" con R2 >= --min_r2 y a <= --max_km (o <= --cerca_km); los demas
condados sin datos se completan con estimar_huecos.py y completar_latc.py.

Salida (no modifica la base original):
  BASE/estados/<AB>/fn_<AB>_redistribuido.parquet  filas que reemplazan a las listadas abajo (columna metodo = reparto)
  BASE/estados/<AB>/reemplazo_<AB>.csv            filas de la base (fecha, fips_a, fips_b) que se reemplazan
  BASE/estados/redistribucion_resumen.csv          una fila por receptor
Uso:
  python redistribuir_receptores.py                 (todos los estados)
  python redistribuir_receptores.py --estados CO
"""
import argparse
import os
import time

import duckdb
import numpy as np
import pandas as pd

from config import BASE  # rutas en config.py / config_local.py
from estados import ESTADOS

ap = argparse.ArgumentParser()
ap.add_argument("--estados", default="TODOS")
ap.add_argument("--clases", default="receptor claro,posible")
ap.add_argument("--min_r2", type=float, default=0.5, help="R2 minimo del receptor para aceptar un 'posible'")
ap.add_argument("--max_km", type=float, default=50.0, help="distancia maxima al receptor para aceptar un 'posible'")
ap.add_argument("--cerca_km", type=float, default=20.0,
                help="un 'posible' a esta distancia o menos se acepta aunque su R2 sea bajo (ciudad dentro de su condado)")
ap.add_argument("--excluir", default="51019,51095",
                help="faltantes que NO se reparten (receptor no confirmado por la validacion independiente; "
                     "revisar_excepciones_receptores.py, 14-12-2026: Bedford y James City, VA). Vacio = ninguno")
args = ap.parse_args()
t0 = time.time()
COLS = ["fecha", "fips_a", "county_name_a", "fips_b", "county_name_b",
        "llegadas_b_a", "total_llegadas_a", "salidas_a_b", "total_salidas_a"]
pref2ab = {int(v[0]): k for k, v in ESTADOS.items()}

rec = pd.read_csv(os.path.join(BASE, "estados", "receptores_huecos.csv"))
# borrar repartos anteriores de los estados procesados (si un estado queda sin receptores aceptados, no debe
# quedar un archivo viejo)
for AB in (rec["estado"].unique() if args.estados == "TODOS" else args.estados.upper().split(",")):
    for viejo in (f"fn_{AB}_redistribuido.parquet", f"reemplazo_{AB}.csv"):
        ruta = os.path.join(BASE, "estados", AB, viejo)
        if os.path.exists(ruta):
            os.remove(ruta)
rec = rec[rec["clase"].isin(args.clases.split(","))].copy()
# un "posible" solo se acepta si el ajuste es razonable y el receptor esta cerca; los demas quedan para el hibrido
# (las ciudades de Virginia quedan a 2-16 km del condado que las rodea; si ese condado es grande, su R2 sale bajo
#  por su propia variacion, no porque el receptor sea incorrecto)
confiable = ((rec["clase"] == "receptor claro")
             | ((rec["r2_receptor"] >= args.min_r2) & (rec["distancia_km"] <= args.max_km))
             | (rec["distancia_km"] <= args.cerca_km))
excluir = {int(x) for x in args.excluir.split(",") if x.strip()}
if excluir:
    print(f"Excluidos por indicacion (--excluir): {sorted(excluir)}")
    confiable &= ~rec["fips"].astype(int).isin(excluir)
excluidos = rec[~confiable]
rec = rec[confiable]
if len(excluidos):
    print("Posibles excluidos del reparto (se completan con el hibrido):")
    print(excluidos[["estado", "fips", "condado", "receptor_nombre", "r2_receptor", "distancia_km"]].to_string(index=False))
rec["receptor"] = rec["receptor"].astype(int)
rec["fips"] = rec["fips"].astype(int)
if args.estados != "TODOS":
    rec = rec[rec["estado"].isin(args.estados.upper().split(","))]
print(f"Receptores a repartir: {rec['receptor'].nunique()} (faltantes: {len(rec)}) | clases: {args.clases}", flush=True)

resumen = []
for AB, sub in rec.groupby("estado"):
    arch = os.path.join(BASE, "estados", AB, f"fn_{AB}_2019_2021.parquet")
    df = duckdb.sql(f"""SELECT {', '.join(COLS)} FROM '{arch}'
                        WHERE fecha BETWEEN DATE '2019-12-01' AND DATE '2020-05-31'""").df()
    df["fecha"] = pd.to_datetime(df["fecha"])
    df = df.dropna(subset=["fips_a", "fips_b"])
    df["fips_a"] = df["fips_a"].astype(int)
    df["fips_b"] = df["fips_b"].astype(int)
    nombres = pd.concat([df[["fips_a", "county_name_a"]].set_axis(["f", "n"], axis=1),
                         df[["fips_b", "county_name_b"]].set_axis(["f", "n"], axis=1)]).drop_duplicates("f").set_index("f")["n"]
    feb_m = df["fecha"].dt.to_period("M") == pd.Period("2020-02")
    dias_feb = df.loc[feb_m, "fecha"].nunique()
    Ff = df[feb_m & (df["fips_a"] != df["fips_b"])].groupby(["fips_a", "fips_b"])[["salidas_a_b", "llegadas_b_a"]].sum() / dias_feb
    Tf = df[feb_m].groupby(["fecha", "fips_a"])[["total_llegadas_a", "total_salidas_a"]].max().groupby("fips_a").mean()
    involucrados = set(sub["receptor"]) | set(sub["fips"])
    estable = ~df["fips_a"].isin(involucrados) & ~df["fips_b"].isin(involucrados) & (df["fips_a"] != df["fips_b"])
    S_dia = df[estable].groupby("fecha")["salidas_a_b"].sum()
    R = S_dia / S_dia[S_dia.index.to_period("M") == pd.Period("2020-02")].mean()

    def f_feb(a, b, col="salidas_a_b"):
        return float(Ff[col].get((a, b), 0.0))

    # grupos y dias del hueco de cada receptor
    grupos, dias_k = {}, {}
    dias_estado = set(df["fecha"].unique())
    meses_hueco = {pd.Period("2020-01"), pd.Period("2020-03"), pd.Period("2020-04"), pd.Period("2020-05")}
    for k, gk in sub.groupby("receptor"):
        gs = gk["fips"].tolist()
        grupos[k] = [k] + gs
        pres_g = set(df[df["fips_a"].isin(gs) | df["fips_b"].isin(gs)]["fecha"].unique())
        dias_k[k] = {d for d in dias_estado - pres_g if pd.Timestamp(d).to_period("M") in meses_hueco}

    def grupo(x, d):
        return grupos[x] if (x in grupos and d in dias_k[x]) else [x]

    # cada fila de un dia del hueco donde aparece un receptor se reparte entre (grupo del origen) x (grupo del
    # destino) segun la proporcion de febrero; asi un viaje entre dos receptores no se reparte dos veces
    nuevas, reemplazo = [], []
    activos = df["fecha"].isin(set().union(*dias_k.values())) & (df["fips_a"].isin(grupos) | df["fips_b"].isin(grupos))
    for r in df[activos & (df["fips_a"] != df["fips_b"])].itertuples(index=False):
        Ga, Gb = grupo(r.fips_a, r.fecha), grupo(r.fips_b, r.fecha)
        if len(Ga) == 1 and len(Gb) == 1:
            continue
        reemplazo.append((r.fecha, r.fips_a, r.fips_b))
        celdas = [(x, y) for x in Ga for y in Gb if x != y]
        ws = np.array([f_feb(x, y) for x, y in celdas])
        wl = np.array([f_feb(x, y, "llegadas_b_a") for x, y in celdas])
        base = np.array([1.0 if (x, y) == (r.fips_a, r.fips_b) else 0.0 for x, y in celdas])
        ws = ws / ws.sum() if ws.sum() > 0 else base
        wl = wl / wl.sum() if wl.sum() > 0 else base
        tl = np.array([Tf["total_llegadas_a"].get(x, 0.0) for x in Ga])
        ts = np.array([Tf["total_salidas_a"].get(x, 0.0) for x in Ga])
        tl = tl / tl.sum() if tl.sum() > 0 else np.eye(len(Ga))[0]
        ts = ts / ts.sum() if ts.sum() > 0 else np.eye(len(Ga))[0]
        for n, (x, y) in enumerate(celdas):
            i = Ga.index(x)
            nuevas.append((r.fecha, x, y, r.llegadas_b_a * wl[n], r.total_llegadas_a * tl[i],
                           r.salidas_a_b * ws[n], r.total_salidas_a * ts[i]))
    # viajes entre el receptor y sus condados sin datos: F(feb) x R(t)
    for k, G in grupos.items():
        for d in dias_k[k]:
            Rt = R.get(d, np.nan)
            Rt = float(Rt) if np.isfinite(Rt) else 1.0
            for a in G:
                for b in G:
                    if a != b and (f_feb(a, b) > 0 or f_feb(a, b, "llegadas_b_a") > 0):
                        nuevas.append((d, a, b, f_feb(a, b, "llegadas_b_a") * Rt, np.nan, f_feb(a, b) * Rt, np.nan))
        resumen.append(dict(estado=AB, receptor=k, receptor_nombre=nombres.get(k),
                            faltantes=", ".join(str(g) for g in G[1:]), dias=len(dias_k[k])))
    rem = pd.DataFrame(reemplazo, columns=["fecha", "fips_a", "fips_b"])
    rem["fecha"] = pd.to_datetime(rem["fecha"]).dt.date
    rem.to_csv(os.path.join(BASE, "estados", AB, f"reemplazo_{AB}.csv"), index=False)

    if not nuevas:
        continue
    out = pd.DataFrame(nuevas, columns=["fecha", "fips_a", "fips_b", "llegadas_b_a", "total_llegadas_a",
                                        "salidas_a_b", "total_salidas_a"])
    out = out.groupby(["fecha", "fips_a", "fips_b"], as_index=False).agg(
        llegadas_b_a=("llegadas_b_a", "sum"), total_llegadas_a=("total_llegadas_a", "max"),
        salidas_a_b=("salidas_a_b", "sum"), total_salidas_a=("total_salidas_a", "max"))
    out["county_name_a"] = out["fips_a"].map(nombres)
    out["county_name_b"] = out["fips_b"].map(nombres)
    out["metodo"] = "reparto"
    out["fecha"] = pd.to_datetime(out["fecha"]).dt.date
    out = out[COLS + ["metodo"]]
    salida = os.path.join(BASE, "estados", AB, f"fn_{AB}_redistribuido.parquet")
    con = duckdb.connect()
    con.register("out", out)
    con.execute(f"COPY out TO '{salida}' (FORMAT parquet)")
    print(f"{AB}: {len(out):,} filas -> {salida} ({time.time()-t0:.0f} s)", flush=True)

res = pd.DataFrame(resumen)
if len(res) == 0:
    res = pd.DataFrame(columns=["estado", "receptor", "receptor_nombre", "faltantes", "dias"])
ruta_res = os.path.join(BASE, "estados", "redistribucion_resumen.csv")
if args.estados != "TODOS" and os.path.exists(ruta_res):
    # se conservan las filas de los estados no procesados
    prev = pd.read_csv(ruta_res, dtype={"faltantes": str})
    res = pd.concat([prev[~prev["estado"].isin(args.estados.upper().split(","))], res], ignore_index=True)
res.to_csv(ruta_res, index=False)
print("\n================ RESUMEN DEL REPARTO ================")
print(res.to_string(index=False))
print(f"\nTiempo total: {time.time()-t0:.0f} s")
