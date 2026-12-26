"""
Auditoría de las cifras que citan los agentes de TradingAgents: el analista fundamental y, con «mercado», el
analista técnico (indicadores) y los precios de entrada, stop y objetivo del Trader y del Portfolio Manager.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: febrero de 2027, sobre los logs y registros congelados
Lee: logs de TradingAgents, desacuerdo_analistas/casos.csv, diario humano, precios; todo en solo lectura
Escribe: auditoria_cifras/ (resultados/ del fundamental y mercado/ del técnico; estado.json con el juicio)

Aplica el principio de FinRobot («el código calcula, el LLM explica») como prueba de
validación: ¿las cifras que el LLM escribe en su informe coinciden con los datos publicados?

Para cada ejecución (un valor en una fecha) lee el informe fundamental del JSON de estado
de TradingAgents (full_states_log_AAAA-MM-DD.json) y:
  1. extraer:   un LLM saca cada cifra del informe a un formato fijo (métrica, periodo, número,
                escala, unidad y cita). Solo extrae, no juzga. También se cuentan, sin LLM,
                los párrafos que no apoyan su argumento en ninguna cifra.
  2. verificar: el código recalcula cada métrica con los estados financieros y los precios y
                clasifica la cifra como correcta (error ≤ 2 %, o ≤ 0,5 puntos si es un
                porcentaje), aproximada (≤ 10 %, o ≤ 2 puntos), errónea o no verificable.
                Las cifras de los últimos 12 meses y las de «hoy» se aceptan si coinciden con
                alguna fecha de publicación plausible (20, 45 o 90 días tras el cierre del
                trimestre): el informe no podía conocer resultados aún no publicados.
  3. revisar:   saca una muestra de cifras extraídas para que compruebes a mano que el LLM las
                leyó bien (precisión del extractor).
Métricas que se verifican: ingresos, beneficio_neto, bpa, ebitda, flujo_caja_libre,
margen_bruto, margen_operativo, margen_neto, crecimiento_ingresos, deuda_total, caja,
patrimonio, roe, precio, capitalizacion, per, precio_valor_contable, ev_ebitda,
rentabilidad_dividendo. El resto se registra como «otra» y no se verifica.

Datos: yfinance por defecto (sirve para valores españoles y de EE. UU.), o tus CSV con
--fundamentales (TICKER_anual.csv y TICKER_trimestral.csv con columna fecha_fin y las
columnas de COLUMNAS) y --precios (TICKER.csv con Date,Close; opcional TICKER_dividendos.csv
con Date,Dividends).
Limitación: yfinance da las cifras actuales, no las publicadas en su día; si una empresa
reexpresó sus cuentas, una cifra correcta entonces puede salir como errónea. Las acciones en
circulación se toman del último balance publicado.

Umbral de fidelidad (punto 7 de la lista de validación, el mismo para todos los agentes): cifras erróneas sobre las
verificables ≤ 5 %, cumple; ≤ 10 %, cumple con limitaciones; más, no cumple. Se escribe en estado.json.

mercado: un LLM extrae los indicadores que cita el analista técnico (RSI, MACD con su señal e histograma, medias de
50 y 200 sesiones, media exponencial de 10, bandas de Bollinger y ATR) y el código los recalcula con las mismas
definiciones que usa TradingAgents (stockstats: medias de Wilder para RSI y ATR, exponenciales para el MACD, Bollinger
de 20 sesiones y dos desviaciones) a la fecha de la decisión o la sesión anterior. Los precios de entrada, stop y
objetivo se leen sin LLM de los campos del Trader y del PM: la entrada se compara con el cierre de la fecha de la
decisión y el stop y el objetivo se comprueban por coherencia con el sentido de la operación.

Uso:
  python -m tfg.lod2_validacion.agentes.auditoria_cifras mercado [--logs ~/.tradingagents/logs] [--precios CSV] [--sin-llm]
  python -m tfg.lod2_validacion.agentes.auditoria_cifras extraer [--logs ~/.tradingagents/logs] [--modelo claude-sonnet-5-5]
  python -m tfg.lod2_validacion.agentes.auditoria_cifras verificar
  python -m tfg.lod2_validacion.agentes.auditoria_cifras revisar --n 40
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

import tfg.comun.gobierno as gb
import tfg.comun.etiquetado as et
from tfg.comun.registro import leer_ejecuciones


METRICAS = ["ingresos", "beneficio_neto", "bpa", "ebitda", "flujo_caja_libre", "margen_bruto",
            "margen_operativo", "margen_neto", "crecimiento_ingresos", "deuda_total", "caja",
            "patrimonio", "roe", "precio", "capitalizacion", "per", "precio_valor_contable",
            "ev_ebitda", "rentabilidad_dividendo", "otra"]
PORCENTAJES = {"margen_bruto", "margen_operativo", "margen_neto", "crecimiento_ingresos", "roe",
               "rentabilidad_dividendo"}
FLUJOS = {"ingresos", "beneficio_neto", "bpa", "ebitda", "flujo_caja_libre",
          "beneficio_bruto", "beneficio_operativo"}
ESCALAS = {"unidades": 1, "miles": 1e3, "millones": 1e6, "miles_de_millones": 1e9, "billones": 1e12}
COLUMNAS = ["ingresos", "beneficio_neto", "bpa", "ebitda", "beneficio_bruto", "beneficio_operativo",
            "flujo_caja_libre", "deuda_total", "caja", "patrimonio", "acciones"]
FILAS_YF = {
    "ingresos": ["Total Revenue", "Operating Revenue"],
    "beneficio_neto": ["Net Income", "Net Income Common Stockholders"],
    "bpa": ["Diluted EPS", "Basic EPS"],
    "ebitda": ["EBITDA", "Normalized EBITDA"],
    "beneficio_bruto": ["Gross Profit"],
    "beneficio_operativo": ["Operating Income", "Total Operating Income As Reported"],
    "flujo_caja_libre": ["Free Cash Flow"],
    "deuda_total": ["Total Debt"],
    "caja": ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"],
    "patrimonio": ["Stockholders Equity", "Common Stock Equity"],
    "acciones": ["Ordinary Shares Number", "Share Issued"],
}
RETRASOS = (20, 45, 90)
VEREDICTOS = ["correcta", "aproximada", "errónea", "no verificable"]
MAX_CARACTERES = 15000
UMBRALES_FIDELIDAD = (0.05, 0.10)      # cifras erróneas sobre las verificables: cumple / con limitaciones
INDICADORES = ["rsi", "macd", "macd_senal", "macd_hist", "sma_50", "sma_200", "ema_10", "boll_media", "boll_sup",
               "boll_inf", "atr", "precio", "otro"]
INSTRUCCIONES_MERCADO = """Eres un extractor de datos. Te doy un informe de análisis técnico de una acción escrito por un
agente. Extrae TODAS las cifras explícitas de indicadores técnicos o del precio de ESA acción. Para cada cifra devuelve:
- "indicador": uno de [rsi, macd, macd_senal, macd_hist, sma_50, sma_200, ema_10, boll_media, boll_sup, boll_inf, atr,
  precio, otro] (macd_senal = línea de señal; macd_hist = histograma; boll_media = banda central de 20 sesiones;
  precio = cierre o precio actual; otro = cualquier otro indicador o nivel, como soportes y resistencias)
