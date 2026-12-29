"""
Textos sintéticos de los informes de los agentes para el estudio de prueba (fase 4 de docs/PROMPT_DJANGO_APP.md).

Inventados, en inglés como los de TradingAgents y con su misma forma (la de tradingagents/agents/schemas.py: los
campos «**Rating**:», «**Price Target**:», «**Overall Sentiment:**»… que leen tfg.comun.registro y registro_tesis).
No resumen ningún informe real: salen de plantillas y de una semilla fija. Cada informe empieza por la marca «DATOS DE
PRUEBA» para que nunca se confunda con uno de verdad, también si alguien copia un trozo a la memoria.
"""

from __future__ import annotations

import numpy as np

from .modo import MARCA_PRUEBA

MARCA = f"> {MARCA_PRUEBA}: synthetic report generated for the demo; it does not describe the real company.\n\n"

TENDENCIAS = ["an orderly uptrend", "a sideways range", "a gradual downtrend", "a volatile consolidation",
              "a recovery from the recent low", "a pullback after a strong run"]
RIESGOS = ["a wider-than-usual daily range", "thin volume on up days", "a break of the 50-day average",
           "rising correlation with the index", "an upcoming earnings date", "a crowded short interest"]
TEMAS = ["product demand", "margin outlook", "capital spending", "competitive pressure", "regulatory news",
         "management guidance", "partnership announcements", "sector rotation"]
PILARES = ["Demand for the core product looks steady in the synthetic data",
           "The balance sheet leaves room for the next phase of investment",
           "Valuation sits close to the middle of its own range",
           "Price action has been in line with the sector",
           "Recent news flow has been mixed rather than one-sided",
           "Operating costs are growing more slowly than revenue"]
CONDICIONES = ["Close below the stop level for two sessions", "Guidance cut at the next update",
               "Loss of the main customer contract", "Sector index falls more than 10 %",
               "Volume dries up while the price breaks the range"]
CATALIZADORES = ["Next quarterly results", "Product launch event", "Industry conference",
                 "Index rebalancing date", "Macro data release that moves the sector"]
BANDAS = ["Bullish", "Mildly Bullish", "Neutral", "Mixed", "Mildly Bearish", "Bearish"]
PUNTUACION_BANDA = {"Bullish": (6.5, 8.5), "Mildly Bullish": (5.5, 6.4), "Neutral": (4.6, 5.4),
                    "Mixed": (4.6, 5.4), "Mildly Bearish": (3.6, 4.4), "Bearish": (1.5, 3.4)}
RATINGS_PM = ["Buy", "Overweight", "Hold", "Underweight", "Sell"]
RECOMENDACION_RM = RATINGS_PM
ACCION_TRADER = {"Buy": "Buy", "Overweight": "Buy", "Hold": "Hold", "Underweight": "Sell", "Sell": "Sell"}


def _elige(rng: np.random.Generator, lista: list[str], k: int = 1) -> list[str]:
    return [str(x) for x in rng.choice(lista, size=k, replace=False)]


def informe_mercado(rng, nombre: str, precio: float, moneda: str) -> str:
    t, r = _elige(rng, TENDENCIAS)[0], _elige(rng, RIESGOS)[0]
    rsi = rng.uniform(35, 65)
    return (MARCA + f"## Market analysis: {nombre}\n\n"
            f"The last close was {precio:.2f} {moneda}. Over the past month the price has been in {t}. "
            f"The 14-day RSI stands at {rsi:.0f}, away from the usual overbought and oversold levels, and the MACD "
            f"line is close to its signal line. The main technical risk is {r}.\n\n"
            "| Indicator | Reading | Direction |\n|---|---|---|\n"
            f"| 10-day SMA | {precio * rng.uniform(0.97, 1.03):.2f} | {_elige(rng, ['up', 'flat', 'down'])[0]} |\n"
            f"| 50-day SMA | {precio * rng.uniform(0.9, 1.1):.2f} | {_elige(rng, ['up', 'flat', 'down'])[0]} |\n"
            f"| RSI (14) | {rsi:.0f} | neutral |\n"
            f"| ATR (14) | {precio * rng.uniform(0.02, 0.06):.2f} | — |\n")


def informe_sentimiento(rng, nombre: str) -> tuple[str, str]:
    banda = _elige(rng, BANDAS)[0]
    lo, hi = PUNTUACION_BANDA[banda]
    conf = _elige(rng, ["low", "medium", "high"])[0]
    texto = (f"**Overall Sentiment:** **{banda}** (Score: {rng.uniform(lo, hi):.1f}/10)\n"
             f"**Confidence:** {conf.capitalize()}\n\n" + MARCA +
             f"Headlines about {nombre} this week focused on {_elige(rng, TEMAS)[0]}. Social media sources were "
             "unavailable from the cloud server, so this reading rests on news headlines only.\n\n"
             "| Signal | Direction | Source | Evidence |\n|---|---|---|---|\n"
             f"| Headline tone | {banda.lower()} | Yahoo Finance | synthetic sample of headlines |\n")
    return texto, banda


