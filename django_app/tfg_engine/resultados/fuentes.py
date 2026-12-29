"""Resultados: el humano en el bucle, el concurso de fuentes y la réplica de Investing (en sombra con los reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L

CLAVES = ("humano_en_el_bucle", "concurso_fuentes", "replica_investing")


def informe(raiz: Path, clave: str) -> str | None:
    if clave not in CLAVES:
        raise KeyError(clave)
    return L.texto_de(L.base(raiz, clave) / "informe.md")


def tablas(raiz: Path, clave: str) -> dict[str, Path]:
    if clave not in CLAVES:
        raise KeyError(clave)
    return {p.stem: p for p in L.archivos(raiz, clave, "**/*.csv")}
