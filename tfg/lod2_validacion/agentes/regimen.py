"""
Régimen de mercado diario y decisiones de los agentes por régimen (validación).

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: febrero de 2027, sobre los logs y registros congelados
Lee: logs de TradingAgents, desacuerdo_analistas/casos.csv, diario humano, precios; todo en solo lectura
Escribe: regimen/

Idea de claude-trading-skills (Macro Regime Detector y Market Breadth Analyzer), rehecha con cierres hasta
cada día: tendencia del índice a 63 sesiones (±5 %), volatilidad a 20 sesiones frente a las 252 anteriores,
amplitud RSP/SPY (y, con --amplitud-csv, las medias de tradermonty que no miran al futuro), bitcoin sobre sus
medias de 50 y 200 días para los valores con tesorería en bitcoin, y un contexto macro mensual. Une el panel
con las decisiones y da, por dimensión y estado, la recompensa Trading-R1 del PM, su ventaja sobre Hold y el
acierto de sentido. Con un mes es descriptivo. Sale de regimen_y_cortacircuitos.py (22/12/2026): los
cortacircuitos y el riesgo por operación son límites del Front Office (limites.py).

Uso:
  python -m tfg.lod2_validacion.agentes.regimen --casos desacuerdo_analistas/casos.csv [--amplitud-csv URL]
  python -m tfg.lod2_validacion.agentes.regimen --solo-panel --inicio 2008-01-01 --fin 2025-12-31
"""

from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import tfg.comun.etiquetado as et
from tfg.comun.escala import SENTIDO
from tfg.comun.etiquetado import etiquetas
from tfg.comun.precios import cargar_ohlc
from tfg.comun.presentacion import _estilo, _f, _pct, _tabla_md, SERIES, TINTA
from tfg.comun.registro import cargar_decisiones
from tfg.comun.universo import FIN, INICIO, moneda_de, UNIVERSO


MERCADOS = {"EE. UU.": "^GSPC", "Japón": "^N225"}


ESTADOS = {
    "tendencia": ["alcista", "lateral", "bajista"],
    "volatilidad": ["baja", "media", "alta"],
    "amplitud": ["amplia", "mixta", "estrecha"],
    "amplitud_tradermonty": ["amplia", "mixta", "estrecha"],
    "bitcoin": ["alcista", "mixto", "bajista"],
    "macro": ["ampliación", "concentración", "transición", "inflacionario", "contracción"],
}


TONO = {"alcista": 1, "baja": 1, "amplia": 1, "ampliación": 1, "lateral": 0, "media": 0, "mixta": 0, "mixto": 0,
        "concentración": 0, "transición": 0, "bajista": -1, "alta": -1, "estrecha": -1, "inflacionario": -1,
        "contracción": -1}


def mercado_de(valor: str) -> str:
    return "Japón" if moneda_de(valor) == "JPY" else "EE. UU."


def _serie(ticker: str, args, desde: str) -> pd.Series | None:
    try:
        return cargar_ohlc(ticker, args, desde)["Close"]
    except Exception as exc:
        print(f"  aviso: sin datos de {ticker} ({exc})")
        return None


def tendencia(indice: pd.Series, umbral: float = 0.05) -> pd.Series:
    r = indice / indice.shift(63) - 1
    return pd.Series(np.select([r >= umbral, r <= -umbral], ["alcista", "bajista"], "lateral"),
                     index=indice.index).where(r.notna())


def volatilidad(indice: pd.Series) -> pd.Series:
    v = indice.pct_change().rolling(20).std()
    lo = v.shift(1).rolling(252, min_periods=126).quantile(1 / 3)
    hi = v.shift(1).rolling(252, min_periods=126).quantile(2 / 3)
    return pd.Series(np.select([v < lo, v > hi], ["baja", "alta"], "media"), index=indice.index).where(lo.notna() & v.notna())


def amplitud_rsp(rsp: pd.Series, spy: pd.Series) -> pd.Series:
    ratio = (rsp / spy.reindex(rsp.index)).dropna()
    ma = ratio.rolling(50).mean()
    sube = ma > ma.shift(20)
    estado = np.select([(ratio > ma) & sube, (ratio < ma) & ~sube], ["amplia", "estrecha"], "mixta")
    return pd.Series(estado, index=ratio.index).where(ma.shift(20).notna())


