"""
Estrategias de referencia de FINSABER y su simulador, comunes a los contrastes.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Validación (estrategias de referencia de FINSABER y su simulador)
Cuándo corre: se importa
Lee: precios que le pasan
Escribe: nada

Comprar y mantener, cruces SMA y WMA 10/20, bandas ATR, Bollinger, tendencia, cambio de mes y ARIMA(5,1,0)
(ajustar_ar es la única implementación del AR(5) sin constante, también para modelos_referencia.py), con
las mismas reglas de ejecución y costes (1 € por orden, 0,05 % de deslizamiento y 0,25 % de cambio).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from tfg.comun.escala import LARGO, SENTIDO


BH = "Comprar y mantener"


ESTRATEGIAS = [BH, "Cruce SMA 10/20", "Cruce WMA 10/20", "Bandas ATR 14/1,5", "Bollinger 20/2",
               "Tendencia 20/ATR 10", "Cambio de mes 5/3", "ARIMA (5,1,0)"]


SESIONES_ARIMA = 756


EUROS = (".MC", ".DE", ".F", ".PA", ".AS", ".MI", ".BR", ".LS", ".VI", ".HE", ".IR")


def _wilder(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def _atr(df: pd.DataFrame, n: int) -> pd.Series:
    c0 = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - c0).abs(), (df["Low"] - c0).abs()], axis=1).max(axis=1)
    return _wilder(tr, n)


def _wma(c: pd.Series, n: int) -> pd.Series:
    w = np.arange(1, n + 1, dtype=float)
    v = np.full(len(c), np.nan)
    if len(c) >= n:
        v[n - 1:] = sliding_window_view(c.to_numpy(float), n) @ (w / w.sum())
    return pd.Series(v, c.index)


def _cruce(a: pd.Series, b: pd.Series) -> tuple[pd.Series, pd.Series]:
    d, d0 = a - b, (a - b).shift()
    return (d > 0) & (d0 <= 0), (d < 0) & (d0 >= 0)


def ajustar_ar(x: np.ndarray, p: int = 5) -> np.ndarray:
    """AR(p) sin constante por mínimos cuadrados condicionales (ARIMA(p,1,0) sobre las diferencias)."""
    x = np.asarray(x, float)
    X = np.column_stack([x[p - i - 1:len(x) - i - 1] for i in range(p)])
    return np.linalg.lstsq(X, x[p:], rcond=None)[0]


def _tercer_habil(d: pd.Timestamp) -> bool:
    if d.weekday() >= 5:
        return False
    return sum(pd.Timestamp(d.year, d.month, k).weekday() < 5 for k in range(1, d.day + 1)) == 3


def _maquina(ent: pd.Series, sal: pd.Series) -> pd.Series:
    e, s = ent.to_numpy(bool), sal.to_numpy(bool)
    pos, out = 0, np.zeros(len(e), int)
    for i in range(len(e)):
        if pos == 0 and e[i]:
            pos = 1
        elif pos == 1 and s[i]:
            pos = 0
        out[i] = pos
    return pd.Series(out, ent.index)


def objetivo(df: pd.DataFrame, nombre: str, inicio, fin) -> pd.Series | None:
    """Posición deseada (1 = invertido, 0 = liquidez) al cierre de cada día de la ventana."""
    dias = df.index[(df.index >= inicio) & (df.index <= fin)]
    if len(dias) < 2:
        return None
    c, h, l = df["Close"], df["High"], df["Low"]
    if nombre == BH:
        return pd.Series(1, index=dias)
    if nombre == "Cruce SMA 10/20":
        ent, sal = _cruce(c.rolling(10).mean(), c.rolling(20).mean())
    elif nombre == "Cruce WMA 10/20":
        ent, sal = _cruce(_wma(c, 10), _wma(c, 20))
    elif nombre == "Bandas ATR 14/1,5":
        m, a = c.rolling(14).mean(), _atr(df, 14)
        inf, sup = m - 1.5 * a, m + 1.5 * a
        ent, sal = (l <= inf) & (l.shift() > inf.shift()), (h >= sup) & (h.shift() < sup.shift())
    elif nombre == "Bollinger 20/2":
        m, s = c.rolling(20).mean(), c.rolling(20).std(ddof=0)
        inf, sup = m - 2 * s, m + 2 * s
        ent, sal = (c < inf) & (c.shift() >= inf.shift()), (c > sup) & (c.shift() <= sup.shift())
    elif nombre == "Tendencia 20/ATR 10":
        mx = c.rolling(20).max()
        ent, sal = (c >= mx) & (c.rolling(20).std(ddof=0) > 0), c < mx - 2 * _atr(df, 10)
    elif nombre == "Cambio de mes 5/3":
        tercer = pd.Series([_tercer_habil(d) for d in dias], dias)
        fin_mes = pd.Series([(d + pd.Timedelta(days=5)).month != d.month for d in dias], dias)
        return _maquina(fin_mes & ~tercer, tercer)
    elif nombre == "ARIMA (5,1,0)":
        previos = c[c.index < inicio].iloc[-(SESIONES_ARIMA + 1):]
        if len(previos) < 253:
            return None
        phi = ajustar_ar(previos.diff().dropna().to_numpy(), 5)
        dc = c.diff()
        prevision = sum(phi[i] * dc.shift(i) for i in range(5))
        ent, sal = prevision > 0, prevision < 0
    else:
        raise ValueError(nombre)
    return _maquina(ent.reindex(dias, fill_value=False).fillna(False),
                    sal.reindex(dias, fill_value=False).fillna(False))


def objetivo_senales(senales: pd.Series, dias: pd.DatetimeIndex) -> pd.Series:
    """Compra con SB/B, vende con S/SS, no toca con H. Cada señal actúa el primer día hábil ≥ su fecha."""
    en_dia = {}
    for f, cl in senales.sort_index().items():
        pos = dias.searchsorted(f, side="left")
        if pos < len(dias) and cl in SENTIDO:
            en_dia[dias[pos]] = cl
    pos, out = 0, []
    for d in dias:
        cl = en_dia.get(d)
        if cl is not None:
            pos = 1 if cl in LARGO else 0 if SENTIDO[cl] < 0 else pos
        out.append(pos)
    return pd.Series(out, dias)


def simular(df: pd.DataFrame, obj: pd.Series, capital: float, comision: float, coste: float) -> tuple[pd.Series, int]:
    """Capital diario: la posición decidida al cierre del día k se ejecuta en la apertura de k+1."""
    dias = obj.index
    c = df["Close"].reindex(dias).to_numpy(float)
    o = df["Open"].reindex(dias).to_numpy(float) if "Open" in df else None
    apertura = o is not None and not np.isnan(o).any()
    p = obj.to_numpy()
    E = np.empty(len(dias))
    E[0] = capital
    ops = 0
    for k in range(1, len(dias)):
        antes, ahora = (p[k - 2] if k >= 2 else 0), p[k - 1]
        if antes == 0 and ahora == 1:
            r, opera = (c[k] / o[k] - 1) if apertura else 0.0, True
        elif antes == 1 and ahora == 0:
            r, opera = (o[k] / c[k - 1] - 1) if apertura else (c[k] / c[k - 1] - 1), True
        elif antes == 1:
            r, opera = c[k] / c[k - 1] - 1, False
        else:
            r, opera = 0.0, False
        E[k] = E[k - 1] * (1 + r)
        if opera:
            ops += 1
            E[k] -= comision + coste * E[k]
    if len(p) >= 2 and p[-2] == 1:              # liquidación final
        ops += 1
        E[-1] -= comision + coste * E[-1]
    return pd.Series(E, dias), ops


def metricas(E: pd.Series, rf: float) -> dict:
    """Métricas con la convención de FINSABER (Li et al., 2025), solo para replicar su protocolo por valor y año
    (referencias_finsaber historico y robustez): anualiza siempre, Sharpe 0 con menos de 5 días con posición y
    tipo libre del 3 %. Las carteras del TFG se miden con tfg.comun.rendimiento."""
    r = E.pct_change().dropna()
    n = len(r)
    cr = E.iloc[-1] / E.iloc[0] - 1
    ex = r - ((1 + rf) ** (1 / 252) - 1)
    hay = (r != 0).sum() >= 5
    sd = ex.std()
    dd = np.sqrt(np.mean(np.minimum(ex.to_numpy(), 0) ** 2)) if n else np.nan
    return {"rentabilidad_anual": (1 + cr) ** (252 / n) - 1 if n and cr > -1 else np.nan,
            "rentabilidad_acumulada": cr, "volatilidad_anual": r.std() * np.sqrt(252),
            "maxima_caida": float((E / E.cummax() - 1).min()),
            "sharpe": float(ex.mean() / sd * np.sqrt(252)) if hay and sd > 0 else 0.0,
            "sortino": float(ex.mean() / dd * np.sqrt(252)) if hay and dd > 0 else 0.0}


def _coste(valor: str, args) -> float:
    return args.deslizamiento + (0.0 if valor.upper().endswith(EUROS) else args.cambio)
