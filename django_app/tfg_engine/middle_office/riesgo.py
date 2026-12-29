"""Middle Office: el motor de riesgo de cada mañana (VaR, ES y exposición de cada cartera; en sombra con los reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def del_dia(raiz: Path, fecha: str | None = None) -> dict | None:
    """El JSON del motor de riesgo de una mañana (la última si no se dice)."""
    if fecha:
        return L.json_de(L.base(raiz, "motor_riesgo") / "sombra" / f"{fecha}.json")
    return L.json_de(L.ultimo(raiz, "motor_riesgo", "sombra/20*.json"))


def registro(raiz: Path):
    return L.csv_de(L.base(raiz, "motor_riesgo") / "sombra" / "registro.csv")
