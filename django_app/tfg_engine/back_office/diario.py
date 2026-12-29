"""Back Office: el diario de decisiones del humano (lo que Javier anota antes de operar). Siempre visible."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def decisiones(raiz: Path):
    """intercambio/diario/diario_decisiones.csv (fecha, hora, valor, decisión, rating del PM, acción y motivo)."""
    return L.csv_de(L.base(raiz, "diario") / "diario_decisiones.csv")
