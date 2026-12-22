"""
Estimacion de los huecos de flow_network con el metodo hibrido (etapa 9 de la curacion).

Hueco = racha de dias en que un condado no aparece en la base y que cubre al menos un mes
calendario completo (misma regla que od_modelos_estado.py). Ej.: un condado sin datos en ene y
mar-abr de 2020.

Metodo hibrido (validado con validar_estimador_cmi.py):
    F_ab(t) = F_ab(ref) x R_s(t) x rel_k(mes)
      F_ab(ref) flujo diario promedio del par en el mes de referencia (dias sin fila = 0)
      R_s(t)    flujos del dia t / flujos diarios promedio del mes de referencia, sumando
                los pares del estado entre condados SIN hueco (da el tamano de la caida y el
                patron dia a dia)
      rel_k     c_k / promedio de c en los condados sin hueco del estado (ponderado por sus
                salidas en el mes de referencia); c_k = (1 - sip_k(mes)) / (1 - sip_k(ref)).
                k = condado de ORIGEN del viaje (a para salidas a->b, b para llegadas b->a).
                Sin cmi en alguno de los dos meses: rel = 1.
Mes de referencia: --ref (2020-02) para huecos entre ene y may de 2020; para otros huecos,
el mes mas cercano anterior (o posterior) sin hueco en que el condado tiene datos.

Salida (no modifica la base original):
    BASE/estados/<AB>/fn_<AB>_estimados.parquet   mismas columnas que la base + metodo, mes_ref
    BASE/estados/huecos_estimados_resumen.csv     una fila por condado y racha

Uso (en el servidor, con el entorno activado):
    python estimar_huecos.py                 (todos los estados con huecos)
    python estimar_huecos.py --estados CO    (uno o varios, separados por coma)
"""
import argparse
import glob
import os
import subprocess
import time

import duckdb
import numpy as np
import pandas as pd

from config import BASE  # rutas en config.py / config_local.py

ap = argparse.ArgumentParser()
ap.add_argument("--estados", default="TODOS")
ap.add_argument("--ref", default="2020-02", help="mes de referencia para los huecos de ene-may 2020")
args = ap.parse_args()
t0 = time.time()

COLS = ["fecha", "fips_a", "county_name_a", "fips_b", "county_name_b",
        "llegadas_b_a", "total_llegadas_a", "salidas_a_b", "total_salidas_a"]
archivos = sorted(glob.glob(os.path.join(BASE, "estados", "*", "fn_*_2019_2021.parquet")))
if args.estados != "TODOS":
    pedidos = set(args.estados.upper().split(","))
    archivos = [f for f in archivos if os.path.basename(os.path.dirname(f)) in pedidos]

fechas = pd.date_range("2019-01-01", "2021-12-31", freq="D")
meses = fechas.to_period("M")
T = len(fechas)

# ---------------------------------------------------------------- sip mensual (cmi, MariaDB, solo lectura)
_sql = ("SELECT county_fips_code, DATE_FORMAT(ref_dt,'%Y-%m'), AVG(sheltered_in_place) "
        "FROM cmi GROUP BY 1, 2;")
try:
    _out = subprocess.run(["mariadb", "cuebiq", "-N", "-B", "-e", _sql],
                          capture_output=True, text=True, check=True).stdout
    sip = pd.DataFrame([l.split("\t") for l in _out.strip().splitlines()], columns=["fips", "mes", "sip"])
    sip["fips"] = sip["fips"].astype(int)
    sip["sip"] = pd.to_numeric(sip["sip"], errors="coerce")
    sip = sip.groupby(["fips", "mes"])["sip"].mean().unstack()
    print(f"cmi: {len(sip)} condados ({time.time()-t0:.0f} s)", flush=True)
except Exception as e:
    print(f"AVISO: no se pudo leer cmi ({e}); se usa solo el cambio del estado (rel = 1).", flush=True)
    sip = pd.DataFrame()


def c_factor(fips, mes, ref):
    """(1 - sip_mes) / (1 - sip_ref) por condado; NaN si falta cmi."""
    if mes not in sip or ref not in sip:
        return pd.Series(np.nan, index=fips)
    return pd.Series(fips, index=fips).map((1 - sip[mes]) / (1 - sip[ref]))


