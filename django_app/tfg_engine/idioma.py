"""Lo que se ve en la aplicación, en español de España.

Los archivos de la VM guardan sus palabras en inglés: las escalas de ratings (Buy… Sell), las de Investing (Strong Buy…
Strong Sell), los nombres de los agentes, la convicción (low, medium, high) y algunos términos técnicos. Esos archivos
no se tocan (los leen los agentes y los scripts sellados); aquí solo se traduce lo que se enseña.

- nombre_es: una etiqueta corta (una celda, una cabecera, una opción de un selector, el nombre de una serie). Solo
  cambia lo que reconoce entero; lo demás lo devuelve tal cual.
- texto_es: un texto en español de la VM (un informe de la LoD2 o la LoD3, una celda con una frase) con palabras
  sueltas en inglés. No se usa con el texto de los agentes: eso lo escriben ellos (en español desde el 31/12/2026).
"""
from __future__ import annotations

import re

RATING_ES = {"Buy": "Comprar", "Overweight": "Sobreponderar", "Hold": "Mantener", "Underweight": "Infraponderar",
             "Sell": "Vender"}
SENAL_ES = {"Strong Buy": "Compra fuerte", "Buy": "Compra", "Neutral": "Neutral", "Sell": "Venta",
            "Strong Sell": "Venta fuerte"}
CONVICCION_ES = {"low": "baja", "medium": "media", "high": "alta"}
# Abreviaturas de las cinco clases (tfg.comun.etiquetado: SS … SB) en los ejes de las matrices; N es el neutral de
# Investing. Los archivos de la VM siguen con las suyas: esto solo cambia lo que se enseña.
CLASE_CORTA_ES = {"SS": "VF", "S": "V", "H": "M", "N": "N", "B": "C", "SB": "CF"}
ESFUERZO_ES = {"low": "bajo", "medium": "medio", "high": "alto"}

# Los papeles de los agentes de TradingAgents (los mismos nombres que la ficha de recomendaciones)
AGENTES_ES = {
    "Portfolio Manager": "gestor de cartera (PM)",
    "Research Manager": "director de análisis",
    "Market Analyst": "analista de mercado",
    "Social Media Analyst": "analista de sentimiento",
    "Sentiment Analyst": "analista de sentimiento",
    "News Analyst": "analista de noticias",
    "Fundamentals Analyst": "analista fundamental",
    "Bull Researcher": "investigador alcista",
    "Bear Researcher": "investigador bajista",
    "Bull Analyst": "investigador alcista",
    "Bear Analyst": "investigador bajista",
    "Aggressive Analyst": "analista de riesgo agresivo",
    "Conservative Analyst": "analista de riesgo conservador",
    "Neutral Analyst": "analista de riesgo neutral",
    "Risky Analyst": "analista de riesgo agresivo",
    "Safe Analyst": "analista de riesgo conservador",
}

# Etiquetas cortas que se cambian enteras
EXACTO = {
    **RATING_ES,
    "Strong Buy": "Compra fuerte", "Strong Sell": "Venta fuerte",
    **CONVICCION_ES,
    "True": "sí", "False": "no", "true": "sí", "false": "no", "nan": "—", "NaN": "—", "None": "—",
    "Portfolio Manager": "PM", "Agentes (Portfolio Manager)": "Agentes (PM)",
    "Research Manager": "Director de análisis",
    "Direction": "Dirección", "Evidence": "Evidencia", "Indicator": "Indicador", "Reading": "Lectura",
    "Signal": "Señal", "Source": "Fuente", "Value": "Valor", "Date": "Fecha", "Status": "Estado",
    "Tracking error": "Error de seguimiento", "Information ratio": "Ratio de información",
    "Recall": "Exhaustividad (recall)", "recall": "exhaustividad (recall)",
    "status": "Estado", "ticker": "Valor", "rating": "Rating",
}

