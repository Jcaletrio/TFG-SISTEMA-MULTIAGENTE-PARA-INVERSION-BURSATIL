"""
¿Aporta más el debate cuando los analistas no están de acuerdo?

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: febrero de 2027, sobre los logs y registros congelados
Lee: logs de TradingAgents, desacuerdo_analistas/casos.csv, diario humano, precios; todo en solo lectura
Escribe: desacuerdo_analistas/

Pone a prueba la afirmación de AlphaAgents (Zhao et al., 2025, BlackRock): el debate entre
agentes mejora la decisión sobre todo cuando las señales se contradicen. El artículo lo
afirma pero no lo mide. Este script lo mide con los registros de tu TradingAgents.

Para cada ejecución (un valor en una fecha) lee el JSON de estado de TradingAgents
(full_states_log_AAAA-MM-DD.json) y obtiene:
  - la postura de los cuatro analistas (mercado, sentimiento, noticias, fundamental) en una
    escala de −2 (muy bajista) a +2 (muy alcista). La del analista de sentimiento sale de su
    cabecera estructurada; las otras tres las clasifica un LLM leyendo SOLO ese informe;
  - las tres decisiones de la cadena: Research Manager (tras el debate alcista/bajista),
    Trader y Portfolio Manager (tras el debate de riesgo).
Después mide el desacuerdo (conflicto = algún analista alcista y alguno bajista; dispersión =
desviación de las posturas) y compara cada decisión con la que darían los analistas sin
debate (la media de sus posturas), todo puntuado con la etiqueta de Trading-R1
(tfg.comun.etiquetado).

Valor del debate = recompensa del Research Manager − recompensa de la media de los analistas.
Hipótesis de AlphaAgents: ese valor es mayor con conflicto que con acuerdo.

Pasos:
  python -m tfg.lod2_validacion.agentes.desacuerdo_analistas extraer [--logs ~/.tradingagents/logs] [--modelo claude-sonnet-5-5]
  python -m tfg.lod2_validacion.agentes.desacuerdo_analistas revisar --n 40     (muestra para que la etiquetes tú a mano)
  python -m tfg.lod2_validacion.agentes.desacuerdo_analistas evaluar [--revision revision.csv] [--csv carpeta_precios]
Con --simulado, «extraer» asigna posturas al azar y no llama a la API (solo para probar).
Requisitos: pandas, numpy, scipy, matplotlib, anthropic; yfinance si no usas --csv.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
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
from tfg.comun.estadistica import permutacion_medias
from tfg.comun.escala import clase_media
from tfg.comun.precios import _precios
from tfg.comun.registro import ANALISTAS, banda_sentimiento, leer_ejecuciones


POSTURAS = {"muy bajista": -2, "bajista": -1, "neutral": 0, "mixta": 0, "alcista": 1, "muy alcista": 2}
CAPAS = {"analistas": "Media de analistas (sin debate)", "research_manager": "Research Manager",
         "trader": "Trader", "portfolio_manager": "Portfolio Manager"}
MAX_CARACTERES = 12000

INSTRUCCIONES = """Eres un evaluador que clasifica la postura de un informe de análisis bursátil.
Lee SOLO el informe que te doy (puede estar en cualquier idioma) y di qué postura toma el
propio informe sobre la acción para las próximas 1 a 3 semanas:
- "muy alcista" o "alcista" si el informe se inclina a que suba;
- "muy bajista" o "bajista" si se inclina a que baje;
- "neutral" si describe sin inclinarse;
- "mixta" si presenta argumentos fuertes en los dos sentidos sin decidirse.
No adivines la decisión final del sistema: juzga únicamente este informe.
Responde solo con JSON: {"postura": "...", "confianza": número entre 0 y 1,
"frase_clave": "frase corta del informe que justifica la postura"}"""


# ---------------------------------------------------------------------------
# Lectura de los registros de TradingAgents
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Clasificación de posturas con un LLM (con caché)
# ---------------------------------------------------------------------------

class Clasificador:
    def __init__(self, modelo: str, cache: Path, simulado: bool = False, cliente=None):
        self.modelo, self.cache, self.simulado = modelo, cache, simulado
        self.memoria = {}
        if cache.exists():
            for linea in cache.read_text(encoding="utf-8").splitlines():
                r = json.loads(linea)
                self.memoria[r["clave"]] = r
        self.cliente = cliente
        if self.cliente is None and not simulado:
            import anthropic
            self.cliente = anthropic.Anthropic(max_retries=6)

    def postura(self, analista: str, texto: str) -> dict:
        texto = (texto or "").strip()
        if not texto:
            return {"postura": None, "confianza": None, "frase_clave": "", "fuente": "vacío"}
        clave = hashlib.sha256(f"{self.modelo}|{analista}|{texto}".encode()).hexdigest()
        if clave in self.memoria:
            return self.memoria[clave]
        if self.simulado:
            r = random.Random(clave)
            nombre = r.choice(list(POSTURAS))
            res = {"postura": nombre, "confianza": round(r.random(), 2), "frase_clave": "", "fuente": "simulado"}
        else:
            msg, _ = gb.crear_mensaje(
                self.cliente, self.modelo, gb.TEMPERATURA_LOD2, max_tokens=300, system=INSTRUCCIONES,
                messages=[{"role": "user", "content": f"Informe del analista de {analista}:\n\n{texto[:MAX_CARACTERES]}"}])
            salida = "".join(getattr(b, "text", "") for b in msg.content)
            m = re.search(r"\{.*\}", salida, re.S)
            try:
                datos = json.loads(m.group(0)) if m else {}
            except json.JSONDecodeError:
                datos = {}
            nombre = str(datos.get("postura", "")).strip().lower()
            res = {"postura": nombre if nombre in POSTURAS else None, "confianza": datos.get("confianza"),
                   "frase_clave": str(datos.get("frase_clave", ""))[:300], "fuente": self.modelo}
        res["clave"] = clave
        self.memoria[clave] = res
        with self.cache.open("a", encoding="utf-8") as f:
            f.write(json.dumps(res, ensure_ascii=False) + "\n")
        return res


def extraer(args, cliente=None) -> None:
    carpeta = Path(args.carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ejecuciones = leer_ejecuciones(Path(args.logs).expanduser())
    if not ejecuciones:
        sys.exit(f"No hay full_states_log_*.json en {args.logs}")
    clasif = Clasificador("simulado" if args.simulado else args.modelo, carpeta / "posturas_cache.jsonl",
                          args.simulado, cliente)
    filas, textos = [], []
    for n, e in enumerate(ejecuciones, 1):
        fila = {k: e[k] for k in ("valor", "fecha", "research_manager", "trader", "portfolio_manager",
                                  "version", "archivo")}
        for a, texto in e["informes"].items():
            banda = banda_sentimiento(texto) if a == "sentimiento" else None
            if banda is not None:
                fila[f"postura_{a}"], fila[f"fuente_{a}"] = banda, "cabecera estructurada"
                fila[f"mixta_{a}"] = bool(re.search(r"Overall Sentiment:\**\s*\**\s*Mixed", texto, re.I))
            else:
                r = clasif.postura(a, texto)
                fila[f"postura_{a}"] = POSTURAS.get(r["postura"]) if r["postura"] else None
                fila[f"fuente_{a}"] = r["fuente"]
                fila[f"mixta_{a}"] = r["postura"] == "mixta"
                textos.append({"valor": e["valor"], "fecha": e["fecha"], "analista": a,
                               "postura_llm": r["postura"], "frase_clave": r.get("frase_clave", ""),
                               "extracto": texto[:1500].replace("\n", " ")})
        filas.append(fila)
        if n % 20 == 0:
            print(f"  {n}/{len(ejecuciones)} ejecuciones")
    pd.DataFrame(filas).to_csv(carpeta / "casos.csv", index=False)
    pd.DataFrame(textos).to_csv(carpeta / "posturas_llm.csv", index=False)
    print(f"{len(filas)} ejecuciones en {carpeta / 'casos.csv'}")


def revisar(args) -> None:
    carpeta = Path(args.carpeta)
    p = pd.read_csv(carpeta / "posturas_llm.csv")
    muestra = p.sample(min(args.n, len(p)), random_state=args.semilla).copy()
    muestra["postura_humana"] = ""
    muestra = muestra[["valor", "fecha", "analista", "postura_humana", "postura_llm", "frase_clave", "extracto"]]
    muestra.to_csv(carpeta / "revision.csv", index=False)
    print(f"Rellena «postura_humana» en {carpeta / 'revision.csv'} con: {', '.join(POSTURAS)}. "
          "Hazlo sin mirar la columna postura_llm y, si puedes, que lo haga también otra persona.")


# ---------------------------------------------------------------------------
# Evaluación
# ---------------------------------------------------------------------------


def _ic_bootstrap(x: np.ndarray, rng, n=10000) -> tuple[float, float]:
    if len(x) < 2:
        return (np.nan, np.nan)
    medias = rng.choice(x, (n, len(x))).mean(axis=1)
    return tuple(np.percentile(medias, [2.5, 97.5]))


def _kappa(x: list, y: list, ordenes: list) -> float:
    pares = [(a, b) for a, b in zip(x, y) if a in ordenes and b in ordenes]
    if len(pares) < 2:
        return np.nan
    k = len(ordenes)
    conf = np.zeros((k, k))
    for a, b in pares:
        conf[ordenes.index(a), ordenes.index(b)] += 1
    o = conf / conf.sum()
    e = np.outer(o.sum(axis=1), o.sum(axis=0))
    i, j = np.indices((k, k))
    w = (i - j) ** 2 / (k - 1) ** 2
    return float(1 - (w * o).sum() / (w * e).sum()) if (w * e).sum() else np.nan


def _pct(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.1%}"


def _tabla_md(df: pd.DataFrame) -> str:
    filas = ["| | " + " | ".join(map(str, df.columns)) + " |", "|---" * (len(df.columns) + 1) + "|"]
    filas += ["| " + str(i) + " | " + " | ".join(map(str, r)) + " |" for i, r in df.iterrows()]
    return "\n".join(filas)


def evaluar(args) -> None:
    carpeta = Path(args.carpeta)
    df = pd.read_csv(carpeta / "casos.csv")
    df["fecha"] = pd.to_datetime(df["fecha"])
    cols = [f"postura_{a}" for a in ANALISTAS]
    posturas = df[cols].astype(float)
    df["n_analistas"] = posturas.notna().sum(axis=1)
    df["media_analistas"] = posturas.mean(axis=1)
    df["dispersion"] = posturas.std(axis=1, ddof=0)
    df["conflicto"] = (posturas.max(axis=1) > 0) & (posturas.min(axis=1) < 0)
    df["analistas"] = [clase_media(m) for m in df["media_analistas"]]

    # Etiqueta de Trading-R1 para cada ejecución
    inicio = df["fecha"].min().strftime("%Y-%m-%d")
    etiquetas, senales = [], {}
    for valor in df["valor"].unique():
        try:
            senales[valor] = et.senal_diaria(_precios(valor, args))
        except (FileNotFoundError, ValueError, KeyError) as exc:
            print(f"  aviso: {valor} sin precios ({exc})")
    try:
        cortes = et.umbrales_universo(senales, inicio)   # poca historia: umbrales del resto del universo
    except ValueError as exc:
        print(f"  aviso: sin etiquetas ({exc})")
        cortes = {}
    for valor, g in df.groupby("valor"):
        if valor in cortes:
            etiquetas += list(zip(g.index, et.etiquetar(et.senal_en_decisiones(senales[valor], g["fecha"]), cortes[valor][0])))
    df["etiqueta"] = pd.Series(dict(etiquetas), dtype=object)
    d = df[df["etiqueta"].isin(et.CLASES) & (df["n_analistas"] >= 3)].sort_values("fecha").copy()
    if args.una_por_semana:                    # versión conservadora: menos dependencia entre casos
        d = d.groupby(["valor", d["fecha"].dt.to_period("W-FRI")], group_keys=False).head(1)
    if d.empty:
        sys.exit("Ninguna ejecución tiene aún etiqueta (o faltan posturas).")
    for capa in CAPAS:
        pred = [x if isinstance(x, str) else None for x in d[capa]]
        d[f"recompensa_{capa}"] = et.puntuar(pred, list(d["etiqueta"]))
    d["valor_debate"] = d["recompensa_research_manager"] - d["recompensa_analistas"]
    d["valor_cadena"] = d["recompensa_portfolio_manager"] - d["recompensa_analistas"]
    d["rm_corrige"] = d["research_manager"] != d["analistas"]
    dir_r = carpeta / "resultados"
    dir_r.mkdir(exist_ok=True)
    d.drop(columns=[c for c in d.columns if c.startswith("fuente_")]).to_csv(dir_r / "casos_puntuados.csv", index=False)

    rng = np.random.default_rng(args.semilla)
    grupos = {"Conflicto": d[d["conflicto"]], "Acuerdo": d[~d["conflicto"]], "Todos": d}

    # Gráfico: valor del debate acumulado por grupo
    fig, ax = plt.subplots(figsize=(10, 4.5), dpi=100)
    for nombre, color in (("Conflicto", "#d7191c"), ("Acuerdo", "#2c7bb6")):
        g = grupos[nombre]
        if len(g):
            ax.plot(np.cumsum(g["valor_debate"].to_numpy()), color=color, label=f"{nombre} (n={len(g)})")
    ax.axhline(0, color="#999999", linewidth=0.8)
    ax.set_xlabel("Ejecuciones (ordenadas por fecha)")
    ax.set_ylabel("Valor del debate acumulado")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(dir_r / "curva_valor_debate.png")
    plt.close(fig)

    L = ["# ¿Aporta más el debate cuando los analistas discrepan?\n",
         f"Ejecuciones con resultado: {len(d)} · valores: {d['valor'].nunique()} · "
         f"periodo: {d['fecha'].min().date()} a {d['fecha'].max().date()} · "
         f"con conflicto entre analistas: {d['conflicto'].mean():.0%}\n",
         "Conflicto: al menos un analista alcista y otro bajista. Valor del debate: recompensa de "
         "Trading-R1 del Research Manager menos la de la media de los analistas sin debate.\n",
         "## 1. Exactitud por capa\n", "| Capa | " + " | ".join(grupos) + " |", "|---" * (len(grupos) + 1) + "|"]
    for capa, nombre in CAPAS.items():
        celdas = [_pct((g[capa] == g["etiqueta"]).mean()) if len(g) else "-" for g in grupos.values()]
        L.append(f"| {nombre} | " + " | ".join(celdas) + " |")
    pm = et.resumen([x if isinstance(x, str) else None for x in d["portfolio_manager"]], list(d["etiqueta"]))
    L += ["\n## 2. Matriz de confusión del Portfolio Manager (filas = predicción, columnas = realidad)\n",
          _tabla_md(pm["matriz_confusion"]),
          "\n## 3. Valor del debate acumulado\n", "![Curva](curva_valor_debate.png)\n"]
    m = pm["matriz_confusion"].to_numpy()
    for titulo, eje in (("## 4. Precisión por clase del Portfolio Manager\n", 1),
                        ("## 5. Recall por clase del Portfolio Manager\n", 0)):
        L += [titulo, "| Clase | Valor |", "|---|---|"]
        for i, c in enumerate(et.CLASES):
            tot = m[i].sum() if eje == 1 else m[:, i].sum()
            L.append(f"| {c} | {_pct(m[i, i] / tot) if tot else '-'} |")
        L.append("")

    L += ["## 6. Valor del debate y contrastes\n",
          "| Grupo | n | Recompensa media de analistas | Research Manager | Portfolio Manager | "
          "Valor del debate (IC 95 %) | Wilcoxon (valor ≠ 0) | RM cambia la decisión |",
          "|---|---|---|---|---|---|---|---|"]
    for nombre, g in grupos.items():
        if not len(g):
            continue
        v = g["valor_debate"].to_numpy()
        ic = _ic_bootstrap(v, rng)
        p_w = stats.wilcoxon(v, zero_method="pratt").pvalue if np.any(v != 0) and len(v) > 1 else np.nan
        L.append(f"| {nombre} | {len(g)} | {g['recompensa_analistas'].mean():+.3f} | "
                 f"{g['recompensa_research_manager'].mean():+.3f} | {g['recompensa_portfolio_manager'].mean():+.3f} | "
                 f"{v.mean():+.3f} ({ic[0]:+.3f} a {ic[1]:+.3f}) | {p_w:.3f} | {_pct(g['rm_corrige'].mean())} |")
    a, b = grupos["Conflicto"]["valor_debate"].to_numpy(), grupos["Acuerdo"]["valor_debate"].to_numpy()
    p_perm = permutacion_medias(a, b, rng)
    p_mw = stats.mannwhitneyu(a, b).pvalue if len(a) > 1 and len(b) > 1 else np.nan
    rho, p_rho = stats.spearmanr(d["dispersion"], d["valor_debate"]) if d["dispersion"].nunique() > 1 else (np.nan, np.nan)
    dif = a.mean() - b.mean() if len(a) and len(b) else np.nan
    L += ["",
          f"- Diferencia del valor del debate (conflicto − acuerdo): {dif:+.3f}; permutación p = {p_perm:.3f}; "
          f"Mann-Whitney p = {p_mw:.3f}",
          f"- Correlación de Spearman entre dispersión de posturas y valor del debate: {rho:+.3f} (p = {p_rho:.3f})",
          f"- Valor de toda la cadena (Portfolio Manager − analistas), media global: {d['valor_cadena'].mean():+.3f}"]

    # Acuerdo entre analistas y validación del clasificador
    orden = [-2, -1, 0, 1, 2]
    nombres = list(ANALISTAS)
    kap = pd.DataFrame(index=nombres, columns=nombres, dtype=object)
    for x in nombres:
        for y in nombres:
            kap.loc[x, y] = "-" if x == y else f"{_kappa(list(d[f'postura_{x}']), list(d[f'postura_{y}']), orden):+.2f}"
    L += ["\n**Acuerdo entre analistas (kappa ponderada)**\n", _tabla_md(kap)]
    if args.revision:
        rev = pd.read_csv(args.revision)
        rev = rev[rev["postura_humana"].astype(str).str.strip().str.lower().isin(POSTURAS)]
        hum = [POSTURAS[x.strip().lower()] for x in rev["postura_humana"]]
        llm = [POSTURAS.get(str(x).lower()) for x in rev["postura_llm"]]
        k = _kappa(hum, llm, orden)
        exacta = np.mean([h == l for h, l in zip(hum, llm)]) if hum else np.nan
        L += [f"\n**Validación del clasificador:** {len(hum)} posturas revisadas a mano; coincidencia exacta "
              f"{_pct(exacta)}; kappa ponderada {k:+.2f}. Por debajo de 0,6 la medida de desacuerdo no es fiable."]

    if np.isnan(p_perm) or len(a) < 10 or len(b) < 10:
        concl = "Hay muy pocos casos en algún grupo para concluir nada."
    elif p_perm < 0.05 and dif > 0:
        concl = "Se confirma la hipótesis de AlphaAgents: el debate aporta más cuando los analistas discrepan."
    elif p_perm < 0.05 and dif < 0:
        concl = "Ocurre lo contrario de lo que afirma AlphaAgents: el debate aporta menos con conflicto."
    else:
        concl = "No hay evidencia, al 5 %, de que el debate aporte más cuando los analistas discrepan."
    L += ["\n## 7. Conclusión\n", concl,
          ("\nVersión conservadora: una ejecución por valor y semana." if args.una_por_semana else
           "\nOjo: ejecuciones del mismo valor en días seguidos no son independientes, así que los p-valores son "
           "optimistas. Para una versión conservadora, repite con --una-por-semana.")]
    (dir_r / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(concl)
    print(f"Informe en {dir_r / 'informe.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Desacuerdo entre analistas y valor del debate en TradingAgents")
    ap.add_argument("--carpeta", default="desacuerdo_analistas")
    ap.add_argument("--semilla", type=int, default=42)
    sub = ap.add_subparsers(dest="paso", required=True)
    e = sub.add_parser("extraer")
    e.add_argument("--logs", default="~/.tradingagents/logs", help="carpeta con los full_states_log_*.json")
    e.add_argument("--modelo", default=gb.MODELO_LOD2, help="modelo que clasifica las posturas (sin temperatura, esfuerzo fijado)")
    e.add_argument("--simulado", action="store_true", help="posturas al azar, sin API (solo pruebas)")
    r = sub.add_parser("revisar")
    r.add_argument("--n", type=int, default=40)
    v = sub.add_parser("evaluar")
    v.add_argument("--revision", help="revision.csv con la columna postura_humana rellena")
    v.add_argument("--csv", help="carpeta con VALOR.csv (Date,...,Close) en vez de yfinance")
    v.add_argument("--una-por-semana", action="store_true",
                   help="usa solo la primera ejecución de cada valor y semana (p-valores conservadores)")
    args = ap.parse_args()
    {"extraer": extraer, "revisar": revisar, "evaluar": evaluar}[args.paso](args)


if __name__ == "__main__":
    main()
