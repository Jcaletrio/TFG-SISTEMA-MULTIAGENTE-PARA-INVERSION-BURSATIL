"""
Textos sintéticos de los informes de los agentes para el estudio de prueba (fase 4 de docs/PROMPT_DJANGO_APP.md).

Inventados y con la misma forma que los de TradingAgents desde el 31/12/2026 (TRADINGAGENTS_OUTPUT_LANGUAGE «Spanish
(Spain)»): el texto en español y las líneas que lee el programa con su etiqueta y su valor en inglés, como fija
tradingagents/agents/context.py (los campos «**Rating**:», «**Price Target**:», «**Overall Sentiment:**»… que leen
tfg.comun.registro y registro_tesis). No resumen ningún informe real: salen de plantillas y de una semilla fija. Cada
informe empieza por la marca «DATOS DE PRUEBA» para que nunca se confunda con uno de verdad, también si alguien copia
un trozo a la memoria.
"""

from __future__ import annotations

import numpy as np

from .modo import MARCA_PRUEBA

MARCA = f"> {MARCA_PRUEBA}: informe sintético generado para la demostración; no describe a la empresa real.\n\n"

TENDENCIAS = ["una tendencia alcista ordenada", "un rango lateral", "una tendencia bajista gradual",
              "una consolidación volátil", "una recuperación desde el mínimo reciente",
              "un retroceso tras una fuerte subida"]
RIESGOS = ["un rango diario más amplio de lo habitual", "poco volumen en los días de subida",
           "la ruptura de la media de 50 sesiones", "una correlación creciente con el índice",
           "la próxima presentación de resultados", "una posición corta muy concentrada"]
TEMAS = ["la demanda del producto", "las perspectivas de margen", "la inversión en capital", "la presión competitiva",
         "las noticias regulatorias", "las previsiones de la dirección", "los anuncios de alianzas",
         "la rotación sectorial"]
PILARES = ["La demanda del producto principal parece estable en los datos sintéticos",
           "El balance deja margen para la siguiente fase de inversión",
           "La valoración está cerca de la mitad de su propio rango",
           "La evolución del precio ha ido en línea con el sector",
           "Las noticias recientes han sido mixtas, no de un solo signo",
           "Los costes operativos crecen más despacio que los ingresos"]
CONDICIONES = ["Cierre por debajo del stop durante dos sesiones", "Recorte de las previsiones en la próxima actualización",
               "Pérdida del contrato con el cliente principal", "El índice del sector cae más de un 10 %",
               "El volumen se seca mientras el precio rompe el rango"]
CATALIZADORES = ["Próximos resultados trimestrales", "Presentación de un producto", "Congreso del sector",
                 "Fecha de rebalanceo del índice", "Dato macroeconómico que mueve el sector"]
BANDAS = ["Bullish", "Mildly Bullish", "Neutral", "Mixed", "Mildly Bearish", "Bearish"]
PUNTUACION_BANDA = {"Bullish": (6.5, 8.5), "Mildly Bullish": (5.5, 6.4), "Neutral": (4.6, 5.4),
                    "Mixed": (4.6, 5.4), "Mildly Bearish": (3.6, 4.4), "Bearish": (1.5, 3.4)}
RATINGS_PM = ["Buy", "Overweight", "Hold", "Underweight", "Sell"]
RECOMENDACION_RM = RATINGS_PM
ACCION_TRADER = {"Buy": "Buy", "Overweight": "Buy", "Hold": "Hold", "Underweight": "Sell", "Sell": "Sell"}
# Lo que se escribe en el texto (las líneas que lee el programa siguen en inglés)
RATING_ES = {"Buy": "Comprar", "Overweight": "Sobreponderar", "Hold": "Mantener", "Underweight": "Infraponderar",
             "Sell": "Vender"}
ACCION_ES = {"Buy": "comprar", "Hold": "mantener", "Sell": "vender"}
BANDA_ES = {"Bullish": "alcista", "Mildly Bullish": "algo alcista", "Neutral": "neutral", "Mixed": "mixto",
            "Mildly Bearish": "algo bajista", "Bearish": "bajista"}


def _num(x: float, dec: int = 2, signo: bool = False) -> str:
    """Un número con coma decimal, como lo escriben los agentes en español."""
    return f"{x:{'+' if signo else ''}.{dec}f}".replace(".", ",")


