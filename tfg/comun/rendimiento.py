"""
Métricas de rendimiento: una sola implementación para todas las fuentes y todas las carteras.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Validación (define cómo se mide el rendimiento); la valida validacion_lod2.py (bloque F)
Cuándo corre: se importa
Lee: nada
Escribe: nada

Tres niveles, como pide el TFG:
  1. Calidad de la recomendación (clasificación): exactitud y exactitud equilibrada, matriz de confusión, precisión,
     recall y F1 por clase, F1 macro, kappa de Cohen y kappa ponderada cuadrática; con probabilidades, Brier
     multiclase, log loss y curva de calibración (error de calibración esperado).
  2. Calidad de la predicción numérica: MAE, RMSE, U de Theil (frente a prever cero), acierto direccional y
     coeficiente de información por fecha (IC de Pearson y Rank IC de Spearman, con su ICIR).
  3. Resultado económico de la cartera, siempre neto de costes: rentabilidad acumulada y anualizada, volatilidad,
     Sharpe, Sortino, Omega, Calmar, caída máxima y su duración, días ganadores; frente a una referencia, tracking
     error, information ratio y alfa de Jensen con su beta; por operación (cada estancia de un valor en la cartera),
     porcentaje de ganadoras, factor de beneficio y ganancia media frente a pérdida media; y rotación anual.
Una sola convención en todo el TFG: tipo libre de riesgo diario (1 + rf)^(1/252) − 1 con el rf del plan (€STR medio
del periodo); rentabilidad anualizada solo con 63 sesiones o más y Calmar solo con 756 (36 meses, como Young). Los
contrastes (Diebold-Mariano, Pesaran-Timmermann, McNemar, Ledoit-Wolf, MCS, SPA, Sharpe deflactado, PBO) están en
tfg.comun.estadistica. La réplica histórica de FINSABER conserva la convención del artículo (tfg.comun.estrategias).
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy import stats

ANUAL = 252
MIN_ANUALIZAR = 63
MIN_CALMAR = 756
TIPO_LIBRE = 0.0          # solo si no hay €STR anotado ni --rf (se avisa en el informe)


def tipo_libre(ruta, inicio=None, fin=None) -> float | None:
    """€STR medio del periodo, en tanto por uno, a partir de estr.csv (fecha,tipo; el tipo en % como lo publica el
    BCE). None si no hay fichero o no tiene datos del periodo."""
    from pathlib import Path
    if not ruta or not Path(ruta).exists():
        return None
    try:
        d = pd.read_csv(ruta, comment="#")
    except (pd.errors.EmptyDataError, ValueError):
        return None
    if d.empty or not {"fecha", "tipo"} <= set(d.columns):
        return None
    d["fecha"] = pd.to_datetime(d["fecha"], errors="coerce")
    d["tipo"] = pd.to_numeric(d["tipo"], errors="coerce")
    d = d.dropna()
    if inicio is not None:
        d = d[d["fecha"] >= pd.Timestamp(inicio)]
    if fin is not None:
        d = d[d["fecha"] <= pd.Timestamp(fin)]
    return float(d["tipo"].mean() / 100) if len(d) else None


def resolver_rf(args, inicio=None, fin=None) -> tuple[float, str]:
    """El tipo libre de riesgo de todos los scripts: --rf si se da; si no, el €STR medio del periodo de --estr;
    si tampoco, TIPO_LIBRE. Devuelve el tipo y de dónde sale (para el informe)."""
    rf = getattr(args, "rf", None)
    if rf is not None:
        return float(rf), f"--rf {rf:.4%}"
    t = tipo_libre(getattr(args, "estr", None), inicio, fin)
    if t is not None:
        return t, f"€STR medio del periodo ({t:.4%})"
    return TIPO_LIBRE, f"sin €STR anotado: {TIPO_LIBRE:.2%}"


# ---------------------------------------------------------------------------
# 3) Cartera
# ---------------------------------------------------------------------------

def rf_diario(rf_anual: float) -> float:
    return (1 + rf_anual) ** (1 / ANUAL) - 1


def caidas(r: pd.Series) -> dict:
    """Caídas con el capital inicial como primer máximo."""
    valor = np.concatenate([[1.0], np.cumprod(1 + np.asarray(r, float))])
    pico = np.maximum.accumulate(valor)
    dd = valor / pico - 1
    duraciones, actual = [], 0
    for x in dd[1:]:
        if x < 0:
            actual += 1
        else:
            if actual:
                duraciones.append(actual)
            actual = 0
    return {"caida_maxima": float(dd.min()), "caida_actual": float(dd[-1]),
            "duracion_actual": actual, "duracion_maxima": max(duraciones + [actual])}


def sharpe(r: pd.Series, rf_anual: float) -> float:
    x = r - rf_diario(rf_anual)
    sd = r.std(ddof=1)
    return float(x.mean() / sd * np.sqrt(ANUAL)) if len(r) > 1 and sd > 0 else np.nan


def semidesviacion(r: pd.Series, umbral: float) -> float:
    return float(np.sqrt(np.mean(np.minimum(np.asarray(r, float) - umbral, 0) ** 2)))


def sortino(r: pd.Series, rf_anual: float) -> float:
    u = rf_diario(rf_anual)
    sd = semidesviacion(r, u)
    return float((r.mean() - u) / sd * np.sqrt(ANUAL)) if sd > 0 else np.nan


def omega(r: pd.Series, umbral: float) -> float:
    arriba = np.clip(np.asarray(r, float) - umbral, 0, None).sum()
    abajo = np.clip(umbral - np.asarray(r, float), 0, None).sum()
    return float(arriba / abajo) if abajo > 0 else np.nan


def seguimiento(r: pd.Series, rb: pd.Series) -> tuple[float, float]:
    """Tracking error anual e information ratio frente a la referencia."""
    a = (r - rb.reindex(r.index)).dropna()
    if len(a) < 2 or a.std(ddof=1) == 0:
        return np.nan, np.nan
    return float(a.std(ddof=1) * np.sqrt(ANUAL)), float(a.mean() / a.std(ddof=1) * np.sqrt(ANUAL))


def dias(r: pd.Series) -> dict:
    """Por sesiones: porcentaje de días ganadores, factor de beneficio (= Omega con umbral 0) y ganancia media
    entre pérdida media."""
    x = np.asarray(r, float)
    g, p = x[x > 0], x[x < 0]
    return {"dias_ganadores": float((x > 0).mean()) if len(x) else np.nan,
            "factor_beneficio_diario": float(g.sum() / -p.sum()) if len(p) else np.nan,
            "ganancia_perdida_diaria": float(g.mean() / -p.mean()) if len(g) and len(p) else np.nan}


def resultados(r: pd.Series, rb: pd.Series | None, rf_anual: float) -> dict:
    """Métricas de una serie de rentabilidades diarias (reales, después de costes) con las reglas del TFG."""
    r = pd.Series(r).dropna()
    n = len(r)
    if n == 0:
        return {"sesiones": 0}
    cd = caidas(r)
    acum = float((1 + r).prod() - 1)
    te, ir = seguimiento(r, rb) if rb is not None else (np.nan, np.nan)
    anual = (1 + acum) ** (ANUAL / n) - 1 if n >= MIN_ANUALIZAR else np.nan
    return {"sesiones": n, "rentabilidad": acum, "rentabilidad_anualizada": anual,
            "volatilidad_diaria": float(r.std(ddof=1)) if n > 1 else np.nan,
            "volatilidad_anual": float(r.std(ddof=1) * np.sqrt(ANUAL)) if n > 1 else np.nan,
            **cd, "calmar": (anual / abs(cd["caida_maxima"]) if n >= MIN_CALMAR and cd["caida_maxima"] < 0 else np.nan),
            "sharpe": sharpe(r, rf_anual), "sortino": sortino(r, rf_anual),
            "omega": omega(r, rf_diario(rf_anual)), "tracking_error": te, "information_ratio": ir, **dias(r)}


def frente_a(r: pd.Series, rb: pd.Series, rf_anual: float, retardos: int = 5) -> dict:
    """Frente a una referencia (el índice): tracking error, information ratio y la regresión de Jensen,
    r − rf = α + β·(rb − rf) + ε, con errores de Newey-West; α diaria y, con 63 sesiones o más, anualizada (×252)."""
    from tfg.comun.estadistica import ols_hac
    a = pd.concat([r.rename("r"), rb.rename("b")], axis=1).dropna()
    te, ir = seguimiento(a["r"], a["b"])
    out = {"tracking_error": te, "information_ratio": ir, "alfa_diaria": np.nan, "alfa_anual": np.nan, "t_alfa": np.nan,
           "beta": np.nan}
    if len(a) < 10 or a["b"].std() == 0:
        return out
    u = rf_diario(rf_anual)
    b, se, r2 = ols_hac((a["r"] - u).to_numpy(), np.column_stack([np.ones(len(a)), (a["b"] - u).to_numpy()]), retardos)
    out.update({"alfa_diaria": float(b[0]), "alfa_anual": float(b[0] * ANUAL) if len(a) >= MIN_ANUALIZAR else np.nan,
                "t_alfa": float(b[0] / se[0]) if se[0] > 0 else np.nan, "beta": float(b[1]), "r2": r2})
    return out


def rotacion_anual(diario: pd.DataFrame) -> float:
    """Suma de |Δw| de los reajustes por año de sesiones (1 = renovar la cartera entera una vez al año)."""
    if "rotacion" not in diario:
        return np.nan
    d = diario.dropna(subset=["retorno"]) if "retorno" in diario else diario
    return float(d["rotacion"].sum() / len(d) * ANUAL) if len(d) else np.nan


def operaciones(diario: pd.DataFrame, precios: pd.DataFrame, coste_ida=0.0) -> pd.DataFrame:
    """Cada operación es la estancia de un valor en la cartera: entra al cierre de la primera fila con peso y sale
    al cierre de la primera fila sin él (o sigue abierta al final). Resultado: rentabilidad del valor en euros entre
    esos cierres menos el coste de entrada y de salida, y su aportación a la cartera (peso de entrada × resultado).
    coste_ida: tanto por uno de cada compra o venta (número, dict por valor o función de valor y peso)."""
    filas = []
    abiertas = {}
    fechas = list(diario.index)
    for t, fila in diario.iterrows():
        w = json.loads(fila["pesos"]) if isinstance(fila["pesos"], str) else {}
        for v, p in w.items():
            if p > 0 and v not in abiertas:
                abiertas[v] = (t, p)
        for v in [v for v in abiertas if w.get(v, 0) <= 0]:
            filas.append((v, *abiertas.pop(v), t, False))
    if fechas:
        for v, (t0, p) in abiertas.items():
            filas.append((v, t0, p, fechas[-1], True))
    out = []
    for v, t0, p, t1, abierta in filas:
        if v not in precios or t0 not in precios.index or t1 not in precios.index or t1 <= t0:
            continue
        c = (coste_ida(v, p) if callable(coste_ida) else coste_ida.get(v, 0.0) if isinstance(coste_ida, dict)
             else float(coste_ida))
        bruto = float(precios.at[t1, v] / precios.at[t0, v] - 1)
        neto = (1 - c) * (1 + bruto) * (1 - (0.0 if abierta else c)) - 1
        out.append({"valor": v, "entrada": t0, "salida": t1, "sesiones": int(precios.index.get_loc(t1) - precios.index.get_loc(t0)),
                    "peso": p, "resultado": neto, "aportacion": p * neto, "abierta": abierta})
    return pd.DataFrame(out, columns=["valor", "entrada", "salida", "sesiones", "peso", "resultado", "aportacion", "abierta"])


def resumen_operaciones(op: pd.DataFrame) -> dict:
    """Porcentaje de operaciones ganadoras, factor de beneficio (aportaciones ganadoras / perdedoras) y ganancia
    media entre pérdida media; las abiertas se valoran al último cierre."""
    if op is None or op.empty:
        return {"operaciones": 0, "ganadoras": np.nan, "factor_beneficio": np.nan, "ganancia_perdida": np.nan,
                "sesiones_medias": np.nan}
    g, p = op[op["resultado"] > 0], op[op["resultado"] < 0]
    return {"operaciones": len(op), "ganadoras": float((op["resultado"] > 0).mean()),
            "factor_beneficio": float(g["aportacion"].sum() / -p["aportacion"].sum()) if len(p) and p["aportacion"].sum() < 0 else np.nan,
            "ganancia_perdida": float(g["resultado"].mean() / -p["resultado"].mean()) if len(g) and len(p) else np.nan,
            "sesiones_medias": float(op["sesiones"].mean())}


# ---------------------------------------------------------------------------
# 1) Clasificación
# ---------------------------------------------------------------------------

def _kappa(conf: np.ndarray, pesos: str | None) -> float:
    k = conf.shape[0]
    if conf.sum() == 0:
        return np.nan
    o = conf / conf.sum()
    e = np.outer(o.sum(axis=1), o.sum(axis=0))
    i, j = np.indices((k, k))
    w = (i - j) ** 2 / (k - 1) ** 2 if pesos == "cuadratica" else (i != j).astype(float)
    den = (w * e).sum()
    return float(1 - (w * o).sum() / den) if den > 0 else np.nan


def kappa_cuadratica(conf: np.ndarray) -> float:
    """Kappa ponderada cuadrática de una matriz de confusión (la de H3)."""
    return _kappa(np.asarray(conf, float), "cuadratica")


def clasificacion(pred, real, clases: list[str]) -> dict:
    """Métricas de clasificación de una fuente frente a la etiqueta, solo con decisiones ya resueltas. Una
    predicción ilegible o ausente cuenta como fallo (en la exactitud y en el recall), no como una clase; la precisión
    de cada clase se mide sobre lo que la fuente dijo; las kappas, sobre los pares con decisión."""
    pares = [(p, r) for p, r in zip(pred, real) if r in clases]
    n = len(pares)
    if not n:
        return {"n": 0}
    idx = {c: i for i, c in enumerate(clases)}
    k = len(clases)
    conf = np.zeros((k, k))                      # [predicción, realidad]
    sin = np.zeros(k)                            # por clase real, sin decisión legible
    for p, r in pares:
        if p in idx:
            conf[idx[p], idx[r]] += 1
        else:
            sin[idx[r]] += 1
    reales = conf.sum(axis=0) + sin
    predichas = conf.sum(axis=1)
    acierto = np.diag(conf)
    prec = np.divide(acierto, predichas, out=np.full(k, np.nan), where=predichas > 0)
    rec = np.divide(acierto, reales, out=np.full(k, np.nan), where=reales > 0)
    f1 = np.where(np.isfinite(prec) & np.isfinite(rec) & (prec + rec > 0), 2 * prec * rec / np.where(prec + rec > 0, prec + rec, 1),
                  np.where((reales > 0) | (predichas > 0), 0.0, np.nan))
    presentes = (reales > 0) | (predichas > 0)
    return {"n": n, "sin_decision": int(sin.sum()), "exactitud": float(acierto.sum() / n),
            "exactitud_equilibrada": float(np.nanmean(rec[reales > 0])),
            "precision": dict(zip(clases, prec)), "recall": dict(zip(clases, rec)), "f1": dict(zip(clases, f1)),
            "f1_macro": float(np.nanmean(np.where(presentes, np.nan_to_num(f1), np.nan))),
            "kappa_cohen": _kappa(conf, None), "kappa_ponderada": _kappa(conf, "cuadratica"),
            "matriz": pd.DataFrame(conf.astype(int), index=[f"pred_{c}" for c in clases], columns=[f"real_{c}" for c in clases])}


def probabilidades(P: np.ndarray, real, clases: list[str], bins: int = 10) -> dict:
    """Brier multiclase (media de Σ_k (p_k − y_k)²), log loss (−media de log p de la clase real) y curva de
    calibración uno contra el resto: en cada tramo de probabilidad, la media prevista frente a la frecuencia real;
    ECE = media ponderada de |previsto − real|."""
    P = np.asarray(P, float)
    idx = {c: i for i, c in enumerate(clases)}
    ok = np.array([r in idx for r in real]) & np.all(np.isfinite(P), axis=1)
    if not ok.any():
        return {"n": 0}
    P = P[ok] / P[ok].sum(axis=1, keepdims=True)
    Y = np.zeros_like(P)
    Y[np.arange(len(P)), [idx[r] for r, o in zip(real, ok) if o]] = 1.0
    brier = float(((P - Y) ** 2).sum(axis=1).mean())
    logloss = float(-np.log(np.clip((P * Y).sum(axis=1), 1e-15, 1)).mean())
    p, y = P.ravel(), Y.ravel()
    tramo = np.minimum((p * bins).astype(int), bins - 1)
    curva = pd.DataFrame({"tramo": tramo, "p": p, "y": y}).groupby("tramo").agg(prevista=("p", "mean"), real=("y", "mean"),
                                                                               n=("p", "size")).reset_index()
    ece = float((curva["n"] * (curva["prevista"] - curva["real"]).abs()).sum() / curva["n"].sum())
    return {"n": int(ok.sum()), "brier": brier, "log_loss": logloss, "ece": ece, "curva": curva}


# ---------------------------------------------------------------------------
# 2) Predicción numérica
# ---------------------------------------------------------------------------

def error_numerico(prevista, real) -> dict:
    """MAE, RMSE, U de Theil (RMSE entre el de prever cero) y acierto direccional (signos, sin ceros)."""
    a = pd.DataFrame({"p": prevista, "r": real}).dropna()
    if a.empty:
        return {"n": 0}
    e = a["p"] - a["r"]
    rmse = float(np.sqrt((e ** 2).mean()))
    cero = float(np.sqrt((a["r"] ** 2).mean()))
    s = a[(a["p"] != 0) & (a["r"] != 0)]
    return {"n": len(a), "mae": float(e.abs().mean()), "rmse": rmse, "u_theil": rmse / cero if cero > 0 else np.nan,
            "acierto_direccional": float((np.sign(s["p"]) == np.sign(s["r"])).mean()) if len(s) else np.nan}


def ic_por_fecha(df: pd.DataFrame, puntos: str, rentabilidad: str, minimo: int = 5) -> pd.DataFrame:
    """IC (Pearson) y Rank IC (Spearman) entre la señal y la rentabilidad futura de los valores, fecha a fecha (en
    sección cruzada, como AlphaAgent y QuantAgent). Fechas con menos de `minimo` valores o con la señal constante:
    sin IC."""
    filas = []
    for f, g in df.dropna(subset=[puntos, rentabilidad]).groupby("fecha"):
        if len(g) < minimo or g[puntos].nunique() < 2 or g[rentabilidad].nunique() < 2:
            continue
        filas.append({"fecha": f, "n": len(g), "ic": float(np.corrcoef(g[puntos], g[rentabilidad])[0, 1]),
                      "rank_ic": float(stats.spearmanr(g[puntos], g[rentabilidad])[0])})
    return pd.DataFrame(filas, columns=["fecha", "n", "ic", "rank_ic"])


def resumen_ic(serie: pd.DataFrame, h: int) -> dict:
    """Media del IC y del Rank IC, su ICIR (media entre desviación) y el t de Diebold-Mariano HAC de la media
    (las rentabilidades a h sesiones de días seguidos se solapan)."""
    from tfg.comun.estadistica import dm_hac
    if serie is None or len(serie) < 3:
        return {"fechas": 0 if serie is None else len(serie)}
    out = {"fechas": len(serie)}
    for c in ("ic", "rank_ic"):
        x = serie[c].to_numpy()
        sd = x.std(ddof=1)
        t, p = dm_hac(x, h)
        out.update({c: float(x.mean()), f"{c}_ir": float(x.mean() / sd) if sd > 0 else np.nan, f"t_{c}": t, f"p_{c}": p})
    return out