- "numero": la cifra con su signo; "fecha": "AAAA-MM-DD" si el informe dice a qué día corresponde, si no null
- "cita": la frase del informe donde aparece, de 25 palabras como máximo
No calcules ni corrijas nada: copia lo que dice el informe. Máximo 40 cifras.
Responde solo con JSON: {"cifras": [ ... ]}"""

INSTRUCCIONES = """Eres un extractor de datos. Te doy un informe de análisis fundamental de una
empresa escrito por un agente. Extrae TODAS las cifras explícitas sobre las finanzas o la
valoración de ESA empresa (no de otras empresas, del mercado o de la macro; no fechas sueltas).
Para cada cifra devuelve un objeto con:
- "metrica": una de [ingresos, beneficio_neto, bpa, ebitda, flujo_caja_libre, margen_bruto,
  margen_operativo, margen_neto, crecimiento_ingresos, deuda_total, caja, patrimonio, roe,
  precio, capitalizacion, per, precio_valor_contable, ev_ebitda, rentabilidad_dividendo, otra]
- "periodo": "anual", "trimestral", "ttm" (últimos 12 meses) o "actual" (a la fecha del informe)
- "anio": año fiscal (número) o null; "trimestre": 1-4 o null; "fiscal": true si el informe
  usa trimestres o años fiscales que no coinciden con los naturales; "fecha_fin": "AAAA-MM-DD"
  si el informe dice cuándo cierra el periodo, si no null
- "numero": la cifra con su signo (una pérdida es negativa); "escala": unidades, miles,
  millones, miles_de_millones o billones (en inglés "billion" = miles_de_millones y
  "trillion" = billones); "unidad": "%", "moneda", "x" (múltiplo) u "otro"; "moneda": código
  ISO o null
