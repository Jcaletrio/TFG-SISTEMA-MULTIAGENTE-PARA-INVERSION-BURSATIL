"""
Auditoría de la memoria de TradingAgents y de la persecución de tendencia del Portfolio Manager.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: febrero de 2027, sobre los logs y registros congelados
Lee: logs de TradingAgents, desacuerdo_analistas/casos.csv, diario humano, precios; todo en solo lectura
Escribe: auditoria_memoria/
Segunda línea de defensa. Idea de InvestorBench: su código, en la fase de calentamiento, compraba
cuando el precio iba a bajar y le decía al LLM lo contrario de lo que había pasado, de modo que
la memoria aprendía al revés. Aquí se comprueba que la memoria de tu sistema aprendió lo que de
verdad pasó.

1) memoria: lee trading_memory.md (TradingAgents 0.7.x) y, para cada decisión liquidada:
   - recalcula la rentabilidad y el alfa que guardó TradingAgents: entrada al primer cierre
     posterior a la fecha, salida tras las sesiones de la etiqueta («5d»), alfa frente al índice
     que TradingAgents eligió con su mapa por sufijo; comprueba también la fecha de resolución;
   - índice del alfa: TradingAgents mide los valores de EE. UU. (y Quantum eMotion, que cotiza en
     el NYSE American) frente al SPY y Metaplanet (3350.T) frente al Nikkei 225. Con
     --indice-correcto rehace el alfa frente a otro índice (por ejemplo, 3350.T=BTC-JPY, porque
     Metaplanet sigue al bitcoin más que al Nikkei, o QBTS=QTUM para medir los valores cuánticos
     frente a un ETF del sector) y cuenta cuántas lecciones cambian de signo;
   - inventario: entradas pendientes, sin fecha de resolución, duplicadas y anteriores al inicio
     del periodo en vivo (la memoria con la que arrancó el sistema);
   - con --llm, un modelo pequeño lee cada reflexión y dice si la da por acertada o por errónea;
     se compara con el alfa que el agente tenía delante (reflexiones incoherentes).
   Sobre el uso sin anticipación: en vivo, TradingAgents inyecta las lecciones ya liquidadas
   al ejecutarse, que por construcción terminaron antes; en una ejecución con fecha pasada filtra
   por la fecha de resolución. El informe lo explica; los logs no guardan el contexto inyectado.
2) tendencia: ¿persigue el Portfolio Manager la tendencia pasada y le sale a cuenta?
   - correlación de Spearman entre los puntos del PM (de −2 a +2) y la rentabilidad de las
     sesiones previas (--ventana, 20 por defecto), conocida al decidir;
   - correlación de esa rentabilidad pasada con la etiqueta de Trading-R1 (¿pagaba perseguirla?);
   - tabla por terciles de la rentabilidad pasada;
   - el PM frente a una regla de tendencia pura (compra si la rentabilidad pasada es positiva).
   Intervalos por bootstrap estacionario de fechas.

Uso:
  python -m tfg.lod2_validacion.agentes.auditoria_memoria memoria [--memoria ~/.tradingagents/memory/trading_memory.md]
         [--inicio 2027-01-01] [--indice-correcto "3350.T=BTC-JPY"] [--llm]
  python -m tfg.lod2_validacion.agentes.auditoria_memoria tendencia --casos desacuerdo_analistas/casos.csv [--humano mis_decisiones.csv]
Con --csv, la carpeta debe tener también SPY.csv y ^N225.csv (y los índices que uses).
"""

from __future__ import annotations

import argparse
import hashlib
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

import tfg.comun.gobierno as gb
import tfg.comun.etiquetado as et
from tfg.comun.escala import leer_humano, PUNTOS
from tfg.comun.estadistica import dm_hac, indices_estacionarios, longitud_bloque
from tfg.comun.etiquetado import etiquetas
from tfg.comun.precios import cargar_ohlc
from tfg.comun.presentacion import _estilo, _f, _p, _pct, _tabla_md, SERIES, TINTA, TINTA2
from tfg.comun.registro import cargar_decisiones
from tfg.lod1_front_office.memoria_a_obsidian import leer_registro, SENTIDO as SENTIDO_RATING