def rachas_hueco(cond_pres, nacional):
    """Mascara (T, N) de dias en hueco: racha sin el condado que cubre un mes completo."""
    N = cond_pres.shape[1]
    falt = np.zeros((T, N), bool)
    for i in range(N):
        t = 0
        while t < T:
            if cond_pres[t, i] or nacional[t]:
                t += 1
                continue
            u = t
            while u < T and not cond_pres[u, i]:
                u += 1
            r = meses[t:u]
            if any((r == mm).sum() == (meses == mm).sum() for mm in r.unique()):
                falt[t:u, i] = True
            t = u
    return falt


resumen = []
for arch in archivos:
    AB = os.path.basename(os.path.dirname(arch))
    df = duckdb.sql(f"SELECT {', '.join(COLS)} FROM '{arch}'").df()
    df = df.dropna(subset=["fecha", "fips_a", "fips_b"])
    if df.empty:                                                     # p. ej. DC: sin flujos dentro del estado
        print(f"{AB}: sin filas, se omite", flush=True)
        continue
    df["fips_a"] = df["fips_a"].astype(int)
    df["fips_b"] = df["fips_b"].astype(int)
    df["fecha"] = pd.to_datetime(df["fecha"])
    fips = np.unique(np.concatenate([df["fips_a"].to_numpy(), df["fips_b"].to_numpy()]))
    N = len(fips)
    idx = {f: k for k, f in enumerate(fips)}
    ti = (df["fecha"] - fechas[0]).dt.days.to_numpy()
    cond_pres = np.zeros((T, N), bool)
    cond_pres[ti, df["fips_a"].map(idx).to_numpy()] = True
    cond_pres[ti, df["fips_b"].map(idx).to_numpy()] = True
    nacional = ~cond_pres.any(1)
    falt = rachas_hueco(cond_pres, nacional)
    if not falt.any():
        continue

    nombres = pd.concat([df[["fips_a", "county_name_a"]].set_axis(["f", "n"], axis=1),
                         df[["fips_b", "county_name_b"]].set_axis(["f", "n"], axis=1)]
                        ).drop_duplicates("f").set_index("f")["n"]
    con_hueco = set(fips[falt.any(0)])
    estable = ~df["fips_a"].isin(con_hueco) & ~df["fips_b"].isin(con_hueco)
    # flujo diario del estado entre condados sin hueco (para R_s)
    S_dia = df[estable].groupby("fecha")["salidas_a_b"].sum().reindex(fechas)
    df["mes"] = df["fecha"].dt.to_period("M")
    dias_mes = df.groupby("mes")["fecha"].nunique()
    salidas_ref_cond = {}

    filas = []
    for i in np.where(falt.any(0))[0]:
        g = fips[i]
        # rachas contiguas del condado
        tt = np.where(falt[:, i])[0]
        cortes = np.where(np.diff(tt) > 1)[0]
        for bloque in np.split(tt, cortes + 1):
            d0, d1 = fechas[bloque[0]], fechas[bloque[-1]]
            # mes de referencia
            en_2020 = d0 >= pd.Timestamp("2020-01-01") and d1 <= pd.Timestamp("2020-05-31")
            ref = pd.Period(args.ref) if en_2020 else None
            if ref is not None and (falt[meses == ref, i].any() or not cond_pres[meses == ref, i].any()):
                ref = None                                           # el mes de referencia tambien es hueco (Aleutians West)
            if ref is None:
                limpio = [mm for mm in meses.unique()
                          if not falt[meses == mm, i].any() and cond_pres[meses == mm, i].any()]
                antes = [mm for mm in limpio if mm < d0.to_period("M")]
                despues = [mm for mm in limpio if mm > d1.to_period("M")]
                ref = antes[-1] if antes else (despues[0] if despues else None)
            if ref is None:
                resumen.append(dict(estado=AB, fips=g, condado=nombres.get(g), desde=d0.date(), hasta=d1.date(),
                                    dias=len(bloque), mes_ref=None, filas=0, nota="sin mes de referencia"))
                continue
            refs = str(ref)
            base_ref = df[(df["mes"] == ref) & ((df["fips_a"] == g) | (df["fips_b"] == g))]
            if base_ref.empty:
                resumen.append(dict(estado=AB, fips=g, condado=nombres.get(g), desde=d0.date(), hasta=d1.date(),
                                    dias=len(bloque), mes_ref=refs, filas=0, nota="sin datos en el mes de referencia"))
                continue
            nd = dias_mes.get(ref, 1)
            F = base_ref.groupby(["fips_a", "fips_b"]).agg(
                s=("salidas_a_b", "sum"), l=("llegadas_b_a", "sum"),
                tl=("total_llegadas_a", "mean"), ts=("total_salidas_a", "mean")).reset_index()
            F["s"] /= nd
            F["l"] /= nd
            S_ref = S_dia[meses == ref].mean()
            # peso de cada condado sin hueco = sus salidas en el mes de referencia
            if refs not in salidas_ref_cond:
                salidas_ref_cond[refs] = df[estable & (df["mes"] == ref)].groupby("fips_a")["salidas_a_b"].sum()
            w = salidas_ref_cond[refs]
            for t in bloque:
                dia = fechas[t]
                R = S_dia.iloc[t] / S_ref if S_ref > 0 else np.nan
                if not np.isfinite(R):
                    R = 1.0
                mes = str(dia.to_period("M"))
                cw = c_factor(w.index.to_numpy(), mes, refs)
                okw = cw.notna().to_numpy()
                c_media = (w[okw] * cw[okw]).sum() / w[okw].sum() if okw.any() and w[okw].sum() > 0 else np.nan
                ca = c_factor(F["fips_a"].to_numpy(), mes, refs).to_numpy() / c_media
                cb = c_factor(F["fips_b"].to_numpy(), mes, refs).to_numpy() / c_media
                ca = np.where(np.isfinite(ca), ca, 1.0)
                cb = np.where(np.isfinite(cb), cb, 1.0)
                es_g = (F["fips_a"] == g).to_numpy()
                filas.append(pd.DataFrame({
                    "fecha": dia, "fips_a": F["fips_a"], "fips_b": F["fips_b"],
                    "llegadas_b_a": F["l"] * R * cb,
                    "total_llegadas_a": np.where(es_g, F["tl"] * R * ca, np.nan),
                    "salidas_a_b": F["s"] * R * ca,
                    "total_salidas_a": np.where(es_g, F["ts"] * R * ca, np.nan),
                    "mes_ref": refs}))
            resumen.append(dict(estado=AB, fips=g, condado=nombres.get(g), desde=d0.date(), hasta=d1.date(),
                                dias=len(bloque), mes_ref=refs, filas=len(F) * len(bloque), nota=""))

    if not filas:
        continue
    est = pd.concat(filas, ignore_index=True)
    # un par puede salir dos veces si sus dos condados tienen hueco el mismo dia: se promedia
    est = est.groupby(["fecha", "fips_a", "fips_b", "mes_ref"], as_index=False).mean()
    est["county_name_a"] = est["fips_a"].map(nombres)
    est["county_name_b"] = est["fips_b"].map(nombres)
    est["metodo"] = "hibrido"
    est["fecha"] = est["fecha"].dt.date
    est = est[COLS + ["metodo", "mes_ref"]]
    salida = os.path.join(BASE, "estados", AB, f"fn_{AB}_estimados.parquet")
    con = duckdb.connect()
    con.register("est", est)
    con.execute(f"COPY est TO '{salida}' (FORMAT parquet)")
    print(f"{AB}: {len(con_hueco)} condados con hueco | {len(est):,} filas estimadas -> {salida} "
          f"({time.time()-t0:.0f} s)", flush=True)

res = pd.DataFrame(resumen)
out = os.path.join(BASE, "estados", "huecos_estimados_resumen.csv")
res.to_csv(out, index=False)
print("\n================ RESUMEN DE LA ESTIMACION ================")
if len(res):
    print(res.to_string(index=False, max_rows=80))
print(f"\nGuardado: {out}")
print(f"Tiempo total: {time.time()-t0:.0f} s")
