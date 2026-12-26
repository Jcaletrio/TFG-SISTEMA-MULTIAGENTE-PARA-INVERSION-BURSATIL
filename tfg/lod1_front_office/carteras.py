"""
Construcción de las carteras del Front Office: pesos objetivo de cada cartera.

Oficina: Front Office · Línea: primera línea (LoD1)
Propietario: Front Office (tfg-fo)
Cuándo corre: se importa desde libro_carteras.py (cada mañana) y alerta_cartera_real.py
Lee: ratings de cada fuente (fuentes.py; el PM, de trading_memory.md o CSV fecha,valor,rating), precios
Escribe: nada: devuelve los pesos objetivo de cada cartera

Una sola regla de construcción para todas las fuentes de ratings (fuentes.py: agentes, humano, Investing,
consenso, modelos de referencia, reglas de FINSABER y constantes), de solo largos, con los mismos precios y costes:
  1/N:        los valores con un rating alcista vigente de la fuente (SB o B: Buy u Overweight), a partes iguales.
  mín. var.:  esos mismos valores, con pesos de mínima varianza (la «híbrida» de cada fuente).
Además, dos referencias: 1/N comprar y mantener (todo el universo a partes iguales el primer día y sin reajustes;
la de H2) y el índice. La mínima varianza usa la covarianza de Ledoit-Wolf de 252 sesiones y un tope por valor. Un
rating fechado el día d solo cuenta en reajustes posteriores a d, sea cual sea la fuente. Hasta el 22/12/2026
había tres construcciones distintas (esta, la de referencias_finsaber.py por valor y la de atribucion_factores.py);
ahora el libro del Back Office (libro_carteras.py) aplica solo esta y los demás leen el libro.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import optimize

from tfg.comun.escala import LARGO
from tfg.comun.libro import AGENTES, HIBRIDA, REGLA_1N, REGLA_BH, REGLA_INDICE, REGLA_MV
from tfg.comun.precios import Universo


VALIDOS = {"Buy", "Overweight", "Hold", "Underweight", "Sell"}


ALCISTAS = {"Buy", "Overweight"}


EQUIVALENCIAS = {"Strong buy": "Buy", "Neutral": "Hold", "Strong sell": "Sell"}


SEPARADOR = "<!-- ENTRY_END -->"


CARTERAS = ["Agentes (1/N)", "Híbrida", "1/N comprar y mantener", "Índice"]


COLORES = {"Agentes (1/N)": "#fdae61", "Híbrida": "#d7191c", "Siempre Overweight · mín. var.": "#2c7bb6",
           "Siempre Overweight · 1/N": "#7b3294", "1/N comprar y mantener": "#1a9641", "Índice": "#555555"}


def leer_recomendaciones(registro: Path | None, csv: Path | None) -> pd.DataFrame:
    """Fecha, valor y rating. REVIEW y ratings ilegibles se descartan: no cambian nada."""
    filas = []
    if registro:
        for bloque in registro.expanduser().read_text(encoding="utf-8").split(SEPARADOR):
            lineas = bloque.strip().splitlines()
            if not lineas:
                continue
            tag = lineas[0].strip()
            if tag.startswith("[") and tag.endswith("]"):
                campos = [c.strip() for c in tag[1:-1].split("|")]
                if len(campos) >= 3:
                    filas.append({"fecha": campos[0], "valor": campos[1], "rating": campos[2]})
    if csv:
        df = pd.read_csv(csv)
        df.columns = [c.strip().lower() for c in df.columns]
        filas += df[["fecha", "valor", "rating"]].to_dict("records")
    rec = pd.DataFrame(filas, columns=["fecha", "valor", "rating"])
    if rec.empty:
        sys.exit("No hay recomendaciones que leer.")
    rec["fecha"] = pd.to_datetime(rec["fecha"])
    rec["rating"] = rec["rating"].astype(str).str.strip().str.capitalize().replace(EQUIVALENCIAS)
    rec = rec[rec["rating"].isin(VALIDOS)]
    return rec.sort_values("fecha").drop_duplicates(["fecha", "valor"], keep="first")


def alcistas(rec: pd.DataFrame, t: pd.Timestamp, vigencia: int, incluir_dia: bool = False) -> list[str]:
    """Valores cuyo último rating vigente en t es alcista: SB o B (Buy u Overweight). `rec` tiene la columna
    clase (fuentes.py) o la columna rating del PM (Buy, Overweight...)."""
    return Vigentes(rec, vigencia, incluir_dia)(t)


class Vigentes:
    """El último rating de cada valor con fecha en [t − vigencia, t) (o hasta t incluido) y si es alcista.
    Precalcula, para cada fecha con ratings, el último de cada valor y su fecha: cada consulta es una búsqueda
    binaria, así que sirve igual para un mes que para diez años de ratings diarios."""

    def __init__(self, rec: pd.DataFrame, vigencia: int, incluir_dia: bool = False):
        rec = rec.sort_values("fecha", kind="stable")
        col = "clase" if "clase" in rec else "rating"
        alc = rec[col].isin(LARGO if col == "clase" else ALCISTAS).astype(float)
        ultimo = rec.assign(a=alc).groupby(["fecha", "valor"])["a"].last().unstack("valor")
        self.fechas = ultimo.index.values
        self.valores = list(ultimo.columns)
        tiene = ultimo.notna()
        fecha_ult = pd.DataFrame(np.where(tiene, self.fechas[:, None], np.datetime64("NaT")),
                                 index=ultimo.index, columns=ultimo.columns).ffill()
        self.alcista = ultimo.ffill().fillna(0.0).to_numpy() > 0
        self.desde = fecha_ult.to_numpy(dtype="datetime64[ns]")
        self.vigencia = np.timedelta64(int(vigencia), "D")
        self.lado = "right" if incluir_dia else "left"

    def __call__(self, t: pd.Timestamp) -> list[str]:
        i = int(np.searchsorted(self.fechas, np.datetime64(t, "ns"), side=self.lado)) - 1
        if i < 0:
            return []
        ok = self.alcista[i] & (self.desde[i] >= np.datetime64(t, "ns") - self.vigencia)
        return sorted(v for v, x in zip(self.valores, ok) if x)


def ledoit_wolf(x: np.ndarray) -> np.ndarray:
    """Covarianza contraída hacia la identidad escalada (Ledoit y Wolf, 2004)."""
    n, p = x.shape
    x = x - x.mean(axis=0)
    s = x.T @ x / n
    mu = np.trace(s) / p
    delta = ((s - mu * np.eye(p)) ** 2).sum() / p
    x2 = x ** 2
    beta = min(((x2.T @ x2).sum() / n - (s ** 2).sum()) / (p * n), delta)
    k = 0.0 if delta == 0 else beta / delta
    return k * mu * np.eye(p) + (1 - k) * s


def minima_varianza(cov: np.ndarray, tope: float) -> np.ndarray:
    """Pesos de solo largos que suman 1 con tope por valor. Si el tope no cabe, se relaja a 1/n."""
    p = cov.shape[0]
    if p == 1:
        return np.array([1.0])
    tope = max(tope, 1 / p)
    c = cov * 1e4                                    # mejor condicionado para el optimizador
    res = optimize.minimize(lambda w: w @ c @ w, np.full(p, 1 / p), jac=lambda w: 2 * c @ w,
                            method="SLSQP", bounds=[(0, tope)] * p,
                            constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1,
                                          "jac": lambda w: np.ones(p)}],
                            options={"ftol": 1e-12, "maxiter": 500})
    w = np.clip(res.x, 0, tope)
    return w / w.sum()


def reglas(universo: Universo, args):
    """Las dos reglas de construcción, iguales para todas las fuentes: 1/N y mínima varianza entre `nombres`."""
    n = args.ventana_cov

    def mv(t, nombres):
        nombres = universo.elegibles(t, nombres, n)
        if not nombres:
            return {}
        w = minima_varianza(ledoit_wolf(universo.ventana(t, nombres, n)), args.tope)
        return dict(zip(nombres, w))

    def iguales(t, nombres):
        nombres = universo.cotiza(t, nombres)
        return {v: 1 / len(nombres) for v in nombres} if nombres else {}
    return {REGLA_1N: iguales, REGLA_MV: mv}


def objetivos_fuente(universo: Universo, rec: pd.DataFrame, args) -> dict:
    """Pesos objetivo al cierre de t de las dos carteras de una fuente: {regla: función de t}."""
    r = reglas(universo, args)
    alc = Vigentes(rec, args.vigencia_dias, incluir_dia=getattr(args, "incluir_dia", False))
    return {REGLA_1N: lambda t: r[REGLA_1N](t, alc(t)), REGLA_MV: lambda t: r[REGLA_MV](t, alc(t))}


def objetivos_referencia(universo: Universo, valores: list[str], args) -> dict:
    """1/N comprar y mantener (todo el universo el primer día) y el índice, si se indica."""
    r = reglas(universo, args)
    obj = {REGLA_BH: lambda t: r[REGLA_1N](t, valores)}
    if args.indice and args.indice in universo.rets:
        obj[REGLA_INDICE] = lambda t: ({args.indice: 1.0} if universo.elegibles(t, [args.indice], args.ventana_cov) else {})
    return obj


def objetivos(universo: Universo, rec: pd.DataFrame, valores: list[str], args) -> dict:
    """Pesos objetivo de las carteras del Portfolio Manager con los nombres del plan (para la alerta)."""
    o = objetivos_fuente(universo, rec, args)
    return {AGENTES: o[REGLA_1N], HIBRIDA: o[REGLA_MV]}