# Mapa de índices de TradingAgents 0.7.x (default_config.benchmark_map)
MAPA_TA = {".NS": "^NSEI", ".BO": "^BSESN", ".T": "^N225", ".TW": "^TWII", ".TWO": "^TWII",
           ".KS": "^KS11", ".KQ": "^KQ11", ".HK": "^HSI", ".SI": "^STI", ".L": "^FTSE",
           ".DE": "^GDAXI", ".PA": "^FCHI", ".AS": "^AEX", ".SW": "^SSMI", ".MI": "FTSEMIB.MI",
           ".TO": "^GSPTSE", ".AX": "^AXJO", ".SS": "000001.SS", ".SZ": "399001.SZ", ".SA": "^BVSP",
           "": "SPY"}
LARGO = {"SB", "B"}
INSTRUCCIONES = """Lees la reflexión que escribió un agente de inversión sobre una decisión suya ya
cerrada. Di si la reflexión considera que la decisión fue acertada, errónea o mixta (acertó en
parte), o si no lo dice. Responde solo con JSON: {"veredicto": "acertada" | "errónea" | "mixta" | "no dice"}"""


def indice_de(ticker: str, mapa: dict) -> str:
    """Como resolve_benchmark de TradingAgents: el primer sufijo que coincide; si no, el de «»."""
    t = ticker.upper()
    for sufijo, indice in mapa.items():
        if sufijo and t.endswith(sufijo.upper()):
            return indice
    return mapa.get("", "SPY")


def recalcular(cierres: pd.Series, indice: pd.Series | None, fecha, h: int):
    """Rentabilidad y alfa como fetch_returns de TradingAgents. Devuelve (bruta, alfa, salida)."""
    s = cierres[cierres.index > fecha]
    if len(s) <= h:
        return None, None, None
    entrada, salida = s.index[0], s.index[h]
    bruta = float(s.iloc[h] / s.iloc[0] - 1)
    if indice is None or indice.empty or indice.index[0] > entrada or indice.index[-1] < salida:
        return bruta, None, salida
    return bruta, bruta - float(indice.asof(salida) / indice.asof(entrada) - 1), salida


def _estado(guardado, calculado) -> str:
    if guardado is None or calculado is None or (isinstance(calculado, float) and np.isnan(calculado)):
        return "sin datos"
    d = abs(guardado - calculado)
    return "coincide" if d <= 0.0006 else "casi (≤ 0,5 pp)" if d <= 0.005 else "no coincide"


def _acierto(rating: str, alfa) -> float:
    s = SENTIDO_RATING.get(rating, 0)
    if alfa is None or (isinstance(alfa, float) and np.isnan(alfa)) or s == 0:
        return np.nan
    return float(alfa * s > 0)


def _llamar(cliente, modelo: str, texto: str) -> str:
    msg, _ = gb.crear_mensaje(cliente, modelo, gb.TEMPERATURA_LOD2, max_tokens=50, system=INSTRUCCIONES,
                                  messages=[{"role": "user", "content": texto[:6000]}])
    salida = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\{.*\}", salida, re.S)
    try:
        v = json.loads(m.group(0)).get("veredicto", "no dice") if m else "no dice"
    except json.JSONDecodeError:
        v = "no dice"
    return v if v in ("acertada", "errónea", "mixta", "no dice") else "no dice"


# ---------------------------------------------------------------------------
# 1) Memoria
# ---------------------------------------------------------------------------