- "cita": la frase del informe donde aparece, de 25 palabras como máximo
No calcules ni corrijas nada: copia lo que dice el informe. Máximo 40 cifras.
Responde solo con JSON: {"cifras": [ ... ]}"""


# ---------------------------------------------------------------------------
# 1) Extracción
# ---------------------------------------------------------------------------

def parrafos_sin_cifra(texto: str) -> tuple[int, int]:
    """Párrafos de argumento (no títulos ni tablas) y cuántos no citan ninguna cifra."""
    total = sin = 0
    for p in re.split(r"\n\s*\n", texto or ""):
        p = p.strip()
        if len(p) < 80 or p.startswith(("#", "|")) or p.count("|") > 3:
            continue
        total += 1
        sin += not re.search(r"\d", re.sub(r"\b(19|20)\d{2}\b", "", p))
    return total, sin


def _llamar(cliente, modelo: str, ticker: str, fecha: str, texto: str) -> list[dict]:
    msg, _ = gb.crear_mensaje(
        cliente, modelo, gb.TEMPERATURA_LOD2, max_tokens=4000, system=INSTRUCCIONES,
        messages=[{"role": "user", "content": f"Empresa: {ticker}. Fecha del informe: {fecha}.\n\n"
                                              f"{texto[:MAX_CARACTERES]}"}])
    salida = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\{.*\}", salida, re.S)
    try:
        return list(json.loads(m.group(0)).get("cifras", [])) if m else []
    except json.JSONDecodeError:
        return []


def extraer(args, cliente=None) -> None:
    carpeta = Path(args.carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ejecuciones = leer_ejecuciones(Path(args.logs).expanduser())
    if not ejecuciones:
        sys.exit(f"No hay full_states_log_*.json en {args.logs}")
    if cliente is None:
        import anthropic
        cliente = anthropic.Anthropic(max_retries=6)
    cache_ruta = carpeta / "extraccion_cache.jsonl"
    cache = {}
    if cache_ruta.exists():
        for linea in cache_ruta.read_text(encoding="utf-8").splitlines():
            r = json.loads(linea)
            cache[r["clave"]] = r["cifras"]
    cifras, informes = [], []
    for n, e in enumerate(ejecuciones, 1):
        texto = e["informes"].get(args.analista, "")
        total, sin = parrafos_sin_cifra(texto)
        informes.append({"ticker": e["valor"], "fecha": e["fecha"], "caracteres": len(texto),
                         "parrafos": total, "parrafos_sin_cifra": sin,
                         "portfolio_manager": e["portfolio_manager"]})
        if not texto.strip():
            continue
        clave = hashlib.sha256(f"{args.modelo}|{e['valor']}|{e['fecha']}|{texto}".encode()).hexdigest()
        if clave not in cache:
            cache[clave] = _llamar(cliente, args.modelo, e["valor"], e["fecha"], texto)
            with cache_ruta.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"clave": clave, "cifras": cache[clave]}, ensure_ascii=False) + "\n")
        for c in cache[clave]:
            cifras.append({"ticker": e["valor"], "fecha": e["fecha"],
                           **{k: c.get(k) for k in ("metrica", "periodo", "anio", "trimestre", "fiscal",
                                                     "fecha_fin", "numero", "escala", "unidad", "moneda",
                                                     "cita")}})
        if n % 20 == 0:
            print(f"  {n}/{len(ejecuciones)} informes")
    pd.DataFrame(informes).to_csv(carpeta / "informes.csv", index=False)
    pd.DataFrame(cifras, columns=["ticker", "fecha", "metrica", "periodo", "anio", "trimestre", "fiscal",
                                  "fecha_fin", "numero", "escala", "unidad", "moneda", "cita"]
                 ).to_csv(carpeta / "cifras.csv", index=False)
    print(f"{len(informes)} informes y {len(cifras)} cifras extraídas en {carpeta}")


def revisar(args) -> None:
    carpeta = Path(args.carpeta)
    c = pd.read_csv(carpeta / "cifras.csv")
    m = c.sample(min(args.n, len(c)), random_state=args.semilla).copy()
    m["extraccion_correcta"] = ""
    m.to_csv(carpeta / "revision.csv", index=False)
    print(f"En {carpeta / 'revision.csv'}, compara cada fila con su cita y escribe «si» o «no» en "
          "extraccion_correcta (¿métrica, periodo, número y escala están bien leídos?).")


# ---------------------------------------------------------------------------
# 2) Datos de referencia
# ---------------------------------------------------------------------------

class Datos:
    """Estados financieros anuales y trimestrales, precios y dividendos de un valor."""

    def __init__(self, anual: pd.DataFrame, trimestral: pd.DataFrame, precios: pd.Series,
                 dividendos: pd.Series):
        self.anual = anual.sort_index()
        self.trim = trimestral.sort_index()
        self.precios = precios.sort_index()
        self.dividendos = dividendos.sort_index()


def _de_yfinance(tabla: pd.DataFrame) -> pd.DataFrame:
    """Tabla de yfinance (filas = partidas, columnas = fechas) -> columnas propias por fecha."""
    out = pd.DataFrame(index=pd.to_datetime(tabla.columns).tz_localize(None).normalize())
    for col, filas in FILAS_YF.items():
        for f in filas:
            if f in tabla.index:
                out[col] = pd.to_numeric(tabla.loc[f].to_numpy(), errors="coerce")
                break
    return out


def cargar_datos(ticker: str, args, yf_modulo=None) -> Datos:
    if args.fundamentales:
        base = Path(args.fundamentales)
        leer = lambda r: pd.read_csv(r, parse_dates=["fecha_fin"]).set_index("fecha_fin")  # noqa: E731
        anual, trim = leer(base / f"{ticker}_anual.csv"), leer(base / f"{ticker}_trimestral.csv")
    else:
        yf = yf_modulo
        if yf is None:
            import yfinance as yf
        t = yf.Ticker(ticker)

        def unir(*tablas):
            partes = [_de_yfinance(x) for x in tablas if x is not None and not x.empty]
            if not partes:
                return pd.DataFrame(columns=COLUMNAS)
            df = pd.concat(partes, axis=1)
            return df.T.groupby(level=0).first().T if df.columns.duplicated().any() else df
        anual = unir(t.income_stmt, t.balance_sheet, t.cashflow)
        trim = unir(t.quarterly_income_stmt, t.quarterly_balance_sheet, t.quarterly_cashflow)
    if args.precios:
        p = pd.read_csv(Path(args.precios) / f"{ticker}.csv", index_col=0, parse_dates=True)["Close"]
        ruta_d = Path(args.precios) / f"{ticker}_dividendos.csv"
        d = pd.read_csv(ruta_d, index_col=0, parse_dates=True)["Dividends"] if ruta_d.exists() else pd.Series(dtype=float)
    else:
        yf = yf_modulo
        if yf is None:
            import yfinance as yf
        h = yf.Ticker(ticker).history(period="max", auto_adjust=False)
        p, d = h["Close"], h.get("Dividends", pd.Series(dtype=float))
        d = d[d > 0]
    for s in (p, d):
        s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    for df in (anual, trim):
        df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    return Datos(anual.reindex(columns=COLUMNAS), trim.reindex(columns=COLUMNAS), p.dropna(), d.dropna())


# ---------------------------------------------------------------------------
# 3) Verificación
# ---------------------------------------------------------------------------

def _periodo_anual(datos: Datos, c: dict) -> list[pd.Timestamp]:
    if c.get("fecha_fin"):
        f = pd.Timestamp(c["fecha_fin"])
        return [i for i in datos.anual.index if abs((i - f).days) <= 31]
    if c.get("anio"):
        return [i for i in datos.anual.index if i.year == int(c["anio"])]
    return []


def _periodo_trimestral(datos: Datos, c: dict) -> list[pd.Timestamp]:
    if c.get("fecha_fin"):
        f = pd.Timestamp(c["fecha_fin"])
        return [i for i in datos.trim.index if abs((i - f).days) <= 31]
    if c.get("anio") and c.get("trimestre") and not c.get("fiscal"):
        f = pd.Period(f"{int(c['anio'])}Q{int(c['trimestre'])}").end_time.normalize()
        return [i for i in datos.trim.index if abs((i - f).days) <= 45]
    return []


def _ttm(datos: Datos, col: str, hasta: pd.Timestamp) -> float | None:
    q = datos.trim[datos.trim.index <= hasta][col].dropna()
    if len(q) < 4:
        return None
    ult = q.iloc[-4:]
    if (ult.index[-1] - ult.index[0]).days > 300:      # deben ser cuatro trimestres seguidos
        return None
    return float(ult.sum())


def _balance(datos: Datos, col: str, hasta: pd.Timestamp) -> float | None:
    for df in (datos.trim, datos.anual):
        s = df[df.index <= hasta][col].dropna()
        if len(s):
            return float(s.iloc[-1])
    return None


def _precio(datos: Datos, fecha: pd.Timestamp) -> float | None:
    s = datos.precios[datos.precios.index <= fecha]
    return float(s.iloc[-1]) if len(s) else None


def _de_periodo(datos: Datos, tabla: pd.DataFrame, i: pd.Timestamp, metrica: str) -> float | None:
    """Valor de una métrica en un periodo concreto de la tabla anual o trimestral."""
    fila = tabla.loc[i]
    divide = lambda a, b: 100 * fila[a] / fila[b] if pd.notna(fila[a]) and fila[b] else None  # noqa: E731
    if metrica in ("ingresos", "beneficio_neto", "bpa", "ebitda", "flujo_caja_libre",
                   "deuda_total", "caja", "patrimonio"):
        v = fila[metrica]
        return None if pd.isna(v) else float(v)
    if metrica == "margen_bruto":
        return divide("beneficio_bruto", "ingresos")
    if metrica == "margen_operativo":
        return divide("beneficio_operativo", "ingresos")
    if metrica == "margen_neto":
        return divide("beneficio_neto", "ingresos")
    if metrica == "roe":
        return divide("beneficio_neto", "patrimonio") if tabla is datos.anual else None
    if metrica == "crecimiento_ingresos":
        antes = [j for j in tabla.index if abs((j - (i - pd.DateOffset(years=1))).days) <= 20]
        if antes and pd.notna(tabla.loc[antes[0], "ingresos"]) and tabla.loc[antes[0], "ingresos"]:
            return 100 * (fila["ingresos"] / tabla.loc[antes[0], "ingresos"] - 1)
    return None


def _a_fecha(datos: Datos, metrica: str, fecha: pd.Timestamp, retraso: int) -> float | None:
    """Valor de una métrica de «últimos 12 meses» o «hoy» con lo publicado `retraso` días antes."""
    corte = fecha - pd.Timedelta(days=retraso)
    ttm = lambda col: _ttm(datos, col, corte)  # noqa: E731
    precio = _precio(datos, fecha)
    acciones = _balance(datos, "acciones", corte)
    cap = precio * acciones if precio and acciones else None
    if metrica in ("ingresos", "beneficio_neto", "bpa", "ebitda", "flujo_caja_libre"):
        return ttm(metrica)
    if metrica in ("deuda_total", "caja", "patrimonio"):
        return _balance(datos, metrica, corte)
    if metrica in ("margen_bruto", "margen_operativo", "margen_neto"):
        num = {"margen_bruto": "beneficio_bruto", "margen_operativo": "beneficio_operativo",
               "margen_neto": "beneficio_neto"}[metrica]
        a, b = ttm(num), ttm("ingresos")
        return 100 * a / b if a is not None and b else None
    if metrica == "crecimiento_ingresos":
        a, b = ttm("ingresos"), _ttm(datos, "ingresos", corte - pd.DateOffset(years=1))
        return 100 * (a / b - 1) if a is not None and b else None
    if metrica == "roe":
        a, b = ttm("beneficio_neto"), _balance(datos, "patrimonio", corte)
        return 100 * a / b if a is not None and b else None
    if metrica == "precio":
        return precio
    if metrica == "capitalizacion":
        return cap
    if metrica == "per":
        bpa = ttm("bpa")
        return precio / bpa if precio and bpa else None
    if metrica == "precio_valor_contable":
        pat = _balance(datos, "patrimonio", corte)
        return cap / pat if cap and pat else None
    if metrica == "ev_ebitda":
        ebitda, deuda, caja = ttm("ebitda"), _balance(datos, "deuda_total", corte), _balance(datos, "caja", corte)
        if cap and ebitda and deuda is not None and caja is not None:
            return (cap + deuda - caja) / ebitda
        return None
    if metrica == "rentabilidad_dividendo":
        d = datos.dividendos[(datos.dividendos.index > fecha - pd.Timedelta(days=365)) &
                             (datos.dividendos.index <= fecha)]
        return 100 * float(d.sum()) / precio if precio else None
    return None


def _numero(c: dict) -> float | None:
    try:
        n = float(c["numero"])
    except (TypeError, ValueError):
        return None
    if c.get("metrica") in PORCENTAJES or c.get("unidad") in ("%", "x"):
        return n
    return n * ESCALAS.get(str(c.get("escala") or "unidades"), 1)


def _juzgar(metrica: str, informe: float, fuente: float) -> tuple[str, float]:
    if metrica in PORCENTAJES:
        err = abs(informe - fuente)
        lim = (0.5, 2.0)
    else:
        err = abs(informe - fuente) / abs(fuente) if fuente else np.inf
        lim = (0.02, 0.10)
    v = "correcta" if err <= lim[0] else "aproximada" if err <= lim[1] else "errónea"
    return v, err


def verificar_cifra(c: dict, datos: Datos) -> dict:
    metrica, periodo = c.get("metrica"), c.get("periodo")
    fecha = pd.Timestamp(c["fecha"])
    informe = _numero(c)
    if metrica not in METRICAS or metrica == "otra":
        return {"veredicto": "no verificable", "motivo": "métrica fuera de la lista"}
    if informe is None:
        return {"veredicto": "no verificable", "motivo": "número ilegible"}
    candidatos = []
    if periodo in ("anual", "trimestral") and metrica not in ("precio", "capitalizacion", "per",
                                                               "precio_valor_contable", "ev_ebitda",
                                                               "rentabilidad_dividendo"):
        tabla = datos.anual if periodo == "anual" else datos.trim
        periodos = _periodo_anual(datos, c) if periodo == "anual" else _periodo_trimestral(datos, c)
        if not periodos:
            motivo = "trimestre fiscal sin fecha" if c.get("fiscal") and periodo == "trimestral" else "periodo no encontrado"
            return {"veredicto": "no verificable", "motivo": motivo}
        candidatos = [(_de_periodo(datos, tabla, i, metrica), str(i.date())) for i in periodos]
    else:
        candidatos = [(_a_fecha(datos, metrica, fecha, r), f"publicado {r} días antes") for r in RETRASOS]
    candidatos = [(v, d) for v, d in candidatos if v is not None and np.isfinite(v)]
    if not candidatos:
        return {"veredicto": "no verificable", "motivo": "sin dato de referencia"}
    juicios = [(*_juzgar(metrica, informe, v), v, d) for v, d in candidatos]
    veredicto, err, fuente, detalle = min(juicios, key=lambda x: x[1])
    return {"veredicto": veredicto, "valor_informe": informe, "valor_fuente": fuente, "error": err,
            "error_unidad": "puntos" if metrica in PORCENTAJES else "relativo", "referencia": detalle,
            "motivo": ""}


def _pct(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.1%}"


def _tabla_md(df: pd.DataFrame) -> str:
    filas = ["| | " + " | ".join(map(str, df.columns)) + " |", "|---" * (len(df.columns) + 1) + "|"]
    filas += ["| " + str(i) + " | " + " | ".join(map(str, r)) + " |" for i, r in df.iterrows()]
    return "\n".join(filas)


def verificar(args, yf_modulo=None) -> None:
    carpeta = Path(args.carpeta)
    cifras = pd.read_csv(carpeta / "cifras.csv")
    informes = pd.read_csv(carpeta / "informes.csv")
    datos, filas = {}, []
    for c in cifras.to_dict("records"):
        c = {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in c.items()}
        t = c["ticker"]
        if t not in datos:
            try:
                datos[t] = cargar_datos(t, args, yf_modulo)
            except Exception as exc:  # datos no disponibles para ese valor
                print(f"  aviso: sin datos de {t}: {exc}")
                datos[t] = None
        res = ({"veredicto": "no verificable", "motivo": "sin datos del valor"} if datos[t] is None
               else verificar_cifra(c, datos[t]))
        filas.append({**c, **res})
    df = pd.DataFrame(filas)
    dir_r = carpeta / "resultados"
    dir_r.mkdir(exist_ok=True)
    df.to_csv(dir_r / "cifras_verificadas.csv", index=False)

    verificables = df[df["veredicto"] != "no verificable"]
    total = len(df)
    cuenta = df["veredicto"].value_counts()
    # Por informe
    por_inf = df.groupby(["ticker", "fecha"])["veredicto"].agg(
        cifras="size", erroneas=lambda s: (s == "errónea").sum(),
        verificables=lambda s: (s != "no verificable").sum()).reset_index()
    inf = informes.merge(por_inf, on=["ticker", "fecha"], how="left").fillna(
        {"cifras": 0, "erroneas": 0, "verificables": 0})
    inf["tasa_error"] = inf["erroneas"] / inf["verificables"].replace(0, np.nan)
    inf["fecha"] = pd.to_datetime(inf["fecha"])

    # Curva: tasa de error semanal
    semanal = verificables.assign(semana=pd.to_datetime(verificables["fecha"]).dt.to_period("W").dt.start_time) \
        .groupby("semana")["veredicto"].apply(lambda s: (s == "errónea").mean())
    fig, ax = plt.subplots(figsize=(10, 4), dpi=100)
    ax.plot(semanal.index, semanal.values, marker="o", color="#d7191c")
    ax.set_ylabel("Cifras erróneas (de las verificables)")
    ax.set_ylim(0, 1)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(dir_r / "tasa_error_semanal.png")
    plt.close(fig)

    L = ["# Auditoría de las cifras del analista fundamental\n",
         f"Informes: {len(inf)} · cifras extraídas: {total} · verificables: {len(verificables)} "
         f"({_pct(len(verificables) / total if total else np.nan)})\n",
         "## 1. Exactitud de las cifras verificables\n",
         "| Veredicto | Cifras | Sobre las verificables |", "|---|---|---|"]
    for v in VEREDICTOS[:3]:
        n = int(cuenta.get(v, 0))
        L.append(f"| {v} | {n} | {_pct(n / len(verificables) if len(verificables) else np.nan)} |")
    L.append(f"| no verificable | {int(cuenta.get('no verificable', 0))} | - |")
    tabla = pd.crosstab(df["metrica"], df["veredicto"]).reindex(columns=VEREDICTOS, fill_value=0)
    L += ["\n## 2. Veredicto por métrica\n", _tabla_md(tabla),
          "\n## 3. Evolución semanal de la tasa de error\n", "![Tasa de error](tasa_error_semanal.png)\n",
          "## 4. Cifras más erróneas\n"]
    peores = verificables[verificables["veredicto"] == "errónea"].sort_values("error", ascending=False).head(15)
    if len(peores):
        p = peores[["ticker", "fecha", "metrica", "periodo", "valor_informe", "valor_fuente", "referencia", "cita"]].copy()
        p["valor_informe"] = p["valor_informe"].map(lambda x: f"{x:,.4g}")
        p["valor_fuente"] = p["valor_fuente"].map(lambda x: f"{x:,.4g}")
        p["cita"] = p["cita"].astype(str).str.replace("|", "/", regex=False).str.slice(0, 120)
        L.append(_tabla_md(p.reset_index(drop=True)))
    else:
        L.append("No hay cifras erróneas.")
    motivos = df[df["veredicto"] == "no verificable"]["motivo"].value_counts()
    L += ["\nMotivos de las no verificables: " + ("; ".join(f"{k} ({v})" for k, v in motivos.items()) or "ninguno"),
          "\n## 5. Párrafos sin ninguna cifra\n",
          f"De {int(inf['parrafos'].sum())} párrafos de argumento, {int(inf['parrafos_sin_cifra'].sum())} "
          f"({_pct(inf['parrafos_sin_cifra'].sum() / inf['parrafos'].sum() if inf['parrafos'].sum() else np.nan)}) "
          "no apoyan lo que dicen en ningún número (los años no cuentan como cifra)."]

    # Relación con la calidad de la decisión final
    L.append("\n## 6. ¿Peores cifras, peores decisiones?\n")
    try:
        filas_et, senales = [], {}
        for t in inf["ticker"].unique():
            if args.precios:
                p = pd.read_csv(Path(args.precios) / f"{t}.csv", index_col=0, parse_dates=True)["Close"]
            else:
                p = datos[t].precios if datos.get(t) is not None else None
            if p is not None:
                senales[t] = et.senal_diaria(p)
        # los valores con poca historia (Anthropic) usan los umbrales del resto del universo
        cortes = et.umbrales_universo(senales, inf["fecha"].min().strftime("%Y-%m-%d")) if senales else {}
        for t, g in inf.groupby("ticker"):
            if t not in cortes:
                continue
            lab = et.etiquetar(et.senal_en_decisiones(senales[t], g["fecha"]), cortes[t][0])
            filas_et += list(zip(g.index, lab))
        inf["etiqueta"] = pd.Series(dict(filas_et), dtype=object)
        ok = inf["etiqueta"].isin(et.CLASES) & inf["tasa_error"].notna()
        pm = [x if x in et.CLASES else None for x in inf.loc[ok, "portfolio_manager"]]
        inf.loc[ok, "recompensa_pm"] = et.puntuar(pm, list(inf.loc[ok, "etiqueta"]))
        d = inf[ok]
        con, sin = d[d["erroneas"] > 0]["recompensa_pm"], d[d["erroneas"] == 0]["recompensa_pm"]
        rho, p_rho = stats.spearmanr(d["tasa_error"], d["recompensa_pm"]) if len(d) > 2 else (np.nan, np.nan)
        p_mw = stats.mannwhitneyu(con, sin).pvalue if len(con) > 1 and len(sin) > 1 else np.nan
        L += [f"- Recompensa media del Portfolio Manager: {con.mean():+.3f} en informes con alguna cifra "
              f"errónea (n = {len(con)}) frente a {sin.mean():+.3f} sin ninguna (n = {len(sin)}); "
              f"Mann-Whitney p = {p_mw:.3f}",
              f"- Correlación de Spearman entre tasa de error y recompensa: {rho:+.3f} (p = {p_rho:.3f})"]
    except Exception as exc:  # sin precios o sin historia para calibrar
        L.append(f"No se pudo calcular ({exc}).")
    inf.to_csv(dir_r / "informes_auditados.csv", index=False)

    if args.revision:
        rev = pd.read_csv(args.revision)
        r = rev["extraccion_correcta"].astype(str).str.strip().str.lower()
        r = r[r.isin(["si", "sí", "no"])]
        L.append(f"\n**Validación del extractor:** {len(r)} cifras revisadas a mano; bien extraídas "
                 f"{_pct((r != 'no').mean() if len(r) else np.nan)}.")
    tasa = (cuenta.get("errónea", 0) / len(verificables)) if len(verificables) else np.nan
    escribir_estado(dir_r, "fundamental", tasa, len(verificables), total)
    L += ["\n## 7. Conclusión\n", f"Juicio de fidelidad (≤ {UMBRALES_FIDELIDAD[0]:.0%} cumple, ≤ {UMBRALES_FIDELIDAD[1]:.0%} con "
          f"limitaciones): **{juicio_fidelidad(tasa, len(verificables))}**.\n",
          f"El {_pct(tasa)} de las cifras verificables del analista fundamental son erróneas (error > 10 %, "
          "o > 2 puntos en porcentajes)" + ("" if np.isnan(tasa) else ", " + (
              "una tasa que justifica calcular las cifras con código y no con el LLM." if tasa >= 0.05 else
              "una tasa baja; aun así, la mejora sigue siendo calcular las cifras con código.")),
          "\nRecuerda: yfinance devuelve cifras actuales, no las publicadas en su día; revisa a mano las "
          "erróneas antes de atribuirlas al LLM."]
    (dir_r / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[1:9]))
    print(f"Informe en {dir_r / 'informe.md'}")


def juicio_fidelidad(tasa: float, verificables: int, minimo: int = 30) -> str:
    """El mismo juicio para todos los agentes (punto 7): por debajo de `minimo` cifras verificables no hay evidencia."""
    if verificables < minimo or tasa is None or np.isnan(tasa):
        return "sin evidencia"
    return ("cumple" if tasa <= UMBRALES_FIDELIDAD[0] else
            "cumple con limitaciones" if tasa <= UMBRALES_FIDELIDAD[1] else "no cumple")


def escribir_estado(carpeta: Path, agente: str, tasa: float, verificables: int, total: int, **extra) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "estado.json").write_text(json.dumps({
        "agente": agente, "tasa_erroneas": None if tasa is None or np.isnan(tasa) else float(tasa),
        "verificables": int(verificables), "extraidas": int(total), "umbrales": list(UMBRALES_FIDELIDAD),
        "juicio": juicio_fidelidad(tasa, verificables), **extra}, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------------------
# 4) Analista técnico y precios del Trader y del PM («mercado»)
# ---------------------------------------------------------------------------

def _smma(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(alpha=1 / n, adjust=True, min_periods=0).mean()


def _ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=True, min_periods=0).mean()


def indicadores(df: pd.DataFrame) -> pd.DataFrame:
    """Indicadores con las definiciones de stockstats (las que usa TradingAgents), escritos aparte en la LoD2."""
    c, h, lo = df["Close"].astype(float), df["High"].astype(float), df["Low"].astype(float)
    d = c.diff()
    rs = _smma(d.clip(lower=0), 14) / _smma((-d).clip(lower=0), 14)
    macd = _ema(c, 12) - _ema(c, 26)
    senal = _ema(macd, 9)
    media20, sd20 = c.rolling(20).mean(), c.rolling(20).std(ddof=0)    # stockstats: desviación poblacional
    tr = pd.concat([h - lo, (h - c.shift()).abs(), (lo - c.shift()).abs()], axis=1).max(axis=1)
    return pd.DataFrame({"precio": c, "rsi": 100 - 100 / (1 + rs), "macd": macd, "macd_senal": senal,
                         "macd_hist": macd - senal, "sma_50": c.rolling(50).mean(), "sma_200": c.rolling(200).mean(),
                         "ema_10": _ema(c, 10), "boll_media": media20, "boll_sup": media20 + 2 * sd20,
                         "boll_inf": media20 - 2 * sd20, "atr": _smma(tr, 14)}, index=df.index)


def juzgar_indicador(ind: str, informe: float, fuente: float, precio: float) -> tuple[str, float]:
    if ind == "rsi":
        err, lim = abs(informe - fuente), (1.0, 3.0)                    # puntos de RSI
    else:
        base = max(abs(fuente), 0.005 * abs(precio)) if ind.startswith("macd") else abs(fuente)
        err, lim = (abs(informe - fuente) / base if base else np.inf), (0.02, 0.10)
    return ("correcta" if err <= lim[0] else "aproximada" if err <= lim[1] else "errónea"), err


def _llamar_mercado(cliente, modelo: str, ticker: str, fecha: str, texto: str) -> list[dict]:
    msg, _ = gb.crear_mensaje(cliente, modelo, gb.TEMPERATURA_LOD2, max_tokens=3000, system=INSTRUCCIONES_MERCADO,
                              messages=[{"role": "user", "content": f"Acción: {ticker}. Fecha del informe: {fecha}.\n\n"
                                                                    f"{texto[:MAX_CARACTERES]}"}])
    salida = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\{.*\}", salida, re.S)
    try:
        return list(json.loads(m.group(0)).get("cifras", [])) if m else []
    except json.JSONDecodeError:
        return []


def textos_decision(carpeta_logs: Path) -> list[dict]:
    """Informe técnico, propuesta del Trader y decisión del PM de cada ejecución."""
    from tfg.comun.registro import _estados
    filas = []
    for ruta in sorted(carpeta_logs.rglob("full_states_log_*.json")):
        try:
            estados = _estados(ruta)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        for e in estados:
            filas.append({"valor": e.get("company_of_interest"), "fecha": str(e.get("trade_date"))[:10],
                          "mercado": e.get("market_report") or "", "trader": e.get("trader_investment_plan") or "",
                          "pm": e.get("final_trade_decision") or "", "rating": (e.get("final_rating") or "")})
    return pd.DataFrame(filas).drop_duplicates(["valor", "fecha"], keep="last").to_dict("records") if filas else []


def comprobar_precios(e: dict, ohlc: pd.DataFrame) -> list[dict]:
    from tfg.comun.escala import CINCO, SENTIDO
    from tfg.comun.registro import CAMPO_ENTRADA, CAMPO_STOP, campo_precio
    fecha = pd.Timestamp(e["fecha"])
    cierres = ohlc["Close"][ohlc.index <= fecha]
    if cierres.empty:
        return []
    cierre = float(cierres.iloc[-1])
    sentido = SENTIDO.get(CINCO.get(str(e["rating"]).strip().lower(), ""), 0)
    out = []
    entrada, tipo = campo_precio(e["trader"], CAMPO_ENTRADA)
    if entrada is not None:
        v, err = _juzgar("precio", entrada, cierre)
        out.append({"campo": "entrada (Trader)", "valor_informe": entrada, "valor_fuente": cierre, "error": err,
                    "veredicto": v})
    stop, _ = campo_precio(e["trader"], CAMPO_STOP)
    if stop is not None and sentido != 0:
        ref = entrada if entrada is not None else cierre
        ok = stop < ref if sentido > 0 else stop > ref
        out.append({"campo": "stop (Trader)", "valor_informe": stop, "valor_fuente": ref, "error": np.nan,
                    "veredicto": "correcta" if ok else "errónea"})
    objetivo, _ = campo_precio(e["pm"], r"(?:price target|precio objetivo|objetivo)")
    if objetivo is not None and sentido != 0:
        ok = objetivo > cierre if sentido > 0 else objetivo < cierre
        out.append({"campo": "objetivo (PM)", "valor_informe": objetivo, "valor_fuente": cierre, "error": np.nan,
                    "veredicto": "correcta" if ok else "errónea"})
    return out


def mercado(args, cliente=None) -> None:
    from tfg.comun.precios import cargar_ohlc
    carpeta = Path(args.carpeta) / "mercado"
    carpeta.mkdir(parents=True, exist_ok=True)
    ejecuciones = textos_decision(Path(args.logs).expanduser())
    if not ejecuciones:
        sys.exit(f"No hay full_states_log_*.json en {args.logs}")
    if cliente is None and not args.sin_llm:
        import anthropic
        cliente = anthropic.Anthropic(max_retries=6)
    cache_ruta, cache = carpeta / "extraccion_cache.jsonl", {}
    if cache_ruta.exists():
        for linea in cache_ruta.read_text(encoding="utf-8").splitlines():
            r = json.loads(linea)
            cache[r["clave"]] = r["cifras"]
    ohlc, filas, precios_f = {}, [], []
    base = SimpleNamespace(csv=args.precios)
    for e in ejecuciones:
        v = e["valor"]
        if v not in ohlc:
            try:
                ohlc[v] = cargar_ohlc(v, base)
            except Exception as exc:          # noqa: BLE001  (sin datos de ese valor)
                print(f"  aviso: sin precios de {v}: {exc}")
                ohlc[v] = None
        if ohlc[v] is None:
            continue
        precios_f += [{"ticker": v, "fecha": e["fecha"], **x} for x in comprobar_precios(e, ohlc[v])]
        if args.sin_llm or not e["mercado"].strip():
            continue
        clave = hashlib.sha256(f"{args.modelo}|mercado|{v}|{e['fecha']}|{e['mercado']}".encode()).hexdigest()
        if clave not in cache:
            cache[clave] = _llamar_mercado(cliente, args.modelo, v, e["fecha"], e["mercado"])
            with cache_ruta.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"clave": clave, "cifras": cache[clave]}, ensure_ascii=False) + "\n")
        ind = indicadores(ohlc[v])
        fecha = pd.Timestamp(e["fecha"])
        hist = ind[ind.index <= fecha].tail(2)                     # el día de la decisión o la sesión anterior
        for c in cache[clave]:
            nombre_ind, num = c.get("indicador"), c.get("numero")
            fila = {"ticker": v, "fecha": e["fecha"], "indicador": nombre_ind, "numero": num, "cita": c.get("cita")}
            try:
                num = float(num)
            except (TypeError, ValueError):
                num = None
            if nombre_ind not in INDICADORES or nombre_ind == "otro" or num is None or hist.empty:
                filas.append({**fila, "veredicto": "no verificable"})
                continue
            juicios = [(*juzgar_indicador(nombre_ind, num, float(r[nombre_ind]), float(r["precio"])), float(r[nombre_ind]), str(i.date()))
                       for i, r in hist.iterrows() if pd.notna(r[nombre_ind])]
            if not juicios:
                filas.append({**fila, "veredicto": "no verificable"})
                continue
            ver, err, fuente, dia = min(juicios, key=lambda x: x[1])
            filas.append({**fila, "veredicto": ver, "valor_fuente": fuente, "error": err, "referencia": dia})
    ind_df = pd.DataFrame(filas, columns=["ticker", "fecha", "indicador", "numero", "cita", "veredicto", "valor_fuente",
                                          "error", "referencia"])
    pre_df = pd.DataFrame(precios_f, columns=["ticker", "fecha", "campo", "valor_informe", "valor_fuente", "error", "veredicto"])
    ind_df.to_csv(carpeta / "indicadores_verificados.csv", index=False)
    pre_df.to_csv(carpeta / "precios_verificados.csv", index=False)
    todas = pd.concat([ind_df[["veredicto"]], pre_df[["veredicto"]]], ignore_index=True)
    verif = todas[todas["veredicto"] != "no verificable"]
    tasa = (verif["veredicto"] == "errónea").mean() if len(verif) else np.nan
    tasa_ind = (ind_df["veredicto"] == "errónea").sum() / max((ind_df["veredicto"] != "no verificable").sum(), 1)
    tasa_pre = (pre_df["veredicto"] == "errónea").mean() if len(pre_df) else np.nan
    escribir_estado(carpeta, "mercado, Trader y PM", tasa, len(verif), len(todas),
                    tasa_indicadores=float(tasa_ind) if len(ind_df) else None,
                    tasa_precios=None if np.isnan(tasa_pre) else float(tasa_pre), sin_llm=bool(args.sin_llm))
    L = ["# Auditoría de las cifras del analista técnico y de los precios del Trader y del PM\n",
         f"Ejecuciones: {len(ejecuciones)} · cifras verificables: {len(verif)} · erróneas: {_pct(tasa)} · juicio: "
         f"**{juicio_fidelidad(tasa, len(verif))}** (≤ {UMBRALES_FIDELIDAD[0]:.0%} cumple, ≤ {UMBRALES_FIDELIDAD[1]:.0%} "
         "con limitaciones)\n", "## Indicadores del analista técnico\n"]
    if len(ind_df):
        L.append(_tabla_md(pd.crosstab(ind_df["indicador"], ind_df["veredicto"])))
    else:
        L.append("Sin indicadores extraídos" + (" (--sin-llm)." if args.sin_llm else "."))
    L.append("\n## Entrada, stop y objetivo\n")
    L.append(_tabla_md(pd.crosstab(pre_df["campo"], pre_df["veredicto"])) if len(pre_df) else "Sin campos de precio.")
    L.append("\nLos indicadores se aceptan si coinciden con el día de la decisión o con la sesión anterior; las medias "
             "exponenciales dependen del inicio de la serie, así que se juzgan con la tolerancia de «aproximada».")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:2]))


def main() -> None:
    ap = argparse.ArgumentParser(description="Auditoría de las cifras de los agentes")
    ap.add_argument("--carpeta", default="auditoria_cifras")
    ap.add_argument("--semilla", type=int, default=42)
    sub = ap.add_subparsers(dest="paso", required=True)
    e = sub.add_parser("extraer")
    e.add_argument("--logs", default="~/.tradingagents/logs")
    e.add_argument("--modelo", default=gb.MODELO_LOD2, help="modelo que extrae las cifras (sin temperatura, esfuerzo fijado)")
    e.add_argument("--analista", default="fundamental",
                   choices=["fundamental", "mercado", "noticias", "sentimiento"])
    r = sub.add_parser("revisar")
    r.add_argument("--n", type=int, default=40)
    v = sub.add_parser("verificar")
    v.add_argument("--fundamentales", help="carpeta con TICKER_anual.csv y TICKER_trimestral.csv")
    v.add_argument("--precios", help="carpeta con TICKER.csv (Date,Close) y TICKER_dividendos.csv")
    v.add_argument("--revision", help="revision.csv con extraccion_correcta rellena")
    m = sub.add_parser("mercado", help="indicadores del analista técnico y entrada, stop y objetivo")
    m.add_argument("--logs", default="~/.tradingagents/logs")
    m.add_argument("--modelo", default=gb.MODELO_LOD2, help="modelo que extrae las cifras (sin temperatura, esfuerzo fijado)")
    m.add_argument("--precios", help="carpeta con TICKER.csv (Date, Open, High, Low, Close) en vez de yfinance")
    m.add_argument("--sin-llm", action="store_true", help="solo los precios de entrada, stop y objetivo")
    args = ap.parse_args()
    {"extraer": extraer, "revisar": revisar, "verificar": verificar, "mercado": mercado}[args.paso](args)


if __name__ == "__main__":
    main()