def _minuscula(texto: str) -> str:
    return texto[:1].lower() + texto[1:]


def _elige(rng: np.random.Generator, lista: list[str], k: int = 1) -> list[str]:
    return [str(x) for x in rng.choice(lista, size=k, replace=False)]


def informe_mercado(rng, nombre: str, precio: float, moneda: str) -> str:
    t, r = _elige(rng, TENDENCIAS)[0], _elige(rng, RIESGOS)[0]
    rsi = rng.uniform(35, 65)
    return (MARCA + f"## Análisis de mercado: {nombre}\n\n"
            f"El último cierre fue de {_num(precio)} {moneda}. En el último mes el precio ha estado en {t}. "
            f"El RSI de 14 sesiones está en {rsi:.0f}, lejos de las zonas habituales de sobrecompra y sobreventa, y "
            f"la línea del MACD está cerca de su señal. El principal riesgo técnico es {r}.\n\n"
            "| Indicador | Lectura | Dirección |\n|---|---|---|\n"
            f"| SMA de 10 sesiones | {_num(precio * rng.uniform(0.97, 1.03))} | {_elige(rng, ['sube', 'plana', 'baja'])[0]} |\n"
            f"| SMA de 50 sesiones | {_num(precio * rng.uniform(0.9, 1.1))} | {_elige(rng, ['sube', 'plana', 'baja'])[0]} |\n"
            f"| RSI (14) | {rsi:.0f} | neutral |\n"
            f"| ATR (14) | {_num(precio * rng.uniform(0.02, 0.06))} | — |\n")


def informe_sentimiento(rng, nombre: str) -> tuple[str, str]:
    banda = _elige(rng, BANDAS)[0]
    lo, hi = PUNTUACION_BANDA[banda]
    conf = _elige(rng, ["low", "medium", "high"])[0]
    texto = (f"**Overall Sentiment:** **{banda}** (Score: {rng.uniform(lo, hi):.1f}/10)\n"
             f"**Confidence:** {conf.capitalize()}\n\n" + MARCA +
             f"Los titulares sobre {nombre} de esta semana se centraron en {_elige(rng, TEMAS)[0]}. Las redes sociales "
             "no estaban disponibles desde el servidor en la nube, así que esta lectura se basa solo en los titulares "
             "de noticias.\n\n"
             "| Señal | Dirección | Fuente | Evidencia |\n|---|---|---|---|\n"
             f"| Tono de los titulares | {BANDA_ES[banda]} | Yahoo Finance | muestra sintética de titulares |\n")
    return texto, banda


def informe_noticias(rng, nombre: str) -> str:
    a, b = _elige(rng, TEMAS, 2)
    return (MARCA + f"## Noticias y macroeconomía: {nombre}\n\n"
            f"Las noticias se centraron en {a} y, en menor medida, en {b}. Los datos de inflación y de tipos de "
            "interés publicados esta semana quedaron cerca de lo esperado, así que el contexto macroeconómico no "
            "cambió el panorama.\n")


def informe_fundamental(rng, nombre: str) -> str:
    return (MARCA + f"## Análisis fundamental: {nombre}\n\n"
            f"Los ingresos crecieron cerca de un {rng.uniform(-5, 30):.0f} % en los últimos cuatro trimestres, con un "
            f"margen bruto próximo al {rng.uniform(30, 70):.0f} %. La caja neta cubre unos "
            f"{_num(rng.uniform(0.5, 4), 1)} años del plan de inversión actual. Los múltiplos de valoración están "
            "dentro de su propio rango histórico.\n")


def debate(rng, nombre: str) -> dict:
    alcista = (f"Argumentos alcistas para {nombre}: {_minuscula(_elige(rng, PILARES)[0])}; además, se puede contar "
               f"a favor con {_elige(rng, TEMAS)[0]}.")
    bajista = (f"Argumentos bajistas para {nombre}: {_elige(rng, RIESGOS)[0]} y {_elige(rng, TEMAS)[0]} podrían "
               "pesar sobre el precio.")
    return {"bull_history": "Bull Analyst: " + alcista, "bear_history": "Bear Analyst: " + bajista,
            "history": f"Bull Analyst: {alcista}\nBear Analyst: {bajista}", "current_response": "Bear Analyst: " + bajista}


