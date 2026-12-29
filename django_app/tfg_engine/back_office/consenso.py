"""Back Office: el consenso de analistas de Yahoo capturado cada noche (en sombra con los datos reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def capturas(raiz: Path):
    """consenso.csv: una fila por valor y noche."""
    return L.csv_de(L.base(raiz, "consenso_yahoo") / "consenso.csv")


def evaluacion(raiz: Path) -> str | None:
    """El informe de la evaluación del consenso, si ya se ha hecho."""
    return L.texto_de(L.ultimo(raiz, "consenso_yahoo", "**/informe*.md"))
