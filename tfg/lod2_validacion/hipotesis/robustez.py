"""
Pruebas de robustez del TFG (ideas de StockBench y LiveTradeBench). Segunda línea de defensa.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: febrero de 2027 (repetibilidad: los días de prueba)
Lee: salidas de la primera línea y del Middle Office en solo lectura, precios
Escribe: robustez/

1) retraso: H9, coste del retraso humano (la prueba «k-delta» de LiveTradeBench).
   Recalcula la recompensa de Trading-R1 del Portfolio Manager entrando k sesiones más tarde
   (k = 0, 1, 2, 3, 5) y la cartera de los agentes ejecutada con k sesiones de retraso, con los
   costes de Trade Republic. Con --ejecuciones (fecha,valor,operacion: compra o venta, por ejemplo
   el historial de Trade Republic) mide tu retraso real frente a la recomendación previa del mismo
   sentido y lo sitúa en la curva.
2) sin_un_valor: robustez al universo (StockBench, tabla 3: con 5 valores un modelo pierde y con
   10 gana). Repite las conclusiones principales quitando cada vez un valor:
   PM − siempre comprar, PM − Hold, H4 (humano − PM), H7 (concurso − pesos iguales) y H8
   (exceso de exposición). Si una conclusión cambia de signo o de significación al quitar un
   valor, es frágil.
3) repetibilidad: StockBench promedia tres semillas porque la misma pregunta puede dar respuestas
   distintas; tu registro de enero es una sola tirada. Ejecuta el sistema congelado K veces el
   mismo día, en vivo (en la prueba del 28 al 31 de diciembre y, si el tope de gasto lo permite, en
   enero; K lo fija la regla de coste del plan, §7, con un mínimo de 3; en carpetas aparte, así que no
   tocan el registro evaluado), con la misma configuración fijada (api_key/configuracion_agentes.env:
   modelos, esfuerzo y sin temperatura), y mide cuánto coinciden
   los ratings: idénticos en todas las repeticiones, acuerdo por pares, kappa ponderada y cambios
   de sentido (compra en una repetición y venta en otra).
   «--preparar K» crea repeticiones/r1..rK, cada una con su carpeta de logs y una copia de tu
   memoria (para que todas partan de la misma y no ensucien la principal), y escribe los comandos.
   Vuelve a ejecutar --preparar antes de cada día de prueba para recopiar la memoria.
   Hazlo en vivo y no días después: en una ejecución con fecha pasada TradingAgents 0.7.x retiene
   el perfil de Yahoo y los estados sin fecha de publicación, y Metaplanet, que no presenta a la
   SEC, se quedaría sin datos fundamentales; las repeticiones no serían comparables.
4) fiabilidad: incidencias operativas (como los errores aritméticos y de formato de StockBench):
   sesiones sin ejecución, informes vacíos, ratings ilegibles, Trader y Portfolio Manager en sentido
   contrario y, si das sus resultados, stops sin precio y cifras erróneas del analista fundamental.
5) estilo: estilo de cartera, como LiveTradeBench: exposición, liquidez, rotación, concentración y
   cambios de rating de todas las carteras del libro del Back Office (agentes, humano, modelos y reglas, con la misma
   construcción). Hasta el 22/12/2026 simulaba aquí cada valor por separado.

Uso:
  python -m tfg.lod2_validacion.hipotesis.robustez retraso --casos desacuerdo_analistas/casos.csv [--ejecuciones trade_republic.csv]
  python -m tfg.lod2_validacion.hipotesis.robustez sin_un_valor --casos desacuerdo_analistas/casos.csv [--humano mis_decisiones.csv]
         [--concurso concurso_fuentes/concurso/senal_combinada.csv]
  python -m tfg.lod2_validacion.hipotesis.robustez repetibilidad --preparar 5        (antes de cada día de prueba)
  python -m tfg.lod2_validacion.hipotesis.robustez repetibilidad --raiz repeticiones (al terminar)
  python -m tfg.lod2_validacion.hipotesis.robustez fiabilidad --logs ~/.tradingagents/logs [--cifras auditoria_cifras/resultados/cifras_verificadas.csv]
         [--stops concurso_fuentes/stops/stops_auditados.csv]
  python -m tfg.lod2_validacion.hipotesis.robustez estilo --casos desacuerdo_analistas/casos.csv [--carteras libro_carteras/resultados]
"""

from __future__ import annotations

import argparse
import itertools
import json
import shutil
import sys
import unicodedata
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import tfg.comun.etiquetado as et
from tfg.comun.escala import _leer_csv, DE_POSTURA, LARGO, leer_humano, PUNTOS, SENTIDO
from tfg.comun.estadistica import dm_hac, ic_bootstrap
from tfg.comun.libro import AGENTES, leer_libro
from tfg.comun.estrategias import _coste, BH, metricas, objetivo, objetivo_senales, simular
from tfg.comun.etiquetado import etiquetas
from tfg.comun.precios import cargar_ohlc
from tfg.comun.presentacion import _estilo, _f, _p, _pct, _tabla_md, SERIES, TINTA, TINTA2

MIN_REPETICIONES = 3          # mínimo por día de prueba; K lo fija la regla de coste (plan, §7)
from tfg.comun.registro import ANALISTAS, banda_sentimiento, cargar_decisiones, leer_ejecuciones


