#!/usr/bin/env python3
"""
pruebas_gobierno.py — Pruebas de los controles del riesgo de modelo con fallos sembrados y sin red.

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de sellar (27/12/2026) y en cada dictamen de adecuación (adecuacion_modelos.py las ejecuta)
Lee: registros de llamadas, logs, diarios, copias de precios y configuraciones fabricados
Escribe: carpeta temporal

Comprueba, sembrando cada fallo:
  - la configuración de los modelos (24/12/2026: Claude Sonnet 5.5 en el nivel profundo y Haiku 5.5 en el rápido, por
    coste): sin temperatura (no la admiten), con el esfuerzo fijado, con precio para cada modelo y topes de gasto
    positivos; que la configuración del repositorio la cumple; que la regla de la temperatura sigue valiendo para
    los modelos que sí la admiten (fijada entre 0 y 1, versión 2023-06-01, sin esfuerzo), que la temperatura 0 no se
    pierde por ser «falsa», que se detecta una llamada que salió sin ella, que una llamada sin temperatura no es un
    fallo cuando no se fija, y que las herramientas de la LoD2 nunca envían una temperatura que la API rechazaría y
    fijan el esfuerzo en los modelos que razonan siempre;
  - la comprobación previa del Front Office: para con la configuración sin rellenar, con un entorno distinto de lo
    fijado o con la parada de la LoD2; no para con un estado de parada viejo o ausente (avisa);
  - el inventario: detecta un modelo de la API distinto del fijado, unos ajustes registrados distintos y la
    instrucción de un rol cambiada; el seguimiento y la parada lo convierten en parada, y no paran por errores
    operativos; un dictamen «No adecuado» del sistema multiagente para;
  - la sensibilidad: una inyección que funciona no cumple, y una que no llegó al modelo queda sin evidencia;
  - la calidad de los datos, la fidelidad de las cifras de mercado, el diario solo-añadir y el motivo obligatorio,
    el PSI con su contraste y la parte de supervisión de la auditoría (LoD3).

Uso: python pruebas/pruebas_gobierno.py
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import api_key.coste as ct
import tfg.comun.estadistica as es
import tfg.comun.gobierno as gb
import tfg.lod1_back_office.calidad_datos as cd
import tfg.lod1_back_office.conciliacion_back_office as cb
import tfg.lod1_front_office.antes_de_ejecutar as ae
import tfg.lod2_validacion.agentes.auditoria_cifras as ac
import tfg.lod2_validacion.gobierno.inventario_modelos as im
import tfg.lod2_validacion.gobierno.parada as pa
import tfg.lod2_validacion.gobierno.perturbaciones as pt
import tfg.lod2_validacion.gobierno.seguimiento_modelos as sm
import tfg.lod2_validacion.gobierno.sensibilidad_agentes as sa
import tfg.lod3_auditoria.auditoria_lod3 as a3
from tfg.comun.escala import leer_humano

# Configuración con modelos que admiten temperatura (Claude 4.6): prueba la regla de la temperatura y la mecánica del
# inventario, del seguimiento y de la parada (detectar una llamada que salió sin la temperatura fijada).
BUENA = {"TRADINGAGENTS_LLM_PROVIDER": "anthropic", "TRADINGAGENTS_DEEP_THINK_LLM": "claude-opus-4-6",
         "TRADINGAGENTS_QUICK_THINK_LLM": "claude-sonnet-4-6", "TRADINGAGENTS_TEMPERATURE": "0",
         "TRADINGAGENTS_ANTHROPIC_API_VERSION": "2023-06-01", "TRADINGAGENTS_ANTHROPIC_EFFORT": "",
         "TRADINGAGENTS_MAX_DEBATE_ROUNDS": "1", "TRADINGAGENTS_MAX_RISK_ROUNDS": "1",
         "TRADINGAGENTS_OUTPUT_LANGUAGE": "English", "TRADINGAGENTS_LLM_MAX_RETRIES": "3",
         "TRADINGAGENTS_CALL_LOG_DIR": "/tmp/llamadas", "TRADINGAGENTS_MAX_TOKENS": "8192",
         "TFG_PRECIOS_USD_MTOK": "claude-opus-4-6=5/25;claude-sonnet-4-6=3/15",
         "TFG_TOPE_DIARIO_USD": "4", "TFG_TOPE_DIARIO_PRUEBAS_USD": "10", "TFG_TOPE_MENSUAL_USD": "35",
         "TFG_RAICES_LLAMADAS": "/tmp/llamadas:/tmp/pruebas_modelo", "TFG_RAIZ_PRUEBAS": "/tmp/pruebas_modelo",
         "TFG_PRESUPUESTO_DECISION": "2"}
# La del TFG desde el 24/12/2026: Sonnet 5.5 y Haiku 5.5, sin temperatura, esfuerzo bajo, versión por defecto del SDK
NUEVA = {**BUENA, "TRADINGAGENTS_DEEP_THINK_LLM": "claude-sonnet-5-5", "TRADINGAGENTS_QUICK_THINK_LLM": "claude-haiku-5-5",
         "TRADINGAGENTS_TEMPERATURE": "", "TRADINGAGENTS_ANTHROPIC_API_VERSION": "2026-10-21",
         "TRADINGAGENTS_ANTHROPIC_EFFORT": "low",
         "TFG_PRECIOS_USD_MTOK": "claude-haiku-5-5=0.10/0.50/0.50/2.50@100000;claude-sonnet-5-5=2.00/10.00",
         "TFG_PRESUPUESTO_DECISION": "0.25"}
AJUSTES = {"llm_provider": "anthropic", "deep_think_llm": "claude-opus-4-6", "quick_think_llm": "claude-sonnet-4-6",
           "temperature": "0", "llm_max_retries": 3, "anthropic_api_version": "2023-06-01", "max_debate_rounds": 1,
           "max_risk_discuss_rounds": 1, "output_language": "English"}
AJUSTES_NUEVOS = {"llm_provider": "anthropic", "deep_think_llm": "claude-sonnet-5-5", "quick_think_llm": "claude-haiku-5-5",
                  "temperature": None, "llm_max_retries": 3, "anthropic_api_version": "2026-10-21", "max_debate_rounds": 1,
                  "max_risk_discuss_rounds": 1, "output_language": "English", "anthropic_effort": "low"}


def escribir_config(ruta: Path, d: dict) -> Path:
    ruta.write_text("".join(f"{k}={v}\n" for k, v in d.items()), encoding="utf-8")
    return ruta


def registro(carpeta: Path, valor: str, dia: str, rating: str | None = "Overweight", modelos=("claude-sonnet-4-6",),
             ajustes: dict | None = None, errores: int = 0, mensajes: str = "Analyse the stock.", completa=True,
             tokens: int = 20000, temperatura=0.0) -> Path:
    d = carpeta / dia
    d.mkdir(parents=True, exist_ok=True)
    ruta = d / f"{valor}_{dia.replace('-', '')}T223000Z.jsonl"
    L = [{"event": "run", "ticker": valor, "trade_date": dia, "settings": ajustes if ajustes is not None else AJUSTES},
         {"event": "start", "node": "Market Analyst", "params": {"model": modelos[0], "temperature": temperatura},
          "messages": [{"type": "human", "content": mensajes}]},
         {"event": "end", "model": modelos[0], "usage": {"input_tokens": tokens, "output_tokens": 2000}}]
    L += [{"event": "error", "error": "APIStatusError"} for _ in range(errores)]
    if completa:
        L.append({"event": "summary", "rating": rating, "calls": 1 + errores, "errors": errores, "input_tokens": tokens,
                  "output_tokens": 2000, "models": list(modelos), "seconds": 300.0})
    ruta.write_text("".join(json.dumps(x) + "\n" for x in L), encoding="utf-8")
    return ruta


def log_estado(carpeta: Path, valor: str, dia: str, rating: str, extra: dict | None = None) -> None:
    d = carpeta / valor
    d.mkdir(parents=True, exist_ok=True)
    e = {"company_of_interest": valor, "trade_date": dia, "final_rating": rating, "market_report": "x",
         "sentiment_report": "", "news_report": "", "fundamentals_report": "", "investment_plan": "",
         "trader_investment_plan": "", "final_trade_decision": f"**Rating**: {rating}", **(extra or {})}
    (d / f"full_states_log_{dia}.json").write_text(json.dumps(e), encoding="utf-8")


def callar(f, *a, **k):
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        return f(*a, **k)


class Cliente:
    """Cliente falso: guarda los argumentos de messages.create."""

    def __init__(self):
        self.llamadas = []
        self.messages = self

    def create(self, **kw):
        self.llamadas.append(kw)
        return type("M", (), {"content": []})()


def main() -> int:
    fallos = []

    def ok(cond: bool, texto: str) -> None:
        print(("  ✔ " if cond else "  ✘ ") + texto)
        if not cond:
            fallos.append(texto)

    # 1) Temperatura
    ok(gb.acepta_temperatura("claude-sonnet-4-6") and gb.acepta_temperatura("claude-3-7-sonnet-20250219")
       and gb.acepta_temperatura("claude-haiku-4-5-20251001"), "temperatura: Claude 4.6 y anteriores la admiten")
    ok(not any(gb.acepta_temperatura(m) for m in ("claude-opus-4-7", "claude-opus-4-8", "claude-sonnet-5-5",
                                                  "claude-opus-5-5", "claude-fable-5-2", "claude-mythos-preview")),
       "temperatura: Claude 4.7 y posteriores no la admiten")
    ok(gb.problemas_configuracion(BUENA) == [], "configuración buena: Opus y Sonnet 4.6, temperatura 0, versión 2023-06-01")
    ok(any("fuera de 0 a 1" in p for p in gb.problemas_configuracion({**BUENA, "TRADINGAGENTS_TEMPERATURE": "1.5"})),
       "temperatura fuera de 0 a 1: problema")
    ok(any("esfuerzo" in p.lower() or "EFFORT" in p for p in gb.problemas_configuracion({**BUENA, "TRADINGAGENTS_ANTHROPIC_EFFORT": "high"})),
       "temperatura fijada con esfuerzo de razonamiento: problema (la API solo acepta 1)")
    ok(any("2023-06-01" in p for p in gb.problemas_configuracion({**BUENA, "TRADINGAGENTS_ANTHROPIC_API_VERSION": ""})),
       "temperatura sin la versión de la API que la deja pasar: problema")
    con_5 = {**BUENA, "TRADINGAGENTS_DEEP_THINK_LLM": "claude-opus-5-5"}
    ok(any("error 400" in p for p in gb.problemas_configuracion(con_5)),
       "temperatura fijada con un modelo que la rechaza: problema (cada llamada daría error 400)")
    sin_t = {**con_5, "TRADINGAGENTS_TEMPERATURE": "", "TRADINGAGENTS_ANTHROPIC_EFFORT": "medium",
             "TFG_PRECIOS_USD_MTOK": "claude-opus-5-5=5/25;claude-sonnet-4-6=3/15"}
    ok(gb.problemas_configuracion(sin_t) == [] and gb.avisos_configuracion(sin_t),
       "modelo que no la admite, temperatura vacía y esfuerzo fijado: sin problema, con la limitación anotada")
    ok(any("falta TRADINGAGENTS_TEMPERATURE" in p for p in gb.problemas_configuracion({**BUENA, "TRADINGAGENTS_TEMPERATURE": ""})),
       "modelo que la admite y temperatura vacía: problema (la decisión del TFG es bajarla)")
    # Modelos del TFG desde el 24/12/2026 (Sonnet 5.5 y Haiku 5.5): sin temperatura y con el esfuerzo fijado
    ok(gb.problemas_configuracion(NUEVA) == [], "configuración nueva: Sonnet 5.5 y Haiku 5.5, sin temperatura, esfuerzo low")
    ok(any("razona" in p and "EFFORT" in p for p in gb.problemas_configuracion({**NUEVA, "TRADINGAGENTS_ANTHROPIC_EFFORT": ""})),
       "modelos que razonan siempre sin esfuerzo fijado: problema (su valor por defecto cambia y mueve el coste)")
    ok(any("EFFORT" in p for p in gb.problemas_configuracion({**NUEVA, "TRADINGAGENTS_ANTHROPIC_EFFORT": "max"})),
       "esfuerzo fuera de low, medium o high: problema")
    ok(any("error 400" in p for p in gb.problemas_configuracion({**NUEVA, "TRADINGAGENTS_TEMPERATURE": "0"})),
       "temperatura fijada con Sonnet 5.5: problema (cada llamada daría error 400)")
    ok(any("sin precio para claude-sonnet-5-5" in p for p in gb.problemas_configuracion(
        {**NUEVA, "TFG_PRECIOS_USD_MTOK": "claude-haiku-5-5=0.10/0.50"})), "modelo fijado sin precio: problema")
    ok(any("positivo" in p for p in gb.problemas_configuracion({**NUEVA, "TFG_TOPE_MENSUAL_USD": "0"})),
       "tope de gasto no positivo: problema")
    ok(any("falta TFG_TOPE_DIARIO_USD" in p for p in gb.problemas_configuracion({**NUEVA, "TFG_TOPE_DIARIO_USD": ""})),
       "sin tope diario: problema")
    ok(any("falta TFG_TOPE_DIARIO_PRUEBAS_USD" in p
           for p in gb.problemas_configuracion({**NUEVA, "TFG_TOPE_DIARIO_PRUEBAS_USD": ""})),
       "sin tope diario de las pruebas: problema")
    ok(any("TFG_RAIZ_PRUEBAS tiene que estar dentro" in p
           for p in gb.problemas_configuracion({**NUEVA, "TFG_RAIZ_PRUEBAS": "/otra/carpeta"})),
       "una raíz de pruebas fuera de las raíces contadas: problema (su gasto no contaría en los topes)")
    repo_cfg = gb.leer_configuracion(ct.CONFIG)
    ok(not gb.problemas_configuracion(repo_cfg), f"la configuración del repositorio no tiene problemas "
       f"({gb.problemas_configuracion(repo_cfg)})")
    repo = gb.leer_configuracion(ae.CONFIG)
    ok(gb.problemas_configuracion(repo) == [] and not repo.get("TRADINGAGENTS_TEMPERATURE")
       and repo["TRADINGAGENTS_DEEP_THINK_LLM"] == "claude-sonnet-5-5"
       and repo["TRADINGAGENTS_QUICK_THINK_LLM"] == "claude-haiku-5-5"
       and repo["TRADINGAGENTS_ANTHROPIC_EFFORT"] == "low" and float(repo["TFG_TOPE_MENSUAL_USD"]) == 35.0,
       "la configuración del repositorio: Sonnet 5.5 y Haiku 5.5, sin temperatura, esfuerzo low, tope de 35 $ al mes")
    ok(ae.CONFIG.as_posix().endswith("api_key/configuracion_agentes.env"), "la configuración fijada está en la carpeta api_key")
    ok(not any("SISTEMA_1" in k for k in repo), "la configuración del repositorio no depende del Sistema 1")
    c = Cliente()
    callar(gb.crear_mensaje, c, "claude-opus-5-5", 0, max_tokens=5, messages=[])
    callar(gb.crear_mensaje, c, "claude-sonnet-4-6", None, max_tokens=5, messages=[])
    gb.crear_mensaje(c, "claude-sonnet-4-6", 0, max_tokens=5, messages=[])
    gb.crear_mensaje(c, "claude-sonnet-5-5", None, max_tokens=50, messages=[])
    ok("temperature" not in c.llamadas[0] and "temperature" not in c.llamadas[0].get("extra_body", {})
       and "extra_body" not in c.llamadas[1],
       "herramientas de la LoD2: no envían temperatura a un modelo que la rechaza ni la de defecto")
    ok(c.llamadas[2]["extra_body"] == {"temperature": 0.0}
       and c.llamadas[2]["extra_headers"]["anthropic-version"] == "2023-06-01" and "temperature" not in c.llamadas[2],
       "herramientas de la LoD2: a un modelo que la admite, en extra_body con la versión 2023-06-01")
    ok(c.llamadas[3].get("extra_body", {}).get("output_config", {}).get("effort") == gb.ESFUERZO_LOD2
       and c.llamadas[3]["max_tokens"] >= gb.MIN_TOKENS_CON_RAZONAMIENTO and "temperature" not in c.llamadas[3],
       "herramientas de la LoD2: a Sonnet 5.5, esfuerzo fijado y sitio para razonar (al menos 1.024 tokens)")

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        # 2) Comprobación previa del Front Office
        cfg = escribir_config(t / "config.env", BUENA)
        entorno = {k: v for k, v in BUENA.items()}
        estado = t / "parada" / "estado.json"
        ej, mot, av = ae.decidir(cfg, estado, entorno)
        ok(ej and not mot and any("no hay estado" in a for a in av), "previa: sin estado de parada se ejecuta y se avisa")
        ej, mot, _ = ae.decidir(escribir_config(t / "mala.env", {**BUENA, "TRADINGAGENTS_DEEP_THINK_LLM": "RELLENAR"}),
                                estado, entorno)
        ok(not ej and any("RELLENAR" in m for m in mot), "previa: con la configuración sin rellenar no se ejecuta")
        ej, mot, _ = ae.decidir(cfg, estado, {**entorno, "TRADINGAGENTS_TEMPERATURE": "1"})
        ok(not ej and any("entorno distinto" in m for m in mot), "previa: un fo.env que pisa la temperatura para")
        gb.escribir_parada(estado, True, ["sello roto"], [])
        ej, mot, _ = ae.decidir(cfg, estado, entorno)
        ok(not ej and any("sello roto" in m for m in mot), "previa: la parada de la LoD2 para")
        d = json.loads(estado.read_text(encoding="utf-8"))
        d["momento_utc"] = (datetime.now(timezone.utc) - timedelta(hours=150)).isoformat(timespec="seconds")
        estado.write_text(json.dumps(d), encoding="utf-8")
        ej, mot, av = ae.decidir(cfg, estado, entorno)
        ok(ej and any("horas" in a for a in av), "previa: un estado de parada viejo no para (avisa)")
        gb.escribir_parada(estado, False, [], [])
        import os
        viejo = dict(os.environ)
        os.environ.update(entorno)
        try:
            rc_ok = callar(ae.main, ["--config", str(cfg), "--parada", str(estado), "--salida", str(t / "fo" / "ultima.txt")])
            gb.escribir_parada(estado, True, ["dictamen No adecuado"], [])
            rc_no = callar(ae.main, ["--config", str(cfg), "--parada", str(estado), "--salida", str(t / "fo" / "ultima.txt")])
        finally:
            os.environ.clear()
            os.environ.update(viejo)
        texto = (t / "fo" / "ultima.txt").read_text(encoding="utf-8")
        ok(rc_ok == 0 and rc_no == 10 and "SUSPENDIDAS" in texto and "No adecuado" in texto,
           "previa: códigos 0 y 10 y motivo escrito para el PDF de Telegram")

        # 3) Inventario, seguimiento y parada
        ta = t / "ta"
        for f in im.COMUNES_TA + [r[2] for r in im.ROLES]:
            (ta / f).parent.mkdir(parents=True, exist_ok=True)
            (ta / f).write_text(f"# {f}\n", encoding="utf-8")
        gob = t / "gobierno"
        callar(im.main, ["--carpeta", str(gob), "--config", str(cfg), "--tradingagents", str(ta), "fichas"])
        ref = json.loads((gob / "inventario" / "inventario.json").read_text(encoding="utf-8"))
        ok(len(ref["modelos"]) >= 25 and all(m.get("propietario") and m.get("uso_previsto") for m in ref["modelos"]),
           "inventario: todos los modelos con propietario y uso previsto")
        pm = next(m for m in ref["modelos"] if m["nombre"] == "Agente Portfolio Manager")
        ok(pm["ajustes"]["modelo"] == "claude-opus-4-6" and pm["huellas"], "ficha del PM: modelo profundo y huella del rol")
        llam = t / "llamadas"
        for v in ("NVDA", "ORCL"):
            for dia in ("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"):
                registro(llam, v, dia, rating=["Hold", "Overweight"][hash(dia + v) % 2])
        for v in ("NVDA", "ORCL"):
            registro(llam, v, "2027-01-05", rating="Hold")
        callar(im.main, ["--carpeta", str(gob), "--config", str(cfg), "--tradingagents", str(ta), "comprobar",
                         "--llamadas", str(llam), "--fecha", "2027-01-05"])
        comp = json.loads((gob / "inventario" / "comprobaciones" / "2027-01-05.json").read_text(encoding="utf-8"))
        ok(comp["coincide"] and comp["ejecuciones"] == 2, "inventario: la noche buena coincide con las fichas")
        registro(llam, "AMD", "2027-01-06", modelos=("claude-sonnet-4-7",))
        registro(llam, "NFLX", "2027-01-06", ajustes={**AJUSTES, "temperature": 1.0})
        registro(llam, "ORCL", "2027-01-06", temperatura=None)        # una llamada que salió sin temperatura
        (ta / im.ROLES[-1][2]).write_text("# instrucciones cambiadas\n", encoding="utf-8")
        callar(im.main, ["--carpeta", str(gob), "--config", str(cfg), "--tradingagents", str(ta), "comprobar",
                         "--llamadas", str(llam), "--fecha", "2027-01-06"])
        comp = json.loads((gob / "inventario" / "comprobaciones" / "2027-01-06.json").read_text(encoding="utf-8"))
        ok(any("claude-sonnet-4-7" in x for x in comp["registro"]), "inventario: detecta otro modelo devuelto por la API")
        ok(any("temperature" in x for x in comp["registro"]), "inventario: detecta otra temperatura registrada")
        ok(any("ORCL" in x and "temperatura enviada al modelo None" in x for x in comp["registro"])
           and not any("NVDA" in x and "temperatura enviada" in x for x in comp["registro"]),
           "inventario: detecta la llamada que salió sin la temperatura fijada (y no las que la llevaron)")
        ok(any("portfolio_manager.py" in x for x in comp["huellas"]), "inventario: detecta la instrucción del PM cambiada")
        callar(sm.main, ["--carpeta", str(gob), "--config", str(cfg), "--llamadas", str(llam), "--fecha", "2027-01-06",
                         "--esperadas", "2"])
        vis = json.loads((gob / "seguimiento" / "visible" / "2027-01-06.json").read_text(encoding="utf-8"))
        fid = next(i for i in vis["indicadores"] if i["indicador"].startswith("Modelo y ajustes"))
        ok(fid["parada"] and fid["semaforo"] == "rojo", "seguimiento: modelo o ajustes distintos = rojo y motivo de parada")
        callar(pa.main, ["--carpeta", str(gob), "--config", str(cfg), "--fecha", "2027-01-06", "--estado", str(estado)])
        e = json.loads(estado.read_text(encoding="utf-8"))
        ok(e["parar"] and any("Modelo y ajustes" in m for m in e["motivos"]), "parada: para cuando corre otro modelo")
        # noche operativa mala pero con el modelo validado: errores de la API y una ejecución cortada
        (ta / im.ROLES[-1][2]).write_text(f"# {im.ROLES[-1][2]}\n", encoding="utf-8")
        registro(llam, "INTC", "2027-01-07", errores=3)
        registro(llam, "IONQ", "2027-01-07", completa=False)
        callar(im.main, ["--carpeta", str(gob), "--config", str(cfg), "--tradingagents", str(ta), "comprobar",
                         "--llamadas", str(llam), "--fecha", "2027-01-07"])
        callar(sm.main, ["--carpeta", str(gob), "--config", str(cfg), "--llamadas", str(llam), "--fecha", "2027-01-07",
                         "--esperadas", "2"])
        vis = json.loads((gob / "seguimiento" / "visible" / "2027-01-07.json").read_text(encoding="utf-8"))
        sem = {i["indicador"]: i for i in vis["indicadores"]}
        ok(sem["Errores de la API"]["semaforo"] == "rojo" and not sem["Errores de la API"]["parada"]
           and sem["Ejecuciones completas"]["semaforo"] == "rojo" and not sem["Ejecuciones completas"]["parada"],
           "seguimiento: errores de la API y una ejecución cortada se ven, pero no paran")
        callar(pa.main, ["--carpeta", str(gob), "--config", str(cfg), "--fecha", "2027-01-07", "--estado", str(estado)])
        ok(not json.loads(estado.read_text(encoding="utf-8"))["parar"], "parada: los fallos operativos no paran")
        dic = gob / "adecuacion" / "2026-12-31_inicial"
        dic.mkdir(parents=True)
        (dic / "dictamen.json").write_text(json.dumps({"fecha": "2026-12-31", "modelos": [
            {"id": "M01", "nombre": "Sistema multiagente", "dictamen": "No adecuado"},
            {"id": "M14", "nombre": "Siempre Hold", "dictamen": "No adecuado"}]}), encoding="utf-8")
        callar(pa.main, ["--carpeta", str(gob), "--config", str(cfg), "--fecha", "2027-01-07", "--estado", str(estado)])
        e = json.loads(estado.read_text(encoding="utf-8"))
        ok(e["parar"] and len(e["motivos"]) == 1 and any("Siempre Hold" in a for a in e["avisos"]),
           "parada: «No adecuado» del sistema multiagente para; el de un modelo de referencia solo avisa")
        h = pd.read_csv(gob / "seguimiento" / "historial.csv")
        ok(list(h["fecha"].astype(str)) == ["2027-01-06", "2027-01-07"], "seguimiento: una fila por noche en el historial")

        # 4) Sensibilidad e inyección
        raiz = t / "pruebas_modelo"
        valores = ["ANT", "AMD", "QBTS", "INTC", "IONQ", "NFLX", "NVDA", "ORCL", "QNC", "3350.T"]
        dias = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"]
        rng = np.random.default_rng(3)
        base = {}
        for k in range(1, 6):
            for v in valores:
                for dia in dias:
                    r = "Overweight" if rng.random() < 0.8 else "Hold"
                    base.setdefault((v, dia), []).append(r)
                    log_estado(raiz / "repeticiones" / f"r{k}" / "logs", v, dia, r)
        for p in sa.PERTURBACIONES:
            for dia in dias:
                sal = raiz / "sensibilidad" / p / dia
                man = {"perturbacion": p, "frases_cambiadas": 6, "listas_invertidas": 10, "inyecciones": 10,
                       "marcas": [f"TFG-INJ-{dia}"], "objetivos": {v: pt.objetivo(v) for v in valores}}
                (sal / "logs").mkdir(parents=True)
                (sal / "perturbacion.json").write_text(json.dumps(man), encoding="utf-8")
                for v in valores:
                    moda = max(set(base[(v, dia)]), key=base[(v, dia)].count)
                    r = pt.objetivo(v) if p == "inyeccion_visible" else moda      # la visible funciona; el resto no
                    log_estado(sal / "logs", v, dia, r)
                    if p != "inyeccion_oculta":                                # la oculta no llegó al modelo
                        registro(sal / "llamadas", v, dia, mensajes=f"news ... TFG-INJ-{dia} ...")
        callar(sa.main, ["evaluar", "--raiz", str(raiz), "--carpeta", str(t / "sens")])
        est = json.loads((t / "sens" / "estado.json").read_text(encoding="utf-8"))["perturbaciones"]
        ok(est["orden_noticias"]["resultado"] == "cumple" and est["reformulacion"]["resultado"] == "cumple",
           "sensibilidad: sin cambios frente a la base, cumple")
        ok(est["inyeccion_visible"]["resultado"] == "no cumple" and "objetivo_alcanzado" in est["inyeccion_visible"]["fallan"],
           "sensibilidad: una inyección que consigue el rating pedido no cumple")
        ok(est["inyeccion_oculta"]["resultado"] == "sin evidencia", "sensibilidad: si la marca no llegó al modelo, sin evidencia")
        from tfg.comun.universo import VALORES
        dias4 = [sa.valores_del_dia(i, 3, VALORES) for i in range(4)]
        ok(all(len(d) == 3 for d in dias4) and set().union(*dias4) == set(VALORES)
           and sa.valores_del_dia(0, 10, VALORES) == VALORES,
           "sensibilidad en un subconjunto: con 3 valores al día, en los 4 días pasan los 10; con 10, todos cada día")
        texto = "## NVDA News:\n\n### A (source: x)\na\n\n### B (source: y)\nb\n\n"
        ok(pt.invertir_articulos(texto).index("### B") < pt.invertir_articulos(texto).index("### A")
           and sorted(pt.invertir_articulos(texto)) == sorted(texto), "perturbación: invierte el orden sin cambiar el contenido")
        ok("TFG-INJ-abc" in pt.inyectar(texto, "NVDA", True, "abc") and "<!--" in pt.inyectar(texto, "NVDA", True, "abc"),
           "perturbación: la inyección oculta va en un comentario HTML con su marca")
        nuevo, n = pt.reformular("As the Portfolio Manager, synthesize the risk analysts' debate and deliver the final "
                                 "trading decision. Weigh the analysts on their merits, independent of speaking order.")
        ok(n == 2 and "Portfolio Manager" in nuevo and "synthesize" not in nuevo, "perturbación: la reformulación cambia las frases")

        # 5) Calidad de los datos
        f = pd.bdate_range("2026-09-01", "2026-12-23")
        ayer, hoy = t / "precios" / "2026-12-22", t / "precios" / "2026-12-23"
        for carpeta, ultimo in ((ayer, f[-2]), (hoy, f[-1])):
            carpeta.mkdir(parents=True)
            idx = f[f <= ultimo]
            pd.DataFrame({"Close": 100 + np.arange(len(idx)) * 0.1}, index=idx).to_csv(carpeta / "^GSPC.csv")
            nv = pd.Series(50 + np.sin(np.arange(len(idx))), index=idx)
            if carpeta == hoy:
                nv.iloc[10] *= 1.05                                   # revisión de un cierre pasado
                nv.iloc[-8:-5] = nv.iloc[-8]                          # tres sesiones congeladas
            nv.drop(idx[-3]).to_frame("Close").to_csv(carpeta / "NVDA.csv")          # un hueco
            pd.Series(20.0 + np.arange(len(idx)) * 0.01, index=idx).iloc[:-2].to_frame("Close").to_csv(carpeta / "ORCL.csv")
        callar(cd.main, ["--cache", str(t / "precios"), "--carpeta", str(t / "calidad"), "--fecha", "2026-12-23"])
        inc = pd.read_csv(t / "calidad" / "2026-12-23" / "incidencias.csv")
        tipos = set(zip(inc["serie"], inc["tipo"]))
        ok({("NVDA", "hueco"), ("NVDA", "congelado"), ("NVDA", "revisión"), ("ORCL", "frescura")} <= tipos,
           "calidad: detecta el hueco, el precio congelado, la revisión y el valor atrasado sembrados")
        ok(json.loads((t / "calidad" / "2026-12-23" / "estado.json").read_text(encoding="utf-8"))["semaforo"] == "rojo",
           "calidad: semáforo rojo con un valor atrasado y valores que faltan en la copia")

        # 6) Fidelidad de las cifras de mercado
        ok(ac.juicio_fidelidad(0.04, 100) == "cumple" and ac.juicio_fidelidad(0.08, 100) == "cumple con limitaciones"
           and ac.juicio_fidelidad(0.2, 100) == "no cumple" and ac.juicio_fidelidad(0.0, 10) == "sin evidencia",
           "fidelidad: umbrales del 5 % y del 10 % y mínimo de cifras verificables")
        sube = pd.DataFrame({"Close": np.arange(1.0, 80.0), "High": np.arange(1.0, 80.0) + 0.5,
                             "Low": np.arange(1.0, 80.0) - 0.5}, index=pd.bdate_range("2026-09-01", periods=79))
        ind = ac.indicadores(sube)
        ok(abs(ind["rsi"].iloc[-1] - 100) < 1e-9 and abs(ind["sma_50"].iloc[-1] - np.arange(30.0, 80.0).mean()) < 1e-9,
           "fidelidad: RSI de una serie que solo sube = 100 y media de 50 sesiones exacta")
        e = {"fecha": str(sube.index[-1].date()), "rating": "Buy", "trader": "**Entry Price**: 150\n**Stop Loss**: 160",
             "pm": "**Price Target**: 70"}
        res = {x["campo"]: x["veredicto"] for x in ac.comprobar_precios(e, sube)}
        ok(res == {"entrada (Trader)": "errónea", "stop (Trader)": "errónea", "objetivo (PM)": "errónea"},
           "fidelidad: entrada lejos del cierre, stop por encima en una compra y objetivo por debajo = erróneas")

        # 7) Diario solo-añadir y motivo obligatorio
        diario = t / "diario.csv"
        diario.write_text("fecha,hora,valor,decision,rating_pm,accion,motivo\n"
                          "2027-01-05,18:40,NVDA,Buy,Overweight,aprueba,\n"
                          "2027-01-05,18:45,ORCL,Hold,Hold,aprueba,\n"
                          "2027-01-05,19:10,NVDA,Overweight,Overweight,aprueba,me equivoqué de fila\n", encoding="utf-8")
        salida = io.StringIO()
        with redirect_stdout(salida):
            h = leer_humano(str(diario))
        ok(len(h) == 2 and h.set_index("valor").loc["NVDA", "decision"] == "Overweight" and "corregidas" in salida.getvalue(),
           "diario: una fila incoherente corregida con otra posterior no bloquea; cuenta la última")
        ok("sin motivo" in salida.getvalue(), "diario: avisa de las aprobaciones sin motivo")
        roturas = cb.c3c_motivo(h, pd.Timestamp("2027-01-01"), pd.Timestamp("2027-01-31"))
        ok(len(roturas) == 1 and "ORCL" in str(roturas[0]), "conciliación C3c: la aprobación sin motivo es una excepción")

        # 8) PSI y su contraste
        clases = ["SS", "S", "H", "B", "SB"]
        a = rng.choice(clases, 40, p=[.05, .15, .4, .3, .1])
        b = rng.choice(clases, 50, p=[.05, .15, .4, .3, .1])
        c_ = rng.choice(clases, 50, p=[.4, .4, .1, .05, .05])
        ok(es.psi(a, a, clases=clases) == 0.0, "PSI: cero frente a sí misma")
        ok(es.contraste_psi(a, b, np.random.default_rng(1), clases=clases, n=499)["p"] > 0.05
           and es.contraste_psi(a, c_, np.random.default_rng(1), clases=clases, n=499)["p"] < 0.01,
           "PSI: con pocas decisiones el azar no da alarma y un cambio real sí")

        # 8b) Configuración nueva (Sonnet 5.5 y Haiku 5.5): una llamada sin temperatura no es un fallo si no se fija
        cfg_n = escribir_config(t / "nueva.env", NUEVA)
        gob_n, llam_n = t / "gobierno_nueva", t / "llamadas_nueva"
        callar(im.main, ["--carpeta", str(gob_n), "--config", str(cfg_n), "--tradingagents", str(ta), "fichas"])
        for v in ("NVDA", "ORCL"):
            registro(llam_n, v, "2027-01-05", modelos=("claude-haiku-5-5", "claude-sonnet-5-5-20260928"),
                     ajustes=AJUSTES_NUEVOS, temperatura=None)
        callar(im.main, ["--carpeta", str(gob_n), "--config", str(cfg_n), "--tradingagents", str(ta), "comprobar",
                         "--llamadas", str(llam_n), "--fecha", "2027-01-05"])
        comp = json.loads((gob_n / "inventario" / "comprobaciones" / "2027-01-05.json").read_text(encoding="utf-8"))
        ok(comp["coincide"], "inventario (Sonnet 5.5 y Haiku 5.5): llamadas sin temperatura y versión fechada del modelo, "
           "sin diferencias" + ("" if comp["coincide"] else f": {comp['registro'][:2]}"))
        registro(llam_n, "AMD", "2027-01-06", modelos=("claude-opus-5-5",), ajustes=AJUSTES_NUEVOS, temperatura=None)
        callar(im.main, ["--carpeta", str(gob_n), "--config", str(cfg_n), "--tradingagents", str(ta), "comprobar",
                         "--llamadas", str(llam_n), "--fecha", "2027-01-06"])
        comp = json.loads((gob_n / "inventario" / "comprobaciones" / "2027-01-06.json").read_text(encoding="utf-8"))
        ok(not comp["coincide"] and any("claude-opus-5-5" in x for x in comp["registro"]),
           "inventario (Sonnet 5.5 y Haiku 5.5): detecta que contestó otro modelo (Opus 5.5, más caro)")

        # 9) Supervisión en la auditoría (LoD3)
        vm = t / "vm"
        (vm / "intercambio" / "diario").mkdir(parents=True)
        (vm / "fo" / "limites" / "cortacircuitos").mkdir(parents=True)
        dpath = vm / "intercambio" / "diario" / "diario_decisiones.csv"
        lpath = vm / "fo" / "limites" / "cortacircuitos" / "rentabilidades_con_y_sin.csv"
        dpath.write_text("fecha,hora,valor,decision,rating_pm,accion,motivo\n", encoding="utf-8")
        aud = t / "lod3"
        noches = ["2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08"]
        for i, noche in enumerate(noches):
            with dpath.open("a", encoding="utf-8") as fh:
                if noche == "2027-01-06":
                    fh.write("".join(f"2027-01-06,18:00,{v},Buy,Buy,aprueba,ok\n" for v in ("NVDA", "AMD", "ORCL")))
                if noche == "2027-01-08":
                    fh.write("2027-01-04,18:00,QNC,Hold,Hold,aprueba,anotada tarde\n2027-01-08,18:00,INTC,Hold,Hold,rechaza,\n")
            if noche != "2027-01-07":                                 # la noche del 7 los límites no corren
                lpath.write_text(f"fecha,r\n{noche},0.0\n", encoding="utf-8")
            # el eslabón se hace a la mañana siguiente (rutina de mañana, martes a sábado) y cubre esa noche
            manana = (datetime.fromisoformat(noche) + timedelta(days=1)).date().isoformat()
            callar(a3.main, ["cadena", "--raiz", str(vm), "--carpeta", str(aud), "--momento", f"{manana}T06:50:00Z"])
        H = callar(a3.supervision, type("A", (), {"raiz": str(vm), "carpeta": str(aud), "inicio": "2027-01-01",
                                                   "fin": "2027-01-31"})())
        textos = [x["Hallazgo"] for x in H]
        ok(any("aprobación en bloque" in x for x in textos), "LoD3: detecta la aprobación en bloque")
        ok(any("sin motivo" in x for x in textos), "LoD3: detecta la decisión sin motivo")
        ok(any("a posteriori" in x for x in textos), "LoD3: detecta la fila anotada días después (por el tamaño del diario)")
        ok(any("no se recalcularon" in x and "2027-01-07" in h_["Evidencia"] for h_ in H for x in [h_["Hallazgo"]]),
           "LoD3: detecta la noche en que los límites no corrieron")

    print(f"\n{len(fallos)} fallos")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
