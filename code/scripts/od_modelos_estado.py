"""
Tensores OD diarios de un estado (2019-2021) con cuatro modelos de movilidad.
Generaliza od_ny_modelos.py: misma metodologia, cualquier estado (--estado).

Uso     : python od_modelos_estado.py --estado CT
          python od_modelos_estado.py --estado CO --con_estimados   (huecos completados; salida *_con_estimados.npz)
          python od_modelos_estado.py --estado CO --con_reparto     (condados sin datos separados; *_con_reparto.npz)
          python od_modelos_estado.py --estado VA --con_reparto --con_estimados
          python od_modelos_estado.py --estado VA --con_reparto --con_estimados --metodo latc
                    (huecos sin receptor completados con LATC, completar_latc.py; *_con_estimados_latc.npz)
                    (reparto donde hay receptor confiable; hibrido para el resto; *_con_reparto_con_estimados.npz)
Entrada : BASE/estados/<AB>/fn_<AB>_2019_2021.parquet   (construir_base_estado.py)
          BASE/geo/2020_Gaz_counties_national.txt       (coordenadas del Censo)
Salida  : BASE/estados/<AB>/od_<AB>_modelos.npz         tensores (dias, N, N)
          BASE/estados/<AB>/condados_<AB>.csv           indice -> FIPS, nombre
Memoria : unos 8 x dias x N^2 bytes por tensor; con N ~ 250 (Texas) son ~0,5 GB por tensor.

Modelos
  A) Replica de la version previa del laboratorio (aux_fun.py, version final 2023), con m0 = salidas a->b y
     m1 = llegadas desde b a a (fila a,b):
       OO_N : P_ab ~ m1 / (m0 + m1)
       OPS_N: P_ab ~ m1 / (m0 + s_ab + m1), s_ab = suma de salidas de a hacia los
              condados dentro de una elipse entre a y b (en grados lat/lng, eje mayor
              en latitud, semieje menor = semieje mayor / 5). Diagonal: formula OO.
     Relleno: interpolacion lineal por par dentro de cada mes; pares sin datos = 0.
     Excepcion (huecos, ver inventario_huecos.py): si un condado no tiene NINGUN dato en una
     racha de dias que cubre al menos un mes calendario completo, esos dias quedan como
     FALTANTES (NaN), no como cero ni interpolados. Ejemplo: un condado sin datos
     en ene y mar-abr de 2020. Se guarda la mascara 'faltante' (dias, N) en el npz.
  B) Formulacion de Liu y Yan (2020), con oportunidades por condado
     m_j = total de llegadas al condado j ese dia:
       OO_LY : P_ij ~ m_j / (m_i + m_j)
       OPS_LY: P_ij ~ m_j / (m_i + s_ij + m_j), s_ij = suma de m_k de los condados
               k != i, j a menor distancia de i que j (circulo de radio d_ij).
Todas las matrices guardadas para el SEIR tienen diagonal 0 y filas que suman 1.
Las versiones previas con diagonal (como sus pickles) se guardan aparte para validar.
"""
import os, sys, time, argparse
import numpy as np, pandas as pd, duckdb
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from estados import estado

ap = argparse.ArgumentParser(); ap.add_argument("--estado", required=True)
ap.add_argument("--con_estimados", action="store_true",
                help="completar los huecos con BASE/estados/<AB>/fn_<AB>_estimados.parquet (estimar_huecos.py)")
ap.add_argument("--metodo", default="hibrido", choices=["hibrido", "latc"],
                help="con --con_estimados: hibrido (fn_<AB>_estimados.parquet) o latc (fn_<AB>_estimados_latc.parquet)")
ap.add_argument("--con_reparto", action="store_true",
                help="separar los condados sin datos en 2020 (redistribuir_receptores.py) antes de estimar")