CORTO = {"S", "SS"}
NOMBRE_ANALISTA = {"mercado": "de mercado", "sentimiento": "de sentimiento", "noticias": "de noticias",
                   "fundamental": "fundamental"}


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def _decisiones(args) -> tuple[pd.DataFrame, pd.Timestamp]:
    dec = cargar_decisiones(args)
    inicio = pd.Timestamp(args.inicio) if getattr(args, "inicio", None) else dec["fecha"].min()
    return dec[dec["fecha"] >= inicio].reset_index(drop=True), inicio


def _datos(valores, args, desde: int) -> dict:
    out = {}
    for v in valores:
        try:
            out[v] = cargar_ohlc(v, args, f"{desde}-01-01")
        except Exception as exc:  # sin datos de ese valor
            print(f"  aviso: sin precios de {v} ({exc})")
    return out


def _humano(args) -> pd.DataFrame | None:
    if not getattr(args, "humano", None):
        return None
    return leer_humano(args.humano)[["valor", "fecha", "clase"]]


def _resumen_diario(d: pd.DataFrame, col: str = "d") -> tuple[float, float, pd.Series]:
    diaria = d.groupby("fecha")[col].mean()
    if len(diaria) == 0:
        return np.nan, np.nan, diaria
    _, p = dm_hac(diaria.to_numpy(), et.SESIONES_MAX)
    return float(diaria.mean()), p, diaria


def _barras(nombres: list, valores: list, ruta: Path, etiqueta_x: str, grises: set | None = None) -> None:
    grises = grises or set()
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(nombres) + 1.3), dpi=110)
    _estilo(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color="#e6e6e6", linewidth=0.8)
    y = np.arange(len(nombres))[::-1]
    colores = ["#9c9c9c" if n in grises else SERIES[0] for n in nombres]
    ax.barh(y, valores, color=colores, height=0.6, edgecolor="white", linewidth=2)
    for yi, v in zip(y, valores):
        if not np.isnan(v):
            ax.annotate(f"{v:.0%}", (v, yi), xytext=(4, 0), textcoords="offset points", va="center",
                        fontsize=8, color=TINTA)
    ax.set_yticks(y)
    ax.set_yticklabels(nombres, color=TINTA, fontsize=9)
    ax.set_xlim(0, max(1.0, np.nanmax(valores) * 1.15 if len(valores) else 1.0))
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_xlabel(etiqueta_x, color=TINTA2, fontsize=9)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 1) Retraso (H9)
# ---------------------------------------------------------------------------

def etiquetas_retrasadas(dec: pd.DataFrame, datos: dict, inicio: str, ks: list) -> pd.DataFrame:
    filas = []
    senales = {v: et.senal_diaria(datos[v]["Close"]) for v in dec["valor"].unique() if v in datos}
    cortes = et.umbrales_universo(senales, inicio)   # poca historia: umbrales del resto del universo
    for v, g in dec.groupby("valor"):
        if v not in cortes:
            continue
        s, u = senales[v], cortes[v][0]
        idx = s.index
        for k in ks:
            efectivas = []
            for f in g["fecha"]:
                pos = idx.searchsorted(f, side="right") + k - 1
                efectivas.append(f if k == 0 else (idx[pos] if pos < len(idx) else None))
            etq = [None] * len(g)
            validas = [(i, e) for i, e in enumerate(efectivas) if e is not None]
            if validas:
                labs = et.etiquetar(et.senal_en_decisiones(s, pd.Series([e for _, e in validas])), u)
                for (i, _), l in zip(validas, labs):
                    etq[i] = l if l in et.CLASES else None
            filas += [{"valor": v, "fecha": f, "k": k, "pm": pm, "etiqueta": l}
                      for f, pm, l in zip(g["fecha"], g["portfolio_manager"], etq)]
    return pd.DataFrame(filas)


