"""
Figuras reutilizables de Plotly con el tema del terminal. Reciben datos ya preparados (nunca calculan una métrica:
eso es de tfg.comun) y devuelven una go.Figure que tema.figura_json convierte para la plantilla.

Reglas de la sección 7: sin tartas, sin 3D y nunca dos ejes verticales; etiquetas directas en vez de leyenda con
cuatro series o menos; cada fuente con su color fijo (indice_color).
"""

from __future__ import annotations

from collections.abc import Sequence

import plotly.graph_objects as go

from .tema import PALETA, SERIES, MONO


def color_serie(indice: int) -> str:
    """El color fijo de la serie i (Agentes 1/N, el primero; Humano, el segundo…). Más de 8: «Otras» en gris."""
    return SERIES[indice] if 0 <= indice < len(SERIES) else PALETA["texto_2"]


def lineas(x: Sequence, series: dict[str, Sequence[float]], colores: dict[str, int] | None = None,
           formato_y: str = ",.1f", sufijo: str = "") -> go.Figure:
    """Una línea por serie sobre el mismo eje de fechas; etiqueta directa al final si hay 4 o menos."""
    fig = go.Figure()
    directas = len(series) <= 4
    for i, (nombre, y) in enumerate(series.items()):
        c = color_serie((colores or {}).get(nombre, i))
        fig.add_trace(go.Scatter(x=list(x), y=list(y), name=nombre, mode="lines", line=dict(color=c),
                                 hovertemplate=f"%{{y:{formato_y}}}{sufijo}<extra>{nombre}</extra>"))
        if directas and len(y):
            fig.add_annotation(x=list(x)[-1], y=list(y)[-1], text=nombre, showarrow=False, xanchor="left",
                               xshift=6, font=dict(size=11, color=c))
    fig.update_layout(showlegend=not directas, margin=dict(r=120 if directas else 16))
    fig.update_yaxes(tickformat=formato_y, ticksuffix=sufijo)
    return fig


def barras(categorias: Sequence[str], series: dict[str, Sequence[float]], colores: dict[str, int] | None = None,
           formato_y: str = ",.2f", sufijo: str = "", horizontal: bool = False) -> go.Figure:
    fig = go.Figure()
    for i, (nombre, y) in enumerate(series.items()):
        c = color_serie((colores or {}).get(nombre, i))
        args = dict(y=list(categorias), x=list(y), orientation="h") if horizontal else dict(x=list(categorias), y=list(y))
        fig.add_trace(go.Bar(name=nombre, marker=dict(color=c), **args,
                             hovertemplate=f"%{{{'x' if horizontal else 'y'}:{formato_y}}}{sufijo}<extra>{nombre}</extra>"))
    fig.update_layout(barmode="group", showlegend=len(series) > 1)
    (fig.update_xaxes if horizontal else fig.update_yaxes)(tickformat=formato_y, ticksuffix=sufijo)
    return fig


def matriz(z: Sequence[Sequence[float]], filas: Sequence[str], columnas: Sequence[str],
           texto: Sequence[Sequence[str]] | None = None, titulo_filas: str = "Predicción",
           titulo_columnas: str = "Realidad", escala=None) -> go.Figure:
    """Mapa de calor de magnitud (una sola gama de azules), con el texto de cada celda y la diagonal resaltada."""
    fig = go.Figure(go.Heatmap(z=z, x=list(columnas), y=list(filas), text=texto, texttemplate="%{text}" if texto else None,
                               textfont=dict(family=MONO, size=12, color=PALETA["texto"]),
                               colorscale=[list(p) for p in escala] if escala else None, showscale=False,
                               hovertemplate=f"{titulo_filas} %{{y}} · {titulo_columnas} %{{x}}: %{{z}}<extra></extra>"))
    n = min(len(filas), len(columnas))
    for i in range(n):
        fig.add_shape(type="rect", x0=i - 0.5, x1=i + 0.5, y0=i - 0.5, y1=i + 0.5,
                      line=dict(color=PALETA["acento"], width=1.5))
    fig.update_yaxes(autorange="reversed", title_text=titulo_filas, showgrid=False, showline=False, ticks="")
    fig.update_xaxes(title_text=titulo_columnas, side="top", showgrid=False, showline=False, ticks="")
    fig.update_layout(margin=dict(l=64, r=16, t=56, b=16))
    return fig
