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


# ── Figuras de las pestañas de febrero (fase 6) ─────────────────────────────────────────────────────────────────
def _texto(v: float | None, formato: str) -> str:
    """Un número con el formato de Plotly (".1%", ".2f", "+.3f") escrito en español (coma decimal)."""
    if v is None:
        return ""
    if formato.endswith("%"):
        return f"{v * 100:{formato[:-1]}f} %".replace(".", ",")
    return f"{v:{formato}}".replace(".", ",")


def curvas(x: Sequence[str], series: dict[str, Sequence[float | None]], colores: dict[str, int],
           discontinuas: set[str] | None = None, formato_y: str = ".1%", alto: int = 340,
           linea_cero: bool = True) -> go.Figure:
    """Curvas de carteras sobre el mismo eje de fechas (rentabilidad acumulada o caídas): cada cartera con el color fijo
    de su fuente (`colores`) y las de mínima varianza discontinuas, para no repetir color. Etiqueta directa al final
    con cuatro series o menos; si no, leyenda arriba."""
    fig = go.Figure()
    directas = len(series) <= 4
    finales = []
    for nombre, y in series.items():
        c = color_serie(colores.get(nombre, 99))
        fig.add_trace(go.Scatter(x=list(x), y=list(y), name=nombre, mode="lines", connectgaps=False,
                                 line=dict(color=c, dash="dash" if nombre in (discontinuas or set()) else "solid"),
                                 hovertemplate=f"%{{y:{formato_y}}}<extra>{nombre}</extra>"))
        ultimo = next((v for v in reversed(list(y)) if v is not None), None)
        if ultimo is not None:
            finales.append((ultimo, nombre))
    if directas and finales:
        # las etiquetas al final de cada curva, separadas para que no se pisen (un 8 % del recorrido como mínimo)
        todos = [v for y in series.values() for v in y if v is not None]
        hueco = 0.08 * ((max(todos) - min(todos)) or 1.0)
        posiciones = []
        for valor, nombre in sorted(finales):
            sitio = valor if not posiciones else max(valor, posiciones[-1][0] + hueco)
            posiciones.append((sitio, nombre))
        for sitio, nombre in posiciones:
            fig.add_annotation(x=list(x)[-1], y=sitio, text=nombre, showarrow=False, xanchor="left", xshift=6,
                               font=dict(size=11, color=PALETA["texto"]))
        # el eje acaba en la última fecha: si no, Plotly lo alarga para que quepan las etiquetas (van en el margen)
        fig.update_xaxes(range=[list(x)[0], list(x)[-1]])
    if linea_cero:
        fig.add_hline(y=0, line=dict(color=PALETA["ejes"], width=1))
    fig.update_layout(showlegend=not directas, height=alto, margin=dict(r=170 if directas else 16))
    fig.update_yaxes(tickformat=formato_y)
    return fig