args = ap.parse_args()
AB, PREF, NOMBRE = estado(args.estado)
from config import BASE  # rutas en config.py / config_local.py
DIR = os.path.join(BASE, "estados", AB, "")
SRC = DIR + f"fn_{AB}_2019_2021.parquet"
GEO = BASE + "geo/2020_Gaz_counties_national.txt"
EST = DIR + (f"fn_{AB}_estimados_latc.parquet" if args.metodo == "latc" else f"fn_{AB}_estimados.parquet")
REP = DIR + f"fn_{AB}_redistribuido.parquet"
REM = DIR + f"reemplazo_{AB}.csv"
sufijo = (("_con_reparto" if args.con_reparto else "") + ("_con_estimados" if args.con_estimados else "")
          + ("_latc" if args.con_estimados and args.metodo == "latc" else ""))
OUT = DIR + f"od_{AB}_modelos{sufijo}.npz"
print(f"{NOMBRE} ({AB})", flush=True)
t0 = time.time()

# ---------------------------------------------------------------- datos
df = duckdb.sql(f"SELECT * FROM '{SRC}'").df()
df["fecha"] = pd.to_datetime(df["fecha"])
fechas = pd.date_range("2019-01-01", "2021-12-31", freq="D")
T = len(fechas)
if args.con_reparto and os.path.exists(REP):
    rem = pd.read_csv(REM, parse_dates=["fecha"])
    clave = pd.MultiIndex.from_frame(df[["fecha", "fips_a", "fips_b"]])
    quitar = clave.isin(pd.MultiIndex.from_frame(rem[["fecha", "fips_a", "fips_b"]]))
    rep = duckdb.sql(f"SELECT * FROM '{REP}'").df()
    rep["fecha"] = pd.to_datetime(rep["fecha"])
    df = pd.concat([df[~quitar], rep[df.columns]], ignore_index=True)
    df = df.groupby(["fecha", "fips_a", "fips_b"], as_index=False).agg(
        {"county_name_a": "first", "county_name_b": "first", "llegadas_b_a": "sum", "total_llegadas_a": "max",
         "salidas_a_b": "sum", "total_salidas_a": "max"})[df.columns]
    print(f"Reparto de condados sin datos: {int(quitar.sum()):,} filas reemplazadas por {len(rep):,} ({REP})", flush=True)
elif args.con_reparto:
    print("Sin archivo de reparto para este estado: se usa la base tal cual", flush=True)
est = None
if args.con_estimados:
    if not os.path.exists(EST):
        raise SystemExit(f"No existe {EST}. Correr antes estimar_huecos.py --estados {AB}"
                         + (f" y completar_latc.py --estados {AB}" if args.metodo == "latc" else ""))
    est = duckdb.sql(f"SELECT * FROM '{EST}'").df()
    est["fecha"] = pd.to_datetime(est["fecha"])
    if args.con_reparto and os.path.exists(REP):
        # los faltantes ya separados por el reparto no se estiman (si no, se contarian dos veces)
        resu = pd.read_csv(os.path.join(BASE, "estados", "redistribucion_resumen.csv"), dtype={"faltantes": str})
        rep_falt = {int(x) for f in resu.loc[resu["estado"] == AB, "faltantes"].dropna() for x in f.split(",")}
        antes = len(est)
        est = est[~est["fips_a"].isin(rep_falt) & ~est["fips_b"].isin(rep_falt)]
        print(f"Estimados descartados por estar cubiertos por el reparto: {antes - len(est):,} (condados {sorted(rep_falt)})", flush=True)
    print(f"Estimados (metodo {args.metodo}): {len(est):,} filas de {EST}", flush=True)
    df = pd.concat([df, est[df.columns]], ignore_index=True)

nom = pd.concat([df[["fips_a", "county_name_a"]].set_axis(["fips", "nombre"], axis=1),
                 df[["fips_b", "county_name_b"]].set_axis(["fips", "nombre"], axis=1)]
                ).drop_duplicates("fips").sort_values("fips").reset_index(drop=True)