# Identificadores de columna (minúsculas y guiones bajos) → palabra con su tilde
PALABRAS_COLUMNA = {
    "decision": "decisión", "conviccion": "convicción", "sesion": "sesión", "sesiones": "sesiones",
    "accion": "acción", "senal": "señal", "operacion": "operación", "posicion": "posición",
    "precision": "precisión", "comision": "comisión", "ejecucion": "ejecución", "cotizacion": "cotización",
    "numero": "número", "dia": "día", "dias": "días", "ultimo": "último", "ultima": "última",
    "valoracion": "valoración", "version": "versión", "exposicion": "exposición", "maxima": "máxima",
    "maximo": "máximo", "minima": "mínima", "minimo": "mínimo", "replica": "réplica", "periodo": "periodo",
    "rentabilidad": "rentabilidad", "simbolo": "símbolo", "categoria": "categoría", "metrica": "métrica",
    "metodo": "método", "codigo": "código", "proposito": "propósito", "situacion": "situación",
    "comprobacion": "comprobación", "conciliacion": "conciliación", "direccion": "dirección",
    "prediccion": "predicción", "volatilidad": "volatilidad", "anio": "año", "ano": "año",
    "status": "estado", "ticker": "valor", "recall": "exhaustividad (recall)",
}
# Columnas con un título propio (antes de la regla general)
COLUMNAS = {
    "fecha_decision": "Fecha de la decisión", "clase_decision": "Clase de la decisión",
    "decision": "Decisión", "rating_pm": "Rating del PM", "accion": "Acción", "senal": "Señal", "isin": "ISIN",
    "pm": "PM", "real_SB": "Real SB", "real_B": "Real B", "real_H": "Real H", "real_S": "Real S", "real_SS": "Real SS",
    "analistas_medios": "Analistas (medias)", "indicadores_dia_anterior": "Indicadores del día anterior",
    "medias_dia_anterior": "Medias del día anterior", "replica_dia_anterior": "Réplica del día anterior",
}

_RATINGS = "Strong Buy|Strong Sell|Overweight|Underweight|Hold|Buy|Sell"
_PATRONES = (
    # «Overweight (64)», «high (20)»: las categorías con su recuento
    (re.compile(rf"^({_RATINGS}|low|medium|high)(\s*\(\d+\))$"), lambda m: f"{EXACTO[m.group(1)]}{m.group(2)}"),
    # «Siempre Hold · 1/N», «Frente a Hold»: nombres de estrategias y comparaciones con un rating
    (re.compile(rf"\b(Siempre|Frente a|frente a|siempre)\s+({_RATINGS})\b"),
     lambda m: f"{m.group(1)} {EXACTO[m.group(2)]}"),
    # «Réplica Strong Buy»: las columnas de la réplica de Investing (su escala de señales)
    (re.compile(r"\b(Réplica|Investing)\s+(Strong Buy|Strong Sell|Buy|Sell|Neutral)\b"),
     lambda m: f"{m.group(1)} {SENAL_ES[m.group(2)].lower()}"),
    # «Agente Market Analyst (de M01)»: el inventario de modelos de la LoD2
    (re.compile(r"\bAgente\s+(" + "|".join(map(re.escape, AGENTES_ES)) + r")\b"),
     lambda m: f"Agente {AGENTES_ES[m.group(1)]}"),
)
_FRASES = (
    (re.compile(r"\brating del Portfolio Manager\b"), "rating del PM"),
    (re.compile(r"\bdel Portfolio Manager\b"), "del PM"),
    (re.compile(r"\bel Portfolio Manager\b"), "el PM"),
    (re.compile(r"\bPortfolio Manager\b"), "PM"),
    (re.compile(r"\b(esfuerzo(?: fijado)?(?: en)?)\s+(low|medium|high)\b"),
     lambda m: f"{m.group(1)} {ESFUERZO_ES[m.group(2)]}"),
    (re.compile(r"\blog loss\b"), "pérdida logarítmica (log loss)"),
    (re.compile(r"\bTracking error\b"), "Error de seguimiento"),
    (re.compile(r"\btracking error\b"), "error de seguimiento"),
    (re.compile(r"\bInformation ratio\b"), "Ratio de información"),
    (re.compile(r"\binformation ratio\b"), "ratio de información"),
    (re.compile(r"(?<![\w(])[Rr]ecall\b(?! \))"), lambda m: "exhaustividad (recall)" if m.group(0)[0] == "r"
     else "Exhaustividad (recall)"),
    (re.compile(r":\s*True\b"), ": sí"), (re.compile(r":\s*False\b"), ": no"),
    (re.compile(r"(?<=\| )nan(?= \|)"), "—"),
    # las celdas de convicción de una tabla markdown («| high | 20 | 90,0 % |»)
    (re.compile(r"(?<=\| )(low|medium|high)(?= \|)"), lambda m: CONVICCION_ES[m.group(1)]),
)