def amplitud_tradermonty(ruta: str, carpeta: Path) -> pd.Series | None:
    """Medias de 8 y 200 sesiones de la amplitud de tradermonty, con la pendiente calculada aquí."""
    try:
        if re.match(r"https?://", ruta):
            import requests
            contenido = requests.get(ruta, timeout=30).content
        else:
            contenido = Path(ruta).expanduser().read_bytes()
    except Exception as exc:
        print(f"  aviso: no se pudo leer la amplitud de tradermonty ({exc})")
        return None
    huella = hashlib.sha256(contenido).hexdigest()
    copia = carpeta / f"amplitud_tradermonty_{pd.Timestamp.today():%Y%m%d}_{huella[:12]}.csv"
    copia.write_bytes(contenido)
    from io import BytesIO
    df = pd.read_csv(BytesIO(contenido))
    df.columns = [c.strip() for c in df.columns]
    if not {"Date", "Breadth_Index_8MA", "Breadth_Index_200MA"} <= set(df.columns):
        print("  aviso: el CSV de amplitud no trae Date, Breadth_Index_8MA y Breadth_Index_200MA")
        return None
    df["Date"] = pd.to_datetime(df["Date"]).dt.normalize()
    df = df.set_index("Date").sort_index()
    m8, m200 = df["Breadth_Index_8MA"], df["Breadth_Index_200MA"]
    sube = m200 > m200.shift(20)
    estado = np.select([(m8 > m200) & sube, (m8 < m200) & ~sube], ["amplia", "estrecha"], "mixta")
    print(f"  amplitud de tradermonty guardada en {copia.name} (SHA-256 {huella[:12]}…)")
    return pd.Series(estado, index=df.index).where(m200.shift(20).notna())


def bitcoin(btc: pd.Series) -> pd.Series:
    m50, m200 = btc.rolling(50).mean(), btc.rolling(200).mean()
    estado = np.select([(btc > m50) & (btc > m200), (btc < m50) & (btc < m200)], ["alcista", "bajista"], "mixto")
    return pd.Series(estado, index=btc.index).where(m200.notna())


def macro(series: dict, fechas: pd.DatetimeIndex) -> pd.Series:
    """Régimen macro con los meses ya cerrados antes de cada fecha (versión simplificada)."""
    mes = {k: s.resample("ME").last() for k, s in series.items() if s is not None}
    necesarios = {"RSP", "SPY", "IWM", "HYG", "LQD", "XLY", "XLP", "TLT"}
    if not necesarios <= set(mes):
        return pd.Series(np.nan, index=fechas, dtype=object)
    ratios = {"amplitud": mes["RSP"] / mes["SPY"], "tamano": mes["IWM"] / mes["SPY"], "credito": mes["HYG"] / mes["LQD"],
              "ciclico": mes["XLY"] / mes["XLP"], "acc_bono": mes["SPY"] / mes["TLT"]}
    corr = mes["SPY"].pct_change().rolling(12).corr(mes["TLT"].pct_change())
    etiquetas_mes = {}
    for fin_mes in ratios["amplitud"].index:
        dirs = {}
        for k, r in ratios.items():
            r = r[r.index <= fin_mes].dropna()
            if len(r) < 12:
                break
            dirs[k] = 1 if r.tail(6).mean() > r.tail(12).mean() else -1
        if len(dirs) < len(ratios) or pd.isna(corr.get(fin_mes)):
            continue
        punt = {"concentración": 2 * (dirs["amplitud"] < 0) + 2 * (dirs["tamano"] < 0) + (dirs["credito"] > 0),
                "ampliación": 2 * (dirs["amplitud"] > 0) + 2 * (dirs["tamano"] > 0) + (dirs["credito"] > 0) + (dirs["ciclico"] > 0),
                "contracción": 2 * (dirs["credito"] < 0) + 2 * (dirs["ciclico"] < 0) + (dirs["acc_bono"] < 0),
                "inflacionario": 3 * (corr[fin_mes] > 0.3) + (dirs["acc_bono"] < 0)}
        mejor = max(punt, key=punt.get)
        etiquetas_mes[fin_mes] = mejor if punt[mejor] >= 3 else "transición"
    em = pd.Series(etiquetas_mes)
    out = []
    for f in fechas:
        cerrados = em[em.index < f.replace(day=1)]           # solo meses terminados antes del mes de la fecha
        out.append(cerrados.iloc[-1] if len(cerrados) else np.nan)
    return pd.Series(out, index=fechas, dtype=object)


