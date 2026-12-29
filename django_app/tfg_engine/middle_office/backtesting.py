"""Middle Office: el backtesting del VaR (excepciones, semáforo de Basilea; en sombra con los datos reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def tablas(raiz: Path) -> dict[str, Path]:
    """Las tablas del backtesting (nombre → ruta del CSV)."""
    return {p.stem: p for p in L.archivos(raiz, "backtesting_var", "*.csv")}


def tabla(raiz: Path, nombre: str):
    return L.csv_de(L.base(raiz, "backtesting_var") / f"{nombre}.csv")