def retraso(args) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta) / "retraso"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec, inicio = _decisiones(args)
    datos = _datos(dec["valor"].unique(), args, inicio.year - 4)
    ks = sorted({int(k) for k in args.retrasos.split(",")} | {0})
    df = etiquetas_retrasadas(dec, datos, inicio.strftime("%Y-%m-%d"), ks)
    completos = df.dropna(subset=["etiqueta"]).groupby(["valor", "fecha"])["k"].nunique()
    completos = completos[completos == len(ks)].index
    df = df.set_index(["valor", "fecha"]).loc[completos].reset_index()
    df = df[df["pm"].isin(list(SENTIDO))].copy()
    if df.empty:
        sys.exit("No hay decisiones con etiqueta para todos los retrasos; espera a que pasen más sesiones.")
    df["recompensa"] = et.puntuar(list(df["pm"]), list(df["etiqueta"]))
    df["hold"] = et.puntuar(["H"] * len(df), list(df["etiqueta"]))
    df["exceso"] = df["recompensa"] - df["hold"]
    df["acierto"] = [float(SENTIDO[a] == SENTIDO[b]) for a, b in zip(df["pm"], df["etiqueta"])]
    df.to_csv(carpeta / "recompensas_por_retraso.csv", index=False)

    base = df[df["k"] == 0].set_index(["valor", "fecha"])
    filas, curva = [], []
    for k in ks:
        x = df[df["k"] == k].set_index(["valor", "fecha"])
        diaria = x["recompensa"].groupby(level="fecha").mean()
        lo_r, hi_r = ic_bootstrap(diaria, rng)
        curva.append((k, diaria.mean(), lo_r, hi_r, x["hold"].mean()))
        fila = {"Retraso (sesiones)": k, "Decisiones": len(x), "Recompensa PM": _f(x["recompensa"].mean()),
                "Frente a Hold": _f(x["exceso"].mean()), "Acierto de dirección": _pct(x["acierto"].mean()),
                "Ventaja que conserva": _pct(x["exceso"].mean() / base["exceso"].mean())
                if base["exceso"].mean() > 0 else "-"}
        if k:
            d = (x["recompensa"] - base["recompensa"]).groupby(level="fecha").mean()
            lo, hi = ic_bootstrap(d, rng)
            _, p = dm_hac(d.to_numpy(), et.SESIONES_MAX)
            fila.update({"Frente a k = 0 (por fecha)": _f(d.mean()), "IC 95 % (bootstrap estacionario)": f"[{_f(lo)}, {_f(hi)}]",
                         "p Diebold-Mariano": _p(p)})
        filas.append(fila)
    tabla = pd.DataFrame(filas).fillna("-")

    # Cartera de los agentes ejecutada con retraso
    cart = []
    for v, d in datos.items():
        dias = d.index[d.index >= inicio]
        if len(dias) < 3:
            continue
        obj = objetivo_senales(dec[dec["valor"] == v].set_index("fecha")["portfolio_manager"], dias)
        for k in ks:
            E, ops = simular(d, obj.shift(k).fillna(0).astype(int), args.capital, args.comision, _coste(v, args))
            cart.append({"valor": v, "k": k, "operaciones": ops, **metricas(E, args.rf)})
        E, ops = simular(d, objetivo(d, BH, inicio, dias.max()), args.capital, args.comision, _coste(v, args))
        cart.append({"valor": v, "k": "comprar y mantener", "operaciones": ops, **metricas(E, args.rf)})
    cart = pd.DataFrame(cart)
    tabla_c = pd.DataFrame()
    if len(cart):
        g = cart.groupby(cart["k"].astype(str), sort=False)
        tabla_c = pd.DataFrame({"Rent. acumulada": g["rentabilidad_acumulada"].mean().map(_pct),
                                "Sharpe": g["sharpe"].mean().map(lambda x: f"{x:.2f}"),
                                "Máx. caída": g["maxima_caida"].mean().map(_pct),
                                "Órdenes": g["operaciones"].mean().map(lambda x: f"{x:.1f}")}).reset_index()
        tabla_c = tabla_c.rename(columns={"k": "Retraso (sesiones)"})

    # Retraso real
    real, linea_real = None, None
    if args.ejecuciones:
        ej = _leer_csv(args.ejecuciones)
        ej.columns = [unicodedata.normalize("NFKD", c).encode("ascii", "ignore").decode() for c in ej.columns]
        col = next((c for c in ("operacion", "tipo", "accion") if c in ej), None)
        if col is None:
            sys.exit("El CSV de ejecuciones necesita una columna operacion (compra o venta).")
        retrasos, sin_rec = [], 0
        for r in ej.to_dict("records"):
            op = str(r[col]).strip().lower()
            sentido = LARGO if op.startswith(("compr", "buy")) else CORTO if op.startswith(("vend", "vent", "sell")) else None
            if sentido is None or r["valor"] not in datos:
                continue
            # Inicio del tramo de recomendaciones de ese sentido anteriores a la orden (Hold no lo corta, como en
            # la cartera de los agentes). Una decisión del día d se puede ejecutar desde la sesión siguiente.
            previas = dec[(dec["valor"] == r["valor"]) & (dec["fecha"] < r["fecha"])].sort_values("fecha", ascending=False)
            inicio_tramo = None
            for f, cl in zip(previas["fecha"], previas["portfolio_manager"]):
                if cl in sentido:
                    inicio_tramo = f
                elif cl != "H" and cl in SENTIDO:
                    break
            if inicio_tramo is None:
                sin_rec += 1
                continue
            idx = datos[r["valor"]].index
            ses = idx.searchsorted(r["fecha"], side="right") - idx.searchsorted(inicio_tramo, side="right")
            retrasos.append(max(ses - 1, 0))
        if retrasos:
            real = pd.Series(retrasos)
            med = float(real.median())
            conserva = np.interp(med, [c[0] for c in curva], [c[1] for c in curva])
            linea_real = (f"Tus {len(real)} ejecuciones llegaron con una mediana de {med:g} sesiones de retraso desde que el "
                          f"Portfolio Manager empezó a recomendar ese sentido (media {real.mean():.1f}; el {_pct((real <= 1).mean())} en una "
                          f"sesión o menos). En ese punto de la curva, la recompensa del PM sería {_f(conserva)}, frente a "
                          f"{_f(curva[0][1])} sin retraso. Ejecuciones sin recomendación previa de ese sentido: {sin_rec}.")
    _grafico_retraso(curva, None if real is None else float(real.median()), carpeta / "curva_retraso.png")

    L = ["# H9: coste del retraso humano\n",
         f"Decisiones con etiqueta para todos los retrasos: {len(base)} · retrasos: {', '.join(map(str, ks))} sesiones\n",
         "## 1. Recompensa de Trading-R1 según el retraso\n",
         "k = 0 es la regla de siempre (entrada al primer cierre posterior a la decisión). «Frente a Hold» es la "
         "ventaja sobre quedarse quieto; «ventaja que conserva», la parte de la ventaja de k = 0 que queda.\n",
         _tabla_md(tabla), "\n![Curva de retraso](curva_retraso.png)\n",
         "## 2. Cartera de los agentes ejecutada con retraso\n",
         "Mismas reglas y costes que referencias_finsaber.py; media entre valores.\n",
         _tabla_md(tabla_c) if len(tabla_c) else "Sin datos.",
         "\n## 3. Tu retraso real\n", linea_real or "Sin datos: pasa --ejecuciones con tu historial de órdenes.",
         "\n## 4. Conclusión\n"]
    pierde = [f for f in filas if f.get("p Diebold-Mariano", "-") not in ("-",) and
              (f["p Diebold-Mariano"] == "<0,001" or float(f["p Diebold-Mariano"]) < 0.05)]
    if pierde:
        L.append(f"La señal se degrada de forma significativa a partir de {pierde[0]['Retraso (sesiones)']} sesiones de "
                 "retraso: el tiempo que tarda el humano en ejecutar importa.")
    else:
        L.append("Ningún retraso de la tabla empeora la recompensa de forma significativa: la señal aguanta los "
                 "días que tarda el humano en ejecutar, coherente con un horizonte de 3 a 15 sesiones.")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(_tabla_md(tabla))
    if linea_real:
        print(linea_real)
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_retraso(curva: list, mediana_real: float | None, ruta: Path) -> None:
    k = np.array([c[0] for c in curva], float)
    m, lo, hi, h = (np.array([c[i] for c in curva], float) for i in (1, 2, 3, 4))
    fig, ax = plt.subplots(figsize=(8, 4), dpi=110)
    _estilo(ax)
    ax.fill_between(k, lo, hi, color=SERIES[0], alpha=0.15, lw=0)
    ax.plot(k, m, color=SERIES[0], lw=1.8, marker="o", ms=6, mec="white", mew=1.5, label="Portfolio Manager")
    ax.plot(k, h, color="#9c9c9c", lw=1.2, ls=(0, (4, 3)), label="Quedarse en Hold")
    if mediana_real is not None:
        ax.axvline(mediana_real, color=SERIES[1], lw=1.2, ls=":")
        ax.annotate("tu retraso mediano", (mediana_real, 1), xycoords=("data", "axes fraction"), xytext=(4, -12),
                    textcoords="offset points", fontsize=8, color=TINTA2)
    ax.set_xticks(k)
    ax.set_xlabel("Sesiones de retraso al ejecutar", color=TINTA2, fontsize=9)
    ax.set_ylabel("Recompensa media de Trading-R1", color=TINTA2, fontsize=9)
    ax.legend(frameon=False, fontsize=8, labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2) Sin un valor
