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


@register.filter
def markdown(texto):
    """Markdown mínimo y escapado (ui.markdown_seguro)."""
    return ui.markdown_seguro(texto)


@register.filter
def informe(texto):
    """Un informe en español de la VM (LoD2, LoD3, Middle Office) como markdown escapado y con la coma decimal."""
    return ui.markdown_seguro(texto, coma_decimal=True)


@register.filter
def dia_mes(fecha):
    """«2027-01-04» → «04/01»."""
    f = str(fecha or "")
    return f"{f[8:10]}/{f[5:7]}" if len(f) >= 10 else f


@register.filter
def fecha_es(fecha):
    """«2027-01-04» → «04/01/2027»."""
    f = str(fecha or "")
    return f"{f[8:10]}/{f[5:7]}/{f[:4]}" if len(f) >= 10 else f


@register.filter
def get(dic, clave):
    try:
        return dic.get(clave)
    except AttributeError:
        return None


# Nombres de columna de los CSV del sistema → cabecera legible (el CSV descargado conserva el nombre original)
_ETIQUETAS_COLUMNA = {"decision": "Decisión", "rating_pm": "Rating del PM", "accion": "Acción", "senal": "Señal",
                      "isin": "ISIN", "pm": "PM"}


@register.filter
def etiqueta_columna(nombre):
    """El título de una columna: el del diccionario o, si viene como identificador (minúsculas y guiones bajos), con
    espacios y la primera en mayúscula. Un título ya escrito («Solo acierta el PM», «n», «p») se deja tal cual."""
    nombre = str(nombre)
    if nombre in _ETIQUETAS_COLUMNA:
        return _ETIQUETAS_COLUMNA[nombre]
    if "_" not in nombre and (nombre != nombre.lower() or " " in nombre or len(nombre) <= 2):
        return nombre
    return nombre.replace("_", " ").capitalize()


@register.filter
def decimal_es(texto):
    """«0.167 $» → «0,167 $»: la coma decimal en los valores que llegan como texto de los archivos de la VM."""
    import re

    return re.sub(r"(?<![\d.])(\d+)\.(\d+)(?![\d.])", r"\1,\2", str(texto)) if texto is not None else ""
