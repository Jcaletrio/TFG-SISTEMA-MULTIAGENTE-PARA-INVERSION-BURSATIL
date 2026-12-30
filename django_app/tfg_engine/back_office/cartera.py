"""
Back Office: las instantáneas de la cartera real de Trade Republic (solo lectura: posiciones, movimientos y órdenes
abiertas) y la sesión de Trade Republic que usa la VM. Siempre visibles. Recibe la raíz del modo.

Valor de mercado y pesos (decisión de Javier del 29/12/2026): Trade Republic solo da el precio medio de compra, así que
se valoran al último cierre de la copia de precios que baja el libro cada mañana (bo/libro_carteras/precios/), pasado
a euros con tfg.comun.precios.cargar_precios, y los pesos salen de la misma función que usa el Middle Office para la
cartera real (tfg.lod2_middle_office.alerta_cartera_real.pesos_reales). No se dibuja ningún precio.
"""

from __future__ import annotations

import contextlib
import io
from pathlib import Path
from types import SimpleNamespace

from tfg.comun.universo import NOMBRES, moneda_de
from tfg_engine.datos import lector as L


def instantes(raiz: Path) -> list[str]:
    """Instantáneas de la cartera (carpetas AAAA-MM-DD_HHMMZ), de la más antigua a la más reciente."""
    return L.valores_de(raiz, "cartera_real", "instante")


def _instante(raiz: Path, instante: str | None) -> str | None:
    return instante or (instantes(raiz) or [None])[-1]


def cartera(raiz: Path, instante: str | None = None):
    """cartera_real.csv de una instantánea (la última si no se dice), con la fila EFECTIVO."""
    instante = _instante(raiz, instante)
    return L.leer_csv(raiz, "cartera_real", instante=instante) if instante else None


def _de_instantanea(raiz: Path, instante: str | None, nombre: str):
    instante = _instante(raiz, instante)
    if not instante:
        return None
    p = L.base(raiz, "cartera_real") / instante / nombre
    return L.json_de(p) if nombre.endswith(".json") else L.csv_de(p)


def movimientos(raiz: Path, instante: str | None = None):
    return _de_instantanea(raiz, instante, "movimientos.csv")


def ordenes_abiertas(raiz: Path, instante: str | None = None):
    return _de_instantanea(raiz, instante, "ordenes_abiertas.csv")


def meta(raiz: Path, instante: str | None = None) -> dict | None:
    return _de_instantanea(raiz, instante, "meta.json")


def sesion_tr(raiz: Path) -> dict | None:
    """tr_sesion.json de tr_lectura estado: hasta cuándo vale la sesión que usa la VM."""
    return L.leer_json(raiz, "tr_sesion")


def _carpeta_precios(raiz: Path, dia: str) -> Path | None:
    """La copia de precios de la mañana de la instantánea (o la última anterior)."""
    dias = [d for d in L.valores_de(raiz, "precios", "fecha") if d <= dia]
    return L.base(raiz, "precios") / dias[-1] if dias else None


def posiciones(raiz: Path, instante: str | None = None) -> dict | None:
    """La última instantánea (o la pedida) valorada al último cierre: una fila por posición con títulos, precio medio,
    último cierre en euros, valor de mercado y peso; el efectivo y el total. Sin copia de precios, las posiciones van
    sin valor de mercado."""
    instante = _instante(raiz, instante)
    tabla = cartera(raiz, instante) if instante else None
    if tabla is None:
        return None
    dia = instante[:10]
    carpeta = _carpeta_precios(raiz, dia)
    valores = [str(v) for v in tabla["valor"] if str(v).upper() != "EFECTIVO"]
    cierres, fecha_precio = {}, None
    if carpeta is not None:
        import pandas as pd
        from tfg.comun.precios import cargar_precios
        args = SimpleNamespace(carpeta=str(carpeta.parent), csv=str(carpeta), moneda_base="EUR")
        with contextlib.redirect_stdout(io.StringIO()):          # sus avisos van a la consola de la VM
            precios = cargar_precios(valores, "2000-01-01", "2100-01-01", args)
        precios = precios[precios.index <= pd.Timestamp(dia)]
        if len(precios):
            cierres = precios.iloc[-1]
            fecha_precio = precios.index[-1].strftime("%Y-%m-%d")
    pesos, total = {}, None
    if len(cierres):
        from tfg.lod2_middle_office.alerta_cartera_real import pesos_reales
        with contextlib.redirect_stdout(io.StringIO()):
            pesos, total = pesos_reales(tabla, cierres)
    filas, efectivo = [], None
    for r in tabla.itertuples():
        v = str(r.valor)
        if v.upper() == "EFECTIVO":
            efectivo = float(r.cantidad)
            continue
        cierre = float(cierres[v]) if v in getattr(cierres, "index", []) and cierres[v] == cierres[v] else None
        filas.append({"valor": v, "nombre": NOMBRES.get(v, v), "titulos": float(r.cantidad),
                      "precio_medio_eur": None if r.precio_medio_eur != r.precio_medio_eur else float(r.precio_medio_eur),
                      "cierre_eur": cierre, "moneda": moneda_de(v),
                      "valor_eur": (pesos.get(v, 0.0) * total) if total and v in pesos else None,
                      "peso": pesos.get(v)})
    filas.sort(key=lambda f: -(f["valor_eur"] or 0.0))
    return {"instante": instante, "filas": filas, "efectivo": efectivo, "total": total,
            "peso_efectivo": (efectivo / total) if total and efectivo is not None else None,
            "fecha_precio": fecha_precio, "meta": meta(raiz, instante)}