# ---------------------------------------------------------------------------

def sin_un_valor(args) -> None:
    carpeta = Path(args.carpeta) / "sin_un_valor"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec, inicio = _decisiones(args)
    datos = _datos(dec["valor"].unique(), args, inicio.year - 4)
    lab = etiquetas(dec, {v: d["Close"] for v, d in datos.items()}, inicio.strftime("%Y-%m-%d"))
    b = dec.merge(lab, on=["valor", "fecha"]).dropna(subset=["etiqueta"])
    b = b[b["portfolio_manager"].isin(list(SENTIDO))].copy()
    n = len(b)
    b["r_pm"] = et.puntuar(list(b["portfolio_manager"]), list(b["etiqueta"]))
    b["r_bh"] = et.puntuar(["B"] * n, list(b["etiqueta"]))
    b["r_h"] = et.puntuar(["H"] * n, list(b["etiqueta"]))
    b["largo"] = b["portfolio_manager"].isin(LARGO).astype(float)
    b["sube"] = b["etiqueta"].isin(LARGO).astype(float)
    conclusiones = {"PM − siempre comprar (recompensa)": b.assign(d=b["r_pm"] - b["r_bh"]),
                    "PM − quedarse en Hold (recompensa)": b.assign(d=b["r_pm"] - b["r_h"]),
                    "H8: exceso de exposición del PM (pp)": b.assign(d=(b["largo"] - b["sube"]) * 100)}
    hum = _humano(args)
    if hum is not None:
        x = b.merge(hum, on=["valor", "fecha"])
        x["r_hum"] = et.puntuar(list(x["clase"]), list(x["etiqueta"]))
        conclusiones["H4: humano − PM (recompensa)"] = x.assign(d=x["r_hum"] - x["r_pm"])
    if args.concurso and Path(args.concurso).exists():
        c = pd.read_csv(args.concurso, parse_dates=["fecha"])
        c = c[c["activo"].astype(bool)].dropna(subset=["Concurso", "Pesos iguales"])
        conclusiones["H7: concurso − pesos iguales (recompensa)"] = c.assign(d=c["Concurso"] - c["Pesos iguales"])
    valores = sorted(b["valor"].unique())
    filas, filas_v = [], []
    for nombre, d in conclusiones.items():
        m0, p0, _ = _resumen_diario(d)
        fila = {"Conclusión": nombre, "Todos": f"{_f(m0)} (p {_p(p0)})"}
        quien_signo, quien_sig = [], []
        for v in valores:
            m, p, _ = _resumen_diario(d[d["valor"] != v])
            fila[f"Sin {v}"] = f"{_f(m)} (p {_p(p)})"
            if not np.isnan(m) and not np.isnan(m0) and m * m0 < 0:
                quien_signo.append(v)
            if (p < 0.05) != (p0 < 0.05):
                quien_sig.append(v)
        if not p0 < 0.05:
            fila["Veredicto"] = (f"No significativa; lo sería sin {', '.join(quien_sig)}" if quien_sig else
                                 "No significativa con ningún universo")
        else:
            fila["Veredicto"] = (f"Frágil: cambia de signo sin {', '.join(quien_signo)}" if quien_signo else
                                 f"Significativa, pero deja de serlo sin {', '.join(quien_sig)}" if quien_sig else "Robusta")
        filas.append(fila)
        por_valor = {"Conclusión": nombre}
        for v in valores:
            por_valor[v] = _f(d.loc[d["valor"] == v, "d"].mean())
        filas_v.append(por_valor)
    tabla, tabla_v = pd.DataFrame(filas), pd.DataFrame(filas_v)
    L = ["# Robustez al universo: quitar un valor cada vez\n",
         f"Valores: {', '.join(valores)} · decisiones con etiqueta: {n}\n",
         "Cada celda: diferencia media por fecha (p de Diebold-Mariano con varianza HAC).\n",
         "## 1. Conclusiones con todos los valores y sin cada uno\n", _tabla_md(tabla),
         "\n## 2. Qué aporta cada valor (media solo con ese valor)\n", _tabla_md(tabla_v),
         "\n## 3. Conclusión\n"]
    robustas = [f["Conclusión"] for f in filas if f["Veredicto"] == "Robusta"]
    fragiles = [f"{f['Conclusión']} ({f['Veredicto'][0].lower() + f['Veredicto'][1:]})" for f in filas
                if f["Veredicto"].startswith(("Frágil", "Significativa, pero", "No significativa; lo"))]
    L.append(("Resisten quitar cualquier valor: " + "; ".join(robustas) + ". " if robustas else "") +
             ("Preséntalas con cautela porque dependen de un solo valor: " + "; ".join(fragiles) + "." if fragiles else
              "Ninguna conclusión depende de un único valor."))
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(_tabla_md(tabla))
    print(f"Informe en {carpeta / 'informe.md'}")


