"""
Completa los condados sin datos de 2020 en la base de viajes ENTRE estados, con el mismo criterio que las bases por
estado:

1. Condados CON receptor confiable (redistribucion_resumen.csv): reparto. Cada fila del receptor con un condado de
   otro estado, en los dias sin datos, se divide entre el receptor y sus condados sin datos segun la proporcion de
   febrero de 2020 de ese par (salidas y llegadas por separado). Si en febrero no hubo viajes con ese condado, se
   usa la proporcion de sus salidas totales a otros estados.
2. Condados SIN receptor: estimacion F_gx(t) = F_gx(feb) x R_s(t), con F_gx(feb) = promedio diario del par en
   febrero de 2020 y R_s(t) = viajes a/desde otros estados del resto del estado s el dia t / su promedio de febrero.
   Se excluyen dos condados con patron distinto (Aleutians West, 02016; Kalawao, 15005).

Dias sin datos: 1-31 ene y 1-mar a 4-may de 2020, en que el condado no aparece en la base.

Salida (no modifica la base original):
    BASE/entre_estados/fn_entre_estados_corregido_2019_2021.parquet   misma base + columna tipo
        (observado / reparto / estimado)
    BASE/entre_estados/correccion_entre_estados_resumen.csv           una fila por condado sin datos
Uso: python corregir_entre_estados.py [--memoria 64GB --hilos 8]
"""
import os, time, argparse
import duckdb, numpy as np, pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--memoria", default="64GB")
ap.add_argument("--hilos", type=int, default=8)
args = ap.parse_args()

from config import BASE  # rutas en config.py / config_local.py
DIR = os.path.join(BASE, "entre_estados", "")
ARCH = DIR + "fn_entre_estados_2019_2021.parquet"
OUT = DIR + "fn_entre_estados_corregido_2019_2021.parquet"
CORR = DIR + "correcciones_entre_estados.parquet"
EXCLUIR = {2016, 15005}
COLS = ["fecha", "fips_a", "county_name_a", "fips_b", "county_name_b",
        "llegadas_b_a", "total_llegadas_a", "salidas_a_b", "total_salidas_a"]
VAL = ["salidas_a_b", "llegadas_b_a"]
t0 = time.time()

inv = pd.read_csv(os.path.join(BASE, "estados", "huecos_base_nacional.csv"))
falt = sorted(set(inv.loc[inv["tipo"] == "mes_sin_datos", "fips"].dropna().astype(int)) - EXCLUIR)
rr = pd.read_csv(os.path.join(BASE, "estados", "redistribucion_resumen.csv"), dtype={"faltantes": str})
grupos = {}
for _, f in rr.iterrows():
    for x in str(f["faltantes"]).split(","):
        if x.strip() and x.strip() != "nan" and int(x) in falt:
            grupos.setdefault(int(f["receptor"]), []).append(int(x))
con_rec = {g for gs in grupos.values() for g in gs}
sin_rec = [g for g in falt if g not in con_rec]
receptores = sorted(grupos)
problema = set(falt) | set(receptores) | EXCLUIR
print(f"Faltantes: {len(con_rec)} con receptor ({len(receptores)} receptores), {len(sin_rec)} sin receptor; "
      f"excluidos {sorted(EXCLUIR)}", flush=True)

con = duckdb.connect()
con.execute(f"SET threads = {args.hilos}; SET memory_limit = '{args.memoria}'; SET preserve_insertion_order = false;")
TMP = os.path.join(BASE, "tmp_duckdb"); os.makedirs(TMP, exist_ok=True)
con.execute(f"SET temp_directory = '{TMP}'")
fus = pd.date_range("2020-01-01", "2020-01-31").append(pd.date_range("2020-03-01", "2020-05-04"))
F0, F1 = "DATE '2020-01-01'", "DATE '2020-05-04'"
en_fus = f"fecha BETWEEN {F0} AND {F1} AND month(fecha) <> 2"
lf = ",".join(map(str, falt))
lr = ",".join(map(str, receptores)) or "-1"

