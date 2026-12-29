"""Operación: el gasto de la API (el resumen que calcula api_key.coste en la VM; aquí no se recalcula) y el de Azure."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def api(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "gasto_api")


def azure(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "gasto_azure")
