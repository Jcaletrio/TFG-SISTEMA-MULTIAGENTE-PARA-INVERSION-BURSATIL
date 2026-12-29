"""LoD2, validación: el sello, la robustez, la sensibilidad, la auditoría de cifras, el control de anticipación, la
adecuación y las fichas de los modelos. Todo en sombra con los datos reales hasta el 01/02/2027."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L

CLAVES = ("sello_lod2", "robustez", "sensibilidad", "auditoria_cifras", "control_anticipacion", "adecuacion",
          "fichas_modelos")


def sello(raiz: Path) -> dict | None:
    return L.json_de(L.base(raiz, "sello_lod2") / "sello.json")


def informe(raiz: Path, clave: str, nombre: str = "informe.md") -> str | None:
    if clave not in CLAVES:
        raise KeyError(clave)
    p = L.base(raiz, clave) / nombre
    return L.texto_de(p if p.is_file() else L.ultimo(raiz, clave, f"**/{nombre}"))


def tablas(raiz: Path, clave: str) -> dict[str, Path]:
    if clave not in CLAVES:
        raise KeyError(clave)
    return {p.stem: p for p in L.archivos(raiz, clave, "**/*.csv")}