# ---------------------------------------------------------------- dias sin datos por condado
dias_nac = set(pd.to_datetime(con.execute(f"SELECT DISTINCT fecha FROM '{ARCH}' WHERE {en_fus}").df()["fecha"]))
pres = con.execute(f"""
    SELECT DISTINCT fecha, fips_a AS f FROM '{ARCH}' WHERE {en_fus} AND fips_a IN ({lf})
    UNION SELECT DISTINCT fecha, fips_b FROM '{ARCH}' WHERE {en_fus} AND fips_b IN ({lf})""").df()
pres["fecha"] = pd.to_datetime(pres["fecha"])
presentes = pres.groupby("f")["fecha"].apply(set).to_dict()
ausente = {g: sorted(d for d in fus if d in dias_nac and d not in presentes.get(g, set())) for g in falt}

# ---------------------------------------------------------------- febrero 2020 (promedio diario por par)
miembros = set(falt) | set(receptores)
lm = ",".join(map(str, sorted(miembros)))
feb = con.execute(f"""
    SELECT fips_a, fips_b, any_value(county_name_a) AS county_name_a, any_value(county_name_b) AS county_name_b,
           SUM(salidas_a_b) AS salidas_a_b, SUM(llegadas_b_a) AS llegadas_b_a,
           SUM(total_salidas_a) AS total_salidas_a, SUM(total_llegadas_a) AS total_llegadas_a, COUNT(*) AS n
    FROM '{ARCH}' WHERE fecha BETWEEN DATE '2020-02-01' AND DATE '2020-02-29' AND (fips_a IN ({lm}) OR fips_b IN ({lm}))
    GROUP BY 1, 2""").df()
nd = con.execute(f"SELECT COUNT(DISTINCT fecha) FROM '{ARCH}' WHERE fecha BETWEEN DATE '2020-02-01' AND DATE '2020-02-29'").fetchone()[0]
for c in VAL:
    feb[c] = feb[c] / nd
tot_feb = con.execute(f"""
    SELECT fips_a AS f, AVG(total_salidas_a) AS ts, AVG(total_llegadas_a) AS tl FROM (
      SELECT fecha, fips_a, MAX(total_salidas_a) AS total_salidas_a, MAX(total_llegadas_a) AS total_llegadas_a
      FROM '{ARCH}' WHERE fecha BETWEEN DATE '2020-02-01' AND DATE '2020-02-29' AND fips_a IN ({lm}) GROUP BY 1, 2)
    GROUP BY 1""").df().set_index("f")
fa = feb.set_index(["fips_a", "fips_b"])
sal_feb = feb.groupby("fips_a")["salidas_a_b"].sum()                 # salidas diarias a otros estados
nombre = pd.concat([feb[["fips_a", "county_name_a"]].set_axis(["f", "n"], axis=1),
                    feb[["fips_b", "county_name_b"]].set_axis(["f", "n"], axis=1)]).drop_duplicates("f").set_index("f")["n"]
print(f"Febrero 2020: {len(feb):,} pares con faltantes o receptores, {nd} dias ({time.time()-t0:.0f} s)", flush=True)

def pf(a, b, c):
    return fa[c].get((a, b), 0.0)

partes, quitar, resumen = [], [], []

def normalizar(W, respaldo):
    """W: (filas, miembros) pesos; filas sin peso usan el respaldo (vector por miembro) o todo al receptor."""
    s = W.sum(1, keepdims=True)
    rs = respaldo.sum()
    R = np.tile(respaldo / rs if rs > 0 else np.r_[1.0, np.zeros(W.shape[1] - 1)], (W.shape[0], 1))
    return np.where(s > 0, W / np.where(s > 0, s, 1), R)

