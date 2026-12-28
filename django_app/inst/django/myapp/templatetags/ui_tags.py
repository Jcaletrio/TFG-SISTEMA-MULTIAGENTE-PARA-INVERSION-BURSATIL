"""Etiquetas y filtros de plantilla: iconos de línea fina y formato español de los números (myapp.ui)."""

from django import template

from tfg_engine.graficos.tema import RATINGS

from .. import ui

register = template.Library()


@register.simple_tag
def icono(nombre, tam=18, clase=""):
    return ui.icono(nombre, tam, clase)


@register.filter
def num_es(valor, decimales=2):
    return ui.num_es(valor, int(decimales))


@register.filter
def euros(valor, decimales=2):
    return ui.moneda(valor, "€", int(decimales))


@register.filter
def dolares(valor, decimales=2):
    return ui.moneda(valor, "$", int(decimales))


@register.filter
def pct(valor, decimales=1):
    return ui.porcentaje(valor, int(decimales))


@register.filter
def rating(nombre):
    """Color, símbolo y palabra de un rating del PM (Buy… Sell)."""
    return RATINGS.get(nombre, {"clase": "", "color": "#6B7486", "simbolo": "·", "es": nombre})
