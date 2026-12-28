"""
Vistas de las 14 pestañas del programa (sección 6 de docs/PROMPT_DJANGO_APP.md). Cada vista es corta: pide a tfg_engine
lo que necesita pasando el modo de la sesión y lo da a la plantilla; ninguna lee archivos por su cuenta.

Las pestañas de «Resultados del estudio» llevan @visible_desde: con los datos reales y antes del 01/02/2027 devuelven
el panel bloqueado sin ejecutarse. Las de sombra parcial (Recomendaciones, Cartera real, Validación y Auditoría)
enseñan su parte de enero y bloquean la de febrero con ui.en_sombra.

Fase 1: las pestañas existen con sus estados «vacío» y «bloqueado»; su contenido llega en las fases 5 (enero) y 6
(febrero), cuando estén los lectores y los datos de prueba (fase 4).
"""

from __future__ import annotations

import random

from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.template.loader import select_template

from tfg_engine.datos.modo import PRUEBA
from tfg_engine.graficos import figuras, tema

from . import ui
from .ui import visible_desde


def _pestana(request, slug: str, contexto: dict | None = None):
    pestana = ui.POR_SLUG[slug]
    plantilla = select_template([f"myapp/pestanas/{slug}.html", "myapp/pestanas/pestana.html"])
    datos = {"pestana": pestana, "parte_bloqueada": pestana.sombra == ui.PARCIAL and ui.en_sombra(request)}
    datos.update(contexto or {})
    return render(request, plantilla.template.name, datos)


# ── Día a día ───────────────────────────────────────────────────────────────────────────────────────────────────
def inicio(request):
    return _pestana(request, "inicio")


def recomendaciones(request):
    return _pestana(request, "recomendaciones")


def diario(request):
    return _pestana(request, "diario")


def cartera_real(request):
    return _pestana(request, "cartera-real")


def operacion(request):
    return _pestana(request, "operacion")


# ── Resultados del estudio (en sombra con los datos reales hasta el 01/02/2027) ─────────────────────────────────
@visible_desde("rendimiento")
def rendimiento(request):
    return _pestana(request, "rendimiento")


@visible_desde("aciertos")
def aciertos(request):
    return _pestana(request, "aciertos")


@visible_desde("hipotesis")
def hipotesis(request):
    return _pestana(request, "hipotesis")


@visible_desde("fuentes")
def fuentes(request):
    return _pestana(request, "fuentes")


@visible_desde("riesgo")
def riesgo(request):
    return _pestana(request, "riesgo")


@visible_desde("limites")
def limites(request):
    return _pestana(request, "limites")


@visible_desde("modelos")
def modelos(request):
    return _pestana(request, "modelos")


# ── Gobierno ────────────────────────────────────────────────────────────────────────────────────────────────────
def validacion(request):
    return _pestana(request, "validacion")


def auditoria(request):
    return _pestana(request, "auditoria")


VISTAS = {
    "inicio": inicio, "recomendaciones": recomendaciones, "diario": diario, "cartera-real": cartera_real,
    "operacion": operacion, "rendimiento": rendimiento, "aciertos": aciertos, "hipotesis": hipotesis,
    "fuentes": fuentes, "riesgo": riesgo, "limites": limites, "modelos": modelos, "validacion": validacion,
    "auditoria": auditoria,
}


def pestana(request, slug: str):
    vista = VISTAS.get(slug)
    if vista is None or slug == "inicio":
        raise Http404("Esa pestaña no existe")
    return vista(request)


# ── Galería de componentes (solo con --dev y en el modo de prueba) ──────────────────────────────────────────────
def componentes(request):
    """Los componentes de la sección 7 con datos de muestra aleatorios y neutros, marcados «DATOS DE PRUEBA»:
    para revisar el aspecto antes de tener los datos de prueba de la fase 4. No es una pestaña del programa."""
    if not settings.DEV or ui.modo_de(request) != PRUEBA:
        raise Http404("Solo con --dev y en el modo de prueba")
    azar = random.Random(20270101)
    fechas = [f"2027-01-{d:02d}" for d in (4, 5, 6, 7, 8, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22)]
    series = {}
    for nombre in ("Cartera A", "Cartera B", "Cartera C"):
        nivel, valores = 0.0, []
        for _ in fechas:
            nivel += azar.gauss(0, 0.8)
            valores.append(round(nivel, 2))
        series[nombre] = valores
    clases = ["SS", "S", "H", "B", "SB"]
    recuentos = [[azar.randint(0, 9) for _ in clases] for _ in clases]
    texto = [[str(v) for v in fila] for fila in recuentos]
    barras = {"Fuente A": [round(azar.uniform(0.1, 0.4), 2) for _ in clases],
              "Fuente B": [round(azar.uniform(0.1, 0.4), 2) for _ in clases]}
    graficos = {
        "lineas": tema.figura_json(figuras.lineas(fechas, series, sufijo=" %"), prueba=True, serie_temporal=True),
        "barras": tema.figura_json(figuras.barras(clases, barras), prueba=True),
        "matriz": tema.figura_json(figuras.matriz(recuentos, clases, clases, texto=texto, escala=tema.AZULES),
                                   prueba=True),
    }
    filas = [{"valor": v, "rating": azar.choice(tema.ORDEN_RATINGS), "entrada": azar.uniform(10, 300),
              "peso": azar.uniform(0, 0.2)} for v in ui.VALORES]
    return render(request, "myapp/galeria.html", {
        "graficos": graficos, "filas": filas, "ratings": [(r, tema.RATINGS[r]) for r in tema.ORDEN_RATINGS],
        "estados_anillo": [("enviando", "enviando"), ("esperando", "esperando"), ("comprobando", "comprobando"),
                           ("bien", "bien"), ("codigo", "código"), ("error", "error")],
    })
