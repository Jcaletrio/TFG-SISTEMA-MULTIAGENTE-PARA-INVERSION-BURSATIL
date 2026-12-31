"""
Registro de tesis: la ficha de cada recomendación, su seguimiento y tres auditorías.

Oficina: Back Office · Línea: primera línea (LoD1)
Propietario: Back Office (tfg-bo); el subcomando auditoria es de la Validación (tfg-lod2)
Cuándo corre: fichas y ledger: cada noche laborable en el cierre del día (tfg-bo-ledger y tfg-bo-fichas, hacia las 23:06),
  con los logs de los agentes de esa noche; auditoria: 24/02/2027
Lee: logs de TradingAgents, precios
Escribe: registro_tesis/fichas.csv, notas de tesis en Obsidian, thesis_ledger.jsonl; registro_tesis/auditoria/ (febrero)
Idea de thesis-tracker y catalyst-calendar (Claude for Financial Services, Anthropic): una
recomendación es una tesis falsable con pilares, condiciones que la invalidan, catalizadores con
fecha, objetivo, stop y horizonte, y se sigue hasta que se cumple, se invalida o vence.

Con el refuerzo de TradingAgents (refuerzo_fundamental.patch) el Portfolio Manager escribe esos
campos en su decisión (**Horizon (sessions)**, **Thesis Pillars**, **Invalidation Conditions**,
**Catalysts**, **Conviction**); el Trader ya escribía entrada y stop. Sin el parche, el script usa
lo que haya (objetivo, «Time Horizon» en texto, stop del Trader) y dice qué falta.

Tesis = racha de decisiones seguidas del mismo sentido sobre un valor (compra: Buy/Overweight;
venta: Underweight/Sell; Hold es neutral). Abre con la primera decisión de la racha, entra al
primer cierre posterior (la regla de TradingAgents y de las etiquetas) y se actualiza con las
siguientes; se cierra cuando cambia el sentido.

Pasos:
  1) fichas: ficha de cada decisión (fichas.csv) y, con --obsidian CARPETA, una nota por valor con
     la tesis en curso y su registro de cambios (formato de thesis-tracker), para leer cada día.
  2) ledger: estado de la tesis en curso de cada valor tras cada cierre, en JSONL, para
     thesis_ledger_path de TradingAgents: el Portfolio Manager ve su tesis abierta al decidir.
     Cada fila solo usa cierres hasta su fecha, y TradingAgents solo lee filas anteriores al día
     de la ejecución. Solo se amplía: lo ya escrito no se reescribe. En la VM corre cada noche en el
     cierre del día (tfg-bo-ledger), con los logs de esa noche.
  3) auditoria:
     A. Horizonte: ¿qué horizonte declara el PM y con cuál se le juzga? La memoria de
        TradingAgents liquida a 5 sesiones y las etiquetas de Trading-R1 miran a 3, 7 y 15. Cuenta
        cuántas veces la lección a 5 sesiones contradice el resultado en el horizonte declarado.
     B. Objetivo y stop: coherencia de los niveles (objetivo por encima y stop por debajo en una
        compra), relación recompensa/riesgo, qué se toca antes dentro del horizonte y calibración:
        probabilidad teórica de tocar cada nivel (movimiento browniano sin deriva, P = 2Φ(−z),
        z = |ln(nivel/precio)| / (σ20·√h)) frente a la frecuencia observada; y si la rentabilidad
        implícita del objetivo ordena la realizada (Spearman).
     C. Estabilidad: cambios de sentido por valor, duración de las tesis, idas y vueltas (A→B→A
        en tres decisiones) y si cada cambio tuvo un motivo observable: resultados publicados,
        una sesión de más de 2σ, el stop o el objetivo tocados, un catalizador de la propia tesis
        o una condición de precio de la propia tesis («close below 118.50») cumplida. Y si,
        cumplida una condición o tocado el stop, el PM cambió de sentido en las tres decisiones
        siguientes.
     D. Ventanas de resultados (catalyst-calendar): decisiones tomadas antes de unos resultados que
        caen dentro de sus 15 sesiones, o justo después, frente al resto: puntuación Trading-R1 del
        PM, acierto de sentido a 5 sesiones y movimiento absoluto; y cuánto se mueve cada valor el
        día de resultados frente a un día normal. Con un mes de datos hay pocos resultados (en
        enero publican, si se cumple su calendario habitual, Netflix e Intel): es descriptivo.

Uso:
  python -m tfg.lod1_back_office.registro_tesis fichas --logs ~/.tradingagents/logs [--obsidian ~/Obsidian/TFG/Tesis]
  python -m tfg.lod1_back_office.registro_tesis ledger --logs ~/.tradingagents/logs --salida ~/.tradingagents/thesis_ledger.jsonl
  python -m tfg.lod1_back_office.registro_tesis auditoria --logs ~/.tradingagents/logs [--resultados resultados.csv]
Precios con yfinance o con --csv CARPETA (VALOR.csv con Open, High, Low, Close).
--resultados: CSV valor,fecha,momento (antes/despues de la sesión); sin él, se piden a yfinance.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

import tfg.comun.etiquetado as et
from tfg.comun.estadistica import permutacion_medias
from tfg.comun.escala import CINCO
from tfg.comun.etiquetado import etiquetas
from tfg.comun.precios import cargar_ohlc
from tfg.comun.presentacion import _estilo, _f, _p, _pct, _tabla_md, SERIES, TINTA, TINTA2
from tfg.comun.registro import _estados, _num, _rating, CAMPO_ENTRADA, campo_precio, CAMPO_STOP
from tfg.comun.universo import INICIO, nombre


SENTIDO = {"SB": 1, "B": 1, "H": 0, "S": -1, "SS": -1}
NOMBRE_SENTIDO = {1: "compra", 0: "neutral", -1: "venta"}
RATING = {"SB": "Buy", "B": "Overweight", "H": "Hold", "S": "Underweight", "SS": "Sell"}
# Solo para la nota de Obsidian, que lee el humano: el ledger que lee el PM sigue en inglés.
RATING_ES = {"SB": "Comprar", "B": "Sobreponderar", "H": "Mantener", "S": "Infraponderar", "SS": "Vender"}
CONVICCION_ES = {"low": "baja", "medium": "media", "high": "alta"}
ESTADO_ES = {"open": "abierta", "open, not yet entered": "abierta, aún sin entrar", "target reached": "objetivo alcanzado",
             "stop touched": "stop tocado", "horizon passed": "horizonte cumplido"}
H_DEFECTO = 15          # horizonte de evaluación si el PM no declara uno (el máximo de las etiquetas)
H_MEMORIA = 5           # sesiones con que TradingAgents liquida su memoria
UNIDADES = {"day": 5 / 7, "días": 5 / 7, "dia": 5 / 7, "session": 1, "sesion": 1, "week": 5, "semana": 5,
            "month": 21, "mes": 21, "quarter": 63, "trimestre": 63, "year": 252, "año": 252}


# ---------------------------------------------------------------------------
# Lectura de las decisiones
# ---------------------------------------------------------------------------

def _campo(texto: str, etiqueta: str) -> str | None:
    m = re.search(rf"\*\*{re.escape(etiqueta)}\*\*\s*:\s*([^\n]*)", texto or "", re.I)
    if not m:
        return None
    v = m.group(1).strip()
    return None if not v or v.lower().startswith("not provided") else v


def _lista(texto: str, etiqueta: str) -> list[str]:
    """Viñetas que siguen a «**Etiqueta**:» hasta la siguiente línea en blanco o el siguiente campo."""
    m = re.search(rf"\*\*{re.escape(etiqueta)}\*\*\s*:\s*\n((?:[ \t]*[-•*][^\n]*\n?)+)", texto or "", re.I)
    if not m:
        return []
    return [re.sub(r"^[ \t]*[-•*]\s*", "", x).strip() for x in m.group(1).splitlines() if x.strip()]


def sesiones_de_texto(texto: str | None) -> int | None:
    """«3-6 months» → 94; «2 weeks» → 10; «10 trading sessions» → 10. Un rango toma su punto medio."""
    if not texto:
        return None
    t = texto.lower()
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:(?:-|–|to|a)\s*(\d+(?:[.,]\d+)?))?([^\d]*)", t)
    if not m:
        return None
    n = float(m.group(1).replace(",", "."))
    if m.group(2):
        n = (n + float(m.group(2).replace(",", "."))) / 2
    habiles = bool(re.search(r"h[áa]bil|trading day|business day", t))
    for palabra in re.findall(r"[a-záéíóúñ]+", m.group(3)):
        for clave, factor in UNIDADES.items():
            if palabra.startswith(clave[:4]):
                if habiles and factor == 5 / 7:
                    factor = 1                      # días hábiles = sesiones
                return max(1, int(round(n * factor)))
    return None


def leer_decisiones(carpeta: Path) -> pd.DataFrame:
    filas = []
    for ruta in sorted(carpeta.expanduser().rglob("full_states_log_*.json")):
        try:
            estados = _estados(ruta)
        except (ValueError, UnicodeDecodeError) as exc:
            print(f"  aviso: no se puede leer {ruta}: {exc}")
            continue
        for e in estados:
            pm = e.get("final_trade_decision") or ""
            tr = e.get("trader_investment_plan") or ""
            clase = CINCO.get(str(e.get("final_rating") or "").lower()) or _rating(pm, "Rating", CINCO)
            objetivo, _ = campo_precio(pm, r"Price Target")
            stop, _ = campo_precio(tr, CAMPO_STOP)
            entrada_tr, _ = campo_precio(tr, CAMPO_ENTRADA)
            h_txt = _campo(pm, "Time Horizon")
            h_ses = _campo(pm, "Horizon (sessions)")
            h_ses = int(re.sub(r"\D", "", h_ses)) if h_ses and re.search(r"\d", h_ses) else None
            filas.append({
                "valor": e.get("company_of_interest"), "fecha": str(e.get("trade_date"))[:10],
                "clase": clase, "rating": RATING.get(clase), "sentido": SENTIDO.get(clase),
                "objetivo": objetivo, "stop": stop, "entrada_trader": entrada_tr,
                "horizonte_texto": h_txt, "horizonte_declarado": h_ses,
                "horizonte_sesiones": h_ses or sesiones_de_texto(h_txt),
                "origen_horizonte": "sesiones" if h_ses else ("texto" if sesiones_de_texto(h_txt) else "ninguno"),
                "conviccion": (_campo(pm, "Conviction") or "").lower() or None,
                "pilares": _lista(pm, "Thesis Pillars"), "condiciones": _lista(pm, "Invalidation Conditions"),
                "catalizadores": _lista(pm, "Catalysts"),
                "resumen": (_campo(pm, "Executive Summary") or "")[:300],
            })
    df = pd.DataFrame(filas)
    if df.empty:
        sys.exit(f"No hay full_states_log_*.json en {carpeta}")
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.normalize()
    df = df.dropna(subset=["valor"]).drop_duplicates(["valor", "fecha"], keep="last")
    return df.sort_values(["valor", "fecha"]).reset_index(drop=True)


def precios_de(valores, args) -> dict:
    out = {}
    for v in valores:
        try:
            out[v] = cargar_ohlc(v, args, "2025-01-01")
        except Exception as exc:
            print(f"  aviso: sin precios de {v} ({exc})")
    return out


# ---------------------------------------------------------------------------
# Fichas: entrada, niveles y resultado de cada decisión
# ---------------------------------------------------------------------------

CONDICION = re.compile(r"(?:close|closes|closing|price|cierre|cierra)\s*(?:is\s*|en\s*)?"
                       r"(below|under|above|over|por debajo de|por encima de)\s*\$?¥?\s*([\d.,]+)", re.I)


def condiciones_de_precio(textos: list[str]) -> list[tuple[str, float]]:
    """«close below 118.50» → ("<", 118.5). Solo las condiciones de cierre que se pueden comprobar."""
    out = []
    for t in textos or []:
        for op, n in CONDICION.findall(t):
            nivel = _num(n)
            if nivel is None:
                continue
            out.append(("<" if op.lower() in ("below", "under", "por debajo de") else ">", nivel))
    return out


def _sigma20(c: pd.Series, i: int) -> float | None:
    r = c.iloc[max(0, i - 20):i + 1].pct_change().dropna()
    return float(r.std()) if len(r) >= 10 else None


def _toques(ohlc: pd.DataFrame, i0: int, h: int, sentido: int, objetivo, stop) -> dict:
    """Qué nivel se toca antes entre las sesiones i0+1 e i0+h (máximos y mínimos diarios)."""
    tramo = ohlc.iloc[i0 + 1:i0 + 1 + h]
    res = {"toca_objetivo": None, "toca_stop": None, "primero": "ninguno"}
    for k, (f, d) in enumerate(tramo.iterrows(), start=1):
        alto, bajo = d["High"], d["Low"]
        obj = objetivo is not None and ((sentido > 0 and alto >= objetivo) or (sentido < 0 and bajo <= objetivo))
        stp = stop is not None and ((sentido > 0 and bajo <= stop) or (sentido < 0 and alto >= stop))
        if obj and res["toca_objetivo"] is None:
            res["toca_objetivo"] = k
        if stp and res["toca_stop"] is None:
            res["toca_stop"] = k
        if res["primero"] == "ninguno" and (obj or stp):
            res["primero"] = "ambos el mismo día" if obj and stp else ("objetivo" if obj else "stop")
    if len(tramo) < h and res["primero"] == "ninguno":
        res["primero"] = "sin resolver"
    return res


def fichas(dec: pd.DataFrame, precios: dict) -> pd.DataFrame:
    filas = []
    for v, g in dec.groupby("valor"):
        p = precios.get(v)
        if p is None or p.empty:
            continue
        c = p["Close"]
        idx = c.index
        tesis = 0
        previo = None
        for _, r in g.iterrows():
            if r["sentido"] is None or (isinstance(r["sentido"], float) and np.isnan(r["sentido"])):
                continue
            if r["sentido"] != previo:
                tesis += 1
                previo = r["sentido"]
            i_ref = idx.searchsorted(r["fecha"], side="right") - 1
            i0 = i_ref + 1
            fila = {**r.to_dict(), "tesis": f"{v}#{tesis}"}
            ref = float(c.iloc[i_ref]) if i_ref >= 0 else np.nan
            fila["precio_ref"] = ref
            if i0 >= len(idx):
                fila["estado"] = "sin entrada aún"
                filas.append(fila)
                continue
            entrada = float(c.iloc[i0])
            h = int(r["horizonte_sesiones"]) if pd.notna(r["horizonte_sesiones"]) else H_DEFECTO
            fila.update(fecha_entrada=idx[i0], precio_entrada=entrada, h_eval=h,
                        sigma20=_sigma20(c, i_ref))
            for n, nom in ((H_MEMORIA, "ret_5"), (h, "ret_h"), (15, "ret_15")):
                fila[nom] = float(c.iloc[i0 + n] / entrada - 1) if i0 + n < len(idx) else np.nan
            s = r["sentido"]
            obj, stp = r["objetivo"], r["stop"]
            if s:
                coh_o = obj is None or (obj > ref if s > 0 else obj < ref)
                coh_s = stp is None or (stp < ref if s > 0 else stp > ref)
                fila["niveles_coherentes"] = bool(coh_o and coh_s) if (obj is not None or stp is not None) else None
                fila["rent_implicita"] = obj / ref - 1 if obj and ref else np.nan
                if obj and stp and coh_o and coh_s and abs(ref - stp) > 0:
                    fila["recompensa_riesgo"] = abs(obj - ref) / abs(ref - stp)
                fila.update(_toques(p, i0, h, s, obj if coh_o else None, stp if coh_s else None))
                sig = fila["sigma20"]
                for nivel, nom in ((obj, "p_teorica_objetivo"), (stp, "p_teorica_stop")):
                    if nivel and sig and nivel > 0 and ref > 0:
                        z = abs(np.log(nivel / ref)) / (sig * np.sqrt(h))
                        fila[nom] = float(2 * stats.norm.sf(z))
            filas.append(fila)
    return pd.DataFrame(filas)


# ---------------------------------------------------------------------------
# Estado de la tesis en curso tras cada cierre (ledger para TradingAgents)
# ---------------------------------------------------------------------------

def sucesos_tesis(gt: pd.DataFrame, p: pd.DataFrame, desde: pd.Timestamp, hasta: pd.Timestamp) -> dict:
    """Primera sesión en que se toca el objetivo, el stop o una condición de precio de la tesis.

    Cada sesión se compara con los niveles vigentes ese día: los de la última decisión de la tesis
    anterior a la sesión (una decisión del día d rige desde la sesión siguiente). Objetivo y stop con
    máximos y mínimos; las condiciones «close below/above» con el cierre.
    """
    out = {}
    tramo = p[(p.index > desde) & (p.index <= hasta)]
    for f, d in tramo.iterrows():
        vivas = gt[gt["fecha"] < f]
        if vivas.empty:
            continue
        ult = vivas.iloc[-1]
        s = ult["sentido"]
        if not s:
            continue
        obj, stp = ult["objetivo"], ult["stop"]
        if "target reached" not in out and pd.notna(obj) and ((s > 0 and d["High"] >= obj) or (s < 0 and d["Low"] <= obj)):
            out["target reached"] = f
        if "stop touched" not in out and pd.notna(stp) and ((s > 0 and d["Low"] <= stp) or (s < 0 and d["High"] >= stp)):
            out["stop touched"] = f
        if "condition" not in out:
            for op, nivel in condiciones_de_precio(ult["condiciones"]):
                if (op == "<" and d["Close"] < nivel) or (op == ">" and d["Close"] > nivel):
                    out["condition"] = f
                    out["condition_text"] = f"invalidation condition met (close {'below' if op == '<' else 'above'} {nivel:g})"
                    break
    return out

def estados_tesis(fi: pd.DataFrame, precios: dict) -> list[dict]:
    """Una fila por valor y cierre: la tesis en curso con las decisiones hasta ese día y los cierres hasta él."""
    out = []
    for v, g in fi.groupby("valor"):
        p = precios.get(v)
        if p is None:
            continue
        c = p["Close"]
        idx = c.index
        g = g.sort_values("fecha")
        for k in range(idx.searchsorted(g["fecha"].min()), len(idx)):
            s = idx[k]
            conocidas = g[g["fecha"] <= s]
            if conocidas.empty:
                continue
            racha = conocidas[conocidas["tesis"] == conocidas["tesis"].iloc[-1]]
            abre, ultima = racha.iloc[0], racha.iloc[-1]
            fila = {"ticker": v, "status_date": f"{s:%Y-%m-%d}", "opened": f"{abre['fecha']:%Y-%m-%d}",
                    "rating": ultima["rating"], "direction": int(ultima["sentido"]), "updates": len(racha) - 1,
                    "target": None if pd.isna(ultima["objetivo"]) else float(ultima["objetivo"]),
                    "stop": None if pd.isna(ultima["stop"]) else float(ultima["stop"]),
                    "horizon_sessions": None if pd.isna(ultima["horizonte_sesiones"]) else int(ultima["horizonte_sesiones"]),
                    "pillars": ultima["pilares"], "invalidation_conditions": ultima["condiciones"],
                    "catalysts": ultima["catalizadores"], "status": "open"}
            i0 = idx.searchsorted(abre["fecha"], side="right")
            if i0 <= k:
                entrada = float(c.iloc[i0])
                transcurridas = int(k - i0)
                fila.update(entry_date=f"{idx[i0]:%Y-%m-%d}", entry_price=entrada, last_close=float(c.iloc[k]),
                            return_since_entry=float(c.iloc[k] / entrada - 1), sessions_elapsed=transcurridas)
                suc = sucesos_tesis(racha, p, idx[i0], s)
                avisos = [k_ for k_ in ("target reached", "stop touched") if k_ in suc]
                if "condition" in suc:
                    avisos.append(suc["condition_text"])
                if fila["horizon_sessions"] and transcurridas >= fila["horizon_sessions"]:
                    avisos.append("horizon passed")
                fila["status"] = "; ".join(avisos) or "open"
            else:
                fila["status"] = "open, not yet entered"
            out.append(fila)
    return out


def ledger(args) -> None:
    dec = leer_decisiones(Path(args.logs))
    precios = precios_de(dec["valor"].unique(), args)
    fi = fichas(dec, precios)
    filas = estados_tesis(fi, precios)
    salida = Path(args.salida).expanduser()
    salida.parent.mkdir(parents=True, exist_ok=True)
    # Solo se amplía (la LoD3 lo comprueba): lo ya publicado no se reescribe aunque los precios se revisen, y solo se
    # añaden los estados (valor, día) que no estaban, en orden de fecha. El PM toma el último estado anterior a la
    # fecha de su decisión (thesis_ledger.py), así que el orden de las filas no cambia lo que lee.
    previas = salida.read_bytes() if salida.exists() else b""
    if previas and not previas.endswith(b"\n"):
        previas += b"\n"
    vistas = {(str(r.get("ticker")), str(r.get("status_date"))[:10])
              for r in (json.loads(x) for x in previas.decode("utf-8").splitlines() if x.strip())}
    nuevas = [r for r in sorted(filas, key=lambda r: (str(r["status_date"])[:10], str(r["ticker"])))
              if (str(r["ticker"]), str(r["status_date"])[:10]) not in vistas]
    temporal = salida.with_suffix(".tmp")
    with temporal.open("wb") as f:
        f.write(previas)
        for r in nuevas:
            f.write((json.dumps(r, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o))
                     + "\n").encode("utf-8"))
    temporal.replace(salida)                     # TradingAgents nunca lee un fichero a medio escribir
    ultimos = {}
    for r in filas:
        ultimos[r["ticker"]] = r
    print(f"{len(nuevas)} estados nuevos añadidos a {salida} ({len(vistas) + len(nuevas)} en total)")
    for v, r in sorted(ultimos.items()):
        print(f"  {v:8s} {r['status_date']} {r['rating']:11s} desde {r['opened']}: {r['status']}")


# ---------------------------------------------------------------------------
# 1) Fichas y notas de Obsidian
# ---------------------------------------------------------------------------

def _es_num(x, dec: int = 2) -> str:
    """153.37 → «153,37» (formato español; la nota es para el humano)."""
    return f"{x:,.{dec}f}".replace(",", "\u2009").replace(".", ",").replace("\u2009", ".")


def _es_pct(x) -> str:
    return _pct(x).replace(".", ",")


def _es_pct_signo(x) -> str:
    return f"{x:+.1%}".replace(".", ",").replace("%", " %")


def _es_estado(s: str) -> str:
    """Los estados del ledger («stop touched; horizon passed»), en español para la nota."""
    out = []
    for parte in str(s).split("; "):
        m = re.fullmatch(r"invalidation condition met \(close (below|above) ([\d.]+)\)", parte)
        if m:
            out.append(f"condición de invalidación cumplida (cierre por {'debajo' if m.group(1) == 'below' else 'encima'} "
                       f"de {_es_num(float(m.group(2)))})")
        else:
            out.append(ESTADO_ES.get(parte, parte))
    return "; ".join(out)


def _indicado(x) -> bool:
    if x is None or (isinstance(x, float) and np.isnan(x)) or not str(x).strip():
        return False
    return not re.match(r"\s*(not provided|n/?a\b|none|no indicad[oa]|no (se )?(indica|proporciona))", str(x), re.I)


def _nota(v: str, g: pd.DataFrame, estado: dict | None) -> str:
    ultima = g.iloc[-1]
    abre = g[g["tesis"] == ultima["tesis"]].iloc[0]
    conv = ultima["conviccion"]
    conv = CONVICCION_ES.get(conv, conv) if _indicado(conv) else None
    L = [f"# Tesis — {nombre(v)} ({v})", "",
         f"**Rating**: {RATING_ES.get(ultima['clase'], ultima['rating'])} · **sentido**: {NOMBRE_SENTIDO.get(ultima['sentido'], '-')} · "
         f"abierta el {abre['fecha']:%d/%m/%Y}" + (f" · **convicción**: {conv}" if conv else ""), ""]
    if estado:
        if "return_since_entry" in estado:
            L.append(f"**Estado al cierre del {pd.Timestamp(estado['status_date']):%d/%m/%Y}**: {_es_estado(estado['status'])} · "
                     f"{_es_pct_signo(estado['return_since_entry'])} desde la entrada "
                     f"({_es_num(estado['entry_price'])}, "
                     f"{pd.Timestamp(estado['entry_date']):%d/%m/%Y}) · {estado['sessions_elapsed']} sesiones"
                     + (f" de {estado['horizon_sessions']}" if estado.get("horizon_sessions") else ""))
        else:
            L.append(f"**Estado**: {_es_estado(estado['status'])}")
        L.append("")
    L += [f"**Objetivo**: {_es_num(ultima['objetivo']) if pd.notna(ultima['objetivo']) else 'sin dato'} · "
          f"**Stop**: {_es_num(ultima['stop']) if pd.notna(ultima['stop']) else 'sin dato'} · "
          f"**Horizonte**: {int(ultima['horizonte_sesiones']) if pd.notna(ultima['horizonte_sesiones']) else 'sin dato'} sesiones", ""]
    for titulo, clave in (("Pilares", "pilares"), ("Condiciones que la invalidan", "condiciones"),
                          ("Catalizadores", "catalizadores")):
        L.append(f"## {titulo}")
        L += [f"- {x}" for x in ultima[clave] if _indicado(x)] or ["- (sin dato)"]
        L.append("")
    L += ["## Registro de cambios", "", "| Fecha | Rating | Cambio | Objetivo | Stop | Rent. a 5 sesiones |", "|---|---|---|---|---|---|"]
    previo = None
    for _, r in g.iterrows():
        cambio = "abre" if previo is None else ("cambia de sentido" if r["sentido"] != previo else "mantiene")
        previo = r["sentido"]
        L.append(f"| {r['fecha']:%d/%m/%Y} | {RATING_ES.get(r['clase'], r['rating'])} | {cambio} | "
                 f"{_es_num(r['objetivo']) if pd.notna(r['objetivo']) else '-'} | "
                 f"{_es_num(r['stop']) if pd.notna(r['stop']) else '-'} | {_es_pct(r.get('ret_5')).replace('%', ' %')} |")
    return "\n".join(L) + "\n"


def paso_fichas(args) -> None:
    carpeta = Path(args.carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    dec = leer_decisiones(Path(args.logs))
    precios = precios_de(dec["valor"].unique(), args)
    fi = fichas(dec, precios)
    guardar = fi.copy()
    for c in ("pilares", "condiciones", "catalizadores"):
        guardar[c] = guardar[c].map(lambda x: " | ".join(x) if isinstance(x, list) else "")
    guardar.to_csv(carpeta / "fichas.csv", index=False)
    print(f"{len(fi)} fichas en {carpeta / 'fichas.csv'}")
    if args.obsidian:
        destino = Path(args.obsidian).expanduser()
        destino.mkdir(parents=True, exist_ok=True)
        estados = {}
        for r in estados_tesis(fi, precios):
            estados[r["ticker"]] = r
        for v, g in fi.groupby("valor"):
            (destino / f"Tesis - {nombre(v)}.md").write_text(_nota(v, g.sort_values("fecha"), estados.get(v)), encoding="utf-8")
        print(f"Notas de Obsidian en {destino}")


# ---------------------------------------------------------------------------
# 2) Auditorías
# ---------------------------------------------------------------------------

def resultados_de(valores, args) -> pd.DataFrame:
    """Fechas de resultados: CSV propio o yfinance. Columnas valor, fecha, momento (antes/despues)."""
    if args.resultados:
        r = pd.read_csv(args.resultados)
        r.columns = [c.strip().lower() for c in r.columns]
        r["fecha"] = pd.to_datetime(r["fecha"]).dt.normalize()
        r["momento"] = r.get("momento", "despues")
        return r[["valor", "fecha", "momento"]]
    filas = []
    import yfinance as yf
    for v in valores:
        try:
            df = yf.Ticker(v).get_earnings_dates(limit=12)
        except Exception as exc:
            print(f"  aviso: sin calendario de resultados de {v} ({exc})")
            continue
        if df is None or df.empty:
            continue
        idx = pd.DatetimeIndex(df.index)
        idx = idx.tz_localize(None) if idx.tz is not None else idx
        cierre = (15, 30) if v.upper().endswith(".T") else (16, 0)
        for t in idx:
            filas.append({"valor": v, "fecha": t.normalize(), "momento": "despues" if (t.hour, t.minute) >= cierre else "antes"})
    return pd.DataFrame(filas, columns=["valor", "fecha", "momento"])


def _reaccion(c: pd.Series, fecha: pd.Timestamp, momento: str) -> float | None:
    """Movimiento de la sesión en que el mercado incorpora los resultados."""
    if momento == "despues":
        antes, despues = c[c.index <= fecha], c[c.index > fecha]
    else:
        antes, despues = c[c.index < fecha], c[c.index >= fecha]
    return float(despues.iloc[0] / antes.iloc[-1] - 1) if len(antes) and len(despues) else None


def _motivo(fila, previa, g_valor: pd.DataFrame, p: pd.DataFrame, eventos: pd.DataFrame) -> str:
    """Motivo observable de un cambio de sentido entre la decisión previa y esta, o «sin información nueva»."""
    a, b = previa["fecha"], fila["fecha"]
    c = p["Close"]
    motivos = []
    if len(eventos) and ((eventos["fecha"] > a) & (eventos["fecha"] <= b)).any():
        motivos.append("resultados")
    tramo = c[(c.index > a) & (c.index <= b)]
    sig = _sigma20(c, c.index.searchsorted(a, side="right") - 1)
    if sig and len(tramo):
        r = c.pct_change().reindex(tramo.index)
        if (r.abs() > 2 * sig).any():
            motivos.append("sesión > 2σ")
    tesis = g_valor[(g_valor["tesis"] == previa["tesis"])]
    abre = tesis.iloc[0]
    if pd.notna(abre.get("fecha_entrada")):
        suc = sucesos_tesis(tesis, p, abre["fecha_entrada"], b)
        for clave, texto in (("stop touched", "stop tocado"), ("target reached", "objetivo alcanzado"),
                             ("condition", "condición de la tesis cumplida")):
            if clave in suc:
                motivos.append(texto)
    for cat in previa["catalizadores"] or []:
        m = re.match(r"\s*(\d{4}-\d{2}-\d{2})", cat)
        if m and a < pd.Timestamp(m.group(1)) <= b:
            motivos.append("catalizador de la tesis")
            break
    return ", ".join(dict.fromkeys(motivos)) or "sin información nueva"


def auditoria(args) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta) / "auditoria"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec = leer_decisiones(Path(args.logs))
    inicio = pd.Timestamp(args.inicio)
    dec = dec[dec["fecha"] >= inicio].reset_index(drop=True)
    if dec.empty:
        sys.exit(f"No hay decisiones desde el {inicio:%d/%m/%Y}.")
    precios = precios_de(dec["valor"].unique(), args)
    fi = fichas(dec, precios)
    eventos = resultados_de(sorted(fi["valor"].unique()), args)
    L = ["# Registro de tesis: auditorías\n",
         f"{len(fi)} decisiones de {fi['valor'].nunique()} valores, del {fi['fecha'].min():%d/%m/%Y} al {fi['fecha'].max():%d/%m/%Y} · "
         f"{fi['tesis'].nunique()} tesis (rachas del mismo sentido).\n"]

    # --- A. Horizonte ------------------------------------------------------
    vc = fi["origen_horizonte"].value_counts()
    hs = fi["horizonte_sesiones"].dropna()
    tramos = pd.cut(hs, [0, 5, 15, 60, 10_000], labels=["1-5", "6-15", "16-60", "más de 60"]).value_counts().reindex(
        ["1-5", "6-15", "16-60", "más de 60"]).fillna(0).astype(int)
    tabla_a = pd.DataFrame([
        {"Concepto": "Con horizonte en sesiones (campo del parche)", "Decisiones": int(vc.get("sesiones", 0))},
        {"Concepto": "Solo «Time Horizon» en texto", "Decisiones": int(vc.get("texto", 0))},
        {"Concepto": "Sin horizonte", "Decisiones": int(vc.get("ninguno", 0))}]
        + [{"Concepto": f"Horizonte de {k} sesiones", "Decisiones": int(n)} for k, n in tramos.items()])
    textos = fi["horizonte_texto"].dropna().value_counts().head(5)
    d = fi[(fi["sentido"] != 0) & fi["ret_5"].notna() & fi["ret_h"].notna() & (fi["h_eval"] > H_MEMORIA)
           & fi["horizonte_sesiones"].notna()]
    contra = (np.sign(d["ret_5"] * d["sentido"]) != np.sign(d["ret_h"] * d["sentido"]))
    L += ["## A. ¿Con qué horizonte se juzga cada tesis?\n", _tabla_md(tabla_a),
          f"\nMediana del horizonte declarado: {hs.median():.0f} sesiones." if len(hs) else "\nNingún horizonte declarado.",
          "Las etiquetas de Trading-R1 miran a 3, 7 y 15 sesiones y la memoria de TradingAgents a 5."]
    if len(textos):
        L.append("\nTextos de «Time Horizon» más repetidos (si uno domina, el modelo copia el ejemplo del esquema): "
                 + "; ".join(f"«{t}» ({n})" for t, n in textos.items()) + ".")
    L.append(f"\nDecisiones con horizonte de más de 5 sesiones ya cumplido: {len(d)}. En el {_pct(contra.mean()) if len(d) else '-'} "
             "la lección que guarda la memoria (5 sesiones) tiene el signo contrario al resultado en el horizonte declarado.\n")
    _grafico_horizontes(hs, carpeta / "horizontes.png")
    if len(hs):
        L.append("![Horizontes declarados](horizontes.png)\n")

    # --- B. Objetivo y stop ------------------------------------------------
    dirc = fi[fi["sentido"].isin([1, -1])].copy()
    con_o, con_s = dirc["objetivo"].notna(), dirc["stop"].notna()
    coh = dirc["niveles_coherentes"].dropna()
    filas_b = []
    for s, nom in ((1, "Compra"), (-1, "Venta")):
        g = dirc[dirc["sentido"] == s]
        if g.empty:
            continue
        vcp = g["primero"].value_counts()
        res = g[g["primero"] != "sin resolver"]
        filas_b.append({"Sentido": nom, "Decisiones": len(g), "Con objetivo": _pct(g["objetivo"].notna().mean()),
                        "Con stop": _pct(g["stop"].notna().mean()),
                        "Objetivo primero": int(vcp.get("objetivo", 0)), "Stop primero": int(vcp.get("stop", 0)),
                        "Ambos el mismo día": int(vcp.get("ambos el mismo día", 0)), "Ninguno": int(vcp.get("ninguno", 0)),
                        "Sin resolver": int(vcp.get("sin resolver", 0)),
                        "Recompensa/riesgo (mediana)": f"{g['recompensa_riesgo'].median():.2f}" if "recompensa_riesgo" in g and g["recompensa_riesgo"].notna().any() else "-",
                        "Resueltas": len(res)})
    tabla_b = pd.DataFrame(filas_b)
    calib = []
    for nivel, col_t, col_o in (("Objetivo", "p_teorica_objetivo", "toca_objetivo"), ("Stop", "p_teorica_stop", "toca_stop")):
        if col_t not in dirc:
            continue
        g = dirc[dirc[col_t].notna() & (dirc["primero"] != "sin resolver")]
        if len(g):
            obs = g[col_o].notna().mean()
            calib.append({"Nivel": nivel, "Casos": len(g), "Probabilidad teórica media": _pct(g[col_t].mean()),
                          "Frecuencia observada": _pct(obs),
                          "Lectura": "más cerca de lo que el PM cree" if obs > g[col_t].mean() + 0.1 else
                          "más lejos de lo que el azar daría" if obs < g[col_t].mean() - 0.1 else "en línea con el azar"})
    g = dirc[dirc["rent_implicita"].notna() & dirc["ret_h"].notna()] if "rent_implicita" in dirc else pd.DataFrame()
    L += ["## B. Objetivo y stop\n",
          f"Decisiones de compra o venta: {len(dirc)}; con objetivo {_pct(con_o.mean())}, con stop {_pct(con_s.mean())}; "
          f"niveles coherentes con el sentido {_pct(coh.mean()) if len(coh) else '-'} de {len(coh)} con algún nivel "
          "(objetivo por encima y stop por debajo del precio en una compra; al revés en una venta).\n",
          _tabla_md(tabla_b) if len(tabla_b) else "Sin decisiones de compra o venta.",
          "\nQué se toca antes dentro del horizonte de cada decisión (máximos y mínimos diarios; el mismo día cuenta como «ambos»).\n"]
    if calib:
        L += ["Calibración: probabilidad de tocar el nivel en el horizonte si el precio fuera un paseo aleatorio con la "
              "volatilidad de las 20 sesiones previas, frente a lo que pasó.\n", _tabla_md(pd.DataFrame(calib))]
    if len(g) >= 8:
        rho, pv = stats.spearmanr(g["rent_implicita"], g["ret_h"])
        L.append(f"\n¿Ordena la rentabilidad implícita del objetivo la realizada en el horizonte? Spearman {rho:+.2f} (p {_p(pv)}, n = {len(g)}).")
    L.append("")

    # --- C. Estabilidad -----------------------------------------------------
    filas_c, cambios = [], []
    for v, gv in fi.groupby("valor"):
        gv = gv.sort_values("fecha").reset_index(drop=True)
        ev = eventos[eventos["valor"] == v] if len(eventos) else eventos
        sentidos = gv["sentido"].tolist()
        idas = sum(1 for i in range(2, len(sentidos)) if sentidos[i] == sentidos[i - 2] != sentidos[i - 1])
        for i in range(1, len(gv)):
            if gv.loc[i, "sentido"] != gv.loc[i - 1, "sentido"]:
                cambios.append({"valor": v, "fecha": gv.loc[i, "fecha"], "de": NOMBRE_SENTIDO[gv.loc[i - 1, "sentido"]],
                                "a": NOMBRE_SENTIDO[gv.loc[i, "sentido"]], "motivo": _motivo(gv.loc[i], gv.loc[i - 1], gv, precios[v], ev)})
        n_t = gv["tesis"].nunique()
        filas_c.append({"Valor": v, "Decisiones": len(gv), "Tesis": n_t, "Cambios de sentido": n_t - 1,
                        "Decisiones por tesis (media)": f"{len(gv) / n_t:.1f}", "Idas y vueltas": idas})
    camb = pd.DataFrame(cambios)
    L += ["## C. Estabilidad de las tesis\n", _tabla_md(pd.DataFrame(filas_c))]
    if len(camb):
        vcm = camb["motivo"].map(lambda m: "sin información nueva" if m == "sin información nueva" else "con motivo observable").value_counts()
        L += [f"\nCambios de sentido: {len(camb)}; con motivo observable {int(vcm.get('con motivo observable', 0))}, "
              f"sin información nueva {int(vcm.get('sin información nueva', 0))}. Sin motivo observable no significa sin motivo "
              "(puede haber noticias que este script no ve), pero muchos así apuntan a ruido del modelo; compáralo con la "
              "repetibilidad de robustez.py.\n", _tabla_md(camb.assign(fecha=camb["fecha"].dt.strftime("%d/%m/%Y")).head(30))]
        camb.to_csv(carpeta / "cambios_de_sentido.csv", index=False)
    reac = []
    for v, gv in fi.groupby("valor"):
        gv = gv.sort_values("fecha").reset_index(drop=True)
        c = precios[v]["Close"]
        for tid, gt in gv.groupby("tesis", sort=False):
            abre = gt.iloc[0]
            if pd.isna(abre.get("fecha_entrada")) or not abre["sentido"]:
                continue
            s = abre["sentido"]
            aviso = None
            for f, cierre in c[c.index > abre["fecha_entrada"]].items():
                vivos = gt[gt["fecha"] < f]
                if vivos.empty:
                    continue
                ult = vivos.iloc[-1]
                if (ult["stop"] and ((s > 0 and cierre < ult["stop"]) or (s < 0 and cierre > ult["stop"]))) or any(
                        (op == "<" and cierre < n) or (op == ">" and cierre > n) for op, n in condiciones_de_precio(ult["condiciones"])):
                    aviso = f
                    break
            if aviso is None:
                continue
            siguientes = gv[gv["fecha"] >= aviso].head(3)
            reac.append({"valor": v, "tesis": tid, "aviso": aviso,
                         "cambia_en_3": bool((siguientes["sentido"] != s).any()) if len(siguientes) else None})
    reac = pd.DataFrame(reac)
    if len(reac) and reac["cambia_en_3"].notna().any():
        r3 = reac["cambia_en_3"].dropna()
        L.append(f"\nTesis cuyo stop o condición de precio se cumplió al cierre: {len(reac)}. El PM cambió de sentido en las "
                 f"tres decisiones siguientes en el {_pct(r3.mean())} ({int(r3.sum())} de {len(r3)}).")
    _grafico_estabilidad(fi, eventos, precios, carpeta / "estabilidad.png")
    L.append("\n![Sentido de cada decisión por valor](estabilidad.png)\n")

    # --- D. Ventanas de resultados ------------------------------------------
    lab = etiquetas(dec[["valor", "fecha"]], {v: p["Close"] for v, p in precios.items()}, f"{inicio:%Y-%m-%d}")
    fi = fi.merge(lab[["valor", "fecha", "etiqueta"]], on=["valor", "fecha"], how="left")
    fi["recompensa_pm"] = et.puntuar(list(fi["clase"]), list(fi["etiqueta"]))
    ventana = []
    for _, r in fi.iterrows():
        ev = eventos[eventos["valor"] == r["valor"]] if len(eventos) else eventos
        c = precios[r["valor"]]["Close"]
        idx = c.index
        i_ref = idx.searchsorted(r["fecha"], side="right") - 1
        fin = idx[min(i_ref + 1 + 15, len(idx) - 1)] if i_ref + 1 < len(idx) else r["fecha"] + pd.Timedelta(days=21)
        antes2 = idx[max(0, i_ref - 2)] if i_ref >= 0 else r["fecha"]
        if len(ev) and ((ev["fecha"] > r["fecha"]) & (ev["fecha"] <= fin)).any():
            ventana.append("antes de resultados")
        elif len(ev) and ((ev["fecha"] >= antes2) & (ev["fecha"] <= r["fecha"])).any():
            ventana.append("justo después")
        else:
            ventana.append("sin resultados cerca")
    fi["ventana"] = ventana
    fi["acierto_5"] = np.where(fi["sentido"] != 0, np.sign(fi["ret_5"] * fi["sentido"]) > 0, np.nan)
    fi.loc[fi["ret_5"].isna() | (fi["sentido"] == 0), "acierto_5"] = np.nan
    filas_d = []
    for w in ("antes de resultados", "justo después", "sin resultados cerca"):
        g = fi[fi["ventana"] == w]
        if g.empty:
            continue
        filas_d.append({"Ventana": w, "Decisiones": len(g), "Valores": g["valor"].nunique(),
                        "Puntuación Trading-R1 del PM": _f(g["recompensa_pm"].mean()),
                        "Acierto de sentido a 5 sesiones": _pct(g["acierto_5"].mean()),
                        "Rentabilidad absoluta a 5 sesiones": _pct(g["ret_5"].abs().mean()),
                        "Stop tocado": _pct((g["primero"].isin(["stop", "ambos el mismo día"])).mean()) if "primero" in g else "-"})
    a = fi.loc[fi["ventana"] == "antes de resultados", "recompensa_pm"].dropna().to_numpy()
    b = fi.loc[fi["ventana"] == "sin resultados cerca", "recompensa_pm"].dropna().to_numpy()
    p_perm = permutacion_medias(a, b, rng) if len(a) >= 10 and len(b) >= 10 else np.nan
    filas_r = []
    for v in sorted(precios):
        ev = eventos[(eventos["valor"] == v)] if len(eventos) else eventos
        c = precios[v]["Close"]
        tipico = c.pct_change().abs().tail(250).median()
        mov = [x for x in (_reaccion(c, f, m) for f, m in zip(ev["fecha"], ev["momento"])) if x is not None] if len(ev) else []
        en_periodo = int(((ev["fecha"] >= inicio) & (ev["fecha"] <= fi["fecha"].max() + pd.Timedelta(days=21))).sum()) if len(ev) else 0
        filas_r.append({"Valor": v, "Resultados en el periodo": en_periodo, "Resultados con precio": len(mov),
                        "Movimiento absoluto medio el día de resultados": _pct(np.mean(np.abs(mov))) if mov else "-",
                        "Día normal (mediana)": _pct(tipico),
                        "Veces": f"{np.mean(np.abs(mov)) / tipico:.1f}" if mov and tipico else "-"})
    L += ["## D. Ventanas de resultados\n",
          "«Antes de resultados»: la decisión tiene unos resultados dentro de sus 15 sesiones siguientes; «justo después»: "
          "en las 2 sesiones previas o el mismo día.\n", _tabla_md(pd.DataFrame(filas_d)),
          (f"\nDiferencia de puntuación antes de resultados frente a sin resultados cerca: permutación p {_p(p_perm)}."
           if not np.isnan(p_perm) else "\nCon menos de 10 decisiones por grupo no se contrasta: es descriptivo."),
          "\nRiesgo de evento de cada valor (último año):\n", _tabla_md(pd.DataFrame(filas_r)), ""]

    # --- Conclusión ---------------------------------------------------------
    L.append("## Conclusión\n")
    partes = []
    if len(hs):
        partes.append(f"el PM declara una mediana de {hs.median():.0f} sesiones, frente a las 5 de la memoria")
    if len(coh):
        partes.append(f"el {_pct(coh.mean())} de sus niveles son coherentes con el sentido")
    if len(camb):
        partes.append(f"{int((camb['motivo'] == 'sin información nueva').sum())} de sus {len(camb)} cambios de sentido no tienen motivo observable")
    L.append(("En este periodo " + "; ".join(partes) + ".") if partes else "Sin datos suficientes para concluir.")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    guardar = fi.copy()
    for col in ("pilares", "condiciones", "catalizadores"):
        guardar[col] = guardar[col].map(lambda x: " | ".join(x) if isinstance(x, list) else "")
    guardar.to_csv(carpeta / "fichas_auditadas.csv", index=False)
    print("\n".join(L[-1:]))
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_horizontes(hs: pd.Series, ruta: Path) -> None:
    if hs.empty:
        return
    tramos = ["1-5", "6-10", "11-15", "16-30", "31-60", "más de 60"]
    n = pd.cut(hs, [0, 5, 10, 15, 30, 60, 10_000], labels=tramos).value_counts().reindex(tramos).fillna(0)
    fig, ax = plt.subplots(figsize=(8, 3.4), dpi=110)
    _estilo(ax)
    colores = [SERIES[0]] * 3 + ["#9fb9d9"] * 3
    ax.bar(range(len(tramos)), n.to_numpy(), color=colores, width=0.7, edgecolor="white", linewidth=2)
    for x, y in enumerate(n.to_numpy()):
        ax.text(x, y, f"{int(y)}", ha="center", va="bottom", fontsize=8, color=TINTA)
    ax.set_xticks(range(len(tramos)), tramos, fontsize=8, color=TINTA)
    ax.set_xlabel("Horizonte declarado por el PM (sesiones)", color=TINTA2, fontsize=9)
    ax.set_ylabel("Decisiones", color=TINTA2, fontsize=9)
    ax.set_title("Oscuro: dentro de las 15 sesiones que miden las etiquetas; claro: más allá (la memoria liquida a 5)",
                 fontsize=8, color=TINTA2, loc="left")
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def _grafico_estabilidad(fi: pd.DataFrame, eventos: pd.DataFrame, precios: dict, ruta: Path) -> None:
    valores = sorted(fi["valor"].unique())
    if not valores:
        return
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(valores) + 1.2), dpi=110)
    _estilo(ax)
    ax.grid(False)
    colores = {1: SERIES[2], 0: "#c8c8c8", -1: SERIES[1]}
    for y, v in enumerate(valores):
        g = fi[fi["valor"] == v]
        ax.scatter(g["fecha"], [y] * len(g), c=[colores.get(s, "#c8c8c8") for s in g["sentido"]], s=42,
                   marker="s", edgecolor="white", linewidth=1, zorder=3)
        if len(eventos):
            ev = eventos[(eventos["valor"] == v) & (eventos["fecha"] >= fi["fecha"].min() - pd.Timedelta(days=3))
                         & (eventos["fecha"] <= fi["fecha"].max() + pd.Timedelta(days=3))]
            ax.scatter(ev["fecha"], [y + 0.32] * len(ev), marker="v", color=TINTA, s=28, zorder=4)
    ax.set_yticks(range(len(valores)), [f"{nombre(v)}" for v in valores], fontsize=8, color=TINTA)
    ax.set_ylim(-0.7, len(valores) - 0.3)
    for s, nom in ((1, "compra"), (0, "neutral"), (-1, "venta")):
        ax.scatter([], [], c=colores[s], marker="s", s=42, label=nom)
    ax.scatter([], [], marker="v", color=TINTA, s=28, label="resultados")
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.12), labelcolor=TINTA)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(ruta, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description="Registro de tesis y auditorías")
    ap.add_argument("--carpeta", default="registro_tesis")
    ap.add_argument("--csv", help="carpeta con VALOR.csv (Open, High, Low, Close) en vez de yfinance")
    ap.add_argument("--semilla", type=int, default=42)
    sub = ap.add_subparsers(dest="paso", required=True)
    f = sub.add_parser("fichas")
    f.add_argument("--logs", default="~/.tradingagents/logs")
    f.add_argument("--obsidian", help="carpeta de tu bóveda donde escribir una nota de tesis por valor")
    g = sub.add_parser("ledger")
    g.add_argument("--logs", default="~/.tradingagents/logs")
    g.add_argument("--salida", default="~/.tradingagents/thesis_ledger.jsonl")
    a = sub.add_parser("auditoria")
    a.add_argument("--logs", default="~/.tradingagents/logs")
    a.add_argument("--inicio", default=INICIO)
    a.add_argument("--resultados", help="CSV valor,fecha,momento con las fechas de resultados")
    args = ap.parse_args()
    {"fichas": paso_fichas, "ledger": ledger, "auditoria": auditoria}[args.paso](args)


if __name__ == "__main__":
    main()
