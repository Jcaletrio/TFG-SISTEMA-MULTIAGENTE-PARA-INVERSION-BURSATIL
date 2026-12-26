"""
Experimento: ¿añadir el gráfico de velas mejora la recomendación de Claude?

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: febrero de 2027, sobre los logs y registros congelados
Lee: logs de TradingAgents, desacuerdo_analistas/casos.csv, diario humano, precios; todo en solo lectura
Escribe: experimento_grafico/

Cada caso es un valor en una fecha. Claude recibe sus 60 últimas sesiones de dos formas:
  A) solo la tabla de datos (precios, volumen e indicadores);
  B) la misma tabla y además un gráfico de velas dibujado con esos mismos datos.
El modelo, las instrucciones y el esfuerzo de razonamiento son idénticos; solo cambia la imagen.
Las dos respuestas se puntúan contra la etiqueta de Trading-R1 de lo que pasó después
(tfg.comun.etiquetado) y se comparan por pares.

Para que el modelo no reconozca el valor y recuerde lo que ocurrió, los casos van
anonimizados: sin nombre ni fechas, con el precio reescalado a 100 en el primer día y el
volumen expresado frente a su media. Esto reduce el riesgo, no lo elimina: un episodio
muy conocido (marzo de 2020, por ejemplo) puede reconocerse por su forma.

Pasos:
  1) Preparar los casos (descarga precios con yfinance, o lee CSV propios):
       python -m tfg.lod2_validacion.agentes.experimento_grafico preparar --valores AMD,INTC,NFLX,NVDA,ORCL,IONQ,QBTS,3350.T \
              --inicio 2022-01-01 --fin 2025-06-30 --casos-por-valor 15
  2) Pedir las recomendaciones (necesita ANTHROPIC_API_KEY):
       python -m tfg.lod2_validacion.agentes.experimento_grafico ejecutar
     (por defecto, el modelo profundo fijado para los agentes en api_key/configuracion_agentes.env, sin
     temperatura y con el esfuerzo fijado)
     Para probar todo sin gastar: python -m tfg.lod2_validacion.agentes.experimento_grafico ejecutar --simulado
  3) Evaluar y escribir el informe:
       python -m tfg.lod2_validacion.agentes.experimento_grafico evaluar

Requisitos: pandas, numpy, matplotlib, scipy, anthropic; yfinance si no usas --csv.
Se puede interrumpir y relanzar: «ejecutar» salta los casos ya respondidos.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import random
import re
import sys
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Rectangle
from scipy import stats

import tfg.comun.gobierno as gb
import tfg.comun.etiquetado as et
from tfg.comun.estadistica import ic_bootstrap, mcnemar
from tfg.comun.rendimiento import kappa_cuadratica


SESIONES = 60
CLASES = et.CLASES                                   # SS, S, H, B, SB
NOMBRES = {"Strong Buy": "SB", "Buy": "B", "Hold": "H", "Sell": "S", "Strong Sell": "SS"}
SENTIDO = {"SS": -1, "S": -1, "H": 0, "B": 1, "SB": 1}

SISTEMA = (
    "Eres un analista técnico de renta variable. Recibes datos de un valor cotizado del que no "
    "se dan ni el nombre ni las fechas; los precios están reescalados para que el primer día "
    "valga 100 y el volumen está expresado frente a su media. No intentes identificar el valor "
    "ni el periodo: decide solo con los datos que tienes."
)
INSTRUCCIONES = (
    "Con estos datos, da tu recomendación para las próximas 1 a 3 semanas (de 3 a 15 sesiones).\n"
    "Responde solo con un objeto JSON, sin texto alrededor, con esta forma:\n"
    '{"rating": "Strong Buy" | "Buy" | "Hold" | "Sell" | "Strong Sell", '
    '"confianza": número entre 0 y 1, "motivo": "una o dos frases"}'
)
NOTA_GRAFICO = "El gráfico representa exactamente los mismos datos que la tabla.\n\n"


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------

def cargar_precios(valores: list[str], desde: str, hasta: str, carpeta: Path,
                   csv_dir: Path | None) -> dict[str, pd.DataFrame]:
    """OHLCV diario ajustado de cada valor, con caché en carpeta/precios."""
    cache = carpeta / "precios"
    cache.mkdir(parents=True, exist_ok=True)
    out = {}
    for v in valores:
        ruta = (csv_dir / f"{v}.csv") if csv_dir else (cache / f"{_seguro(v)}.csv")
        if not ruta.exists():
            if csv_dir:
                raise FileNotFoundError(f"falta {ruta}")
            import yfinance as yf
            df = yf.download(v, start=desde, end=hasta, auto_adjust=True, progress=False)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            if df.empty:
                print(f"  aviso: sin datos para {v}, se omite")
                continue
            df[["Open", "High", "Low", "Close", "Volume"]].to_csv(ruta)
        df = pd.read_csv(ruta, index_col=0, parse_dates=True).sort_index()
        df.index = pd.to_datetime(df.index).tz_localize(None)
        out[v] = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
    return out


def _seguro(texto: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", texto)


def indicadores(df: pd.DataFrame) -> pd.DataFrame:
    """SMA 20 y 50, Bollinger (20, 2) y RSI 14, calculados solo con datos pasados."""
    d = df.copy()
    c = d["Close"]
    d["SMA20"] = c.rolling(20).mean()
    d["SMA50"] = c.rolling(50).mean()
    sd = c.rolling(20).std()
    d["BB_sup"], d["BB_inf"] = d["SMA20"] + 2 * sd, d["SMA20"] - 2 * sd
    delta = c.diff()
    sube = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    baja = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    d["RSI14"] = 100 - 100 / (1 + sube / baja.replace(0, np.nan))
    return d


def ventana_anonima(df: pd.DataFrame, fecha: pd.Timestamp) -> pd.DataFrame:
    """Las 60 sesiones que terminan en la fecha, sin fechas y con precio base 100."""
    hist = indicadores(df[df.index <= fecha])            # nada posterior a la fecha
    w = hist.iloc[-SESIONES:].copy()
    assert w.index[-1] == fecha and len(w) == SESIONES
    factor = 100 / w["Close"].iloc[0]
    for col in ["Open", "High", "Low", "Close", "SMA20", "SMA50", "BB_sup", "BB_inf"]:
        w[col] = w[col] * factor
    media_vol = w["Volume"].mean()
    w["Vol_rel"] = w["Volume"] / media_vol if media_vol > 0 else np.nan
    w.index = range(-(SESIONES - 1), 1)
    w.index.name = "dia"
    return w.drop(columns="Volume")


def tabla_texto(w: pd.DataFrame) -> str:
    cab = "dia;apertura;maximo;minimo;cierre;volumen_rel;sma20;sma50;bollinger_sup;bollinger_inf;rsi14"
    filas = [cab]
    for dia, r in w.iterrows():
        vals = [r["Open"], r["High"], r["Low"], r["Close"], r["Vol_rel"], r["SMA20"],
                r["SMA50"], r["BB_sup"], r["BB_inf"], r["RSI14"]]
        filas.append(";".join([str(dia)] + ["" if pd.isna(x) else f"{x:.2f}" for x in vals]))
    return "\n".join(filas)


def dibujar(w: pd.DataFrame, ruta: Path) -> None:
    """Velas, SMA 20/50 y Bollinger arriba; volumen y RSI debajo. 1200 x 800 píxeles."""
    fig, (ax, axv, axr) = plt.subplots(3, 1, figsize=(12, 8), dpi=100, sharex=True,
                                       gridspec_kw={"height_ratios": [3, 1, 1]})
    x = np.array(w.index)
    for xi, (o, h, l, c) in zip(x, w[["Open", "High", "Low", "Close"]].to_numpy()):
        color = "#1a9850" if c >= o else "#d73027"
        ax.plot([xi, xi], [l, h], color=color, linewidth=1)
        ax.add_patch(Rectangle((xi - 0.35, min(o, c)), 0.7, max(abs(c - o), 1e-6),
                               facecolor=color, edgecolor=color))
    ax.plot(x, w["SMA20"], color="#2c7bb6", linewidth=1.2, label="SMA 20")
    ax.plot(x, w["SMA50"], color="#7b3294", linewidth=1.2, label="SMA 50")
    ax.plot(x, w["BB_sup"], color="#999999", linewidth=1, linestyle="--", label="Bollinger (20, 2)")
    ax.plot(x, w["BB_inf"], color="#999999", linewidth=1, linestyle="--")
    ax.set_ylabel("Precio (base 100)")
    ax.legend(loc="upper left", fontsize=9)
    ax.set_title("Valor anónimo · últimas 60 sesiones (día 0 = hoy)")
    ax.grid(alpha=0.3)
    colores = ["#1a9850" if c >= o else "#d73027" for o, c in zip(w["Open"], w["Close"])]
    axv.bar(x, w["Vol_rel"], color=colores, width=0.7)
    axv.set_ylabel("Volumen\n(÷ media)")
    axv.grid(alpha=0.3)
    axr.plot(x, w["RSI14"], color="#333333", linewidth=1.2)
    axr.axhline(70, color="#d73027", linewidth=0.8, linestyle=":")
    axr.axhline(30, color="#1a9850", linewidth=0.8, linestyle=":")
    axr.set_ylim(0, 100)
    axr.set_ylabel("RSI 14")
    axr.set_xlabel("Sesión (0 = hoy)")
    axr.grid(alpha=0.3)
    axr.set_xlim(x[0] - 1, x[-1] + 1)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 1) Preparar
# ---------------------------------------------------------------------------

def preparar(args) -> None:
    carpeta = Path(args.carpeta)
    inicio, fin = pd.Timestamp(args.inicio), pd.Timestamp(args.fin)
    desde = (inicio - pd.DateOffset(years=6)).strftime("%Y-%m-%d")
    hasta = (fin + pd.DateOffset(days=60)).strftime("%Y-%m-%d")
    valores = [v.strip() for v in args.valores.split(",") if v.strip()]
    precios = cargar_precios(valores, desde, hasta, carpeta,
                             Path(args.csv) if args.csv else None)
    rng = random.Random(args.semilla)
    casos = []
    for v, df in precios.items():
        s = et.senal_diaria(df["Close"])
        try:
            u = et.umbrales(s, args.inicio)
        except ValueError as exc:
            print(f"  aviso: {v} sin historia suficiente para calibrar ({exc}); se omite")
            continue
        etiquetas = pd.Series(et.etiquetar(et.senal_en_decisiones(s, df.index), u), index=df.index)
        pos_validas = [i for i, f in enumerate(df.index)
                       if inicio <= f <= fin and i >= SESIONES + 50 and etiquetas.iloc[i] is not None]
        rng.shuffle(pos_validas)
        elegidas: list[int] = []
        for p in pos_validas:
            if all(abs(p - q) >= args.separacion for q in elegidas):
                elegidas.append(p)
            if len(elegidas) == args.casos_por_valor:
                break
        for p in sorted(elegidas):
            casos.append({"valor": v, "fecha": df.index[p].strftime("%Y-%m-%d"),
                          "etiqueta": etiquetas.iloc[p]})
        print(f"  {v}: {len(elegidas)} casos")
    if not casos:
        sys.exit("No se ha podido preparar ningún caso.")
    rng.shuffle(casos)                           # el identificador no revela el valor
    dir_casos = carpeta / "casos"
    dir_casos.mkdir(parents=True, exist_ok=True)
    for i, c in enumerate(casos, 1):
        c["caso"] = f"c{i:04d}"
        w = ventana_anonima(precios[c["valor"]], pd.Timestamp(c["fecha"]))
        d = dir_casos / c["caso"]
        d.mkdir(exist_ok=True)
        (d / "datos.txt").write_text(tabla_texto(w), encoding="utf-8")
        dibujar(w, d / "grafico.png")
    pd.DataFrame(casos)[["caso", "valor", "fecha", "etiqueta"]].to_csv(carpeta / "casos.csv", index=False)
    print(f"{len(casos)} casos preparados en {carpeta}. Llamadas necesarias: {2 * len(casos) * args.repeticiones}")
    (carpeta / "config.json").write_text(json.dumps(vars(args), indent=2, default=str), encoding="utf-8")


# ---------------------------------------------------------------------------
# 2) Ejecutar
# ---------------------------------------------------------------------------

def construir_mensaje(dir_caso: Path, brazo: str) -> list[dict]:
    """Contenido del mensaje para un brazo. A y B solo difieren en la imagen y su aviso."""
    tabla = (dir_caso / "datos.txt").read_text(encoding="utf-8")
    texto = f"Datos diarios de las últimas 60 sesiones (día 0 = hoy):\n{tabla}\n\n{INSTRUCCIONES}"
    if brazo == "A":
        return [{"type": "text", "text": texto}]
    imagen = base64.b64encode((dir_caso / "grafico.png").read_bytes()).decode("ascii")
    return [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": imagen}},
            {"type": "text", "text": NOTA_GRAFICO + texto}]


def leer_respuesta(texto: str) -> dict:
    """Rating, confianza y motivo del JSON de la respuesta; clase None si no se entiende."""
    m = re.search(r"\{.*\}", texto or "", re.S)
    try:
        datos = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        datos = {}
    rating = str(datos.get("rating", "")).strip()
    clase = next((c for n, c in NOMBRES.items() if n.lower() == rating.lower()), None)
    return {"rating": rating, "clase": clase, "confianza": datos.get("confianza"),
            "motivo": datos.get("motivo", "")}


class _ClienteSimulado:
    """Responde al azar, de forma reproducible, para probar el flujo sin coste."""

    class _Mensajes:
        def create(self, **kw):
            clave = json.dumps(kw["messages"][0]["content"][-1]["text"][-400:]) + str(len(kw["messages"][0]["content"]))
            r = random.Random(hashlib.sha256(clave.encode()).hexdigest())
            rating = r.choice(list(NOMBRES))
            texto = json.dumps({"rating": rating, "confianza": round(r.random(), 2), "motivo": "simulado"})
            return type("R", (), {"content": [type("B", (), {"text": texto})()],
                                  "usage": type("U", (), {"input_tokens": 0, "output_tokens": 0})()})()

    def __init__(self):
        self.messages = self._Mensajes()


def ejecutar(args, cliente=None) -> None:
    carpeta = Path(args.carpeta)
    casos = pd.read_csv(carpeta / "casos.csv")
    salida = carpeta / "respuestas.jsonl"
    hechos = set()
    if salida.exists():
        for linea in salida.read_text(encoding="utf-8").splitlines():
            r = json.loads(linea)
            hechos.add((r["caso"], r["brazo"], r["rep"]))
    tareas = [(c, b, k) for c in casos["caso"] for b in ("A", "B") for k in range(args.repeticiones)
              if (c, b, k) not in hechos]
    random.Random(args.semilla).shuffle(tareas)      # A y B se alternan en el tiempo
    if cliente is None:
        if args.simulado:
            cliente = _ClienteSimulado()
        else:
            import anthropic
            cliente = anthropic.Anthropic(max_retries=6)
    modelo = "simulado" if args.simulado else args.modelo
    print(f"{len(tareas)} llamadas pendientes con el modelo {modelo}")
    with salida.open("a", encoding="utf-8") as f:
        for n, (caso, brazo, rep) in enumerate(tareas, 1):
            try:
                resp, t_usada = gb.crear_mensaje(
                    cliente, args.modelo, args.temperatura, max_tokens=400,
                    system=SISTEMA,
                    messages=[{"role": "user", "content": construir_mensaje(carpeta / "casos" / caso, brazo)}],
                )
                texto = "".join(getattr(b, "text", "") for b in resp.content)
            except Exception as exc:  # se reintenta al relanzar
                print(f"  error en {caso} {brazo}: {exc}")
                continue
            fila = {"caso": caso, "brazo": brazo, "rep": rep, "modelo": modelo, "temperatura": t_usada,
                    "hora": datetime.now().isoformat(timespec="seconds"),
                    "tokens_entrada": getattr(resp.usage, "input_tokens", None),
                    "tokens_salida": getattr(resp.usage, "output_tokens", None),
                    "texto": texto, **leer_respuesta(texto)}
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")
            f.flush()
            if n % 25 == 0:
                print(f"  {n}/{len(tareas)}")
    print("Hecho.")


# ---------------------------------------------------------------------------
# 3) Evaluar
# ---------------------------------------------------------------------------

def _precision_recall(conf: np.ndarray) -> tuple[list, list]:
    """Filas = predicción, columnas = realidad."""
    prec = [conf[i, i] / conf[i].sum() if conf[i].sum() else np.nan for i in range(5)]
    rec = [conf[i, i] / conf[:, i].sum() if conf[:, i].sum() else np.nan for i in range(5)]
    return prec, rec


def _tabla_md(m: pd.DataFrame) -> str:
    filas = ["| | " + " | ".join(m.columns) + " |", "|---" * (len(m.columns) + 1) + "|"]
    filas += ["| " + str(i) + " | " + " | ".join(str(v) for v in r) + " |" for i, r in m.iterrows()]
    return "\n".join(filas)


def _pct(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.1%}"


def evaluar(args) -> None:
    carpeta = Path(args.carpeta)
    res_dir = carpeta / "resultados"
    res_dir.mkdir(exist_ok=True)
    casos = pd.read_csv(carpeta / "casos.csv")
    resp = pd.DataFrame([json.loads(l) for l in (carpeta / "respuestas.jsonl").read_text(encoding="utf-8").splitlines()])
    principal = resp[resp["rep"] == 0].drop_duplicates(["caso", "brazo"], keep="last")
    respondidos = principal.groupby("caso")["brazo"].apply(set)
    completos = {c for c, s in respondidos.items() if {"A", "B"} <= s}
    clases = principal.set_index(["caso", "brazo"])["clase"].to_dict()
    df = casos[casos["caso"].isin(completos)].set_index("caso").sort_values("fecha")
    if df.empty:
        sys.exit("Aún no hay casos con respuesta en los dos brazos.")
    pred = {b: [clases.get((c, b)) if isinstance(clases.get((c, b)), str) else None for c in df.index]
            for b in ("A", "B")}
    real = list(df["etiqueta"])
    res = {b: et.resumen(pred[b], real) for b in ("A", "B")}
    recompensa = {b: et.puntuar(pred[b], real) for b in ("A", "B")}
    df["recompensa_A"], df["recompensa_B"] = recompensa["A"], recompensa["B"]
    df.to_csv(res_dir / "casos_puntuados.csv")

    # Curva de recompensa acumulada (casos ordenados por fecha)
    fig, ax = plt.subplots(figsize=(10, 4.5), dpi=100)
    for b, color, nombre in (("A", "#2c7bb6", "A · solo datos"), ("B", "#d7191c", "B · datos + gráfico")):
        ax.plot(np.cumsum(recompensa[b]), color=color, label=nombre)
    ax.axhline(0, color="#999999", linewidth=0.8)
    ax.set_xlabel("Casos (ordenados por fecha)")
    ax.set_ylabel("Recompensa acumulada")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(res_dir / "curva_recompensa.png")
    plt.close(fig)

    # Comparación emparejada B − A
    dif = recompensa["B"] - recompensa["A"]
    n = len(dif)
    rng = np.random.default_rng(args.semilla)
    ic = ic_bootstrap(dif, rng, 10000, b=1.0)          # casos independientes: bloques de longitud 1
    if np.any(dif != 0):
        p_wil = stats.wilcoxon(dif, zero_method="pratt").pvalue
        p_dm = stats.ttest_1samp(dif, 0).pvalue
    else:
        p_wil = p_dm = 1.0
    acierto = {b: np.array([p in CLASES and SENTIDO[p] == SENTIDO[r] for p, r in zip(pred[b], real)]) for b in ("A", "B")}
    mcn = mcnemar(acierto["A"], acierto["B"])
    solo_a, solo_b, p_mcn = mcn["solo_a"], mcn["solo_b"], mcn["p"]
    cambia = np.mean([a != b for a, b in zip(pred["A"], pred["B"])])
    conf_ab = np.zeros((5, 5))
    for a, b in zip(pred["A"], pred["B"]):
        if a in CLASES and b in CLASES:
            conf_ab[CLASES.index(a), CLASES.index(b)] += 1
    kappa_ab = kappa_cuadratica(conf_ab) if conf_ab.sum() else float("nan")

    # Consistencia entre repeticiones, si las hay
    consistencia = ""
    if resp["rep"].max() > 0:
        g = resp.groupby(["caso", "brazo"])["clase"].agg(lambda s: s.nunique(dropna=False) == 1)
        consistencia = f"\nMismo rating en todas las repeticiones: A {g.xs('A', level=1).mean():.1%}, B {g.xs('B', level=1).mean():.1%}.\n"

    # Informe, en el orden: exactitud, matriz de confusión, curva, precisión, recall, conclusión
    L = ["# Experimento del gráfico: resultados\n",
         f"Casos evaluados: {n} · valores: {df['valor'].nunique()} · "
         f"periodo: {df['fecha'].min()} a {df['fecha'].max()} · modelo: {', '.join(sorted(resp['modelo'].unique()))}\n",
         "## 1. Exactitud\n",
         "| Brazo | Exactitud | Acierto de dirección | Sin decisión |", "|---|---|---|---|"]
    for b in ("A", "B"):
        L.append(f"| {b} | {_pct(res[b]['exactitud'])} | {_pct(res[b]['acierto_direccional'])} | {res[b]['sin_decision']} |")
    L.append("\n## 2. Matrices de confusión (filas = predicción, columnas = realidad)\n")
    for b in ("A", "B"):
        L += [f"**Brazo {b}**\n", _tabla_md(res[b]["matriz_confusion"]), ""]
    L += ["## 3. Curva de recompensa acumulada\n", "![Curva](curva_recompensa.png)\n"]
    precs = {b: _precision_recall(res[b]["matriz_confusion"].to_numpy()) for b in ("A", "B")}
    for titulo, k in (("## 4. Precisión por clase\n", 0), ("## 5. Recall por clase\n", 1)):
        L += [titulo, "| Clase | A | B |", "|---|---|---|"]
        for i, c in enumerate(CLASES):
            L.append(f"| {c} | {_pct(precs['A'][k][i])} | {_pct(precs['B'][k][i])} |")
        L.append("")
    L += ["## 6. Recompensa de Trading-R1\n",
          "| Brazo | Media | Al azar | Normalizada | Mejor clase fija | Kappa ponderada |", "|---|---|---|---|---|---|"]
    for b in ("A", "B"):
        r = res[b]
        L.append(f"| {b} | {r['recompensa_media']:+.3f} | {r['recompensa_azar']:+.3f} | "
                 f"{r['recompensa_normalizada']:+.3f} | {r['mejor_clase_fija_a_posteriori']:+.3f} | {r['kappa_ponderada']:+.3f} |")
    L += ["\n## 7. Comparación emparejada (B − A)\n",
          f"- Diferencia media de recompensa: {dif.mean():+.3f} (IC 95 % bootstrap: {ic[0]:+.3f} a {ic[1]:+.3f})",
          f"- Wilcoxon de rangos con signo: p = {p_wil:.3f}",
          f"- Diebold-Mariano (equivale a t emparejada, casos separados): p = {p_dm:.3f}",
          f"- McNemar exacto sobre la dirección: solo acierta A {solo_a}, solo acierta B {solo_b}, p = {p_mcn:.3f}",
          f"- El gráfico cambia el rating en el {cambia:.1%} de los casos (kappa ponderada A-B {kappa_ab:+.3f})",
          consistencia]
    if p_wil < 0.05 and dif.mean() > 0:
        concl = "Añadir el gráfico mejora la recompensa de forma significativa al 5 %."
    elif p_wil < 0.05 and dif.mean() < 0:
        concl = "Añadir el gráfico empeora la recompensa de forma significativa al 5 %."
    else:
        concl = "No hay evidencia, al 5 %, de que añadir el gráfico cambie la calidad de la recomendación."
    L += ["## 8. Conclusión\n", concl,
          "\nEl gráfico no aporta información nueva: muestra los mismos datos que la tabla. "
          "Cualquier diferencia se debe a cómo procesa el modelo cada formato."]
    (res_dir / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:2]))
    print(concl)
    print(f"Informe en {res_dir / 'informe.md'}")


# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="¿Añadir el gráfico mejora la recomendación de Claude?")
    ap.add_argument("--carpeta", default="experimento_grafico", help="carpeta de trabajo")
    ap.add_argument("--semilla", type=int, default=42)
    sub = ap.add_subparsers(dest="paso", required=True)
    p = sub.add_parser("preparar", help="crea los casos anonimizados, sus tablas y gráficos")
    p.add_argument("--valores", required=True, help="tickers de Yahoo separados por comas")
    p.add_argument("--inicio", required=True, help="primera fecha de decisión (AAAA-MM-DD)")
    p.add_argument("--fin", required=True, help="última fecha de decisión (AAAA-MM-DD)")
    p.add_argument("--casos-por-valor", type=int, default=15)
    p.add_argument("--separacion", type=int, default=15,
                   help="sesiones mínimas entre casos del mismo valor (15 evita solapar resultados)")
    p.add_argument("--repeticiones", type=int, default=1, help="solo para estimar el número de llamadas")
    p.add_argument("--csv", help="carpeta con TICKER.csv (Date,Open,High,Low,Close,Volume) en vez de yfinance")
    e = sub.add_parser("ejecutar", help="pide las recomendaciones a Claude")
    fijada = gb.leer_configuracion(gb.CONFIG_AGENTES)
    e.add_argument("--modelo", default=fijada.get("TRADINGAGENTS_DEEP_THINK_LLM"),
                   help="por defecto, el modelo profundo de los agentes")
    e.add_argument("--temperatura", type=float, default=float(fijada.get("TRADINGAGENTS_TEMPERATURE") or 1.0),
                   help="por defecto, la temperatura fijada para los agentes")
    e.add_argument("--repeticiones", type=int, default=1,
                   help="llamadas por caso y brazo; el análisis principal usa la primera")
    e.add_argument("--simulado", action="store_true", help="respuestas al azar, sin API ni coste")
    sub.add_parser("evaluar", help="puntúa y escribe resultados/informe.md")
    args = ap.parse_args()
    {"preparar": preparar, "ejecutar": ejecutar, "evaluar": evaluar}[args.paso](args)


if __name__ == "__main__":
    main()
