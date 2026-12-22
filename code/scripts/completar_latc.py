"""
Completa con LATC los condados con hueco que el reparto no cubre (etapa de curacion, 14-12-2026).

Contexto: en ene, mar y abr de 2020 (hasta el 4 de mayo) algunos condados no tienen datos en flow_network. Los que
tienen un receptor confiable se completan con el reparto (redistribuir_receptores.py); los demas se completaban con el
metodo hibrido (estimar_huecos.py). Una prueba con datos reales ocultos (Colorado y Virginia) mostro que LATC tiene
menor error que el hibrido, sobre todo en abril: WAPE mediano 0,17 vs 0,24 (CO) y 0,09 vs 0,21 (VA).

LATC (Low-Rank Autoregressive Tensor Completion; Chen, Lei, Saunier y Sun, 2022,
IEEE T-ITS 23(8), doi:10.1109/TITS.2021.3113608). Funciones adaptadas de https://github.com/xinychen/transdim (licencia MIT,
Copyright (c) 2018 Xinyu Chen), con los mismos cambios que probar_latc.py: mascara explicita de
faltantes, log1p, rho0 relativo a la escala de los datos (--fr), faltantes inicializados con la
media del par y minimo de 10 iteraciones.

Procedimiento por estado:
  1. Base del estado con el reparto aplicado.
  2. Condados objetivo = condados del archivo del hibrido (fn_<AB>_estimados.parquet) que el
     reparto no cubre.
  3. Tensor (pares, 7 dias de la semana, semanas) entre el 4-nov-2019 y el 26-jul-2020 con los
     pares de mayor volumen (--max_pares) + todos los pares (y sus inversos) de los condados
     objetivo. Faltan: los dias sin datos y, para cada condado con hueco, sus dias de hueco.
  4. LATC estima los faltantes. Se reemplazan salidas_a_b y llegadas_b_a de las filas del hibrido
     dentro de esa ventana; los totales del condado se escalan en la misma proporcion.
     Las filas fuera de la ventana (huecos de otros anos) quedan con el hibrido.

Salida (no modifica la base ni el archivo del hibrido):
    BASE/estados/<AB>/fn_<AB>_estimados_latc.parquet   mismas columnas + metodo (latc / hibrido)
    BASE/estados/completar_latc_resumen.csv            una fila por condado objetivo

Uso (en el servidor, con el entorno activado; requiere haber corrido estimar_huecos.py y
redistribuir_receptores.py):
    python completar_latc.py                (todos los estados con condados objetivo)
    python completar_latc.py --estados AK   (uno o varios, separados por coma)
Despues: python od_modelos_estado.py --estado AK --con_reparto --con_estimados --metodo latc
"""
import argparse
import glob
import os
import time

import duckdb
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.sparse.linalg import spsolve

from config import BASE  # rutas en config.py / config_local.py

ap = argparse.ArgumentParser()
ap.add_argument("--estados", default="TODOS")
ap.add_argument("--max_pares", type=int, default=800)
ap.add_argument("--maxiter", type=int, default=100)
ap.add_argument("--theta", type=int, default=5, help="rango truncado de LATC")
ap.add_argument("--c", type=float, default=1.0, help="peso del termino autorregresivo (lambda = c x rho)")
ap.add_argument("--fr", type=float, default=0.3, help="umbral inicial como fraccion del mayor valor singular")
args = ap.parse_args()
t0 = time.time()
np.random.seed(1000)

COLS = ["fecha", "fips_a", "county_name_a", "fips_b", "county_name_b",
        "llegadas_b_a", "total_llegadas_a", "salidas_a_b", "total_salidas_a"]


# ---------------------------------------------------------------- LATC (adaptado de transdim, MIT)
def ten2mat(tensor, mode):
    return np.reshape(np.moveaxis(tensor, mode, 0), (tensor.shape[mode], -1), order="F")


def mat2ten(mat, tensor_size, mode):
    index = [mode] + [i for i in range(tensor_size.shape[0]) if i != mode]
    return np.moveaxis(np.reshape(mat, tensor_size[index].tolist(), order="F"), 0, mode)


def svt_tnn(mat, tau, theta):
    m, n = mat.shape
    if 2 * m < n:
        u, s, v = np.linalg.svd(mat @ mat.T, full_matrices=0)
        s = np.sqrt(s)
        idx = np.sum(s > tau)
        mid = np.zeros(idx)
        mid[:theta] = 1
        mid[theta:idx] = (s[theta:idx] - tau) / s[theta:idx]
        return (u[:, :idx] @ np.diag(mid)) @ (u[:, :idx].T @ mat)
    elif m > 2 * n:
        return svt_tnn(mat.T, tau, theta).T
    u, s, v = np.linalg.svd(mat, full_matrices=0)
    idx = np.sum(s > tau)
    vec = s[:idx].copy()
    vec[theta:idx] = s[theta:idx] - tau
    return u[:, :idx] @ np.diag(vec) @ v[:idx, :]