# ---------------------------------------------------------------------------
# 3) Repetibilidad
# ---------------------------------------------------------------------------

def _leer_rep(carpeta: Path) -> pd.DataFrame:
    filas = []
    for e in leer_ejecuciones(carpeta):
        sent = banda_sentimiento(e["informes"]["sentimiento"])
        filas.append({"valor": e["valor"], "fecha": e["fecha"], "Portfolio Manager": e["portfolio_manager"],
                      "Research Manager": e["research_manager"], "Trader": e["trader"],
                      "Analista de sentimiento": DE_POSTURA.get(sent) if sent is not None else None})
    return pd.DataFrame(filas).drop_duplicates(["valor", "fecha"], keep="last") if filas else pd.DataFrame()


def _kappa(a: list, b: list, orden: list) -> float:
    pos = {c: i for i, c in enumerate(orden)}
    conf = np.zeros((len(orden), len(orden)))
    for x, y in zip(a, b):
        conf[pos[x], pos[y]] += 1
    if conf.sum() == 0:
        return np.nan
    o = conf / conf.sum()
    e = np.outer(o.sum(axis=1), o.sum(axis=0))
    w = (np.subtract.outer(np.arange(len(orden)), np.arange(len(orden))) ** 2) / (len(orden) - 1) ** 2
    den = (w * e).sum()
    return float(1 - (w * o).sum() / den) if den > 0 else (1.0 if (w * o).sum() == 0 else np.nan)