def construir_panel(args, inicio: pd.Timestamp, fin: pd.Timestamp, carpeta: Path) -> pd.DataFrame:
    desde = f"{inicio.year - 3}-01-01"
    filas = []
    s = {k: _serie(t, args, desde) for k, t in (("RSP", "RSP"), ("SPY", "SPY"), ("IWM", "IWM"), ("HYG", "HYG"),
                                               ("LQD", "LQD"), ("XLY", "XLY"), ("XLP", "XLP"), ("TLT", "TLT"),
                                               ("BTC", "BTC-USD"))}
    tm = amplitud_tradermonty(args.amplitud_csv, carpeta) if args.amplitud_csv else None
    for mercado, ticker in MERCADOS.items():
        ind = _serie(ticker, args, desde)
        if ind is None:
            continue
        dias = ind.index[(ind.index >= inicio) & (ind.index <= fin)]
        df = pd.DataFrame(index=dias)
        df["mercado"] = mercado
        df["tendencia"] = tendencia(ind).reindex(dias)
        df["volatilidad"] = volatilidad(ind).reindex(dias)
        if mercado == "EE. UU." and s["RSP"] is not None and s["SPY"] is not None:
            df["amplitud"] = amplitud_rsp(s["RSP"], s["SPY"]).reindex(dias, method="ffill")
        if mercado == "EE. UU." and tm is not None:
            df["amplitud_tradermonty"] = tm.reindex(dias, method="ffill")
        if s["BTC"] is not None:
            df["bitcoin"] = bitcoin(s["BTC"]).reindex(dias, method="ffill")
        df["macro"] = macro(s, dias)
        filas.append(df)
    panel = pd.concat(filas).rename_axis("fecha").reset_index()
    return panel


