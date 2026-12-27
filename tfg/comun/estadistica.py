"""
Contrastes estadísticos comunes.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Validación (todos los contrastes del TFG, una sola implementación); los valida validacion_lod2.py (bloque F)
Cuándo corre: se importa
Lee: nada
Escribe: nada

Predicción (comparan aciertos o pérdidas):
  Diebold-Mariano con varianza HAC y corrección HLN (dm_hac, contraste_dm; Diebold y Mariano, 1995, JBES; Harvey,
  Leybourne y Newbold, 1997); Pesaran-Timmermann de acierto direccional (1992, JBES); McNemar de aciertos
  emparejados (1947); kappa ponderada con bootstrap de fechas o con permutación entre valores (H3).
Cartera:
  diferencia de Sharpe de Ledoit y Wolf (2008, Journal of Empirical Finance) con bootstrap studentizado por bloques;
  Sharpe probabilístico y deflactado (Bailey y López de Prado, 2012 y 2014, JPM).
Selección entre muchas fuentes o carteras (sesgo de búsqueda, la crítica de FINSABER):
  Model Confidence Set (Hansen, Lunde y Nason, 2011, Econometrica); Reality Check (White, 2000) y SPA (Hansen,
  2005); probabilidad de sobreajuste del backtest por validación cruzada simétrica combinatoria (PBO; Bailey,
  Borwein, López de Prado y Zhu, 2017).
Inferencia:
  un solo remuestreo en todo el TFG, el bootstrap estacionario (Politis y Romano, 1994) con la longitud media de
  bloque automática de Politis y White (2004) corregida por Patton, Politis y White (2009); Holm (familia
  principal, error de familia) y Benjamini-Hochberg (familias exploratorias, tasa de falsos descubrimientos);
  Wilcoxon de rangos con signo; MCO con errores de Newey-West (ols_hac).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

import tfg.comun.etiquetado as et
from tfg.comun.rendimiento import kappa_cuadratica


def _dm_partes(d: np.ndarray, h: int) -> tuple[float, float, float, int]:
    """Media, raíz de la varianza HAC de la media (Bartlett, h−1 retardos), corrección HLN y número de
    observaciones. El estadístico de Diebold-Mariano es media / raíz × corrección, y su error típico, raíz /
    corrección; con menos de 6 observaciones o una serie constante, NaN."""
    d = np.asarray(d, dtype=float)
    d = d[~np.isnan(d)]
    T = len(d)
    if T < 6 or np.allclose(d, d[0]):
        return np.nan, np.nan, np.nan, T
    L = max(0, min(h - 1, T // 3))
    dc = d - d.mean()
    g0 = dc @ dc / T
    V = g0 + 2 * sum((1 - k / (L + 1)) * (dc[k:] @ dc[:-k]) / T for k in range(1, L + 1))
    if V <= 0:
        V = g0
    hh = L + 1
    corr = np.sqrt(max((T + 1 - 2 * hh + hh * (hh - 1) / T) / T, 1e-6))
    return float(d.mean()), float(np.sqrt(V / T)), float(corr), T


def dm_hac(d: np.ndarray, h: int) -> tuple[float, float]:
    """Diebold-Mariano con varianza HAC (Bartlett, h−1 retardos) y corrección HLN; prueba bilateral."""
    media, raiz, corr, T = _dm_partes(d, h)
    if not np.isfinite(raiz):
        return np.nan, np.nan
    est = media / raiz * corr
    return float(est), float(2 * stats.t.sf(abs(est), T - 1))


def ic_calibrado(d, h: int, critico: float) -> tuple[float, float]:
    """IC de la media coherente con el p calibrado: media ± valor crítico calibrado × error típico HAC de
    Diebold-Mariano (el mismo error del estadístico). Con el valor crítico de la nula calibrada al 5 % (potencia.py),
    el intervalo excluye el cero si y solo si el contraste calibrado rechaza al 5 % (revisión por pares, 27/12/2026)."""
    media, raiz, corr, _ = _dm_partes(d, h)
    if not (np.isfinite(raiz) and np.isfinite(critico)):
        return np.nan, np.nan
    error = raiz / corr
    return float(media - critico * error), float(media + critico * error)


# ---------------------------------------------------------------------------
# Remuestreo: bootstrap estacionario (Politis y Romano, 1994), el único del TFG
# ---------------------------------------------------------------------------

def _ventana_plana(t: np.ndarray) -> np.ndarray:
    t = np.abs(t)
    return np.where(t <= 0.5, 1.0, np.where(t <= 1.0, 2 * (1 - t), 0.0))


def longitud_bloque(x) -> float:
    """Longitud media de bloque del bootstrap estacionario de Politis y White (2004), con la corrección de Patton,
    Politis y White (2009): b = (2·G²/D)^(1/3)·T^(1/3), G = Σ λ(k/M)·|k|·R(k), D = 2·ĝ(0)², ĝ(0) = Σ λ(k/M)·R(k),
    λ la ventana plana y M el doble del primer retardo de K_T autocorrelaciones seguidas insignificantes. Acotada
    entre 1 (bootstrap de observaciones sueltas) y min(3·√T, T/3)."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    T = len(x)
    if T < 4:
        return 1.0
    xc = x - x.mean()
    if not np.any(xc):
        return 1.0
    kn = max(5, int(np.ceil(np.sqrt(np.log10(T)))))
    mmax = int(np.ceil(np.sqrt(T))) + kn
    bmax = int(np.ceil(min(3 * np.sqrt(T), T / 3)))
    lags = min(mmax + kn, T - 1)
    R = np.array([xc[k:] @ xc[:T - k] / T for k in range(lags + 1)])
    rho = R / R[0]
    umbral = 2 * np.sqrt(np.log10(T) / T)
    mhat = None
    for m in range(1, lags - kn + 2):              # primer retardo de K_T autocorrelaciones seguidas insignificantes
        if np.all(np.abs(rho[m:m + kn]) < umbral):  # (como el código de referencia de Patton)
            mhat = m
            break
    M = min(2 * mhat if mhat is not None else mmax, lags)
    if M == 0:
        return 1.0
    k = np.arange(-M, M + 1)
    lam = _ventana_plana(k / M)
    Rk = R[np.abs(k)]
    G = float((lam * np.abs(k) * Rk).sum())
    g0 = float((lam * Rk).sum())
    if g0 <= 0:
        return 1.0
    b = (2 * G ** 2 / (2 * g0 ** 2)) ** (1 / 3) * T ** (1 / 3)
    return float(min(max(b, 1.0), bmax))