# ---------------------------------------------------------------- 1. reparto (faltantes con receptor)
if receptores:
    rec = con.execute(f"""SELECT {', '.join(COLS)} FROM '{ARCH}'
                          WHERE {en_fus} AND (fips_a IN ({lr}) OR fips_b IN ({lr}))""").df()
    rec["fecha"] = pd.to_datetime(rec["fecha"])
    for r, gs in grupos.items():
        sub = rec[(rec["fips_a"] == r) | (rec["fips_b"] == r)].copy()
        aus_dia = sub["fecha"].map(lambda t: tuple(g for g in gs if t in set(ausente[g])))
        filas_r = 0
        for aus, bloque in sub.groupby(aus_dia):
            if not aus:
                continue
            ms = [r] + list(aus)
            quitar.append(bloque[["fecha", "fips_a", "fips_b"]])
            for lado_a in (True, False):
                # filas entre dos receptores (de estados distintos) se reparten aparte, una sola vez
                b = bloque[((bloque["fips_a"] == r) & ~bloque["fips_b"].isin(receptores)) if lado_a
                           else ((bloque["fips_b"] == r) & ~bloque["fips_a"].isin(receptores))]
                if b.empty:
                    continue
                x = (b["fips_b"] if lado_a else b["fips_a"]).to_numpy()
                nuevos = {}
                for c in VAL:
                    W = np.column_stack([
                        fa[c].reindex(pd.MultiIndex.from_arrays([np.full(len(x), k), x]) if lado_a
                                      else pd.MultiIndex.from_arrays([x, np.full(len(x), k)])).fillna(0).to_numpy()
                        for k in ms])
                    nuevos[c] = normalizar(W, np.array([sal_feb.get(k, 0.0) for k in ms])) * b[c].to_numpy()[:, None]
                wt = normalizar(np.array([[tot_feb["ts"].get(k, 0.0) for k in ms]]), np.ones(len(ms)))[0]
                wl = normalizar(np.array([[tot_feb["tl"].get(k, 0.0) for k in ms]]), np.ones(len(ms)))[0]
                for i, k in enumerate(ms):
                    d = pd.DataFrame({
                        "fecha": b["fecha"].to_numpy(),
                        "fips_a": k if lado_a else b["fips_a"].to_numpy(),
                        "county_name_a": nombre.get(k) if lado_a else b["county_name_a"].to_numpy(),
                        "fips_b": b["fips_b"].to_numpy() if lado_a else k,
                        "county_name_b": b["county_name_b"].to_numpy() if lado_a else nombre.get(k),
                        "llegadas_b_a": nuevos["llegadas_b_a"][:, i],
                        "total_llegadas_a": b["total_llegadas_a"].to_numpy() * (wl[i] if lado_a else 1.0),
                        "salidas_a_b": nuevos["salidas_a_b"][:, i],
                        "total_salidas_a": b["total_salidas_a"].to_numpy() * (wt[i] if lado_a else 1.0),
                        "tipo": "reparto"})
                    partes.append(d)
                filas_r += len(b)
        for g in gs:
            resumen.append(dict(fips=g, condado=nombre.get(g), metodo="reparto", receptor=r,
                                dias_sin_datos=len(ausente[g]), salidas_feb_diarias=round(sal_feb.get(g, 0.0), 1)))
        print(f"  reparto receptor {r} ({nombre.get(r)}) con {gs}: {filas_r:,} filas divididas", flush=True)

    # filas entre dos receptores de estados distintos : reparto conjunto.
    # Cada lado se divide entre su receptor y sus faltantes ausentes ese dia; el peso de cada combinacion
    # (k_a, k_b) es el viaje de febrero de ese par; si es cero para todas, el producto de los pesos de cada lado.
    cruz = rec[rec["fips_a"].isin(receptores) & rec["fips_b"].isin(receptores)]
    n_cruz = 0
    filas_cruz = []
    for _, row in cruz.iterrows():
        t, ra, rb = row["fecha"], int(row["fips_a"]), int(row["fips_b"])
        ma = [ra] + [g for g in grupos[ra] if t in set(ausente[g])]
        mb = [rb] + [g for g in grupos[rb] if t in set(ausente[g])]
        if len(ma) == 1 and len(mb) == 1:
            continue
        quitar.append(pd.DataFrame({"fecha": [t], "fips_a": [ra], "fips_b": [rb]}))
        nuevos = {}
        for c in VAL:
            W = np.array([[fa[c].get((ka, kb), 0.0) for kb in mb] for ka in ma])
            if W.sum() <= 0:
                W = np.outer([sal_feb.get(k, 0.0) + 1e-9 for k in ma], [sal_feb.get(k, 0.0) + 1e-9 for k in mb])
            nuevos[c] = row[c] * W / W.sum()
        wt = np.array([tot_feb["ts"].get(k, 0.0) for k in ma]); wt = wt / wt.sum() if wt.sum() > 0 else np.r_[1.0, np.zeros(len(ma) - 1)]
        wl = np.array([tot_feb["tl"].get(k, 0.0) for k in ma]); wl = wl / wl.sum() if wl.sum() > 0 else np.r_[1.0, np.zeros(len(ma) - 1)]
        # totales del origen: se dividen segun sus totales de febrero y luego entre los destinos (mismo total por origen)
        for i, ka in enumerate(ma):
            for j, kb in enumerate(mb):
                filas_cruz.append(dict(fecha=t, fips_a=ka, county_name_a=nombre.get(ka), fips_b=kb, county_name_b=nombre.get(kb),
                                       llegadas_b_a=nuevos["llegadas_b_a"][i, j], total_llegadas_a=row["total_llegadas_a"] * wl[i],
                                       salidas_a_b=nuevos["salidas_a_b"][i, j], total_salidas_a=row["total_salidas_a"] * wt[i],
                                       tipo="reparto"))
        n_cruz += 1
    if filas_cruz:
        partes.append(pd.DataFrame(filas_cruz))
    print(f"  filas entre dos receptores repartidas en conjunto: {n_cruz:,}", flush=True)

