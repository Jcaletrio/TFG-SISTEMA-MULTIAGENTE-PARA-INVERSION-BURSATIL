"""Operación: las rutinas de cada ventana de la VM (qué pasos fueron bien, pararon o fallaron), el diario que bajó la VM,
la copia de seguridad, los avisos de Telegram y el PDF de cada noche. Todo visible siempre."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L

NOMBRE_VENTANA = {"noche": "noche", "manana": "mañana", "mensual": "mensual"}


def rutinas(raiz: Path) -> list[dict]:
    """Todas las rutinas, de la más antigua a la más reciente por su hora de inicio."""
    filas = [L.json_de(p) for p in L.archivos(raiz, "rutina")]
    return sorted((f for f in filas if isinstance(f, dict)), key=lambda f: f.get("inicio_utc", ""))


def ultima_rutina(raiz: Path) -> dict | None:
    lista = rutinas(raiz)
    return lista[-1] if lista else None


def diario(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "diario_estado")


def respaldo(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "respaldo_estado")


def avisos(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "avisos")


def pdfs(raiz: Path) -> dict[str, Path]:
    """PDF de cada noche: fecha → ruta."""
    return {f: L.ruta(raiz, "pdf_diario", fecha=f) for f in L.valores_de(raiz, "pdf_diario", "fecha")}
