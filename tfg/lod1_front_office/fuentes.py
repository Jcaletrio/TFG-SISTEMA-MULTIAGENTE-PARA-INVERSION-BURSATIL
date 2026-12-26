"""
Fuentes de ratings de las carteras: una tabla fecha, valor, clase por fuente, en la escala de cinco niveles.

Oficina: Front Office · Línea: primera línea (LoD1)
Propietario: Front Office (tfg-fo)
Cuándo corre: se importa desde libro_carteras.py (cada mañana) y alerta_cartera_real.py
Lee: recomendaciones del PM, diario humano, Investing.com, consenso de Yahoo, emisiones de modelos_referencia.py,
     precios (reglas de FINSABER)
Escribe: nada: devuelve los ratings de cada fuente

Todas las fuentes se pasan a la misma escala (SB, B, H, S, SS de tfg.comun.etiquetado) para que una sola regla
de construcción (carteras.py) haga sus carteras:
  - Agentes: rating del Portfolio Manager (Buy = SB, Overweight = B, Hold = H, Underweight = S, Sell = SS).
  - Humano: decisión del diario humano, con la misma escala.
  - Investing: resumen técnico diario anotado a mano (Strong Buy … Strong Sell).
  - Consenso Yahoo: clase del consenso de analistas capturado cada día (exploratorio).
  - Los cinco modelos de referencia (SMA, ARIMA, regresión logística, boosting y momentum): sus emisiones.
  - Las siete reglas de FINSABER: posición al cierre de cada día (invertido = B, fuera = S).
  - Siempre Overweight (B cada día en todos los valores) y Siempre Hold (H cada día).
Un rating fechado el día d recoge lo que se sabía al cierre de d y solo cuenta en reajustes posteriores a d,
igual para todas las fuentes. Las fuentes que no usan un LLM ni se calibraron con datos del periodo se pueden
generar hacia atrás sin sesgo de anticipación (historia_larga): las reglas de FINSABER y las constantes. Los
modelos de referencia no, porque se calibraron con datos anteriores a 2027 (su historia estaría dentro de la
muestra).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

import tfg.comun.etiquetado as et
from tfg.comun.escala import _leer_csv, a_clase, leer_humano
from tfg.comun.estrategias import ESTRATEGIAS, objetivo
from tfg.comun.precios import cargar_ohlc
from tfg.lod1_front_office.carteras import leer_recomendaciones


F_AGENTES, F_HUMANO, F_INVESTING, F_CONSENSO = "Agentes", "Humano", "Investing", "Consenso Yahoo"
F_OW, F_HOLD = "Siempre Overweight", "Siempre Hold"
MODELOS_REFERENCIA = ["SMA 10/20 (5 niveles)", "ARIMA(5,1,0) (5 niveles)", "Regresión logística",
                      "Boosting de árboles", "Momentum 12-1"]
REGLAS_FINSABER = ESTRATEGIAS[1:]            # comprar y mantener es Siempre Overweight con esta regla
COLUMNAS = ["fecha", "valor", "clase"]


@dataclass
class Fuente:
    nombre: str
    ratings: pd.DataFrame                    # fecha, valor, clase
    con_llm: bool
    historia_larga: bool
    descripcion: str


def _limpia(df: pd.DataFrame, valores: list[str]) -> pd.DataFrame:
    df = df[["fecha", "valor", "clase"]].copy()
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.normalize()
    df = df[df["clase"].isin(et.CLASES) & df["valor"].isin(valores)]
    return df.sort_values("fecha").drop_duplicates(["fecha", "valor"], keep="first").reset_index(drop=True)


def agentes(registro: str | None, csv: str | None, valores: list[str]) -> Fuente:
    rec = leer_recomendaciones(Path(registro) if registro else None, Path(csv) if csv else None)
    rec["clase"] = rec["rating"].map(et.MAPA_TRADINGAGENTS)
    return Fuente(F_AGENTES, _limpia(rec, valores), True, False,
                  "Portfolio Manager de TradingAgents (Buy y Overweight son alcistas)")


def humano(ruta: str, valores: list[str]) -> Fuente:
    h = leer_humano(ruta)
    return Fuente(F_HUMANO, _limpia(h, valores), False, False,
                  "decisiones del diario humano, en la escala del PM")


def investing(ruta: str, valores: list[str]) -> Fuente:
    inv = _leer_csv(ruta)
    if "horizonte" in inv:                   # el resumen técnico diario, como en H3
        inv = inv[inv["horizonte"].astype(str).str.lower().str.startswith(("d", "1d", "diar"))]
    inv = inv.assign(clase=inv["senal"].map(a_clase))
    return Fuente(F_INVESTING, _limpia(inv, valores), False, False,
                  "resumen técnico diario de Investing.com, anotado a mano")


def consenso(ruta: str, valores: list[str]) -> Fuente:
    c = pd.read_csv(ruta).rename(columns={"clase_consenso": "clase"})
    return Fuente(F_CONSENSO, _limpia(c, valores), False, False,
                  "consenso de analistas de Yahoo capturado cada día (exploratorio)")


def modelos(ruta: str, valores: list[str]) -> list[Fuente]:
    """Emisiones de modelos_referencia.py (exportar --origen vivo): una fuente por modelo. Siempre Hold y
    Siempre Overweight se generan aquí mismo (constantes), así que se ignoran en el fichero."""
    r = pd.read_csv(ruta)
    out = []
    for m in MODELOS_REFERENCIA:
        x = r[r["fuente"] == m].rename(columns={"senal": "clase"})
        if len(x):
            out.append(Fuente(m, _limpia(x, valores), False, False,
                              "modelo de referencia calibrado antes del periodo (sin historia larga: estaría dentro "
                              "de la muestra)"))
    return out


def constantes(fechas: pd.DatetimeIndex, valores: list[str]) -> list[Fuente]:
    rejilla = pd.MultiIndex.from_product([fechas, valores], names=["fecha", "valor"]).to_frame(index=False)
    return [Fuente(F_OW, _limpia(rejilla.assign(clase="B"), valores), False, True,
                   "Overweight cada día en todo el universo (con 1/N, la antigua 1/N reajustada; con mínima "
                   "varianza, la antigua Mínima varianza)"),
            Fuente(F_HOLD, _limpia(rejilla.assign(clase="H"), valores), False, True,
                   "Hold cada día: nunca invierte (efectivo)")]


def ancla_reglas(inicio: pd.Timestamp) -> pd.Timestamp:
    """Día fijo desde el que corre la máquina de estados de las reglas de FINSABER: diez años antes del inicio. Lo
    usan el libro y referencias_finsaber.py, para que la posición de un día sea la misma en todos los informes."""
    return pd.Timestamp(inicio) - pd.DateOffset(years=10)


def posiciones(df: pd.DataFrame, regla: str, desde: pd.Timestamp, hasta: pd.Timestamp) -> pd.Series:
    """Posición de una regla de FINSABER al cierre de cada día de [desde, hasta]. Los indicadores se calculan con
    toda la serie y la máquina de estados corre desde `desde`, que es fijo (el inicio del libro largo), para que
    la posición de un día no dependa de cuándo se lleva el libro. El ARIMA se reestima cada año natural con las
    756 sesiones anteriores, como las ventanas anuales de FINSABER."""
    if regla != "ARIMA (5,1,0)":
        p = objetivo(df, regla, desde, hasta)
        return p if p is not None else pd.Series(dtype=int)
    trozos = []
    for ano in range(desde.year, hasta.year + 1):
        a, b = max(desde, pd.Timestamp(ano, 1, 1)), min(hasta, pd.Timestamp(ano, 12, 31))
        p = objetivo(df, regla, a, b)
        if p is not None:
            trozos.append(p)
    return pd.concat(trozos) if trozos else pd.Series(dtype=int)


def finsaber(valores: list[str], desde: pd.Timestamp, hasta: pd.Timestamp, args) -> list[Fuente]:
    """Las siete reglas de FINSABER (sin comprar y mantener) como fuentes de ratings: invertido = B, fuera = S."""
    datos = {}
    for v in valores:
        try:
            datos[v] = cargar_ohlc(v, args, (desde - pd.DateOffset(years=4)).strftime("%Y-%m-%d"))
        except (FileNotFoundError, ValueError) as exc:
            print(f"  aviso: sin máximos y mínimos de {v} ({exc}); fuera de las reglas de FINSABER")
    out = []
    for regla in REGLAS_FINSABER:
        filas = []
        for v, df in datos.items():
            p = posiciones(df, regla, desde, hasta)
            if len(p):
                filas.append(pd.DataFrame({"fecha": p.index, "valor": v, "clase": np.where(p.to_numpy() > 0, "B", "S")}))
        rat = pd.concat(filas, ignore_index=True) if filas else pd.DataFrame(columns=COLUMNAS)
        out.append(Fuente(regla, _limpia(rat, valores), False, True,
                          "regla de FINSABER: B mientras está invertida, S fuera"))
    return out


def todas(args, valores: list[str], fechas: pd.DatetimeIndex, desde_reglas: pd.Timestamp) -> list[Fuente]:
    """Fuentes disponibles con los argumentos dados, en el orden del catálogo."""
    fuentes = []
    if getattr(args, "registro", None) or getattr(args, "recomendaciones", None):
        fuentes.append(agentes(args.registro, args.recomendaciones, valores))
    if getattr(args, "humano", None):
        fuentes.append(humano(args.humano, valores))
    if getattr(args, "investing", None):
        fuentes.append(investing(args.investing, valores))
    if getattr(args, "consenso", None):
        fuentes.append(consenso(args.consenso, valores))
    if getattr(args, "referencias", None):
        fuentes += modelos(args.referencias, valores)
    if not getattr(args, "sin_finsaber", False):
        fuentes += finsaber(valores, desde_reglas, fechas[-1], args)
    fuentes += constantes(fechas[fechas >= desde_reglas - pd.Timedelta(days=10)], valores)
    return fuentes
