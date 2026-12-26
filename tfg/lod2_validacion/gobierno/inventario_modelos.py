"""
Inventario de modelos y fichas: qué modelos usa el TFG, para qué, quién responde de cada uno y con qué ajustes.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2); cada ficha nombra al propietario del modelo en primera línea
Cuándo corre: fichas: al sellar (antes del 27/12/2026) y al cerrar (24/02/2027); comprobar: cada mañana de martes a sábado, en
  tfg-lod2-comprobar, antes de seguimiento_modelos.py
Lee: api_key/configuracion_agentes.env, la copia de TradingAgents (huella de cada archivo de rol,
  donde están sus instrucciones), los registros de llamadas de la noche
Escribe: gobierno/inventario/ (inventario.csv, inventario.json, fichas/*.md) y gobierno/inventario/comprobaciones/

Un modelo, en el sentido de la gestión del riesgo de modelo (SR 26-2, PRA SS1/23), es cualquier método que convierte
datos en una estimación que se usa para decidir: los agentes de lenguaje, los modelos de referencia, el motor de
riesgo, las reglas de FINSABER, las etiquetas y también los proveedores externos de ratings (Investing.com, consenso
de Yahoo) y las herramientas de la LoD2 que usan un modelo de lenguaje. Todos tienen la misma ficha («una sola forma»):
uso previsto, usos no permitidos, entradas, salidas, materialidad, propietario, validación que le aplica, puntos de la
lista de validación, limitaciones y ajustes fijados.

  fichas     escribe el inventario y, para los agentes, los ajustes fijados (modelo de cada nivel, temperatura,
             versión de la API, rondas...) y la huella SHA-256 de cada archivo de rol de TradingAgents. Es la
             referencia contra la que se compara cada noche.
  comprobar  compara con esa referencia: la configuración fijada (por si alguien la cambió sin repetir las fichas),
             la huella de cada rol en la copia de TradingAgents, y lo que registró cada ejecución de la noche
             (ajustes de run_settings, el modelo que devolvió la API y la temperatura que llevó cada llamada). Escribe las diferencias en
             comprobaciones/AAAA-MM-DD.json; seguimiento_modelos.py y parada.py las leen.

Uso:
  python -m tfg.lod2_validacion.gobierno.inventario_modelos fichas --tradingagents /srv/tfg/tradingagents --carpeta /srv/tfg/lod2/gobierno
  python -m tfg.lod2_validacion.gobierno.inventario_modelos comprobar --tradingagents /srv/tfg/tradingagents \\
      --llamadas /srv/tfg/fo/.tradingagents/llamadas --carpeta /srv/tfg/lod2/gobierno
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

import pandas as pd

import tfg.comun.gobierno as gb

CONFIG = gb.CONFIG_AGENTES

# Lista de validación de la LoD2, la misma para agentes y modelos (plan, «Gobierno y riesgo de modelo»)
PUNTOS = {
    1: "Uso previsto, alcance y materialidad",
    2: "Solidez conceptual y configuración fijada",
    3: "Datos: a fecha de decisión, completos y de calidad",
    4: "Rendimiento frente a referencias y retadores",
    5: "Estabilidad y repetibilidad",
    6: "Sensibilidad a perturbaciones e inyección de instrucciones",
    7: "Fidelidad de las cifras que cita",
    8: "Anticipación y contaminación del entrenamiento",
    9: "Supervisión humana, seguimiento y controles",
}

# Roles de TradingAgents 0.7.1: nivel del modelo y archivo con sus instrucciones
ROLES = [
    ("Market Analyst", "rápido", "tradingagents/agents/analysts/market_analyst.py", "informe técnico (indicadores de precio)"),
    ("Social Media Analyst", "rápido", "tradingagents/agents/analysts/sentiment_analyst.py", "informe de sentimiento"),
    ("News Analyst", "rápido", "tradingagents/agents/analysts/news_analyst.py", "informe de noticias y macro"),
    ("Fundamentals Analyst", "rápido", "tradingagents/agents/analysts/fundamentals_analyst.py",
     "informe fundamental con las herramientas del parche"),
    ("Bull Researcher", "rápido", "tradingagents/agents/researchers/bull_researcher.py", "argumentos alcistas"),
    ("Bear Researcher", "rápido", "tradingagents/agents/researchers/bear_researcher.py", "argumentos bajistas"),
    ("Research Manager", "profundo", "tradingagents/agents/managers/research_manager.py", "plan de inversión y rating"),
    ("Trader", "rápido", "tradingagents/agents/trader/trader.py", "propuesta (compra, mantener o venta, entrada, stop)"),
    ("Aggressive Analyst", "rápido", "tradingagents/agents/risk_mgmt/aggressive_debator.py", "debate de riesgo"),
    ("Conservative Analyst", "rápido", "tradingagents/agents/risk_mgmt/conservative_debator.py", "debate de riesgo"),
    ("Neutral Analyst", "rápido", "tradingagents/agents/risk_mgmt/neutral_debator.py", "debate de riesgo"),
    ("Portfolio Manager", "profundo", "tradingagents/agents/managers/portfolio_manager.py",
     "rating final de cinco niveles con tesis (objetivo, horizonte, pilares, invalidación, catalizadores)"),
]
COMUNES_TA = ["tradingagents/agents/schemas.py", "tradingagents/agents/tools.py", "tradingagents/agents/thesis_ledger.py",
              "tradingagents/graph/setup.py", "tradingagents/registro_llamadas.py"]

_NO_ORDENES = "enviar órdenes o actuar sin el humano (no tiene herramienta de órdenes; Trade Republic solo en lectura)"


def _modelo(mid, nombre, tipo, oficina, script, uso, entradas, salidas, materialidad, motivo, validacion, puntos,
            limitaciones, propietario, no_permitido=_NO_ORDENES, componente_de=None, evaluable=True) -> dict:
    return {"id": mid, "nombre": nombre, "tipo": tipo, "componente_de": componente_de, "oficina_linea": oficina,
            "propietario": propietario, "script": script, "uso_previsto": uso, "usos_no_permitidos": no_permitido,
            "entradas": entradas, "salidas": salidas, "materialidad": materialidad, "motivo_materialidad": motivo,
            "validacion": validacion, "puntos": list(puntos), "limitaciones": limitaciones, "evaluable": evaluable}


def inventario() -> list[dict]:
    fo, bo, mo, v = "Front Office · LoD1", "Back Office · LoD1", "Middle Office · LoD2", "Validación · LoD2"
    m = [
        _modelo("M01", "Sistema multiagente (rating del Portfolio Manager)", "LLM agéntico", fo,
                "TradingAgents v0.7.1 + refuerzo_fundamental.patch",
                "Recomendación diaria de cinco niveles por valor, con tesis, para que la lea el humano, que decide y "
                "opera a mano; es la fuente principal del estudio (H1 a H8)",
                "precios, indicadores, noticias, redes, SEC/EDGAR, Yahoo, memoria y tesis en curso",
                "rating final (Buy … Sell) y campos de tesis", "Alta",
                "su rating es la recomendación que recibe el humano y la variable principal del estudio",
                "robustez (repetibilidad, K según el coste medido, regla del §7), sensibilidad_agentes, auditoria_cifras (fundamental y mercado), "
                "control_anticipacion, contrastes_principales, rendimiento_fuentes, humano_en_el_bucle, seguimiento",
                range(1, 10),
                "no determinista: Haiku 5.5 y Sonnet 5.5 no admiten temperatura (esfuerzo fijado en low, ruido medido con la "
                "repetibilidad); sin backtest anterior a la fecha de corte del modelo (junio de 2026); datos de "
                "noticias y de Yahoo sin fecha de publicación exacta; una sola persona en todas las líneas", "Front Office (tfg-fo)"),
    ]
    for i, (rol, nivel, archivo, salida) in enumerate(ROLES, 2):
        m.append(_modelo(f"M{i:02d}", f"Agente {rol}", "LLM (componente)", fo, archivo,
                         f"componente del sistema multiagente: {salida}", "lo que le pasa el grafo", salida,
                         "Alta" if rol in ("Portfolio Manager", "Research Manager", "Trader") else "Media",
                         "influye en el rating final a través del grafo", "la del sistema (M01)", range(1, 10),
                         "las del sistema", "Front Office (tfg-fo)", componente_de="M01", evaluable=False))
        m[-1]["nivel"] = nivel
        m[-1]["archivo_rol"] = archivo
    n = len(m) + 1
    ref = [("Siempre Hold", "suelo sin información (mejor clase fija esperada)"),
           ("Siempre Overweight", "suelo sin información"),
           ("SMA 10/20 (5 niveles)", "H1a: cruce de medias graduado por su intensidad"),
           ("ARIMA(5,1,0) (5 niveles)", "H1b: previsión de 16 sesiones con coeficientes congelados"),
           ("Regresión logística", "H1c: 22 rasgos de precio y volumen (Alpha158), clase de Trading-R1"),
           ("Boosting de árboles", "exploratorio: mismos rasgos y objetivo"),
           ("Momentum 12-1", "exploratorio: rendimiento de t−252 a t−21 entre su volatilidad")]
    for nombre, uso in ref:
        m.append(_modelo(f"M{n:02d}", nombre, "Estadístico de referencia", fo, "lod1_front_office/modelos_referencia.py",
                         f"Referencia frente a la que se mide a los agentes ({uso}), en sombra",
                         "precios y volumen hasta el cierre de la decisión", "rating de cinco niveles",
                         "Media", "decide si el rendimiento de los agentes es mejor que una regla sencilla (H1)",
                         "validacion_lod2 (bloque de modelos, sin anticipación), rendimiento_fuentes, contrastes",
                         (1, 2, 3, 4, 5, 8, 9), "calibrado antes de 2027 y congelado; sin reentrenar en enero",
                         "Front Office (tfg-fo)", no_permitido="mostrarse al humano en enero o reentrenarse"))
        n += 1
    otros = [
        ("Motor de riesgo (VaR y ES, ocho métodos)", "Estadístico de riesgo", mo, "lod2_middle_office/motor_riesgo.py",
         "VaR y ES a un día de cada cartera del libro, en sombra; backtesting y alertas de la cartera real",
         "libro de carteras y precios", "VaR 95/97,5/99 % y ES 97,5 %", "Media",
         "mide el riesgo de las carteras del estudio; no decide nada en enero",
         "validacion_lod2 (bloques A, B, C, D y E), backtesting_var", (1, 2, 3, 4, 9),
         "pocas sesiones en enero para el backtesting; GARCH-EVT solo como retador", "Middle Office (tfg-mo)"),
        ("Reglas de FINSABER (siete estrategias)", "Regla técnica", "Común", "comun/estrategias.py",
         "Escalera de referencias de H1", "precios", "señal y rating", "Baja", "referencia, no decide",
         "escalera_referencias, referencias_finsaber", (1, 2, 3, 4), "reglas fijas de la literatura", "Validación (tfg-lod2)"),
        ("Etiqueta de Trading-R1 (puntuación)", "Regla de medida", "Común", "comun/etiquetado.py",
         "Puntuar todas las fuentes con la misma etiqueta (3, 7 y 15 sesiones)", "precios posteriores",
         "clase de cinco niveles y recompensa", "Alta", "de ella dependen todas las hipótesis",
         "validacion_lod2 (bloque A), potencia", (1, 2, 3, 9), "una sola definición de acierto", "Validación (tfg-lod2)"),
        ("Límites de primera línea (cortacircuitos y riesgo por operación)", "Regla de control", fo,
         "lod1_front_office/limites.py", "Medir en sombra cuándo se habría detenido el riesgo",
         "libro de carteras, propuestas del Trader, precios", "disparos y sesiones detenidas", "Media",
         "control de primera línea del estudio", "pruebas_limites (fallos sembrados), calibración", (1, 2, 3, 9),
         "en sombra: no cambian las decisiones en enero", "Front Office (tfg-fo)"),
        ("Costes según liquidez", "Estadístico de costes", mo, "lod2_middle_office/costes_liquidez.py",
         "Coste de ejecución de cada cartera", "volumen, horquilla estimada", "coste por orden", "Baja",
         "ajusta rentabilidades, no decide", "validacion_lod2", (1, 2, 3), "horquilla estimada, no observada",
         "Middle Office (tfg-mo)"),
        ("Atribución por factores", "Estadístico", mo, "lod2_middle_office/atribucion_factores.py",
         "Explicar las rentabilidades por factores", "rentabilidades del libro", "betas y alfa", "Baja",
         "explicativo", "validacion_lod2 (bloque F)", (1, 2, 3), "pocas sesiones", "Middle Office (tfg-mo)"),
        ("Resumen técnico de Investing.com", "Proveedor externo", "Externo (lo anota el humano)", "diario de decisiones",
         "Fuente de comparación (H3) y entrada del humano", "la anota el humano", "rating de cinco niveles", "Media",
         "fuente comparada y vista por el humano", "replica_investing, rendimiento_fuentes", (1, 3, 4),
         "método del proveedor no documentado del todo; caja negra", "Humano (anotación)",
         "tratarse como validado por la LoD2"),
        ("Consenso de analistas de Yahoo", "Proveedor externo", bo, "lod1_back_office/consenso_yahoo.py",
         "Fuente de comparación, en sombra", "captura diaria", "rating de consenso", "Baja", "comparación",
         "rendimiento_fuentes", (1, 3, 4), "revisiones sin fecha exacta", "Back Office (tfg-bo)",
         "tratarse como validado por la LoD2"),
        ("Extractor de cifras (auditoria_cifras)", "LLM de validación", v, "lod2_validacion/agentes/auditoria_cifras.py",
         "Sacar las cifras de los informes para verificarlas con código", "informes de los analistas",
         "cifras en formato fijo", "Baja", "herramienta de la LoD2; su precisión se revisa a mano (revisar)",
         "muestra revisada a mano", (1, 2, 5, 7), "puede leer mal una cifra; se mide con la muestra",
         "Validación (tfg-lod2)", "juzgar si una cifra es correcta (eso lo hace el código)"),
        ("Clasificador de posturas (desacuerdo_analistas)", "LLM de validación", v,
         "lod2_validacion/agentes/desacuerdo_analistas.py", "Leer la postura de cada analista", "informes",
         "postura y confianza", "Baja", "análisis secundario", "concordancia con reglas", (1, 2, 5),
         "clasificación con un modelo de lenguaje", "Validación (tfg-lod2)", "decidir nada en enero"),
    ]
    for nombre, tipo, ofi, script, uso, ent, sal, mat, mot, val, pts, lim, prop, *resto in otros:
        m.append(_modelo(f"M{n:02d}", nombre, tipo, ofi, script, uso, ent, sal, mat, mot, val, pts, lim, prop,
                         **({"no_permitido": resto[0]} if resto else {})))
        n += 1
    return m


def huella(ruta: Path) -> str | None:
    return hashlib.sha256(ruta.read_bytes()).hexdigest() if ruta.is_file() else None


def ajustes_llm(fijada: dict[str, str], nivel: str | None = None) -> dict:
    claves = {"proveedor": "TRADINGAGENTS_LLM_PROVIDER", "temperatura": "TRADINGAGENTS_TEMPERATURE",
              "version_api": "TRADINGAGENTS_ANTHROPIC_API_VERSION",
              "rondas_debate": "TRADINGAGENTS_MAX_DEBATE_ROUNDS", "rondas_riesgo": "TRADINGAGENTS_MAX_RISK_ROUNDS",
              "reintentos": "TRADINGAGENTS_LLM_MAX_RETRIES", "esfuerzo": "TRADINGAGENTS_ANTHROPIC_EFFORT",
              "max_tokens": "TRADINGAGENTS_MAX_TOKENS", "idioma": "TRADINGAGENTS_OUTPUT_LANGUAGE"}
    a = {k: fijada.get(v) or None for k, v in claves.items()}
    if nivel == "profundo":
        a["modelo"] = fijada.get("TRADINGAGENTS_DEEP_THINK_LLM")
    elif nivel == "rápido":
        a["modelo"] = fijada.get("TRADINGAGENTS_QUICK_THINK_LLM")
    else:
        a["modelo_profundo"] = fijada.get("TRADINGAGENTS_DEEP_THINK_LLM")
        a["modelo_rapido"] = fijada.get("TRADINGAGENTS_QUICK_THINK_LLM")
    return a


def fichas(args) -> int:
    fijada = gb.leer_configuracion(args.config)
    ta = Path(args.tradingagents).expanduser() if args.tradingagents else None
    modelos = inventario()
    for x in modelos:
        if x["tipo"].startswith("LLM") and x["id"] != "M01" and x.get("componente_de") is None:
            continue
        if x["id"] == "M01":
            x["ajustes"] = ajustes_llm(fijada)
            x["huellas"] = {f: huella(ta / f) for f in COMUNES_TA} if ta else {}
        elif x.get("componente_de") == "M01":
            x["ajustes"] = ajustes_llm(fijada, x["nivel"])
            x["huellas"] = {x["archivo_rol"]: huella(ta / x["archivo_rol"])} if ta else {}
    problemas, avisos = gb.problemas_configuracion(fijada), gb.avisos_configuracion(fijada)
    carpeta = Path(args.carpeta) / "inventario"
    (carpeta / "fichas").mkdir(parents=True, exist_ok=True)
    ref = {"fecha": date.today().isoformat(), "configuracion": fijada,
           "huella_configuracion": huella(Path(args.config)), "problemas_configuracion": problemas,
           "avisos_configuracion": avisos, "tradingagents": str(ta) if ta else None, "modelos": modelos}
    (carpeta / "inventario.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    pd.DataFrame([{k: (", ".join(map(str, v)) if isinstance(v, list) else v) for k, v in x.items()
                   if k not in ("ajustes", "huellas")} for x in modelos]).to_csv(carpeta / "inventario.csv", index=False)
    for x in modelos:
        L = [f"# {x['id']} · {x['nombre']}\n",
             "| Campo | Valor |", "|---|---|"]
        for k, etiqueta in [("tipo", "Tipo"), ("componente_de", "Componente de"), ("oficina_linea", "Oficina y línea"),
                            ("propietario", "Propietario"), ("script", "Código"), ("uso_previsto", "Uso previsto"),
                            ("usos_no_permitidos", "Usos no permitidos"), ("entradas", "Entradas"),
                            ("salidas", "Salidas"), ("materialidad", "Materialidad"),
                            ("motivo_materialidad", "Por qué"), ("validacion", "Validación"),
                            ("limitaciones", "Limitaciones conocidas")]:
            if x.get(k):
                L.append(f"| {etiqueta} | {str(x[k]).replace('|', '/')} |")
        L.append("| Puntos de la lista | " + "; ".join(f"{p}. {PUNTOS[p]}" for p in x["puntos"]) + " |")
        if x.get("ajustes"):
            L += ["\n## Ajustes fijados\n", "| Ajuste | Valor |", "|---|---|"]
            L += [f"| {k} | {v if v is not None else '—'} |" for k, v in x["ajustes"].items()]
        if x.get("huellas"):
            L += ["\n## Huellas (SHA-256)\n", "| Archivo | Huella |", "|---|---|"]
            L += [f"| {k} | {(v or 'no encontrado')[:16]}… |" for k, v in x["huellas"].items()]
        if x["id"] == "M01" and (problemas or avisos):
            L += ["\n## Configuración\n"] + [f"- Problema: {p}" for p in problemas] + [f"- Limitación: {a}" for a in avisos]
        (carpeta / "fichas" / f"{x['id']}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Inventario: {len(modelos)} modelos ({sum(x['evaluable'] for x in modelos)} con dictamen propio) → {carpeta}")
    for p in problemas:
        print(f"  problema de configuración: {p}")
    return 0


def comparar(ref: dict, fijada: dict[str, str], huellas_ahora: dict[str, str | None],
             llamadas: pd.DataFrame) -> dict:
    """Diferencias frente a la referencia de las fichas. Cada lista vacía significa que coincide."""
    dif_config = [f"{k}: en las fichas {v!r}, ahora {fijada.get(k)!r}" for k, v in ref["configuracion"].items()
                  if not gb._igual(v, fijada.get(k))]
    dif_config += [f"{k}: nueva en la configuración ({fijada[k]!r})" for k in fijada if k not in ref["configuracion"]]
    dif_huellas = []
    for x in ref["modelos"]:
        for f, h in (x.get("huellas") or {}).items():
            if f in huellas_ahora and huellas_ahora[f] != h:
                dif_huellas.append(f"{x['nombre']}: {f} ha cambiado")
    dif_registro, sin_registro = [], []
    for _, fila in llamadas.iterrows():
        try:
            ajustes = json.loads(fila.get("ajustes") or "{}")
        except (TypeError, json.JSONDecodeError):
            ajustes = {}
        modelos_api = [m for m in str(fila.get("modelos") or "").split(",") if m]
        try:
            temps = json.loads(fila.get("temperaturas") or "[]")
        except (TypeError, json.JSONDecodeError):
            temps = []
        d = gb.comprobar_registro(fijada, ajustes, modelos_api, temps)
        if not ajustes:
            sin_registro.append(f"{fila['valor']}: la ejecución no registró sus ajustes")
        dif_registro += [f"{fila['valor']} {pd.Timestamp(fila['fecha']).date()}: {x}" for x in d]
    return {"configuracion": dif_config, "huellas": dif_huellas, "registro": dif_registro, "sin_registro": sin_registro}


def comprobar(args) -> int:
    carpeta = Path(args.carpeta) / "inventario"
    ruta_ref = carpeta / "inventario.json"
    if not ruta_ref.is_file():
        print(f"  aviso: no hay fichas en {ruta_ref}; ejecuta antes «fichas»")
        return 0
    ref = json.loads(ruta_ref.read_text(encoding="utf-8"))
    fijada = gb.leer_configuracion(args.config)
    ta = Path(args.tradingagents).expanduser() if args.tradingagents else None
    archivos = {f for x in ref["modelos"] for f in (x.get("huellas") or {})}
    huellas_ahora = {f: huella(ta / f) for f in archivos} if ta else {}
    dia = args.fecha or date.today().isoformat()
    llamadas = gb.leer_llamadas(args.llamadas, dia, dia) if args.llamadas else pd.DataFrame()
    res = comparar(ref, fijada, huellas_ahora, llamadas)
    res.update({"fecha": dia, "ejecuciones": len(llamadas), "fichas_del": ref["fecha"],
                "coincide": not any(res[k] for k in ("configuracion", "huellas", "registro"))})
    sal = carpeta / "comprobaciones"
    sal.mkdir(parents=True, exist_ok=True)
    (sal / f"{dia}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Inventario {dia}: " + ("coincide con las fichas" if res["coincide"] else "DIFERENCIAS con las fichas"))
    for k in ("configuracion", "huellas", "registro", "sin_registro"):
        for x in res[k]:
            print(f"  {k}: {x}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Inventario de modelos y fichas")
    ap.add_argument("--carpeta", default="gobierno")
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--tradingagents", help="copia de trabajo de TradingAgents con el parche")
    sub = ap.add_subparsers(dest="paso", required=True)
    sub.add_parser("fichas")
    c = sub.add_parser("comprobar")
    c.add_argument("--llamadas", help="carpeta de registros de llamadas (TRADINGAGENTS_CALL_LOG_DIR)")
    c.add_argument("--fecha", help="día que se comprueba (por defecto, hoy)")
    args = ap.parse_args(argv)
    return fichas(args) if args.paso == "fichas" else comprobar(args)


if __name__ == "__main__":
    raise SystemExit(main())
