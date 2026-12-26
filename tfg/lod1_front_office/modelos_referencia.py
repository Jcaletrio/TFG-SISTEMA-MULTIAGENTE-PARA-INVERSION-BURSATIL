#!/usr/bin/env python3
"""
modelos_referencia.py — Modelos matemáticos de referencia, en las mismas condiciones que los agentes.

Oficina: Front Office · Línea: primera línea (LoD1)
Propietario: Front Office (tfg-fo); calibración validada por la LoD2
Cuándo corre: calibrar: antes del 27/12/2026; emitir: cada noche laborable de enero, a la hora de los agentes; exportar: 24/02/2027
Lee: precios y volumen de Yahoo Finance (copia nocturna con huella)
Escribe: modelos_referencia/congelado/, modelos_referencia/vivo/<AAAA-MM-DD_HHMMZ>/

Cuatro condiciones, las mismas para todos los modelos y para el Portfolio Manager:
  Información   solo precios y volumen de cada valor y de su índice local, hasta el cierre de la fecha de la
                decisión, de la copia de datos que se descarga cada noche (un subconjunto de lo que ven los
                agentes, que además leen noticias y datos de la SEC).
  Frecuencia    un rating por valor y día laborable.
  Horizonte     se puntúan con la misma etiqueta de Trading-R1 (3, 7 y 15 sesiones, entrada en el primer
                cierre posterior a la fecha de la decisión).
  Salida        uno de los cinco niveles del PM: Buy, Overweight, Hold, Underweight, Sell (SB, B, H, S, SS).
                · Modelos con una puntuación continua: se corta en los percentiles 3, 15, 53 y 85 de su propia
                  puntuación en la historia anterior al 01/01/2027 sin las últimas 15 sesiones, valor a valor;
                  los valores con menos de 250 sesiones usan los cortes agrupados del resto. Es la misma regla
                  que fija las clases de la etiqueta, así que el modelo reparte sus ratings como las etiquetas.
                · Modelos con probabilidades: la clase con mayor recompensa esperada según la matriz de Trading-R1.
Congelación: todo se calibra y entrena con datos anteriores al 01/01/2027 y queda congelado, con sus huellas
SHA-256, antes del 27/12/2026. En enero no se reentrena nada, igual que los agentes.

Modelos (nombre de la fuente en senales_puntuadas.csv)
  Siempre Hold, Siempre Overweight   suelos sin información (el primero es la mejor clase fija esperada).
  SMA 10/20 (5 niveles)    H1a. (media de 10 / media de 20 − 1) / volatilidad diaria de 20 sesiones. Es el cruce
                           de FINSABER (su signo es el estado dentro/fuera) graduado por su intensidad.
  ARIMA(5,1,0) (5 niveles) H1b. ARIMA(5,1,0) del logaritmo del precio: AR(5) sin constante de los rendimientos
                           logarítmicos, mínimos cuadrados condicionales con las 756 sesiones previas, coeficientes
                           congelados (como FINSABER, sin reestimar). Prevé 16 sesiones y calcula sobre esa
                           trayectoria la misma señal ponderada que la etiqueta (media exponencial anclada a 3, 7 y
                           15 sesiones, dividida por la volatilidad de 20 sesiones hasta la decisión). Valores con
                           menos de 253 sesiones: la media de los coeficientes del resto.
  Regresión logística      H1c (familia secundaria). Multinomial con penalización L2 sobre 22 rasgos de precio y
                           volumen del catálogo Alpha158 de Qlib, con todos los valores juntos y la clase de
                           Trading-R1 como objetivo. Hiperparámetro elegido en 2025-2026 con purga de 30 días.
  Boosting de árboles      Exploratorio. HistGradientBoostingClassifier de scikit-learn (al estilo LightGBM),
                           mismos rasgos y objetivo, sin parada temprana aleatoria.
  Momentum 12-1            Exploratorio. Rendimiento de t−252 a t−21 sesiones dividido por su volatilidad
                           (Moskowitz, Ooi y Pedersen, 2012); con 126 a 251 sesiones usa la historia que hay.
Sin puntuación (falta historia): Hold, anotado en la columna «nota». Sin emisión esa noche: sin rating, que vale
−1,5 como un rating ilegible del PM.

Subcomandos
  calibrar   (antes del 27/12) cortes, coeficientes y modelos → modelos_referencia/congelado/, con copia de los
             datos usados y huellas.
  emitir     (cada noche laborable, a la hora de los agentes) descarga y guarda la copia de datos con su huella y
             emite el rating de cada modelo → modelos_referencia/vivo/<AAAA-MM-DD_HHMMZ>/. Nunca sobrescribe.
  exportar   une las emisiones nocturnas (--origen vivo, la principal) o recalcula con la copia de precios del
             24/02 (--origen recalculado) → CSV para referencias_finsaber.py vivo --referencias.
  comparar   coincidencia entre lo emitido en vivo y lo recalculado (robustez).
  escalera   escalera de referencias sobre senales_puntuadas.csv: recompensa media con IC, azar exacto y PM
             barajado entre valores el mismo día (exploratorio).
  comprobar  huellas del congelado.

Ejemplos
  python -m tfg.lod1_front_office.modelos_referencia calibrar [--csv precios] [--desde 2012-01-01]
  python -m tfg.lod1_front_office.modelos_referencia emitir
  python -m tfg.lod1_front_office.modelos_referencia exportar --origen vivo --inicio 2027-01-01 --fin 2027-01-31
  python -m tfg.lod1_front_office.modelos_referencia exportar --origen recalculado --csv precios_24feb
  python -m tfg.lod2_validacion.hipotesis.escalera_referencias comparar
  python -m tfg.lod2_validacion.hipotesis.escalera_referencias escalera --senales referencias_finsaber/vivo/senales_puntuadas.csv
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import tfg.comun.etiquetado as et
import tfg.comun.universo as un
from tfg.comun.estrategias import ajustar_ar


VERSION = "1.0"
CL = et.CLASES                              # SS, S, H, B, SB
M = et._matriz("texto")                     # recompensa[predicción, realidad]
CORTE = un.INICIO                           # nada de esta fecha en adelante entra en la calibración
SESIONES_ARIMA, MIN_ARIMA, ORDEN_AR = 756, 253, 5
MOM_LARGO, MOM_SALTO, MOM_MIN = 252, 21, 126
PURGA_DIAS = 30                             # > 16 sesiones: ninguna etiqueta de entrenamiento pisa la validación
INICIO_VALIDACION = "2025-01-01"

F_HOLD, F_OW = "Siempre Hold", "Siempre Overweight"
F_SMA, F_ARIMA = "SMA 10/20 (5 niveles)", "ARIMA(5,1,0) (5 niveles)"
F_LOGIT, F_GB, F_MOM = "Regresión logística", "Boosting de árboles", "Momentum 12-1"
MODELOS = [F_HOLD, F_OW, F_SMA, F_ARIMA, F_LOGIT, F_GB, F_MOM]
CON_CORTES = [F_SMA, F_ARIMA, F_MOM]
CLAVE = {F_SMA: "sma", F_ARIMA: "arima", F_MOM: "momentum", F_LOGIT: "logistica", F_GB: "boosting"}
RASGOS = ["r1", "r5", "r10", "r20", "r60", "ma5", "ma20", "ma60", "vol5_20", "vol20_60", "rsv5", "rsv20",
          "rsv60", "kmid", "klen", "kup", "klow", "volumen", "volumen5_60", "rsi14", "rel5", "rel20"]
PROB = [f"prob_{c}" for c in ("SS", "S", "H", "B", "SB")]
COLUMNAS = ["fecha", "valor", "fuente", "senal", "puntuacion", "datos_hasta", "nota", "rent_prevista"] + PROB
# rent_prevista: rentabilidad que prevé el ARIMA del primer cierre posterior a la decisión a 15 sesiones después
# (MAE, RMSE y U de Theil en rendimiento_fuentes.py); prob_*: probabilidades de la logística y del boosting
# (Brier, log loss y calibración). Vacías en los modelos que no dan una cifra o una probabilidad.


class Congelado:
    """Lo que se fija antes del 27/12: cortes, coeficientes de ARIMA y modelos de aprendizaje."""

    def __init__(self, cortes: dict, arima: dict, logistica: dict | None, boosting=None, meta: dict | None = None):
        self.cortes, self.arima, self.logistica, self.boosting, self.meta = cortes, arima, logistica, boosting, meta or {}

    def corte(self, modelo: str, valor: str) -> np.ndarray:
        c = self.cortes[CLAVE[modelo]]
        return np.asarray(c["valores"].get(valor, c["agrupados"]), float)

    def phi(self, valor: str) -> np.ndarray:
        return np.asarray(self.arima["valores"].get(valor, self.arima["media"]), float)


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------

def cargar(valor: str, csv: str | None = None, desde: str = "2010-01-01") -> pd.DataFrame:
    """OHLCV diario ajustado (Yahoo, auto_adjust) o de VALOR.csv; Volume puede faltar."""
    if csv:
        df = pd.read_csv(Path(csv) / f"{valor}.csv", index_col=0, parse_dates=True)
    else:
        import yfinance as yf
        df = yf.download(valor, start=desde, auto_adjust=True, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
    df.index = pd.to_datetime(df.index)
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    df.index = df.index.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df[df.index >= pd.Timestamp(desde)]
    for c in ("Open", "High", "Low"):
        if c not in df:
            df[c] = df["Close"]
    if "Volume" not in df:
        df["Volume"] = np.nan
    return df[["Open", "High", "Low", "Close", "Volume"]].astype(float).dropna(subset=["Close"])


def cargar_todo(valores, csv: str | None, desde: str) -> tuple[dict, dict]:
    datos, indices = {}, {}
    for v in valores:
        try:
            datos[v] = cargar(v, csv, desde)
        except Exception as exc:
            print(f"  aviso: sin datos de {v} ({type(exc).__name__}: {exc})")
    for i in sorted({un.indice_local(v) for v in datos}):
        try:
            indices[i] = cargar(i, csv, desde)
        except Exception as exc:
            print(f"  aviso: sin datos del índice {i} ({type(exc).__name__})")
    return datos, indices


def truncar(datos: dict, hasta) -> dict:
    t = pd.Timestamp(hasta)
    return {k: df[df.index <= t] for k, df in datos.items()}


# ---------------------------------------------------------------------------
# Puntuaciones (todas causales: en t solo usan datos hasta t)
# ---------------------------------------------------------------------------

def _sigma20(c: pd.Series) -> pd.Series:
    return c.pct_change().rolling(20).std()


def puntuacion_sma(df: pd.DataFrame) -> pd.Series:
    c = df["Close"]
    return (c.rolling(10).mean() / c.rolling(20).mean() - 1) / _sigma20(c)


def senal_de_trayectoria(p_entrada: np.ndarray, camino: np.ndarray, sigma: np.ndarray) -> np.ndarray:
    """La señal de la etiqueta de Trading-R1 calculada sobre una trayectoria de precios.

    p_entrada: precio de entrada (n,). camino: precios de las 15 sesiones siguientes (n, 15).
    sigma: volatilidad diaria ex ante (n,). Misma media exponencial anclada (alfa 0,5) y pesos que la etiqueta.
    """
    a = 2 / (3 + 1)
    total = np.zeros(len(p_entrada))
    for h, w in et.PESOS.items():
        e = (1 - a) ** h * p_entrada
        for k in range(1, h + 1):
            e = e + a * (1 - a) ** (h - k) * camino[:, k - 1]
        total = total + w * (e / p_entrada - 1) / (sigma * np.sqrt(h))
    return total


def prevision_ar(lags: np.ndarray, phi: np.ndarray, pasos: int) -> np.ndarray:
    """Previsión recursiva de un AR sin constante. lags[:, 0] es el último dato; devuelve (n, pasos)."""
    estado = np.array(lags, float)
    out = np.empty((len(estado), pasos))
    for k in range(pasos):
        nuevo = estado[:, :len(phi)] @ phi
        out[:, k] = nuevo
        estado = np.column_stack([nuevo, estado[:, :-1]])
    return out


def arima_trayectoria(df: pd.DataFrame, phi: np.ndarray) -> tuple[pd.Series, pd.Series]:
    """Señal de la trayectoria prevista por el AR y la rentabilidad prevista del primer cierre posterior a la
    decisión a SESIONES_MAX sesiones después."""
    c = df["Close"]
    lc = np.log(c)
    r = lc.diff()
    lags = np.column_stack([r.shift(i).to_numpy() for i in range(ORDEN_AR)])
    ok = np.isfinite(lags).all(axis=1)
    out = np.full(len(c), np.nan)
    prev = np.full(len(c), np.nan)
    if ok.any():
        f = prevision_ar(lags[ok], phi, et.SESIONES_MAX + 1)          # r̂ de t+1 a t+16
        acum = np.cumsum(f, axis=1)
        base = lc.to_numpy()[ok][:, None]
        p_e = np.exp(base[:, 0] + acum[:, 0])                         # entrada: primer cierre posterior
        camino = np.exp(base + acum[:, 1:])                            # 15 sesiones tras la entrada
        out[ok] = senal_de_trayectoria(p_e, camino, _sigma20(c).to_numpy()[ok])
        prev[ok] = camino[:, -1] / p_e - 1
    return pd.Series(out, index=c.index), pd.Series(prev, index=c.index)


def puntuacion_arima(df: pd.DataFrame, phi: np.ndarray) -> pd.Series:
    return arima_trayectoria(df, phi)[0]


def puntuacion_momentum(df: pd.DataFrame) -> pd.Series:
    c = df["Close"].to_numpy()
    lc = np.log(c)
    sr = df["Close"].pct_change().to_numpy()
    out = np.full(len(c), np.nan)
    for t in range(len(c)):
        largo = min(MOM_LARGO, t)
        if largo < MOM_MIN:
            continue
        tramo = lc[t - MOM_SALTO] - lc[t - largo]
        vol = np.nanstd(sr[t - largo + 1:t + 1], ddof=1)
        if vol > 0:
            out[t] = tramo / (vol * np.sqrt(largo - MOM_SALTO))
    return pd.Series(out, index=df.index)


def rasgos(df: pd.DataFrame, indice: pd.DataFrame | None) -> pd.DataFrame:
    """22 rasgos causales de precio y volumen, la mayoría del catálogo Alpha158 de Qlib, en unidades de volatilidad."""
    o, h, l, c, v = (df[k] for k in ("Open", "High", "Low", "Close", "Volume"))
    lr = np.log(c).diff()
    s20 = lr.rolling(20).std()
    X = pd.DataFrame(index=df.index)
    for k in (1, 5, 10, 20, 60):
        X[f"r{k}"] = np.log(c / c.shift(k)) / (s20 * np.sqrt(k))
    for k in (5, 20, 60):
        X[f"ma{k}"] = (c / c.rolling(k).mean() - 1) / s20
    X["vol5_20"] = np.log(lr.rolling(5).std() / s20)
    X["vol20_60"] = np.log(s20 / lr.rolling(60).std())
    for k in (5, 20, 60):
        mx, mn = h.rolling(k).max(), l.rolling(k).min()
        X[f"rsv{k}"] = (c - mn) / (mx - mn).replace(0, np.nan) - 0.5
    X["kmid"] = (c - o) / o / s20
    X["klen"] = (h - l) / o / s20
    X["kup"] = (h - np.maximum(o, c)) / o / s20
    X["klow"] = (np.minimum(o, c) - l) / o / s20
    vv = v.where(v > 0)
    X["volumen"] = np.log(vv / vv.rolling(20).mean())
    X["volumen5_60"] = np.log(vv.rolling(5).mean() / vv.rolling(60).mean())
    d = c.diff()
    sube = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    baja = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    X["rsi14"] = (sube / (sube + baja)) - 0.5
    if indice is not None and len(indice):
        ci = np.log(indice["Close"]).reindex(df.index.union(indice.index)).ffill().reindex(df.index)
        for k in (5, 20):
            X[f"rel{k}"] = (np.log(c / c.shift(k)) - (ci - ci.shift(k))) / (s20 * np.sqrt(k))
    else:
        X["rel5"] = X["rel20"] = np.nan
    return X[RASGOS].replace([np.inf, -np.inf], np.nan)


# ---------------------------------------------------------------------------
# Probabilidades y decisión
# ---------------------------------------------------------------------------

def decidir_bayes(prob: np.ndarray) -> np.ndarray:
    """Clase con mayor recompensa esperada: argmax_i Σ_j P(j)·R[i, j]."""
    return np.array(CL, dtype=object)[np.argmax(prob @ M.T, axis=1)]


def _completar(prob: np.ndarray, clases: list[int]) -> np.ndarray:
    out = np.zeros((len(prob), len(CL)))
    out[:, clases] = prob
    return out


def prob_logistica(X: pd.DataFrame, mod: dict) -> np.ndarray:
    z = (X[mod["rasgos"]].to_numpy(float) - np.array(mod["media"])) / np.array(mod["escala"])
    z = np.nan_to_num(z, nan=0.0)                                     # falta un rasgo → su media
    lin = z @ np.array(mod["coef"]).T + np.array(mod["intercepto"])
    lin = lin - lin.max(axis=1, keepdims=True)
    p = np.exp(lin)
    return _completar(p / p.sum(axis=1, keepdims=True), mod["clases"])


def prob_boosting(X: pd.DataFrame, mod) -> np.ndarray:
    return _completar(mod.predict_proba(X[RASGOS].to_numpy(float)), [int(c) for c in mod.classes_])


# ---------------------------------------------------------------------------
# Ratings
# ---------------------------------------------------------------------------

def _clases_de(punt: pd.Series, u: np.ndarray) -> np.ndarray:
    lab = et.etiquetar(punt.to_numpy(float), u)
    return np.where(pd.isna(lab), "H", lab)


def ratings_serie(valor: str, df: pd.DataFrame, indice: pd.DataFrame | None, cong: Congelado,
                  modelos=MODELOS) -> dict[str, pd.DataFrame]:
    """Rating de cada modelo para cada sesión de df (con datos hasta esa sesión). {modelo: DataFrame}."""
    out = {}
    idx = df.index
    for m in modelos:
        punt, nota = pd.Series(np.nan, index=idx), pd.Series("", index=idx)
        prevista, prob = np.full(len(idx), np.nan), np.full((len(idx), len(PROB)), np.nan)
        if m == F_HOLD:
            senal = np.full(len(idx), "H", dtype=object)
        elif m == F_OW:
            senal = np.full(len(idx), "B", dtype=object)
        elif m in CON_CORTES:
            if m == F_ARIMA:
                punt, prev = arima_trayectoria(df, cong.phi(valor))
                prevista = prev.to_numpy()
            else:
                punt = puntuacion_sma(df) if m == F_SMA else puntuacion_momentum(df)
            senal = _clases_de(punt, cong.corte(m, valor))
            nota = pd.Series(np.where(punt.isna(), "sin historia suficiente: Hold", ""), index=idx)
        elif m == F_LOGIT and cong.logistica:
            prob = prob_logistica(rasgos(df, indice), cong.logistica)
            senal = decidir_bayes(prob)
            punt = pd.Series(prob @ np.array([-2, -1, 0, 1, 2]), index=idx)    # clase esperada, solo informativa
        elif m == F_GB and cong.boosting is not None:
            prob = prob_boosting(rasgos(df, indice), cong.boosting)
            senal = decidir_bayes(prob)
            punt = pd.Series(prob @ np.array([-2, -1, 0, 1, 2]), index=idx)
        else:
            continue
        out[m] = pd.DataFrame({"senal": senal, "puntuacion": punt.to_numpy(), "nota": nota.to_numpy(),
                               "rent_prevista": prevista, **dict(zip(PROB, prob.T))}, index=idx)
    return out


def ratings_en_fechas(datos: dict, indices: dict, cong: Congelado, fechas, modelos=MODELOS) -> pd.DataFrame:
    """Rating de cada modelo y valor en cada fecha de decisión, con datos hasta esa fecha (último cierre ≤ fecha)."""
    fechas = pd.DatetimeIndex(pd.to_datetime(list(fechas))).normalize()
    filas = []
    for v, df in datos.items():
        if df.empty:
            continue
        series = ratings_serie(v, df, indices.get(un.indice_local(v)), cong, modelos)
        pos = df.index.searchsorted(fechas, side="right") - 1
        for f, p in zip(fechas, pos):
            if p < 0:
                continue
            for m, s in series.items():
                fila = s.iloc[p]
                filas.append({"fecha": f, "valor": v, "fuente": m, "senal": fila["senal"],
                              "puntuacion": fila["puntuacion"], "datos_hasta": df.index[p], "nota": fila["nota"],
                              "rent_prevista": fila["rent_prevista"], **{k: fila[k] for k in PROB}})
    return pd.DataFrame(filas, columns=COLUMNAS)


def laborables(inicio, fin) -> pd.DatetimeIndex:
    return pd.bdate_range(inicio, fin)


# ---------------------------------------------------------------------------
# Huellas y congelado
# ---------------------------------------------------------------------------

def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def sellar(carpeta: Path) -> None:
    lineas = [f"{sha256(p)}  {p.relative_to(carpeta).as_posix()}"
              for p in sorted(carpeta.rglob("*")) if p.is_file() and p.name != "huellas.sha256"]
    (carpeta / "huellas.sha256").write_text("\n".join(lineas) + "\n", encoding="utf-8")


def verificar(carpeta: Path) -> list[str]:
    ruta = carpeta / "huellas.sha256"
    if not ruta.is_file():
        return [f"{carpeta}: falta huellas.sha256"]
    malos = []
    for ln in ruta.read_text(encoding="utf-8").splitlines():
        h, nombre = ln.split("  ", 1)
        p = carpeta / nombre
        if not p.is_file() or sha256(p) != h:
            malos.append(f"{carpeta.name}/{nombre}")
    return malos


def cargar_congelado(carpeta: str | Path, exigir: bool = True) -> Congelado:
    c = Path(carpeta)
    if not (c / "cortes.json").is_file():
        sys.exit(f"No hay congelado en {c}: ejecuta antes «modelos_referencia.py calibrar».")
    malos = verificar(c)
    if malos and exigir:
        sys.exit(f"El congelado no coincide con sus huellas: {', '.join(malos[:5])}. No se usa.")
    leer = lambda n: json.loads((c / n).read_text(encoding="utf-8"))  # noqa: E731
    meta = leer("meta.json")
    logit = leer("logistica.json") if (c / "logistica.json").is_file() else None
    boost = None
    if (c / "boosting.pkl").is_file():
        import sklearn
        if meta.get("versiones", {}).get("sklearn") != sklearn.__version__:
            print(f"  aviso: boosting congelado con scikit-learn {meta.get('versiones', {}).get('sklearn')} y ahora hay "
                  f"{sklearn.__version__}; el boosting no se usa esta vez")
        elif not malos:                                    # solo se deserializa un fichero con huella correcta
            boost = pickle.loads((c / "boosting.pkl").read_bytes())
    return Congelado(leer("cortes.json"), leer("arima.json"), logit, boost, meta)


def _versiones() -> dict:
    import sklearn
    return {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__,
            "sklearn": sklearn.__version__, "modelos_referencia": VERSION}


# ---------------------------------------------------------------------------
# Calibración (antes del 27/12)
# ---------------------------------------------------------------------------

def etiquetas_historicas(datos: dict, corte: str) -> dict[str, pd.Series]:
    """Clase de Trading-R1 de una decisión tomada en cada sesión (entrada al cierre siguiente), con los umbrales
    del plan; solo datos anteriores al corte, así que las últimas sesiones quedan sin etiqueta."""
    senales = {v: et.senal_diaria(df["Close"]) for v, df in datos.items() if len(df) > 40}
    umb = et.umbrales_universo(senales, corte)
    return {v: pd.Series(et.etiquetar(s.shift(-1).to_numpy(), umb[v][0]), index=s.index) for v, s in senales.items()}


def panel(datos: dict, indices: dict, etiquetas: dict, desde: str) -> pd.DataFrame:
    trozos = []
    for v, df in datos.items():
        if v not in etiquetas:
            continue
        X = rasgos(df, indices.get(un.indice_local(v)))
        X["valor"], X["y"] = v, etiquetas[v].reindex(X.index)
        trozos.append(X[X.index >= pd.Timestamp(desde)])
    P = pd.concat(trozos)
    P = P[P["y"].isin(CL)].copy()
    P["y"] = P["y"].map(CL.index).astype(int)
    return P


def _ajustar_logistica(X: np.ndarray, y: np.ndarray, C: float) -> dict:
    from sklearn.linear_model import LogisticRegression
    media = np.nanmean(X, axis=0)
    escala = np.nanstd(X, axis=0)
    escala[~np.isfinite(escala) | (escala == 0)] = 1.0
    media[~np.isfinite(media)] = 0.0
    Z = np.nan_to_num((X - media) / escala, nan=0.0)
    lr = LogisticRegression(C=C, max_iter=2000)
    lr.fit(Z, y)
    return {"rasgos": RASGOS, "media": media.tolist(), "escala": escala.tolist(), "coef": lr.coef_.tolist(),
            "intercepto": lr.intercept_.tolist(), "clases": [int(c) for c in lr.classes_], "C": C}


def _ajustar_boosting(X: np.ndarray, y: np.ndarray, prof: int, iters: int):
    from sklearn.ensemble import HistGradientBoostingClassifier
    gb = HistGradientBoostingClassifier(max_depth=prof, learning_rate=0.05, max_iter=iters, min_samples_leaf=50,
                                        l2_regularization=1.0, early_stopping=False, random_state=0)
    return gb.fit(X, y)


def _recompensa_media(clases: np.ndarray, y: np.ndarray) -> float:
    return float(np.mean([M[CL.index(c), r] for c, r in zip(clases, y)]))


def calibrar(args) -> None:
    salida = Path(args.salida) / "congelado"
    if salida.exists() and any(salida.iterdir()) and not args.rehacer:
        sys.exit(f"{salida} ya existe; usa --rehacer solo antes del sellado (y anótalo en el apartado 11).")
    salida.mkdir(parents=True, exist_ok=True)
    corte = pd.Timestamp(args.corte)
    datos, indices = cargar_todo(un.VALORES, args.csv, args.desde)
    datos = {v: df[df.index < corte] for v, df in datos.items()}
    indices = {k: df[df.index < corte] for k, df in indices.items()}
    (salida / "datos").mkdir(exist_ok=True)
    for k, df in {**datos, **indices}.items():
        df.to_csv(salida / "datos" / f"{k}.csv")
    print(f"Datos hasta {max(df.index.max() for df in datos.values()).date()} ({len(datos)} valores, "
          f"{len(indices)} índices)")

    # ARIMA(5,1,0) del log-precio: coeficientes congelados
    arima = {"valores": {}, "n": {}}
    for v, df in datos.items():
        r = np.log(df["Close"]).diff().dropna().to_numpy()[-SESIONES_ARIMA:]
        if len(r) >= MIN_ARIMA:
            arima["valores"][v] = ajustar_ar(r, ORDEN_AR).tolist()
            arima["n"][v] = int(len(r))
    if not arima["valores"]:
        sys.exit("Ningún valor tiene historia suficiente para ARIMA.")
    arima["media"] = np.mean(list(arima["valores"].values()), axis=0).tolist()
    arima["agrupados"] = sorted(set(datos) - set(arima["valores"]))
    cong = Congelado({}, arima, None)

    # Cortes de las puntuaciones: la misma regla que las etiquetas
    cortes = {}
    for m in CON_CORTES:
        punt = {}
        for v, df in datos.items():
            p = {F_SMA: puntuacion_sma, F_MOM: puntuacion_momentum}.get(m)
            punt[v] = p(df) if p else puntuacion_arima(df, cong.phi(v))
        umb = et.umbrales_universo(punt, args.corte)
        agrup = et.umbrales_agrupados(punt, args.corte)
        cortes[CLAVE[m]] = {"valores": {v: u.tolist() for v, (u, o) in umb.items() if o == "propios"},
                            "agrupados": agrup.tolist(),
                            "origen": {v: o for v, (u, o) in umb.items()}}
    (salida / "cortes.json").write_text(json.dumps(cortes, indent=1), encoding="utf-8")
    (salida / "arima.json").write_text(json.dumps(arima, indent=1), encoding="utf-8")

    # Aprendizaje automático: etiqueta de Trading-R1, validación temporal con purga
    etiq = etiquetas_historicas(datos, args.corte)
    P = panel(datos, indices, etiq, args.desde_entrenamiento)
    ini_val = pd.Timestamp(args.inicio_validacion)
    tr = P[P.index < ini_val - pd.Timedelta(days=PURGA_DIAS)]
    va = P[P.index >= ini_val]
    Xtr, ytr, yva = tr[RASGOS].to_numpy(float), tr["y"].to_numpy(), va["y"].to_numpy()
    print(f"Panel: {len(P)} filas ({P['valor'].nunique()} valores), entrenamiento {len(tr)}, validación {len(va)}")
    hold_va = _recompensa_media(np.array(["H"] * len(yva)), yva) if len(yva) else np.nan
    val = {"siempre_hold": hold_va, "logistica": {}, "boosting": {}}
    for C in (0.01, 0.1, 1.0):
        mod = _ajustar_logistica(Xtr, ytr, C)
        val["logistica"][str(C)] = _recompensa_media(decidir_bayes(prob_logistica(va[RASGOS], mod)), yva)
    for prof in (2, 3):
        for iters in (100, 300):
            mod = _ajustar_boosting(Xtr, ytr, prof, iters)
            val["boosting"][f"{prof}/{iters}"] = _recompensa_media(decidir_bayes(prob_boosting(va[RASGOS], mod)), yva)
    C = float(max(val["logistica"], key=val["logistica"].get))
    prof, iters = (int(x) for x in max(val["boosting"], key=val["boosting"].get).split("/"))
    logit = _ajustar_logistica(P[RASGOS].to_numpy(float), P["y"].to_numpy(), C)
    boost = _ajustar_boosting(P[RASGOS].to_numpy(float), P["y"].to_numpy(), prof, iters)
    (salida / "logistica.json").write_text(json.dumps(logit, indent=1), encoding="utf-8")
    (salida / "boosting.pkl").write_bytes(pickle.dumps(boost))

    meta = {"momento_utc": datetime.now(timezone.utc).isoformat(), "corte": args.corte, "desde": args.desde,
            "desde_entrenamiento": args.desde_entrenamiento, "inicio_validacion": args.inicio_validacion,
            "purga_dias": PURGA_DIAS, "versiones": _versiones(), "fuente_datos": args.csv or "yfinance (auto_adjust)",
            "elegidos": {"logistica_C": C, "boosting_profundidad": prof, "boosting_iteraciones": iters},
            "validacion_recompensa_media": val, "filas_panel": int(len(P)),
            "reparto_etiquetas_panel": {CL[i]: round(float(x), 4) for i, x in P["y"].value_counts(normalize=True).sort_index().items()},
            "arima_agrupados": arima["agrupados"], "rasgos": RASGOS}
    (salida / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    sellar(salida)

    # Informe
    cong = cargar_congelado(salida)
    reparto = []
    for m in CON_CORTES:
        cl = []
        for v, df in datos.items():
            s = ratings_serie(v, df, indices.get(un.indice_local(v)), cong, [m])[m]
            ok = s["nota"] == ""
            cl += list(s.loc[ok & (s.index < corte - pd.Timedelta(days=30)), "senal"])
        cuenta = pd.Series(cl).value_counts(normalize=True).reindex(CL).fillna(0)
        reparto.append(f"| {m} | " + " | ".join(f"{x:.1%}" for x in cuenta) + " |")
    L = [f"# Congelado de los modelos de referencia ({datetime.now():%d/%m/%Y %H:%M})\n",
         f"Datos de {args.csv or 'Yahoo (ajustados)'} hasta el {max(df.index.max() for df in datos.values()).date()}, "
         f"nada desde el {args.corte}. Versiones: " + ", ".join(f"{k} {v}" for k, v in meta["versiones"].items()) + ".\n",
         "## ARIMA(5,1,0) del log-precio\n",
         "| Valor | φ1 | φ2 | φ3 | φ4 | φ5 | Sesiones |", "|---|---|---|---|---|---|---|"]
    for v, phi in arima["valores"].items():
        L.append(f"| {v} | " + " | ".join(f"{x:+.3f}" for x in phi) + f" | {arima['n'][v]} |")
    L.append(f"\nCon la media del resto: {', '.join(arima['agrupados']) or 'ninguno'}.\n")
    L += ["## Reparto de ratings en la calibración (debería rondar 3, 12, 38, 32 y 15 %)\n",
          "| Modelo | SS | S | H | B | SB |", "|---|---|---|---|---|---|", *reparto, "",
          "## Aprendizaje automático (recompensa media de Trading-R1 en la validación)\n",
          f"Entrenamiento hasta {(ini_val - pd.Timedelta(days=PURGA_DIAS)).date()}, validación desde {ini_val.date()} "
          f"({len(va)} decisiones). Siempre Hold en la validación: {hold_va:+.3f}.\n",
          "| Modelo | Hiperparámetro | Recompensa |", "|---|---|---|"]
    L += [f"| Regresión logística | C = {k} | {x:+.3f} |" for k, x in val["logistica"].items()]
    L += [f"| Boosting de árboles | profundidad/iteraciones {k} | {x:+.3f} |" for k, x in val["boosting"].items()]
    L += [f"\nElegidos: C = {C}; profundidad {prof} y {iters} iteraciones. Reentrenados con todo el panel "
          f"({len(P)} decisiones). Huellas en huellas.sha256: van al sello de validacion_lod2.py."]
    (salida / "informe_calibracion.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    sellar(salida)
    print("\n".join(L))


# ---------------------------------------------------------------------------
# Emisión nocturna
# ---------------------------------------------------------------------------

def emitir(args) -> int:
    cong = cargar_congelado(Path(args.salida) / "congelado")
    ahora = datetime.now(timezone.utc)
    fecha = pd.Timestamp(args.fecha) if args.fecha else pd.Timestamp(datetime.now().date())
    if fecha.weekday() >= 5 and not args.fecha:
        print("Fin de semana: no hay decisión que emitir.")
        return 0
    simulada = bool(args.csv)
    carpeta = Path(args.salida) / "vivo" / f"{fecha:%Y-%m-%d}_{ahora:%H%M}Z"
    if carpeta.exists():
        sys.exit(f"{carpeta} ya existe; no se sobrescribe")
    datos, indices = cargar_todo(un.VALORES, args.csv, args.desde)
    datos, indices = truncar(datos, fecha), truncar(indices, fecha)
    carpeta.mkdir(parents=True)
    (carpeta / "datos").mkdir()
    for k, df in {**datos, **indices}.items():
        df.to_csv(carpeta / "datos" / f"{k}.csv")
    r = ratings_en_fechas(datos, indices, cong, [fecha])
    faltan = sorted(set(un.VALORES) - set(r["valor"]))
    r["fecha"] = r["fecha"].dt.strftime("%Y-%m-%d")
    r["datos_hasta"] = pd.to_datetime(r["datos_hasta"]).dt.strftime("%Y-%m-%d")
    r.to_csv(carpeta / "ratings.csv", index=False, float_format="%.6g")
    meta = {"fecha_decision": f"{fecha:%Y-%m-%d}", "momento_utc": ahora.isoformat(), "simulada": simulada,
            "huellas_congelado": sha256(Path(args.salida) / "congelado" / "huellas.sha256"),
            "versiones": _versiones(), "valores_sin_datos": faltan,
            "datos_hasta": {v: f"{df.index.max():%Y-%m-%d}" for v, df in datos.items() if len(df)}}
    (carpeta / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    sellar(carpeta)
    libro = Path(args.salida) / "vivo" / "huellas.csv"
    nuevo = not libro.exists()
    with open(libro, "a", encoding="utf-8") as f:
        if nuevo:
            f.write("emision,archivo,sha256,momento_utc\n")
        for ln in (carpeta / "huellas.sha256").read_text().splitlines():
            h, n = ln.split("  ", 1)
            f.write(f"{carpeta.name},{n},{h},{ahora.isoformat()}\n")
        f.write(f"{carpeta.name},huellas.sha256,{sha256(carpeta / 'huellas.sha256')},{ahora.isoformat()}\n")
    tabla = r.pivot_table(index="valor", columns="fuente", values="senal", aggfunc="first")
    print(f"Emisión {carpeta.name}{' (simulada con --csv)' if simulada else ''}: {len(r)} ratings")
    print(tabla.reindex(columns=[m for m in MODELOS if m in tabla]).to_string())
    if faltan:
        print(f"  aviso: sin datos de {', '.join(faltan)}: sin rating esta noche")
    return 0


# ---------------------------------------------------------------------------
# Exportar, comparar, escalera
# ---------------------------------------------------------------------------

def leer_vivo(raiz: Path, simuladas: bool = False) -> pd.DataFrame:
    trozos = []
    for c in sorted(p for p in (raiz / "vivo").glob("20??-??-??_????Z") if (p / "ratings.csv").is_file()):
        malos = verificar(c)
        if malos:
            print(f"  aviso: {c.name} no cuadra con sus huellas ({', '.join(malos[:3])}); se descarta")
            continue
        meta = json.loads((c / "meta.json").read_text(encoding="utf-8"))
        if meta.get("simulada") and not simuladas:
            continue
        trozos.append(pd.read_csv(c / "ratings.csv").reindex(columns=COLUMNAS).assign(emision=c.name))
    if not trozos:
        return pd.DataFrame(columns=COLUMNAS + ["emision"])
    r = pd.concat(trozos, ignore_index=True)
    # la primera emisión de cada fecha es la que corresponde a la hora de los agentes
    return r.sort_values("emision").drop_duplicates(["fecha", "valor", "fuente"], keep="first")


def exportar(args) -> None:
    raiz = Path(args.salida)
    fechas = laborables(args.inicio, args.fin)
    if args.origen == "vivo":
        r = leer_vivo(raiz, args.incluir_simuladas)
        r["fecha"] = pd.to_datetime(r["fecha"])
        r = r[r["fecha"].isin(fechas)]
        emitidas = set(r["fecha"])
        rejilla = pd.MultiIndex.from_product([sorted(emitidas | set(fechas[fechas <= pd.Timestamp(args.hasta_hoy)])),
                                              un.VALORES, MODELOS], names=["fecha", "valor", "fuente"])
        r = r.set_index(["fecha", "valor", "fuente"]).reindex(rejilla).reset_index()
        r["nota"] = r["nota"].where(r["senal"].notna(), "sin emisión: vale −1,5")
    else:
        cong = cargar_congelado(raiz / "congelado")
        datos, indices = cargar_todo(un.VALORES, args.csv, args.desde)
        r = ratings_en_fechas(datos, indices, cong, fechas)
    r = r.sort_values(["fecha", "valor", "fuente"])
    r["fecha"] = pd.to_datetime(r["fecha"]).dt.strftime("%Y-%m-%d")
    destino = Path(args.destino or raiz / f"referencias_5niveles_{args.origen}.csv")
    r[COLUMNAS].to_csv(destino, index=False, float_format="%.6g")
    print(f"{len(r)} ratings ({r['senal'].notna().sum()} emitidos) → {destino}")


def cmd_comprobar(args) -> int:
    c = Path(args.salida) / "congelado"
    malos = verificar(c)
    print("Congelado íntegro." if not malos else f"No cuadran: {', '.join(malos)}")
    return 0 if not malos else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--salida", default="modelos_referencia")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("calibrar")
    p.add_argument("--csv", help="carpeta con VALOR.csv (Date,Open,High,Low,Close,Volume) en vez de Yahoo")
    p.add_argument("--desde", default="2012-01-01")
    p.add_argument("--desde-entrenamiento", default="2015-01-01")
    p.add_argument("--inicio-validacion", default=INICIO_VALIDACION)
    p.add_argument("--corte", default=CORTE)
    p.add_argument("--rehacer", action="store_true")
    p.set_defaults(f=calibrar)

    p = sub.add_parser("emitir")
    p.add_argument("--csv", help="solo pruebas: datos de una carpeta (la emisión queda marcada como simulada)")
    p.add_argument("--fecha", help="solo pruebas: fecha de decisión (por defecto, hoy)")
    p.add_argument("--desde", default="2012-01-01")
    p.set_defaults(f=emitir)

    p = sub.add_parser("exportar")
    p.add_argument("--origen", choices=["vivo", "recalculado"], default="vivo")
    p.add_argument("--csv", help="copia de precios del 24/02 (recalculado)")
    p.add_argument("--desde", default="2012-01-01")
    p.add_argument("--inicio", default=un.INICIO)
    p.add_argument("--fin", default=un.FIN)
    p.add_argument("--hasta-hoy", default=datetime.now().strftime("%Y-%m-%d"),
                   help="los días laborables sin emisión hasta esta fecha cuentan como «sin rating»")
    p.add_argument("--incluir-simuladas", action="store_true")
    p.add_argument("--destino")
    p.set_defaults(f=exportar)

    p = sub.add_parser("comprobar")
    p.set_defaults(f=cmd_comprobar)

    args = ap.parse_args(argv)
    return args.f(args) or 0


if __name__ == "__main__":
    sys.exit(main())