def efectos(etiquetas: Sequence[str], estimacion: Sequence[float], inferior: Sequence[float | None],
            superior: Sequence[float | None], formato: str = "+.3f", titulo_x: str = "") -> go.Figure:
    """Estimación de cada contraste con su intervalo del 95 % (barras horizontales finas) y la línea del cero. Una
    figura por unidad de medida: nunca dos escalas en el mismo eje."""
    y = list(etiquetas)
    lo = [e - l if l is not None else None for e, l in zip(estimacion, inferior)]
    hi = [s - e if s is not None else None for e, s in zip(estimacion, superior)]
    fig = go.Figure(go.Scatter(
        x=list(estimacion), y=y, mode="markers", marker=dict(size=10, color=color_serie(0),
                                                             line=dict(color=PALETA["superficie"], width=2)),
        error_x=dict(type="data", symmetric=False, array=hi, arrayminus=lo, color=color_serie(0), thickness=2, width=6),
        customdata=[[l, s] for l, s in zip(inferior, superior)],
        hovertemplate=f"%{{y}}: %{{x:{formato}}}<br>IC 95 %: [%{{customdata[0]:{formato}}}, "
                      f"%{{customdata[1]:{formato}}}]<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=PALETA["texto_2"], width=1.5, dash="dash"))
    fig.update_yaxes(autorange="reversed", showgrid=False, ticks="")
    fig.update_xaxes(tickformat=formato.replace("+", ""), title_text=titulo_x, zeroline=False)
    fig.update_layout(showlegend=False, height=max(160, 46 * len(y) + 90), margin=dict(l=110, r=24, t=16, b=48))
    return fig


def mapa_estados(filas: Sequence[str], columnas: Sequence[str], estados: Sequence[Sequence[str | None]],
                 escala: dict[str, tuple[str, str, str]], alto_fila: int = 30, etiquetas_columnas=None) -> go.Figure:
    """Mapa de estados discretos (semáforo, o cumple / con limitaciones / no cumple / sin evidencia…): cada estado con
    su color y su símbolo dentro de la celda, para que no dependa solo del color. `escala`: estado → (color, símbolo,
    texto). Huecos donde no hay dato."""
    orden = list(escala)
    n = max(len(orden), 2)
    colores = []
    for i, e in enumerate(orden):
        a, b = max(i - 0.5, 0) / (n - 1), min(i + 0.5, n - 1) / (n - 1)
        colores += [[a, escala[e][0]], [b, escala[e][0]]]
    if len(orden) == 1:
        colores = [[0, escala[orden[0]][0]], [1, escala[orden[0]][0]]]
    z = [[orden.index(e) if e in escala else None for e in fila] for fila in estados]
    texto = [[escala[e][1] if e in escala else "" for e in fila] for fila in estados]
    ayuda = [[escala[e][2] if e in escala else "sin dato" for e in fila] for fila in estados]
    x = list(etiquetas_columnas or columnas)
    fig = go.Figure(go.Heatmap(
        z=z, x=x, y=list(filas), text=texto, customdata=ayuda, texttemplate="%{text}",
        textfont=dict(family=MONO, size=11, color=PALETA["fondo"]), colorscale=colores, zmin=0, zmax=n - 1,
        showscale=False, xgap=2, ygap=2, hovertemplate="%{y} · %{x}<br>%{customdata}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False, showline=False, ticks="", type="category", automargin=True)
    fig.update_xaxes(showgrid=False, showline=False, ticks="", type="category", side="top", tickangle=0)
    if len(x) > 24:                         # en un eje de categorías nticks no aclara: una etiqueta de cada k columnas
        k = -(-len(x) // 20)
        fig.update_xaxes(tickvals=x[::k], ticktext=x[::k])
    fig.update_layout(margin=dict(l=260, r=16, t=48, b=16), height=max(200, alto_fila * len(filas) + 80))
    return fig


def pyg_frente_var(x: Sequence[str], pyg: Sequence[float | None], var: Sequence[float | None],
                   excepciones: Sequence[bool], nombre_var: str = "VaR 99 %") -> go.Figure:
    """P&L de cada sesión en barras (las sesiones que pasan del VaR, en rojo: es una excepción, un estado) y el VaR
    previsto cambiado de signo como línea: la frontera que no debería cruzarse más que el 1 % de las veces."""
    from .tema import ESTADOS

    colores = [ESTADOS["critico"] if e else color_serie(0) for e in excepciones]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=list(x), y=list(pyg), name="P&L", marker=dict(color=colores),
                         customdata=["excepción" if e else "" for e in excepciones],
                         hovertemplate="%{x|%d/%m} · P&L %{y:.2%} %{customdata}<extra></extra>"))
    fig.add_trace(go.Scatter(x=list(x), y=[-v if v is not None else None for v in var], name=f"−{nombre_var}",
                             mode="lines", line=dict(color=PALETA["texto_2"], width=2, dash="dash", shape="hv"),
                             hovertemplate=f"%{{x|%d/%m}} · −{nombre_var} %{{y:.2%}}<extra></extra>"))
    fig.update_yaxes(tickformat=".1%")
    fig.update_layout(height=300, showlegend=True, bargap=0.35)
    return fig


def barras_h(nombres: Sequence[str], valores: Sequence[float | None], formato: str = ".1%", color: int = 0,
             resaltar: dict[str, str] | None = None, alto_fila: int = 28) -> go.Figure:
    """Barras horizontales de una sola medida (contribuciones al ES, pérdidas de estrés…), con el valor al final de
    cada barra; `resaltar` pinta alguna barra con otro color (por ejemplo, el escenario peor)."""
    cs = [(resaltar or {}).get(n, color_serie(color)) for n in nombres]
    textos = [_texto(v, formato) for v in valores]
    fig = go.Figure(go.Bar(y=list(nombres), x=list(valores), orientation="h", marker=dict(color=cs), text=textos,
                           textposition="outside", cliponaxis=False,
                           textfont=dict(family=MONO, size=11, color=PALETA["texto_2"]),
                           hovertemplate=f"%{{y}} · %{{x:{formato}}}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False, ticks="")
    xs = [v for v in valores if v is not None]
    if xs:                                  # sitio para el número al final de cada barra, también en las negativas
        lo, hi = min(min(xs), 0.0), max(max(xs), 0.0)
        holgura = 0.14 * ((hi - lo) or 1.0)
        fig.update_xaxes(range=[lo - (holgura if lo < 0 else 0), hi + (holgura if hi > 0 else 0)])
    fig.update_xaxes(tickformat=formato)
    negativas = bool(xs) and max(xs) <= 0
    if negativas:                           # todas a la izquierda: los nombres a la derecha, sin chocar con los números
        fig.update_yaxes(side="right")
    fig.update_yaxes(automargin=True)
    fig.update_layout(showlegend=False, margin=dict(l=60 if negativas else 190, r=190 if negativas else 60, t=16, b=40),
                      height=max(180, alto_fila * len(nombres) + 70))
    return fig


def apiladas_h(grupos: Sequence[str], series: dict[str, Sequence[float | None]], colores: dict[str, int] | None = None,
               formato: str = ".0%", paleta: dict[str, str] | None = None) -> go.Figure:
    """Barras horizontales apiladas al 100 % (cómo se reparte cada grupo: aprueba, modifica, rechaza…), con el
    porcentaje dentro de cada tramo cuando cabe y un hueco de 2 px entre tramos."""
    fig = go.Figure()
    for i, (nombre, x) in enumerate(series.items()):
        c = (paleta or {}).get(nombre) or color_serie((colores or {}).get(nombre, i))   # paleta: colores ya fijados
        fig.add_trace(go.Bar(y=list(grupos), x=list(x), name=nombre, orientation="h",
                             marker=dict(color=c, line=dict(color=PALETA["superficie"], width=2)),
                             text=[_texto(v, formato) if v and v >= 0.08 else "" for v in x], textposition="inside",
                             insidetextanchor="middle", textfont=dict(family=MONO, size=11, color=PALETA["fondo"]),
                             hovertemplate=f"%{{y}} · {nombre}: %{{x:{formato}}}<extra></extra>"))
    fig.update_layout(barmode="stack", showlegend=True, legend=dict(traceorder="normal"),
                      height=max(160, 34 * len(grupos) + 90),
                      margin=dict(l=120, r=16, t=40, b=36), bargap=0.3)
    fig.update_yaxes(autorange="reversed", showgrid=False, ticks="", automargin=True)
    fig.update_xaxes(tickformat=formato, range=[0, 1])
    return fig


# ── Figuras de Límites y alertas (fase 6) ───────────────────────────────────────────────────────────────────────
def puntos_h(categorias: Sequence[str], valores: Sequence[float | None], ayudas: Sequence[str],
             referencias: Sequence[tuple[float, str, str]] = (), formato: str = ".1%") -> go.Figure:
    """Un punto por caso en la fila de su categoría (el riesgo de cada propuesta, por valor), con líneas de referencia
    verticales (límite, objetivo) en el color del texto secundario: no son colores de estado."""
    fig = go.Figure(go.Scatter(x=list(valores), y=list(categorias), mode="markers", customdata=list(ayudas),
                               marker=dict(size=9, color=color_serie(0), opacity=0.8,
                                           line=dict(color=PALETA["superficie"], width=1.5)),
                               hovertemplate=f"%{{y}} · %{{customdata}}<br>%{{x:{formato}}}<extra></extra>"))
    for x, texto, trazo in referencias:
        fig.add_vline(x=x, line=dict(color=PALETA["texto_2"], width=1.5, dash=trazo),
                      annotation=dict(text=texto, font=dict(size=11, color=PALETA["texto_2"])),
                      annotation_position="top")
    xs = [v for v in valores if v is not None] + [x for x, _, _ in referencias]
    if xs:
        fig.update_xaxes(range=[0, max(xs) * 1.12])
    fig.update_yaxes(type="category", autorange="reversed", showgrid=False, ticks="", automargin=True)
    fig.update_xaxes(tickformat=formato)
    fig.update_layout(showlegend=False, height=max(220, 30 * len(set(categorias)) + 90),
                      margin=dict(l=190, r=24, t=36, b=40))
    return fig


def linea_con_limite(x: Sequence[str], y: Sequence[float | None], limite: float | None, nombre: str,
                     texto_limite: str, formato: str = ".1%") -> go.Figure:
    """Una medida diaria en línea con marcadores y la línea del límite (discontinua, con su etiqueta); el eje empieza en
    cero y deja sitio al límite aunque no se alcance."""
    fig = go.Figure(go.Scatter(x=[_dia(d) for d in x], y=list(y), mode="lines+markers", name=nombre,
                               line=dict(color=color_serie(0)), marker=dict(size=7),
                               hovertemplate=f"%{{x}} · %{{y:{formato}}}<extra>{nombre}</extra>"))
    if limite is not None:
        fig.add_hline(y=limite, line=dict(color=PALETA["texto_2"], width=1.5, dash="dash"),
                      annotation=dict(text=texto_limite, xanchor="right", font=dict(size=11, color=PALETA["texto_2"])),
                      annotation_position="top right")
    techo = max([limite or 0] + [v for v in y if v is not None]) * 1.15
    fig.update_yaxes(range=[0, techo or 1], tickformat=formato)
    fig.update_xaxes(type="category", tickangle=0, nticks=min(len(x), 16))
    fig.update_layout(showlegend=False, height=280)
    return fig


def con_paradas(fig: go.Figure, tramos: Sequence[tuple[str, str]]) -> go.Figure:
    """Sombrea los tramos (desde, hasta) en que una cartera estuvo detenida por un cortacircuitos (ámbar suave)."""
    from .tema import ESTADOS

    for desde, hasta in tramos:
        fig.add_vrect(x0=desde, x1=hasta, fillcolor=ESTADOS["aviso"], opacity=0.12, line_width=0, layer="below")
    return fig


# ── Figura de Recomendaciones (fase 6) ──────────────────────────────────────────────────────────────────────────
def precio_con_ratings(fechas: Sequence[str], cierres: Sequence[float], decisiones: Sequence[dict],
                       nombre: str, moneda: str = "") -> go.Figure:
    """El cierre de cada sesión como línea (en el color del texto secundario: es el fondo, no una serie) y, en cada
    noche de decisión, un punto con el color y la forma del rating del PM (triángulos hacia arriba para Buy y
    Overweight, círculo para Hold, hacia abajo para Underweight y Sell), sobre el último cierre de esa noche. Al pasar
    el ratón: el rating, la etiqueta que se conoció después y si acertó. Una traza por rating, con su leyenda."""
    from bisect import bisect_right

    from .tema import ORDEN_RATINGS, RATINGS

    por_clase = {v["clase"]: k for k, v in RATINGS.items()}
    forma = {"Buy": "triangle-up", "Overweight": "triangle-up", "Hold": "circle", "Underweight": "triangle-down",
             "Sell": "triangle-down"}
    fx = list(fechas)
    # Una noche de decisión sin sesión en la bolsa del valor (un festivo) lleva el último cierre: la línea pasa por ella
    # en horizontal, así el punto del rating queda sobre la línea
    sin_sesion = sorted({d["fecha"] for d in decisiones if d["fecha"] not in set(fx) and fx and fx[0] <= d["fecha"]})
    linea = sorted([(f, c, "") for f, c in zip(fx, cierres)]
                   + [(f, cierres[bisect_right(fx, f) - 1], " (sin sesión: último cierre)") for f in sin_sesion])
    fig = go.Figure(go.Scatter(x=[f for f, _, _ in linea], y=[c for _, c, _ in linea], mode="lines",
                               name=f"Cierre de {nombre}", customdata=[n for _, _, n in linea],
                               line=dict(color=PALETA["texto_2"], width=2),
                               hovertemplate=f"%{{x|%d/%m/%Y}} · cierre %{{y:,.2f}} {moneda}%{{customdata}}<extra></extra>"))
    for r in ORDEN_RATINGS:
        xs, ys, ayudas = [], [], []
        for d in decisiones:
            if por_clase.get(d["clase"]) != r:
                continue
            i = bisect_right(fx, d["fecha"]) - 1          # el último cierre conocido esa noche
            if i < 0:
                continue
            etiqueta = por_clase.get(d.get("etiqueta"))
            acierto = d.get("acierto")
            xs.append(d["fecha"])
            ys.append(cierres[i])
            ayudas.append(f"PM: {r} ({RATINGS[r]['es']})<br>Etiqueta: "
                          + (f"{etiqueta} ({RATINGS[etiqueta]['es']}), conocida el {_dia(d['conocida_en'])}"
                             if etiqueta else "aún no se conoce")
                          + ("" if acierto is None else ("<br>✓ acierta" if acierto else "<br>✕ no acierta")))
        if xs:
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", name=r, customdata=ayudas,
                                     marker=dict(size=11, color=RATINGS[r]["color"], symbol=forma[r],
                                                 line=dict(color=PALETA["superficie"], width=2)),
                                     hovertemplate="%{x|%d/%m/%Y}<br>%{customdata}<extra></extra>"))
    fig.update_yaxes(tickformat=",.2f", title=None)
    fig.update_layout(height=340, showlegend=True)
    return fig
