"""
Front Office: las recomendaciones de cada noche (rating, tesis y plan del trader), el estado de los agentes, la última
decisión de seguir o parar y, en sombra con los datos reales hasta el 01/02/2027, el registro de tesis, los informes
completos de los analistas y las llamadas a la API. Recibe la raíz del modo (rutas.raiz) y lee con datos/lector.py.

Una sola forma: lo que lleva el PDF de cada noche se reúne con n8n_telegram.pdf_diario.reunir y sus campos con
pdf_diario.campos_pm; los niveles del trader (entrada, stop) y el objetivo del PM, con tfg.comun.registro.campo_precio;
los ratings de los informes completos, con tfg.comun.registro.leer_ejecuciones.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from n8n_telegram import pdf_diario
from tfg.comun import registro
from tfg.comun.escala import CINCO, TRES
from tfg.comun.universo import NOMBRES, VALORES, moneda_de
from tfg_engine.datos import lector as L

ESCALA = tuple(pdf_diario.ORDEN)                 # Buy … Sell (de más alcista a más bajista)
FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CAMPO_OBJETIVO = r"(?:price target|precio objetivo|objetivo)"

# Secciones del full_states_log de TradingAgents, en el orden en que trabaja el grafo
SECCIONES = (
    ("Analista de mercado", "market_report"),
    ("Analista de sentimiento", "sentiment_report"),
    ("Analista de noticias", "news_report"),
    ("Analista fundamental", "fundamentals_report"),
    ("Investigador alcista", ("investment_debate_state", "bull_history")),
    ("Investigador bajista", ("investment_debate_state", "bear_history")),
    ("Director de análisis (Research Manager)", "investment_plan"),
    ("Trader", "trader_investment_plan"),
    ("Riesgo agresivo", ("risk_debate_state", "aggressive_history")),
    ("Riesgo conservador", ("risk_debate_state", "conservative_history")),
    ("Riesgo neutral", ("risk_debate_state", "neutral_history")),
    ("Gestor de cartera (PM)", "final_trade_decision"),
)


def _orden(valor: str) -> int:
    return VALORES.index(valor) if valor in VALORES else len(VALORES)


def fechas(raiz: Path) -> list[str]:
    """Noches con recomendaciones, de la más antigua a la más reciente."""
    return L.valores_de(raiz, "recomendaciones", "fecha")


def dia_de(noche: str) -> str:
    """El día para el que valen las recomendaciones de la noche `noche` (la sesión del PDF de las 08:00 de ese día:
    n8n_telegram.pdf_diario.sesion_del_pdf, el siguiente día laborable)."""
    return pdf_diario.sesion_del_pdf(noche).isoformat()


def dias(raiz: Path) -> dict[str, str]:
    """{día: noche en que se decidieron} de todas las recomendaciones, del día más antiguo al más reciente. El sistema
    guarda cada recomendación por la noche en que la decidieron los agentes; la aplicación la busca por su día."""
    out: dict[str, str] = {}
    for noche in fechas(raiz):
        out[dia_de(noche)] = noche                  # dos noches para un mismo día no se dan; si se diera, la última
    return dict(sorted(out.items()))


def texto_dia(fecha: str) -> str:
    """«2026-12-31» → «jueves 31/12/2026» (pdf_diario.dia_txt, como en el PDF)."""
    return pdf_diario.dia_txt(date.fromisoformat(fecha)) if FECHA.match(fecha or "") else str(fecha or "")


def recomendaciones(raiz: Path, fecha: str | None = None) -> list[dict]:
    """Las recomendaciones de una noche (la última si no se dice), en el orden del universo."""
    fecha = fecha or (fechas(raiz) or [None])[-1]
    if fecha is None or not FECHA.match(fecha):
        return []
    filas = [L.json_de(p) for p in L.archivos(raiz, "recomendaciones", f"{fecha}/*.json")]
    return sorted((f for f in filas if isinstance(f, dict)), key=lambda f: _orden(f.get("valor", "")))


def dia(raiz: Path, fecha: str | None = None) -> dict | None:
    """Lo que lleva el PDF de esa noche (pdf_diario.reunir): recomendaciones con sus campos, estado de los agentes,
    parada de la LoD2, sesión de Trade Republic y cabeza de la LoD3. Las recomendaciones, en el orden del universo."""
    fecha = fecha or (fechas(raiz) or [None])[-1]
    if fecha is None or not FECHA.match(fecha):
        return None
    for clave in ("recomendaciones", "agentes_estado", "parada_lod2", "parada_fo", "tr_sesion", "cabeza"):
        L.comprobar(raiz, clave)                 # todas son visibles siempre; así lo dice el inventario
    datos = pdf_diario.reunir(fecha, Path(raiz) / "intercambio", L.ruta(raiz, "cabeza"))
    datos["recomendaciones"].sort(key=lambda r: _orden(r["valor"]))
    return datos


def historial(raiz: Path) -> dict[str, dict[str, str]]:
    """El rating de cada valor en cada noche: {fecha: {valor: rating}}."""
    out: dict[str, dict[str, str]] = {}
    for p in L.archivos(raiz, "recomendaciones"):
        r = L.json_de(p)
        if isinstance(r, dict) and r.get("fecha") and r.get("valor"):
            out.setdefault(r["fecha"], {})[r["valor"]] = r.get("rating")
    return dict(sorted(out.items()))


def cambio(hoy: str | None, antes: str | None) -> dict:
    """Cambio de rating frente a la noche anterior: sube (más alcista), baja, igual o nuevo."""
    if hoy not in ESCALA:
        return {"tipo": "sin", "simbolo": "", "texto": ""}
    if antes not in ESCALA:
        return {"tipo": "nuevo", "simbolo": "•", "texto": "nuevo"}
    d = ESCALA.index(antes) - ESCALA.index(hoy)
    antes_es = pdf_diario.ESCALA_ES.get(antes, antes)
    if d > 0:
        return {"tipo": "sube", "simbolo": "↑", "texto": f"sube desde {antes_es}"}
    if d < 0:
        return {"tipo": "baja", "simbolo": "↓", "texto": f"baja desde {antes_es}"}
    return {"tipo": "igual", "simbolo": "=", "texto": "igual"}


def anterior(raiz: Path, fecha: str) -> str | None:
    lista = [f for f in fechas(raiz) if f < fecha]
    return lista[-1] if lista else None


def niveles(rec: dict) -> dict:
    """Entrada y stop del plan del trader y objetivo del PM (tfg.comun.registro.campo_precio), con la divisa."""
    entrada, t_e = registro.campo_precio(rec.get("plan_trader", ""), registro.CAMPO_ENTRADA)
    stop, t_s = registro.campo_precio(rec.get("plan_trader", ""), registro.CAMPO_STOP)
    objetivo, t_o = registro.campo_precio(rec.get("decision_pm", ""), CAMPO_OBJETIVO)
    return {"entrada": entrada, "entrada_tipo": t_e, "stop": stop, "stop_tipo": t_s, "objetivo": objetivo,
            "objetivo_tipo": t_o, "divisa": moneda_de(rec.get("valor", ""))}


# El trader de TradingAgents cierra su plan con «FINAL TRANSACTION PROPOSAL: **HOLD**», que campos_pm pega al último
# campo; aquí solo se quita para enseñarlo (la acción ya va en su propio campo).
_PROPUESTA_FINAL = re.compile(r"\s*FINAL TRANSACTION PROPOSAL:.*$", re.IGNORECASE | re.DOTALL)


def _sin_propuesta_final(valor):
    return _PROPUESTA_FINAL.sub("", valor).strip() if isinstance(valor, str) else valor


# TradingAgents pone delante de cada intervención de los debates el nombre del que habla, en inglés (no lo escribe el
# modelo): se enseña en español.
_HABLANTES = {"Bull Analyst": "Investigador alcista", "Bear Analyst": "Investigador bajista",
              "Bull Researcher": "Investigador alcista", "Bear Researcher": "Investigador bajista",
              "Aggressive Analyst": "Riesgo agresivo", "Risky Analyst": "Riesgo agresivo",
              "Conservative Analyst": "Riesgo conservador", "Safe Analyst": "Riesgo conservador",
              "Neutral Analyst": "Riesgo neutral"}
_HABLANTE = re.compile(r"^(\**)(" + "|".join(map(re.escape, _HABLANTES)) + r")(\**\s*:)", re.M)


# Las líneas con etiqueta que escribe TradingAgents para que las lea el programa («**Rating**: Hold»): en el archivo
# siguen en inglés (context.py lo exige); al enseñar el informe completo, la etiqueta y su valor en español.
_ETIQUETAS_INFORME = {
    "Rating": "Rating", "Executive Summary": "Resumen", "Investment Thesis": "Tesis de inversión",
    "Price Target": "Precio objetivo", "Time Horizon": "Plazo", "Horizon (sessions)": "Horizonte (sesiones)",
    "Conviction": "Convicción", "Thesis Pillars": "Pilares de la tesis", "Invalidation Conditions": "Qué la invalidaría",
    "Catalysts": "Catalizadores", "Recommendation": "Recomendación", "Rationale": "Razonamiento",
    "Strategic Actions": "Acciones estratégicas", "Action": "Acción", "Reasoning": "Razonamiento",
    "Entry Price": "Precio de entrada", "Stop Loss": "Stop de pérdidas", "Position Sizing": "Tamaño de la posición",
    "Overall Sentiment": "Sentimiento general", "Confidence": "Confianza",
}
_VALORES_INFORME = {"Buy": "Comprar", "Overweight": "Sobreponderar", "Hold": "Mantener",
                    "Underweight": "Infraponderar", "Sell": "Vender", "Bullish": "Alcista",
                    "Mildly Bullish": "Algo alcista", "Neutral": "Neutral", "Mixed": "Mixto",
                    "Mildly Bearish": "Algo bajista", "Bearish": "Bajista", "Low": "baja", "Medium": "media",
                    "High": "alta", "low": "baja", "medium": "media", "high": "alta",
                    "not provided": "no indicado", "Not provided": "no indicado"}
_ETIQUETA = re.compile(r"^(\*\*)(" + "|".join(map(re.escape, sorted(_ETIQUETAS_INFORME, key=len, reverse=True)))
                       + r")(:?)(\*\*)(\s*:?\s*)(\**)([^\n*]*?)(\**)(\s*(?:\(|$))", re.M)


def etiquetas_es(valor):
    """«**Rating**: Hold» → «**Rating**: Mantener»; «**Overall Sentiment:** **Mixed** (Score…» → «**Sentimiento
    general:** **Mixto** (Score…». Solo la etiqueta y, si es una palabra de una escala, su valor."""
    if not isinstance(valor, str):
        return valor

    def cambio(m):
        dato = m.group(7)
        return (f"{m.group(1)}{_ETIQUETAS_INFORME[m.group(2)]}{m.group(3)}{m.group(4)}{m.group(5)}{m.group(6)}"
                f"{_VALORES_INFORME.get(dato.strip(), dato)}{m.group(8)}{m.group(9)}")

    return re.sub(r"\(Score:\s*", "(Puntuación: ", _ETIQUETA.sub(cambio, valor))


def hablantes_es(valor):
    """«Bull Analyst: …» → «Investigador alcista: …» al principio de cada línea (solo el nombre del que habla)."""
    return _HABLANTE.sub(lambda m: f"{m.group(1)}{_HABLANTES[m.group(2)]}{m.group(3)}", valor) \
        if isinstance(valor, str) else valor


def ficha(rec: dict) -> dict:
    """Los campos de la decisión del PM (pdf_diario.campos_pm) y los del plan del trader, como en el PDF y con sus
    mismas palabras en español (pdf_diario.conviccion_es, horizonte_sesiones, precio_objetivo y plan_trader_es); lo
    que el agente no da («not provided»), fuera."""
    pm = pdf_diario.campos_pm(rec.get("decision_pm", ""))
    trader = {k: _sin_propuesta_final(v) for k, v in pdf_diario.campos_pm(rec.get("plan_trader", "")).items()}
    plan = pdf_diario.plan_trader_es(rec.get("plan_trader", ""))

    def lista(x):
        x = x if isinstance(x, list) else ([x] if x else [])
        return [e for e in x if pdf_diario.indicado(e)]

    def texto(x):
        return x if pdf_diario.indicado(x) else ""

    return {
        "resumen": texto(pm.get("Executive Summary", "")), "tesis": texto(pm.get("Investment Thesis", "")),
        "pilares": lista(pm.get("Thesis Pillars")), "invalidaria": lista(pm.get("Invalidation Conditions")),
        "catalizadores": lista(pm.get("Catalysts")),
        "horizonte": pdf_diario.horizonte_sesiones(pm), "plazo": texto(pm.get("Time Horizon", "")),
        "conviccion": pdf_diario.conviccion_es(pm),
        "objetivo": pdf_diario.precio_objetivo({"campos": pm, "valor": rec.get("valor", "")}),
        "plan": [(e, v) for e, v in plan if e and e != "Razonamiento"],
        "razon_trader": next((v for e, v in plan if e in ("Razonamiento", "")), ""),
        "accion_trader": pdf_diario.ESCALA_ES.get(str(trader.get("Action", "")).strip(), trader.get("Action", "")),
        "tamano": texto(trader.get("Position Sizing", "")), "entrada": trader.get("Entry Price", ""),
        "stop": trader.get("Stop Loss", ""),
    }


def nota_tesis(raiz: Path, valor: str) -> str | None:
    """La nota de tesis de Obsidian del valor (la que ve el humano), en solo lectura."""
    if valor not in NOMBRES:
        return None
    return L.texto_de(L.base(raiz, "obsidian") / "Tesis" / f"Tesis - {NOMBRES[valor]}.md")


def nota_memoria(raiz: Path, valor: str) -> str | None:
    if valor not in NOMBRES:
        return None
    return L.texto_de(L.base(raiz, "obsidian") / "Memoria agentes" / f"{valor}.md")


def estado_agentes(raiz: Path, fecha: str | None = None) -> dict | None:
    """agentes_<fecha>.json: cuántos valores tuvieron decisión, cuáles fallaron y por qué."""
    if fecha is None:
        return L.json_de(L.ultimo(raiz, "agentes_estado"))
    return L.leer_json(raiz, "agentes_estado", fecha=fecha)


def parada(raiz: Path) -> str | None:
    """Última línea de intercambio/parada/fo/ultima.txt (si la rutina siguió o paró, y por qué)."""
    texto = L.leer_texto(raiz, "parada_fo")
    return texto.strip().splitlines()[-1] if texto and texto.strip() else None


def fichas(raiz: Path):
    """fichas.csv del registro de tesis (en sombra con los datos reales)."""
    return L.csv_de(L.base(raiz, "registro_tesis") / "fichas.csv")


def informe(raiz: Path, valor: str, fecha: str) -> dict | None:
    """El full_states_log de TradingAgents de un valor y una noche (en sombra con los datos reales)."""
    if valor not in NOMBRES or not FECHA.match(fecha or ""):
        return None
    return L.json_de(L.base(raiz, "informes_analistas") / valor / "TradingAgentsStrategy_logs" /
                     f"full_states_log_{fecha}.json")


# leer_ejecuciones da los ratings en código (tfg.comun.escala): se enseñan con su nombre
_DE_CINCO = {codigo: nombre.capitalize() for nombre, codigo in CINCO.items()}
_DE_TRES = {codigo: nombre.capitalize() for nombre, codigo in TRES.items()}


def informe_completo(raiz: Path, valor: str, fecha: str) -> dict | None:
    """El informe completo de un valor y una noche, por secciones y con los ratings que lee
    tfg.comun.registro.leer_ejecuciones (Research Manager, Trader y PM). En sombra con los datos reales."""
    estado = informe(raiz, valor, fecha)
    if not isinstance(estado, dict):
        return None
    secciones = []
    for titulo, clave in SECCIONES:
        texto = estado.get(clave) if isinstance(clave, str) else (estado.get(clave[0]) or {}).get(clave[1])
        if titulo == "Trader":
            texto = _sin_propuesta_final(texto)       # la línea final que lee el programa, como en el PDF
        texto = etiquetas_es(hablantes_es(texto))
        if texto:
            secciones.append({"titulo": titulo, "texto": str(texto)})
    ratings = {}
    carpeta = L.base(raiz, "informes_analistas") / valor
    for e in registro.leer_ejecuciones(carpeta):
        if e.get("fecha") == fecha:
            ratings = {"research_manager": _DE_CINCO.get(e.get("research_manager")),
                       "trader": _DE_TRES.get(e.get("trader")),
                       "portfolio_manager": _DE_CINCO.get(e.get("portfolio_manager"))}
    ajustes = estado.get("run_settings") or {}
    return {"valor": valor, "fecha": fecha, "secciones": secciones, "ratings": ratings,
            "modelos": {"profundo": ajustes.get("deep_think_llm"), "rapido": ajustes.get("quick_think_llm")}}


def llamadas(raiz: Path, fecha: str) -> list[dict]:
    """Los registros de llamadas de una noche (uno por valor), en sombra con los datos reales."""
    return [{"archivo": p.name, "eventos": L.jsonl_de(p)} for p in L.archivos(raiz, "llamadas_api", f"{fecha}/*.jsonl")]
