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


def ultimas_comprobaciones(raiz: Path, n: int = 10) -> list[dict]:
    """Las últimas comprobaciones de que lo que corre es lo validado (fecha, si coincide y qué cambió)."""
    out = []
    for p in L.archivos(raiz, "comprobaciones", "*.json")[-n:]:
        c = L.json_de(p)
        if isinstance(c, dict):
            out.append(c)
    return out


def paradas(raiz: Path) -> list[dict]:
    """El historial de la parada (una fila por mañana), del más reciente al más antiguo."""
    tabla = historial_paradas(raiz)
    if tabla is None:
        return []
    return list(reversed(tabla.fillna("").astype(str).to_dict("records")))


def modelos(raiz: Path) -> list[dict]:
    """El inventario de los modelos (uso, materialidad, propietario…), en el orden de sus identificadores."""
    inv = inventario(raiz) or {}
    return sorted((m for m in inv.get("modelos", []) if isinstance(m, dict)), key=lambda m: str(m.get("id", "")))
