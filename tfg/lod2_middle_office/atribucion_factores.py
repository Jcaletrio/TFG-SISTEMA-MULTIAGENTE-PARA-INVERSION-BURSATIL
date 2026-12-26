"""
Atribución a factores: ¿aciertan los agentes o van montados en el mercado y en estilos?

Oficina: Middle Office (riesgo) · Línea: segunda línea (LoD2)
Propietario: Middle Office (tfg-mo)
Cuándo corre: febrero de 2027
Lee: desacuerdo_analistas/casos.csv, diario humano, libro_carteras/resultados (catálogo), factores de French o ETF,
     precios
Escribe: atribucion_factores/senal/, atribucion_factores/cartera/
Idea de KTD-Fin (arXiv 2605.28359): sin descomponer la rentabilidad en mercado, estilo y
selección no se distingue la habilidad de la exposición pasiva. KTD-Fin usa un modelo tipo Barra
con regresiones transversales sobre los 300 valores del CSI300. Con los pocos valores de tu
lista eso no se puede estimar, así que aquí se usa el equivalente en serie temporal: exposiciones
estimadas antes del periodo y factores publicados (CAPM, Fama-French) o carteras de ETF.

1) senal: atribución de las señales. Puntúa al Portfolio Manager con Trading-R1 frente a tres
   etiquetas: bruta (la de siempre), relativa al índice local (precio del valor entre el índice,
   la opción «referencia» de comun/etiquetado.py) y residual (rendimiento del valor menos
   beta por el del índice, con la beta estimada en las 252 sesiones previas al periodo). Si la
   ventaja sobre Hold desaparece con la etiqueta residual, el PM acertaba el mercado, no el valor.
   Separa también el acierto de mercado (timing) del de selección: correlación de los puntos del
   PM con la etiqueta del índice y con la residual.
2) cartera: atribución de la rentabilidad diaria de las carteras del libro del Back Office (todas las del catálogo:
   agentes, humano, Investing, consenso, modelos de referencia, reglas de FINSABER, constantes y 1/N comprar y
   mantener; los pesos fijados al cierre de t cuentan desde t+1 y los costes son los del libro), como en KTD-Fin:
       R_p = Σ w·rf + Σ w·β·(r_mercado − rf) + Σ_k (Σ w·s_k)·f_k + [divisa] + Σ w·ε − costes
   con β y s_k estimadas en las 252 sesiones previas al periodo (sin mirar el futuro). Con menos
   de 120 sesiones (Anthropic cotiza desde el 19/11/2026) solo se estima la β de mercado, y con
   menos de 20 se supone β = 1; el informe lo indica.
   Las contribuciones diarias se enlazan con el método de Cariño para que sumen exactamente la
   rentabilidad compuesta (sumarlas sin enlazar, como parece hacer KTD-Fin, no cuadra con el total).
   Además, la regresión clásica en el periodo, CAPM y, con factores, Fama-French: alfa anualizada
   con errores de Newey-West. Y las inclinaciones de estilo de los valores en cartera (momento
   12-1, momento a 20 sesiones, volatilidad a 60 sesiones, beta, cercanía al máximo de 52 semanas),
   frente a la media del universo.
   Hasta el 22/12/2026 este script construía sus propias carteras (cada valor con su regla y 1/N fijo); ahora lee las
   del libro, así que agentes y modelos se atribuyen con las mismas carteras que mide el motor de riesgo.

Factores de estilo (opcionales):
  --factores ".T=Japan_5_Factors_Daily.csv,=F-F_Research_Data_5_Factors_2x3_daily.csv"
      ficheros diarios de la web de Kenneth French (o un CSV con columna de fecha y factores):
      EE. UU. para los valores de Nasdaq, NYSE y NYSE American; Japón para Metaplanet (3350.T).
      Varios ficheros para una región se unen con «+» (por ejemplo, el de momento).
      Si un fichero trae Mkt-RF y RF, ese mercado y ese tipo libre de riesgo sustituyen al índice.
  --estilos "MOM=MTUM-SPY,SIZE=IWM-SPY,BTC=BTC-USD"  carteras largas-cortas con ETF (yfinance o --csv).
      BTC=BTC-USD añade la exposición al bitcoin: Metaplanet es una empresa de tesorería en bitcoin,
      y sin ese factor su rentabilidad saldría como «selección».
Sin factores, el modelo es el CAPM con el índice local de cada valor.
Divisa (--moneda-base EUR): cada acción aporta además la variación de su moneda frente al euro
(EURUSD=X para las de EE. UU. y Canadá cotizadas en dólares, EURJPY=X para Metaplanet).

Uso:
  python -m tfg.lod2_middle_office.atribucion_factores senal --casos desacuerdo_analistas/casos.csv [--humano mis_decisiones.csv]
  python -m tfg.lod2_middle_office.atribucion_factores cartera --casos desacuerdo_analistas/casos.csv [--humano mis_decisiones.csv]
         [--factores ...] [--estilos ...] [--moneda-base EUR] [--carteras libro_carteras/resultados]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

import tfg.comun.etiquetado as et
from tfg.comun.escala import leer_humano, PUNTOS, SENTIDO
from tfg.comun.estadistica import dm_hac, ic_bootstrap, ols_hac
from tfg.comun.libro import AGENTES, REFERENCIA, leer_libro
from tfg.comun.precios import cargar_ohlc
from tfg.comun.presentacion import _estilo, _f, _p, _pct, _tabla_md, SERIES, TINTA
from tfg.comun.registro import cargar_decisiones
from tfg.comun.universo import INDICES_POR_SUFIJO, moneda_de, par_divisa


F_AGENTES, F_HUMANO = "Agentes (Portfolio Manager)", "Humano"
VENTANA_EST = 252
MIN_EST = 120     # sesiones para estimar todas las cargas
MIN_BETA = 20     # sesiones para estimar al menos la β de mercado


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def _mapa(texto: str, defecto: dict) -> dict:
    m = dict(defecto)
    for par in (texto or "").split(","):
        if "=" in par:
            k, v = par.split("=", 1)
            m = {k.strip(): v.strip(), **{a: b for a, b in m.items() if a != k.strip()}}
    return m


def _por_sufijo(ticker: str, mapa: dict):
    t = ticker.upper()
    for suf, v in mapa.items():
        if suf and t.endswith(suf.upper()):
            return v
    return mapa.get("")


def leer_factores(ruta: str) -> pd.DataFrame:
    """Fichero diario de Kenneth French (texto con cabecera) o CSV con fecha y factores, en fracción."""
    texto = Path(ruta).read_text(encoding="utf-8", errors="ignore").splitlines()
    cab, filas = None, []
    for linea in texto:
        partes = [x.strip() for x in linea.split(",")]
        if cab is None and len(partes) > 2 and any(re.fullmatch(r"Mkt-RF|SMB|HML|RMW|CMA|RF|Mom|WML|UMD", x, re.I) for x in partes):
            cab = ["fecha"] + partes[1:]
            continue
        if cab is not None:
            if partes and re.fullmatch(r"\d{8}", partes[0]):
                filas.append(partes[:len(cab)])
            elif filas:
                break
    if cab is not None and filas:
        df = pd.DataFrame(filas, columns=cab)
        df["fecha"] = pd.to_datetime(df["fecha"], format="%Y%m%d")
        df = df.set_index("fecha").apply(pd.to_numeric, errors="coerce") / 100      # French da porcentajes
    else:
        df = pd.read_csv(ruta)
        col = next(c for c in df.columns if c.lower() in ("fecha", "date"))
        df = df.set_index(pd.to_datetime(df.pop(col))).apply(pd.to_numeric, errors="coerce")
        if df.abs().quantile(0.99).max() > 0.2:
            df = df / 100
    df.columns = [str(c).strip() for c in df.columns]
    df = df.rename(columns={c: "Mom" for c in df.columns if c.upper() in ("WML", "UMD", "MOM")})
    df.index = pd.to_datetime(df.index).normalize()
    return df.sort_index()


def _nw_media(x: np.ndarray, lags: int = 5) -> tuple[float, float]:
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 10:
        return np.nan, np.nan
    b, se, _ = ols_hac(x, np.ones((len(x), 1)), lags)
    t = b[0] / se[0] if se[0] > 0 else np.nan
    return float(t), float(2 * stats.t.sf(abs(t), len(x) - 1)) if not np.isnan(t) else np.nan


def _carino(R: pd.Series, contrib: pd.DataFrame) -> pd.Series:
    """Enlace de Cariño: contribuciones diarias que suman la rentabilidad compuesta."""
    total = float((1 + R).prod() - 1)
    k = np.log1p(total) / total if abs(total) > 1e-12 else 1.0
    kt = np.where(np.abs(R) > 1e-12, np.log1p(R) / R.where(R.abs() > 1e-12, 1.0), 1.0)
    return (contrib.mul(kt, axis=0).sum() / k)


class Mercado:
    """Precios, índices, factores y tipo libre de riesgo para el universo."""

    def __init__(self, valores, inicio: pd.Timestamp, args):
        self.args = args
        desde = f"{inicio.year - 3}-01-01"
        self.indices_mapa = _mapa(args.indices, {".T": "^N225", ".TO": "^GSPTSE", ".V": "^GSPTSE", "": "^GSPC"})
        self.precios, self.ohlc = {}, {}
        for v in valores:
            try:
                d = cargar_ohlc(v, args, desde)
                self.ohlc[v], self.precios[v] = d, d["Close"]
            except Exception as exc:  # sin datos de ese valor
                print(f"  aviso: sin precios de {v} ({exc})")
        self.valores = list(self.precios)
        self.indice_de = {v: _por_sufijo(v, self.indices_mapa) for v in self.valores}
        self.indices = {}
        for i in set(self.indice_de.values()):
            try:
                self.indices[i] = cargar_ohlc(i, args, desde)["Close"]
            except Exception as exc:
                print(f"  aviso: sin datos del índice {i} ({exc})")
        cal = sorted(set().union(*[set(p.index) for p in self.precios.values()]))
        self.cal = pd.DatetimeIndex(cal)
        self.ret = pd.DataFrame({v: p.reindex(self.cal).ffill().pct_change() for v, p in self.precios.items()})
        self.ret_ind = pd.DataFrame({v: self.indices[self.indice_de[v]].reindex(self.cal).ffill().pct_change()
                                     if self.indice_de[v] in self.indices else np.nan for v in self.valores})
        self.rf = pd.Series((1 + args.rf) ** (1 / 252) - 1, index=self.cal)
        # Factores
        self.factores_por_valor, self.mercado_ff = {}, {}
        if getattr(args, "factores", None):
            regiones = {}
            for par in args.factores.split(","):
                if "=" not in par:
                    continue
                suf, rutas = par.split("=", 1)
                partes = [leer_factores(r.strip()) for r in rutas.split("+")]
                df = pd.concat(partes, axis=1)
                regiones[suf.strip()] = df.loc[:, ~df.columns.duplicated()]
            for v in self.valores:
                df = _por_sufijo(v, regiones)
                if df is None:
                    continue
                df = df.reindex(self.cal)
                if "Mkt-RF" in df:
                    self.mercado_ff[v] = df["Mkt-RF"]
                if "RF" in df and df["RF"].notna().any():
                    self.rf = df["RF"].ffill().fillna(self.rf)
                self.factores_por_valor[v] = df.drop(columns=[c for c in ("Mkt-RF", "RF") if c in df])
        if getattr(args, "estilos", None):
            etf = {}
            for par in args.estilos.split(","):
                if "=" not in par:
                    continue
                nombre, expr = par.split("=", 1)
                patas = expr.split("-")
                serie = None
                for j, t in enumerate(patas):
                    r = cargar_ohlc(t.strip(), args, desde)["Close"].reindex(self.cal).ffill().pct_change()
                    serie = r if serie is None else serie - r
                etf[nombre.strip()] = serie
            etf = pd.DataFrame(etf)
            for v in self.valores:
                self.factores_por_valor[v] = pd.concat([self.factores_por_valor.get(v, pd.DataFrame(index=self.cal)), etf], axis=1)
        self.fx = {}
        base = getattr(args, "moneda_base", None)
        if base:
            cambios = {}
            for v in self.valores:
                par = par_divisa(base, moneda_de(v))
                if par is None:
                    continue
                if par not in cambios:
                    try:
                        cambios[par] = cargar_ohlc(par, args, desde)["Close"].reindex(self.cal).ffill()
                    except Exception as exc:
                        print(f"  aviso: sin {par}; no se separa la divisa de {v} ({exc})")
                        cambios[par] = None
                if cambios[par] is not None:
                    # par = unidades de la moneda local por 1 unidad de la base: su inversa es el valor de la moneda local
                    self.fx[v] = (1 / cambios[par]).pct_change()

    def mercado_exceso(self, v: str) -> pd.Series:
        if v in self.mercado_ff:
            return self.mercado_ff[v]
        return self.ret_ind[v] - self.rf

    def estimar(self, inicio: pd.Timestamp) -> dict:
        """β y cargas de estilo de cada valor con las 252 sesiones anteriores al periodo."""
        out = {}
        for v in self.valores:
            y = (self.ret[v] - self.rf)
            X = pd.concat([self.mercado_exceso(v).rename("Mercado"), self.factores_por_valor.get(v, pd.DataFrame(index=self.cal))], axis=1)
            d = pd.concat([y.rename("y"), X], axis=1)
            d = d[d.index < inicio].dropna().iloc[-VENTANA_EST:]
            if len(d) >= MIN_EST:
                b, se, r2 = ols_hac(d["y"].to_numpy(), np.column_stack([np.ones(len(d)), d.drop(columns="y").to_numpy()]))
                out[v] = {"alfa": b[0], "cargas": pd.Series(b[1:], index=d.columns[1:]), "r2": r2, "n": len(d), "nota": ""}
                continue
            # Historia corta (p. ej., Anthropic, en bolsa desde el 19/11/2026): solo la β de mercado,
            # y si ni eso, β = 1. Las demás cargas quedan a cero y el informe lo dice.
            dm = pd.concat([y.rename("y"), self.mercado_exceso(v).rename("Mercado")], axis=1)
            dm = dm[dm.index < inicio].dropna().iloc[-VENTANA_EST:]
            cargas = pd.Series(0.0, index=X.columns)
            if len(dm) >= MIN_BETA:
                b, se, r2 = ols_hac(dm["y"].to_numpy(), np.column_stack([np.ones(len(dm)), dm["Mercado"].to_numpy()]))
                cargas["Mercado"] = b[1]
                nota = f"historia corta ({len(dm)} sesiones): solo β de mercado"
                alfa = b[0]
            else:
                cargas["Mercado"], alfa, r2 = 1.0, 0.0, np.nan
                nota = f"historia insuficiente ({len(dm)} sesiones): β supuesta = 1"
            print(f"  aviso: {v}: {nota}")
            out[v] = {"alfa": alfa, "cargas": cargas, "r2": r2, "n": len(dm), "nota": nota}
        return out


# ---------------------------------------------------------------------------
# 1) Señales
# ---------------------------------------------------------------------------

def senal(args) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta) / "senal"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec = cargar_decisiones(args)
    inicio = pd.Timestamp(args.inicio) if args.inicio else dec["fecha"].min()
    dec = dec[dec["fecha"] >= inicio]
    mk = Mercado(dec["valor"].unique(), inicio, args)
    expo = mk.estimar(inicio)
    hum = None
    if args.humano:
        hum = leer_humano(args.humano).rename(columns={"clase": "clase_h"})[["valor", "fecha", "clase_h"]]
    filas, series_v = [], {}
    for v, g in dec.groupby("valor"):
        if v not in expo or mk.indice_de[v] not in mk.indices:
            continue
        p = mk.precios[v]
        ind = mk.indices[mk.indice_de[v]]
        beta = float(expo[v]["cargas"]["Mercado"])
        r = p.pct_change()
        rm = ind.reindex(p.index).ffill().pct_change()
        residual = (1 + (r - beta * rm).fillna(0)).cumprod() * 100
        series_v[v] = ({"bruta": et.senal_diaria(p), "relativa al índice": et.senal_diaria(p, referencia=ind),
                        "residual (β)": et.senal_diaria(residual), "índice": et.senal_diaria(ind)}, g, beta)
    # Umbrales de cada tipo de etiqueta; los valores con poca historia usan los del resto del universo
    cortes = {}
    for tipo in ("bruta", "relativa al índice", "residual (β)", "índice"):
        try:
            cortes[tipo] = et.umbrales_universo({v: x[0][tipo] for v, x in series_v.items()}, inicio.strftime("%Y-%m-%d"))
        except ValueError as exc:
            print(f"  aviso: sin etiqueta {tipo} ({exc})")
            cortes[tipo] = {}
    cortos = sorted({v for c in cortes.values() for v, (_, t) in c.items() if t == "agrupados"})
    if cortos:
        print(f"  aviso: {', '.join(cortos)} con poca historia: umbrales del resto del universo")
    for v, (series, g, beta) in series_v.items():
        etq = {}
        for nombre, s in series.items():
            if v in cortes[nombre]:
                etq[nombre] = et.etiquetar(et.senal_en_decisiones(s, g["fecha"]), cortes[nombre][v][0])
            else:
                etq[nombre] = [None] * len(g)
        for i, (f, pm) in enumerate(zip(g["fecha"], g["portfolio_manager"])):
            filas.append({"valor": v, "fecha": f, "pm": pm, "beta": beta,
                          **{f"etq_{k}": (etq[k][i] if etq[k][i] in et.CLASES else None) for k in series}})
    b = pd.DataFrame(filas)
    if hum is not None:
        b = b.merge(hum, on=["valor", "fecha"], how="left")
    b.to_csv(carpeta / "etiquetas_por_tipo.csv", index=False)

    tipos = ["bruta", "relativa al índice", "residual (β)"]
    fuentes = [(F_AGENTES, "pm")] + ([(F_HUMANO, "clase_h")] if hum is not None else []) + [("Siempre comprar", None)]
    filas_t = []
    for t in tipos:
        x = b[b[f"etq_{t}"].notna()]
        hold = np.array(et.puntuar(["H"] * len(x), list(x[f"etq_{t}"])))
        for nombre, col in fuentes:
            clases = ["B"] * len(x) if col is None else list(x[col])
            ok = np.array([c in SENTIDO for c in clases])
            if ok.sum() < 10:
                continue
            rec = np.array(et.puntuar([c for c, o in zip(clases, ok) if o], list(x.loc[ok, f"etq_{t}"])))
            d = pd.Series(rec - hold[ok], index=x.loc[ok, "fecha"].to_numpy()).groupby(level=0).mean()
            d.index = pd.DatetimeIndex(d.index)
            lo, hi = ic_bootstrap(d, rng)
            _, p = dm_hac(d.to_numpy(), et.SESIONES_MAX)
            filas_t.append({"Etiqueta": t, "Fuente": nombre, "n": int(ok.sum()), "Recompensa": _f(rec.mean()),
                            "Frente a Hold (por fecha)": _f(d.mean()), "IC 95 % (bootstrap estacionario)": f"[{_f(lo)}, {_f(hi)}]",
                            "p Diebold-Mariano": _p(p)})
    tabla = pd.DataFrame(filas_t)
    # Timing frente a selección
    x = b[b["pm"].isin(list(PUNTOS))].copy()
    x["pts"] = x["pm"].map(PUNTOS)
    filas_c = []
    for t, nombre in (("índice", "Mercado (etiqueta del índice): timing"), ("residual (β)", "Valor sin mercado (residual): selección"),
                      ("bruta", "Movimiento total del valor")):
        y = x[x[f"etq_{t}"].notna()]
        if len(y) >= 10:
            rho, pv = stats.spearmanr(y["pts"], y[f"etq_{t}"].map(PUNTOS))
            filas_c.append({"Qué acierta": nombre, "Spearman con los puntos del PM": _f(rho, 2), "p": _p(pv), "n": len(y)})
    tabla_c = pd.DataFrame(filas_c)
    betas = b.groupby("valor")["beta"].first().map(lambda z: f"{z:.2f}").reset_index().rename(columns={"valor": "Valor", "beta": "β (hasta 252 sesiones previas)"})
    betas["Nota"] = betas["Valor"].map(lambda v: expo.get(v, {}).get("nota") or "-")

    L = ["# Atribución de las señales: ¿acierta el valor o el mercado?\n",
         f"Decisiones: {len(b)} · β estimadas con las {VENTANA_EST} sesiones previas al {inicio:%d/%m/%Y} frente al índice local.\n",
         "Etiquetas: bruta (la de siempre), relativa al índice (precio del valor entre el índice, β = 1) y residual "
         "(rendimiento menos β por el del índice). Los umbrales de Trading-R1 se calibran por separado para cada una "
         "con la historia anterior al periodo.\n",
         "## 1. Ventaja sobre Hold según la etiqueta\n", _tabla_md(tabla) if len(tabla) else "Sin datos.",
         "\n## 2. Timing frente a selección\n", _tabla_md(tabla_c) if len(tabla_c) else "Sin datos.",
         "\n## 3. Betas usadas\n", _tabla_md(betas), "\n## 4. Conclusión\n"]

    def ventaja(t):
        f = tabla[(tabla["Etiqueta"] == t) & (tabla["Fuente"] == F_AGENTES)] if len(tabla) else tabla
        if not len(f):
            return None, None
        p = f["p Diebold-Mariano"].iloc[0]
        return float(f["Frente a Hold (por fecha)"].iloc[0]), (0.0 if p == "<0,001" else float(p) if p != "-" else np.nan)
    vb, pb = ventaja("bruta")
    vr, pr = ventaja("residual (β)")
    if vb is not None and vr is not None:
        if pb < 0.05 and vb > 0 and not (pr < 0.05 and vr > 0):
            L.append(f"El Portfolio Manager supera a Hold con la etiqueta bruta ({_f(vb)}) pero no con la residual ({_f(vr)}, "
                     f"p {_p(pr)}): su acierto viene sobre todo del mercado, no de elegir valores.")
        elif pr < 0.05 and vr > 0:
            L.append(f"El Portfolio Manager supera a Hold también con la etiqueta residual ({_f(vr)}, p {_p(pr)}): acierta el "
                     "movimiento propio del valor, no solo el del mercado. Es evidencia de selección.")
        else:
            L.append(f"No hay ventaja significativa sobre Hold ni con la etiqueta bruta ({_f(vb)}, p {_p(pb)}) ni con la "
                     f"residual ({_f(vr)}, p {_p(pr)}).")
    corr = {f["Qué acierta"].split(" (")[0].split(":")[0]: f for f in filas_c}

    def signif_pos(f):
        return f is not None and f["p"] != "-" and (f["p"] == "<0,001" or float(f["p"]) < 0.05) and float(f["Spearman con los puntos del PM"]) > 0
    t_ok, s_ok = signif_pos(corr.get("Mercado")), signif_pos(corr.get("Valor sin mercado"))
    L.append("\nEn correlación (sin la matriz de recompensas de Trading-R1): " +
             ("el PM acierta tanto el mercado como el valor." if t_ok and s_ok else
              "el PM acierta sobre todo la dirección del mercado (timing), no la del valor." if t_ok else
              "el PM acierta el movimiento propio del valor (selección), no el del mercado." if s_ok else
              "no hay correlación significativa ni con el mercado ni con el valor."))
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(_tabla_md(tabla))
    print(_tabla_md(tabla_c))
    print(f"Informe en {carpeta / 'informe.md'}")


# ---------------------------------------------------------------------------
# 2) Carteras
# ---------------------------------------------------------------------------

def _caracteristicas(mk: Mercado, expo: dict) -> dict:
    out = {}
    for v in mk.valores:
        p = mk.precios[v].reindex(mk.cal).ffill()
        r = p.pct_change()
        out[v] = pd.DataFrame({"Momento 12-1": p.shift(21) / p.shift(252) - 1, "Momento 20 sesiones": p / p.shift(20) - 1,
                               "Volatilidad 60 sesiones": r.rolling(60).std() * np.sqrt(252),
                               "Cercanía al máximo de 52 semanas": p / p.rolling(252).max(),
                               "β": float(expo[v]["cargas"]["Mercado"]) if v in expo else np.nan})
    return out


def cartera(args) -> None:
    carpeta = Path(args.carpeta) / "cartera"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec = cargar_decisiones(args)
    inicio = pd.Timestamp(args.inicio) if args.inicio else dec["fecha"].min()
    dec = dec[dec["fecha"] >= inicio]
    mk = Mercado(dec["valor"].unique(), inicio, args)
    expo = mk.estimar(inicio)
    valores = [v for v in mk.valores if v in expo]
    if not valores:
        sys.exit("Ningún valor tiene historia suficiente para estimar sus exposiciones.")
    n = len(valores)
    dias = mk.cal[mk.cal >= inicio]
    # Pesos de cada cartera, del libro del Back Office (una sola construcción para todas las fuentes): los fijados
    # al cierre de t rinden en t+1 (fecha_resultado); el coste es el que apuntó el libro.
    libro = leer_libro(Path(args.carteras), incluir_indice=False)
    if not libro:
        sys.exit(f"No hay carteras en {args.carteras}; ejecuta antes python -m tfg.lod1_back_office.libro_carteras.")
    carteras, costes = {}, {}
    for nombre, df in libro.items():
        df = df.dropna(subset=["retorno"])
        df = df[df["fecha_resultado"] >= dias.min()]
        if df.empty or not (df["invertido"] > 0).any():
            continue
        Wl = pd.DataFrame([json.loads(x) for x in df["pesos"]], index=df["fecha_resultado"]).fillna(0.0)
        fuera = [c for c in Wl.columns if c not in valores and Wl[c].max() > 0]
        if fuera:
            print(f"  aviso: {nombre}: sin exposiciones estimadas para {', '.join(fuera)}; su peso no se atribuye")
        carteras[nombre] = Wl.reindex(columns=valores).fillna(0.0).reindex(dias).ffill().fillna(0.0)
        costes[nombre] = (df["retorno_hipotetico"] - df["retorno"]).set_axis(df["fecha_resultado"]).reindex(dias).fillna(0.0)

    filas, filas_r, curvas, contrib_tot = [], [], {}, {}
    descuadre = 0.0
    factores_nombres = sorted({c for v in valores for c in mk.factores_por_valor.get(v, pd.DataFrame()).columns})
    caract = _caracteristicas(mk, expo)
    filas_s = []
    for nombre, W in carteras.items():
        r = mk.ret.loc[dias, valores].fillna(0)
        rf = mk.rf.loc[dias]
        comp = pd.DataFrame(index=dias)
        comp["Libre de riesgo"] = W.sum(axis=1) * rf
        mercado, estilo, espec = pd.Series(0.0, index=dias), pd.DataFrame(0.0, index=dias, columns=factores_nombres), pd.Series(0.0, index=dias)
        timing = pd.Series(0.0, index=dias)
        divisa = pd.Series(0.0, index=dias)
        for v in valores:
            car = expo[v]["cargas"]
            m_ex = mk.mercado_exceso(v).loc[dias].fillna(0)
            f = mk.factores_por_valor.get(v, pd.DataFrame(index=mk.cal)).reindex(dias).fillna(0)
            explicado = car["Mercado"] * m_ex + sum((car[c] * f[c] for c in f.columns if c in car), pd.Series(0.0, index=dias))
            mercado += W[v].mean() * car["Mercado"] * m_ex
            timing += (W[v] - W[v].mean()) * car["Mercado"] * m_ex
            for c in f.columns:
                if c in car:
                    estilo[c] += W[v] * car[c] * f[c]
            espec += W[v] * (r[v] - rf - explicado)
            if v in mk.fx:
                divisa += W[v] * mk.fx[v].loc[dias].fillna(0) * (1 + r[v])
        comp["Mercado (exposición media)"] = mercado
        comp["Mercado (timing)"] = timing
        for c in factores_nombres:
            comp[f"Estilo: {c}"] = estilo[c]
        if mk.fx:
            comp["Divisa"] = divisa
        comp["Selección (específico)"] = espec
        comp["Costes"] = -costes[nombre]
        R = comp.sum(axis=1)
        enl = _carino(R, comp)
        total = float((1 + R).prod() - 1)
        descuadre = max(descuadre, abs(enl.sum() - total))
        contrib_tot[nombre] = enl
        fila = {"Cartera": nombre, "Rentabilidad compuesta": _pct(total, 2)}
        for c, val in enl.items():
            fila[c] = _pct(val, 2)
        fila["Suma sin enlazar"] = _pct(R.sum(), 2)
        t_sel, p_sel = _nw_media(comp["Selección (específico)"].to_numpy())
        fila["Selección: t de Newey-West"] = f"{t_sel:.2f}" if not np.isnan(t_sel) else "-"
        fila["p"] = _p(p_sel)
        t_tim, p_tim = _nw_media(comp["Mercado (timing)"].to_numpy())
        fila["Timing: t"] = f"{t_tim:.2f}" if not np.isnan(t_tim) else "-"
        fila["p timing"] = _p(p_tim)
        filas.append(fila)
        curvas[nombre] = comp.cumsum()
        # Regresión clásica en el periodo: CAPM y, si hay factores, Fama-French
        mercado_mezcla = sum(mk.mercado_exceso(v).loc[dias].fillna(0) for v in valores) / n
        bruto = (R - comp["Costes"] - rf).to_numpy()
        neto = (R - rf).to_numpy()
        for modelo, cols in (("CAPM", []), ("Con factores", factores_nombres)):
            if modelo != "CAPM" and not cols:
                continue
            Xf = [np.ones(len(dias)), mercado_mezcla.to_numpy()]
            for c in cols:
                Xf.append(pd.concat([mk.factores_por_valor[v][c].reindex(dias).fillna(0) for v in valores if c in mk.factores_por_valor.get(v, {})], axis=1).mean(axis=1).to_numpy())
            X = np.column_stack(Xf)
            b, se, r2 = ols_hac(bruto, X)
            bn, sen, _ = ols_hac(neto, X)
            filas_r.append({"Cartera": nombre, "Modelo": modelo, "Alfa anual antes de costes": _pct(b[0] * 252, 1),
                            "t": f"{b[0] / se[0]:.2f}" if se[0] > 0 else "-",
                            "Alfa anual neta": _pct(bn[0] * 252, 1), "t neta": f"{bn[0] / sen[0]:.2f}" if sen[0] > 0 else "-",
                            "β mercado": f"{b[1]:.2f}", "R²": f"{r2:.2f}", "Sesiones": len(dias)})
        # Inclinaciones de estilo (características de los valores en cartera frente a la media del universo)
        incl = {}
        for k in next(iter(caract.values())).columns:
            Z = pd.DataFrame({v: caract[v][k] for v in valores}).reindex(dias)
            Zs = Z.sub(Z.mean(axis=1), axis=0).div(Z.std(axis=1).replace(0, np.nan), axis=0)
            peso = W.sum(axis=1).replace(0, np.nan)
            incl[k] = float(((W * Zs).sum(axis=1) / peso).mean())
        filas_s.append({"Cartera": nombre, **{k: _f(val, 2) for k, val in incl.items()}})

    tabla = pd.DataFrame(filas)
    tabla_r = pd.DataFrame(filas_r)
    tabla_s = pd.DataFrame(filas_s)
    exp_tab = pd.DataFrame([{"Valor": v, "Índice": mk.indice_de[v], **{k: f"{val:.2f}" for k, val in expo[v]["cargas"].items()},
                             "R² estimación": f"{expo[v]['r2']:.2f}"} for v in valores])
    # Comparación de la selección diaria: agentes frente a comprar y mantener
    linea_cmp = ""
    if AGENTES in curvas and REFERENCIA in curvas:
        d = curvas[AGENTES]["Selección (específico)"].diff().fillna(curvas[AGENTES]["Selección (específico)"]) - \
            curvas[REFERENCIA]["Selección (específico)"].diff().fillna(curvas[REFERENCIA]["Selección (específico)"])
        _, p = dm_hac(d.to_numpy(), 5)
        linea_cmp = (f"Selección de los agentes menos la de comprar y mantener: {_pct(contrib_tot[AGENTES]['Selección (específico)'] - contrib_tot[REFERENCIA]['Selección (específico)'], 2)} "
                     f"en el periodo (p Diebold-Mariano diario {_p(p)}).")
    _grafico_cartera(contrib_tot, carpeta / "atribucion_carteras.png")
    L = ["# Atribución de la rentabilidad de las carteras\n",
         f"Universo: {', '.join(valores)} · periodo desde {inicio:%d/%m/%Y} ({len(dias)} sesiones) · pesos y costes del "
         f"libro del Back Office (las {len(carteras)} carteras invertidas del catálogo) · exposiciones estimadas con las {VENTANA_EST} sesiones previas · tipo libre de riesgo "
         f"{args.rf:.0%} (o el RF de los ficheros de factores) · factores de estilo: "
         f"{', '.join(factores_nombres) if factores_nombres else 'ninguno (CAPM)'}"
         f"{' · divisa separada (moneda base EUR)' if mk.fx else ''}\n",
         "## 1. Descomposición (enlazada con Cariño: las piezas suman la rentabilidad compuesta)\n", _tabla_md(tabla),
         f"\nComprobación: las piezas enlazadas suman la rentabilidad compuesta (descuadre máximo {descuadre * 1e4:.2f} pb). "
         "«Mercado (timing)» es lo ganado por entrar y salir del mercado frente a la exposición media del periodo.",
         "\n«Suma sin enlazar» es la suma simple de las contribuciones diarias: no coincide con la compuesta, que es "
         "probablemente lo que pasa en la tabla de KTD-Fin. La selección es lo único atribuible a la habilidad de elegir "
         "valores; el t de Newey-West contrasta si su media diaria es distinta de cero.\n",
         "![Atribución](atribucion_carteras.png)\n", linea_cmp,
         "\n## 2. Regresión en el periodo (alfa de Jensen)\n",
         "Mercado = media de los índices locales de los valores (exceso sobre el libre de riesgo). Con un trimestre, la "
         "alfa tiene un intervalo muy ancho: interpreta el t, no la cifra anualizada.\n", _tabla_md(tabla_r),
         "\n## 3. Inclinaciones de estilo (media de las puntuaciones z de los valores en cartera)\n",
         "0 = como la media del universo; positivo = más que la media. Con pocos valores, son orientativas.\n", _tabla_md(tabla_s),
         "\n## 4. Exposiciones estimadas de cada valor\n", _tabla_md(exp_tab), "\n## 5. Conclusión\n"]
    if AGENTES in contrib_tot:
        c = contrib_tot[AGENTES]
        fila = next(f for f in filas if f["Cartera"] == AGENTES)
        pasivo = c.get("Mercado (exposición media)", 0) + sum(val for k, val in c.items() if k.startswith("Estilo"))
        L.append(f"De la rentabilidad compuesta de los agentes ({fila['Rentabilidad compuesta']}), la exposición media al mercado "
                 f"y los estilos explican {_pct(pasivo, 2)}, el timing aporta {fila['Mercado (timing)']}, la selección "
                 f"{fila['Selección (específico)']} (t = {fila['Selección: t de Newey-West']}) y los costes restan "
                 f"{fila['Costes'].lstrip('-')}. ")

        def sig(pv, val):
            return pv != "-" and (pv == "<0,001" or float(pv) < 0.05) and val > 0
        sel, tim = sig(fila["p"], c["Selección (específico)"]), sig(fila["p timing"], c["Mercado (timing)"])
        L.append("Hay habilidad significativa en la selección de valores y en el timing." if sel and tim else
                 "La selección es significativa: hay habilidad más allá de la exposición pasiva." if sel else
                 "El timing es significativo: el PM gana entrando y saliendo del mercado, no eligiendo valores." if tim else
                 "Ni la selección ni el timing son significativos: como en KTD-Fin, la rentabilidad se explica por la "
                 "exposición pasiva al mercado y a los estilos.")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(_tabla_md(tabla))
    print(_tabla_md(tabla_r))
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_cartera(contrib: dict, ruta: Path) -> None:
    """Un panel por componente (más de cuatro colores no se distinguen bien)."""
    nombres = list(contrib)
    comps = []
    for c in next(iter(contrib.values())).index:
        if c == "Libre de riesgo":
            continue
        comps.append(c)
    estilos = [c for c in comps if c.startswith("Estilo")]
    paneles = [c for c in comps if not c.startswith("Estilo")]
    if estilos:
        pos = paneles.index("Mercado (timing)") + 1 if "Mercado (timing)" in paneles else 1
        paneles.insert(pos, "Estilo (suma)")
    fig, ejes = plt.subplots(1, len(paneles), figsize=(2.6 * len(paneles), 0.45 * len(nombres) + 1.6), dpi=110,
                             sharey=True, sharex=True)
    ejes = np.atleast_1d(ejes)
    y = np.arange(len(nombres))[::-1]
    for ax, comp in zip(ejes, paneles):
        _estilo(ax)
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color="#e6e6e6", linewidth=0.8)
        vals = [sum(contrib[n][e] for e in estilos) if comp == "Estilo (suma)" else contrib[n][comp] for n in nombres]
        ax.barh(y, np.array(vals) * 100, color=SERIES[0], height=0.6, edgecolor="white", linewidth=2)
        ax.axvline(0, color="#9c9c9c", lw=1)
        ax.set_title(comp, fontsize=9, color=TINTA, loc="left")
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:+.1f}%"))
        ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(4))
    ejes[0].set_yticks(y)
    ejes[0].set_yticklabels(nombres, color=TINTA, fontsize=9)
    fig.suptitle("Contribución a la rentabilidad del periodo (enlazada, misma escala en todos los paneles)", fontsize=10, color=TINTA, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description="Atribución a factores de las señales y carteras del TFG")
    ap.add_argument("--carpeta", default="atribucion_factores")
    ap.add_argument("--csv", help="carpeta con VALOR.csv, los índices y, si los usas, ETF y los cambios (EURUSD=X, EURJPY=X)")
    ap.add_argument("--semilla", type=int, default=42)
    ap.add_argument("--indices", default=INDICES_POR_SUFIJO, help="índice local por sufijo")
    ap.add_argument("--rf", type=float, default=0.03, help="tipo libre de riesgo anual si los factores no traen RF")
    ap.add_argument("--capital", type=float, default=10000)
    ap.add_argument("--comision", type=float, default=1.0)
    ap.add_argument("--deslizamiento", type=float, default=0.0005)
    ap.add_argument("--cambio", type=float, default=0.0025)
    sub = ap.add_subparsers(dest="paso", required=True)
    for nombre in ("senal", "cartera"):
        p = sub.add_parser(nombre)
        p.add_argument("--casos", default="desacuerdo_analistas/casos.csv")
        p.add_argument("--logs", help="si no hay casos.csv, carpeta de logs de TradingAgents")
        p.add_argument("--inicio")
        p.add_argument("--humano", help="CSV fecha,valor,decision")
        if nombre == "cartera":
            p.add_argument("--factores", help='ficheros de Kenneth French por sufijo: ".T=japon.csv,=eeuu.csv+eeuu_mom.csv"')
            p.add_argument("--estilos", help='carteras de ETF: "MOM=MTUM-SPY,VAL=VLUE-SPY"')
            p.add_argument("--moneda-base", choices=["EUR", "USD"], help="separa la contribución de la divisa")
            p.add_argument("--carteras", default="libro_carteras/resultados", help="carpeta del libro (catalogo.csv)")
    args = ap.parse_args()
    {"senal": senal, "cartera": cartera}[args.paso](args)


if __name__ == "__main__":
    main()
