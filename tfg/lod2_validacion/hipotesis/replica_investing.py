"""
Réplica transparente del resumen técnico de Investing.com (pestaña «Técnico»).

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: febrero de 2027 (calcular y validar también antes, con historia)
Lee: salidas de la primera línea y del Middle Office en solo lectura, precios
Escribe: replica_investing/

Investing publica los componentes de su resumen, pero no la regla que los combina:
  - 12 medias móviles: simples y exponenciales de 5, 10, 20, 50, 100 y 200 periodos;
  - 12 indicadores: RSI(14), STOCH(9,6), STOCHRSI(14), MACD(12,26), ADX(14), Williams %R,
    CCI(14), ATR(14), Highs/Lows(14), Ultimate Oscillator, ROC y Bull/Bear Power(13).
Esta réplica calcula esos 24 componentes y los combina con reglas explícitas:
  1. Cada media da Compra si el precio está por encima y Venta si está por debajo.
  2. Cada indicador da Compra, Venta, Neutral, Sobrecompra o Sobreventa según las bandas de
     REGLAS (deducidas de ejemplos publicados en Investing; son supuestos a validar).
     Sobrecompra y sobreventa cuentan como neutrales; el ATR solo mide volatilidad y no cuenta.
  3. Cada grupo puntúa r = (compras − ventas) / señales válidas y se etiqueta con los umbrales
     publicados de TradingView: r > 0,5 Strong Buy; 0,1 < r ≤ 0,5 Buy; |r| ≤ 0,1 Neutral; etc.
  4. El resumen suma los dos grupos en una escala de −2 a +2 cada uno:
     ≥ 3 Strong Buy, 1–2 Buy, 0 Neutral, −1 a −2 Sell, ≤ −3 Strong Sell
     (regla coherente con los resúmenes que muestra Investing).
Highs/Lows(14) y el periodo del ROC no están documentados: se usan aproximaciones (ver REGLAS).

Tres pasos:
  calcular  señales de la réplica por valor, fecha y horizonte (diario, semanal, mensual);
  validar   coincidencia con las señales de Investing que guardaste (CSV con
            fecha,valor,horizonte,senal); prueba el mismo día y el día anterior;
  evaluar   puntúa la réplica diaria con la etiqueta de Trading-R1 (tfg.comun.etiquetado), opcionalmente junto a tus señales de Investing, y exporta un CSV
            para libro_carteras.py (--recomendaciones).

Ejemplos:
  python -m tfg.lod2_validacion.hipotesis.replica_investing calcular --valores ANT,AMD,NVDA,3350.T --desde 2027-01-01 --hasta 2027-01-31
  python -m tfg.lod2_validacion.hipotesis.replica_investing validar --investing senales_investing.csv
  python -m tfg.lod2_validacion.hipotesis.replica_investing evaluar --valores AMD,INTC,NVDA,ORCL,NFLX --inicio 2016-01-01 --fin 2025-12-31
  python -m tfg.lod2_validacion.hipotesis.replica_investing evaluar --valores ... --inicio 2027-01-01 --fin 2027-01-31 \
         --investing senales_investing.csv
Requisitos: pandas, numpy, matplotlib; yfinance si no usas --csv (OHLC diario: Date,Open,High,Low,Close).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import tfg.comun.rendimiento as rd


NIVELES = ["Strong Sell", "Sell", "Neutral", "Buy", "Strong Buy"]          # −2 … +2
CLASE = {"Strong Sell": "SS", "Sell": "S", "Neutral": "H", "Buy": "B", "Strong Buy": "SB"}
A_TRADINGAGENTS = {"Strong Buy": "Buy", "Buy": "Overweight", "Neutral": "Hold",
                   "Sell": "Underweight", "Strong Sell": "Sell"}
TRADUCCION = {"venta fuerte": "Strong Sell", "venta": "Sell", "neutral": "Neutral", "compra": "Buy",
              "compra fuerte": "Strong Buy", "strong sell": "Strong Sell", "sell": "Sell",
              "buy": "Buy", "strong buy": "Strong Buy"}
HORIZONTES = {"diario": None, "semanal": "W-FRI", "mensual": "ME"}

MEDIAS = [f"{t}{n}" for n in (5, 10, 20, 50, 100, 200) for t in ("SMA", "EMA")]
INDICADORES = ["RSI(14)", "STOCH(9,6)", "STOCHRSI(14)", "MACD(12,26)", "ADX(14)", "Williams %R",
               "CCI(14)", "Highs/Lows(14)", "Ultimate Oscillator", "ROC", "Bull/Bear Power(13)"]

# Bandas de los osciladores: (sobreventa <, venta hasta, neutral hasta, compra hasta, sobrecompra >).
# Deducidas de valores y etiquetas publicados en páginas de Investing (p. ej. RSI 54,4 = Neutral,
# 58,5 = Buy; CCI −47,6 = Neutral, −58,5 = Sell; Ultimate 50,9 = Neutral, 51,2 = Buy).
REGLAS = {
    "RSI(14)":             (30, 45, 55, 70),
    "STOCH(9,6)":          (20, 45, 55, 80),
    "STOCHRSI(14)":        (25, 45, 55, 75),   # 23,1 = Oversold y 27,1 = Sell en Investing
    "Williams %R":         (-80, -55, -45, -20),
    "CCI(14)":             (-200, -50, 50, 200),
    "Ultimate Oscillator": (30, 49, 51, 70),
}
# Por signo: MACD (línea EMA12 − EMA26), ROC, Bull/Bear Power (Elder: (H − EMA13) + (L − EMA13))
# y Highs/Lows(14), aproximado como cierre menos el punto medio del rango de 14 periodos.
# ADX(14): Neutral si ADX < 20 o si +DI y −DI difieren menos de 1; sobrecompra/sobreventa si ADX ≥ 60;
# si no, Buy cuando +DI > −DI y Sell cuando −DI > +DI.
ROC_PERIODO = 12
HISTORIA_VELAS = 600          # velas que bastan para MA200 y para que las EMA converjan


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------

def cargar_ohlc(valor: str, carpeta: Path, csv_dir: str | None) -> pd.DataFrame:
    if csv_dir:
        ruta = Path(csv_dir) / f"{valor}.csv"
    else:
        cache = carpeta / "precios"
        cache.mkdir(parents=True, exist_ok=True)
        ruta = cache / f"{re.sub(r'[^A-Za-z0-9._=-]', '_', valor)}.csv"
        if not ruta.exists():
            import yfinance as yf
            df = yf.download(valor, start="1985-01-01", auto_adjust=True, progress=False)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            if df.empty:
                raise ValueError(f"sin datos para {valor}")
            df[["Open", "High", "Low", "Close"]].to_csv(ruta)
    df = pd.read_csv(ruta, index_col=0, parse_dates=True).sort_index()
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df = df[~df.index.duplicated()][["Open", "High", "Low", "Close"]].dropna()
    return df[df.index.dayofweek < 5]


def barras(diario: pd.DataFrame, horizonte: str) -> pd.DataFrame:
    """Velas del horizonte; la última queda abierta (parcial), como la muestra Investing."""
    regla = HORIZONTES[horizonte]
    if regla is None:
        return diario
    return diario.resample(regla).agg({"Open": "first", "High": "max", "Low": "min",
                                       "Close": "last"}).dropna()


# ---------------------------------------------------------------------------
# Indicadores y señales
# ---------------------------------------------------------------------------

def _wilder(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def _desviacion_media(x: pd.Series, n: int) -> pd.Series:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        w = np.lib.stride_tricks.sliding_window_view(x.to_numpy(dtype=float), n)
        out[n - 1:] = np.abs(w - w.mean(axis=1, keepdims=True)).mean(axis=1)
    return pd.Series(out, index=x.index)


def valores(b: pd.DataFrame) -> pd.DataFrame:
    """Valor de los 24 componentes (y +DI/−DI) en cada vela, solo con datos hasta esa vela."""
    c, h, l = b["Close"], b["High"], b["Low"]
    v = {"Close": c}
    for n in (5, 10, 20, 50, 100, 200):
        v[f"SMA{n}"] = c.rolling(n).mean()
        v[f"EMA{n}"] = c.ewm(span=n, adjust=False, min_periods=n).mean()
    d = c.diff()
    sube, baja = _wilder(d.clip(lower=0), 14), _wilder(-d.clip(upper=0), 14)
    rsi = 100 - 100 / (1 + sube / baja.replace(0, np.nan))
    rsi = rsi.where(baja != 0, 100.0).where(sube.notna())
    v["RSI(14)"] = rsi
    ll9, hh9 = l.rolling(9).min(), h.rolling(9).max()
    v["STOCH(9,6)"] = (100 * (c - ll9) / (hh9 - ll9).replace(0, np.nan)).rolling(6).mean()
    rmin, rmax = rsi.rolling(14).min(), rsi.rolling(14).max()
    v["STOCHRSI(14)"] = 100 * (rsi - rmin) / (rmax - rmin).replace(0, np.nan)
    v["MACD(12,26)"] = (c.ewm(span=12, adjust=False, min_periods=12).mean()
                        - c.ewm(span=26, adjust=False, min_periods=26).mean())
    pc = c.shift()
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    arriba, abajo = h.diff(), -l.diff()
    pdm = arriba.where((arriba > abajo) & (arriba > 0), 0.0)
    mdm = abajo.where((abajo > arriba) & (abajo > 0), 0.0)
    atr = _wilder(tr, 14)
    pdi, mdi = 100 * _wilder(pdm, 14) / atr, 100 * _wilder(mdm, 14) / atr
    v["+DI"], v["-DI"] = pdi, mdi
    v["ADX(14)"] = _wilder(100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan), 14)
    hh14, ll14 = h.rolling(14).max(), l.rolling(14).min()
    v["Williams %R"] = -100 * (hh14 - c) / (hh14 - ll14).replace(0, np.nan)
    tp = (h + l + c) / 3
    mad = _desviacion_media(tp, 14)
    v["CCI(14)"] = (tp - tp.rolling(14).mean()) / (0.015 * mad.replace(0, np.nan))
    v["ATR(14)"] = atr
    v["Highs/Lows(14)"] = c - (hh14 + ll14) / 2
    bp = c - pd.concat([l, pc], axis=1).min(axis=1)
    rango = pd.concat([h, pc], axis=1).max(axis=1) - pd.concat([l, pc], axis=1).min(axis=1)
    medias = [bp.rolling(n).sum() / rango.rolling(n).sum() for n in (7, 14, 28)]
    v["Ultimate Oscillator"] = 100 * (4 * medias[0] + 2 * medias[1] + medias[2]) / 7
    v["ROC"] = 100 * (c / c.shift(ROC_PERIODO) - 1)
    ema13 = c.ewm(span=13, adjust=False, min_periods=13).mean()
    v["Bull/Bear Power(13)"] = (h - ema13) + (l - ema13)
    return pd.DataFrame(v)


def _bandas(x: pd.Series, reglas) -> pd.Series:
    sv, venta, neutral, compra = reglas
    out = np.select([x.isna(), x < sv, x < venta, x <= neutral, x <= compra],
                    [None, "Oversold", "Sell", "Neutral", "Buy"], "Overbought")
    return pd.Series(out, index=x.index, dtype=object)


def _signo(x: pd.Series) -> pd.Series:
    out = np.select([x.isna(), x > 0, x < 0], [None, "Buy", "Sell"], "Neutral")
    return pd.Series(out, index=x.index, dtype=object)


def acciones(v: pd.DataFrame) -> pd.DataFrame:
    """Acción de cada componente: Buy, Sell, Neutral, Overbought, Oversold o None (sin historia)."""
    a = {}
    for m in MEDIAS:
        a[m] = _signo(v["Close"] - v[m])
    for ind, r in REGLAS.items():
        a[ind] = _bandas(v[ind], r)
    for ind in ("MACD(12,26)", "ROC", "Bull/Bear Power(13)", "Highs/Lows(14)"):
        a[ind] = _signo(v[ind])
    adx, pdi, mdi = v["ADX(14)"], v["+DI"], v["-DI"]
    sube = pdi > mdi
    adx_acc = np.select(
        [adx.isna(), (adx < 20) | ((pdi - mdi).abs() < 1), (adx >= 60) & sube, adx >= 60, sube],
        [None, "Neutral", "Overbought", "Oversold", "Buy"], "Sell")
    a["ADX(14)"] = pd.Series(adx_acc, index=v.index, dtype=object)
    return pd.DataFrame(a)[MEDIAS + INDICADORES]


def etiqueta_grupo(r: float) -> str | None:
    """Umbrales de TradingView para una puntuación entre −1 y 1."""
    if r is None or np.isnan(r):
        return None
    if r > 0.5:
        return "Strong Buy"
    if r > 0.1:
        return "Buy"
    if r >= -0.1:
        return "Neutral"
    if r >= -0.5:
        return "Sell"
    return "Strong Sell"


def resumen_desde_grupos(medias: str | None, indicadores: str | None) -> str | None:
    if medias not in NIVELES or indicadores not in NIVELES:      # sin historia suficiente
        return None
    s = NIVELES.index(medias) - 2 + NIVELES.index(indicadores) - 2
    return "Strong Buy" if s >= 3 else "Buy" if s >= 1 else "Neutral" if s == 0 else \
        "Sell" if s >= -2 else "Strong Sell"


def resumir(a: pd.DataFrame) -> pd.DataFrame:
    """Recuentos, etiqueta de cada grupo y resumen, por vela."""
    out = pd.DataFrame(index=a.index)
    for nombre, cols in (("medias", MEDIAS), ("indicadores", INDICADORES)):
        g = a[cols]
        compra, venta = (g == "Buy").sum(axis=1), (g == "Sell").sum(axis=1)
        validas = g.notna().sum(axis=1)
        r = (compra - venta) / validas.replace(0, np.nan)
        out[f"{nombre}_compra"], out[f"{nombre}_venta"] = compra, venta
        out[f"{nombre}_validas"] = validas
        out[nombre] = [etiqueta_grupo(x) for x in r]
    out["resumen"] = [resumen_desde_grupos(m, i) for m, i in zip(out["medias"], out["indicadores"])]
    return out


def replica_en(diario: pd.DataFrame, fecha: pd.Timestamp, horizonte: str,
               alineacion: str = "mismo_dia") -> dict | None:
    """Réplica tal como se vería en una fecha: con su cierre o con el de la sesión anterior."""
    hasta = diario[diario.index <= fecha]
    if alineacion == "dia_anterior":
        hasta = hasta[hasta.index < fecha]
    if len(hasta) < 30:
        return None
    b = barras(hasta, horizonte).iloc[-HISTORIA_VELAS:]
    v = valores(b)
    a = acciones(v)
    r = resumir(a.iloc[[-1]]).iloc[0].to_dict()
    r["vela"] = str(b.index[-1].date())
    r["componentes"] = {k: (None if pd.isna(v.iloc[-1][k]) else round(float(v.iloc[-1][k]), 4),
                            a.iloc[-1][k]) for k in MEDIAS + INDICADORES}
    return r


def replica_diaria(diario: pd.DataFrame) -> pd.DataFrame:
    """Réplica diaria de toda la serie de una vez (equivale a calcularla al cierre de cada día)."""
    return resumir(acciones(valores(diario)))


def diaria_en(rep: pd.DataFrame, fecha: pd.Timestamp, alineacion: str) -> dict | None:
    """Fila de la réplica diaria que se vería en la fecha (su cierre o el de la sesión anterior)."""
    idx = rep.index[rep.index <= fecha] if alineacion == "mismo_dia" else rep.index[rep.index < fecha]
    if not len(idx):
        return None
    r = rep.loc[idx[-1]].to_dict()
    r["vela"] = str(idx[-1].date())
    return r


# ---------------------------------------------------------------------------
# Comparación y métricas
# ---------------------------------------------------------------------------

def coincidencia(a: list, b: list) -> dict:
    pares = [(x, y) for x, y in zip(a, b) if x in NIVELES and y in NIVELES]
    if not pares:
        return {"n": 0}
    ia = np.array([NIVELES.index(x) for x, _ in pares])
    ib = np.array([NIVELES.index(y) for _, y in pares])
    conf = np.zeros((5, 5))
    for x, y in zip(ia, ib):
        conf[x, y] += 1
    return {"n": len(pares), "exacta": float(np.mean(ia == ib)),
            "a_un_nivel": float(np.mean(np.abs(ia - ib) <= 1)),
            "misma_direccion": float(np.mean(np.sign(ia - 2) == np.sign(ib - 2))),
            "kappa_ponderada": rd.kappa_cuadratica(conf),
            "confusion": pd.DataFrame(conf.astype(int), index=[f"Investing {x}" for x in NIVELES],
                                      columns=[f"Réplica {x}" for x in NIVELES])}


def _tabla_md(df: pd.DataFrame) -> str:
    filas = ["| | " + " | ".join(map(str, df.columns)) + " |", "|---" * (len(df.columns) + 1) + "|"]
    filas += ["| " + str(i) + " | " + " | ".join(map(str, r)) + " |" for i, r in df.iterrows()]
    return "\n".join(filas)


def _pct(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.1%}"


def leer_investing(ruta: str) -> pd.DataFrame:
    df = pd.read_csv(ruta)
    df.columns = [c.strip().lower().replace("ñ", "n") for c in df.columns]
    if "horizonte" not in df:
        df["horizonte"] = "diario"
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.normalize()
    df["horizonte"] = df["horizonte"].astype(str).str.strip().str.lower()
    df["senal"] = df["senal"].astype(str).str.strip().str.lower().map(TRADUCCION)
    malas = df["senal"].isna().sum()
    if malas:
        print(f"  aviso: {malas} señales no reconocidas se ignoran")
    return df.dropna(subset=["senal"])


# ---------------------------------------------------------------------------
# Pasos
# ---------------------------------------------------------------------------

def calcular(args) -> None:
    carpeta = Path(args.carpeta)
    filas, comp = [], []
    horizontes = [h.strip() for h in args.horizontes.split(",")]
    for valor in args.valores.split(","):
        diario = cargar_ohlc(valor.strip(), carpeta, args.csv)
        fechas = diario.index[(diario.index >= args.desde) & (diario.index <= args.hasta)]
        diaria = replica_diaria(diario) if "diario" in horizontes else None
        for f in fechas:
            for h in horizontes:
                if h == "diario":
                    r = diaria_en(diaria, f, args.alineacion)
                    if r is None:
                        continue
                else:
                    r = replica_en(diario, f, h, args.alineacion)
                    if r is None:
                        continue
                    for k, (val, acc) in r.pop("componentes").items():
                        comp.append({"fecha": f.date(), "valor": valor, "horizonte": h,
                                     "componente": k, "valor_indicador": val, "accion": acc})
                filas.append({"fecha": f.date(), "valor": valor, "horizonte": h, **r})
    carpeta.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(filas).to_csv(carpeta / "replica.csv", index=False)
    if comp:
        pd.DataFrame(comp).to_csv(carpeta / "componentes.csv", index=False)
    print(f"{len(filas)} señales en {carpeta / 'replica.csv'}")


def validar(args) -> None:
    carpeta = Path(args.carpeta)
    inv = leer_investing(args.investing)
    cache = {}
    filas = []
    for r in inv.itertuples():
        if r.valor not in cache:
            try:
                cache[r.valor] = cargar_ohlc(r.valor, carpeta, args.csv)
            except (FileNotFoundError, ValueError) as exc:
                print(f"  aviso: {exc}")
                cache[r.valor] = None
        diario = cache[r.valor]
        if diario is None or r.horizonte not in HORIZONTES:
            continue
        if r.horizonte == "diario" and (r.valor, "rep") not in cache:
            cache[(r.valor, "rep")] = replica_diaria(diario)
        fila = {"fecha": r.fecha.date(), "valor": r.valor, "horizonte": r.horizonte, "investing": r.senal}
        for alin in ("mismo_dia", "dia_anterior"):
            rep = (diaria_en(cache[(r.valor, "rep")], r.fecha, alin) if r.horizonte == "diario"
                   else replica_en(diario, r.fecha, r.horizonte, alin))
            fila[f"replica_{alin}"] = rep["resumen"] if rep else None
            fila[f"medias_{alin}"] = rep["medias"] if rep else None
            fila[f"indicadores_{alin}"] = rep["indicadores"] if rep else None
        filas.append(fila)
    df = pd.DataFrame(filas)
    if df.empty:
        sys.exit("No hay señales que comparar.")
    dir_v = carpeta / "validacion"
    dir_v.mkdir(parents=True, exist_ok=True)
    df.to_csv(dir_v / "comparacion.csv", index=False)

    L = ["# Validación de la réplica frente a Investing\n",
         f"Señales comparadas: {len(df)} · valores: {df['valor'].nunique()} · "
         f"periodo: {df['fecha'].min()} a {df['fecha'].max()}\n",
         "| Horizonte | Alineación | n | Coincidencia exacta | A un nivel | Misma dirección | Kappa ponderada |",
         "|---|---|---|---|---|---|---|"]
    mejor = {}
    for h, g in df.groupby("horizonte"):
        for alin in ("mismo_dia", "dia_anterior"):
            c = coincidencia(list(g["investing"]), list(g[f"replica_{alin}"]))
            if c["n"]:
                L.append(f"| {h} | {alin.replace('_', ' ')} | {c['n']} | {_pct(c['exacta'])} | "
                         f"{_pct(c['a_un_nivel'])} | {_pct(c['misma_direccion'])} | {c['kappa_ponderada']:+.3f} |")
                if c["exacta"] > mejor.get(h, (None, -1))[1]:
                    mejor[h] = (alin, c["exacta"], c)
    for h, (alin, _, c) in mejor.items():
        L += [f"\n## {h.capitalize()}: matriz de confusión ({alin.replace('_', ' ')})\n",
              "Filas: lo que mostró Investing. Columnas: lo que calcula la réplica.\n", _tabla_md(c["confusion"])]
    globales = {a: coincidencia(list(df["investing"]), list(df[f"replica_{a}"])).get("exacta", 0)
                for a in ("mismo_dia", "dia_anterior")}
    alin = max(globales, key=globales.get)
    d = df[df[f"replica_{alin}"].isin(NIVELES)].copy()
    d["distancia"] = [abs(NIVELES.index(a) - NIVELES.index(b)) for a, b in zip(d["investing"], d[f"replica_{alin}"])]
    peores = d[d["distancia"] > 0].sort_values("distancia", ascending=False).head(15)
    if len(peores):
        L += [f"\n## Mayores discrepancias ({alin.replace('_', ' ')}, la alineación que más coincide)\n",
              _tabla_md(peores[["fecha", "valor", "horizonte", "investing", f"replica_{alin}",
                                f"medias_{alin}", f"indicadores_{alin}"]].reset_index(drop=True))]
    L += ["\n## Cómo leerlo\n",
          "- Si una alineación coincide claramente más, indica a qué cierre corresponde lo que guardaste.",
          "- Coincidencias altas validan la réplica: puedes usarla como sustituto de Investing en años de historia.",
          "- Si no coinciden, revisa en `componentes.csv` (paso calcular) qué componentes discrepan; "
          "Investing no publica sus reglas y la réplica solo puede aproximarlas."]
    (dir_v / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:2 + 2 + 2 * len(mejor) + 2]))
    print(f"Informe en {dir_v / 'informe.md'}")


def evaluar(args) -> None:
    import tfg.comun.etiquetado as et
    carpeta = Path(args.carpeta)
    inv = leer_investing(args.investing) if args.investing else None
    if inv is not None:
        inv = inv[inv["horizonte"] == "diario"]
    valores_ = [v.strip() for v in args.valores.split(",")] if args.valores else sorted(inv["valor"].unique())
    filas, diarios, senales = [], {}, {}
    for valor in valores_:
        try:
            diarios[valor] = cargar_ohlc(valor, carpeta, args.csv)
        except (FileNotFoundError, ValueError) as exc:
            print(f"  aviso: {exc}")
            continue
        senales[valor] = et.senal_diaria(diarios[valor]["Close"])
    try:
        cortes = et.umbrales_universo(senales, args.inicio)   # poca historia: umbrales del resto del universo
    except ValueError as exc:
        sys.exit(f"Sin historia para calibrar ({exc})")
    for valor in valores_:
        if valor not in cortes:
            continue
        diario, s, u = diarios[valor], senales[valor], cortes[valor][0]
        if cortes[valor][1] == "agrupados":
            print(f"  aviso: {valor} con poca historia: umbrales del resto del universo")
        rep = replica_diaria(diario)
        fechas = diario.index[(diario.index >= args.inicio) & (diario.index <= args.fin)]
        etiquetas = et.etiquetar(et.senal_en_decisiones(s, fechas), u)
        for f, e in zip(fechas, etiquetas):
            filas.append({"fecha": f, "valor": valor, "etiqueta": e, "replica": rep.at[f, "resumen"]})
    df = pd.DataFrame(filas)
    if inv is not None:
        df = df.merge(inv[["fecha", "valor", "senal"]].rename(columns={"senal": "investing"}),
                      on=["fecha", "valor"], how="left")
    df = df.sort_values("fecha")
    dir_e = carpeta / "evaluacion"
    dir_e.mkdir(parents=True, exist_ok=True)
    df.to_csv(dir_e / "senales_puntuadas.csv", index=False)
    exp = df.dropna(subset=["replica"])
    pd.DataFrame({"fecha": exp["fecha"].dt.date, "valor": exp["valor"],
                  "rating": exp["replica"].map(A_TRADINGAGENTS)}).to_csv(
        dir_e / "recomendaciones_replica.csv", index=False)

    sistemas = {"Réplica": df}
    if inv is not None:
        comun = df.dropna(subset=["investing"])
        sistemas = {"Réplica (mismos días que Investing)": comun, "Investing (guardado)": comun,
                    "Réplica (todo el periodo)": df}
    res, curvas = {}, {}
    for nombre, d in sistemas.items():
        col = "investing" if nombre.startswith("Investing") else "replica"
        d = d[d["etiqueta"].notna()]
        if d.empty:
            continue
        pred = [CLASE.get(x) for x in d[col]]
        real = list(d["etiqueta"])
        res[nombre] = et.resumen(pred, real)
        curvas[nombre] = np.cumsum(et.puntuar(pred, real))

    fig, ax = plt.subplots(figsize=(10, 4.5), dpi=100)
    for nombre, c in curvas.items():
        ax.plot(c, label=nombre)
    ax.axhline(0, color="#999999", linewidth=0.8)
    ax.set_xlabel("Señales (ordenadas por fecha)")
    ax.set_ylabel("Recompensa acumulada")
    ax.legend(fontsize=9)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(dir_e / "curva_recompensa.png")
    plt.close(fig)

    clases = et.CLASES
    L = ["# Réplica del resumen técnico de Investing: evaluación con la etiqueta de Trading-R1\n",
         f"Periodo: {args.inicio} a {args.fin} · valores: {df['valor'].nunique()} · "
         f"señales con resultado: {int(df['etiqueta'].notna().sum())}\n",
         "## 1. Exactitud\n", "| Sistema | n | Exactitud | Acierto de dirección | Sin decisión |",
         "|---|---|---|---|---|"]
    for n, r in res.items():
        L.append(f"| {n} | {r['n']} | {_pct(r['exactitud'])} | {_pct(r['acierto_direccional'])} | {r['sin_decision']} |")
    L.append("\n## 2. Matrices de confusión (filas = predicción, columnas = realidad)\n")
    for n, r in res.items():
        L += [f"**{n}**\n", _tabla_md(r["matriz_confusion"]), ""]
    L += ["## 3. Curva de recompensa acumulada\n", "![Curva](curva_recompensa.png)\n"]
    for titulo, eje in (("## 4. Precisión por clase\n", 1), ("## 5. Recall por clase\n", 0)):
        L += [titulo, "| Clase | " + " | ".join(res) + " |", "|---" * (len(res) + 1) + "|"]
        for i, c in enumerate(clases):
            celdas = []
            for r in res.values():
                m = r["matriz_confusion"].to_numpy()
                tot = m[i].sum() if eje == 1 else m[:, i].sum()
                celdas.append(_pct(m[i, i] / tot) if tot else "-")
            L.append(f"| {c} | " + " | ".join(celdas) + " |")
        L.append("")
    L += ["## 6. Recompensa de Trading-R1\n",
          "| Sistema | Media | Al azar | Normalizada | Mejor clase fija | Kappa ponderada |", "|---|---|---|---|---|---|"]
    for n, r in res.items():
        L.append(f"| {n} | {r['recompensa_media']:+.3f} | {r['recompensa_azar']:+.3f} | "
                 f"{r['recompensa_normalizada']:+.3f} | {r['mejor_clase_fija_a_posteriori']:+.3f} | "
                 f"{r['kappa_ponderada']:+.3f} |")
    principal = next(iter(res))
    rp = res[principal]
    if rp["recompensa_media"] > max(rp["recompensa_azar"], rp["mejor_clase_fija_a_posteriori"]):
        concl = f"{principal} supera al azar y a la mejor clase fija."
    elif rp["recompensa_media"] > rp["recompensa_azar"]:
        concl = f"{principal} supera al azar pero no a decir siempre la mejor clase fija."
    else:
        concl = f"{principal} no supera al azar."
    L += ["\n## 7. Conclusión\n", concl,
          "\nPara contrastar diferencias entre sistemas con significación, usa las recompensas por "
          "señal de `senales_puntuadas.csv` emparejadas por valor y fecha.",
          "\nExportado `recomendaciones_replica.csv` (escala de TradingAgents) para "
          "`python -m tfg.lod1_back_office.libro_carteras --recomendaciones`."]
    (dir_e / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(concl)
    print(f"Informe en {dir_e / 'informe.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Réplica del resumen técnico de Investing.com")
    ap.add_argument("--carpeta", default="replica_investing")
    ap.add_argument("--csv", help="carpeta con VALOR.csv (Date,Open,High,Low,Close) en vez de yfinance")
    sub = ap.add_subparsers(dest="paso", required=True)
    c = sub.add_parser("calcular")
    c.add_argument("--valores", required=True)
    c.add_argument("--desde", required=True)
    c.add_argument("--hasta", required=True)
    c.add_argument("--horizontes", default="diario,semanal,mensual")
    c.add_argument("--alineacion", choices=["mismo_dia", "dia_anterior"], default="mismo_dia")
    v = sub.add_parser("validar")
    v.add_argument("--investing", required=True, help="CSV con fecha,valor,horizonte,senal")
    e = sub.add_parser("evaluar")
    e.add_argument("--valores")
    e.add_argument("--inicio", required=True)
    e.add_argument("--fin", required=True)
    e.add_argument("--investing", help="CSV de tus señales de Investing (se usa el horizonte diario)")
    args = ap.parse_args()
    {"calcular": calcular, "validar": validar, "evaluar": evaluar}[args.paso](args)


if __name__ == "__main__":
    main()
