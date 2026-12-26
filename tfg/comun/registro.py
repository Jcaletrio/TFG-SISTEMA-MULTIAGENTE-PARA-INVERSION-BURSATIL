"""
Lectura de los registros de TradingAgents (logs de cada ejecución) común a todas las oficinas.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Back Office (lectura de los logs de TradingAgents)
Cuándo corre: se importa
Lee: ~/.tradingagents/logs (full_states_log_*.json), desacuerdo_analistas/casos.csv
Escribe: nada

leer_ejecuciones extrae de cada full_states_log_*.json los informes de los analistas y los ratings del
Research Manager, el Trader y el Portfolio Manager; cargar_decisiones usa desacuerdo_analistas/casos.csv si
existe; campo_precio lee el precio de entrada y el stop del texto del Trader.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

from tfg.comun.escala import CINCO, TRES


ANALISTAS = {"mercado": "market_report", "sentimiento": "sentiment_report",
             "noticias": "news_report", "fundamental": "fundamentals_report"}


BANDA_SENTIMIENTO = {"bullish": 2, "mildly bullish": 1, "neutral": 0, "mixed": 0,
                     "mildly bearish": -1, "bearish": -2}


def _estados(ruta: Path) -> list[dict]:
    """Un JSON nuevo trae el estado en la raíz; uno antiguo lo trae bajo la fecha."""
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    if "market_report" in datos:
        return [datos]
    return [v for v in datos.values() if isinstance(v, dict) and "market_report" in v]


def _rating(texto: str, etiqueta: str, escala: dict) -> str | None:
    """Busca «**Etiqueta**: X» y, si no, la última palabra de la escala que aparezca."""
    texto = texto or ""
    m = re.search(rf"\*?\*?{etiqueta}\*?\*?\s*:\s*\*?\*?\s*([A-Za-z]+)", texto, re.I)
    if m and m.group(1).lower() in escala:
        return escala[m.group(1).lower()]
    m = re.search(r"FINAL TRANSACTION PROPOSAL:\s*\*\*\s*([A-Za-z]+)", texto, re.I)
    if m and m.group(1).lower() in escala:
        return escala[m.group(1).lower()]
    return None


def banda_sentimiento(texto: str) -> int | None:
    m = re.search(r"Overall Sentiment:\**\s*\**\s*(Mildly Bullish|Mildly Bearish|Bullish|Bearish|Neutral|Mixed)",
                  texto or "", re.I)
    return BANDA_SENTIMIENTO[m.group(1).lower()] if m else None


def leer_ejecuciones(carpeta_logs: Path) -> list[dict]:
    filas = []
    for ruta in sorted(carpeta_logs.rglob("full_states_log_*.json")):
        try:
            estados = _estados(ruta)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            print(f"  aviso: no se puede leer {ruta}: {exc}")
            continue
        for e in estados:
            final = e.get("final_rating") or ""
            filas.append({
                "valor": e.get("company_of_interest"), "fecha": str(e.get("trade_date"))[:10],
                "informes": {a: e.get(k) or "" for a, k in ANALISTAS.items()},
                "research_manager": _rating(e.get("investment_plan"), "Recommendation", CINCO)
                                    or _rating(e.get("investment_plan"), "Rating", CINCO),
                "trader": _rating(e.get("trader_investment_plan"), "Action", TRES),
                "portfolio_manager": CINCO.get(final.lower()) or _rating(e.get("final_trade_decision"), "Rating", CINCO),
                "version": (e.get("run_settings") or {}).get("version"),
                "archivo": str(ruta),
            })
    return filas


def cargar_decisiones(args) -> pd.DataFrame:
    ruta = Path(args.casos)
    if ruta.exists():
        d = pd.read_csv(ruta)
    elif args.logs:
        filas = [{"valor": e["valor"], "fecha": e["fecha"], "research_manager": e["research_manager"],
                  "trader": e["trader"], "portfolio_manager": e["portfolio_manager"],
                  "postura_sentimiento": banda_sentimiento(e["informes"]["sentimiento"])}
                 for e in leer_ejecuciones(Path(args.logs).expanduser())]
        d = pd.DataFrame(filas)
        print("  aviso: sin casos.csv de desacuerdo_analistas.py; de los analistas solo entra el de sentimiento")
    else:
        sys.exit(f"No existe {ruta}. Ejecuta antes desacuerdo_analistas.py extraer o indica --logs.")
    if d.empty:
        sys.exit("No hay decisiones que leer.")
    d["fecha"] = pd.to_datetime(d["fecha"]).dt.normalize()
    return d.drop_duplicates(["valor", "fecha"], keep="last").reset_index(drop=True)


CAMPO_STOP = r"(?:stop[\s-]*loss|stop de p[ée]rdidas|l[íi]mite de p[ée]rdidas|stop)"


CAMPO_ENTRADA = r"(?:entry price|entry|precio de entrada|entrada)"


def _num(s: str) -> float | None:
    s = s.strip().rstrip(".,")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        partes = s.split(",")
        s = s.replace(",", "") if len(partes) > 1 and all(len(p) == 3 for p in partes[1:]) else s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def campo_precio(texto: str, patron: str) -> tuple[float | None, str]:
    """Precio de «**Etiqueta**: valor». Devuelve (precio, tipo): precio, porcentaje o sin dato."""
    m = re.search(rf"\*{{0,2}}{patron}\*{{0,2}}\s*[:：]\s*\*{{0,2}}\s*([^\n]*)", texto or "", re.I)
    if not m:
        return None, "sin dato"
    resto = m.group(1).strip()
    if not resto or re.match(r"(not provided|n/?a\b|none|no (se )?(indica|proporciona))", resto, re.I):
        return None, "sin dato"
    n = re.search(r"\d[\d.,]*", resto)
    if not n:
        return None, "sin dato"
    if resto[n.end():].lstrip().startswith("%"):
        return None, "porcentaje"
    v = _num(n.group(0))
    return (v, "precio") if v and v > 0 else (None, "sin dato")
