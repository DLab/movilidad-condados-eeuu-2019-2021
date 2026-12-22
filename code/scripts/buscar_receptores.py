"""
Asigna un condado vecino de referencia (el "receptor") a cada condado que no tiene datos en algunos meses de 2020.

En ene, mar y abr de 2020 algunos condados aparecen sin viajes en flow_network. Para varios de ellos, los viajes
de un condado vecino permiten reconstruir los suyos. Este script elige ese vecino:
  - candidatos de cada condado sin datos g: condados con datos a <= --radio_km o entre los --vecinos mas cercanos;
  - para cada candidato k: exceso E_kj = viajes k->j en el mes sin datos - viajes k->j en febrero x cambio tipico
    del estado;
  - perfil de destinos de g en febrero: G_gj;
  - ajuste conjunto por estado (minimos cuadrados no negativos): E_k ~ suma_g beta_gk x G_g, con dos condiciones
    suaves (cada g se asigna una vez; se prefiere el candidato mas cercano, --penal). Cada destino j se pondera por
    1/raiz(viajes que recibe j).
  - receptor de g = candidato con mayor beta_gk; R2 = cuanto del exceso de k explica g.
Clasificacion: "pocos viajes" (< --min_viajes diarios en febrero), "receptor claro" (0,6 <= beta <= 1,5 y
R2 >= 0,7), "posible" (beta >= 0,3) o "sin receptor".

Uso:
    python buscar_receptores.py
    python buscar_receptores.py --detalle <FIPS>      (tabla mensual de un condado sin datos)
Salida: BASE/estados/receptores_huecos.csv
"""
import argparse
import os
import time

import duckdb
import numpy as np
import pandas as pd
from scipy.optimize import nnls

from config import BASE  # rutas en config.py / config_local.py
from estados import ESTADOS                                          # {abbr: (prefijo_fips, nombre)}

ap = argparse.ArgumentParser()
ap.add_argument("--detalle", type=int, default=None, help="FIPS de un condado con hueco para ver su tabla mensual")
ap.add_argument("--radio_km", type=float, default=100.0)
ap.add_argument("--vecinos", type=int, default=6)
ap.add_argument("--min_viajes", type=float, default=100.0)
ap.add_argument("--penal", type=float, default=0.5, help="peso de la penalizacion por distancia (por cada 50 km)")
args = ap.parse_args()
t0 = time.time()

MESES = ["2019-12", "2020-01", "2020-02", "2020-03", "2020-04", "2020-05"]
HUECO = ["2020-01", "2020-03", "2020-04"]
inv = pd.read_csv(os.path.join(BASE, "estados", "huecos_base_nacional.csv"))
inv = inv[(inv["tipo"] == "mes_sin_datos") & inv["periodo"].isin(HUECO)]
faltantes = sorted(set(inv["fips"].dropna().astype(int)))
pref2ab = {int(v[0]): k for k, v in ESTADOS.items()}
pob = pd.read_csv(BASE + "poblacion_condados_EEUU_2019.csv").set_index("fips")
geo = pd.read_csv(BASE + "geo/2020_Gaz_counties_national.txt", sep="\t", dtype={"GEOID": str})
geo.columns = geo.columns.str.strip()
geo["fips"] = geo["GEOID"].astype(int)
geo = geo.set_index("fips")[["INTPTLAT", "INTPTLONG"]].astype(float)


def distancia_km(f1, f2):
    if f1 not in geo.index or f2 not in geo.index:
        return np.nan
    la1, lo1, la2, lo2 = np.radians([*geo.loc[f1], *geo.loc[f2]])
    return 2 * 6371 * np.arcsin(np.sqrt(np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2))


