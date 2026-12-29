"""LoD3: la cadena de huellas y su cabeza (visibles siempre) y el informe de auditoría (en sombra con los reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def cabeza(raiz: Path) -> str | None:
    texto = L.leer_texto(raiz, "cabeza")
    return texto.strip() if texto else None


def cadena(raiz: Path):
    return L.leer_csv(raiz, "cadena")


def informe(raiz: Path) -> str | None:
    return L.leer_texto(raiz, "informe_lod3")
