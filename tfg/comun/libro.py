"""
Nombres y lectura del libro de carteras: una sola forma de nombrar y leer las carteras simuladas.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Back Office (dueño del libro)
Cuándo corre: se importa
Lee: libro_carteras/resultados/catalogo.csv y diario_*.csv (o diario_largo_*.csv)
Escribe: nada

El Back Office lleva una cartera por cada fuente de ratings y regla de construcción (libro_carteras.py) y
escribe su catálogo. Todos los demás (motor de riesgo, backtesting, límites, atribución, contrastes,
costes y referencias de FINSABER) leen las carteras con estas funciones, para que agentes, humano, modelos
y reglas se nombren y se lean igual. Nadie construye carteras por su cuenta.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import pandas as pd


REGLA_1N, REGLA_MV, REGLA_BH, REGLA_INDICE = "1/N", "mín. var.", "comprar y mantener", "índice"
REFERENCIA = "1/N comprar y mantener"            # referencia de H2 y del tracking error
INDICE = "Índice"
AGENTES, HIBRIDA = "Agentes (1/N)", "Híbrida"   # nombres pre-registrados de las dos carteras del PM
ALIAS = {("Agentes", REGLA_1N): AGENTES, ("Agentes", REGLA_MV): HIBRIDA}
COLUMNAS_CATALOGO = ["archivo", "nombre", "fuente", "regla", "reajuste", "con_llm", "historia_larga", "descripcion"]


def nombre_cartera(fuente: str, regla: str) -> str:
    """Nombre de la cartera de una fuente con una regla: «<fuente> · 1/N» o «<fuente> · mín. var.»; las
    del Portfolio Manager conservan los nombres del plan (Agentes (1/N) e Híbrida)."""
    if (fuente, regla) in ALIAS:
        return ALIAS[(fuente, regla)]
    if regla == REGLA_BH:
        return REFERENCIA
    if regla == REGLA_INDICE:
        return INDICE
    return f"{fuente} · {regla}"


def archivo(nombre: str) -> str:
    """Nombre de fichero sin acentos ni símbolos: Agentes (1/N) → agentes_1_n."""
    sin_acentos = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", sin_acentos).strip("_").lower()


def leer_catalogo(carpeta: Path) -> pd.DataFrame:
    ruta = Path(carpeta) / "catalogo.csv"
    if not ruta.exists():
        raise SystemExit(f"No hay {ruta}; ejecuta antes python -m tfg.lod1_back_office.libro_carteras.")
    cat = pd.read_csv(ruta, dtype={"archivo": str})
    for c in ("con_llm", "historia_larga"):
        cat[c] = cat[c].astype(str).str.lower().isin(["true", "1", "sí", "si"])
    return cat


def leer_libro(carpeta: Path, largo: bool = False, incluir_indice: bool = True) -> dict:
    """{nombre: tabla diaria} del libro corto (el periodo en vivo y lo que siga) o del largo (historia de las
    carteras sin LLM ni calibración dentro de la muestra), en el orden del catálogo."""
    carpeta = Path(carpeta)
    cat = leer_catalogo(carpeta)
    prefijo = "diario_largo_" if largo else "diario_"
    out = {}
    for f in cat.itertuples():
        if not incluir_indice and f.regla == REGLA_INDICE:
            continue
        ruta = carpeta / f"{prefijo}{f.archivo}.csv"
        if not ruta.exists():
            continue
        out[f.nombre] = pd.read_csv(ruta, parse_dates=["fecha", "fecha_resultado"]).set_index("fecha").sort_index()
    return out


def nombre_de_archivo(carpeta: Path, ruta: Path) -> str:
    """Nombre de la cartera de un diario_*.csv según el catálogo de su carpeta."""
    clave = Path(ruta).stem.replace("diario_largo_", "").replace("diario_", "")
    try:
        cat = leer_catalogo(Path(carpeta))
        fila = cat[cat["archivo"] == clave]
        if len(fila):
            return str(fila["nombre"].iloc[0])
    except SystemExit:
        pass
    return clave.replace("_", " ")


def retorno_realizado(df: pd.DataFrame, columna: str = "retorno") -> pd.Series:
    """Rentabilidad de cada sesión cerrada, indexada por la fecha en que se realiza (fecha_resultado)."""
    return df.dropna(subset=[columna]).set_index("fecha_resultado")[columna].sort_index()