fips = nom["fips"].to_numpy()
N = len(fips)
idx = {f: k for k, f in enumerate(fips)}
nom.rename_axis("indice").to_csv(DIR + f"condados_{AB}.csv")

ti = (df["fecha"] - fechas[0]).dt.days.to_numpy()
a = df["fips_a"].map(idx).to_numpy()
b = df["fips_b"].map(idx).to_numpy()
dups = int(df.duplicated(["fecha", "fips_a", "fips_b"]).sum())
print(f"Datos: {len(df):,} filas | {N} condados | {T} dias | duplicados: {dups}", flush=True)

dep = np.zeros((T, N, N)); arr_ba = np.zeros((T, N, N)); pres = np.zeros((T, N, N), bool)
np.add.at(dep, (ti, a, b), df["salidas_a_b"].fillna(0).to_numpy(float))      # m0: a -> b
np.add.at(arr_ba, (ti, a, b), df["llegadas_b_a"].fillna(0).to_numpy(float))  # m1: b -> a
pres[ti, a, b] = True

m = np.full((T, N), np.nan)                                                  # oportunidades
g = df.groupby(["fecha", "fips_a"], as_index=False)["total_llegadas_a"].max()
m[(g["fecha"] - fechas[0]).dt.days.to_numpy(), g["fips_a"].map(idx).to_numpy()] = g["total_llegadas_a"]

# ---------------------------------------------------------------- huecos: condado sin datos un mes completo
dias_sin_datos = [str(fechas[t].date()) for t in range(T) if not pres[t].any()]
nacional = np.array([not pres[t].any() for t in range(T)])          # dias sin datos en todo el estado
cond_pres = pres.any(2) | pres.any(1)                                # (T, N): el condado aparece ese dia
meses = fechas.to_period("M")
faltante = np.zeros((T, N), bool)
for i in range(N):
    t = 0
    while t < T:
        if cond_pres[t, i] or nacional[t]:
            t += 1
            continue
        u = t                                                        # racha de dias sin el condado
        while u < T and not cond_pres[u, i]:
            u += 1
        racha = meses[t:u]
        # la racha cubre un mes completo si algun mes aparece con todos sus dias
        completos = [mm for mm in racha.unique() if (racha == mm).sum() == (meses == mm).sum()]
        if completos:
            faltante[t:u, i] = True
        t = u
falt_par = faltante[:, :, None] | faltante[:, None, :]
estimado = np.zeros((T, N), bool)                                    # condado-dia completado con estimados
if est is not None:
    obs_cp = np.zeros((T, N), bool)
    dfo = df.iloc[:len(df) - len(est)]
    to = (dfo["fecha"] - fechas[0]).dt.days.to_numpy()
    obs_cp[to, dfo["fips_a"].map(idx).to_numpy()] = True
    obs_cp[to, dfo["fips_b"].map(idx).to_numpy()] = True
    te = (est["fecha"] - fechas[0]).dt.days.to_numpy()
    estimado[te, est["fips_a"].map(idx).to_numpy()] = True
    estimado[te, est["fips_b"].map(idx).to_numpy()] = True
    estimado &= ~obs_cp
    print(f"Condado-dia completados con estimados: {int(estimado.sum())}", flush=True)               # (T, N, N): par con un condado faltante

# ---------------------------------------------------------------- relleno (como la version previa del laboratorio, salvo huecos)
def interpolar_mensual(X, presente):
    Y = X.reshape(T, N * N).copy()
    Y[~presente.reshape(T, N * N)] = np.nan
    out = np.zeros_like(Y)
    for mes in meses.unique():
        s = np.asarray(meses == mes)
        out[s] = pd.DataFrame(Y[s]).interpolate(axis=0, limit_direction="both").fillna(0).to_numpy()
    out = out.reshape(T, N, N)
    out[falt_par] = np.nan                                           # huecos: faltante, no cero
    return out