def indices_estacionarios(T: int, b: float, n: int, rng) -> np.ndarray:
    """n remuestras de índices 0..T−1: bloques circulares que empiezan en un punto al azar y cuya longitud es
    geométrica de media b (cada paso salta a un inicio nuevo con probabilidad 1/b)."""
    p = 1.0 / max(b, 1.0)
    salto = rng.random((n, T)) < p
    salto[:, 0] = True
    nuevos = rng.integers(0, T, (n, T))
    idx = np.empty((n, T), dtype=np.int64)
    idx[:, 0] = nuevos[:, 0]
    for t in range(1, T):
        idx[:, t] = np.where(salto[:, t], nuevos[:, t], (idx[:, t - 1] + 1) % T)
    return idx


def ic_bootstrap(x, rng, n: int = 5000, b: float | None = None) -> tuple[float, float]:
    """IC 95 % de la media con el bootstrap estacionario (percentiles). Con menos de 10 observaciones no se
    calcula."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    T = len(x)
    if T < 10:
        return np.nan, np.nan
    idx = indices_estacionarios(T, b or longitud_bloque(x), n, rng)
    return tuple(np.percentile(x[idx].mean(axis=1), [2.5, 97.5]))


def _wilcoxon(d) -> float:
    d = np.asarray(d, dtype=float)
    d = d[~np.isnan(d)]
    if len(d) < 6 or np.all(d == 0):
        return np.nan
    return float(stats.wilcoxon(d).pvalue)


def holm(p: list) -> list:
    p = np.asarray(p, float)
    ok = ~np.isnan(p)
    out = np.full(len(p), np.nan)
    if ok.any():
        idx = np.where(ok)[0][np.argsort(p[ok])]
        m, acum = len(idx), 0.0
        for k, i in enumerate(idx):
            acum = max(acum, min(1.0, (m - k) * p[i]))
            out[i] = acum
    return list(out)


# ---------------------------------------------------------------------------
# Contrastes de la familia principal (los usan contrastes_principales, potencia, consenso_yahoo y costes_liquidez)
# ---------------------------------------------------------------------------


def contraste_dm(diaria: pd.Series | np.ndarray, h: int, rng=None) -> dict:
    """Media de la serie diaria de diferencias, p bilateral de Diebold-Mariano HAC con corrección HLN."""
    x = np.asarray(diaria, float)
    x = x[np.isfinite(x)]
    est, p = dm_hac(x, h)
    lo, hi = ic_bootstrap(x, rng) if rng is not None else (np.nan, np.nan)
    return {"efecto": float(x.mean()) if len(x) else np.nan, "p": p, "ic": (lo, hi), "sesiones": len(x), "est": est}


def kappa(a: list, b: list) -> float:
    idx = {c: i for i, c in enumerate(et.CLASES)}
    conf = np.zeros((5, 5))
    for x, y in zip(a, b):
        if x in idx and y in idx:
            conf[idx[x], idx[y]] += 1
    return kappa_cuadratica(conf) if conf.sum() else np.nan


def _kappa_codigos(ia: np.ndarray, ib: np.ndarray) -> float:
    """Kappa ponderada cuadrática con clases codificadas 0..4 (versión rápida para el bootstrap)."""
    conf = np.bincount(ia * 5 + ib, minlength=25).reshape(5, 5).astype(float)
    return kappa_cuadratica(conf) if conf.sum() else np.nan


def contraste_kappa(pares: pd.DataFrame, rng, n: int = 4999) -> dict:
    """pares: fecha, a, b (clases SS…SB). H0: kappa ≤ 0. Remuestrea fechas con el bootstrap estacionario (las
    decisiones de un mismo día y de días seguidos no son independientes; longitud de bloque de Politis y White sobre
    la proporción diaria de coincidencias); p unilateral con la distribución centrada en cero: P(κ* − κ̂ ≥ κ̂)."""
    idx = {c: i for i, c in enumerate(et.CLASES)}
    pares = pares[pares["a"].isin(idx) & pares["b"].isin(idx)].copy()
    if pares.empty:
        return {"efecto": np.nan, "p": np.nan, "ic": (np.nan, np.nan), "sesiones": 0, "n": 0}
    pares["ia"], pares["ib"] = pares["a"].map(idx), pares["b"].map(idx)
    por_dia = [(g["ia"].to_numpy(), g["ib"].to_numpy()) for _, g in pares.groupby("fecha")]
    k_hat = _kappa_codigos(pares["ia"].to_numpy(), pares["ib"].to_numpy())
    T = len(por_dia)
    if T < 3:
        return {"efecto": k_hat, "p": np.nan, "ic": (np.nan, np.nan), "sesiones": T, "n": len(pares)}
    b = longitud_bloque([np.mean(a == c) for a, c in por_dia])
    boot = np.empty(n)
    for r, dias in enumerate(indices_estacionarios(T, b, n, rng)):
        ia = np.concatenate([por_dia[d][0] for d in dias])
        ib = np.concatenate([por_dia[d][1] for d in dias])
        boot[r] = _kappa_codigos(ia, ib)
    boot = boot[np.isfinite(boot)]
    p = float((np.sum(boot - k_hat >= k_hat) + 1) / (len(boot) + 1))
    return {"efecto": k_hat, "p": p, "ic": tuple(np.percentile(boot, [2.5, 97.5])), "sesiones": T, "n": len(pares)}


def contraste_kappa_permutacion(pares: pd.DataFrame, rng, n: int = 4999) -> dict:
    """pares: valor, fecha, a, b. H0: el PM no coincide con Investing en un valor más que con Investing en
    otros valores los mismos días. Se recalcula la kappa emparejando las decisiones del PM de cada valor con
    las de Investing de otro valor (permutaciones sin puntos fijos), mismas fechas. Conserva la
    persistencia de cada serie y el «humor» común del mercado, que hacen que el bootstrap de fechas rechace
    de más (potencia.py). p unilateral: P(κ_perm ≥ κ̂)."""
    idx = {c: i for i, c in enumerate(et.CLASES)}
    pares = pares[pares["a"].isin(idx) & pares["b"].isin(idx)].copy()
    vals = sorted(pares["valor"].unique())
    if len(pares) == 0 or len(vals) < 3:
        return {"efecto": np.nan, "p": np.nan, "ic": (np.nan, np.nan), "sesiones": pares["fecha"].nunique(), "n": len(pares)}
    A = pares.pivot_table(index="fecha", columns="valor", values="a", aggfunc="last").reindex(columns=vals)
    B = pares.pivot_table(index="fecha", columns="valor", values="b", aggfunc="last").reindex(columns=vals)
    A = A.apply(lambda c: c.map(idx)).to_numpy(float)
    B = B.apply(lambda c: c.map(idx)).to_numpy(float)

    def k_de(perm):
        Bp = B[:, perm]
        ok = np.isfinite(A) & np.isfinite(Bp)
        return _kappa_codigos(A[ok].astype(int), Bp[ok].astype(int)) if ok.any() else np.nan
    k_hat = k_de(np.arange(len(vals)))
    perm_k = []
    while len(perm_k) < n:
        p_ = rng.permutation(len(vals))
        if np.any(p_ == np.arange(len(vals))):
            continue
        perm_k.append(k_de(p_))
    perm_k = np.array(perm_k)
    perm_k = perm_k[np.isfinite(perm_k)]
    p = float((np.sum(perm_k >= k_hat) + 1) / (len(perm_k) + 1))
    return {"efecto": k_hat, "p": p, "ic": (np.nan, np.nan), "nula_95": tuple(np.percentile(perm_k, [2.5, 97.5])),
            "sesiones": pares["fecha"].nunique(), "n": len(pares), "kappa_nula_media": float(perm_k.mean())}


# ---------------------------------------------------------------------------
# Correcciones por comparaciones múltiples y regresión
# ---------------------------------------------------------------------------

def benjamini_hochberg(p: list) -> list:
    """p ajustadas de Benjamini y Hochberg (1995): min_{j≥i} m·p_(j)/j, con NaN fuera."""
    p = np.asarray(p, float)
    ok = ~np.isnan(p)
    out = np.full(len(p), np.nan)
    if ok.any():
        idx = np.where(ok)[0][np.argsort(p[ok])]
        m = len(idx)
        adj = np.minimum(1.0, p[idx] * m / np.arange(1, m + 1))
        out[idx] = np.minimum.accumulate(adj[::-1])[::-1]
    return list(out)


def ols_hac(y: np.ndarray, X: np.ndarray, lags: int = 5) -> tuple[np.ndarray, np.ndarray, float]:
    """MCO con errores de Newey-West (Bartlett, `lags` retardos, sin corrección de muestra pequeña).
    Devuelve coeficientes, errores típicos y R²."""
    y, X = np.asarray(y, float), np.asarray(X, float)
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    T = len(y)
    XtXi = np.linalg.pinv(X.T @ X)
    u = X * e[:, None]
    S = u.T @ u
    for l in range(1, min(lags, T - 1) + 1):
        g = u[l:].T @ u[:-l]
        S += (1 - l / (lags + 1)) * (g + g.T)
    V = XtXi @ S @ XtXi
    r2 = 1 - (e @ e) / (((y - y.mean()) ** 2).sum()) if T > 1 and np.any(y != y.mean()) else np.nan
    return b, np.sqrt(np.maximum(np.diag(V), 0)), float(r2)


# ---------------------------------------------------------------------------
# Predicción: Pesaran-Timmermann y McNemar
# ---------------------------------------------------------------------------

def pesaran_timmermann(prevista, real) -> dict:
    """Contraste de Pesaran y Timmermann (1992) de acierto direccional: H0, la dirección prevista es independiente
    de la realizada. P = aciertos; P* = Py·Px + (1−Py)(1−Px); PT = (P − P*)/√(V(P) − V(P*)) ~ N(0, 1); p unilateral
    (H1: acierta más que por azar). Entradas: signos (+1/−1); los ceros se quitan."""
    a = pd.DataFrame({"x": np.sign(np.asarray(prevista, float)), "y": np.sign(np.asarray(real, float))}).dropna()
    a = a[(a["x"] != 0) & (a["y"] != 0)]
    n = len(a)
    if n < 10:
        return {"n": n, "acierto": np.nan, "acierto_azar": np.nan, "est": np.nan, "p": np.nan}
    x, y = (a["x"] > 0).to_numpy(), (a["y"] > 0).to_numpy()
    P = float(np.mean(x == y))
    px, py = x.mean(), y.mean()
    Pe = py * px + (1 - py) * (1 - px)
    vP = Pe * (1 - Pe) / n
    vPe = ((2 * py - 1) ** 2 * px * (1 - px) / n + (2 * px - 1) ** 2 * py * (1 - py) / n
           + 4 * py * px * (1 - py) * (1 - px) / n ** 2)
    v = vP - vPe
    est = (P - Pe) / np.sqrt(v) if v > 0 else np.nan
    return {"n": n, "acierto": P, "acierto_azar": float(Pe), "est": float(est) if np.isfinite(est) else np.nan,
            "p": float(stats.norm.sf(est)) if np.isfinite(est) else np.nan}


def mcnemar(acierto_a, acierto_b) -> dict:
    """McNemar (1947) para aciertos emparejados de dos fuentes sobre las mismas decisiones: solo cuentan los pares
    discordantes; p bilateral exacta (binomial de n_ab + n_ba con 1/2) y χ² con corrección de continuidad."""
    a = pd.DataFrame({"a": acierto_a, "b": acierto_b}).dropna().astype(bool)
    n01 = int((a["a"] & ~a["b"]).sum())
    n10 = int((~a["a"] & a["b"]).sum())
    m = n01 + n10
    if m == 0:
        return {"n": len(a), "solo_a": n01, "solo_b": n10, "chi2": np.nan, "p": 1.0 if len(a) else np.nan}
    chi2 = (abs(n01 - n10) - 1) ** 2 / m
    return {"n": len(a), "solo_a": n01, "solo_b": n10, "chi2": float(chi2),
            "p": float(stats.binomtest(min(n01, n10), m, 0.5).pvalue)}


# ---------------------------------------------------------------------------
# Cartera: diferencia de Sharpe (Ledoit y Wolf, 2008) y Sharpe deflactado
# ---------------------------------------------------------------------------

def _parzen(x: np.ndarray) -> np.ndarray:
    x = np.abs(x)
    return np.where(x <= 0.5, 1 - 6 * x ** 2 + 6 * x ** 3, np.where(x <= 1, 2 * (1 - x) ** 3, 0.0))


def _hac_parzen(V: np.ndarray) -> np.ndarray:
    """Matriz HAC con núcleo de Parzen y ancho de banda automático de Andrews (1991) con AR(1) por columna."""
    T, k = V.shape
    Vc = V - V.mean(axis=0)
    num = den = 0.0
    for j in range(k):
        v = Vc[:, j]
        if not np.any(v[1:]) or v[:-1] @ v[:-1] == 0:
            continue
        rho = float(np.clip(v[1:] @ v[:-1] / (v[:-1] @ v[:-1]), -0.97, 0.97))
        s2 = float(np.mean((v[1:] - rho * v[:-1]) ** 2))
        num += 4 * rho ** 2 * s2 ** 2 / (1 - rho) ** 8
        den += s2 ** 2 / (1 - rho) ** 4
    banda = 2.6614 * (num / den * T) ** 0.2 if den > 0 and num > 0 else 1.0
    S = Vc.T @ Vc / T
    for l in range(1, T):
        w = float(_parzen(np.array([l / banda]))[0])
        if w == 0:
            break
        G = Vc[l:].T @ Vc[:-l] / T
        S += w * (G + G.T)
    return S * T / (T - 4) if T > 4 else S


def _delta_sharpe(m: np.ndarray) -> tuple[float, np.ndarray]:
    """Diferencia de Sharpe a partir de (μ1, μ2, E r1², E r2²) y su gradiente (Ledoit y Wolf, 2008, ec. 2)."""
    a1, a2, b1, b2 = m
    v1, v2 = b1 - a1 ** 2, b2 - a2 ** 2
    d = a1 / np.sqrt(v1) - a2 / np.sqrt(v2)
    g = np.array([b1 / v1 ** 1.5, -b2 / v2 ** 1.5, -a1 / (2 * v1 ** 1.5), a2 / (2 * v2 ** 1.5)])
    return float(d), g


def sharpe_ledoit_wolf(r1, r2, rf_anual: float, rng, n: int = 4999, b: float | None = None) -> dict:
    """H0: Sharpe(r1) = Sharpe(r2), con rentabilidades diarias emparejadas. Ledoit y Wolf (2008), inferencia por
    bootstrap studentizado: Δ̂ y su error típico HAC (Parzen, Andrews); en cada remuestra del bootstrap estacionario,
    Δ* y su error típico por bloques; p = P(|Δ* − Δ̂|/se* ≥ |Δ̂|/se). Δ anualizada (×√252) en la salida."""
    from tfg.comun.rendimiento import ANUAL, rf_diario
    a = pd.concat([pd.Series(r1).rename("a"), pd.Series(r2).rename("b")], axis=1).dropna()
    T = len(a)
    if T < 20 or a["a"].std() == 0 or a["b"].std() == 0:
        return {"sesiones": T, "sharpe_1": np.nan, "sharpe_2": np.nan, "diferencia": np.nan, "p": np.nan,
                "ic": (np.nan, np.nan)}
    x = a.to_numpy() - rf_diario(rf_anual)
    Y = np.column_stack([x, x ** 2])
    d_hat, g = _delta_sharpe(Y.mean(axis=0))
    se = float(np.sqrt(max(g @ _hac_parzen(Y) @ g, 1e-300) / T))
    b = b or max(longitud_bloque(x[:, 0] - x[:, 1]), 2.0)
    lb = max(int(round(b)), 1)
    tst, dif = [], []
    for idx in indices_estacionarios(T, b, n, rng):
        Ys = Y[idx]
        d_s, g_s = _delta_sharpe(Ys.mean(axis=0))
        nb = T // lb
        Z = (Ys[:nb * lb] - Ys.mean(axis=0)).reshape(nb, lb, 4).sum(axis=1) / np.sqrt(lb)
        Psi = Z.T @ Z / nb
        se_s = np.sqrt(max(g_s @ Psi @ g_s, 1e-300) / T)
        tst.append(abs(d_s - d_hat) / se_s)
        dif.append(d_s)
    tst = np.array(tst)
    p = float((np.sum(tst >= abs(d_hat) / se) + 1) / (len(tst) + 1))
    q = np.percentile(tst, 95)
    k = np.sqrt(ANUAL) * np.sqrt((T - 1) / T)        # al Sharpe del TFG (desviación con T − 1), anualizado
    return {"sesiones": T, "sharpe_1": float(x[:, 0].mean() / x[:, 0].std(ddof=1) * np.sqrt(ANUAL)),
            "sharpe_2": float(x[:, 1].mean() / x[:, 1].std(ddof=1) * np.sqrt(ANUAL)), "diferencia": d_hat * k, "se": se * k,
            "p": p, "ic": ((d_hat - q * se) * k, (d_hat + q * se) * k), "bloque": b}


EULER = 0.5772156649015329


def psr_de(sr: float, T: int, g3: float, g4: float, sr_ref: float) -> float:
    """Φ((SR̂ − SR*)·√(T−1)/√(1 − γ3·SR̂ + (γ4 − 1)/4·SR̂²)), con SR diarios y γ4 la curtosis (no el exceso)."""
    den = 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2
    return float(stats.norm.cdf((sr - sr_ref) * np.sqrt(T - 1) / np.sqrt(den))) if den > 0 and T > 1 else np.nan


def sr0_pruebas(var_sr: float, N: int) -> float:
    """Sharpe máximo esperado de N pruebas sin habilidad (Bailey y López de Prado, 2014):
    √V[SR]·((1 − γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e)))."""
    if N <= 1 or not np.isfinite(var_sr) or var_sr <= 0:
        return 0.0
    return float(np.sqrt(var_sr) * ((1 - EULER) * stats.norm.ppf(1 - 1 / N) + EULER * stats.norm.ppf(1 - 1 / (N * np.e))))


def sharpe_probabilistico(r, sr_ref: float, rf_anual: float = 0.0) -> float:
    """PSR (Bailey y López de Prado, 2012): P(SR verdadero > sr_ref) con el SR diario, la asimetría y la curtosis
    de la serie. sr_ref en unidades diarias."""
    from tfg.comun.rendimiento import rf_diario
    x = np.asarray(pd.Series(r).dropna(), float) - rf_diario(rf_anual)
    T = len(x)
    if T < 10 or x.std(ddof=1) == 0:
        return np.nan
    return psr_de(x.mean() / x.std(ddof=1), T, stats.skew(x), stats.kurtosis(x, fisher=False), sr_ref)


def sharpe_deflactado(r, sharpes_pruebas, rf_anual: float = 0.0) -> dict:
    """DSR (Bailey y López de Prado, 2014): PSR frente al Sharpe máximo esperado de N pruebas sin habilidad,
    SR0 = √V[SR]·((1 − γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e))), con V[SR] la varianza de los Sharpe diarios de las
    N pruebas (sharpes_pruebas, diarios) y γ la constante de Euler-Mascheroni. Con N = 1, SR0 = 0 (PSR)."""
    s = np.asarray([v for v in sharpes_pruebas if np.isfinite(v)], float)
    N = len(s)
    sr0 = sr0_pruebas(float(s.var(ddof=1)) if N > 1 else np.nan, N)
    return {"pruebas": N, "sr0_diario": sr0, "sr0_anual": sr0 * np.sqrt(252), "dsr": sharpe_probabilistico(r, sr0, rf_anual),
            "psr_0": sharpe_probabilistico(r, 0.0, rf_anual)}


# ---------------------------------------------------------------------------
# Selección: Model Confidence Set, Reality Check y SPA, PBO
# ---------------------------------------------------------------------------

def model_confidence_set(perdidas: pd.DataFrame, rng, alfa: float = 0.10, n: int = 4999,
                         b: float | None = None) -> pd.DataFrame:
    """Model Confidence Set (Hansen, Lunde y Nason, 2011) con el estadístico T_max: en cada paso, t_i = d̄_i·/√var̂
    con d_i· = L_i − media de L en el conjunto; se elimina el de mayor t si p < alfa. Varianzas y distribución de
    T_max por el bootstrap estacionario. perdidas: sesiones × modelos (cuanto más baja, mejor), sin NaN.
    Devuelve por modelo el orden de eliminación, su p del MCS (monótona) y si queda dentro del conjunto."""
    L = perdidas.dropna()
    nombres = list(L.columns)
    T, m = L.shape
    if T < 10 or m < 2:
        return pd.DataFrame({"modelo": nombres, "p_mcs": np.nan, "dentro": np.nan, "eliminado_en": np.nan})
    X = L.to_numpy(float)
    b = b or max(longitud_bloque(X.mean(axis=1)), 1.0)
    idx = indices_estacionarios(T, b, n, rng)
    medias = X.mean(axis=0)
    boot = np.stack([X[i].mean(axis=0) for i in idx])          # n × m
    vivos = list(range(m))
    p_acum, filas = 0.0, []
    paso = 0
    while len(vivos) > 1:
        paso += 1
        dbar = medias[vivos] - medias[vivos].mean()
        dstar = boot[:, vivos] - boot[:, vivos].mean(axis=1, keepdims=True)
        var = ((dstar - dbar) ** 2).mean(axis=0)
        var = np.where(var > 0, var, np.nan)
        t = dbar / np.sqrt(var)
        if not np.isfinite(t).any():               # las que quedan tienen pérdidas idénticas: no se distinguen
            break
        tmax = np.nanmax(t)
        tstar = np.nanmax((dstar - dbar) / np.sqrt(var), axis=1)
        p = float(np.mean(tstar >= tmax))
        p_acum = max(p_acum, p)
        e = vivos[int(np.nanargmax(t))]
        filas.append({"modelo": nombres[e], "p_mcs": p_acum, "eliminado_en": paso})
        vivos.remove(e)
    filas += [{"modelo": nombres[v], "p_mcs": 1.0, "eliminado_en": np.nan} for v in vivos]
    out = pd.DataFrame(filas)
    out["dentro"] = out["p_mcs"] >= alfa
    out["perdida_media"] = out["modelo"].map(dict(zip(nombres, medias)))
    return out.sort_values("p_mcs", ascending=False).reset_index(drop=True)


def spa(referencia: pd.Series, alternativas: pd.DataFrame, rng, n: int = 4999, b: float | None = None) -> dict:
    """Reality Check (White, 2000) y SPA (Hansen, 2005). H0: ninguna alternativa supera a la referencia.
    Entradas: rendimientos por sesión (cuanto más alto, mejor; por ejemplo la rentabilidad diaria o la recompensa
    media del día). d_k = alt_k − referencia. RC: max_k √T·d̄_k frente a max_k √T·(d̄*_k − d̄_k). SPA: studentizado y
    sin las alternativas claramente peores (g_c: d̄_k·1{√T·d̄_k/ω̂_k ≥ −√(2·log log T)}); también las cotas inferior
    (g_l = max(d̄, 0)) y superior (g_u = d̄, el RC studentizado)."""
    D = alternativas.sub(referencia, axis=0).dropna()
    T, m = D.shape
    if T < 10 or m == 0:
        return {"sesiones": T, "alternativas": m, "p_rc": np.nan, "p_spa": np.nan, "p_spa_l": np.nan, "p_spa_u": np.nan,
                "mejor": None}
    X = D.to_numpy(float)
    dbar = X.mean(axis=0)
    b = b or max(longitud_bloque(X.mean(axis=1)), 1.0)
    boot = np.stack([X[i].mean(axis=0) for i in indices_estacionarios(T, b, n, rng)])
    rT = np.sqrt(T)
    w = np.sqrt(((rT * (boot - dbar)) ** 2).mean(axis=0))
    w = np.where(w > 0, w, np.nan)
    V = float(np.max(rT * dbar))
    Vs = np.max(rT * (boot - dbar), axis=1)
    t_spa = max(float(np.nanmax(rT * dbar / w)), 0.0)
    umbral = -np.sqrt(2 * np.log(np.log(T))) if T > 15 else -np.inf
    g = {"c": np.where(rT * dbar / w >= umbral, dbar, 0.0), "l": np.maximum(dbar, 0.0), "u": dbar}
    p = {k: float(np.mean(np.maximum(np.nanmax(rT * (boot - gk) / w, axis=1), 0.0) > t_spa)) for k, gk in g.items()}
    return {"sesiones": T, "alternativas": m, "mejor": D.columns[int(np.argmax(dbar))], "ventaja_mejor": float(dbar.max()),
            "p_rc": float(np.mean(Vs > V)), "p_spa": p["c"], "p_spa_l": p["l"], "p_spa_u": p["u"], "bloque": b}


def pbo(rendimientos: pd.DataFrame, grupos: int = 16) -> dict:
    """Probabilidad de sobreajuste del backtest por validación cruzada simétrica combinatoria (Bailey, Borwein,
    López de Prado y Zhu, 2017). Parte las sesiones en `grupos` bloques seguidos; en cada una de las C(S, S/2)
    combinaciones, elige la estrategia de más Sharpe dentro de muestra y mira su rango fuera de muestra:
    ω̄ = rango/(N + 1), λ = log(ω̄/(1 − ω̄)). PBO = P(λ ≤ 0). También la degradación (pendiente del Sharpe fuera de
    muestra sobre el de dentro) y la probabilidad de que la elegida pierda fuera de muestra."""
    from itertools import combinations
    M = rendimientos.dropna()
    T, N = M.shape
    S = grupos - grupos % 2
    if N < 2 or T < 2 * S:
        return {"pbo": np.nan, "combinaciones": 0, "estrategias": N, "sesiones": T}
    X = M.to_numpy(float)
    cortes = np.array_split(np.arange(T), S)
    n_g = np.array([len(c) for c in cortes], float)
    s1 = np.stack([X[c].sum(axis=0) for c in cortes])
    s2 = np.stack([(X[c] ** 2).sum(axis=0) for c in cortes])

    def sr(sel):
        n = n_g[sel].sum()
        mu = s1[sel].sum(axis=0) / n
        var = (s2[sel].sum(axis=0) - n * mu ** 2) / (n - 1)
        return np.where(var > 0, mu / np.sqrt(np.where(var > 0, var, 1)), 0.0)
    lam, sr_in, sr_out = [], [], []
    todos = set(range(S))
    for c in combinations(range(S), S // 2):
        dentro = list(c)
        fuera = sorted(todos - set(c))
        a, o = sr(dentro), sr(fuera)
        k = int(np.argmax(a))
        rango = 1 + int(np.sum(o < o[k])) + 0.5 * int(np.sum(o == o[k]) - 1)
        w = rango / (N + 1)
        lam.append(np.log(w / (1 - w)))
        sr_in.append(a[k])
        sr_out.append(o[k])
    lam, sr_in, sr_out = map(np.array, (lam, sr_in, sr_out))
    pend = float(np.polyfit(sr_in, sr_out, 1)[0]) if np.ptp(sr_in) > 0 else np.nan
    return {"pbo": float(np.mean(lam <= 0)), "combinaciones": len(lam), "estrategias": N, "sesiones": T,
            "lambda_mediana": float(np.median(lam)), "degradacion": pend, "p_perdida": float(np.mean(sr_out < 0))}


def fisher_proporciones(k1: int, n1: int, k2: int, n2: int) -> dict:
    """Diferencia de dos proporciones (k1/n1 − k2/n2) con la prueba exacta de Fisher, bilateral."""
    if n1 == 0 or n2 == 0:
        return {"p1": np.nan, "p2": np.nan, "diferencia": np.nan, "p": np.nan}
    p = stats.fisher_exact([[k1, n1 - k1], [k2, n2 - k2]]).pvalue
    return {"p1": k1 / n1, "p2": k2 / n2, "diferencia": k1 / n1 - k2 / n2, "p": float(p)}


def permutacion_medias(a, b, rng, n: int = 10000) -> float:
    """Contraste de permutación de dos muestras independientes: H0, misma distribución; estadístico, la diferencia
    de medias; p bilateral (|dif*| ≥ |dif|, con +1 en numerador y denominador). Menos de dos datos en una: NaN."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 2 or len(b) < 2:
        return np.nan
    obs = a.mean() - b.mean()
    todo = np.concatenate([a, b])
    cuenta = 0
    for _ in range(n):
        rng.shuffle(todo)
        cuenta += abs(todo[:len(a)].mean() - todo[len(a):].mean()) >= abs(obs)
    return (cuenta + 1) / (n + 1)


