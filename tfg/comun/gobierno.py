"""
Gobierno del riesgo de modelo: configuración fijada de los agentes, registro de llamadas y estado de parada.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Validación independiente (define qué configuración es la validada y cuándo se para)
Cuándo corre: se importa (antes_de_ejecutar.py, inventario_modelos.py, seguimiento_modelos.py, parada.py)
Lee: api_key/configuracion_agentes.env, los registros de llamadas de TradingAgents, el estado de parada de la LoD2
Escribe: nada

  - leer_configuracion: los ajustes fijados de los agentes (modelo de cada nivel, temperatura, reintentos, rondas…)
    de un archivo KEY=valor sin claves, sellado por la LoD2.
  - problemas_configuracion / avisos_configuracion: la regla de la temperatura (con modelos que la admiten, 0 y la
    versión de la API que la deja pasar; con los que no, vacía) y la del esfuerzo de razonamiento (fijado de forma
    explícita en los modelos que razonan siempre), además de precios y topes de gasto.
  - comprobar_entorno / comprobar_registro: los ajustes fijados frente al entorno del proceso que lanza los agentes,
    frente a lo que registró cada ejecución (run_settings y modelo que devolvió la API) y frente a la temperatura
    que llevó de verdad cada llamada.
  - leer_llamadas / resumen_llamadas: los registros JSONL de cada ejecución (parche de TradingAgents): llamadas,
    errores, tokens, modelos y segundos por valor y día.
  - leer_parada: el estado que deja la LoD2 cada noche (parar o no, y por qué).
  - coste: coste de una ejecución, con los precios fijados por modelo (api_key/coste.py, la única forma).
  - crear_mensaje: la única forma en que las herramientas de la LoD2 llaman al modelo (MODELO_LOD2, sin temperatura
    en los modelos que no la admiten y con el esfuerzo fijado).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

import api_key.coste as ct

CONFIG_AGENTES = Path(__file__).resolve().parents[2] / "api_key" / "configuracion_agentes.env"
PENDIENTE = "RELLENAR"
# Herramientas de la LoD2 que llaman a un modelo (extractor de cifras, clasificadores): un modelo distinto del que
# escribe los informes de los analistas (el nivel rápido de los agentes, Haiku 5.5). Sonnet 5.5 no admite temperatura:
# se fija el esfuerzo («low») y la estabilidad de su lectura se mide (la caché de respuestas evita repetir llamadas).
MODELO_LOD2 = "claude-sonnet-5-5"
TEMPERATURA_LOD2 = None
ESFUERZO_LOD2 = "low"
MIN_TOKENS_CON_RAZONAMIENTO = 1024    # los modelos que razonan siempre necesitan sitio para pensar y contestar
# Ajustes que tienen que coincidir entre lo fijado, el entorno y lo registrado (clave del entorno → run_settings)
COMPARADOS = {
    "TRADINGAGENTS_LLM_PROVIDER": "llm_provider",
    "TRADINGAGENTS_DEEP_THINK_LLM": "deep_think_llm",
    "TRADINGAGENTS_QUICK_THINK_LLM": "quick_think_llm",
    "TRADINGAGENTS_TEMPERATURE": "temperature",
    "TRADINGAGENTS_MAX_TOKENS": "max_tokens",
    "TRADINGAGENTS_LLM_MAX_RETRIES": "llm_max_retries",
    "TRADINGAGENTS_ANTHROPIC_EFFORT": "anthropic_effort",
    "TRADINGAGENTS_ANTHROPIC_API_VERSION": "anthropic_api_version",
    "TRADINGAGENTS_MAX_DEBATE_ROUNDS": "max_debate_rounds",
    "TRADINGAGENTS_MAX_RISK_ROUNDS": "max_risk_discuss_rounds",
    "TRADINGAGENTS_OUTPUT_LANGUAGE": "output_language",
}
OBLIGATORIOS = ("TRADINGAGENTS_LLM_PROVIDER", "TRADINGAGENTS_DEEP_THINK_LLM", "TRADINGAGENTS_QUICK_THINK_LLM",
                "TRADINGAGENTS_CALL_LOG_DIR", "TRADINGAGENTS_MAX_TOKENS", "TFG_PRECIOS_USD_MTOK",
                "TFG_TOPE_DIARIO_USD", "TFG_TOPE_DIARIO_PRUEBAS_USD", "TFG_TOPE_MENSUAL_USD", "TFG_RAIZ_PRUEBAS")
ESFUERZOS = ("low", "medium", "high")
# Ajustes incompatibles con una temperatura fijada: con el razonamiento extendido la API solo acepta temperatura 1
INCOMPATIBLES_CON_TEMPERATURA = ("TRADINGAGENTS_ANTHROPIC_EFFORT",)
VERSION_API_CON_TEMPERATURA = "2023-06-01"     # la 2026-10-21 rechaza temperature, top_p y top_k en todos los modelos
_CLAUDE = re.compile(r"^claude-(?:(?P<familia>opus|sonnet|haiku|fable|mythos)-(?P<may>\d+)(?:-(?P<men>\d{1,2}))?"
                     r"|(?P<may3>\d+)(?:-(?P<men3>\d{1,2}))?-(?:opus|sonnet|haiku))(?:-\d{8})?(?:-preview)?$")


def leer_configuracion(ruta: str | Path) -> dict[str, str]:
    """KEY=valor por línea; ignora comentarios (#) y líneas vacías; quita comillas."""
    out = {}
    for linea in Path(ruta).read_text(encoding="utf-8").splitlines():
        linea = linea.split(" #")[0].strip() if not linea.strip().startswith("#") else ""
        if not linea or "=" not in linea:
            continue
        k, v = linea.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _igual(a, b) -> bool:
    """Igualdad de ajustes escritos de distinta forma ('0.2' y 0.2, '1' y 1, vacío y None)."""
    va = None if a in (None, "", "None") else a
    vb = None if b in (None, "", "None") else b
    if va is None or vb is None:
        return va is None and vb is None
    try:
        return float(va) == float(vb)
    except (TypeError, ValueError):
        return str(va).strip().lower() == str(vb).strip().lower()


def acepta_temperatura(modelo: str, proveedor: str = "anthropic") -> bool | None:
    """¿Admite el modelo una temperatura distinta de 1? Claude 4.6 y anteriores, sí (con la versión de la API
    2023-06-01); Claude 4.7 y posteriores, y los modelos Mythos, no (error 400 con cualquier versión). None si no se
    puede saber (otro proveedor o un identificador que no sigue el formato de Anthropic)."""
    if str(proveedor).lower() != "anthropic":
        return None
    if str(modelo).strip().lower().startswith("claude-mythos"):
        return False
    m = _CLAUDE.match(str(modelo).strip().lower())
    if not m:
        return None
    if m.group("familia") == "mythos":
        return False
    may = int(m.group("may") or m.group("may3"))
    men = int(m.group("men") or m.group("men3") or 0)
    return (may, men) <= (4, 6)


def _temperatura(fijada: dict[str, str]) -> float | None:
    v = fijada.get("TRADINGAGENTS_TEMPERATURE", "")
    return None if v in ("", "None") else float(v)


def razona_siempre(modelo: str, proveedor: str = "anthropic") -> bool | None:
    """¿Razona el modelo siempre de forma adaptativa, con un esfuerzo por defecto que cambia de un modelo a otro?
    Claude 4.7 y posteriores, sí (la API no admite temperatura y el esfuerzo es la única palanca). None si no se sabe."""
    a = acepta_temperatura(modelo, proveedor)
    return None if a is None else not a


def problemas_configuracion(fijada: dict[str, str]) -> list[str]:
    """Lo que impide usar la configuración fijada:
      - claves que faltan o sin rellenar;
      - temperatura: con modelos que la admiten, fijada entre 0 y 1 con la versión de la API que la deja pasar
        (2023-06-01) y sin esfuerzo de razonamiento; con un modelo que no la admite, vacía (si no, un 400 en cada
        llamada);
      - esfuerzo: con modelos que razonan siempre, fijado (low, medium o high), porque su valor por defecto cambia de
        un modelo a otro y es lo que más mueve el coste;
      - precios y topes de gasto legibles, con precio para los dos modelos fijados."""
    p = [f"falta {k}" for k in OBLIGATORIOS if not fijada.get(k)]
    p += [f"{k} sin rellenar ({PENDIENTE})" for k, v in fijada.items() if v == PENDIENTE]
    try:
        t = _temperatura(fijada)
    except ValueError:
        return p + ["temperatura no numérica"]
    proveedor = fijada.get("TRADINGAGENTS_LLM_PROVIDER", "")
    modelos = [fijada.get(k, "") for k in ("TRADINGAGENTS_DEEP_THINK_LLM", "TRADINGAGENTS_QUICK_THINK_LLM")]
    modelos = [m for m in modelos if m and m != PENDIENTE]
    admite = {m: acepta_temperatura(m, proveedor) for m in modelos}
    no_admiten = [m for m, a in admite.items() if a is False]
    if t is not None:
        if no_admiten:
            p.append(f"{', '.join(no_admiten)} no {'admite' if len(no_admiten) == 1 else 'admiten'} una temperatura "
                     "(Claude 4.7 y posteriores devuelven un error 400): deja TRADINGAGENTS_TEMPERATURE vacía")
        p += [f"no sé si {m} admite temperatura (identificador desconocido)" for m, a in admite.items() if a is None]
        if not 0 <= t <= 1:
            p.append(f"temperatura fuera de 0 a 1 ({t})")
        if proveedor.lower() == "anthropic" and fijada.get("TRADINGAGENTS_ANTHROPIC_API_VERSION") != VERSION_API_CON_TEMPERATURA:
            p.append(f"con temperatura fijada, TRADINGAGENTS_ANTHROPIC_API_VERSION tiene que ser "
                     f"{VERSION_API_CON_TEMPERATURA} (la versión por defecto del SDK rechaza la temperatura)")
        p += [f"{k} anula la temperatura fijada (con razonamiento extendido la API solo acepta 1): déjalo vacío"
              for k in INCOMPATIBLES_CON_TEMPERATURA if fijada.get(k)]
    elif modelos and not no_admiten:
        p.append("falta TRADINGAGENTS_TEMPERATURE: estos modelos la admiten y el TFG la fija en 0 para que el muestreo "
                 "meta el menor ruido posible")
    if no_admiten and fijada.get("TRADINGAGENTS_ANTHROPIC_EFFORT", "").lower() not in ESFUERZOS:
        p.append(f"{', '.join(no_admiten)} razona{'n' if len(no_admiten) > 1 else ''} siempre: fija "
                 "TRADINGAGENTS_ANTHROPIC_EFFORT (low, medium o high); su valor por defecto cambia de un modelo a otro")
    try:
        precios = ct.leer_precios(fijada.get("TFG_PRECIOS_USD_MTOK", ""))
        p += [f"sin precio para {m} en TFG_PRECIOS_USD_MTOK" for m in modelos if m not in precios]
    except ValueError as exc:
        p.append(f"TFG_PRECIOS_USD_MTOK: {exc}")
    for k in ("TFG_TOPE_DIARIO_USD", "TFG_TOPE_DIARIO_PRUEBAS_USD", "TFG_TOPE_MENSUAL_USD"):
        try:
            if fijada.get(k) and float(fijada[k]) <= 0:
                p.append(f"{k} tiene que ser positivo")
        except ValueError:
            p.append(f"{k} no es un número")
    raiz_p = fijada.get("TFG_RAIZ_PRUEBAS", "")
    if raiz_p and raiz_p != PENDIENTE:
        raices = [r for r in (fijada.get("TFG_RAICES_LLAMADAS") or "").split(":") if r]
        if not any(ct._bajo(raiz_p, r) for r in raices):
            p.append("TFG_RAIZ_PRUEBAS tiene que estar dentro de una de TFG_RAICES_LLAMADAS: si no, el gasto de las "
                     "pruebas no contaría en los topes")
    return p


def avisos_configuracion(fijada: dict[str, str]) -> list[str]:
    """Limitaciones que no impiden ejecutar, para la ficha del modelo y el dictamen de adecuación."""
    proveedor = fijada.get("TRADINGAGENTS_LLM_PROVIDER", "")
    modelos = [fijada.get(k, "") for k in ("TRADINGAGENTS_DEEP_THINK_LLM", "TRADINGAGENTS_QUICK_THINK_LLM")]
    no_admiten = [m for m in modelos if m and m != PENDIENTE and acepta_temperatura(m, proveedor) is False]
    try:
        t = _temperatura(fijada)
    except ValueError:
        t = None
    if t is None and no_admiten:
        return [f"{', '.join(no_admiten)} no {'admite' if len(no_admiten) == 1 else 'admiten'} fijar la temperatura: "
                "los agentes muestrean con la de defecto y razonan con esfuerzo "
                f"{fijada.get('TRADINGAGENTS_ANTHROPIC_EFFORT') or 'sin fijar'}; el ruido de muestreo se mide con la "
                "repetibilidad y es una limitación del estudio"]
    if t is not None and fijada.get("TRADINGAGENTS_ANTHROPIC_API_VERSION") == VERSION_API_CON_TEMPERATURA:
        return [f"temperatura {t:g}: reduce el ruido de muestreo al mínimo, pero ni con 0 garantiza Anthropic respuestas "
                "idénticas (el resto se mide con la repetibilidad); depende de la versión de la API "
                f"{VERSION_API_CON_TEMPERATURA} y de modelos de Claude 4.6 o anteriores: si se retiran, cambiar de "
                "modelo obliga a dejarla vacía y a revalidar"]
    return []


def comprobar_entorno(fijada: dict[str, str], entorno: dict[str, str]) -> list[str]:
    """Diferencias entre lo fijado y el entorno del proceso (por ejemplo, un /etc/tfg/fo.env que lo pisa)."""
    claves = [k for k in fijada if k.startswith("TRADINGAGENTS_")]
    return [f"{k}: fijado {fijada[k]!r}, en el entorno {entorno.get(k)!r}" for k in claves
            if not _igual(fijada[k], entorno.get(k))]


def comprobar_registro(fijada: dict[str, str], ajustes: dict, modelos_api: list[str] | None = None,
                       temperaturas: list | None = None) -> list[str]:
    """Diferencias entre lo fijado y lo que registró una ejecución: run_settings del log de TradingAgents, los
    modelos que dijo la API en el registro de llamadas (un alias puede resolverse en otra versión) y la temperatura
    que llevó cada llamada (la prueba de que la temperatura fijada llega de verdad al modelo)."""
    out = []
    for k, rs in COMPARADOS.items():
        if k in fijada and rs in ajustes and not _igual(fijada[k], ajustes.get(rs)):
            out.append(f"{rs}: fijado {fijada[k]!r}, registrado {ajustes.get(rs)!r}")
    if modelos_api:
        validos = {fijada.get("TRADINGAGENTS_DEEP_THINK_LLM", ""), fijada.get("TRADINGAGENTS_QUICK_THINK_LLM", "")}
        alias = {m: [v for v in validos if v and str(m).startswith(v)] for m in modelos_api}
        out += [f"modelo de la API {m!r} no es ninguno de los fijados {sorted(validos)}" for m, ok in alias.items() if not ok]
    if temperaturas:
        esperada = fijada.get("TRADINGAGENTS_TEMPERATURE", "")
        distintas = sorted({str(x) for x in temperaturas if not _igual(esperada, x)})
        if distintas:
            out.append(f"temperatura enviada al modelo {', '.join(distintas)}; fijada {esperada or 'ninguna (1)'}")
    return out


def leer_llamadas(carpeta: str | Path, desde=None, hasta=None) -> pd.DataFrame:
    """Una fila por ejecución (valor y día) de los registros JSONL de llamadas: llamadas, errores, tokens, modelos,
    segundos, nodos sin respuesta y ajustes registrados. Un archivo sin línea de resumen es una ejecución cortada."""
    filas = []
    base = Path(carpeta).expanduser()
    if not base.exists():
        return pd.DataFrame()
    for ruta in sorted(base.glob("*/*.jsonl")):
        if ruta.name == "outside_runs.jsonl":
            continue
        try:
            dia = pd.Timestamp(ruta.parent.name)
        except ValueError:
            continue
        if (desde is not None and dia < pd.Timestamp(desde)) or (hasta is not None and dia > pd.Timestamp(hasta)):
            continue
        run, resumen, inicios, fines, errores, temps = {}, None, 0, 0, [], set()
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            try:
                x = json.loads(linea)
            except json.JSONDecodeError:
                continue
            ev = x.get("event")
            if ev == "run":
                run = x
            elif ev == "summary":
                resumen = x
            elif ev == "start":
                inicios += 1
                if "temperature" in (x.get("params") or {}):        # sin la clave no hay dato, no es diferencia
                    temps.add(json.dumps(x["params"]["temperature"]))
            elif ev == "end":
                fines += 1
            elif ev == "error":
                errores.append(x.get("error"))
        filas.append({"fecha": dia, "valor": run.get("ticker", ruta.stem.rsplit("_", 1)[0]), "archivo": str(ruta),
                      "completa": resumen is not None, "rating": (resumen or {}).get("rating"),
                      "llamadas": inicios, "respuestas": fines, "errores": len(errores),
                      "tipos_error": ",".join(sorted(set(filter(None, errores)))),
                      "tokens_entrada": (resumen or {}).get("input_tokens", 0),
                      "tokens_salida": (resumen or {}).get("output_tokens", 0),
                      "modelos": ",".join((resumen or {}).get("models", [])),
                      "segundos": (resumen or {}).get("seconds"), "ajustes": json.dumps(run.get("settings", {})),
                      "temperaturas": json.dumps(sorted(json.loads(t) for t in temps if json.loads(t) is not None)
                                                 + ([None] if json.dumps(None) in temps else []))})
    return pd.DataFrame(filas)


def coste(fila: pd.Series, fijada: dict[str, str]) -> float | None:
    """Coste de una ejecución (una fila de leer_llamadas) con los precios fijados por modelo, llamada a llamada
    (api_key/coste.py: la misma cuenta que usa el tope del lanzador); None si no hay precios legibles."""
    try:
        precios = ct.leer_precios(fijada.get("TFG_PRECIOS_USD_MTOK", ""))
    except ValueError:
        return None
    ruta = Path(str(fila.get("archivo", "")))
    if not ruta.is_file():
        return None
    return ct.coste_archivo(ruta, precios)["coste_usd"]


def escribir_parada(ruta: str | Path, parar: bool, motivos: list[str], avisos: list[str]) -> None:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps({"momento_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "parar": bool(parar), "motivos": motivos, "avisos": avisos},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ruta)


def leer_parada(ruta: str | Path, max_horas: float = 100.0) -> tuple[bool, list[str], list[str]]:
    """(parar, motivos, avisos). Sin archivo o con uno de más de max_horas (un fin de semana largo cabe: el lunes por la
    noche se lee el estado del sábado por la mañana), no se para: se avisa, porque un fallo de la comprobación de la
    LoD2 no debe detener el estudio."""
    ruta = Path(ruta)
    if not ruta.exists():
        return False, [], [f"no hay estado de parada de la LoD2 en {ruta}"]
    d = json.loads(ruta.read_text(encoding="utf-8"))
    edad = (datetime.now(timezone.utc) - datetime.fromisoformat(d["momento_utc"])).total_seconds() / 3600
    avisos = list(d.get("avisos", []))
    if edad > max_horas:
        return False, [], avisos + [f"el estado de parada tiene {edad:.0f} horas: la comprobación de la LoD2 de la ventana de mañana no corre"]
    return bool(d.get("parar")), list(d.get("motivos", [])), avisos


_AVISADOS: set[str] = set()


def crear_mensaje(cliente, modelo: str, temperatura: float | None = None, esfuerzo: str | None = ESFUERZO_LOD2, **kw):
    """cliente.messages.create con lo que el modelo y la API admiten, para las herramientas de la LoD2 que llaman al
    modelo (extractores y clasificadores). Una sola forma para todas:
      - temperatura None o 1 (la de defecto): no se envía (la versión 2026-10-21 de la API rechaza enviarla);
      - un modelo que no la admite (Claude 4.7 y posteriores): no se envía y se avisa una vez; se fija el esfuerzo de
        razonamiento (output_config.effort) y se deja sitio para razonar y contestar (al menos 1.024 tokens);
      - si la admite: va en extra_body con la versión 2023-06-01 (el SDK ya no la acepta como argumento).
    Devuelve (mensaje, temperatura usada). La respuesta se lee juntando los bloques de texto (los de razonamiento no
    tienen texto)."""
    t = None if temperatura is None or float(temperatura) == 1.0 else float(temperatura)
    if acepta_temperatura(modelo) is False:
        if t is not None and modelo not in _AVISADOS:
            _AVISADOS.add(modelo)
            print(f"  aviso: {modelo} no admite temperatura {t}; se usa la de defecto")
        t = None
        if esfuerzo:
            kw["extra_body"] = {**(kw.get("extra_body") or {}),
                                "output_config": {**((kw.get("extra_body") or {}).get("output_config") or {}),
                                                  "effort": esfuerzo}}
        kw["max_tokens"] = max(int(kw.get("max_tokens") or 0), MIN_TOKENS_CON_RAZONAMIENTO)
    if t is not None:
        kw["extra_body"] = {**(kw.get("extra_body") or {}), "temperature": t}
        kw["extra_headers"] = {**(kw.get("extra_headers") or {}), "anthropic-version": VERSION_API_CON_TEMPERATURA}
    return cliente.messages.create(model=modelo, **kw), (1.0 if t is None else t)