dep = interpolar_mensual(dep, pres)
arr_ba = interpolar_mensual(arr_ba, pres)
m[faltante] = np.nan
m = pd.DataFrame(m).interpolate(axis=0, limit_direction="both").to_numpy()
m = np.where(np.isnan(m), np.nanmedian(m, axis=0)[None, :], m)
m[faltante] = np.nan                                                 # no interpolar a traves del hueco
print(f"Dias sin datos (rellenados por interpolacion): {dias_sin_datos}", flush=True)
if faltante.any():
    print("Huecos (condado sin datos al menos un mes completo) -> quedan como FALTANTES (NaN):", flush=True)
    for i in np.where(faltante.any(0))[0]:
        f = fechas[faltante[:, i]]
        tramos, ini = [], f[0]
        for k in range(1, len(f) + 1):
            if k == len(f) or (f[k] - f[k - 1]).days > 1:
                tramos.append(f"{ini.date()} a {f[k - 1].date()}")
                if k < len(f):
                    ini = f[k]
        print(f"  {fips[i]} {nom['nombre'][i]}: {faltante[:, i].sum()} dias ({'; '.join(tramos)})", flush=True)
else:
    print("Huecos de meses completos: ninguno", flush=True)

# ---------------------------------------------------------------- geografia
geo = pd.read_csv(GEO, sep="\t", dtype={"GEOID": str})
geo.columns = geo.columns.str.strip()
geo["fips"] = geo["GEOID"].astype(int)
geo = geo.set_index("fips")
# Valdez-Cordova (AK, 2261) se dividio en 2019 en Chugach (2063) y Copper River (2066)
# y no esta en el Gazetteer 2020: se le asigna el promedio de las coordenadas de ambos.
if 2261 in fips and 2261 not in geo.index and {2063, 2066} <= set(geo.index):
    geo.loc[2261] = geo.loc[[2063, 2066]].mean(numeric_only=True)
    print("Valdez-Cordova (2261): coordenadas = promedio de Chugach y Copper River", flush=True)
geo = geo.loc[fips]
lat, lng = geo["INTPTLAT"].to_numpy(float), geo["INTPTLONG"].to_numpy(float)

R = 6371.0
la, lo = np.radians(lat), np.radians(lng)
dist = 2 * R * np.arcsin(np.sqrt(np.sin((la[:, None] - la[None, :]) / 2) ** 2 +
       np.cos(la[:, None]) * np.cos(la[None, :]) * np.sin((lo[:, None] - lo[None, :]) / 2) ** 2))

# Elipse de la version previa del laboratorio: E[a, b, k] = True si k esta dentro de la elipse entre a y b
pa = np.stack([lat, lng], 1)
pc = pa[None, :, :] - pa[:, None, :]                       # pb - pa, forma (a, b, 2)
sa = np.linalg.norm(pc, axis=2) / 2                        # semieje mayor (grados)
sb = sa / 5                                                # semieje menor
ck = pa[:, None, :] + pc / 2                               # centro
with np.errstate(divide="ignore", invalid="ignore"):
    E = ((pa[None, None, :, 0] - ck[:, :, None, 0]) ** 2 / sa[:, :, None] ** 2 +
         (pa[None, None, :, 1] - ck[:, :, None, 1]) ** 2 / sb[:, :, None] ** 2) <= 1 + 1e-3
E[np.arange(N), np.arange(N), :] = False
E = E & (dist <= 1000)[:, :, None]

# Circulo de Liu y Yan: C[i, j, k] = True si k != i, j y d_ik < d_ij
C = dist[:, None, :] < dist[:, :, None]                   # C[i, j, k] = d_ik < d_ij
ii = np.arange(N)
C[ii, :, ii] = False                                       # excluir k = i
C[:, ii, ii] = False                                       # excluir k = j

