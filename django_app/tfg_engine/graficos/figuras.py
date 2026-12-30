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


# ── Figuras de las pestañas de enero (fase 5) ───────────────────────────────────────────────────────────────────
def _dia(fecha: str) -> str:
    """«2027-01-04» → «04/01» (las fechas van como categorías: sin huecos de fin de semana)."""
    return f"{fecha[8:10]}/{fecha[5:7]}" if len(fecha) == 10 else fecha


def mapa_ratings(fechas: Sequence[str], valores: Sequence[str], nombres: dict[str, str],
                 ratings: dict[str, dict[str, str]]) -> go.Figure:
    """Rating del PM de cada valor (filas) en cada noche (columnas): el color de la escala del PM (divergente, gris en
    Hold) y el símbolo dentro de la celda, para que no dependa solo del color. Huecos donde no hubo decisión."""
    from .tema import ORDEN_RATINGS, RATINGS

    n = len(ORDEN_RATINGS)
    # escala discreta sobre z = 0 … n−1: cada rating ocupa su franja, sin degradados entre uno y otro
    escala = []
    for i, r in enumerate(ORDEN_RATINGS):
        a, b = max(i - 0.5, 0) / (n - 1), min(i + 0.5, n - 1) / (n - 1)
        escala += [[a, RATINGS[r]["color"]], [b, RATINGS[r]["color"]]]
    z, texto, ayuda = [], [], []
    for v in valores:
        fila_z, fila_t, fila_a = [], [], []
        for f in fechas:
            r = (ratings.get(f) or {}).get(v)
            fila_z.append(ORDEN_RATINGS.index(r) if r in RATINGS else None)
            fila_t.append(RATINGS[r]["simbolo"] if r in RATINGS else "")
            fila_a.append(f"{r} ({RATINGS[r]['es']})" if r in RATINGS else "sin decisión")
        z.append(fila_z)
        texto.append(fila_t)
        ayuda.append(fila_a)
    x = [_dia(f) for f in fechas]
    fig = go.Figure(go.Heatmap(
        z=z, x=x, y=[nombres.get(v, v) for v in valores], text=texto, customdata=ayuda, texttemplate="%{text}",
        textfont=dict(family=MONO, size=10, color=PALETA["fondo"]), colorscale=escala, zmin=0, zmax=n - 1,
        showscale=False, xgap=2, ygap=2, hovertemplate="%{y} · %{x}<br>%{customdata}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False, showline=False, ticks="")
    fig.update_xaxes(showgrid=False, showline=False, ticks="", type="category", side="top", tickangle=0,
                     nticks=min(len(x), 22))
    fig.update_layout(margin=dict(l=150, r=16, t=40, b=16), height=max(260, 34 * len(valores) + 70))
    return fig


def escalones(fechas: Sequence[str], ratings: Sequence[str | None], nombre: str) -> go.Figure:
    """Historial del rating de un valor como escalera (de Sell, abajo, a Buy, arriba), con el símbolo en cada noche."""
    from .tema import ORDEN_RATINGS, RATINGS

    nivel = {r: len(ORDEN_RATINGS) - 1 - i for i, r in enumerate(ORDEN_RATINGS)}       # Sell 0 … Buy 4
    x = [_dia(f) for f in fechas]
    y = [nivel.get(r) if r in RATINGS else None for r in ratings]
    colores = [RATINGS[r]["color"] if r in RATINGS else PALETA["texto_2"] for r in ratings]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=y, mode="lines", line=dict(color=PALETA["texto_2"], width=2, shape="hv"),
                             hoverinfo="skip", showlegend=False, connectgaps=False))
    fig.add_trace(go.Scatter(x=x, y=y, mode="markers", showlegend=False, name=nombre,
                             marker=dict(size=10, color=colores, line=dict(color=PALETA["superficie"], width=2)),
                             customdata=[f"{r} ({RATINGS[r]['es']})" if r in RATINGS else "sin decisión"
                                         for r in ratings],
                             hovertemplate="%{x} · %{customdata}<extra></extra>"))
    fig.update_yaxes(range=[-0.5, len(ORDEN_RATINGS) - 0.5], tickvals=list(range(len(ORDEN_RATINGS))),
                     ticktext=[f"{RATINGS[r]['simbolo']} {r}" for r in reversed(ORDEN_RATINGS)], showgrid=True)
    fig.update_xaxes(type="category", nticks=min(len(x), 16), tickangle=0)
    fig.update_layout(margin=dict(l=110, r=16, t=16, b=40), height=260)
    return fig


