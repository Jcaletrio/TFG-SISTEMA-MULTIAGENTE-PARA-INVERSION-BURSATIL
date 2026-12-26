"""
Concurso de fuentes (idea de ContestTrade) y auditoría de los stops del Trader (idea de TradingGroup).

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: febrero de 2027, sobre los logs y registros congelados
Lee: logs de TradingAgents, desacuerdo_analistas/casos.csv, diario humano, precios; todo en solo lectura
Escribe: concurso_fuentes/
Middle Office, segunda línea. Todo se calcula después, sobre el registro: no toca el sistema en vivo.

1) concurso — pondera cada fuente de señal por su historial real de aciertos.
   Fuentes: los cuatro analistas (postura de −2 a +2 de desacuerdo_analistas.py), el Research Manager,
   el Trader, el Portfolio Manager, el técnico diario de Investing, tu réplica de Investing, un cruce
   de medias 50/200 y las que añadas con --externas. Referencias (solo en el ranking, nunca en la
   mezcla): tus decisiones (--humano) y «siempre comprar».
   Reglas, una por cada adaptación de ContestTrade:
     - utilidad = recompensa de Trading-R1 de cada señal (comun/etiquetado.py) por encima de la
       que habría obtenido «Hold» en esa misma decisión: Hold hace de «no operar», el cero de
       ContestTrade. Una fuente que no supera a quedarse quieto no recibe peso del concurso;
     - sin información futura: una señal entra en el historial solo cuando su etiqueta ya se conoce
       (15 sesiones después de la entrada) y antes del día en que se calcula el peso;
     - historial completo y común a todos los valores, no una ventana corta: con etiquetas de
       15 sesiones, las decisiones de días seguidos se solapan y casi son la misma observación;
     - sin LightGBM: utilidad prevista û = media / desviación de esos excesos pasados;
     - reparto de ContestTrade: w = max(0, û) / Σ max(0, û) (utilidad nula o negativa → peso 0);
     - contracción a pesos iguales: peso = λ·w + (1 − λ)/N, con λ = n/(n + n0), n = mediana de
       señales ya etiquetadas por fuente. Sin historial, pesos iguales.
   Señal combinada = Σ peso·puntos (de −2 a +2) → clase con los cortes de la media de analistas.
   Compara la señal combinada con pesos iguales, ContestTrade puro (sin contracción), el Portfolio
   Manager, Investing, tus decisiones y la mejor fuente vista a posteriori (techo inalcanzable).
   Pruebas pareadas sobre la diferencia media por fecha (las decisiones de un mismo día están
   correlacionadas): Diebold-Mariano con varianza HAC y corrección de Harvey-Leybourne-Newbold
   (las etiquetas se solapan 15 sesiones), Wilcoxon e intervalo por bootstrap estacionario.

2) stops — audita el stop que propone el Trader (TraderProposal de TradingAgents 0.7.x).
   - Legibilidad y coherencia (stop por debajo del precio en una compra, por encima en una venta).
   - Distancia en unidades de volatilidad, como TradingGroup: σ = desviación de los 10 últimos
     rendimientos logarítmicos diarios hasta el día de la decisión; z = distancia / (σ·√h).
     Probabilidad teórica de que el ruido toque el stop en h sesiones (paseo aleatorio sin tendencia):
     P = 2·Φ(−z). Muy ajustado si P > 50 %; muy holgado si P < 5 %.
   - Calibración: stops tocados de verdad frente a la probabilidad teórica, y «stops en falso»
     (tocados, pero el precio acaba por encima de la entrada).
   - Simulación de las compras del Trader durante h sesiones: sin stop, con el stop del Trader y con
     stops por volatilidad k·σ·√h. Entrada al primer cierre posterior a la fecha (como las etiquetas);
     el stop salta si el mínimo del día lo toca, al stop o a la apertura si abre por debajo.
   Usa precios SIN ajustar (los del día): el stop del Trader es un precio absoluto. Con --csv, pon
   ficheros VALOR.csv con Date,Open,High,Low,Close; con solo Close, el stop salta al cierre.

Uso:
  python -m tfg.lod2_validacion.agentes.concurso_fuentes concurso --casos desacuerdo_analistas/casos.csv \
         [--investing investing.csv] [--replica recomendaciones_replica.csv] \
         [--humano mis_decisiones.csv] [--externas otras_fuentes.csv] [--csv carpeta_precios]
  python -m tfg.lod2_validacion.agentes.concurso_fuentes stops [--logs ~/.tradingagents/logs] [--h 15] [--csv carpeta_precios]
Formatos:
  --investing  fecha,valor,horizonte,senal   (Strong Buy…Strong Sell o compra fuerte…venta fuerte)
  --replica    fecha,valor,rating            (escala de TradingAgents: Buy, Overweight, Hold…)
  --humano     fecha,valor,decision          (comprar / mantener / vender, o SB/B/H/S/SS)
  --externas   fecha,valor,fuente,senal      (número de −2 a 2, SB/B/H/S/SS o palabras de Investing)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

import tfg.comun.etiquetado as et
from tfg.comun.escala import _codigo, _leer_csv, a_clase, clase_media, leer_humano, PUNTOS, SENTIDO, TRES
from tfg.comun.estadistica import _wilcoxon, dm_hac, ic_bootstrap
from tfg.comun.etiquetado import etiquetas
from tfg.comun.precios import _precios
from tfg.comun.presentacion import _estilo, _f, _p, _pct, _tabla_md, FONDO_GRIS, SERIES, TINTA, TINTA2
from tfg.comun.registro import _estados, _rating, CAMPO_ENTRADA, campo_precio, CAMPO_STOP, cargar_decisiones


F_ANALISTA = {"mercado": "Analista de mercado", "sentimiento": "Analista de sentimiento",
              "noticias": "Analista de noticias", "fundamental": "Analista fundamental"}
F_RM, F_TR, F_PM = "Research Manager", "Trader", "Portfolio Manager"
F_INV, F_REP, F_CRUCE = "Investing (técnico diario)", "Réplica de Investing", "Cruce de medias 50/200"
F_HUM, F_SIEMPRE, F_HOLD = "Humano", "Siempre comprar", "Siempre mantener (Hold)"
REFERENCIAS = (F_HUM, F_SIEMPRE, F_HOLD)
DESV_MIN = 0.05                     # suelo de la desviación (ContestTrade usa 0,01 sobre rendimientos)


# ---------------------------------------------------------------------------
# Utilidades comunes
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 1) Concurso de fuentes
# ---------------------------------------------------------------------------


def construir_senales(dec: pd.DataFrame, precios: dict, args) -> pd.DataFrame:
    """Tabla larga: valor, fecha, fuente, clase, puntos (solo pares valor-fecha de TradingAgents)."""
    filas = []
    for r in dec.to_dict("records"):
        v, f = r["valor"], r["fecha"]
        for a, nombre in F_ANALISTA.items():
            filas.append((v, f, nombre, a_clase(r.get(f"postura_{a}"))))
        filas += [(v, f, F_RM, _codigo(r.get("research_manager"))), (v, f, F_TR, _codigo(r.get("trader"))),
                  (v, f, F_PM, _codigo(r.get("portfolio_manager"))), (v, f, F_SIEMPRE, "B"), (v, f, F_HOLD, "H")]
    if not args.sin_cruce:
        for v, g in dec.groupby("valor"):
            p = precios.get(v)
            if p is None:
                continue
            dif = (p.rolling(50).mean() - p.rolling(200).mean()).dropna()
            for f in g["fecha"]:
                hasta = dif[dif.index <= f]
                if len(hasta):
                    filas.append((v, f, F_CRUCE, "B" if hasta.iloc[-1] > 0 else "S"))
    externos = []
    if args.investing:
        x = _leer_csv(args.investing)
        if "horizonte" in x:
            x = x[x["horizonte"].astype(str).str.strip().str.lower() == "diario"]
        externos.append(x.assign(fuente=F_INV, clase=x["senal"].map(a_clase)))
    if args.replica:
        x = _leer_csv(args.replica)
        externos.append(x.assign(fuente=F_REP, clase=x["rating"].astype(str).str.strip().map(et.MAPA_TRADINGAGENTS)))
    if args.humano:
        externos.append(leer_humano(args.humano).assign(fuente=F_HUM))
    if args.externas:
        x = _leer_csv(args.externas)
        externos.append(x.assign(clase=x["senal"].map(a_clase)))
    claves = set(zip(dec["valor"], dec["fecha"]))
    for x in externos:
        malas = x["clase"].isna().sum()
        if malas:
            print(f"  aviso: {malas} señales de {x['fuente'].iloc[0]} no reconocidas se ignoran")
        x = x.dropna(subset=["clase"]).drop_duplicates(["valor", "fecha", "fuente"], keep="last")
        fuera = sum((v, f) not in claves for v, f in zip(x["valor"], x["fecha"]))
        if fuera:
            print(f"  aviso: {fuera} señales de {x['fuente'].iloc[0]} no coinciden con ninguna decisión")
        filas += [t for t in zip(x["valor"], x["fecha"], x["fuente"], x["clase"]) if (t[0], t[1]) in claves]
    s = pd.DataFrame(filas, columns=["valor", "fecha", "fuente", "clase"]).dropna(subset=["clase"])
    s = s.drop_duplicates(["valor", "fecha", "fuente"], keep="last").reset_index(drop=True)
    s["puntos"] = s["clase"].map(PUNTOS)
    return s


def pesos_en(hist: pd.DataFrame, mezcla: list, n0: float) -> pd.DataFrame:
    filas = []
    for f in mezcla:
        x = hist.loc[hist["fuente"] == f, "exceso"].to_numpy()
        n = len(x)
        desv = max(float(np.std(x, ddof=1)), DESV_MIN) if n >= 2 else np.nan
        filas.append({"fuente": f, "n": n, "media": x.mean() if n else np.nan, "desv": desv,
                      "utilidad": x.mean() / desv if n >= 2 else 0.0})
    w = pd.DataFrame(filas).set_index("fuente")
    pos = w["utilidad"].clip(lower=0)
    w["peso_concurso"] = pos / pos.sum() if pos.sum() > 0 else 0.0
    n_t = float(w["n"].median())
    lam = n_t / (n_t + n0) if n_t > 0 else 0.0
    w["lambda"] = lam
    w["peso"] = lam * w["peso_concurso"] + (1 - lam) / len(w)
    return w


def _combinar(puntos: pd.Series, w: pd.Series) -> float:
    """Media ponderada de las fuentes presentes, escalada a la masa total de pesos (≤ 1)."""
    comunes = puntos.index.intersection(w.index)
    if not len(comunes):
        return np.nan
    wa = w[comunes]
    if wa.sum() <= 0:
        return 0.0
    return float((wa * puntos[comunes]).sum() / wa.sum() * w.sum())


def concurso(args) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta) / "concurso"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec = cargar_decisiones(args)
    precios = {}
    for v in dec["valor"].unique():
        try:
            precios[v] = _precios(v, args)
        except Exception as exc:  # sin datos de ese valor
            print(f"  aviso: sin precios de {v} ({exc})")
    inicio = args.inicio or dec["fecha"].min().strftime("%Y-%m-%d")
    sen = construir_senales(dec, precios, args)
    lab = etiquetas(dec, precios, inicio)
    sen = sen.merge(lab, on=["valor", "fecha"], how="left")
    sen["recompensa"] = et.puntuar(list(sen["clase"]), list(sen["etiqueta"]))
    sen["exceso"] = sen["recompensa"] - et.puntuar(["H"] * len(sen), list(sen["etiqueta"]))
    sen["acierto"] = [np.nan if r not in et.CLASES else float(SENTIDO[c] == SENTIDO[r])
                      for c, r in zip(sen["clase"], sen["etiqueta"])]
    fuentes = list(dict.fromkeys(sen["fuente"]))
    mezcla = [f.strip() for f in args.mezcla.split(",")] if args.mezcla else [f for f in fuentes if f not in REFERENCIAS]
    mezcla = [f for f in mezcla if f in fuentes]
    if len(mezcla) < 2:
        sys.exit("Hacen falta al menos dos fuentes en la mezcla.")

    # Pesos de cada día con lo que se sabía ese día
    conocidas = sen[sen["fuente"].isin(mezcla) & sen["recompensa"].notna()]
    historico, combinadas = [], []
    for f in sorted(sen["fecha"].unique()):
        w = pesos_en(conocidas[conocidas["conocida_en"] < f], mezcla, args.n0)
        historico.append(w.reset_index().assign(fecha=f))
        dia = sen[sen["fecha"] == f]
        for v, g in dia.groupby("valor"):
            pts = g.set_index("fuente")["puntos"]
            en_mezcla = pts[pts.index.isin(mezcla)]
            combinadas.append({"valor": v, "fecha": f, "activo": w["n"].median() > 0, "lambda": w["lambda"].iloc[0],
                               "puntos_concurso": _combinar(pts, w["peso"]),
                               "puntos_puro": _combinar(pts, w["peso_concurso"]),
                               "puntos_iguales": en_mezcla.mean() if len(en_mezcla) else np.nan})
    historico = pd.concat(historico, ignore_index=True)
    fin = (conocidas["conocida_en"].max() + pd.Timedelta(days=1)) if len(conocidas) else sen["fecha"].max()
    w_final = pesos_en(conocidas[conocidas["conocida_en"] < fin], mezcla, args.n0)

    comb = pd.DataFrame(combinadas).merge(lab, on=["valor", "fecha"], how="left")
    metodos = {"Concurso": "concurso", "Pesos iguales": "iguales", "ContestTrade puro": "puro"}
    for nombre, k in metodos.items():
        comb[f"clase_{k}"] = [clase_media(x) for x in comb[f"puntos_{k}"]]
        comb[nombre] = et.puntuar(list(comb[f"clase_{k}"]), list(comb["etiqueta"]))
    piv = sen.pivot_table(index=["valor", "fecha"], columns="fuente", values="recompensa", aggfunc="first")
    comb = comb.merge(piv.reset_index(), on=["valor", "fecha"], how="left")
    activos = comb[comb["activo"] & comb["etiqueta"].notna()]
    mejor = None
    if len(activos):
        medias = {f: activos[f].mean() for f in mezcla if f in activos and activos[f].notna().sum() >= 5}
        if medias:
            mejor = max(medias, key=medias.get)
            comb["Mejor fuente a posteriori"] = comb[mejor]
            activos = comb[comb["activo"] & comb["etiqueta"].notna()]
    comb.to_csv(carpeta / "senal_combinada.csv", index=False)
    historico.to_csv(carpeta / "pesos_diarios.csv", index=False)
    sen.to_csv(carpeta / "senales_puntuadas.csv", index=False)

    # Ranking de fuentes (todo el periodo etiquetado)
    filas = []
    for f in fuentes:
        x = sen[(sen["fuente"] == f) & sen["recompensa"].notna()]
        if x.empty:
            continue
        diaria = x.groupby("fecha")["recompensa"].mean()
        lo, hi = ic_bootstrap(diaria, rng)
        filas.append({"Fuente": f + (" (referencia)" if f in REFERENCIAS else ""), "n": len(x),
                      "_media": x["recompensa"].mean(), "Recompensa media": _f(x["recompensa"].mean()),
                      "IC 95 % (bootstrap estacionario)": f"[{_f(lo)}, {_f(hi)}]", "Frente a Hold": _f(x["exceso"].mean()),
                      "Acierto de dirección": _pct(x["acierto"].mean()),
                      "Utilidad final û": _f(w_final.loc[f, "utilidad"], 2) if f in w_final.index else "-",
                      "Peso final": _pct(w_final.loc[f, "peso"]) if f in w_final.index else "-"})
    ranking = pd.DataFrame(filas).sort_values("_media", ascending=False).drop(columns="_media")
    ranking.insert(0, "#", range(1, len(ranking) + 1))

    # Comparaciones pareadas (periodo activo)
    comps = ["Pesos iguales", "ContestTrade puro", F_PM, F_INV, F_HUM] + (["Mejor fuente a posteriori"] if mejor else [])
    filas_c, diarias = [], {}
    for c in comps:
        if c not in activos:
            continue
        x = activos.dropna(subset=["Concurso", c])
        if len(x) < 10:
            continue
        d = (x["Concurso"] - x[c]).groupby(x["fecha"]).mean()
        diarias[c] = d
        lo, hi = ic_bootstrap(d, rng)
        est, p_dm = dm_hac(d.to_numpy(), et.SESIONES_MAX)
        filas_c.append({"Concurso frente a": c + (f" ({mejor})" if c == "Mejor fuente a posteriori" else ""),
                        "Decisiones": len(x), "Fechas": len(d), "Concurso": _f(x["Concurso"].mean()), "Otro": _f(x[c].mean()),
                        "Diferencia por fecha": _f(d.mean()), "IC 95 % (bootstrap estacionario)": f"[{_f(lo)}, {_f(hi)}]",
                        "p Diebold-Mariano": _p(p_dm), "p Wilcoxon": _p(_wilcoxon(d))})
    tabla_c = pd.DataFrame(filas_c)

    # Correlación entre fuentes (Spearman sobre los puntos)
    pts = sen[sen["fuente"].isin(mezcla)].pivot_table(index=["valor", "fecha"], columns="fuente", values="puntos")
    cor = pts.corr(method="spearman", min_periods=10)
    pares = [(a, b, cor.loc[a, b]) for i, a in enumerate(cor.columns) for b in cor.columns[i + 1:]
             if not np.isnan(cor.loc[a, b])]
    pares.sort(key=lambda t: -abs(t[2]))

    _grafico_pesos(historico, mezcla, comb, carpeta / "pesos_por_fuente.png")
    _grafico_acumulado(activos, [m for m in ("Concurso", "Pesos iguales", F_PM, F_HUM) if m in activos],
                       carpeta / "recompensa_acumulada.png")

    # Informe
    primer_activo = comb.loc[comb["activo"], "fecha"].min() if comb["activo"].any() else None
    L = ["# Concurso de fuentes: pesos por historial real de aciertos\n",
         f"Decisiones: {len(dec)} ({dec['valor'].nunique()} valores, {dec['fecha'].min():%d/%m/%Y} – "
         f"{dec['fecha'].max():%d/%m/%Y}) · con etiqueta: {int(lab['etiqueta'].notna().sum())} · "
         f"fuentes en la mezcla: {len(mezcla)} · n0 = {args.n0:g}\n",
         "Primer día con historial (antes, pesos iguales): "
         + (f"{primer_activo:%d/%m/%Y}" if primer_activo is not None else "ninguno") +
         f" · decisiones etiquetadas en el periodo activo: {len(activos)}\n",
         "## 1. Ranking de fuentes\n",
         "Recompensa de Trading-R1 de cada fuente sobre sus decisiones ya etiquetadas. El intervalo usa el "
         "bootstrap estacionario (Politis y Romano, 1994). «Frente a Hold» es lo que gana o pierde frente a quedarse quieto en las mismas "
         "decisiones; el concurso solo da peso a quien lo supera. «Utilidad final» y «peso final» son los que "
         "tendría cada fuente con todo el historial.\n",
         _tabla_md(ranking),
         "\n## 2. Evolución de los pesos\n",
         "![Pesos por fuente](pesos_por_fuente.png)\n",
         "Pesos finales: " + ", ".join(f"{f} {_pct(w_final.loc[f, 'peso'])}" for f in
                                      w_final.sort_values("peso", ascending=False).index[:3]) +
         f" (λ final = {w_final['lambda'].iloc[0]:.2f}; con pesos iguales cada fuente tendría {_pct(1 / len(mezcla))}).",
         "\n## 3. ¿Mejora la señal combinada?\n",
         "Diferencia media por fecha entre la recompensa del concurso y la de cada alternativa, en el periodo "
         "activo. Positiva = gana el concurso. Diebold-Mariano usa varianza HAC porque las etiquetas se solapan.\n",
         _tabla_md(tabla_c) if len(tabla_c) else "No hay suficientes decisiones etiquetadas en el periodo activo.",
         "\n![Recompensa acumulada](recompensa_acumulada.png)\n",
         "## 4. Fuentes que dicen lo mismo\n",
         "Pares con más correlación (Spearman entre sus señales): " +
         ("; ".join(f"{a} – {b}: {c:+.2f}" for a, b, c in pares[:5]) if pares else "sin datos suficientes") +
         ". Si la cadena de TradingAgents repite lo mismo, el concurso tiene menos que elegir.",
         "\n## 5. Conclusión\n"]
    fila_ig = tabla_c[tabla_c["Concurso frente a"] == "Pesos iguales"] if len(tabla_c) else pd.DataFrame()
    if len(fila_ig):
        d_ig = diarias["Pesos iguales"].mean()
        _, p_ig = dm_hac(diarias["Pesos iguales"].to_numpy(), et.SESIONES_MAX)
        if p_ig < 0.05 and d_ig > 0:
            L.append(f"Ponderar por historial mejora a los pesos iguales ({_f(d_ig)} de recompensa por fecha, "
                     f"p = {_p(p_ig)}): el historial reciente de cada fuente sí anticipa su acierto.")
        elif p_ig < 0.05:
            L.append(f"Ponderar por historial empeora frente a los pesos iguales ({_f(d_ig)} por fecha, p = {_p(p_ig)}): "
                     "el historial reciente no anticipa el acierto y perseguirlo cuesta.")
        else:
            L.append(f"No hay diferencia significativa entre ponderar por historial y usar pesos iguales "
                     f"({_f(d_ig)} por fecha, p = {_p(p_ig)}). Es coherente con que las medias simples son difíciles "
                     "de batir (DeMiguel et al., 2009); el ranking sigue sirviendo como cuadro de mando del Middle Office.")
    else:
        L.append("Aún no hay suficientes decisiones etiquetadas en el periodo activo para contrastar el concurso.")
    if mejor:
        L.append(f"\nLa mejor fuente vista a posteriori es {mejor}; es un techo que nadie podía elegir de antemano.")
    if w_final["peso_concurso"].sum() == 0:
        L.append("\nNinguna fuente supera a quedarse en Hold con todo el historial: como en ContestTrade, el "
                 "concurso no reparte peso y la señal combinada tiende a Hold.")
    L.append("\nLos pesos no se han mostrado durante el periodo en vivo: todo está calculado después, día a día, "
             "solo con etiquetas ya conocidas.")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[1:3]))
    print(_tabla_md(ranking))
    if len(tabla_c):
        print(_tabla_md(tabla_c))
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_pesos(hist: pd.DataFrame, mezcla: list, comb: pd.DataFrame, ruta: Path) -> None:
    """Un panel por fuente (más de ocho series no se distinguen en un solo gráfico)."""
    ncol = 4
    nfil = int(np.ceil(len(mezcla) / ncol))
    fig, ejes = plt.subplots(nfil, ncol, figsize=(12, 2.3 * nfil + 0.6), dpi=110, sharex=True, sharey=True)
    ejes = np.atleast_1d(ejes).ravel()
    tope = max(hist["peso"].max() * 1.1, 2 / len(mezcla))
    inactivas = comb.loc[~comb["activo"], "fecha"]
    for ax, f in zip(ejes, mezcla):
        h = hist[hist["fuente"] == f].sort_values("fecha")
        _estilo(ax)
        if len(inactivas):
            ax.axvspan(inactivas.min(), inactivas.max(), color=FONDO_GRIS, lw=0)
        ax.axhline(1 / len(mezcla), color="#9c9c9c", lw=1, ls=(0, (4, 3)))
        ax.plot(h["fecha"], h["peso"], color=SERIES[0], lw=1.6)
        ax.set_title(f, fontsize=9, color=TINTA, loc="left")
        ax.set_ylim(0, tope)
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
        ax.tick_params(axis="x", labelrotation=30)
    for ax in ejes[len(mezcla):]:
        ax.set_visible(False)
    fig.suptitle("Peso de cada fuente en la señal combinada (línea discontinua: pesos iguales; "
                 "zona gris: sin historial)", fontsize=10, color=TINTA, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def _grafico_acumulado(activos: pd.DataFrame, metodos: list, ruta: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=110)
    _estilo(ax)
    for i, m in enumerate(metodos):
        s = activos.dropna(subset=[m]).groupby("fecha")[m].mean().cumsum()
        if s.empty:
            continue
        ax.plot(s.index, s.values, color=SERIES[i], lw=1.8, label=m)
        ax.annotate(m, (s.index[-1], s.values[-1]), xytext=(6, 0), textcoords="offset points",
                    color=TINTA, fontsize=8, va="center")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.set_ylabel("Recompensa media diaria acumulada", color=TINTA2, fontsize=9)
    ax.legend(frameon=False, fontsize=8, loc="upper left", labelcolor=TINTA)
    ax.margins(x=0.12)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2) Auditoría de los stops del Trader
# ---------------------------------------------------------------------------


def leer_trader(carpeta: Path) -> pd.DataFrame:
    filas = []
    for ruta in sorted(carpeta.rglob("full_states_log_*.json")):
        try:
            estados = _estados(ruta)
        except (ValueError, UnicodeDecodeError) as exc:
            print(f"  aviso: no se puede leer {ruta}: {exc}")
            continue
        for e in estados:
            t = e.get("trader_investment_plan") or ""
            entrada, _ = campo_precio(t, CAMPO_ENTRADA)
            stop, tipo = campo_precio(t, CAMPO_STOP)
            filas.append({"valor": e.get("company_of_interest"), "fecha": str(e.get("trade_date"))[:10],
                          "accion": _rating(t, "Action", TRES), "entrada_trader": entrada,
                          "stop": stop, "tipo_stop": tipo})
    df = pd.DataFrame(filas)
    if df.empty:
        sys.exit(f"No hay full_states_log_*.json en {carpeta}")
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.normalize()
    return df.drop_duplicates(["valor", "fecha"], keep="last").reset_index(drop=True)


def _ohlc(valor: str, args) -> pd.DataFrame:
    if args.csv:
        df = pd.read_csv(Path(args.csv) / f"{valor}.csv", index_col=0, parse_dates=True)
    else:
        import yfinance as yf
        df = yf.download(valor, start="2015-01-01", auto_adjust=False, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df = df[~df.index.duplicated()].sort_index()
    return df[[c for c in ("Open", "High", "Low", "Close") if c in df]].dropna(subset=["Close"])


def simular(entrada: float, dias: pd.DataFrame, stop: float | None = None,
            objetivo: float | None = None) -> tuple[float, bool]:
    """Rentabilidad de una compra mantenida hasta el último día de `dias`, o hasta que salte el stop."""
    hay_ohlc = {"Open", "High", "Low"} <= set(dias.columns)
    for d in dias.itertuples():
        bajo, alto = (d.Low, d.High) if hay_ohlc else (d.Close, d.Close)
        if stop is not None and bajo <= stop:                 # el stop va primero (prudente)
            salida = min(d.Open, stop) if hay_ohlc else d.Close
            return salida / entrada - 1, True
        if objetivo is not None and alto >= objetivo:
            salida = max(d.Open, objetivo) if hay_ohlc else d.Close
            return salida / entrada - 1, False
    return dias["Close"].iloc[-1] / entrada - 1, False


def stops(args) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta) / "stops"
    carpeta.mkdir(parents=True, exist_ok=True)
    tr = leer_trader(Path(args.logs).expanduser())
    h = args.h
    raiz = np.sqrt(h)
    ks = [float(k) for k in args.k_stop.split(",")]
    precios, filas, sims = {}, [], []
    for r in tr.to_dict("records"):
        v = r["valor"]
        r["stop"] = r["stop"] if pd.notna(r["stop"]) else None
        r["entrada_trader"] = r["entrada_trader"] if pd.notna(r["entrada_trader"]) else None
        if v not in precios:
            try:
                precios[v] = _ohlc(v, args)
            except Exception as exc:
                print(f"  aviso: sin precios de {v} ({exc})")
                precios[v] = None
        px = precios[v]
        fila = dict(r)
        if px is None:
            filas.append({**fila, "banda": "sin precios"})
            continue
        c = px["Close"]
        hasta = c[c.index <= r["fecha"]]
        rets = np.log(hasta).diff().dropna().iloc[-10:]
        sigma = float(rets.std(ddof=1)) if len(rets) == 10 else np.nan
        ref = r["entrada_trader"] or (float(hasta.iloc[-1]) if len(hasta) else np.nan)
        fila.update(sigma10=sigma, referencia=ref)
        largo = r["accion"] != "S"
        if r["tipo_stop"] == "porcentaje":
            fila["banda"] = "en porcentaje (TradingAgents lo descarta)"
        elif r["stop"] is None:
            fila["banda"] = "sin stop"
        elif np.isnan(sigma) or np.isnan(ref):
            fila["banda"] = "sin historia de precios"
        else:
            dist = np.log(ref / r["stop"]) if largo else np.log(r["stop"] / ref)
            fila["distancia"] = dist
            if dist <= 0:
                fila["banda"] = "incoherente (lado equivocado)"
            else:
                z = dist / (sigma * raiz)
                prob = 2 * stats.norm.sf(z)
                fila.update(z=z, p_toque=prob, banda="muy ajustado" if prob > args.p_alta else
                            "muy holgado" if prob < args.p_baja else "razonable")
        # Lo que pasó después (solo compras)
        pos = c.index.searchsorted(r["fecha"], side="right")
        if r["accion"] == "B" and pos + h < len(c) and not np.isnan(sigma):
            entrada = float(c.iloc[pos])
            dias = px.iloc[pos + 1: pos + h + 1]
            fila["entrada_real"] = entrada
            ret, _ = simular(entrada, dias)
            sims.append({"valor": v, "fecha": r["fecha"], "estrategia": "Sin stop", "rentabilidad": ret, "tocado": False})
            for k in ks:
                obj = entrada * np.exp(args.k_objetivo * sigma * raiz) if args.k_objetivo > 0 else None
                ret, toc = simular(entrada, dias, entrada * np.exp(-k * sigma * raiz), obj)
                sims.append({"valor": v, "fecha": r["fecha"], "estrategia": f"Volatilidad k = {k:g}",
                             "rentabilidad": ret, "tocado": toc})
            if r["stop"] is not None and r["stop"] < entrada:
                ret, toc = simular(entrada, dias, r["stop"])
                sims.append({"valor": v, "fecha": r["fecha"], "estrategia": "Stop del Trader",
                             "rentabilidad": ret, "tocado": toc})
                z_real = np.log(entrada / r["stop"]) / (sigma * raiz)
                fila.update(z_real=z_real, p_teorica_real=2 * stats.norm.sf(z_real), tocado=toc,
                            en_falso=bool(toc and dias["Close"].iloc[-1] >= entrada))
            elif r["stop"] is not None:
                fila["stop_sobre_entrada_real"] = True
        filas.append(fila)
    df = pd.DataFrame(filas)
    sim = pd.DataFrame(sims, columns=["valor", "fecha", "estrategia", "rentabilidad", "tocado"])
    df.to_csv(carpeta / "stops_auditados.csv", index=False)
    sim.to_csv(carpeta / "simulacion.csv", index=False)

    # 1. Legibilidad por acción
    nombres = {"B": "Buy", "H": "Hold", "S": "Sell"}
    leg = []
    for a, g in df.groupby(df["accion"].fillna("?")):
        leg.append({"Acción del Trader": nombres.get(a, "ilegible"), "Ejecuciones": len(g),
                    "Con stop (precio)": _pct((g["tipo_stop"] == "precio").mean()),
                    "En porcentaje": _pct((g["tipo_stop"] == "porcentaje").mean()),
                    "Sin stop": _pct((g["tipo_stop"] == "sin dato").mean())})
    con = df[df["tipo_stop"] == "precio"]
    orden = ["muy ajustado", "razonable", "muy holgado", "incoherente (lado equivocado)", "sin historia de precios"]
    bandas = pd.DataFrame([{"Banda": b, "Stops": int((con["banda"] == b).sum()),
                            "%": _pct((con["banda"] == b).mean() if len(con) else np.nan)} for b in orden])
    val = con[con["z"].notna()] if "z" in con else con.iloc[0:0]
    cal = df[df.get("tocado").notna()] if "tocado" in df else df.iloc[0:0]

    # Simulación y comparaciones (diferencia media por fecha)
    filas_s = []
    for e, g in sim.groupby("estrategia", sort=False):
        filas_s.append({"Estrategia": e, "Compras": len(g), "Media": _pct(g["rentabilidad"].mean(), 2),
                        "Mediana": _pct(g["rentabilidad"].median(), 2), "Peor": _pct(g["rentabilidad"].min(), 2),
                        "Desviación": _pct(g["rentabilidad"].std(), 2), "Stop tocado": _pct(g["tocado"].mean())})
    tabla_s = pd.DataFrame(filas_s)
    piv = sim.pivot_table(index=["valor", "fecha"], columns="estrategia", values="rentabilidad")
    ref_vol = f"Volatilidad k = {args.k_ref:g}"
    filas_c = []
    for a, b in (("Stop del Trader", "Sin stop"), ("Stop del Trader", ref_vol), (ref_vol, "Sin stop")):
        if a not in piv or b not in piv:
            continue
        x = piv[[a, b]].dropna().reset_index()
        if len(x) < 10:
            continue
        d = (x[a] - x[b]).groupby(x["fecha"]).mean()
        lo, hi = ic_bootstrap(d, rng)
        _, p_dm = dm_hac(d.to_numpy(), h)
        filas_c.append({"Comparación": f"{a} − {b}", "Compras": len(x), "Diferencia por fecha": _pct(d.mean(), 2),
                        "IC 95 % (bootstrap estacionario)": f"[{_pct(lo, 2)}, {_pct(hi, 2)}]", "p Diebold-Mariano": _p(p_dm),
                        "p Wilcoxon": _p(_wilcoxon(d))})
    tabla_c = pd.DataFrame(filas_c)
    _grafico_stops(val, cal, args, carpeta / "stops_distancia.png")

    L = ["# Auditoría de los stops del Trader\n",
         f"Ejecuciones: {len(df)} · con stop en precio: {len(con)} · horizonte supuesto h = {h} sesiones "
         f"(el Trader no da plazo) · σ = desviación de los 10 últimos rendimientos diarios\n",
         "## 1. ¿Propone stop?\n", _tabla_md(pd.DataFrame(leg)),
         "\n## 2. ¿Está bien colocado?\n",
         f"Probabilidad teórica de que el ruido toque el stop en {h} sesiones, P = 2·Φ(−z), con z = distancia / (σ·√h). "
         f"Muy ajustado: P > {args.p_alta:.0%}; muy holgado: P < {args.p_baja:.0%}.\n",
         _tabla_md(bandas)]
    if len(val):
        L.append(f"\nMediana de la distancia: {_pct(val['distancia'].median())} del precio, {val['z'].median():.2f} "
                 f"desviaciones de {h} sesiones (σ diaria mediana {_pct(val['sigma10'].median(), 2)}); "
                 f"probabilidad teórica mediana de toque {_pct(val['p_toque'].median())}.")
    L += ["\n![Distancia de los stops](stops_distancia.png)\n", "## 3. ¿Qué pasó después?\n"]
    if len(cal):
        tocados = cal["tocado"].astype(bool)
        L.append(f"En {len(cal)} compras con stop y {h} sesiones ya transcurridas, el stop se tocó en el "
                 f"{_pct(tocados.mean())} de los casos, frente al {_pct(cal['p_teorica_real'].mean())} que predice "
                 f"la volatilidad. De los tocados, el {_pct(cal.loc[tocados, 'en_falso'].mean() if tocados.any() else np.nan)} "
                 "fueron en falso: el precio terminó por encima de la entrada.")
    else:
        L.append("Aún no hay compras con stop cuyo plazo haya terminado.")
    if "stop_sobre_entrada_real" in df:
        n_sobre = int(df["stop_sobre_entrada_real"].fillna(False).sum())
        if n_sobre:
            L.append(f"\n{n_sobre} stops quedaban por encima del precio real de entrada (saltarían al instante); "
                     "no entran en la simulación.")
    L += ["\n## 4. Simulación de las compras\n",
          "Entrada al primer cierre posterior a la decisión; salida al stop (o a la apertura si abre por debajo) "
          f"o al cierre de la sesión {h}." + (f" Objetivo de beneficio en {args.k_objetivo:g}·σ·√h." if args.k_objetivo > 0 else "") + "\n",
          _tabla_md(tabla_s) if len(tabla_s) else "Sin compras que simular.",
          "\n" + (_tabla_md(tabla_c) if len(tabla_c) else "Pocas compras para comparar estrategias."),
          "\n## 5. Conclusión\n"]
    if len(val):
        aj = (con["banda"] == "muy ajustado").mean()
        ho = (con["banda"] == "muy holgado").mean()
        inc = (con["banda"] == "incoherente (lado equivocado)").mean()
        L.append(f"De los stops con precio, el {_pct(aj)} están muy ajustados para la volatilidad del valor, el "
                 f"{_pct(ho)} muy holgados y el {_pct(inc)} en el lado equivocado del precio. " + ("El Trader coloca stops que el ruido normal salta con facilidad; "
                                              "conviene calcularlos con código a partir de la volatilidad."
                                              if aj >= 0.3 else "La mayoría de los stops son coherentes con la volatilidad."))
    L.append("\nLos multiplicadores de volatilidad son una elección tuya (TradingGroup no publica los suyos): "
             "la tabla de la simulación sirve de análisis de sensibilidad.")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[1:2]))
    print(_tabla_md(bandas))
    if len(tabla_s):
        print(_tabla_md(tabla_s))
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_stops(val: pd.DataFrame, cal: pd.DataFrame, args, ruta: Path) -> None:
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4), dpi=110)
    for ax in (a1, a2):
        _estilo(ax)
    z_alta, z_baja = stats.norm.isf(args.p_alta / 2), stats.norm.isf(args.p_baja / 2)
    if len(val):
        z = val["z"].clip(upper=4)
        alturas, _, _ = a1.hist(z, bins=np.arange(0, 4.25, 0.25), color=SERIES[0], edgecolor="white", linewidth=2)
        a1.set_ylim(0, max(alturas.max(), 1) * 1.2)
        for zz, txt in ((z_alta, "muy ajustado ←"), (z_baja, "→ muy holgado")):
            a1.axvline(zz, color="#9c9c9c", ls=(0, (4, 3)), lw=1)
            a1.annotate(txt, (zz, 1), xycoords=("data", "axes fraction"), xytext=(4 if "→" in txt else -4, -12),
                        textcoords="offset points", ha="left" if "→" in txt else "right", fontsize=8, color=TINTA2)
    a1.set_xlabel(f"Distancia del stop en desviaciones de {args.h} sesiones (z)", color=TINTA2, fontsize=9)
    a1.set_ylabel("Stops", color=TINTA2, fontsize=9)
    a1.set_title("Dónde pone el stop el Trader", fontsize=10, color=TINTA, loc="left")
    malla = np.linspace(0.01, 4, 200)
    a2.plot(malla, 2 * stats.norm.sf(malla), color="#9c9c9c", lw=1.6, label="Teórico: 2·Φ(−z)")
    if len(cal) >= 5:
        q = min(6, len(cal) // 5)
        grupos = pd.qcut(cal["z_real"], q, duplicates="drop")
        obs = cal.groupby(grupos, observed=True).agg(z=("z_real", "median"), toque=("tocado", "mean"), n=("tocado", "size"))
        a2.scatter(obs["z"], obs["toque"], s=50, color=SERIES[0], edgecolor="white", linewidth=1.5, zorder=3,
                   label="Observado (grupos por z)")
    a2.set_xlim(0, 4)
    a2.set_ylim(0, 1.02)
    a2.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    a2.set_xlabel("z en la entrada real", color=TINTA2, fontsize=9)
    a2.set_ylabel("Stops tocados", color=TINTA2, fontsize=9)
    a2.set_title("¿Se tocan tanto como predice la volatilidad?", fontsize=10, color=TINTA, loc="left")
    a2.legend(frameon=False, fontsize=8, labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description="Concurso de fuentes y auditoría de los stops del Trader")
    ap.add_argument("--carpeta", default="concurso_fuentes")
    ap.add_argument("--csv", help="carpeta con VALOR.csv (Date,Open,High,Low,Close) en vez de yfinance")
    ap.add_argument("--semilla", type=int, default=42)
    sub = ap.add_subparsers(dest="paso", required=True)
    c = sub.add_parser("concurso")
    c.add_argument("--casos", default="desacuerdo_analistas/casos.csv", help="casos.csv de desacuerdo_analistas.py")
    c.add_argument("--logs", help="si no hay casos.csv, carpeta de logs de TradingAgents")
    c.add_argument("--investing", help="CSV fecha,valor,horizonte,senal")
    c.add_argument("--replica", help="recomendaciones_replica.csv de replica_investing.py")
    c.add_argument("--humano", help="CSV fecha,valor,decision con tus decisiones")
    c.add_argument("--externas", help="CSV fecha,valor,fuente,senal con otras fuentes")
    c.add_argument("--sin-cruce", action="store_true", help="no añadir el cruce de medias 50/200")
    c.add_argument("--mezcla", help="fuentes de la mezcla separadas por comas (por defecto, todas menos referencias)")
    c.add_argument("--n0", type=float, default=30, help="señales etiquetadas con las que λ llega a 0,5")
    c.add_argument("--inicio", help="inicio del periodo evaluado (por defecto, la primera decisión)")
    s = sub.add_parser("stops")
    s.add_argument("--logs", default="~/.tradingagents/logs")
    s.add_argument("--h", type=int, default=15, help="horizonte en sesiones")
    s.add_argument("--k-stop", default="0.5,1,1.5,2", help="multiplicadores k de los stops por volatilidad")
    s.add_argument("--k-ref", type=float, default=1.0, help="k del stop por volatilidad con el que comparar")
    s.add_argument("--k-objetivo", type=float, default=0.0, help="k del objetivo de beneficio (0 = sin objetivo)")
    s.add_argument("--p-alta", type=float, default=0.5)
    s.add_argument("--p-baja", type=float, default=0.05)
    args = ap.parse_args()
    {"concurso": concurso, "stops": stops}[args.paso](args)


if __name__ == "__main__":
    main()
