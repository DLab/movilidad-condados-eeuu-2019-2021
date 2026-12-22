"""
Etapa 1 del metaSEIR nacional (15-12-2026): red de movilidad de todos los condados de EE. UU. para el
periodo de calibracion (por defecto 15-feb a 6-jun de 2020).

Fuentes (todas ya corregidas por los condados sin datos de 2020):
  - Viajes DENTRO de cada estado: BASE/estados/<AB>/fn_<AB>_2019_2021.parquet. En los estados afectados:
      reparto  : se quitan las filas de reemplazo_<AB>.csv y se agregan las de fn_<AB>_redistribuido.parquet
      estimados: fn_<AB>_estimados_latc.parquet si existe (LATC), si no fn_<AB>_estimados.parquet (hibrido),
                 sin las filas de faltantes cubiertos por el reparto (igual que od_modelos_estado.py).
  - Viajes ENTRE estados: BASE/entre_estados/fn_entre_estados_corregido_2019_2021.parquet.

Matrices (T, N, N), N = todos los condados con datos (~3.142):
  viajes_obs   : viajes observados a -> b (diagonal 0)
  p_obs        : viajes_obs normalizado por fila
  p_ops_liuyan : OPS de Liu y Yan (2020) a escala NACIONAL:
                 w_ij = m_j / (m_i + s_ij + m_j), s_ij = suma de m_k de los condados k != i, j con d_ik < d_ij
                 (circulo de radio d_ij alrededor de i; ahora incluye condados de otros estados).
                 m = oportunidades = total_llegadas_a del dia (igual que od_modelos_estado.py).
                 s_ij se calcula ordenando los condados por distancia a i y acumulando m (suma acumulada
                 exclusiva), equivalente al circulo C[i, j, k] del script por estado sin construir N^3 celdas.
Decisiones:
  - Par ausente un dia con datos = 0 viajes (a esta escala no se interpola par a par, como hace
    od_modelos_estado.py dentro de cada mes; Cuebiq omite pares sin viajes registrados).
  - Dia sin datos en todo el pais (29-02-2020): interpolacion lineal entre los dias vecinos.
  - Oportunidades m faltantes: interpolacion en el tiempo del mismo condado; si no tiene ninguna, su mediana.

Salida: BASE/red_nacional/
  viajes_obs.npy, p_obs.npy, p_ops_liuyan.npy   (float32, forma (T, N, N), ~4,5 GB cada una; se abren con
                                                  np.load(..., mmap_mode="r") sin cargarlas a memoria)
  red_nacional_meta.npz                          fechas, fips, nombres, dist_km, oportunidades, cpc diario,
                                                  dias interpolados
Uso: python construir_red_nacional.py [--inicio 2020-02-15 --fin 2020-06-06 --memoria 48GB]
"""
import argparse, glob, os, time
import duckdb, numpy as np, pandas as pd

from config import BASE  # rutas en config.py / config_local.py
from estados import ESTADOS

ap = argparse.ArgumentParser()
ap.add_argument("--inicio", default="2020-02-15")
ap.add_argument("--fin", default="2020-06-06")
ap.add_argument("--memoria", default="48GB")
ap.add_argument("--hilos", type=int, default=8)
args = ap.parse_args()
t0 = time.time()
INI, FIN = pd.Timestamp(args.inicio), pd.Timestamp(args.fin)
fechas = pd.date_range(INI, FIN); T = len(fechas)
OUT = os.path.join(BASE, "red_nacional", ""); os.makedirs(OUT, exist_ok=True)
TMP = os.path.join(BASE, "tmp_duckdb"); os.makedirs(TMP, exist_ok=True)
con = duckdb.connect()
con.execute(f"SET threads = {args.hilos}; SET memory_limit = '{args.memoria}'; SET preserve_insertion_order = false;")
con.execute(f"SET temp_directory = '{TMP}'")
VENT = f"fecha BETWEEN DATE '{INI.date()}' AND DATE '{FIN.date()}' AND fips_a <> fips_b"
SEL = "fecha, fips_a, county_name_a, fips_b, county_name_b, salidas_a_b, total_llegadas_a"

