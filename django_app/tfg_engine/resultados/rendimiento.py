"""Resultados: el libro de carteras (riqueza, rendimiento y exposición de cada cartera), el €STR y el rendimiento de
cada fuente. En sombra con los datos reales hasta el 01/02/2027. No calcula nada: lo calculan los scripts de la VM."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def catalogo(raiz: Path):
    """catalogo.csv del libro de carteras (una fila por cartera)."""
    return L.csv_de(L.base(raiz, "libro_carteras") / "catalogo.csv")


def diario_cartera(raiz: Path, nombre: str):
    """diario_<cartera>.csv del libro: riqueza, rendimiento y exposición de cada sesión."""
    return L.csv_de(L.base(raiz, "libro_carteras") / f"diario_{nombre}.csv")


def estr(raiz: Path):
    return L.leer_csv(raiz, "estr")


def fuentes(raiz: Path) -> dict[str, Path]:
    """Las tablas de rendimiento_fuentes (nombre → ruta)."""
    return {p.stem: p for p in L.archivos(raiz, "rendimiento_fuentes", "**/*.csv")}


def informe_fuentes(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "rendimiento_fuentes") / "informe.md")
