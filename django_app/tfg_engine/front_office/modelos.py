"""Front Office: los modelos de referencia (señales de cinco niveles de cada noche y su calibración congelada el
27/12/2026). En sombra con los datos reales hasta el 01/02/2027."""

from __future__ import annotations

import re
from pathlib import Path

from tfg_engine.datos import lector as L

CLASES = ("SS", "S", "H", "B", "SB")            # tfg.comun.etiquetado.CLASES: de Strong Sell a Strong Buy


def senales(raiz: Path):
    """referencias_5niveles_vivo.csv: la señal de cada modelo, valor y noche (fecha, valor, fuente, senal…)."""
    return L.csv_de(L.base(raiz, "modelos_referencia") / "referencias_5niveles_vivo.csv")


def modelos(df) -> list[str]:
    """Los modelos en el orden en que aparecen en el archivo."""
    return list(dict.fromkeys(df["fuente"])) if df is not None and len(df) else []


def reparto(df) -> dict[str, dict[str, float]]:
    """Qué parte de sus señales da cada modelo en cada nivel (de SS a SB), contando las legibles."""
    out = {}
    for m in modelos(df):
        s = df.loc[df["fuente"] == m, "senal"]
        s = s[s.isin(CLASES)]
        out[m] = {c: float((s == c).mean()) if len(s) else 0.0 for c in CLASES}
    return out


def meta_congelado(raiz: Path) -> dict | None:
    return L.json_de(L.base(raiz, "modelos_referencia") / "congelado" / "meta.json")


def huellas_congelado(raiz: Path) -> list[tuple[str, str]]:
    """huellas.sha256 del congelado (archivo y huella), lo que entra en el sello de la LoD2."""
    texto = L.texto_de(L.base(raiz, "modelos_referencia") / "congelado" / "huellas.sha256") or ""
    filas = []
    for linea in texto.splitlines():
        partes = linea.split(maxsplit=1)
        if len(partes) == 2:
            filas.append((partes[1].lstrip("*").strip(), partes[0]))
    return filas


def informe_calibracion(raiz: Path) -> str | None:
    """El informe de la calibración congelada, sin la ruta de la carpeta de precios del equipo donde se calibró."""
    texto = L.texto_de(L.base(raiz, "modelos_referencia") / "congelado" / "informe_calibracion.md")
    return re.sub(r"Datos de .+? hasta el", "Datos de precios hasta el", texto) if texto else None
