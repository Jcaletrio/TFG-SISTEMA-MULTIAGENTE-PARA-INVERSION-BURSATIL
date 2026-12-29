"""Back Office: la conciliación de cada mañana entre lo que dice el diario y lo que ha pasado en Trade Republic."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def ultima(raiz: Path) -> dict | None:
    """La última conciliación: su instante, el informe y las dos tablas."""
    carpeta = L.ultima_carpeta(raiz, "conciliacion")
    if carpeta is None:
        return None
    return {"instante": carpeta.name, "informe": L.texto_de(carpeta / "informe.md"),
            "ejecuciones": L.csv_de(carpeta / "ejecuciones_vs_diario.csv"), "roturas": L.csv_de(carpeta / "roturas.csv")}