def paso_regimen(args) -> None:
    carpeta = Path(args.carpeta) / "regimen"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec = None
    if not args.solo_panel:
        dec = cargar_decisiones(args)
        inicio = pd.Timestamp(args.inicio) if args.inicio else dec["fecha"].min()
        fin = pd.Timestamp(args.fin) if args.fin else dec["fecha"].max()
        dec = dec[(dec["fecha"] >= inicio) & (dec["fecha"] <= fin)].copy()
    else:
        inicio, fin = pd.Timestamp(args.inicio), pd.Timestamp(args.fin)
    # unos días antes del inicio: una decisión en festivo (el 1 de enero) toma el régimen del último cierre
    panel_union = construir_panel(args, inicio - pd.Timedelta(days=10), fin, carpeta)
    panel = panel_union[panel_union["fecha"] >= inicio].reset_index(drop=True)
    panel.to_csv(carpeta / "panel_regimen.csv", index=False)
    dims = [d for d in ESTADOS if d in panel.columns]
    L = ["# Régimen de mercado diario\n",
         f"Del {inicio:%d/%m/%Y} al {fin:%d/%m/%Y}. Cada dimensión usa solo cierres hasta su fecha; el macro, solo meses "
         "terminados antes del mes de la fecha.\n", "## Sesiones por estado\n"]
    filas = []
    for m in panel["mercado"].unique():
        g = panel[panel["mercado"] == m]
        for d in dims:
            if g[d].isna().all() or (m != "EE. UU." and d in ("bitcoin", "macro")):
                continue
            vc = g[d].value_counts()
            filas.append({"Mercado": "global" if d in ("bitcoin", "macro") else m, "Dimensión": d.replace("_", " "),
                          "Sesiones por estado": ", ".join(f"{e} {int(vc[e])}" for e in ESTADOS[d] if e in vc),
                          "Sin dato": int(g[d].isna().sum())})
    L.append(_tabla_md(pd.DataFrame(filas)))
    _grafico_panel(panel, dims, carpeta / "panel_regimen.png")
    L.append("\n![Régimen por sesión](panel_regimen.png)\n")
    if dec is not None and len(dec):
        dec["mercado"] = dec["valor"].map(mercado_de)
        # cada decisión toma el régimen del último cierre de su mercado en o antes de su fecha (festivos incluidos)
        x = pd.merge_asof(dec.sort_values("fecha"), panel_union.sort_values("fecha"), on="fecha", by="mercado",
                          direction="backward").sort_values(["valor", "fecha"]).reset_index(drop=True)
        tesoreria = {v for v, d in UNIVERSO.items() if d.get("tesoreria") == "BTC"}
        if "bitcoin" in x:
            x.loc[~x["valor"].isin(tesoreria), "bitcoin"] = np.nan
        precios = {v: _serie(v, args, f"{inicio.year - 4}-01-01") for v in x["valor"].unique()}
        precios = {v: p for v, p in precios.items() if p is not None}
        lab = etiquetas(x[["valor", "fecha"]], precios, f"{inicio:%Y-%m-%d}")
        x = x.merge(lab[["valor", "fecha", "etiqueta"]], on=["valor", "fecha"], how="left")
        ok = x["etiqueta"].isin(et.CLASES)
        x.loc[ok, "recompensa_pm"] = et.puntuar(list(x.loc[ok, "portfolio_manager"]), list(x.loc[ok, "etiqueta"]))
        x.loc[ok, "recompensa_hold"] = et.puntuar(["H"] * int(ok.sum()), list(x.loc[ok, "etiqueta"]))
        x.loc[ok, "acierto"] = [float(SENTIDO.get(p, 0) == SENTIDO[e]) for p, e in zip(x.loc[ok, "portfolio_manager"], x.loc[ok, "etiqueta"])]
        x.to_csv(carpeta / "decisiones_con_regimen.csv", index=False)
        filas_r = []
        for d in dims:
            if d not in x:
                continue
            for e in ESTADOS[d]:
                g = x[(x[d] == e) & ok]
                if g.empty:
                    continue
                filas_r.append({"Dimensión": d.replace("_", " "), "Estado": e, "Decisiones": len(g), "Sesiones": g["fecha"].nunique(),
                                "Recompensa PM": _f(g["recompensa_pm"].mean()),
                                "PM − Hold": _f((g["recompensa_pm"] - g["recompensa_hold"]).mean()),
                                "Acierto de sentido": _pct(g["acierto"].mean()),
                                "Lectura": "muestra insuficiente" if g["fecha"].nunique() < 10 or len(g) < 20 else "descriptivo"})
        L += ["## El Portfolio Manager por régimen\n",
              f"{int(ok.sum())} decisiones con etiqueta de {len(x)}. Con menos de 10 sesiones o 20 decisiones en un estado, "
              "la cifra no se interpreta. Un mes casi nunca recorre varios regímenes: es una descripción, no un contraste "
              "(el análisis por régimen de FINSABER se hace con las estrategias de reglas en el histórico).\n",
              _tabla_md(pd.DataFrame(filas_r)) if filas_r else "Ninguna decisión tiene aún etiqueta."]
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:4]))
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_panel(panel: pd.DataFrame, dims: list, ruta: Path) -> None:
    filas = []
    for m in panel["mercado"].unique():
        g = panel[panel["mercado"] == m]
        for d in dims:
            if d in g and g[d].notna().any() and not (m == "Japón" and d in ("bitcoin", "macro")):
                etiqueta = f"global · {d}" if d in ("bitcoin", "macro") else f"{m} · {d.replace('_', ' ')}"
                filas.append((etiqueta, g.set_index("fecha")[d]))
    if not filas:
        return
    colores = {1: SERIES[2], 0: "#c8c8c8", -1: SERIES[1]}
    fig, ax = plt.subplots(figsize=(9, 0.5 * len(filas) + 1.3), dpi=110)
    _estilo(ax)
    ax.grid(False)
    paso = pd.Timedelta(days=1)
    for y, (nom, s_) in enumerate(filas):
        s_ = s_.dropna()
        tramos = (s_ != s_.shift()).cumsum()
        inicios = [(g.index[0], g.iloc[0]) for _, g in s_.groupby(tramos)]
        bordes = [i for i, _ in inicios[1:]] + [s_.index[-1] + paso]
        bloques = [(a, b, e) for (a, e), b in zip(inicios, bordes)]       # cada tramo llega hasta el siguiente
        for a, b, e in bloques:
            ax.barh(y, b - a, left=a, height=0.6, color=colores[TONO.get(e, 0)], edgecolor="white", linewidth=0.5)
        if len(bloques) <= 8:
            for a, b, e in bloques:
                if (b - a) >= (s_.index[-1] - s_.index[0]) / 10:
                    ax.text(a + (b - a) / 2, y, e, fontsize=7.5, color=TINTA, ha="center", va="center")
    ax.set_yticks(range(len(filas)), [f for f, _ in filas], fontsize=8, color=TINTA)
    ax.set_ylim(-0.6, len(filas) - 0.4)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=colores[t], label=nom) for t, nom in ((1, "favorable"), (0, "neutral"), (-1, "adverso"))],
              frameon=False, fontsize=8, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.12), labelcolor=TINTA)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(ruta, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description="Régimen de mercado diario y decisiones de los agentes por régimen (LoD2)")
    ap.add_argument("--carpeta", default="regimen")
    ap.add_argument("--csv", help="carpeta con TICKER.csv (Date, Open, High, Low, Close) en vez de yfinance")
    ap.add_argument("--casos", default="desacuerdo_analistas/casos.csv")
    ap.add_argument("--logs", help="si no hay casos.csv, carpeta de logs de TradingAgents")
    ap.add_argument("--inicio", default=None)
    ap.add_argument("--fin", default=None)
    ap.add_argument("--solo-panel", action="store_true", help="solo el panel, sin decisiones (también histórico)")
    ap.add_argument("--amplitud-csv", help="CSV de amplitud de tradermonty (URL o ruta); se guarda una copia con su SHA-256")
    args = ap.parse_args()
    if args.solo_panel:
        args.inicio, args.fin = args.inicio or INICIO, args.fin or FIN
    paso_regimen(args)


if __name__ == "__main__":
    main()
