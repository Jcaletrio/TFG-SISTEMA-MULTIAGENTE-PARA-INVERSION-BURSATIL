"""
Precios de mercado comunes: descarga o lectura, conversión de moneda y universo de rentabilidades.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Back Office (datos de mercado)
Cuándo corre: se importa
Lee: Yahoo Finance o la carpeta --csv
Escribe: caché de precios en <carpeta>/precios/<fecha>

_serie y cargar_precios (Yahoo Finance o carpeta --csv, con caché por día), moneda_de (por sufijo, índice o
par de criptomonedas), cargar_ohlc y _precios, y la clase Universo: rentabilidades diarias, relleno de los
valores con poca historia con su índice escalado (solo para riesgo) y ventanas que solo miran al pasado.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd


INDICES_MONEDA = {"^IBEX": "EUR", "^GDAXI": "EUR", "^STOXX50E": "EUR", "^FCHI": "EUR",
                  "^AEX": "EUR", "FTSEMIB.MI": "EUR", "^GSPC": "USD", "^NDX": "USD",
                  "^IXIC": "USD", "^DJI": "USD", "^RUT": "USD", "^FTSE": "GBP",
                  "^N225": "JPY", "^SSMI": "CHF", "^GSPTSE": "CAD"}


SUFIJOS_MONEDA = {".MC": "EUR", ".DE": "EUR", ".F": "EUR", ".PA": "EUR", ".AS": "EUR",
                  ".MI": "EUR", ".BR": "EUR", ".LS": "EUR", ".VI": "EUR", ".HE": "EUR",
                  ".IR": "EUR", ".L": "GBp", ".SW": "CHF", ".TO": "CAD", ".V": "CAD", ".T": "JPY",
                  ".HK": "HKD"}


def moneda_de(ticker: str) -> str | None:
    if ticker in INDICES_MONEDA:
        return INDICES_MONEDA[ticker]
    if ticker.startswith("^"):
        return None
    cripto = re.fullmatch(r"[A-Z0-9]+-([A-Z]{3})", ticker.upper())    # BTC-JPY, BTC-USD...
    if cripto:
        return cripto.group(1)
    for sufijo, moneda in SUFIJOS_MONEDA.items():
        if ticker.upper().endswith(sufijo):
            return moneda
    return "USD"


def _serie(ticker: str, desde: str, hasta: str, carpeta: Path, csv_dir: Path | None) -> pd.Series:
    if csv_dir:
        ruta = csv_dir / f"{ticker}.csv"
        if not ruta.exists():
            raise FileNotFoundError(f"falta {ruta}")
    else:
        cache = carpeta / "precios" / date.today().isoformat()
        cache.mkdir(parents=True, exist_ok=True)
        ruta = cache / f"{re.sub(r'[^A-Za-z0-9._=-]', '_', ticker)}.csv"
        if not ruta.exists():
            import yfinance as yf
            df = yf.download(ticker, start=desde, end=hasta, auto_adjust=True, progress=False)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            if df.empty:
                raise ValueError(f"sin datos para {ticker}")
            df[["Close"]].to_csv(ruta)
    s = pd.read_csv(ruta, index_col=0, parse_dates=True)["Close"].dropna().sort_index()
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    return s[~s.index.duplicated()]


def cargar_precios(tickers: list[str], desde: str, hasta: str, args) -> pd.DataFrame:
    """Cierres ajustados en la moneda base (si se pide), con el calendario de todas las bolsas."""
    carpeta, csv_dir = Path(args.carpeta), (Path(args.csv) if args.csv else None)
    series = {}
    for t in tickers:
        try:
            s = _serie(t, desde, hasta, carpeta, csv_dir)
        except (FileNotFoundError, ValueError) as exc:
            print(f"  aviso: {exc}; se omite {t}")
            continue
        m = moneda_de(t)
        if args.moneda_base:
            if m is None:
                print(f"  aviso: no sé la moneda de {t}; se deja sin convertir")
            elif m == "GBp":
                s = s / 100
                m = "GBP"
            if m and m != args.moneda_base:
                fx = _serie(f"{args.moneda_base}{m}=X", desde, hasta, carpeta, csv_dir)
                s = s / fx.reindex(s.index).ffill()
        series[t] = s
    precios = pd.concat(series, axis=1).sort_index().ffill()
    return precios[precios.index.dayofweek < 5]


class Universo:
    """Rentabilidades diarias y qué valores tienen historia suficiente en cada fecha.

    Para el riesgo (covarianza y VaR), los días anteriores a la salida a bolsa de un valor con
    poca historia (Anthropic, desde el 19/11/2026) se rellenan con el índice de referencia escalado
    a la volatilidad observada del valor, en vez de con ceros (que harían su riesgo casi nulo).
    La escala se mide con sus primeras min_obs sesiones, así que solo se usa desde que esas sesiones
    existen: antes, el valor no es elegible. Las rentabilidades realizadas nunca usan el relleno.
    """

    def __init__(self, precios: pd.DataFrame, indice: str | None = None, min_obs: int = 20):
        self.rets = precios.pct_change(fill_method=None)
        self.pos = {t: i for i, t in enumerate(self.rets.index)}
        self.primero = {c: self.pos.get(self.rets[c].first_valid_index(), 10 ** 9) for c in self.rets}
        self.rets_riesgo = self.rets.copy()
        self.rellenos = {}
        self.listo = {}                                         # sesión desde la que vale el relleno
        if indice and indice in self.rets:
            ri = self.rets[indice]
            for c in self.rets.columns:
                if c == indice:
                    continue
                obs = self.rets[c].dropna().iloc[:min_obs]          # solo lo conocido en sus primeras sesiones
                fv = self.rets[c].first_valid_index()
                if fv is None or len(obs) < min_obs:
                    continue
                faltan = (self.rets.index < fv) & ri.notna().to_numpy()
                if faltan.sum() > 0:
                    escala = obs.std() / ri.reindex(obs.index).std()
                    self.listo[c] = self.pos[obs.index[-1]]
                    self.rets_riesgo.loc[faltan, c] = ri[faltan] * escala
                    self.rellenos[c] = (int(faltan.sum()), float(escala))

    def elegibles(self, t: pd.Timestamp, valores, n: int) -> list[str]:
        """Valores que cotizan en t y tienen n sesiones de historia, contando el relleno para el riesgo."""
        i = self.pos[t]

        def ok(v):
            if v not in self.primero or i < self.primero[v]:
                return False
            if v in self.rellenos:
                return i >= self.listo[v]
            return i - self.primero[v] >= n
        return [v for v in valores if ok(v)]

    def cotiza(self, t: pd.Timestamp, valores) -> list[str]:
        """Valores que ya cotizaban en t (para las carteras de pesos iguales, que no estiman nada)."""
        return [v for v in valores if v in self.primero and self.pos[t] >= self.primero[v]]

    def ventana(self, t: pd.Timestamp, valores, n: int) -> np.ndarray:
        i = self.pos[t]
        return self.rets_riesgo.iloc[max(0, i - n + 1):i + 1][valores].fillna(0.0).to_numpy()


def cargar_ohlc(valor: str, args, desde: str = "2000-01-01") -> pd.DataFrame:
    if args.csv:
        df = pd.read_csv(Path(args.csv) / f"{valor}.csv", index_col=0, parse_dates=True)
    else:
        import yfinance as yf
        df = yf.download(valor, start=desde, auto_adjust=True, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df = df[~df.index.duplicated()].sort_index()
    df = df[[c for c in ("Open", "High", "Low", "Close") if c in df]].dropna(subset=["Close"])
    for c in ("High", "Low"):
        if c not in df:
            df[c] = df["Close"]
    return df


def cargar_ohlcv(valor: str, args, desde: str = "2000-01-01") -> pd.DataFrame:
    """Apertura, máximo, mínimo, cierre y volumen sin ajustar (el volumen en acciones del día). Sin la
    columna de volumen, se deja vacía; sin máximo o mínimo, se toma el cierre."""
    if getattr(args, "csv", None):
        df = pd.read_csv(Path(args.csv) / f"{valor}.csv", index_col=0, parse_dates=True)
    else:
        import yfinance as yf
        df = yf.download(valor, start=desde, auto_adjust=False, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df = df[~df.index.duplicated()].sort_index()
    for c in ("High", "Low"):
        if c not in df:
            df[c] = df["Close"]
    if "Volume" not in df:
        df["Volume"] = np.nan
    return df[["Open", "High", "Low", "Close", "Volume"]] if "Open" in df else df


def cargar_volumenes(tickers: list[str], desde: str, args) -> pd.DataFrame:
    """Volumen diario en acciones de cada valor (NaN si no hay dato): para los días de liquidación."""
    out = {}
    for t in tickers:
        try:
            out[t] = cargar_ohlcv(t, args, desde)["Volume"]
        except Exception as exc:                    # el volumen solo sirve para los días de liquidación
            print(f"  aviso: sin volumen de {t} ({type(exc).__name__}: {exc})")
    return pd.DataFrame(out).sort_index() if out else pd.DataFrame()


def _precios(valor: str, args) -> pd.Series:
    if args.csv:
        df = pd.read_csv(Path(args.csv) / f"{valor}.csv", index_col=0, parse_dates=True)
    else:
        import yfinance as yf
        df = yf.download(valor, start="2015-01-01", auto_adjust=True, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
    s = df["Close"].dropna().sort_index()
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    return s[~s.index.duplicated()]
