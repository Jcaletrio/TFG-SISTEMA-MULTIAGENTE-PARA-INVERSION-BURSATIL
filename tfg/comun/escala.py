"""
Escala de ratings común: los cinco niveles del Portfolio Manager y su lectura.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Validación (escala de ratings y lectura del diario humano)
Cuándo corre: se importa
Lee: diario de decisiones del humano (leer_humano)
Escribe: nada

PUNTOS y SENTIDO de cada clase (SS, S, H, B, SB), conversión desde números, códigos y palabras de Investing
(a_clase) y lectura del diario de decisiones del humano con la escala del PM (leer_humano: Buy = SB,
Overweight = B, Hold = H, Underweight = S, Sell = SS; rechaza cualquier palabra fuera de la escala y,
si existen, valida las columnas opcionales rating_pm, accion y motivo de la plantilla del diario).
Nombres de las fuentes que comparten los contrastes (F_AGENTES, F_HUMANO).
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd


PUNTOS = {"SS": -2, "S": -1, "H": 0, "B": 1, "SB": 2}


SENTIDO = {"SS": -1, "S": -1, "H": 0, "B": 1, "SB": 1}


def a_clase(x) -> str | None:
    """Número de −2 a 2, código SB/B/H/S/SS o palabra de Investing/español → clase."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    if isinstance(x, (int, float, np.integer, np.floating)):
        return DE_POSTURA.get(int(np.clip(round(float(x)), -2, 2)))
    s = str(x).strip()
    try:
        return a_clase(float(s.replace(",", ".")))
    except ValueError:
        return PALABRAS.get(s.lower())


ESCALA_HUMANO = {"buy": "SB", "overweight": "B", "hold": "H", "underweight": "S", "sell": "SS",
                 "comprar": "SB", "sobreponderar": "B", "mantener": "H", "infraponderar": "S", "vender": "SS",
                 **{c.lower(): c for c in PUNTOS}}


def a_clase_humano(x) -> str | None:
    """Diario humano: la escala de cinco niveles del Portfolio Manager (Buy = SB … Sell = SS)."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    return ESCALA_HUMANO.get(str(x).strip().lower())


ACCIONES = {"aprueba": "aprueba", "modifica": "modifica", "rechaza": "rechaza",
            "aprobar": "aprueba", "modificar": "modifica", "rechazar": "rechaza"}


def _vacio(x) -> bool:
    return x is None or (isinstance(x, float) and np.isnan(x)) or str(x).strip() == ""


def leer_humano(ruta: str) -> pd.DataFrame:
    """Lee el diario humano y rechaza cualquier decisión fuera de la escala, en vez de perderla.

    Columnas: fecha, valor, decision (obligatorias); hora, rating_pm, accion y motivo (opcionales, plantilla
    tfg/lod1_back_office/plantillas/diario_decisiones.csv). rating_pm es el rating del Portfolio Manager que
    tenías delante al decidir; accion dice qué hiciste con él: aprueba (decides lo mismo), modifica (decides otra
    clase) o rechaza (no sigues la propuesta). Con las dos se mide cuánto sigue el humano a los agentes. El motivo es
    obligatorio en las tres acciones. El diario solo se amplía (la LoD3 lo comprueba): para corregir una fila se añade
    otra con el mismo día y valor, y cuenta la última."""
    h = _leer_csv(ruta)
    if "valor" in h:                       # el diario solo se amplía: una corrección es una fila nueva que manda
        antes = len(h)
        h = h.drop_duplicates(["fecha", "valor"], keep="last").reset_index(drop=True)
        if len(h) < antes:
            print(f"  aviso: {antes - len(h)} filas del diario corregidas por una fila posterior del mismo día y valor "
                  "(cuenta la última)")
    col = "decision" if "decision" in h else "senal"
    h["clase"] = h[col].map(a_clase_humano)
    malas = h[h["clase"].isna()]
    if len(malas):
        sys.exit(f"El diario humano {ruta} tiene {len(malas)} decisiones fuera de la escala "
                 f"Buy/Overweight/Hold/Underweight/Sell: {sorted(set(malas[col].astype(str)))[:5]}")
    if "rating_pm" in h:
        h["clase_pm"] = h["rating_pm"].map(lambda x: None if _vacio(x) else a_clase_humano(x))
        malas = h[h["clase_pm"].isna() & ~h["rating_pm"].map(_vacio)]
        if len(malas):
            sys.exit(f"El diario humano {ruta} tiene {len(malas)} rating_pm fuera de la escala del PM: "
                     f"{sorted(set(malas['rating_pm'].astype(str)))[:5]}")
    if "accion" in h:
        h["accion"] = h["accion"].map(lambda x: None if _vacio(x) else ACCIONES.get(str(x).strip().lower(), "?"))
        malas = h[h["accion"] == "?"]
        if len(malas):
            sys.exit(f"El diario humano {ruta} tiene {len(malas)} acciones que no son aprueba, modifica o rechaza")
        if "clase_pm" in h:
            con = h["accion"].notna() & h["clase_pm"].notna()
            incoherentes = h[con & (h["accion"] == "aprueba") & (h["clase"] != h["clase_pm"])]
            if len(incoherentes):
                sys.exit(f"El diario humano {ruta} tiene {len(incoherentes)} filas con accion = aprueba y una decisión "
                         "distinta del rating del PM: corrige la acción (modifica o rechaza) o la decisión")
            sin_pm = h[h["accion"].notna() & h["clase_pm"].isna()]
            if len(sin_pm):
                print(f"  aviso: {len(sin_pm)} filas del diario con accion pero sin rating_pm")
            iguales = h[con & (h["accion"] == "modifica") & (h["clase"] == h["clase_pm"])]
            if len(iguales):
                print(f"  aviso: {len(iguales)} filas con accion = modifica y la misma clase que el PM")
        if "motivo" in h:
            sin_motivo = h[h["accion"].notna() & h["motivo"].map(_vacio)]
            if len(sin_motivo):
                print(f"  aviso: {len(sin_motivo)} decisiones sin motivo anotado (el motivo es obligatorio también al "
                      "aprobar: es la prueba de que se revisó la propuesta)")
    return h


def _codigo(x) -> str | None:
    return x if isinstance(x, str) and x in PUNTOS else None


def _leer_csv(ruta: str) -> pd.DataFrame:
    df = pd.read_csv(ruta)
    df.columns = [c.strip().lower().replace("ñ", "n") for c in df.columns]
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.normalize()
    return df


CINCO = {"buy": "SB", "overweight": "B", "hold": "H", "underweight": "S", "sell": "SS"}


TRES = {"buy": "B", "hold": "H", "sell": "S"}


DE_POSTURA = {2: "SB", 1: "B", 0: "H", -1: "S", -2: "SS"}


def clase_media(m: float) -> str | None:
    if m is None or np.isnan(m):
        return None
    return "SB" if m >= 1.5 else "B" if m >= 0.5 else "H" if m > -0.5 else "S" if m > -1.5 else "SS"


F_AGENTES, F_HUMANO = "Agentes (Portfolio Manager)", "Humano"


LARGO = {"SB", "B"}


PALABRAS = {"strong buy": "SB", "compra fuerte": "SB", "buy": "B", "compra": "B", "comprar": "B",
            "neutral": "H", "mantener": "H", "hold": "H", "sell": "S", "venta": "S", "vender": "S",
            "strong sell": "SS", "venta fuerte": "SS", **{c.lower(): c for c in PUNTOS}}
