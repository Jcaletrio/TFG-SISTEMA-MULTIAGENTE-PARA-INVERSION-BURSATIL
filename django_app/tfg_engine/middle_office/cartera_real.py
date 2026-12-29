"""Middle Office: el riesgo de la cartera real de Javier y su alerta (en sombra con los datos reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def alerta(raiz: Path) -> dict | None:
    return L.json_de(L.base(raiz, "riesgo_cartera_real") / "alerta.json")


def registro(raiz: Path):
    return L.csv_de(L.base(raiz, "riesgo_cartera_real") / "registro.csv")
