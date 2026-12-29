"""LoD2, gobierno de modelos: la parada (visible siempre, sin cifras), el inventario, las comprobaciones de que lo que
corre es lo validado y el seguimiento visible; el seguimiento completo, en sombra con los datos reales."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def parada(raiz: Path) -> dict | None:
    """estado.json de la parada: si la LoD2 ha parado el sistema y por qué."""
    return L.leer_json(raiz, "parada_lod2")


def historial_paradas(raiz: Path):
    return L.leer_csv(raiz, "historial_paradas")


def inventario(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "inventario")


def comprobaciones(raiz: Path) -> dict | None:
    """La última comprobación de que lo que corre es lo validado."""
    return L.json_de(L.ultimo(raiz, "comprobaciones", "*.json"))


def seguimiento_visible(raiz: Path, fecha: str | None = None) -> dict | None:
    if fecha:
        return L.leer_json(raiz, "seguimiento_visible", fecha=fecha)
    return L.json_de(L.ultimo(raiz, "seguimiento_visible"))


def seguimiento_sombra(raiz: Path, fecha: str | None = None) -> dict | None:
    if fecha:
        return L.json_de(L.base(raiz, "seguimiento_sombra") / f"{fecha}.json")
    return L.json_de(L.ultimo(raiz, "seguimiento_sombra", "*.json"))