# ---------------------------------------------------------------- modelos
d = np.arange(N)
def normalizar(W, diag_cero=True):
    W = W.copy()
    fila_nan = np.isnan(W).any(2, keepdims=True)                     # fila que depende de un hueco
    W = np.nan_to_num(W)
    if diag_cero:
        W[:, d, d] = 0
    s = W.sum(2, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        P = np.where(s > 0, W / s, 0.0)
    return np.where(fila_nan, np.nan, P)                             # faltante sigue faltante

with np.errstate(invalid="ignore", divide="ignore"):
    w_oo_n = np.where(dep + arr_ba > 0, arr_ba / (dep + arr_ba), 0.0)
    s_n = np.einsum("abk,tak->tab", E.astype(float), dep)
    w_ops_n = np.where(dep + arr_ba > 0, arr_ba / (dep + s_n + arr_ba), 0.0)
    w_ops_n[:, d, d] = w_oo_n[:, d, d]
    w_oo_n[falt_par] = np.nan                                        # np.where convierte NaN en 0: se restituye
    w_ops_n[falt_par] = np.nan
    mi, mj = m[:, :, None], m[:, None, :]
    w_oo_ly = mj / (mi + mj)
    s_ly = np.einsum("ijk,tk->tij", C.astype(float), m)
    w_ops_ly = mj / (mi + s_ly + mj)

modelos = {"oo_nicole": normalizar(w_oo_n), "ops_nicole": normalizar(w_ops_n),
           "oo_liuyan": normalizar(w_oo_ly), "ops_liuyan": normalizar(w_ops_ly)}

obs = dep.copy(); obs[:, d, d] = 0
O = np.nansum(obs, 2, keepdims=True)
p_obs = normalizar(obs)

def cpc(P):
    pred = P * O
    with np.errstate(invalid="ignore", divide="ignore"):
        c = 2 * np.minimum(obs, pred).sum((1, 2)) / (obs.sum((1, 2)) + pred.sum((1, 2)))
    c[np.isnan(pred).any((1, 2)) | np.isnan(obs).any((1, 2))] = np.nan  # dias con hueco: sin CPC
    return c

print(f"\nViajes dentro del mismo condado: {np.nansum(dep[:, d, d]) / np.nansum(dep):.1%} del total")
print(f"Pares con elipse no vacia (version previa): {(E.sum(2) > 0).mean():.1%} | "
      f"condados intermedios promedio: elipse {E.sum(2).mean():.1f}, circulo {C.sum(2).mean():.1f}")
print("\nAjuste vs observado (CPC promedio; 1 = perfecto):")
print(f"  {'modelo':<12}{'2019':>8}{'2020':>8}{'2021':>8}")
res = {}
for k, P in modelos.items():
    c = cpc(P); res[k] = c
    print(f"  {k:<12}" + "".join(f"{np.nanmean(c[fechas.year == y]):>8.3f}" for y in (2019, 2020, 2021)))
if faltante.any():
    print("\nDias con alguna fila faltante (NaN) por modelo:")
    for k, P in modelos.items():
        print(f"  {k:<12}{int(np.isnan(P).any((1, 2)).sum()):>6} dias")

np.savez_compressed(
    OUT, fechas=np.array(fechas.strftime("%Y-%m-%d"), dtype="U10"), fips=fips.astype(np.int32),
    viajes_obs=obs.astype(np.float32), p_obs=p_obs.astype(np.float32),
    **{f"p_{k}": v.astype(np.float32) for k, v in modelos.items()},
    p_oo_nicole_con_diag=normalizar(w_oo_n, diag_cero=False).astype(np.float32),
    p_ops_nicole_con_diag=normalizar(w_ops_n, diag_cero=False).astype(np.float32),
    **{f"cpc_{k}": v.astype(np.float32) for k, v in res.items()},
    oportunidades=m.astype(np.float32), dist_km=dist.astype(np.float32),
    dias_sin_datos=np.array(dias_sin_datos, dtype="U10"), faltante=faltante, estimado=estimado)
print(f"\nGuardado: {OUT} ({os.path.getsize(OUT)/1e6:.0f} MB) | forma ({T}, {N}, {N}) | {time.time()-t0:.0f} s")