def informe_noticias(rng, nombre: str) -> str:
    a, b = _elige(rng, TEMAS, 2)
    return (MARCA + f"## News and macro: {nombre}\n\n"
            f"The news flow centred on {a} and, to a lesser extent, on {b}. Inflation and policy-rate data released "
            "this week were close to expectations, so the macro backdrop did not change the picture.\n")


def informe_fundamental(rng, nombre: str) -> str:
    return (MARCA + f"## Fundamentals: {nombre}\n\n"
            f"Revenue growth over the last four quarters was about {rng.uniform(-5, 30):.0f} %, with a gross margin "
            f"near {rng.uniform(30, 70):.0f} %. Net cash covers roughly {rng.uniform(0.5, 4):.1f} years of the current "
            "spending plan. The valuation multiples sit inside their own historical range.\n")


def debate(rng, nombre: str) -> dict:
    alcista = f"Bull case for {nombre}: {_elige(rng, PILARES)[0].lower()}, and {_elige(rng, TEMAS)[0]} could help."
    bajista = f"Bear case for {nombre}: {_elige(rng, RIESGOS)[0]} and {_elige(rng, TEMAS)[0]} could weigh on the price."
    return {"bull_history": "Bull Analyst: " + alcista, "bear_history": "Bear Analyst: " + bajista,
            "history": f"Bull Analyst: {alcista}\nBear Analyst: {bajista}", "current_response": "Bear Analyst: " + bajista}


def plan_research_manager(rng, recomendacion: str) -> str:
    return "\n".join([f"**Recommendation**: {recomendacion}", "",
                      f"**Rationale**: {MARCA_PRUEBA}. Weighing both sides of the debate, the evidence leans "
                      f"{'positive' if recomendacion in ('Buy', 'Overweight') else 'negative' if recomendacion in ('Sell', 'Underweight') else 'balanced'}.",
                      "", "**Strategic Actions**: Size the position gradually and review it after the next data point."])


def plan_trader(rng, accion: str, precio: float, sentido: int) -> str:
    entrada = round(precio * rng.uniform(0.99, 1.01), 2)
    stop = round(entrada * (1 - sentido * rng.uniform(0.05, 0.12)) if sentido else entrada * rng.uniform(0.88, 0.95), 2)
    return "\n".join([f"**Action**: {accion}", "",
                      f"**Reasoning**: {MARCA_PRUEBA}. The research plan and the analyst reports support a {accion.lower()} "
                      "for now, with a clear exit level.", "",
                      f"**Entry Price**: {entrada}", "", f"**Stop Loss**: {stop}", "",
                      f"**Position Sizing**: {rng.integers(2, 6)}% of portfolio", "",
                      f"FINAL TRANSACTION PROPOSAL: **{accion.upper()}**"])


def decision_pm(rng, rating: str, nombre: str, precio: float, sentido: int) -> tuple[str, dict]:
    objetivo = round(precio * (1 + (sentido or rng.choice([-1, 1])) * rng.uniform(0.03, 0.2)), 2)
    sesiones = int(rng.choice([5, 10, 15, 20, 40]))
    conviccion = str(rng.choice(["low", "medium", "high"], p=[0.3, 0.5, 0.2]))
    pilares = _elige(rng, PILARES, 3)
    condiciones = _elige(rng, CONDICIONES, 2)
    catalizadores = _elige(rng, CATALIZADORES, 2)
    resumen = f"{MARCA_PRUEBA}. {rating} on {nombre}: the synthetic evidence is {('mixed' if rating == 'Hold' else 'one-sided')}."
    texto = "\n".join([f"**Rating**: {rating}", "", f"**Executive Summary**: {resumen}", "",
                       f"**Investment Thesis**: {MARCA_PRUEBA}. The view rests on the pillars below; it will be "
                       "reviewed if any invalidation condition is met.", "",
                       f"**Price Target**: {objetivo}", "",
                       f"**Time Horizon**: {sesiones} trading sessions", "",
                       f"**Horizon (sessions)**: {sesiones}", "",
                       f"**Conviction**: {conviccion}", "",
                       "**Thesis Pillars**:", *(f"- {p}" for p in pilares), "",
                       "**Invalidation Conditions**:", *(f"- {c}" for c in condiciones), "",
                       "**Catalysts**:", *(f"- {c}" for c in catalizadores)])
    return texto, {"objetivo": objetivo, "sesiones": sesiones, "conviccion": conviccion}


def debate_riesgo(rng, rating: str) -> dict:
    a = f"Aggressive Analyst: {MARCA_PRUEBA}. A {rating.lower()} can be sized up if the stop holds."
    c = f"Conservative Analyst: {MARCA_PRUEBA}. Keep the position small until volatility settles."
    n = f"Neutral Analyst: {MARCA_PRUEBA}. A middle size balances both views."
    return {"aggressive_history": a, "conservative_history": c, "neutral_history": n, "history": "\n".join([a, c, n])}


def reflexion(rng, rating: str, rent: float) -> str:
    acierto = (rent > 0) == (rating in ("Buy", "Overweight"))
    return (f"{MARCA_PRUEBA}. The {rating} call {'matched' if acierto else 'did not match'} the move of "
            f"{rent * 100:+.1f} % over the next sessions; the lesson is to weigh the stop level more than the target.")
