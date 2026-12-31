"""
Paleta del terminal y plantilla de Plotly (sección 7 de docs/PROMPT_DJANGO_APP.md). Los mismos colores están en
inst/django/myapp/static/myapp/css/tema.css como variables CSS: si cambias uno aquí, cámbialo allí y vuelve a pasar
el validador de paletas antes de darlo por bueno.

Las figuras se construyen en Python y se envían a la plantilla como JSON (figura_json): fondo del color de las tarjetas, rejilla
fina, líneas de 2 px, marcadores de 8 px, barras con las esquinas de fuera redondeadas, separadores españoles (coma
decimal y punto de miles) y, en el modo de prueba, la marca «DATOS DE PRUEBA» dentro del gráfico, para que viaje con
cualquier PNG o SVG que se descargue.
"""

from __future__ import annotations

import json

import plotly.graph_objects as go

PALETA = {
    "fondo": "#0B0F17",
    "superficie": "#111827",
    "superficie_2": "#172033",
    "borde": "#243047",
    "rejilla": "#1E2838",
    "texto": "#E6EAF2",
    "texto_2": "#8B95A7",
    "acento": "#D4A83A",
    "interactivo": "#338CED",
    "ejes": "#3A465C",
}

# Escala de ratings del PM (divergente con gris en el centro): clase de Trading-R1, color, símbolo y palabra en español
RATINGS = {
    "Buy":         {"clase": "SB", "color": "#2370CD", "simbolo": "▲▲", "es": "Comprar"},
    "Overweight":  {"clase": "B",  "color": "#6AABF1", "simbolo": "▲",  "es": "Sobreponderar"},
    "Hold":        {"clase": "H",  "color": "#6B7486", "simbolo": "●",  "es": "Mantener"},
    "Underweight": {"clase": "S",  "color": "#F0A070", "simbolo": "▼",  "es": "Infraponderar"},
    "Sell":        {"clase": "SS", "color": "#E0523F", "simbolo": "▼▼", "es": "Vender"},
}
ORDEN_RATINGS = ("Buy", "Overweight", "Hold", "Underweight", "Sell")
CLASICOS = {"Buy": "#0AAC23", "Overweight": "#0AAC23", "Underweight": "#DC3C3D", "Sell": "#DC3C3D"}

# Series en este orden fijo (cada fuente, siempre el mismo color en todas las pestañas)
SERIES = ("#338CED", "#E76624", "#00A888", "#D28E05", "#E24D8B", "#0AAC23", "#9887EF", "#EB6263")
ESTADOS = {"bien": "#0AAC23", "aviso": "#FBB315", "grave": "#F18A59", "critico": "#DC3C3D"}
AZULES = ((0.0, "#172033"), (1.0, "#84B9F3"))                                   # magnitud (matrices de confusión)
CORRELACION = ((0.0, "#E0523F"), (0.5, "#3A465C"), (1.0, "#2370CD"))            # rojo, gris en el cero, azul
AMBAR_PRUEBA = "#FBB315"

FUENTE = "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif"
MONO = "'JetBrains Mono', ui-monospace, Consolas, monospace"


def _ejes() -> dict:
    return dict(gridcolor=PALETA["rejilla"], linecolor=PALETA["ejes"], zerolinecolor=PALETA["ejes"],
                tickcolor=PALETA["ejes"], showline=True, ticks="outside", ticklen=4,
                tickfont=dict(family=MONO, size=11, color=PALETA["texto_2"]),
                title=dict(font=dict(family=FUENTE, size=12, color=PALETA["texto_2"])))


PLANTILLA = go.layout.Template(
    layout=dict(
        # El fondo es el de las tarjetas, no transparente: Plotly pinta bajo la cruz del cursor una línea del color
        # del fondo, que con un fondo transparente le sale blanca.
        paper_bgcolor=PALETA["superficie"], plot_bgcolor=PALETA["superficie"],
        font=dict(family=FUENTE, size=12, color=PALETA["texto"]),
        colorway=list(SERIES), separators=",.",
        margin=dict(l=56, r=16, t=28, b=40),
        xaxis=_ejes(), yaxis=_ejes(),
        hoverlabel=dict(bgcolor=PALETA["superficie_2"], bordercolor=PALETA["borde"],
                        font=dict(family=MONO, size=12, color=PALETA["texto"])),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=12, color=PALETA["texto_2"]), orientation="h",
                    yanchor="bottom", y=1.02, xanchor="left", x=0),
        bargap=0.25, bargroupgap=0.06, barcornerradius=4,
        coloraxis=dict(colorbar=dict(outlinewidth=0, tickfont=dict(family=MONO, size=11, color=PALETA["texto_2"]))),
    ),
    data=dict(
        scatter=[go.Scatter(line=dict(width=2), marker=dict(size=8))],
        bar=[go.Bar(marker=dict(line=dict(width=0)))],
        heatmap=[go.Heatmap(colorscale=[list(p) for p in AZULES], xgap=2, ygap=2)],
    ),
)


def aplicar(fig: go.Figure, serie_temporal: bool = False) -> go.Figure:
    """La plantilla del terminal; con serie_temporal, la ventana flotante en cruz sobre el eje de fechas."""
    fig.update_layout(template=PLANTILLA)
    if serie_temporal:
        fig.update_layout(hovermode="x unified")
        fig.update_xaxes(showspikes=True, spikemode="across", spikethickness=1, spikedash="solid",
                         spikecolor=PALETA["texto_2"], tickformat="%d/%m")
        fig.update_yaxes(showspikes=True, spikethickness=1, spikedash="dot", spikecolor=PALETA["texto_2"])
    return fig


def marcar_prueba(fig: go.Figure) -> go.Figure:
    """La marca «DATOS DE PRUEBA», en pequeño y dentro del gráfico: viaja con cualquier PNG o SVG descargado.

    Va como título de Plotly referido al lienzo entero, en la esquina inferior izquierda: ahí no la tapan la
    leyenda (arriba), la barra de herramientas (arriba a la derecha) ni las etiquetas de los ejes. Los títulos de
    las figuras van en la tarjeta (HTML), así que el título de Plotly queda libre para la marca.
    """
    eje_abajo = any(getattr(eje, "side", None) != "top" for eje in fig.select_xaxes())
    abajo = fig.layout.margin.b if fig.layout.margin.b is not None else 40
    fig.update_layout(
        title=dict(text="DATOS DE PRUEBA", xref="container", yref="container", x=0, y=0, xanchor="left",
                   yanchor="bottom", pad=dict(l=8, b=4), automargin=False,
                   font=dict(family=FUENTE, size=10, color=AMBAR_PRUEBA)),
        margin=dict(b=max(abajo, 40 if eje_abajo else 24)))
    return fig


def figura_json(fig: go.Figure, prueba: bool, serie_temporal: bool = False) -> dict:
    """La figura lista para json_script en la plantilla (dict de Plotly), con la plantilla y, si toca, la marca."""
    aplicar(fig, serie_temporal=serie_temporal)
    if prueba:
        marcar_prueba(fig)
    from tfg_engine.idioma import figura_es

    return figura_es(json.loads(fig.to_json()))