def psi(referencia, actual, cortes=None, clases=None, eps: float = 1e-4) -> float:
    """Índice de estabilidad de la población, Σ (a − r)·ln(a / r), entre la distribución de referencia y la actual.
    Categórico con `clases` (por ejemplo, los cinco ratings); numérico con `cortes` (por defecto, los deciles de la
    referencia). Las proporciones vacías se sustituyen por eps. Menos de 0,10, estable; de 0,10 a 0,25, cambio
    moderado; más de 0,25, cambio grande (umbrales habituales en la industria). NaN si falta alguna muestra."""
    ref = pd.Series(referencia).dropna()
    act = pd.Series(actual).dropna()
    if ref.empty or act.empty:
        return np.nan
    if clases is not None:
        r = ref.value_counts(normalize=True).reindex(clases, fill_value=0.0).to_numpy(float)
        a = act.value_counts(normalize=True).reindex(clases, fill_value=0.0).to_numpy(float)
    else:
        ref, act = ref.astype(float), act.astype(float)
        if cortes is None:
            cortes = np.unique(np.quantile(ref, np.linspace(0.1, 0.9, 9)))
        bordes = np.concatenate([[-np.inf], np.asarray(cortes, float), [np.inf]])
        r = np.histogram(ref, bordes)[0] / len(ref)
        a = np.histogram(act, bordes)[0] / len(act)
    r, a = np.clip(r, eps, None), np.clip(a, eps, None)
    return float(np.sum((a - r) * np.log(a / r)))