# ---------------------------------------------------------------- 1. union de fuentes en la ventana
rr = os.path.join(BASE, "estados", "redistribucion_resumen.csv")
rep_falt = set()
if os.path.exists(rr):
    for f in pd.read_csv(rr, dtype={"faltantes": str})["faltantes"].dropna():
        rep_falt |= {int(x) for x in str(f).split(",") if x.strip()}
lrf = ",".join(map(str, sorted(rep_falt))) or "-1"
partes, uso = [], []
for ab in sorted(ESTADOS):
    d = os.path.join(BASE, "estados", ab, "")
    base = d + f"fn_{ab}_2019_2021.parquet"
    if not os.path.exists(base):
        uso.append((ab, "sin base")); continue
    rem, red = d + f"reemplazo_{ab}.csv", d + f"fn_{ab}_redistribuido.parquet"
    if os.path.exists(red) and os.path.exists(rem):
        partes.append(f"""SELECT {SEL} FROM '{base}' b WHERE {VENT} AND NOT EXISTS (
            SELECT 1 FROM read_csv_auto('{rem}') r WHERE r.fecha::DATE = b.fecha AND r.fips_a = b.fips_a AND r.fips_b = b.fips_b)""")
        partes.append(f"SELECT {SEL} FROM '{red}' WHERE {VENT}")
        fuente = "reparto"
    else:
        partes.append(f"SELECT {SEL} FROM '{base}' WHERE {VENT}")
        fuente = "observado"
    est = d + f"fn_{ab}_estimados_latc.parquet"
    if not os.path.exists(est):
        est = d + f"fn_{ab}_estimados.parquet"
    if os.path.exists(est):
        partes.append(f"SELECT {SEL} FROM '{est}' WHERE {VENT} AND fips_a NOT IN ({lrf}) AND fips_b NOT IN ({lrf})")
        fuente += " + " + ("LATC" if est.endswith("_latc.parquet") else "hibrido")
    uso.append((ab, fuente))
ENTRE = os.path.join(BASE, "entre_estados", "fn_entre_estados_corregido_2019_2021.parquet")
partes.append(f"SELECT {SEL} FROM '{ENTRE}' WHERE {VENT}")
FLU = OUT + "flujos_ventana.parquet"
con.execute(f"""COPY (SELECT fecha, fips_a::INTEGER AS fips_a, any_value(county_name_a) AS county_name_a,
                             fips_b::INTEGER AS fips_b, any_value(county_name_b) AS county_name_b,
                             SUM(salidas_a_b) AS v, MAX(total_llegadas_a) AS tl, COUNT(*) AS n
                      FROM ({' UNION ALL '.join(partes)}) GROUP BY fecha, fips_a, fips_b ORDER BY fecha)
                TO '{FLU}' (FORMAT parquet)""")
dup = con.execute(f"SELECT COUNT(*) FROM '{FLU}' WHERE n > 1").fetchone()[0]
afect = [u for u in uso if u[1] not in ("observado", "sin base")]
print(f"1. Fuentes unidas: {len(uso)} estados ({len(afect)} con correccion: "
      f"{', '.join(f'{a} ({f})' for a, f in afect)}) + entre estados | pares duplicados entre fuentes: {dup} "
      f"| {time.time()-t0:.0f} s", flush=True)

# ---------------------------------------------------------------- 2. condados, nombres y distancias
nom = con.execute(f"""SELECT fips, any_value(nombre) AS nombre FROM (
        SELECT fips_a AS fips, county_name_a AS nombre FROM '{FLU}' UNION ALL SELECT fips_b, county_name_b FROM '{FLU}')
        GROUP BY 1 ORDER BY 1""").df()