def barras_con_tope(x: Sequence[str], y: Sequence[float], tope: float | None, nombre: str, color: int = 0,
                    sufijo: str = " $", formato_y: str = ",.2f") -> go.Figure:
    """Barras diarias de un gasto con la línea del tope (discontinua, en el color del texto secundario: no es un
    color de estado) y su etiqueta."""
    fig = go.Figure(go.Bar(x=[_dia(d) for d in x], y=list(y), name=nombre, marker=dict(color=color_serie(color)),
                           hovertemplate=f"%{{x}} · %{{y:{formato_y}}}{sufijo}<extra>{nombre}</extra>"))
    if tope:
        fig.add_hline(y=tope, line=dict(color=PALETA["texto_2"], width=1.5, dash="dash"),
                      annotation=dict(text=f"Tope {tope:,.0f}{sufijo}".replace(",", "."), xanchor="right",
                                      font=dict(size=11, color=PALETA["texto_2"])), annotation_position="top right")
        fig.update_yaxes(range=[0, max([tope * 1.15] + [v * 1.1 for v in y if v is not None])])
    fig.update_xaxes(type="category", tickangle=0, nticks=min(len(x), 16))
    fig.update_yaxes(tickformat=formato_y, ticksuffix=sufijo)
    fig.update_layout(showlegend=False, height=280)
    return fig


def acumulado_mes(x: Sequence[str], acumulado: Sequence[float], tope: float | None, fin_de_mes: str | None = None,
                  proyeccion: float | None = None, sufijo: str = " $") -> go.Figure:
    """El gasto acumulado del mes día a día, la línea del tope del mes y la proyección a fin de mes (discontinua,
    del último día con gasto al último del mes)."""
    fechas = list(x)
    fig = go.Figure(go.Scatter(x=fechas, y=list(acumulado), mode="lines+markers", name="Acumulado",
                               line=dict(color=color_serie(0)), marker=dict(size=6),
                               hovertemplate=f"%{{x|%d/%m}} · %{{y:,.2f}}{sufijo}<extra>Acumulado</extra>"))
    if proyeccion is not None and fechas and fin_de_mes and fin_de_mes > fechas[-1]:
        fig.add_trace(go.Scatter(x=[fechas[-1], fin_de_mes], y=[acumulado[-1], proyeccion], mode="lines",
                                 name="Proyección", line=dict(color=color_serie(0), dash="dot"),
                                 hovertemplate=f"%{{x|%d/%m}} · %{{y:,.2f}}{sufijo}<extra>Proyección</extra>"))
        fig.add_annotation(x=fin_de_mes, y=proyeccion, text="proyección", showarrow=False, xanchor="right",
                           yanchor="bottom", font=dict(size=11, color=PALETA["texto_2"]))
    if tope:
        fig.add_hline(y=tope, line=dict(color=PALETA["texto_2"], width=1.5, dash="dash"),
                      annotation=dict(text=f"Tope del mes {tope:,.0f}{sufijo}".replace(",", "."), xanchor="left",
                                      font=dict(size=11, color=PALETA["texto_2"])), annotation_position="top left")
        tope_y = max([tope * 1.12] + [v * 1.1 for v in list(acumulado) + [proyeccion or 0] if v is not None])
        fig.update_yaxes(range=[0, tope_y])
    fig.update_xaxes(tickformat="%d/%m", range=[fechas[0][:8] + "01", fin_de_mes] if fechas and fin_de_mes else None)
    fig.update_yaxes(tickformat=",.0f", ticksuffix=sufijo)
    fig.update_layout(showlegend=False, height=280, hovermode="x unified")
    return fig


def pesos(nombres: Sequence[str], valores: Sequence[float]) -> go.Figure:
    """Pesos de la cartera real en barras horizontales (de mayor a menor), con el porcentaje al final de cada barra."""
    fig = go.Figure(go.Bar(y=list(nombres), x=list(valores), orientation="h", marker=dict(color=color_serie(0)),
                           text=[f"{v * 100:,.1f} %".replace(".", ",") for v in valores], textposition="outside",
                           textfont=dict(family=MONO, size=11, color=PALETA["texto_2"]), cliponaxis=False,
                           hovertemplate="%{y} · %{x:.1%}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False, ticks="")
    fig.update_xaxes(tickformat=".0%", range=[0, max(list(valores) + [0.01]) * 1.18])
    fig.update_layout(showlegend=False, margin=dict(l=150, r=40, t=16, b=40), height=max(200, 30 * len(nombres) + 60))
    return fig
