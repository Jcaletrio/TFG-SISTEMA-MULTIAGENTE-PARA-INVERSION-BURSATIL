"""Back Office: la conciliación de cada mañana entre lo que dice el diario y lo que ha pasado en Trade Republic.
Sin rentabilidades (el informe de conciliacion_back_office.py no las lleva, para no contaminar H4)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L

RESPALDADA = "respaldada"           # el estado de una ejecución que cuadra con el diario (conciliacion_back_office.py)


def ultima(raiz: Path) -> dict | None:
    """La última conciliación: su instante, el informe y las dos tablas."""
    carpeta = L.ultima_carpeta(raiz, "conciliacion")
    if carpeta is None:
        return None
    return {"instante": carpeta.name, "informe": L.texto_de(carpeta / "informe.md"),
            "ejecuciones": L.csv_de(carpeta / "ejecuciones_vs_diario.csv"), "roturas": L.csv_de(carpeta / "roturas.csv")}


def excepciones(raiz: Path) -> dict | None:
    """Lo que no cuadra en la última conciliación: las roturas de los controles C0–C6 y las decisiones sin operación
    u operaciones sin decisión del cruce diario × ejecuciones; y el resumen del informe (sin cifras de rendimiento)."""
    c = ultima(raiz)
    if c is None:
        return None
    roturas = [] if c["roturas"] is None else c["roturas"].fillna("").to_dict("records")
    cruce = [] if c["ejecuciones"] is None else [f for f in c["ejecuciones"].fillna("").to_dict("records")
                                                 if f.get("estado") != RESPALDADA]
    lineas = [x.strip() for x in (c["informe"] or "").splitlines() if x.strip() and not x.startswith("#")]
    return {"instante": c["instante"], "roturas": roturas, "cruce": cruce, "resumen": lineas[:6]}
