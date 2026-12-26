"""
Formato común de tablas Markdown, cifras y gráficos de los informes.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Validación (formato de tablas y gráficos)
Cuándo corre: se importa
Lee: nada
Escribe: nada
"""

from __future__ import annotations

import numpy as np
import pandas as pd


TINTA, TINTA2, REJILLA, FONDO_GRIS = "#191919", "#666666", "#e6e6e6", "#f2f2f2"


SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]


def _estilo(ax) -> None:
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    for lado in ("left", "bottom"):
        ax.spines[lado].set_color("#bdbdbd")
    ax.tick_params(colors=TINTA2, labelsize=8)
    ax.grid(axis="y", color=REJILLA, linewidth=0.8)
    ax.set_axisbelow(True)


def _f(x, dec=3) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:+.{dec}f}"


def _p(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else ("<0,001" if x < 0.001 else f"{x:.3f}")


def _pct(x, dec=1) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{dec}%}"


def _tabla_md(df: pd.DataFrame) -> str:
    filas = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    filas += ["| " + " | ".join(map(str, r)) + " |" for r in df.itertuples(index=False)]
    return "\n".join(filas)
