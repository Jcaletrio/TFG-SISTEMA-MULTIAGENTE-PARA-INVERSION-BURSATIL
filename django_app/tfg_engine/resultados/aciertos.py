"""Resultados: las señales puntuadas de cada fuente (para las matrices de confusión). En sombra con los reales."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def senales_puntuadas(raiz: Path):
    return L.csv_de(L.base(raiz, "senales_puntuadas") / "vivo" / "senales_puntuadas.csv")


def informe(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "senales_puntuadas") / "vivo" / "informe.md")