def generate_Psi(dim_time, time_lags):
    Psis = []
    max_lag = np.max(time_lags)
    for i in range(len(time_lags) + 1):
        row = np.arange(0, dim_time - max_lag)
        col = row + max_lag - (0 if i == 0 else time_lags[i - 1])
        Psis.append(sparse.coo_matrix((np.ones(dim_time - max_lag), (row, col)), shape=(dim_time - max_lag, dim_time)))
    return Psis


def latc(sparse_tensor, observado, time_lags, alpha, rho0, lambda0, theta, epsilon=1e-4, maxiter=100, K=3):
    """LATC con mascara explicita: observado (mismo tamano) = True donde el dato es conocido."""
    dim = np.array(sparse_tensor.shape)
    dim_time = int(np.prod(dim) / dim[0])
    d = len(time_lags)
    max_lag = np.max(time_lags)
    sparse_mat = ten2mat(sparse_tensor, 0)
    pos_missing = np.where(~ten2mat(observado, 0))
    T = np.zeros(dim)
    Z_tensor = sparse_tensor.copy()
    Z = sparse_mat.copy()
    A = 0.001 * np.random.rand(dim[0], d)
    Psis = generate_Psi(dim_time, time_lags)
    iden = sparse.identity(dim_time, format="coo")
    ind = np.zeros((d, dim_time - max_lag), dtype=np.int_)
    for i in range(d):
        ind[i, :] = np.arange(max_lag - time_lags[i], dim_time - time_lags[i])
    last_mat = sparse_mat.copy()
    snorm = np.linalg.norm(sparse_mat, "fro")
    rho = rho0
    it = 0
    tensor_hat = Z_tensor
    while True:
        temp = []
        for m in range(dim[0]):
            B = Psis[0] - sum(A[m, i] * Psis[i + 1] for i in range(d))
            temp.append((B.T @ B).tocsc())
        for k in range(K):
            rho = min(rho * 1.05, 1e5)
            tensor_hat = np.zeros(dim)
            for p in range(len(dim)):
                tensor_hat += alpha[p] * mat2ten(svt_tnn(ten2mat(Z_tensor - T / rho, p), alpha[p] / rho, theta), dim, p)
            temp0 = rho / lambda0 * ten2mat(tensor_hat + T / rho, 0)
            mat = np.zeros((dim[0], dim_time))
            for m in range(dim[0]):
                mat[m, :] = spsolve(temp[m] + rho * iden / lambda0, temp0[m, :])
            Z[pos_missing] = mat[pos_missing]
            Z_tensor = mat2ten(Z, dim, 0)
            T = T + rho * (tensor_hat - Z_tensor)
        for m in range(dim[0]):
            A[m, :] = np.linalg.lstsq(Z[m, ind].T, Z[m, max_lag:], rcond=None)[0]
        mat_hat = ten2mat(tensor_hat, 0)
        tol = np.linalg.norm(mat_hat - last_mat, "fro") / snorm
        last_mat = mat_hat.copy()
        it += 1
        if (tol < epsilon and it >= 10) or it >= maxiter:
            break
    return tensor_hat, it


# ---------------------------------------------------------------- estados a procesar
INI, FIN = pd.Timestamp("2019-11-04"), pd.Timestamp("2020-07-26")   # lunes a domingo: 38 semanas
dias = pd.date_range(INI, FIN, freq="D")
D = len(dias)

inv = pd.read_csv(os.path.join(BASE, "estados", "huecos_base_nacional.csv"))
con_hueco_nac = set(inv.loc[inv["tipo"] == "mes_sin_datos", "fips"].dropna().astype(int))
ruta_resu = os.path.join(BASE, "estados", "redistribucion_resumen.csv")
resu_rep = pd.read_csv(ruta_resu, dtype={"faltantes": str}) if os.path.exists(ruta_resu) else pd.DataFrame(
    columns=["estado", "receptor", "faltantes"])

archivos = sorted(glob.glob(os.path.join(BASE, "estados", "*", "fn_*_estimados.parquet")))
if args.estados != "TODOS":
    pedidos = set(args.estados.upper().split(","))
    archivos = [f for f in archivos if os.path.basename(os.path.dirname(f)) in pedidos]