fips = nom["fips"].to_numpy().astype(np.int64); N = len(fips); idx = {f: k for k, f in enumerate(fips)}
geo = pd.read_csv(os.path.join(BASE, "geo", "2020_Gaz_counties_national.txt"), sep="\t", dtype={"GEOID": str})
geo.columns = geo.columns.str.strip(); geo["fips"] = geo["GEOID"].astype(int); geo = geo.set_index("fips")
if 2261 in idx and 2261 not in geo.index:
    geo.loc[2261] = geo.loc[[2063, 2066]].mean(numeric_only=True)
sin_geo = [f for f in fips if f not in geo.index]
if sin_geo:
    raise SystemExit(f"Condados sin coordenadas en el Gazetteer: {sin_geo}")
la = np.radians(geo.loc[fips, "INTPTLAT"].to_numpy(float)); lo = np.radians(geo.loc[fips, "INTPTLONG"].to_numpy(float))
dist = np.empty((N, N), np.float32)
for i in range(N):                                                    # fila a fila: N x N sin temporales grandes
    dist[i] = 2 * 6371 * np.arcsin(np.sqrt(np.sin((la - la[i]) / 2) ** 2 + np.cos(la[i]) * np.cos(la) * np.sin((lo - lo[i]) / 2) ** 2))
orden = np.argsort(dist, axis=1, kind="stable").astype(np.int32)     # condados por distancia a i (i primero)
print(f"2. {N} condados, {T} dias ({INI.date()} a {FIN.date()}) | {time.time()-t0:.0f} s", flush=True)

# ---------------------------------------------------------------- 3. viajes observados por dia (memmap)
V = np.lib.format.open_memmap(OUT + "viajes_obs.npy", mode="w+", dtype=np.float32, shape=(T, N, N))
m = np.full((T, N), np.nan)
sin_datos = []
for t, f in enumerate(fechas):
    dia = con.execute(f"SELECT fips_a, fips_b, v, tl FROM '{FLU}' WHERE fecha = DATE '{f.date()}'").df()
    M = np.zeros((N, N), np.float32)
    if len(dia) == 0:
        sin_datos.append(t); V[t] = M; continue
    a = dia["fips_a"].map(idx).to_numpy(); b = dia["fips_b"].map(idx).to_numpy()
    np.add.at(M, (a, b), dia["v"].to_numpy(np.float32))
    np.fill_diagonal(M, 0)
    V[t] = M
    g = dia.groupby("fips_a")["tl"].max()
    m[t, g.index.map(idx).to_numpy()] = g.to_numpy(float)
# dia practicamente vacio (p. ej. 29-02-2020: sin datos nacionales salvo algunas filas estimadas): se trata como sin datos
tot_dia = np.array([float(np.asarray(V[t]).sum()) for t in range(T)])
med_dia = np.median(tot_dia[tot_dia > 0])
for t in range(T):
    # umbral 5 %: solo dias practicamente vacios. Con 50 % se interpolaba por error el 12-abr-2020 (Domingo de
    # Resurreccion en confinamiento, 5,5 M viajes: dato real)
    if t not in sin_datos and tot_dia[t] < 0.05 * med_dia:
        print(f"   {fechas[t].date()}: {tot_dia[t]:,.0f} viajes (< 5 % de la mediana diaria {med_dia:,.0f}) -> se interpola", flush=True)
        sin_datos.append(t)
sin_datos.sort()
for t in sin_datos:                                                   # dia sin datos en todo el pais
    ant = max([u for u in range(t) if u not in sin_datos], default=None)
    sig = min([u for u in range(t + 1, T) if u not in sin_datos], default=None)
    if ant is not None and sig is not None:
        w = (t - ant) / (sig - ant); V[t] = (1 - w) * V[ant] + w * V[sig]
    else:
        V[t] = V[ant if ant is not None else sig]
V.flush()
m = pd.DataFrame(m).interpolate(axis=0, limit_direction="both").to_numpy().copy()
sin_m = np.isnan(m).all(0)
m[:, sin_m] = np.nanmedian(m)                                         # condado sin ningun total: mediana nacional
print(f"3. Viajes observados listos | dias interpolados: {[str(fechas[t].date()) for t in sin_datos]} | "
      f"condados sin oportunidades (mediana nacional): {int(sin_m.sum())} | {time.time()-t0:.0f} s", flush=True)