def datos_estado(AB):
    arch = os.path.join(BASE, "estados", AB, f"fn_{AB}_2019_2021.parquet")
    dias = duckdb.sql(f"""SELECT strftime(fecha, '%Y-%m') AS mes, COUNT(DISTINCT fecha) AS d FROM '{arch}'
                          WHERE fecha BETWEEN DATE '2019-12-01' AND DATE '2020-05-31' GROUP BY 1""").df().set_index("mes")["d"]
    pares = duckdb.sql(f"""SELECT strftime(fecha, '%Y-%m') AS mes, fips_a, fips_b, SUM(salidas_a_b) AS s FROM '{arch}'
                           WHERE fecha BETWEEN DATE '2019-12-01' AND DATE '2020-05-31' AND fips_a <> fips_b
                           GROUP BY 1, 2, 3""").df()
    pares["s"] = pares["s"] / pares["mes"].map(dias)                 # viajes diarios promedio del par en el mes
    salidas = pares.groupby(["fips_a", "mes"])["s"].sum().unstack().reindex(columns=MESES)
    return salidas, pares


filas, grupos, cache = [], [], {}
for AB in sorted({pref2ab[g // 1000] for g in faltantes if g // 1000 in pref2ab}):
    cache[AB] = datos_estado(AB)
    salidas, pares = cache[AB]
    falt = [g for g in faltantes if pref2ab.get(g // 1000) == AB]
    limpios = salidas.drop(index=[f for f in falt if f in salidas.index])
    limpios = limpios[limpios["2020-02"] > 0]
    tipico = (limpios["2020-01"] / limpios["2020-02"]).median()      # cambio tipico ene/feb del estado
    feb = pares[pares["mes"] == "2020-02"].pivot(index="fips_a", columns="fips_b", values="s").fillna(0.0)
    ene = pares[pares["mes"] == "2020-01"].pivot(index="fips_a", columns="fips_b", values="s").fillna(0.0)
    destinos = [j for j in feb.columns.union(ene.columns) if j not in falt]
    feb = feb.reindex(columns=destinos, fill_value=0.0)
    ene = ene.reindex(columns=destinos, fill_value=0.0)
    cand_k = [k for k in limpios.index if k in ene.index and k in feb.index]

    # candidatos de cada faltante: cercanos por distancia
    cand = {}
    for g in falt:
        d = pd.Series({k: distancia_km(g, k) for k in cand_k}).dropna().sort_values()
        cand[g] = sorted(set(d[d <= args.radio_km].index) | set(d.index[:args.vecinos]))

    # ajuste conjunto del estado (minimos cuadrados no negativos), incognitas beta_gk:
    #   (1) perfil: para cada candidato k, E_k ~ suma_g beta_gk G_g   (destinos ponderados por 1/raiz(llegadas))
    #   (2) cada faltante se reparte una vez: suma_k beta_gk ~ 1        (suave, peso = tamano del perfil de g)
    #   (3) preferencia por cercania: penalizacion suave proporcional a la distancia (no excluye lejanos)
    ks = sorted({k for g in falt for k in cand[g]})
    var = [(g, k) for g in falt if g in feb.index for k in cand[g]]
    col = {v: n for n, v in enumerate(var)}
    filas_A, filas_y, info_k = [], [], {}
    for k in ks:
        gs = [g for g in falt if k in cand[g] and g in feb.index]
        if not gs:
            continue
        cols = [j for j in destinos if j != k]
        wj = 1 / np.sqrt(np.maximum(feb[cols].sum(0).to_numpy(), 1.0))
        E = (ene.loc[k, cols] - feb.loc[k, cols] * tipico).to_numpy() * wj
        A = np.zeros((len(cols), len(var)))
        for g in gs:
            A[:, col[(g, k)]] = feb.loc[g, cols].to_numpy() * wj
        filas_A.append(A)
        filas_y.append(E)
        info_k[k] = (gs, A, E)
    for g in [g for g in falt if g in feb.index]:
        cols_g = [j for j in destinos]
        escala_g = np.linalg.norm(feb.loc[g, cols_g].to_numpy() / np.sqrt(np.maximum(feb[cols_g].sum(0).to_numpy(), 1.0)))
        fila = np.zeros(len(var))
        for k in cand[g]:
            fila[col[(g, k)]] = escala_g
        filas_A.append(fila[None, :])
        filas_y.append(np.array([escala_g]))
        for k in cand[g]:
            pen = np.zeros(len(var))
            pen[col[(g, k)]] = args.penal * escala_g * distancia_km(g, k) / 50.0
            filas_A.append(pen[None, :])
            filas_y.append(np.array([0.0]))
    b_all, _ = nnls(np.vstack(filas_A), np.concatenate(filas_y))
    beta = {v: b_all[n] for v, n in col.items()}
    r2 = {}
    for k, (gs, A, E) in info_k.items():
        sst = ((E - E.mean()) ** 2).sum()
        r2[k] = 1 - ((E - A @ b_all) ** 2).sum() / sst if sst > 0 else np.nan

    for g in falt:
        ref_g = float(feb.loc[g].sum()) if g in feb.index else 0.0
        op = sorted([(beta.get((g, k), 0.0), k) for k in cand[g]], reverse=True)
        (b1, k1), (b2, k2) = op[0], (op[1] if len(op) > 1 else (np.nan, None))
        if ref_g < args.min_viajes:
            clase = "pocos viajes"
        elif 0.6 <= b1 <= 1.5 and r2.get(k1, 0) >= 0.7:
            clase = "receptor claro"
        elif b1 >= 0.3:
            clase = "posible"
        else:
            clase = "sin receptor"
        filas.append(dict(estado=AB, fips=g, condado=pob["county"].get(g), poblacion=pob["population"].get(g),
                          salidas_feb=round(ref_g), receptor=k1, receptor_nombre=pob["county"].get(k1),
                          beta=round(b1, 2), r2_receptor=round(r2.get(k1, np.nan), 2),
                          segundo_nombre=pob["county"].get(k2), beta_segundo=round(b2, 2) if k2 else np.nan,
                          distancia_km=round(distancia_km(g, k1)), n_candidatos=len(cand[g]), clase=clase))

res = pd.DataFrame(filas).sort_values("poblacion", ascending=False)
salida = os.path.join(BASE, "estados", "receptores_huecos.csv")
res.to_csv(salida, index=False)

print("================ RECEPTORES (un receptor puede cubrir varios condados sin datos) ================")
print("beta: parte del faltante que explica el receptor (1 = todo); r2_receptor: cuanto del exceso del")
print("receptor explican los condados sin datos asignados (1 = todo)\n")
print(res[["estado", "fips", "condado", "poblacion", "salidas_feb", "receptor_nombre", "beta", "r2_receptor",
           "segundo_nombre", "beta_segundo", "distancia_km", "clase"]].to_string(index=False))

print("\nReceptores asignados a mas de un condado sin datos:")
for (AB, k), sub in res[res["clase"].isin(["receptor claro", "posible"])].groupby(["estado", "receptor"]):
    if len(sub) > 1:
        print(f"  {AB} {pob['county'].get(k)}: {', '.join(sub['condado'])} (beta {', '.join(map(str, sub['beta']))})")

print("\nResumen:")
tot_pob, tot_viajes = res["poblacion"].sum(), res["salidas_feb"].sum()
for c in ("receptor claro", "posible", "sin receptor", "pocos viajes"):
    sub = res[res["clase"] == c]
    print(f"  {c:<15} {len(sub):>3} condados | {int(sub['poblacion'].sum()):>9,} personas "
          f"({100 * sub['poblacion'].sum() / tot_pob:4.1f} %) | {100 * sub['salidas_feb'].sum() / tot_viajes:4.1f} % de los viajes")

if args.detalle:
    g = args.detalle
    AB = pref2ab[g // 1000]
    if AB not in cache:
        cache[AB] = datos_estado(AB)
    T = cache[AB][0]
    grandes = T.drop(index=[g], errors="ignore").sort_values("2020-02", ascending=False).head(6).index.tolist()
    tab = T.loc[[g] + grandes].T.round(0)
    tab.columns = [f"{c} {pob['county'].get(c, '')}" for c in tab.columns]
    tab["suma"] = tab.sum(axis=1)
    print(f"\n================ DETALLE: {g} {pob['county'].get(g)} y los 6 condados del estado con mas viajes ================")
    print("Salidas diarias promedio por mes (viajes a otros condados del mismo estado)")
    print(tab.to_string())

print(f"\nGuardado: {salida}")
print(f"Tiempo total: {time.time()-t0:.0f} s")
