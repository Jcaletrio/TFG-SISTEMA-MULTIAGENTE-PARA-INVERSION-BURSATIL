"""Middle Office: los límites de riesgo y los cortacircuitos de la cartera de los agentes (en sombra con los reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def archivos(raiz: Path) -> dict[str, Path]:
    """Lo que deja fo/limites (nombre relativo → ruta)."""
    carpeta = L.base(raiz, "limites")
    return {p.relative_to(carpeta).as_posix(): p for p in L.archivos(raiz, "limites", "**/*")}


def informe(raiz: Path, nombre: str = "informe.md") -> str | None:
    return L.texto_de(L.ultimo(raiz, "limites", f"**/{nombre}"))