# ---------------------------------------------------------------- 4. p_obs y OPS de Liu y Yan nacional
P1 = np.lib.format.open_memmap(OUT + "p_obs.npy", mode="w+", dtype=np.float32, shape=(T, N, N))
P2 = np.lib.format.open_memmap(OUT + "p_ops_liuyan.npy", mode="w+", dtype=np.float32, shape=(T, N, N))
cpc = np.zeros(T); fr_entre = np.zeros(T)
estado = (fips // 1000)
mismo = estado[:, None] == estado[None, :]
ii = np.arange(N)
def norm(W):
    s = W.sum(1, keepdims=True)
    return np.where(s > 0, W / np.where(s > 0, s, 1), 0).astype(np.float32)
for t in range(T):
    obs = np.asarray(V[t], dtype=np.float64)
    P1[t] = norm(obs)
    mt = m[t]
    ms = mt[orden]                                                    # (N, N): m de los condados por distancia a i
    excl = np.cumsum(ms, axis=1) - ms                                 # suma de los mas cercanos (sin el propio)
    excl -= mt[:, None]                                               # quitar k = i (posicion 0)
    excl[:, 0] = 0.0
    s = np.empty((N, N)); np.put_along_axis(s, orden.astype(np.int64), excl, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        W = np.nan_to_num(mt[None, :] / (mt[:, None] + s + mt[None, :]))   # 0/0 (oportunidades nulas) -> 0
    W[ii, ii] = 0
    P2[t] = norm(W)
    O = obs.sum(1, keepdims=True); pred = P2[t] * O
    cpc[t] = 2 * np.minimum(obs, pred).sum() / (obs.sum() + pred.sum())
    fr_entre[t] = obs[~mismo].sum() / obs.sum()
P1.flush(); P2.flush()
np.savez_compressed(OUT + "red_nacional_meta.npz", fechas=np.array(fechas.strftime("%Y-%m-%d"), dtype="U10"),
                    fips=fips.astype(np.int32), nombres=nom["nombre"].astype(str).to_numpy(), dist_km=dist,
                    oportunidades=m.astype(np.float32), cpc_ops_liuyan=cpc.astype(np.float32),
                    fraccion_entre_estados=fr_entre.astype(np.float32),
                    dias_interpolados=np.array([str(fechas[t].date()) for t in sin_datos], dtype="U10"))
os.remove(FLU)

print("\n================ RED NACIONAL ================")
print(f"Condados: {N} | dias: {T} | estados: {len(set(estado))}")
tot = np.array([float(np.asarray(V[t]).sum()) for t in (0, T // 2, T - 1)])
print(f"Viajes entre condados por dia: {fechas[0].date()} {tot[0]:,.0f} | {fechas[T//2].date()} {tot[1]:,.0f} | "
      f"{fechas[-1].date()} {tot[2]:,.0f}")
print(f"Fraccion de viajes entre estados: {fr_entre.mean():.1%} (min {fr_entre.min():.1%}, max {fr_entre.max():.1%})")
print(f"CPC del OPS de Liu y Yan nacional frente a lo observado: promedio {cpc.mean():.3f} "
      f"(min {cpc.min():.3f}, max {cpc.max():.3f})")
print(f"Filas de p_obs que suman 1: {np.mean(np.isclose(np.asarray(P1[0]).sum(1), 1)):.1%} del primer dia "
      f"(el resto son condados sin viajes ese dia)")
nan_ops = sum(int(np.isnan(np.asarray(P2[t])).sum()) for t in range(T))
print(f"Celdas NaN en p_ops_liuyan: {nan_ops} | dia con menor CPC: {fechas[int(np.argmin(cpc))].date()} ({cpc.min():.3f})")
print(f"Guardado en {OUT} | {time.time()-t0:.0f} s")