resumen = []
for arch_est in archivos:
    AB = os.path.basename(os.path.dirname(arch_est))
    DIR = os.path.join(BASE, "estados", AB, "")
    r = resu_rep[resu_rep["estado"] == AB]
    rep_falt = {int(x) for f in r["faltantes"].dropna() for x in str(f).split(",")}
    receptores = set(r["receptor"].dropna().astype(int))

    est = duckdb.sql(f"SELECT * FROM '{arch_est}'").df()
    est["fecha"] = pd.to_datetime(est["fecha"])
    est[["fips_a", "fips_b"]] = est[["fips_a", "fips_b"]].astype(int)
    # los faltantes cubiertos por el reparto no se estiman (od_modelos_estado.py descarta esas filas)
    est = est[~est["fips_a"].isin(rep_falt) & ~est["fips_b"].isin(rep_falt)].reset_index(drop=True)
    objetivo = sorted((set(est["fips_a"]) | set(est["fips_b"])) & con_hueco_nac)
    if est.empty or not objetivo:
        print(f"{AB}: sin condados objetivo (todo cubierto por el reparto), se omite", flush=True)
        continue

    # --- base del estado en la ventana, con el reparto aplicado
    arch = DIR + f"fn_{AB}_2019_2021.parquet"
    df = duckdb.sql(f"""SELECT fecha, fips_a, fips_b, salidas_a_b FROM '{arch}'
                        WHERE fecha BETWEEN DATE '{INI.date()}' AND DATE '{FIN.date()}' AND fips_a <> fips_b""").df()
    df = df.dropna(subset=["fips_a", "fips_b"])
    df["fecha"] = pd.to_datetime(df["fecha"])
    df[["fips_a", "fips_b"]] = df[["fips_a", "fips_b"]].astype(int)
    ti_all = (df["fecha"] - INI).dt.days.to_numpy()
    dias_con_datos = np.zeros(D, bool)
    dias_con_datos[np.unique(ti_all)] = True
    pres = {}                                                        # presencia real ANTES del reparto
    for col in ("fips_a", "fips_b"):
        for f, t in zip(df[col].to_numpy(), ti_all):
            pres.setdefault(f, set()).add(t)
    REP, REM = DIR + f"fn_{AB}_redistribuido.parquet", DIR + f"reemplazo_{AB}.csv"
    if os.path.exists(REP):
        rem = pd.read_csv(REM, parse_dates=["fecha"])
        quitar = pd.MultiIndex.from_frame(df[["fecha", "fips_a", "fips_b"]]).isin(
            pd.MultiIndex.from_frame(rem[["fecha", "fips_a", "fips_b"]].astype({"fips_a": int, "fips_b": int})))
        rep = duckdb.sql(f"""SELECT fecha, fips_a, fips_b, salidas_a_b FROM '{REP}'
                             WHERE fecha BETWEEN DATE '{INI.date()}' AND DATE '{FIN.date()}' AND fips_a <> fips_b""").df()
        rep["fecha"] = pd.to_datetime(rep["fecha"])
        rep[["fips_a", "fips_b"]] = rep[["fips_a", "fips_b"]].astype(int)
        df = pd.concat([df[~quitar], rep], ignore_index=True).groupby(
            ["fecha", "fips_a", "fips_b"], as_index=False)["salidas_a_b"].sum()
    con_hueco = con_hueco_nac - receptores                           # receptores: presentes todos los dias

    # --- pares: mayor volumen + todos los de las filas a estimar (y sus inversos)
    en_ventana = (est["fecha"] >= INI) & (est["fecha"] <= FIN)
    pares_est = set(zip(est.loc[en_ventana, "fips_a"], est.loc[en_ventana, "fips_b"]))
    pares_est |= {(b, a) for a, b in pares_est}
    pares_todos = df.groupby(["fips_a", "fips_b"])["salidas_a_b"].sum().sort_values(ascending=False)
    sel = list(pares_todos.index[:args.max_pares])
    vistos = set(sel)
    sel += sorted(p for p in pares_est if p not in vistos)
    idx = {p: k for k, p in enumerate(sel)}
    P = len(sel)
    sub = df[pd.MultiIndex.from_arrays([df["fips_a"], df["fips_b"]]).isin(sel)]
    Y = np.zeros((P, D))
    ii = np.array([idx[p] for p in zip(sub["fips_a"], sub["fips_b"])], dtype=int)
    np.add.at(Y, (ii, (sub["fecha"] - INI).dt.days.to_numpy()), sub["salidas_a_b"].to_numpy(float))
    obs = np.tile(dias_con_datos, (P, 1))
    for k, (a, b) in enumerate(sel):
        for c in (a, b):
            if c in con_hueco:
                falta = np.ones(D, bool)
                falta[list(pres.get(c, set()))] = False
                obs[k] &= ~falta

    # --- LATC (en log1p), tensor (pares, 7 dias, semanas)
    W = D // 7
    Yl = np.log1p(Y)
    media_par = (Yl * obs).sum(1) / np.maximum(obs.sum(1), 1)
    Yl = np.where(obs, Yl, media_par[:, None])
    ten = Yl.reshape(P, W, 7).transpose(0, 2, 1)
    msk = obs.reshape(P, W, 7).transpose(0, 2, 1)
    sigma1 = np.linalg.norm(ten2mat(ten, 0), 2)
    rho0 = (1 / 3) / (args.fr * sigma1) if sigma1 > 0 else 1e-4
    t1 = time.time()
    hat, iters = latc(ten, msk, np.array([1, 7]), np.ones(3) / 3, rho0, args.c * rho0, args.theta, maxiter=args.maxiter)
    Yhat = np.clip(np.expm1(hat.transpose(0, 2, 1).reshape(P, D)), 0, None)
    Yfin = np.where(obs, Y, Yhat)                                    # lo observado se conserva tal cual
    print(f"{AB}: condados objetivo {objetivo} | {P} pares | LATC {iters} iteraciones ({time.time()-t1:.0f} s)",
          flush=True)

    # --- reemplazar en las filas del hibrido dentro de la ventana
    out = est.copy()
    out["metodo"] = "hibrido"
    w = out[en_ventana]
    t_idx = (w["fecha"] - INI).dt.days.to_numpy()
    k_ab = np.array([idx[p] for p in zip(w["fips_a"], w["fips_b"])], dtype=int)
    k_ba = np.array([idx[p] for p in zip(w["fips_b"], w["fips_a"])], dtype=int)
    s_lat = Yfin[k_ab, t_idx]
    l_lat = Yfin[k_ba, t_idx]
    # totales del condado: se escalan por el cambio de sus salidas / llegadas del dia
    g_s = w.groupby(["fecha", "fips_a"])["salidas_a_b"].transform("sum").to_numpy()
    g_l = w.groupby(["fecha", "fips_a"])["llegadas_b_a"].transform("sum").to_numpy()
    tmp = pd.DataFrame({"fecha": w["fecha"].to_numpy(), "fips_a": w["fips_a"].to_numpy(), "s": s_lat, "l": l_lat})
    n_s = tmp.groupby(["fecha", "fips_a"])["s"].transform("sum").to_numpy()
    n_l = tmp.groupby(["fecha", "fips_a"])["l"].transform("sum").to_numpy()
    fs = np.where(g_s > 0, n_s / np.where(g_s > 0, g_s, 1), 1.0)
    fl = np.where(g_l > 0, n_l / np.where(g_l > 0, g_l, 1), 1.0)
    out.loc[en_ventana, "salidas_a_b"] = s_lat
    out.loc[en_ventana, "llegadas_b_a"] = l_lat
    out.loc[en_ventana, "total_salidas_a"] = w["total_salidas_a"].to_numpy() * fs
    out.loc[en_ventana, "total_llegadas_a"] = w["total_llegadas_a"].to_numpy() * fl
    out.loc[en_ventana, "metodo"] = "latc"

    for g in objetivo:
        m_h = en_ventana & (est["fips_a"] == g)
        sh = est.loc[m_h, "salidas_a_b"].sum()
        sl = out.loc[m_h, "salidas_a_b"].sum()
        resumen.append(dict(estado=AB, fips=g, condado=est.loc[est["fips_a"] == g, "county_name_a"].iloc[0]
                            if (est["fips_a"] == g).any() else None,
                            filas_latc=int((en_ventana & ((est["fips_a"] == g) | (est["fips_b"] == g))).sum()),
                            salidas_hibrido=round(sh, 1), salidas_latc=round(sl, 1),
                            latc_sobre_hibrido=round(sl / sh, 3) if sh > 0 else None, iteraciones=iters))

    out["fecha"] = out["fecha"].dt.date
    out = out[COLS + ["metodo", "mes_ref"]]
    salida = DIR + f"fn_{AB}_estimados_latc.parquet"
    con = duckdb.connect()
    con.register("out", out)
    con.execute(f"COPY out TO '{salida}' (FORMAT parquet)")
    print(f"{AB}: {int(en_ventana.sum()):,} filas con LATC, {int((~en_ventana).sum()):,} con hibrido -> {salida} "
          f"({time.time()-t0:.0f} s)", flush=True)

res = pd.DataFrame(resumen)
ruta = os.path.join(BASE, "estados", "completar_latc_resumen.csv")
if os.path.exists(ruta) and args.estados != "TODOS":                 # conserva los estados no procesados
    prev = pd.read_csv(ruta)
    res = pd.concat([prev[~prev["estado"].isin(res["estado"].unique() if len(res) else [])], res], ignore_index=True)
res.to_csv(ruta, index=False)
print("\n================ RESUMEN LATC ================")
print("latc_sobre_hibrido: salidas totales del condado en el hueco con LATC / con el hibrido")
if len(res):
    print(res.to_string(index=False))
print(f"\nGuardado: {ruta}")
print(f"Tiempo total: {time.time()-t0:.0f} s")
