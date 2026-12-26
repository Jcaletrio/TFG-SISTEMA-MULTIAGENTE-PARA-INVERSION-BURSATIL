"""
Referencias de FINSABER para el TFG: estrategias sencillas con los parámetros publicados, backtest
largo por régimen de mercado y diagnóstico del sesgo de régimen de los agentes (H8).

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: historico: antes del sello; vivo: 24/02/2027
Lee: salidas de la primera línea y del Middle Office en solo lectura, precios
Escribe: referencias_finsaber/

FINSABER (KDD 2026) evalúa estrategias LLM frente a reglas simples durante 20 años y concluye que
las ventajas publicadas desaparecen al alargar la evaluación: los LLM son demasiado conservadores
en mercados alcistas y demasiado agresivos en los bajistas.

Estrategias (parámetros de FINSABER, sin ajustar; todas en versión largo o fuera):
  Comprar y mantener.
  Cruce SMA 10/20 y Cruce WMA 10/20: compra al cruzar la media corta por encima de la larga y sale
      al cruzar por debajo. El código de FINSABER abre además un corto al vender; aquí solo sale.
  Bandas ATR 14/1,5: compra cuando el mínimo perfora la banda inferior (media de 14 − 1,5·ATR 14)
      y vende cuando el máximo supera la superior.
  Bollinger 20/2: compra cuando el cierre cruza por debajo de la banda inferior y vende al cruzar
      la superior.
  Tendencia 20/ATR 10: compra en máximo de 20 sesiones y vende si el cierre cae más de 2·ATR 10
      por debajo de ese máximo.
  Cambio de mes 5/3: compra en los últimos 5 días naturales del mes y vende el tercer día hábil.
  ARIMA (5,1,0): se estima con las 756 sesiones previas a cada ventana (mínimos cuadrados
      condicionales; con 756 datos coincide en la práctica con la máxima verosimilitud) y no se
      reestima dentro de la ventana, como en FINSABER. Compra si prevé subida para el día siguiente
      y vende si prevé bajada.
  XGBoost no se incluye: en FINSABER usa como variables los precios del día en nivel.
Ejecución como FINSABER-2: la decisión al cierre se ejecuta en la apertura siguiente (en el cierre
siguiente si solo hay cierres); cada ventana empieza en liquidez y liquida al final. Costes de
Trade Republic: 1 € por orden, más deslizamiento (5 pb) y, fuera del euro, margen de cambio (25 pb).
La liquidez no se remunera. Métricas como FINSABER: rentabilidad anual (252 sesiones) y acumulada,
volatilidad anual, máxima caída, Sharpe y Sortino con tipo libre de riesgo del 3 % (valen 0 si hay
menos de 5 días con rendimiento distinto de cero).

1) historico: ventanas de un año natural (como el «Composite» de FINSABER). Régimen de cada año
   según la rentabilidad del índice: alcista ≥ +20 %, bajista ≤ −20 %, lateral el resto. Sin LLM,
   así que no hay contaminación posible.
2) vivo: el periodo de las decisiones de TradingAgents. Las carteras son las del libro del Back Office (--carteras):
   la misma construcción para agentes, humano, modelos y reglas (hasta el 22/12/2026 aquí se simulaba cada valor por
   separado, con otra construcción).
   - Con --referencias, añade los modelos de modelos_referencia.py en cinco niveles (H1a, H1b, H1c y
     exploratorios), puntuados igual que el PM y con su misma regla de cartera.
   - Exporta referencias_externas.csv para concurso_fuentes.py --externas (FINSABER: largo = B, fuera = S).
   - Con --investing y --consenso, añade Investing.com y el consenso de Yahoo con los lectores del libro (fuentes.py).
   - Puntúa cada fuente con Trading-R1 frente al Portfolio Manager: senales_puntuadas.csv es la tabla única de señales
     puntuadas que leen contrastes_principales.py, rendimiento_fuentes.py y humano_en_el_bucle.py.
   - Compara carteras con las mismas reglas de ejecución y costes, incluidas «Agentes» y tus
     decisiones. Agentes: Buy u Overweight del Portfolio Manager = comprar; Underweight o Sell =
     vender; Hold = no tocar, como las señales +1/−1/0 de FINSABER.
   - H8, sesgo de régimen: conservadurismo = decisiones con etiqueta alcista en las que no se
     compró; agresividad = decisiones con etiqueta bajista en las que sí; exceso de exposición =
     % de compras − % de subidas. Régimen de cada día: rentabilidad del índice en las 63 sesiones
     previas, con ±5 % (el ±20 % anual llevado a un trimestre: adaptación propia, no de FINSABER).
   - Estabilidad por meses.
Uso:
  python -m tfg.lod2_validacion.hipotesis.referencias_finsaber historico --valores AMD,INTC,NFLX,NVDA,ORCL,IONQ,QBTS,3350.T --indice ^GSPC --desde 2008
  (Anthropic y Quantum eMotion en el NYSE American no tienen historia: en el modo historico no entran.)
  python -m tfg.lod2_validacion.hipotesis.referencias_finsaber vivo --casos desacuerdo_analistas/casos.csv [--humano mis_decisiones.csv]
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

import tfg.comun.etiquetado as et
import tfg.comun.rendimiento as rd
import tfg.comun.universo as un
from tfg.comun.escala import F_AGENTES, F_HUMANO, LARGO, leer_humano, SENTIDO
from tfg.comun.estadistica import _wilcoxon, benjamini_hochberg, dm_hac, holm, ic_bootstrap
from tfg.comun.estrategias import _coste, BH, ESTRATEGIAS, metricas, objetivo, simular
from tfg.comun.libro import AGENTES, HIBRIDA, REFERENCIA, leer_libro, retorno_realizado
import tfg.lod1_front_office.fuentes as fz
from tfg.comun.etiquetado import etiquetas
from tfg.comun.precios import cargar_ohlc
from tfg.comun.presentacion import _estilo, _f, _p, _pct, _tabla_md, SERIES, TINTA, TINTA2
from tfg.comun.registro import cargar_decisiones
from tfg.lod1_front_office.modelos_referencia import MODELOS as MODELOS_5, PROB


REGIMENES = ["Bajista", "Lateral", "Alcista"]
COLOR_REGIMEN = dict(zip(REGIMENES, SERIES[:3]))


# ---------------------------------------------------------------------------
# Datos e indicadores
# ---------------------------------------------------------------------------


RF_FINSABER = 0.03               # tipo libre de riesgo del artículo (solo para la réplica histórica)

def _media_tabla(df: pd.DataFrame, grupo: str) -> pd.DataFrame:
    g = df.groupby(grupo, sort=False)
    return pd.DataFrame({"Ventanas": g.size(), "Sharpe": g["sharpe"].mean().map(lambda x: f"{x:.3f}"),
                         "Sortino": g["sortino"].mean().map(lambda x: f"{x:.3f}"),
                         "Rent. anual": g["rentabilidad_anual"].mean().map(_pct),
                         "Rent. acumulada": g["rentabilidad_acumulada"].mean().map(_pct),
                         "Volatilidad": g["volatilidad_anual"].mean().map(_pct),
                         "Máx. caída": g["maxima_caida"].mean().map(_pct),
                         "Órdenes": g["operaciones"].mean().map(lambda x: f"{x:.1f}")}).reset_index()


# ---------------------------------------------------------------------------
# 1) Histórico por régimen
# ---------------------------------------------------------------------------

def historico(args) -> None:
    if args.rf is None:
        args.rf = RF_FINSABER          # réplica: la convención del artículo (3 % y anualizar siempre)
    carpeta = Path(args.carpeta) / "historico"
    carpeta.mkdir(parents=True, exist_ok=True)
    if args.valores:
        valores = [v.strip() for v in args.valores.split(",") if v.strip()]
    elif Path(args.casos).exists():
        valores = list(pd.read_csv(args.casos)["valor"].unique())
    else:
        sys.exit("Indica --valores o un --casos con la columna valor.")
    hasta = args.hasta or date.today().year - 1
    anios = list(range(args.desde, hasta + 1))
    ind = cargar_ohlc(args.indice, args, f"{args.desde - 1}-01-01")["Close"]
    fin_anio = ind.groupby(ind.index.year).last()
    reg = {}
    for a in anios:
        if a in fin_anio.index and a - 1 in fin_anio.index:
            r = fin_anio[a] / fin_anio[a - 1] - 1
            reg[a] = (r, "Alcista" if r >= 0.20 else "Bajista" if r <= -0.20 else "Lateral")
    filas = []
    for v in valores:
        try:
            df = cargar_ohlc(v, args, f"{args.desde - 4}-01-01")
        except Exception as exc:
            print(f"  aviso: sin datos de {v} ({exc})")
            continue
        coste = _coste(v, args)
        for a in anios:
            if a not in reg:
                continue
            ini, fin = pd.Timestamp(a, 1, 1), pd.Timestamp(a, 12, 31)
            if (df.index < ini).sum() < 30 or ((df.index >= ini) & (df.index <= fin)).sum() < 200:
                continue
            for e in ESTRATEGIAS:
                obj = objetivo(df, e, ini, fin)
                if obj is None:
                    continue
                E, ops = simular(df, obj, args.capital, args.comision, coste)
                filas.append({"valor": v, "anio": a, "regimen": reg[a][1], "estrategia": e,
                              "operaciones": ops, **metricas(E, args.rf)})
        print(f"  {v}: hecho")
    res = pd.DataFrame(filas)
    if res.empty:
        sys.exit("No hay ventanas con datos suficientes.")
    res.to_csv(carpeta / "ventanas.csv", index=False)

    glob = _media_tabla(res, "estrategia").rename(columns={"estrategia": "Estrategia"})
    piv = res.pivot_table(index=["valor", "anio"], columns="estrategia", values="sharpe")
    filas_c, ps = [], []
    for e in ESTRATEGIAS[1:]:
        if e not in piv or BH not in piv:
            continue
        x = piv[[e, BH]].dropna()
        d = x[e] - x[BH]
        p_t = stats.ttest_rel(x[e], x[BH]).pvalue if len(x) > 2 else np.nan
        p_w = _wilcoxon(d.to_numpy())
        ps.append(p_w)
        filas_c.append({"Estrategia": e, "Ventanas": len(x), "Sharpe − comprar y mantener": _f(d.mean()),
                        "Gana en": _pct((d > 0).mean(), 0), "p t pareado": _p(p_t), "p Wilcoxon": _p(p_w)})
    for fila, ph in zip(filas_c, holm(ps)):
        fila["p Holm"] = _p(ph)
    tabla_c = pd.DataFrame(filas_c)
    por_reg = res.pivot_table(index="estrategia", columns="regimen", values="sharpe", aggfunc="mean")
    por_reg = por_reg.reindex(index=ESTRATEGIAS, columns=[r for r in REGIMENES if r in por_reg.columns])
    anios_reg = pd.Series({a: r[1] for a, r in reg.items()}).value_counts()
    siempre = [e for e in por_reg.index if por_reg.loc[e].notna().all() and (por_reg.loc[e] > 0).all()]
    _grafico_regimen(por_reg, carpeta / "sharpe_por_regimen.png")

    tab_reg = por_reg.map(lambda x: "-" if np.isnan(x) else f"{x:.3f}").reset_index().rename(columns={"estrategia": "Estrategia"})
    L = ["# Referencias de FINSABER: backtest largo por régimen\n",
         f"Valores: {', '.join(sorted(res['valor'].unique()))} · años {anios[0]}–{anios[-1]} · índice {args.indice} · "
         f"costes: {args.comision:g} € por orden sobre {args.capital:,.0f} €".replace(",", ".") + f", deslizamiento {args.deslizamiento:.2%}, "
         f"cambio {args.cambio:.2%} fuera del euro · tipo libre de riesgo {args.rf:.0%}\n",
         "Años por régimen: " + ", ".join(f"{r} {int(anios_reg.get(r, 0))}" for r in REGIMENES) +
         " (" + "; ".join(f"{a}: {_pct(r[0])}" for a, r in reg.items() if r[1] != "Lateral") + ")\n",
         "## 1. Media por estrategia (ventanas de un año por valor)\n", _tabla_md(glob),
         "\n## 2. ¿Baten a comprar y mantener? (Sharpe por ventana, pareado)\n",
         _tabla_md(tabla_c) if len(tabla_c) else "Sin datos.",
         "\nLas ventanas de un mismo año comparten mercado: los p son orientativos. Holm corrige por las siete comparaciones.",
         "\n## 3. Sharpe medio por régimen\n", _tabla_md(tab_reg),
         "\n![Sharpe por régimen](sharpe_por_regimen.png)\n"]
    pocos = [r for r in REGIMENES if 0 < anios_reg.get(r, 0) < 3]
    if pocos:
        L.append(f"Atención: {', '.join(pocos).lower()} con menos de tres años; esa columna depende de muy pocos datos.")
    L += ["\n## 4. Conclusión\n",
          ("Positivas en todos los regímenes: " + ", ".join(siempre) + "." if siempre else
           "Ninguna estrategia tiene Sharpe medio positivo en todos los regímenes."),
          f"En años alcistas, la mejor es {por_reg['Alcista'].idxmax()}." if "Alcista" in por_reg and por_reg["Alcista"].notna().any() else "",
          "Este es el contexto que tus tres meses en vivo no pueden dar: cómo se comportan las referencias "
          "según el mercado, sin LLM y sin contaminación."]
    (carpeta / "informe.md").write_text("\n".join(x for x in L if x is not None) + "\n", encoding="utf-8")
    print(_tabla_md(glob))
    print(_tabla_md(tab_reg))
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_regimen(por_reg: pd.DataFrame, ruta: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 0.5 * len(por_reg) + 1.4), dpi=110)
    _estilo(ax)
    ax.grid(axis="x", color="#e6e6e6", linewidth=0.8)
    ax.grid(axis="y", visible=False)
    y = np.arange(len(por_reg))[::-1]
    for r in por_reg.columns:
        ax.scatter(por_reg[r], y, s=64, color=COLOR_REGIMEN[r], edgecolor="white", linewidth=2, label=r, zorder=3)
    ax.axvline(0, color="#9c9c9c", lw=1)
    ax.set_yticks(y)
    ax.set_yticklabels(por_reg.index, color=TINTA, fontsize=9)
    ax.set_xlabel("Sharpe medio por ventana de un año", color=TINTA2, fontsize=9)
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0), labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2) Periodo en vivo
# ---------------------------------------------------------------------------

def _regimen_dia(indice: pd.Series, fecha, umbral: float) -> str | None:
    s = indice[indice.index <= fecha]
    if len(s) < 64:
        return None
    r = s.iloc[-1] / s.iloc[-64] - 1
    return "Alcista" if r >= umbral else "Bajista" if r <= -umbral else "Lateral"


def vivo(args) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta) / "vivo"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec = cargar_decisiones(args)
    inicio = pd.Timestamp(args.inicio) if args.inicio else dec["fecha"].min()
    dec = dec[dec["fecha"] >= inicio]
    humano = None
    if args.humano:
        humano = leer_humano(args.humano)[["valor", "fecha", "clase"]]
    datos, precios = {}, {}
    for v in dec["valor"].unique():
        try:
            datos[v] = cargar_ohlc(v, args, f"{inicio.year - 4}-01-01")
            precios[v] = datos[v]["Close"]
        except Exception as exc:
            print(f"  aviso: sin datos de {v} ({exc})")
    indice = cargar_ohlc(args.indice, args, f"{inicio.year - 1}-01-01")["Close"]
    ref5 = None
    if args.referencias:
        ref5 = pd.read_csv(args.referencias, parse_dates=["fecha"])
        ref5 = ref5[ref5["fuente"].isin(MODELOS_5)]
    else:
        print("  aviso: sin --referencias (modelos_referencia.py exportar): H1a, H1b y H1c quedan sin referencia")

    # Señales de cada referencia para la puntuación. Las carteras no se construyen aquí: se leen del libro del Back
    # Office (sección 2), con la misma regla para todas las fuentes. Las reglas de FINSABER dan la posición que se
    # apunta en el libro (máquina de estados desde el ancla fija de fuentes.ancla_reglas).
    senales = []
    ancla = fz.ancla_reglas(inicio)
    for v, df in datos.items():
        fin = df.index.max()
        objs = {e: fz.posiciones(df, e, max(ancla, df.index[0]), fin) for e in ESTRATEGIAS}
        if ref5 is not None:
            # Modelos de referencia en cinco niveles: misma regla de cartera que los agentes y misma puntuación
            for m, g in ref5[ref5["valor"] == v].groupby("fuente", sort=False):
                serie = g.drop_duplicates("fecha").set_index("fecha")["senal"]
                for f in dec.loc[dec["valor"] == v, "fecha"]:
                    if f in serie.index:
                        senales.append({"fecha": f, "valor": v, "fuente": m, "senal": serie.loc[f]})
        for e, obj in objs.items():
            if obj is None or not len(obj):
                continue
            for f in dec.loc[dec["valor"] == v, "fecha"]:
                pos = obj.index.searchsorted(f, side="left")
                if pos < len(obj):
                    senales.append({"fecha": f, "valor": v, "fuente": e, "senal": "B" if obj.iloc[pos] else "S"})
    # Investing y el consenso de Yahoo, con los mismos lectores que el libro (fuentes.py), en las mismas decisiones
    rejilla = dec[["valor", "fecha"]].drop_duplicates()
    for ruta, lector in ((getattr(args, "investing", None), fz.investing), (getattr(args, "consenso", None), fz.consenso)):
        if ruta and Path(ruta).exists():
            fu = lector(ruta, sorted(datos))
            r = fu.ratings.drop_duplicates(["fecha", "valor"], keep="last").merge(rejilla, on=["valor", "fecha"])
            senales += [{"fecha": f, "valor": v, "fuente": fu.nombre, "senal": c} for f, v, c in zip(r["fecha"], r["valor"], r["clase"])]
    sen = pd.DataFrame(senales, columns=["fecha", "valor", "fuente", "senal"])
    sen[(sen["fuente"] != BH) & sen["senal"].notna()].assign(fecha=lambda x: x["fecha"].dt.strftime("%Y-%m-%d")).to_csv(
        carpeta / "referencias_externas.csv", index=False)

    # Puntuación con Trading-R1
    lab = etiquetas(dec, precios, inicio.strftime("%Y-%m-%d"))
    largas = [sen.rename(columns={"senal": "clase"})[["valor", "fecha", "fuente", "clase"]],
              dec.assign(fuente=F_AGENTES, clase=dec["portfolio_manager"])[["valor", "fecha", "fuente", "clase"]]]
    if humano is not None:
        largas.append(humano.assign(fuente=F_HUMANO))
    p = pd.concat(largas, ignore_index=True).merge(lab, on=["valor", "fecha"], how="inner")
    # Un rating ilegible o no emitido (del PM o de un modelo) vale −1,5, como fija el plan (apartado 5)
    p = p[p["etiqueta"].notna()].copy()
    p["recompensa"] = et.puntuar(list(p["clase"]), list(p["etiqueta"]))
    p["acierto"] = [float(c in SENTIDO and SENTIDO[c] == SENTIDO[r]) for c, r in zip(p["clase"], p["etiqueta"])]
    p["largo"] = p["clase"].isin(LARGO).astype(float)
    p["sube"] = p["etiqueta"].isin(LARGO).astype(float)
    p["baja"] = p["etiqueta"].map(lambda x: SENTIDO[x] < 0).astype(float)
    p["regimen"] = [_regimen_dia(indice, f, args.umbral_regimen) for f in p["fecha"]]
    if ref5 is not None:          # cifra prevista y probabilidades de los modelos (rendimiento_fuentes.py)
        extra = [c for c in ["rent_prevista"] + PROB if c in ref5]
        if extra:
            p = p.merge(ref5.drop_duplicates(["fecha", "valor", "fuente"])[["fecha", "valor", "fuente"] + extra],
                        on=["fecha", "valor", "fuente"], how="left")
    p.to_csv(carpeta / "senales_puntuadas.csv", index=False)
    fuentes = ([F_AGENTES] + ([F_HUMANO] if humano is not None else []) + [fz.F_INVESTING, fz.F_CONSENSO] + MODELOS_5
               + ESTRATEGIAS)
    fuentes = [f for f in fuentes if f in set(p["fuente"])]
    piv = p.pivot_table(index=["valor", "fecha"], columns="fuente", values="recompensa").reset_index()

    filas_r, ps = [], []
    for f in fuentes:
        x = p[p["fuente"] == f]
        fila = {"Fuente": f, "n": len(x), "Recompensa media": _f(x["recompensa"].mean()),
                "Acierto de dirección": _pct(x["acierto"].mean())}
        if f != F_AGENTES and F_AGENTES in piv and f in piv:
            y = piv.dropna(subset=[f, F_AGENTES])
            d = (y[f] - y[F_AGENTES]).groupby(y["fecha"]).mean()
            _, p_dm = dm_hac(d.to_numpy(), et.SESIONES_MAX)
            fila.update({"Frente al PM (por fecha)": _f(d.mean()), "p Diebold-Mariano": _p(p_dm)})
            ps.append(p_dm)
        else:
            ps.append(np.nan)
        filas_r.append(fila)
    for fila, ph in zip(filas_r, benjamini_hochberg(ps)):        # familia exploratoria: Benjamini-Hochberg
        fila["p Benjamini-Hochberg"] = _p(ph)
    tabla_r = pd.DataFrame(filas_r).reindex(columns=["Fuente", "n", "Recompensa media", "Acierto de dirección",
                                                     "Frente al PM (por fecha)", "p Diebold-Mariano",
                                                     "p Benjamini-Hochberg"]).fillna("-")

    # Carteras: las del libro del Back Office (una sola construcción para agentes, humano, modelos y reglas)
    tabla_c, mejor, curvas = carteras_del_libro(args)
    if curvas:
        _grafico_capital(curvas, [n for n in (AGENTES, HIBRIDA, REFERENCIA, mejor) if n and n in curvas],
                         carpeta / "capital_vivo.png")

    # H8: sesgo de régimen
    filas_h, barras = [], []
    for f in fuentes:
        x = p[p["fuente"] == f]
        diaria = (x["largo"] - x["sube"]).groupby(x["fecha"]).mean()
        lo, hi = ic_bootstrap(diaria, rng)
        _, p_dm = dm_hac(diaria.to_numpy(), et.SESIONES_MAX)
        exceso = x["largo"].mean() - x["sube"].mean()
        filas_h.append({"Fuente": f, "Exposición (compras)": _pct(x["largo"].mean()), "Subidas reales": _pct(x["sube"].mean()),
                        "Exceso de exposición": _f(exceso * 100, 1) + " pp", "IC 95 % (bootstrap estacionario)": f"[{_f(lo * 100, 1)}, {_f(hi * 100, 1)}] pp",
                        "p (HAC)": _p(p_dm),
                        "Conservadurismo": _pct(1 - x.loc[x["sube"] == 1, "largo"].mean()) if (x["sube"] == 1).any() else "-",
                        "Agresividad": _pct(x.loc[x["baja"] == 1, "largo"].mean()) if (x["baja"] == 1).any() else "-"})
        barras.append((f, exceso, lo, hi))
    tabla_h = pd.DataFrame(filas_h)
    pm = p[p["fuente"] == F_AGENTES]
    filas_rg = []
    for r in REGIMENES:
        x = pm[pm["regimen"] == r]
        if len(x):
            filas_rg.append({"Régimen del día": r, "Decisiones": len(x), "Exposición PM": _pct(x["largo"].mean()),
                             "Subidas reales": _pct(x["sube"].mean()),
                             "Conservadurismo": _pct(1 - x.loc[x["sube"] == 1, "largo"].mean()) if (x["sube"] == 1).any() else "-",
                             "Agresividad": _pct(x.loc[x["baja"] == 1, "largo"].mean()) if (x["baja"] == 1).any() else "-"})
    tabla_rg = pd.DataFrame(filas_rg)
    _grafico_exceso(barras, carpeta / "exceso_exposicion.png")

    # Estabilidad por meses
    mes = p.assign(mes=p["fecha"].dt.to_period("M").astype(str))
    cols = [f for f in (F_AGENTES, F_HUMANO, BH, (mejor or "").split(" · ")[0]) if f in fuentes]
    tabla_m = mes[mes["fuente"].isin(cols)].pivot_table(index="mes", columns="fuente", values="recompensa", aggfunc="mean")
    tabla_m = tabla_m.reindex(columns=cols).map(lambda x: _f(x))
    expo = mes[mes["fuente"] == F_AGENTES].groupby("mes").agg(e=("largo", "mean"), s=("sube", "mean"), n=("largo", "size"))
    tabla_m["Exposición PM"] = expo["e"].map(_pct)
    tabla_m["Subidas reales"] = expo["s"].map(_pct)
    tabla_m["Decisiones"] = expo["n"]
    tabla_m = tabla_m.reset_index().rename(columns={"mes": "Mes"})

    ret_ind = indice[indice.index >= inicio]
    reg_n = pm["regimen"].value_counts()
    L = ["# Referencias de FINSABER en el periodo en vivo\n",
         f"Decisiones: {len(dec)} ({dec['valor'].nunique()} valores) desde {inicio:%d/%m/%Y} · con etiqueta: {len(pm)} · "
         f"índice {args.indice}: {_pct(ret_ind.iloc[-1] / ret_ind.iloc[0] - 1) if len(ret_ind) > 1 else '-'} en el periodo\n",
         f"Régimen de los días de decisión (índice en las 63 sesiones previas, ±{args.umbral_regimen:.0%}): " +
         (", ".join(f"{r} {int(reg_n.get(r, 0))}" for r in REGIMENES) if len(reg_n) else "sin datos") + "\n",
         "## 1. Puntuación con Trading-R1\n",
         "Los modelos de modelos_referencia.py dan los cinco niveles del PM, con los mismos datos, frecuencia y "
         "etiqueta (H1a: SMA 10/20; H1b: ARIMA(5,1,0); H1c: regresión logística). Las estrategias de FINSABER dan "
         "dos estados, invertido (B) o fuera (S), y son solo descriptivas. Un rating ilegible o no emitido vale −1,5. "
         "La diferencia es frente al Portfolio Manager, por fecha; el p de esta tabla es nominal y exploratorio: los "
         "contrastes son los de contrastes_principales.py.\n",
         _tabla_md(tabla_r),
         "\n## 2. Carteras del libro (misma regla de construcción, ejecución y costes para todas las fuentes)\n",
         "Las del libro del Back Office (libro_carteras.py): 1/N y mínima varianza entre los valores alcistas de cada fuente, "
         "reajuste semanal y costes de Trade Republic; métricas como FINSABER (tipo libre de riesgo del 3 %). Rentabilidad "
         "anual extrapolada a 252 sesiones: en un mes, mira sobre todo la acumulada. La réplica por valor del protocolo de "
         "FINSABER está en el subcomando historico.\n",
         _tabla_md(tabla_c) if len(tabla_c) else "Sin libro de carteras (--carteras).",
         "\n![Capital](capital_vivo.png)\n" if curvas else "",
         "## 3. H8: ¿sesgo de régimen como en FINSABER?\n",
         "Exceso de exposición = % de decisiones de compra − % de decisiones cuya etiqueta fue alcista. Negativo: "
         "demasiado conservador; positivo: demasiado agresivo. Conservadurismo = etiquetas alcistas sin compra; "
         "agresividad = etiquetas bajistas con compra.\n",
         _tabla_md(tabla_h), "\n![Exceso de exposición](exceso_exposicion.png)\n",
         "Portfolio Manager según el régimen del día:\n", _tabla_md(tabla_rg) if len(tabla_rg) else "Sin datos de régimen.",
         "\n## 4. Estabilidad por meses (recompensa media)\n", _tabla_md(tabla_m),
         "\n## 5. Conclusión\n"]
    fila_pm = next((b for b in barras if b[0] == F_AGENTES), None)
    if fila_pm:
        _, ex, lo, hi = fila_pm
        if hi < 0:
            L.append(f"El Portfolio Manager compra menos de lo que el mercado subió ({_f(ex * 100, 1)} pp, IC por debajo de 0): "
                     "muestra el sesgo conservador que FINSABER describe en los LLM.")
        elif lo > 0:
            L.append(f"El Portfolio Manager compra más de lo que el mercado subió ({_f(ex * 100, 1)} pp, IC por encima de 0): "
                     "sesgo agresivo.")
        else:
            L.append(f"No hay sesgo de exposición claro en el Portfolio Manager ({_f(ex * 100, 1)} pp, el IC incluye el 0).")
    if mejor:
        L.append(f"\nLa referencia con más Sharpe medio en el periodo, vista a posteriori, es {mejor}. Exporta referencias_externas.csv a "
                 "concurso_fuentes.py con --externas para meterlas en el ranking.")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[1:3]))
    print(_tabla_md(tabla_r))
    print(_tabla_md(tabla_h))
    print(f"Informe en {carpeta / 'informe.md'}")


def carteras_del_libro(args) -> tuple[pd.DataFrame, str | None, dict]:
    """Métricas de cada cartera del libro en el periodo (tfg.comun.rendimiento, las de todo el TFG; no la convención
    de la réplica histórica), si bate a 1/N comprar y mantener, la de más Sharpe vista a posteriori y las curvas."""
    if not getattr(args, "carteras", None) or not Path(args.carteras, "catalogo.csv").exists():
        return pd.DataFrame(), None, {}
    libro = leer_libro(Path(args.carteras))
    inicio = pd.Timestamp(args.inicio) if args.inicio else None
    rf, _ = rd.resolver_rf(args, inicio or un.INICIO, getattr(args, "fin", None))
    filas, curvas = [], {}
    for n, df in libro.items():
        r = retorno_realizado(df)
        if inicio is not None:
            r = r[r.index >= inicio]
        if r.empty:
            continue
        E = pd.concat([pd.Series([1.0], index=[r.index[0] - pd.Timedelta(days=1)]), (1 + r).cumprod()])
        curvas[n] = [E]
        filas.append({"Cartera": n, "Órdenes": int(df["ordenes"].sum()), **rd.resultados(r, None, rf)})
    t = pd.DataFrame(filas)
    if t.empty:
        return t, None, {}
    bh = t.set_index("Cartera")["rentabilidad"].get(REFERENCIA, np.nan)
    candidatas = t[~t["Cartera"].isin([AGENTES, HIBRIDA, REFERENCIA, "Índice"])]
    mejor = candidatas.loc[candidatas["sharpe"].idxmax(), "Cartera"] if len(candidatas) and candidatas["sharpe"].notna().any() else None
    tabla = pd.DataFrame({"Cartera": t["Cartera"], "Sharpe": t["sharpe"].map(lambda x: f"{x:.3f}"),
                          "Sortino": t["sortino"].map(lambda x: f"{x:.3f}"), "Rent. anual": t["rentabilidad_anualizada"].map(_pct),
                          "Rent. acumulada": t["rentabilidad"].map(_pct), "Volatilidad": t["volatilidad_anual"].map(_pct),
                          "Máx. caída": t["caida_maxima"].map(_pct), "Órdenes": t["Órdenes"],
                          "Bate a 1/N comprar y mantener": ["-" if n == REFERENCIA or not np.isfinite(bh) else ("sí" if x > bh else "no")
                                                            for n, x in zip(t["Cartera"], t["rentabilidad"])]})
    return tabla, mejor, curvas


def _grafico_capital(curvas: dict, nombres: list, ruta: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=110)
    _estilo(ax)
    for i, n in enumerate(nombres):
        s = pd.concat(curvas[n], axis=1).mean(axis=1)
        ax.plot(s.index, s.values, color=SERIES[i], lw=1.8, label=n)
        ax.annotate(n, (s.index[-1], s.values[-1]), xytext=(6, 0), textcoords="offset points",
                    color=TINTA, fontsize=8, va="center")
    ax.axhline(1, color="#bdbdbd", lw=0.8)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda y, _: f"{y - 1:+.0%}"))
    ax.set_ylabel("Rentabilidad acumulada", color=TINTA2, fontsize=9)
    ax.legend(frameon=False, fontsize=8, loc="upper left", labelcolor=TINTA)
    ax.margins(x=0.2)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def _grafico_exceso(barras: list, ruta: Path) -> None:
    barras = sorted(barras, key=lambda b: b[1])
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(barras) + 1.3), dpi=110)
    _estilo(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color="#e6e6e6", linewidth=0.8)
    y = np.arange(len(barras))
    ex = np.array([b[1] for b in barras]) * 100
    lo = np.array([b[2] for b in barras]) * 100
    hi = np.array([b[3] for b in barras]) * 100
    colores = [SERIES[1] if b[0] in (F_AGENTES, F_HUMANO) else SERIES[0] for b in barras]
    ax.barh(y, ex, color=colores, height=0.6, edgecolor="white", linewidth=2)
    err = np.vstack([np.nan_to_num(ex - lo), np.nan_to_num(hi - ex)])
    ax.errorbar(ex, y, xerr=err, fmt="none", ecolor=TINTA2, elinewidth=1, capsize=3)
    ax.axvline(0, color="#9c9c9c", lw=1)
    ax.set_yticks(y)
    ax.set_yticklabels([b[0] for b in barras], color=TINTA, fontsize=9)
    ax.set_xlabel("Exceso de exposición (puntos porcentuales): ← conservador · agresivo →", color=TINTA2, fontsize=9)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description="Referencias de FINSABER: histórico por régimen y periodo en vivo")
    ap.add_argument("--carpeta", default="referencias_finsaber")
    ap.add_argument("--csv", help="carpeta con VALOR.csv (Date,Open,High,Low,Close), también el índice")
    ap.add_argument("--indice", default="^GSPC", help="índice para el régimen (FINSABER usa el S&P 500)")
    ap.add_argument("--capital", type=float, default=10000, help="capital por valor y ventana, en euros")
    ap.add_argument("--comision", type=float, default=1.0, help="comisión fija por orden (Trade Republic: 1 €)")
    ap.add_argument("--deslizamiento", type=float, default=0.0005)
    ap.add_argument("--cambio", type=float, default=0.0025, help="margen de cambio por orden fuera del euro")
    ap.add_argument("--rf", type=float, help="tipo libre de riesgo anual (histórico: 3 % de FINSABER; vivo: el €STR de --estr)")
    ap.add_argument("--estr", help="estr.csv (fecha,tipo en %) con el €STR del BCE, para el vivo")
    ap.add_argument("--semilla", type=int, default=42)
    sub = ap.add_subparsers(dest="paso", required=True)
    h = sub.add_parser("historico")
    h.add_argument("--valores", help="tickers separados por comas")
    h.add_argument("--casos", default="desacuerdo_analistas/casos.csv", help="si no das --valores, los toma de aquí")
    h.add_argument("--desde", type=int, default=2008)
    h.add_argument("--hasta", type=int, help="último año completo (por defecto, el año pasado)")
    v = sub.add_parser("vivo")
    v.add_argument("--casos", default="desacuerdo_analistas/casos.csv")
    v.add_argument("--logs", help="si no hay casos.csv, carpeta de logs de TradingAgents")
    v.add_argument("--humano", help="CSV fecha,valor,decision con tus decisiones")
    v.add_argument("--inicio", help="inicio del periodo (por defecto, la primera decisión)")
    v.add_argument("--umbral-regimen", type=float, default=0.05)
    v.add_argument("--carteras", default="libro_carteras/resultados", help="carpeta del libro (catalogo.csv)")
    v.add_argument("--referencias", help="CSV de modelos_referencia.py exportar (H1a, H1b, H1c y referencias en cinco niveles)")
    v.add_argument("--investing", help="investing.csv (resumen técnico diario): se puntúa con las demás fuentes")
    v.add_argument("--consenso", help="consenso_yahoo/consenso.csv: se puntúa con las demás fuentes (exploratorio)")
    args = ap.parse_args()
    {"historico": historico, "vivo": vivo}[args.paso](args)


if __name__ == "__main__":
    main()