def plan_research_manager(rng, recomendacion: str) -> str:
    return "\n".join([f"**Recommendation**: {recomendacion}", "",
                      f"**Rationale**: {MARCA_PRUEBA}. Sopesando los dos lados del debate, la evidencia se inclina "
                      f"{'a favor' if recomendacion in ('Buy', 'Overweight') else 'en contra' if recomendacion in ('Sell', 'Underweight') else 'hacia el equilibrio'}.",
                      "", "**Strategic Actions**: Construir la posición poco a poco y revisarla tras el próximo dato."])


def plan_trader(rng, accion: str, precio: float, sentido: int) -> str:
    entrada = round(precio * rng.uniform(0.99, 1.01), 2)
    stop = round(entrada * (1 - sentido * rng.uniform(0.05, 0.12)) if sentido else entrada * rng.uniform(0.88, 0.95), 2)
    return "\n".join([f"**Action**: {accion}", "",
                      f"**Reasoning**: {MARCA_PRUEBA}. El plan de análisis y los informes de los analistas apoyan "
                      f"{ACCION_ES[accion]} por ahora, con un nivel de salida claro.", "",
                      f"**Entry Price**: {entrada}", "", f"**Stop Loss**: {stop}", "",
                      f"**Position Sizing**: {rng.integers(2, 6)} % de la cartera", "",
                      f"FINAL TRANSACTION PROPOSAL: **{accion.upper()}**"])


def decision_pm(rng, rating: str, nombre: str, precio: float, sentido: int) -> tuple[str, dict]:
    objetivo = round(precio * (1 + (sentido or rng.choice([-1, 1])) * rng.uniform(0.03, 0.2)), 2)
    sesiones = int(rng.choice([5, 10, 15, 20, 40]))
    conviccion = str(rng.choice(["low", "medium", "high"], p=[0.3, 0.5, 0.2]))
    pilares = _elige(rng, PILARES, 3)
    condiciones = _elige(rng, CONDICIONES, 2)
    catalizadores = _elige(rng, CATALIZADORES, 2)
    resumen = (f"{MARCA_PRUEBA}. {RATING_ES[rating]} {nombre}: la evidencia sintética es "
               f"{'mixta' if rating == 'Hold' else 'de un solo signo'}.")
    texto = "\n".join([f"**Rating**: {rating}", "", f"**Executive Summary**: {resumen}", "",
                       f"**Investment Thesis**: {MARCA_PRUEBA}. La tesis se apoya en los pilares de abajo; se "
                       "revisará si se cumple alguna condición de invalidación.", "",
                       f"**Price Target**: {objetivo}", "",
                       f"**Time Horizon**: {sesiones} sesiones", "",
                       f"**Horizon (sessions)**: {sesiones}", "",
                       f"**Conviction**: {conviccion}", "",
                       "**Thesis Pillars**:", *(f"- {p}" for p in pilares), "",
                       "**Invalidation Conditions**:", *(f"- {c}" for c in condiciones), "",
                       "**Catalysts**:", *(f"- {c}" for c in catalizadores)])
    return texto, {"objetivo": objetivo, "sesiones": sesiones, "conviccion": conviccion}


def debate_riesgo(rng, rating: str) -> dict:
    a = (f"Aggressive Analyst: {MARCA_PRUEBA}. Con «{RATING_ES[rating]}» se puede aumentar el tamaño si el stop "
         "aguanta.")
    c = f"Conservative Analyst: {MARCA_PRUEBA}. Mantener la posición pequeña hasta que se calme la volatilidad."
    n = f"Neutral Analyst: {MARCA_PRUEBA}. Un tamaño intermedio equilibra las dos posturas."
    return {"aggressive_history": a, "conservative_history": c, "neutral_history": n, "history": "\n".join([a, c, n])}


def reflexion(rng, rating: str, rent: float) -> str:
    acierto = (rent > 0) == (rating in ("Buy", "Overweight"))
    return (f"{MARCA_PRUEBA}. La recomendación «{RATING_ES[rating]}» {'acertó' if acierto else 'no acertó'} con el "
            f"movimiento de {_num(rent * 100, 1, signo=True)} % de las sesiones siguientes; la lección es dar más peso "
            "al nivel del stop que al objetivo.")