def repetibilidad(args) -> None:
    raiz = Path(args.raiz)
    if args.preparar:
        if args.preparar < MIN_REPETICIONES:
            print(f"  aviso: con K = {args.preparar} la repetibilidad se estima con poca precisión; el plan fija "
                  f"un mínimo de K = {MIN_REPETICIONES}")
        memoria = Path(args.memoria).expanduser()
        lineas = ["#!/bin/bash", "# Repeticiones para la prueba de repetibilidad (como tfg-fo, el mismo día y con la misma fecha)",
                  "set -euo pipefail", 'DIA="${1:?indica el día de prueba (AAAA-MM-DD)}"', ""]
        for i in range(1, args.preparar + 1):
            r = raiz / f"r{i}"
            (r / "logs").mkdir(parents=True, exist_ok=True)
            (r / "llamadas").mkdir(parents=True, exist_ok=True)
            if memoria.exists():
                shutil.copy2(memoria, r / "trading_memory.md")
            lineas += [f"# Repetición {i}: la misma configuración fijada (modelos, esfuerzo, sin temperatura)",
                       "set -a; . /etc/tfg/fo.env; . /srv/tfg/repo/api_key/configuracion_agentes.env; set +a",
                       f"export TRADINGAGENTS_RESULTS_DIR={(r / 'logs').resolve()}",
                       f"export TRADINGAGENTS_MEMORY_LOG_PATH={(r / 'trading_memory.md').resolve()}",
                       f"export TRADINGAGENTS_CALL_LOG_DIR={(r / 'llamadas').resolve()}",
                       'PYTHONPATH=/srv/tfg/repo /srv/tfg/venv-ta/bin/python -m tfg.lod1_front_office.ejecutar_universo '
                       '--fecha "$DIA" --paralelo "${PARALELO:-4}" --hasta 23:45 '
                       # un valor fallido no corta las repeticiones siguientes (28/12/2026, §11)
                       f'|| echo "repetición {i}: terminó con código $? (sigue la siguiente)" >&2', ""]
        lineas.append("# Usa el mismo modelo y la misma configuración que el sistema evaluado, el mismo día y en vivo.")
        (raiz / "instrucciones.sh").write_text("\n".join(lineas) + "\n", encoding="utf-8")
        print("\n".join(lineas))
        if not memoria.exists():
            print(f"  aviso: no encuentro la memoria en {memoria}; las repeticiones empezarán sin ella")
        return
    carpetas = [Path(c) for c in args.carpetas.split(",")] if args.carpetas else \
        sorted(p for p in raiz.glob("r*") if p.is_dir())
    reps = []
    for i, c in enumerate(carpetas):
        r = _leer_rep(c)
        if len(r):
            reps.append(r.set_index(["valor", "fecha"]).add_suffix(f"|{i}"))
    if len(reps) < 2:
        sys.exit("Hacen falta al menos dos repeticiones con logs (carpetas r1, r2...).")
    todo = pd.concat(reps, axis=1)
    carpeta = Path(args.carpeta) / "repetibilidad"
    carpeta.mkdir(parents=True, exist_ok=True)
    todo.to_csv(carpeta / "ratings_por_repeticion.csv")
    agentes = [("Portfolio Manager", et.CLASES), ("Research Manager", et.CLASES),
               ("Trader", ["S", "H", "B"]), ("Analista de sentimiento", et.CLASES)]
    filas, ident = [], {}
    for ag, orden in agentes:
        cols = [c for c in todo.columns if c.split("|")[0] == ag]
        M = todo[cols].where(todo[cols].isin(orden))
        M = M[M.notna().sum(axis=1) >= 2]
        if M.empty:
            continue
        identico = M.apply(lambda r: r.dropna().nunique() == 1, axis=1)
        sentidos = M.apply(lambda r: {SENTIDO[x] for x in r.dropna()}, axis=1)
        giro = sentidos.map(lambda s: 1 in s and -1 in s)
        disp = M.apply(lambda r: np.std([PUNTOS[x] for x in r.dropna()]), axis=1)
        acuerdos, kappas = [], []
        for a, b in itertools.combinations(cols, 2):
            par = M[[a, b]].dropna()
            if len(par):
                acuerdos.append((par[a] == par[b]).mean())
                kappas.append(_kappa(list(par[a]), list(par[b]), orden))
        filas.append({"Agente": ag, "Casos": len(M), "Idéntico en todas": _pct(identico.mean()),
                      "Acuerdo por pares": _pct(np.mean(acuerdos)), "Kappa ponderada": f"{np.nanmean(kappas):.2f}",
                      "Cambio de sentido": _pct(giro.mean()), "Dispersión (puntos)": f"{disp.mean():.2f}"})
        ident[ag] = identico.mean()
    tabla = pd.DataFrame(filas)
    _barras(list(ident), list(ident.values()), carpeta / "repetibilidad.png",
            "Casos con el mismo rating en todas las repeticiones")
    L = ["# Repetibilidad del sistema congelado\n",
         f"Repeticiones: {len(reps)} · casos (valor y día) con al menos dos repeticiones: "
         f"{int(todo.notna().any(axis=1).sum())}\n",
         "Idéntico = mismo rating en todas las repeticiones. Kappa ponderada = acuerdo por pares corregido por azar, "
         "penalizando más los saltos grandes. Cambio de sentido = compra en una repetición y venta en otra.\n",
         _tabla_md(tabla), "\n![Repetibilidad](repetibilidad.png)\n", "## Conclusión\n"]
    if len(reps) < MIN_REPETICIONES:
        L.append(f"Con {len(reps)} repeticiones (el plan fija {MIN_REPETICIONES}) las proporciones son poco precisas.\n")
    resumen = {"repeticiones": len(reps), "casos": int(todo.notna().any(axis=1).sum()), "dictamen": None}
    if "Portfolio Manager" in ident:
        fila = next(f for f in filas if f["Agente"] == "Portfolio Manager")
        giro = float(fila["Cambio de sentido"].rstrip("%")) / 100
        resumen.update(pm_identico=float(ident["Portfolio Manager"]), pm_cambio_sentido=giro,
                       dictamen=("estable" if ident["Portfolio Manager"] >= 0.8 and giro < 0.05 else
                                 "inestable" if giro >= 0.10 else "ruido en la intensidad"))
        if ident["Portfolio Manager"] >= 0.8 and giro < 0.05:
            L.append("El Portfolio Manager es estable: con las mismas entradas repite casi siempre el rating. "
                     "El registro de enero es representativo del sistema.")
        elif giro >= 0.10:
            L.append(f"Atención: en el {fila['Cambio de sentido']} de los casos el Portfolio Manager cambia de compra a "
                     "venta al repetir. Una parte de los resultados del trimestre es azar del muestreo: dilo en la memoria "
                     "(Haiku 5.5 y Sonnet 5.5 no admiten temperatura: el esfuerzo ya está fijado en low).")
        else:
            L.append(f"El Portfolio Manager repite el rating en el {fila['Idéntico en todas']} de los casos y casi nunca "
                     "cambia de sentido: hay ruido en la intensidad (Buy frente a Overweight), no en la dirección.")
    (carpeta / "repetibilidad.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=1), encoding="utf-8")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(_tabla_md(tabla))
    print(f"Informe en {carpeta / 'informe.md'}")


# ---------------------------------------------------------------------------
# 4) Fiabilidad operativa
# ---------------------------------------------------------------------------

def fiabilidad(args) -> None:
    carpeta = Path(args.carpeta) / "fiabilidad"
    carpeta.mkdir(parents=True, exist_ok=True)
    ejs = pd.DataFrame(leer_ejecuciones(Path(args.logs).expanduser()))
    if ejs.empty:
        sys.exit(f"No hay full_states_log_*.json en {args.logs}")
    ejs["fecha"] = pd.to_datetime(ejs["fecha"]).dt.normalize()
    inicio = pd.Timestamp(args.inicio) if args.inicio else ejs["fecha"].min()
    fin = pd.Timestamp(args.fin) if args.fin else ejs["fecha"].max()
    ejs = ejs[(ejs["fecha"] >= inicio) & (ejs["fecha"] <= fin)].drop_duplicates(["valor", "fecha"], keep="last")
    n = len(ejs)
    faltan, esperadas, por_valor = [], 0, []
    for v, g in ejs.groupby("valor"):
        try:
            cal = cargar_ohlc(v, args, f"{inicio.year - 1}-01-01").index
            cal = cal[(cal >= inicio) & (cal <= fin)]
        except Exception:
            cal = pd.bdate_range(inicio, fin)
        hechas = set(g["fecha"])
        perdidas = [d for d in cal if d not in hechas]
        faltan += [{"valor": v, "fecha": d.date()} for d in perdidas]
        esperadas += len(cal)
        por_valor.append({"Valor": v, "Ejecuciones": len(g), "Sesiones sin ejecución": len(perdidas),
                          "PM ilegible": int(g["portfolio_manager"].isna().sum())})
    pd.DataFrame(faltan).to_csv(carpeta / "sesiones_sin_ejecucion.csv", index=False)

    filas = [("Sesiones sin ejecución", len(faltan), esperadas, "error")]
    for a in ANALISTAS:
        filas.append((f"Informe vacío del analista {NOMBRE_ANALISTA[a]}",
                      int(ejs["informes"].map(lambda i: len((i.get(a) or "").strip()) < 50).sum()), n, "error"))
    con_sent = ejs["informes"].map(lambda i: len((i.get("sentimiento") or "").strip()) >= 50)
    filas.append(("Sentimiento sin cabecera legible",
                  int((con_sent & ejs["informes"].map(lambda i: banda_sentimiento(i.get("sentimiento")) is None)).sum()),
                  int(con_sent.sum()), "error"))
    for col, nombre in (("research_manager", "Research Manager"), ("trader", "Trader"), ("portfolio_manager", "Portfolio Manager")):
        filas.append((f"Rating ilegible del {nombre}", int(ejs[col].isna().sum()), n, "error"))
    tr, pm, rm = ejs["trader"], ejs["portfolio_manager"], ejs["research_manager"]
    filas.append(("Trader y PM en sentido contrario",
                  int((((tr == "B") & pm.isin(CORTO)) | ((tr == "S") & pm.isin(LARGO))).sum()),
                  int((tr.notna() & pm.notna()).sum()), "a revisar"))
    filas.append(("El PM da la vuelta al Research Manager",
                  int(((rm.isin(LARGO) & pm.isin(CORTO)) | (rm.isin(CORTO) & pm.isin(LARGO))).sum()),
                  int((rm.notna() & pm.notna()).sum()), "informativo"))
    if args.stops and Path(args.stops).exists():
        s = pd.read_csv(args.stops)
        for banda, nombre, tipo in (("sin stop", "Trader sin stop", "a revisar"),
                                    ("en porcentaje (TradingAgents lo descarta)", "Stop en porcentaje (se pierde)", "error"),
                                    ("incoherente (lado equivocado)", "Stop en el lado equivocado", "error")):
            filas.append((nombre, int((s["banda"] == banda).sum()), len(s), tipo))
    if args.cifras and Path(args.cifras).exists():
        c = pd.read_csv(args.cifras)
        ver = c[c["veredicto"] != "no verificable"]
        filas.append(("Cifras erróneas del analista fundamental", int((ver["veredicto"] == "errónea").sum()), len(ver), "error"))
    tabla = pd.DataFrame(filas, columns=["Incidencia", "Casos", "Sobre", "Tipo"])
    tabla["%"] = [c / s if s else np.nan for c, s in zip(tabla["Casos"], tabla["Sobre"])]
    _barras(list(tabla["Incidencia"]), list(tabla["%"]), carpeta / "incidencias.png", "Porcentaje de casos",
            grises=set(tabla.loc[tabla["Tipo"] != "error", "Incidencia"]))
    tabla_md = tabla.assign(**{"%": tabla["%"].map(_pct)})[["Incidencia", "Casos", "Sobre", "%", "Tipo"]]
    errores = tabla[tabla["Tipo"] == "error"]
    peor = errores.sort_values("%", ascending=False).iloc[0] if len(errores) else None
    L = ["# Fiabilidad operativa del sistema\n",
         f"Periodo: {inicio:%d/%m/%Y} – {fin:%d/%m/%Y} · ejecuciones: {n} · valores: {ejs['valor'].nunique()}\n",
         "Error = el sistema falló; a revisar = puede ser legítimo, pero conviene mirarlo; informativo = "
         "comportamiento esperado (el equipo de riesgo puede revocar al Research Manager).\n",
         _tabla_md(tabla_md), "\n![Incidencias](incidencias.png)\n",
         "## Por valor\n", _tabla_md(pd.DataFrame(por_valor)), "\n## Conclusión\n",
         (f"La incidencia más frecuente es «{peor['Incidencia']}» ({_pct(peor['%'])}). " if peor is not None else "") +
         "Documenta en la memoria cómo tratas cada una: una sesión sin ejecución no es una recomendación de Hold, "
         "y un rating ilegible cuenta como «sin decisión» en Trading-R1."]
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(_tabla_md(tabla_md))
    print(f"Informe en {carpeta / 'informe.md'}")


# ---------------------------------------------------------------------------
# 5) Estilo de cartera
# ---------------------------------------------------------------------------

def estilo(args) -> None:
    """Estilo de las carteras del libro del Back Office: las mismas para agentes, humano, modelos y reglas."""
    carpeta = Path(args.carpeta) / "estilo"
    carpeta.mkdir(parents=True, exist_ok=True)
    dec, inicio = _decisiones(args)
    libro = leer_libro(Path(args.carteras), incluir_indice=False)
    if not libro:
        sys.exit(f"No hay carteras en {args.carteras}; ejecuta antes python -m tfg.lod1_back_office.libro_carteras.")
    filas = []
    for nombre, df in libro.items():
        d = df[df.index >= inicio]
        if d.empty:
            continue
        W = pd.DataFrame([json.loads(x) for x in d["pesos"]], index=d.index).fillna(0.0)
        inv = d["invertido"]
        semanas = max(len(d) / 5, 1)
        hhi = (W ** 2).sum(axis=1) / inv.where(inv > 0) ** 2
        filas.append({"Cartera": nombre, "Exposición media": _pct(inv.mean()), "Liquidez media": _pct(1 - inv.mean()),
                      "Días todo en liquidez": _pct((inv <= 1e-9).mean()), "Posiciones medias": f"{d['n_valores'].mean():.1f}",
                      "Rotación por semana": _pct(d["rotacion"].sum() / semanas), "Órdenes por semana": f"{d['ordenes'].sum() / semanas:.1f}",
                      "Peso máximo medio": _pct(W.max(axis=1)[inv > 0].mean()) if (inv > 0).any() else "-",
                      "Herfindahl medio": f"{hhi.mean():.2f}" if hhi.notna().any() else "-"})
    tabla = pd.DataFrame(filas)
    cambios_rating = []
    for v, g in dec.sort_values("fecha").groupby("valor"):
        r = g["portfolio_manager"].dropna()
        semanas = max((g["fecha"].max() - g["fecha"].min()).days / 7, 1)
        cambios_rating.append((r != r.shift()).iloc[1:].sum() / semanas)
    n_val = len({v for df in libro.values() for x in df["pesos"] for v in json.loads(x)})
    L = ["# Estilo de cartera\n",
         "Las carteras del libro del Back Office (libro_carteras.py): la misma regla para todas las fuentes. Con N valores, "
         f"una cartera perfectamente repartida tiene Herfindahl 1/N = {1 / max(n_val, 1):.2f}. Riesgo y estrés: en el motor "
         "de riesgo (motor_riesgo.py), que mide estas mismas carteras.\n",
         _tabla_md(tabla),
         f"\nEl Portfolio Manager cambia de rating {np.mean(cambios_rating):.2f} veces por valor y semana.",
         "\n## Conclusión\n"]
    ag = next((f for f in filas if f["Cartera"] == AGENTES), None)
    bh = next((f for f in filas if f["Cartera"] == "Siempre Overweight · 1/N"), None)
    if ag and bh:
        L.append(f"Los agentes están invertidos de media el {ag['Exposición media']} (siempre Overweight, el "
                 f"{bh['Exposición media']}) y rotan el {ag['Rotación por semana']} de la cartera por semana. Compáralo con "
                 "H8: menos exposición en un periodo alcista es el sesgo conservador de FINSABER.")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(_tabla_md(tabla))
    print(f"Informe en {carpeta / 'informe.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Pruebas de robustez del TFG")
    ap.add_argument("--carpeta", default="robustez")
    ap.add_argument("--csv", help="carpeta con VALOR.csv (Date,Open,High,Low,Close) en vez de yfinance")
    ap.add_argument("--semilla", type=int, default=42)
    ap.add_argument("--capital", type=float, default=10000)
    ap.add_argument("--comision", type=float, default=1.0)
    ap.add_argument("--deslizamiento", type=float, default=0.0005)
    ap.add_argument("--cambio", type=float, default=0.0025)
    ap.add_argument("--rf", type=float, default=0.03, help="réplica de FINSABER por valor: su tipo libre del 3 %")
    sub = ap.add_subparsers(dest="paso", required=True)

    def con_decisiones(p):
        p.add_argument("--casos", default="desacuerdo_analistas/casos.csv")
        p.add_argument("--logs", help="si no hay casos.csv, carpeta de logs de TradingAgents")
        p.add_argument("--inicio", help="inicio del periodo (por defecto, la primera decisión)")
    r = sub.add_parser("retraso")
    con_decisiones(r)
    r.add_argument("--retrasos", default="0,1,2,3,5")
    r.add_argument("--ejecuciones", help="CSV fecha,valor,operacion (compra o venta) con tus órdenes reales")
    s = sub.add_parser("sin_un_valor")
    con_decisiones(s)
    s.add_argument("--humano", help="CSV fecha,valor,decision")
    s.add_argument("--concurso", default="concurso_fuentes/concurso/senal_combinada.csv")
    p = sub.add_parser("repetibilidad")
    p.add_argument("--raiz", default="repeticiones")
    p.add_argument("--carpetas", help="carpetas de logs de cada repetición, separadas por comas")
    p.add_argument("--preparar", type=int, help="crea K carpetas de repetición y escribe los comandos")
    p.add_argument("--memoria", default="~/.tradingagents/memory/trading_memory.md")
    f = sub.add_parser("fiabilidad")
    f.add_argument("--logs", default="~/.tradingagents/logs")
    f.add_argument("--inicio")
    f.add_argument("--fin")
    f.add_argument("--cifras", help="cifras_verificadas.csv de auditoria_cifras.py")
    f.add_argument("--stops", help="stops_auditados.csv de concurso_fuentes.py stops")
    e = sub.add_parser("estilo")
    con_decisiones(e)
    e.add_argument("--carteras", default="libro_carteras/resultados", help="carpeta del libro (catalogo.csv)")
    args = ap.parse_args()
    {"retraso": retraso, "sin_un_valor": sin_un_valor, "repetibilidad": repetibilidad,
     "fiabilidad": fiabilidad, "estilo": estilo}[args.paso](args)


if __name__ == "__main__":
    main()