def contraste_psi(referencia, actual, rng, clases=None, n: int = 999) -> dict:
    """PSI y su p por permutación (H0: las dos muestras vienen de la misma distribución). Con pocas decisiones el PSI
    sale alto solo por azar (su valor esperado bajo H0 es del orden de (k − 1)·(1/n₁ + 1/n₂)), así que el semáforo
    del seguimiento exige las dos cosas: PSI por encima del umbral y p pequeño. Los cortes numéricos se fijan con la
    referencia y no cambian en las permutaciones."""
    ref = pd.Series(referencia).dropna().to_numpy()
    act = pd.Series(actual).dropna().to_numpy()
    if len(ref) < 2 or len(act) < 2:
        return {"psi": np.nan, "p": np.nan, "n_ref": len(ref), "n_act": len(act)}
    cortes = None if clases is not None else np.unique(np.quantile(ref.astype(float), np.linspace(0.1, 0.9, 9)))
    obs = psi(ref, act, cortes=cortes, clases=clases)
    todo = np.concatenate([ref, act])
    mayor = 0
    for _ in range(n):
        rng.shuffle(todo)
        mayor += psi(todo[:len(ref)], todo[len(ref):], cortes=cortes, clases=clases) >= obs - 1e-12
    return {"psi": obs, "p": (mayor + 1) / (n + 1), "n_ref": len(ref), "n_act": len(act)}