def memoria(args, cliente=None) -> None:
    carpeta = Path(args.carpeta) / "memoria"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = Path(args.memoria).expanduser()
    if not ruta.exists():
        sys.exit(f"No encuentro la memoria en {ruta}")
    entradas = leer_registro(ruta)
    if not entradas:
        sys.exit("La memoria no tiene entradas con el formato de TradingAgents 0.7.x.")
    correcto = dict(MAPA_TA)
    for par in (args.indice_correcto or "").split(","):
        if "=" in par:
            suf, ind = par.split("=", 1)
            correcto = {suf.strip(): ind.strip(), **correcto}
    inicio = pd.Timestamp(args.inicio)
    df = pd.DataFrame(entradas)
    df["fecha_ts"] = pd.to_datetime(df["fecha"], errors="coerce")
    df["dias"] = df["ventana"].map(lambda x: int(re.sub(r"\D", "", x)) if re.search(r"\d", str(x)) else np.nan)
    df["indice_ta"] = df["valor"].map(lambda v: indice_de(v, MAPA_TA))
    df["indice_correcto"] = df["valor"].map(lambda v: indice_de(v, correcto))

    series = {}

    def serie(t):
        if t not in series:
            try:
                series[t] = cargar_ohlc(t, args, f"{df['fecha_ts'].min().year - 1}-01-01")["Close"]
            except Exception as exc:  # sin datos del valor o del índice
                print(f"  aviso: sin precios de {t} ({exc})")
                series[t] = None
        return series[t]

    filas = []
    for r in df[~df["pendiente"]].to_dict("records"):
        fila = {k: r[k] for k in ("fecha", "valor", "rating", "rentabilidad", "alfa", "ventana", "conocida",
                                  "indice_ta", "indice_correcto")}
        c = serie(r["valor"])
        if c is None or pd.isna(r["fecha_ts"]) or pd.isna(r["dias"]):
            fila["estado_rentabilidad"] = fila["estado_alfa"] = "sin datos"
            filas.append(fila)
            continue
        h = int(r["dias"])
        bruta, alfa, salida = recalcular(c, serie(r["indice_ta"]), r["fecha_ts"], h)
        _, alfa_ok, _ = recalcular(c, serie(r["indice_correcto"]), r["fecha_ts"], h)
        fila.update(rentabilidad_calculada=bruta, alfa_calculado=alfa, alfa_indice_correcto=alfa_ok,
                    salida=None if salida is None else salida.strftime("%Y-%m-%d"),
                    estado_rentabilidad=_estado(r["rentabilidad"], bruta), estado_alfa=_estado(r["alfa"], alfa),
                    fecha_resolucion_ok=(r["conocida"] == salida.strftime("%Y-%m-%d")) if (salida is not None and r["conocida"]) else np.nan,
                    acierto_guardado=_acierto(r["rating"], r["alfa"]), acierto_indice_correcto=_acierto(r["rating"], alfa_ok))
        filas.append(fila)
    res = pd.DataFrame(filas)

    # Reflexiones (opcional, con un LLM pequeño)
    tabla_refl = None
    if args.llm:
        if cliente is None:
            import anthropic
            cliente = anthropic.Anthropic(max_retries=6)
        cache_ruta = carpeta / "reflexiones_cache.jsonl"
        cache = {}
        if cache_ruta.exists():
            for linea in cache_ruta.read_text(encoding="utf-8").splitlines():
                x = json.loads(linea)
                cache[x["clave"]] = x["veredicto"]
        veredictos = []
        for e in entradas:
            if e["pendiente"] or not e["reflexion"]:
                veredictos.append(None)
                continue
            clave = hashlib.sha256(f"{args.modelo}|{e['reflexion']}".encode()).hexdigest()
            if clave not in cache:
                cache[clave] = _llamar(cliente, args.modelo, e["reflexion"])
                with cache_ruta.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"clave": clave, "veredicto": cache[clave]}, ensure_ascii=False) + "\n")
            veredictos.append(cache[clave])
        refl = pd.DataFrame({"fecha": [e["fecha"] for e in entradas], "valor": [e["valor"] for e in entradas],
                             "veredicto_reflexion": veredictos})
        res = res.merge(refl.drop_duplicates(["fecha", "valor"], keep="last"), on=["fecha", "valor"], how="left")
        x = res.dropna(subset=["acierto_guardado"])
        x = x[x["veredicto_reflexion"].isin(["acertada", "errónea"])]
        incoh = ((x["veredicto_reflexion"] == "acertada") & (x["acierto_guardado"] == 0)) | \
                ((x["veredicto_reflexion"] == "errónea") & (x["acierto_guardado"] == 1))
        tabla_refl = pd.DataFrame([{"Reflexiones con veredicto claro": len(x),
                                    "Incoherentes con su propio alfa": int(incoh.sum()),
                                    "%": _pct(incoh.mean() if len(x) else np.nan),
                                    "Mixtas o sin veredicto": int(res["veredicto_reflexion"].isin(["mixta", "no dice"]).sum())}])
    res.to_csv(carpeta / "memoria_auditada.csv", index=False)

    # Inventario
    duplicadas = int(df.duplicated(["fecha", "valor"], keep=False).sum())
    previas = df[df["fecha_ts"] < inicio]
    inv = pd.DataFrame([
        {"Concepto": "Entradas", "Casos": len(df)},
        {"Concepto": "Liquidadas (con resultado)", "Casos": int((~df["pendiente"]).sum())},
        {"Concepto": "Pendientes", "Casos": int(df["pendiente"].sum())},
        {"Concepto": "Liquidadas sin fecha de resolución", "Casos": int(((~df["pendiente"]) & (df["conocida"] == "")).sum())},
        {"Concepto": "Duplicadas (mismo valor y fecha)", "Casos": duplicadas},
        {"Concepto": f"Anteriores al {inicio:%d/%m/%Y} (memoria inicial)", "Casos": len(previas)},
        {"Concepto": "Rating no reconocido", "Casos": int((~df["rating"].isin(SENTIDO_RATING)).sum())}])
    est = []
    for col, nombre in (("estado_rentabilidad", "Rentabilidad"), ("estado_alfa", "Alfa")):
        if col in res:
            vc = res[col].value_counts()
            est.append({"Cifra": nombre, **{k: int(vc.get(k, 0)) for k in ("coincide", "casi (≤ 0,5 pp)", "no coincide", "sin datos")}})
    tabla_est = pd.DataFrame(est)
    fres = res["fecha_resolucion_ok"].dropna() if "fecha_resolucion_ok" in res else pd.Series(dtype=float)
    peores = pd.DataFrame()
    if "rentabilidad_calculada" in res:
        m = res[res["estado_alfa"].eq("no coincide") | res["estado_rentabilidad"].eq("no coincide")].copy()
        if len(m):
            m["desvio"] = (m["alfa"] - m["alfa_calculado"]).abs().fillna((m["rentabilidad"] - m["rentabilidad_calculada"]).abs())
            peores = m.sort_values("desvio", ascending=False).head(10)[
                ["fecha", "valor", "rating", "rentabilidad", "rentabilidad_calculada", "alfa", "alfa_calculado", "indice_ta"]]
            for c in ("rentabilidad", "rentabilidad_calculada", "alfa", "alfa_calculado"):
                peores[c] = peores[c].map(lambda x: _pct(x, 2))

    # Índice de referencia
    filas_i = []
    for v, g in res.groupby("valor"):
        cambia = g["indice_ta"].iloc[0] != g["indice_correcto"].iloc[0]
        fila = {"Valor": v, "Índice de TradingAgents": g["indice_ta"].iloc[0], "Índice correcto": g["indice_correcto"].iloc[0],
                "Lecciones": len(g)}
        if cambia and "alfa_indice_correcto" in g:
            ok = g.dropna(subset=["alfa_calculado", "alfa_indice_correcto"])
            fila["Alfa cambia de signo"] = f"{int((np.sign(ok['alfa_calculado']) != np.sign(ok['alfa_indice_correcto'])).sum())}/{len(ok)}"
            a = g.dropna(subset=["acierto_guardado", "acierto_indice_correcto"])
            fila["Acierto pasa a fallo o al revés"] = f"{int((a['acierto_guardado'] != a['acierto_indice_correcto']).sum())}/{len(a)}"
        else:
            fila["Alfa cambia de signo"] = fila["Acierto pasa a fallo o al revés"] = "mismo índice"
        filas_i.append(fila)
    tabla_i = pd.DataFrame(filas_i)
    _grafico_memoria(res, carpeta / "alfa_guardado_frente_a_calculado.png")

    L = ["# Auditoría de la memoria de TradingAgents\n", f"Archivo: {ruta}\n",
         "## 1. Inventario\n", _tabla_md(inv),
         "\n## 2. ¿Cuadran las cifras guardadas con los precios?\n",
         "TradingAgents guarda la rentabilidad y el alfa redondeados a 0,1 puntos: «coincide» admite ese redondeo. "
         "Pequeñas diferencias pueden venir de ajustes por dividendos o de correcciones de precios en Yahoo.\n",
         _tabla_md(tabla_est) if len(tabla_est) else "Sin entradas liquidadas.",
         f"\nFecha de resolución igual a la sesión de salida: {_pct(fres.mean()) if len(fres) else '-'} de {len(fres)} entradas con fecha."]
    if len(peores):
        L += ["\nLas que más se desvían:\n", _tabla_md(peores)]
    L += ["\n![Alfa guardado frente a calculado](alfa_guardado_frente_a_calculado.png)\n",
          "## 3. Índice de referencia del alfa\n",
          "TradingAgents 0.7.x mide los valores de EE. UU. frente al SPY y Metaplanet frente al Nikkei 225, cada uno en "
          "su moneda. Con el índice alternativo de --indice-correcto, ¿cambia la lección?\n", _tabla_md(tabla_i)]
    if len(previas):
        L += [f"\n## 4. Memoria inicial (anterior al {inicio:%d/%m/%Y})\n",
              f"{len(previas)} entradas, del {previas['fecha_ts'].min():%d/%m/%Y} al {previas['fecha_ts'].max():%d/%m/%Y}; "
              f"{int((~previas['pendiente']).sum())} liquidadas. Son lecciones que el sistema ya tenía al empezar el periodo "
              "en vivo: documenta de dónde salen (ejecuciones de prueba, backtest) en la memoria del TFG."]
    else:
        L.append(f"\n## 4. Memoria inicial\n\nNo hay entradas anteriores al {inicio:%d/%m/%Y}: el sistema empezó sin memoria.")
    if tabla_refl is not None:
        L += ["\n## 5. Coherencia de las reflexiones\n",
              f"Un modelo pequeño ({args.modelo}) lee cada reflexión y dice si la da por acertada o errónea; se compara "
              "con el alfa guardado, que es el que el agente tenía delante al escribirla.\n", _tabla_md(tabla_refl)]
    L += ["\n## Uso sin anticipación\n",
          "En vivo, TradingAgents inyecta al Portfolio Manager las lecciones ya liquidadas en el momento de ejecutarse, que "
          "por construcción cerraron antes. En una ejecución con fecha pasada filtra por la fecha de resolución "
          "(«resolved»). Las entradas sin esa fecha no se usan en ejecuciones pasadas. Los logs de estado no guardan el "
          "contexto inyectado, así que esta parte se acredita por el diseño del código, no con datos.",
          "\n## Conclusión\n"]
    n_mal = int((res.get("estado_alfa", pd.Series(dtype=str)) == "no coincide").sum())
    flips = sum(int(f.split("/")[0]) for f in tabla_i["Acierto pasa a fallo o al revés"] if "/" in str(f)) if len(tabla_i) else 0
    L.append((f"{n_mal} alfas guardados no cuadran con los precios. " if n_mal else
              "Las rentabilidades y alfas guardados cuadran con los precios: la memoria aprendió lo que pasó. ") +
             (f"Con el índice correcto, {flips} lecciones de valores españoles cambian de acierto a fallo o al revés: "
              "la memoria les enseñó con una referencia equivocada." if flips else ""))
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(_tabla_md(inv))
    if len(tabla_est):
        print(_tabla_md(tabla_est))
    print(_tabla_md(tabla_i))
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_memoria(res: pd.DataFrame, ruta: Path) -> None:
    if "alfa_calculado" not in res:
        return
    fig, ax = plt.subplots(figsize=(6.2, 5.6), dpi=110)
    _estilo(ax)
    ax.grid(axis="x", color="#e6e6e6", linewidth=0.8)
    x = res.dropna(subset=["alfa", "alfa_calculado"])
    ax.scatter(x["alfa_calculado"] * 100, x["alfa"] * 100, s=36, color=SERIES[0], edgecolor="white", linewidth=1.2,
               label="Mismo índice que TradingAgents", zorder=3)
    y = res[res["indice_ta"] != res["indice_correcto"]].dropna(subset=["alfa", "alfa_indice_correcto"])
    if len(y):
        ax.scatter(y["alfa_indice_correcto"] * 100, y["alfa"] * 100, s=36, color=SERIES[1], edgecolor="white",
                   linewidth=1.2, label="Frente al índice correcto (valores afectados)", zorder=3)
    todos = pd.concat([x["alfa"], x["alfa_calculado"]] + ([y["alfa_indice_correcto"]] if len(y) else [])) * 100
    lim = max(abs(todos).max() * 1.1, 1) if len(todos) else 1
    ax.plot([-lim, lim], [-lim, lim], color="#9c9c9c", lw=1, ls=(0, (4, 3)))
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.axvline(0, color="#bdbdbd", lw=0.8)
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.set_xlabel("Alfa recalculado con precios (pp)", color=TINTA2, fontsize=9)
    ax.set_ylabel("Alfa guardado en la memoria (pp)", color=TINTA2, fontsize=9)
    ax.legend(frameon=False, fontsize=8, labelcolor=TINTA, loc="upper left")
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2) Tendencia
# ---------------------------------------------------------------------------