# ---------------------------------------------------------------- 2. estimacion (faltantes sin receptor)
if sin_rec:
    estados = sorted({g // 1000 for g in sin_rec})
    le = ",".join(map(str, estados))
    lp = ",".join(map(str, sorted(problema)))
    Rdf = con.execute(f"""
        SELECT fips_a // 1000 AS e, fecha, SUM(salidas_a_b) AS s FROM '{ARCH}'
        WHERE fips_a // 1000 IN ({le}) AND fips_a NOT IN ({lp})
          AND (({en_fus}) OR fecha BETWEEN DATE '2020-02-01' AND DATE '2020-02-29')
        GROUP BY 1, 2""").df()
    Rdf["fecha"] = pd.to_datetime(Rdf["fecha"])
    for g in sin_rec:
        e = g // 1000
        re_ = Rdf[Rdf["e"] == e].set_index("fecha")["s"]
        base_feb = re_[(re_.index >= "2020-02-01") & (re_.index <= "2020-02-29")].mean()
        pares = feb[(feb["fips_a"] == g) | (feb["fips_b"] == g)]
        # par entre dos estimados de estados distintos (p. ej. LaMoure ND <-> Oglala Lakota SD): se estima una
        # sola vez, desde el de menor FIPS, para no duplicarlo
        otro = np.where(pares["fips_a"] == g, pares["fips_b"], pares["fips_a"])
        pares = pares[~(pd.Series(otro, index=pares.index).isin(sin_rec) & (otro < g))].reset_index(drop=True)
        dias = pd.DatetimeIndex(ausente[g])
        if pares.empty or len(dias) == 0:
            resumen.append(dict(fips=g, condado=nombre.get(g), metodo="estimado", receptor=None,
                                dias_sin_datos=len(dias), salidas_feb_diarias=round(sal_feb.get(g, 0.0), 1), filas=0))
            continue
        R = (re_.reindex(dias) / base_feb).to_numpy() if base_feb and base_feb > 0 else np.ones(len(dias))
        R = np.where(np.isfinite(R), R, 1.0)
        P, D = len(pares), len(dias)
        rep = pares.loc[np.tile(np.arange(P), D)].reset_index(drop=True)
        Rv = np.repeat(R, P)
        lado_a = (rep["fips_a"] == g).to_numpy()
        partes.append(pd.DataFrame({
            "fecha": np.repeat(dias.to_numpy(), P), "fips_a": rep["fips_a"].to_numpy(),
            "county_name_a": rep["county_name_a"].to_numpy(), "fips_b": rep["fips_b"].to_numpy(),
            "county_name_b": rep["county_name_b"].to_numpy(), "llegadas_b_a": rep["llegadas_b_a"].to_numpy() * Rv,
            "total_llegadas_a": np.where(lado_a, tot_feb["tl"].get(g, np.nan) * Rv, np.nan),
            "salidas_a_b": rep["salidas_a_b"].to_numpy() * Rv,
            "total_salidas_a": np.where(lado_a, tot_feb["ts"].get(g, np.nan) * Rv, np.nan),
            "tipo": "estimado"}))
        resumen.append(dict(fips=g, condado=nombre.get(g), metodo="estimado", receptor=None,
                            dias_sin_datos=D, salidas_feb_diarias=round(sal_feb.get(g, 0.0), 1), filas=P * D))
    print(f"  estimados: {len(sin_rec)} condados ({time.time()-t0:.0f} s)", flush=True)

# ---------------------------------------------------------------- escribir
corr = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=COLS + ["tipo"])
corr["fecha"] = pd.to_datetime(corr["fecha"]).dt.date
q = pd.concat(quitar, ignore_index=True) if quitar else pd.DataFrame(columns=["fecha", "fips_a", "fips_b"])
q["fecha"] = pd.to_datetime(q["fecha"]).dt.date
con.register("corr_df", corr)
QUI = DIR + "quitar_entre_estados.parquet"
con.register("quitar_mem", q.drop_duplicates())
con.execute(f"COPY quitar_mem TO '{QUI}' (FORMAT parquet)")
con.execute(f"COPY corr_df TO '{CORR}' (FORMAT parquet)")
con.unregister("corr_df"); con.unregister("quitar_mem")
del corr, q, partes, quitar
# los totales de condados de otros estados en filas estimadas se toman de sus filas observadas del dia
con.execute(f"""
    COPY (
      SELECT o.*, 'observado' AS tipo FROM '{ARCH}' o
      WHERE NOT EXISTS (SELECT 1 FROM '{QUI}' q WHERE q.fecha = o.fecha AND q.fips_a = o.fips_a AND q.fips_b = o.fips_b)
      UNION ALL
      SELECT c.fecha, c.fips_a, c.county_name_a, c.fips_b, c.county_name_b, c.llegadas_b_a::BIGINT,
             COALESCE(c.total_llegadas_a, t.tl)::BIGINT, c.salidas_a_b::BIGINT, COALESCE(c.total_salidas_a, t.ts)::BIGINT, c.tipo
      FROM '{CORR}' c LEFT JOIN (
        SELECT fecha, fips_a, MAX(total_llegadas_a) AS tl, MAX(total_salidas_a) AS ts FROM '{ARCH}'
        WHERE {en_fus} GROUP BY 1, 2) t ON t.fecha = c.fecha AND t.fips_a = c.fips_a
    ) TO '{OUT}' (FORMAT parquet, COMPRESSION zstd)""")
res = pd.DataFrame(resumen)
res.to_csv(DIR + "correccion_entre_estados_resumen.csv", index=False)

chk = con.execute(f"""SELECT tipo, COUNT(*), SUM(salidas_a_b) FROM '{OUT}' WHERE {en_fus} GROUP BY 1 ORDER BY 1""").fetchall()
dup = con.execute(f"SELECT COUNT(*) FROM (SELECT fecha, fips_a, fips_b FROM '{OUT}' WHERE {en_fus} GROUP BY 1, 2, 3 HAVING COUNT(*) > 1)").fetchone()[0]
antes = con.execute(f"SELECT SUM(salidas_a_b) FROM '{ARCH}' WHERE {en_fus}").fetchone()[0]
despues = sum(c[2] for c in chk)
print("\n================ CORRECCION DE LA BASE ENTRE ESTADOS ================")
pd.set_option("display.width", 200)
print(res.to_string(index=False))
print("\nDias sin datos (ene y 1-mar a 4-may 2020) en la base corregida:")
for tipo, n, s in chk:
    print(f"  {tipo:<10} {n:>12,} filas | {s:>14,.0f} viajes")
print(f"Viajes en dias sin datos: original {antes:,.0f} -> corregida {despues:,.0f} ({despues / antes - 1:+.2%}; "
      f"el reparto conserva el total, los estimados lo aumentan)")
print(f"Filas duplicadas (fecha, origen, destino) en dias sin datos: {dup}")
print(f"\nGuardado: {OUT} ({os.path.getsize(OUT)/1e6:.0f} MB) | {time.time()-t0:.0f} s")
