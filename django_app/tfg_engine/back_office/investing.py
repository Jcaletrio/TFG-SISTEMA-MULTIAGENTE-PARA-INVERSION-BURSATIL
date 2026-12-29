"""Back Office: la señal diaria de Investing que anota Javier hacia las 22:15. Siempre visible (la anota él)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def senales(raiz: Path):
    """intercambio/diario/investing.csv (fecha, valor, horizonte y señal)."""
    return L.csv_de(L.base(raiz, "diario") / "investing.csv")
