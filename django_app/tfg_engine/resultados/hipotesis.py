"""Resultados: los contrastes de las hipótesis y la potencia (en sombra con los datos reales hasta el 01/02/2027)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def contrastes(raiz: Path) -> dict[str, Path]:
    return {p.stem: p for p in L.archivos(raiz, "contrastes", "**/*.csv")}


def informe_contrastes(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "contrastes") / "informe.md")


def potencia(raiz: Path) -> dict | None:
    return L.json_de(L.base(raiz, "potencia") / "nula_calibrada.json")


def efecto_minimo(raiz: Path):
    return L.csv_de(L.base(raiz, "potencia") / "mde.csv")