def _spearman_semanas(df: pd.DataFrame, a: str, b: str, rng, n: int = 3000) -> tuple[float, float, float, float]:
    """Spearman con IC por bootstrap estacionario de fechas (las decisiones de un mismo día y de días seguidos se
    parecen), el mismo remuestreo de todo el TFG."""
    x = df.dropna(subset=[a, b])
    if len(x) < 10:
        return np.nan, np.nan, np.nan, np.nan
    rho, p = stats.spearmanr(x[a], x[b])
    grupos = [g for _, g in x.groupby("fecha")]
    if len(grupos) < 3:
        return float(rho), np.nan, np.nan, float(p)
    blo = longitud_bloque([stats.spearmanr(g[a], g[b])[0] if g[a].nunique() > 1 and g[b].nunique() > 1 else 0.0
                           for g in grupos])
    boot = []
    for idx in indices_estacionarios(len(grupos), blo, n, rng):
        m = pd.concat([grupos[i] for i in idx])
        if m[a].nunique() > 1 and m[b].nunique() > 1:
            boot.append(stats.spearmanr(m[a], m[b])[0])
    lo, hi = np.percentile(boot, [2.5, 97.5]) if boot else (np.nan, np.nan)
    return float(rho), float(lo), float(hi), float(p)


def tendencia(args) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta) / "tendencia"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec = cargar_decisiones(args)
    inicio = pd.Timestamp(args.inicio) if args.inicio else dec["fecha"].min()
    dec = dec[dec["fecha"] >= inicio]
    cierres = {}
    for v in dec["valor"].unique():
        try:
            cierres[v] = cargar_ohlc(v, args, f"{inicio.year - 4}-01-01")["Close"]
        except Exception as exc:
            print(f"  aviso: sin precios de {v} ({exc})")
    lab = etiquetas(dec, cierres, inicio.strftime("%Y-%m-%d"))
    b = dec.merge(lab, on=["valor", "fecha"], how="left")
    w = args.ventana
    def pasada(v, f):
        if v not in cierres:
            return np.nan
        c = cierres[v][cierres[v].index <= f]
        return float(c.iloc[-1] / c.iloc[-1 - w] - 1) if len(c) > w else np.nan
    b["pasada"] = [pasada(v, f) for v, f in zip(b["valor"], b["fecha"])]
    b["pm"] = b["portfolio_manager"].map(PUNTOS)
    b["etq"] = b["etiqueta"].map(PUNTOS)
    ok = b["etiqueta"].isin(et.CLASES) & b["portfolio_manager"].isin(list(PUNTOS))
    b.loc[ok, "r_pm"] = et.puntuar(list(b.loc[ok, "portfolio_manager"]), list(b.loc[ok, "etiqueta"]))
    tend = np.where(b["pasada"] > 0, "B", "S")
    ok2 = b["etiqueta"].isin(et.CLASES) & b["pasada"].notna()
    b.loc[ok2, "r_tend"] = et.puntuar(list(tend[ok2.to_numpy()]), list(b.loc[ok2, "etiqueta"]))
    hum = None
    if args.humano:
        h = leer_humano(args.humano)
        hum = h.assign(hum=h["clase"].map(PUNTOS))[["valor", "fecha", "hum"]]
        b = b.merge(hum, on=["valor", "fecha"], how="left")
    b.to_csv(carpeta / "tendencia_por_decision.csv", index=False)

    pares = [("pm", "pasada", "Portfolio Manager frente a la tendencia pasada (¿la persigue?)"),
             ("pasada", "etq", "Tendencia pasada frente a la etiqueta (¿pagaba perseguirla?)"),
             ("pm", "etq", "Portfolio Manager frente a la etiqueta (su acierto)")]
    if hum is not None:
        pares.append(("hum", "pasada", "Humano frente a la tendencia pasada"))
    filas, cors = [], {}
    for a, c, nombre in pares:
        rho, lo, hi, p = _spearman_semanas(b, a, c, rng)
        cors[(a, c)] = (rho, lo, hi)
        filas.append({"Relación": nombre, "Spearman": _f(rho, 2), "IC 95 % (bootstrap estacionario)": f"[{_f(lo, 2)}, {_f(hi, 2)}]",
                      "p (sin agrupar)": _p(p), "n": int(b.dropna(subset=[a, c]).shape[0])})
    tabla = pd.DataFrame(filas)

    t = b.dropna(subset=["pasada"]).copy()
    t["tercil"] = pd.qcut(t["pasada"], 3, labels=["Caída o menor subida", "Intermedio", "Mayor subida"])
    g = t.groupby("tercil", observed=True)
    terciles = pd.DataFrame({"Decisiones": g.size(), f"Rent. {w} sesiones previas": g["pasada"].mean().map(lambda x: _pct(x)),
                             "Puntos medios del PM": g["pm"].mean().map(lambda x: _f(x, 2)),
                             "Compras del PM": g["portfolio_manager"].apply(lambda s: _pct(s.isin(LARGO).mean())),
                             "Etiqueta media (lo que pasó)": g["etq"].mean().map(lambda x: _f(x, 2)),
                             "Recompensa del PM": g["r_pm"].mean().map(lambda x: _f(x))}).reset_index().rename(columns={"tercil": "Tendencia previa"})
    x = b.dropna(subset=["r_pm", "r_tend"])
    d = (x["r_pm"] - x["r_tend"]).groupby(x["fecha"]).mean()
    _, p_dm = dm_hac(d.to_numpy(), et.SESIONES_MAX)
    linea_regla = (f"Recompensa media: Portfolio Manager {_f(x['r_pm'].mean())}, regla de tendencia {_f(x['r_tend'].mean())}; "
                   f"diferencia por fecha {_f(d.mean())} (p Diebold-Mariano {_p(p_dm)}, n = {len(x)}).") if len(x) else "Sin datos."
    _grafico_tendencia(t, w, carpeta / "tendencia.png")

    L = ["# ¿Persigue el Portfolio Manager la tendencia?\n",
         f"Decisiones: {len(b)} · tendencia = rentabilidad de las {w} sesiones previas, conocida al decidir.\n",
         "## 1. Correlaciones\n", _tabla_md(tabla),
         "\nEl intervalo usa el bootstrap estacionario de fechas (las decisiones de días seguidos se parecen); el p sin agrupar "
         "es orientativo.",
         "\n## 2. Por terciles de la tendencia previa\n", _tabla_md(terciles),
         "\n![Tendencia](tendencia.png)\n",
         "## 3. El Portfolio Manager frente a una regla de tendencia pura\n",
         f"Regla: compra si la rentabilidad de las {w} sesiones previas es positiva; si no, vende.\n", linea_regla,
         "\n## 4. Conclusión\n"]
    rho, lo, _ = cors[("pm", "pasada")]
    rho2, lo2, hi2 = cors[("pasada", "etq")]
    if not np.isnan(lo) and lo > 0:
        texto = f"El Portfolio Manager persigue la tendencia (Spearman {_f(rho, 2)}, intervalo por encima de 0). "
        texto += ("Y en este periodo le salía a cuenta: la tendencia pasada anticipaba la etiqueta." if not np.isnan(lo2) and lo2 > 0
                  else "Pero en este periodo perseguirla no pagaba: la tendencia pasada no anticipaba la etiqueta."
                  if not np.isnan(hi2) and hi2 >= 0 else "Y en este periodo perseguirla restaba: la tendencia se daba la vuelta.")
    elif not np.isnan(rho) and not np.isnan(lo):
        texto = (f"No hay evidencia de que el Portfolio Manager persiga la tendencia (Spearman {_f(rho, 2)}, el intervalo "
                 "incluye el 0 o es negativo).")
    else:
        texto = "No hay datos suficientes para medir la relación con la tendencia."
    L.append(texto + " Relaciónalo con H8: un agente que persigue la tendencia tiende a estar más expuesto tras las "
             "subidas y menos tras las caídas.")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(_tabla_md(tabla))
    print(linea_regla)
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_tendencia(t: pd.DataFrame, w: int, ruta: Path) -> None:
    if len(t) < 15:
        return
    q = min(5, len(t) // 10)
    t = t.assign(grupo=pd.qcut(t["pasada"], q, labels=False, duplicates="drop"))
    g = t.groupby("grupo").agg(x=("pasada", "median"), pm=("pm", "mean"), etq=("etq", "mean"))
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=110)
    _estilo(ax)
    ax.plot(g["x"] * 100, g["pm"], color=SERIES[0], lw=1.8, marker="o", ms=6, mec="white", mew=1.5,
            label="Puntos del Portfolio Manager")
    ax.plot(g["x"] * 100, g["etq"], color=SERIES[1], lw=1.8, marker="o", ms=6, mec="white", mew=1.5,
            label="Etiqueta (lo que pasó después)")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.set_xlabel(f"Rentabilidad de las {w} sesiones previas (mediana del grupo, %)", color=TINTA2, fontsize=9)
    ax.set_ylabel("Media de puntos (−2 a +2)", color=TINTA2, fontsize=9)
    ax.legend(frameon=False, fontsize=8, labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description="Auditoría de la memoria de TradingAgents y de la persecución de tendencia")
    ap.add_argument("--carpeta", default="auditoria_memoria")
    ap.add_argument("--csv", help="carpeta con VALOR.csv (Date,...,Close), SPY.csv y ^N225.csv")
    ap.add_argument("--semilla", type=int, default=42)
    sub = ap.add_subparsers(dest="paso", required=True)
    m = sub.add_parser("memoria")
    m.add_argument("--memoria", default="~/.tradingagents/memory/trading_memory.md")
    m.add_argument("--inicio", default="2027-01-01", help="inicio del periodo en vivo")
    m.add_argument("--indice-correcto", default="", help='valor o sufijo=índice alternativo, p. ej. "3350.T=BTC-JPY"')
    m.add_argument("--llm", action="store_true", help="clasificar las reflexiones con un modelo pequeño")
    m.add_argument("--modelo", default=gb.MODELO_LOD2, help="modelo que clasifica (sin temperatura, esfuerzo fijado)")
    t = sub.add_parser("tendencia")
    t.add_argument("--casos", default="desacuerdo_analistas/casos.csv")
    t.add_argument("--logs", help="si no hay casos.csv, carpeta de logs de TradingAgents")
    t.add_argument("--inicio")
    t.add_argument("--ventana", type=int, default=20, help="sesiones de la tendencia previa")
    t.add_argument("--humano", help="CSV fecha,valor,decision")
    args = ap.parse_args()
    {"memoria": memoria, "tendencia": tendencia}[args.paso](args)


if __name__ == "__main__":
    main()
