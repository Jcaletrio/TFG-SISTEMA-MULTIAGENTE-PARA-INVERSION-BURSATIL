"""
Back Office: las instantáneas de la cartera real de Trade Republic (solo lectura: posiciones, movimientos y órdenes
abiertas) y la sesión de Trade Republic que usa la VM. Siempre visibles. Recibe la raíz del modo.
"""

from __future__ import annotations

from pathlib import Path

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