def nombre_es(texto):
    """Una etiqueta corta en español: la escala de ratings y de Investing, la convicción, los nombres de las
    estrategias («Siempre Hold» → «Siempre Mantener»), los agentes y los términos que la VM deja en inglés."""
    if not isinstance(texto, str):
        return texto
    limpio = texto.strip()
    if limpio in EXACTO:
        return EXACTO[limpio]
    salida = texto
    for patron, cambio in _PATRONES:
        salida = patron.sub(cambio, salida)
    for patron, cambio in _FRASES[:4]:
        salida = patron.sub(cambio, salida)
    return salida


def texto_es(texto):
    """Un texto en español de la VM con las palabras en inglés que deja (ratings en las frases, agentes, esfuerzo,
    True/False, nan); no es para el texto de los agentes."""
    if not isinstance(texto, str) or not texto:
        return texto
    if texto.strip() in EXACTO:
        return EXACTO[texto.strip()]
    salida = texto
    for patron, cambio in _PATRONES + _FRASES:
        salida = patron.sub(cambio, salida)
    # Los ratings sueltos en una frase («Overweight y Underweight se descartaban…»)
    salida = re.sub(rf"\b({_RATINGS})\b", lambda m: EXACTO[m.group(1)], salida)
    salida = re.sub(r"\by (?=Infraponderar\b)", "e ", salida)           # «y» delante de /i/ es «e»
    for ingles, espanol in AGENTES_ES.items():
        salida = re.sub(rf"\b{re.escape(ingles)}\b", espanol, salida)
    return salida


def columna_es(nombre) -> str:
    """El título de una columna de un CSV del sistema: el de COLUMNAS o, si es un identificador, con espacios, las
    tildes y la primera en mayúscula. Un título ya escrito se traduce con nombre_es."""
    nombre = str(nombre)
    if nombre in COLUMNAS:
        return COLUMNAS[nombre]
    if "_" not in nombre and (nombre != nombre.lower() or " " in nombre or len(nombre) <= 2):
        return nombre_es(nombre)
    if nombre in EXACTO:
        return EXACTO[nombre][:1].upper() + EXACTO[nombre][1:]
    palabras = [PALABRAS_COLUMNA.get(p, p) for p in nombre.split("_")]
    texto = " ".join(palabras)
    return texto[:1].upper() + texto[1:]


# Las claves de una figura de Plotly que se leen en la pantalla
_CLAVES_TEXTO = {"name", "text", "hovertext", "hovertemplate", "ticktext", "texttemplate"}
_CLAVES_CATEGORIAS = {"x", "y", "labels"}


def figura_es(obj):
    """Recorre el dict de una figura de Plotly y pasa al español sus textos (series, ejes, leyendas, anotaciones,
    categorías); los datos numéricos y los customdata (los usa el JavaScript) no se tocan."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in _CLAVES_TEXTO:
                out[k] = [texto_es(x) if isinstance(x, str) else x for x in v] if isinstance(v, list) else texto_es(v)
            elif k in _CLAVES_CATEGORIAS and isinstance(v, list):
                out[k] = [nombre_es(x) if isinstance(x, str) else (figura_es(x) if isinstance(x, list) else x)
                          for x in v]
            elif k == "title" and isinstance(v, str):
                out[k] = texto_es(v)
            elif isinstance(v, (dict, list)):
                out[k] = figura_es(v)
            else:
                out[k] = v
        return out
    if isinstance(obj, list):
        return [figura_es(x) if isinstance(x, (dict, list)) else x for x in obj]
    return obj
