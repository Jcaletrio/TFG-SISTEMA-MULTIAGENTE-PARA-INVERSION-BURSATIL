"""
Informe de rendimiento de todas las fuentes y de todas las carteras del libro, con una sola forma de medir.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: al cierre del periodo (24/02/2027 para enero, con las etiquetas a 15 sesiones; 3/03/2027 para las de
  21 sesiones) y al final de cualquier periodo posterior; hasta --sombra-hasta escribe el informe sin mostrarlo
Lee: referencias_finsaber/vivo/senales_puntuadas.csv (la tabla única de señales puntuadas), el libro del Back Office
  (catalogo.csv y diario_*.csv), registro_tesis/fichas.csv (cifras y convicción del PM), precios y el €STR (estr.csv)
Escribe: rendimiento_fuentes/

Todas las fuentes se miden igual: el Portfolio Manager, el humano, Investing.com, el consenso de Yahoo, los modelos de
referencia, las reglas de FINSABER y las constantes; y todas las carteras con la misma regla (libro_carteras.py). Las
métricas son las de tfg.comun.rendimiento y los contrastes los de tfg.comun.estadistica.

  1. Calidad de la recomendación, en cinco niveles de Trading-R1 (la medida principal, pre-registrada), en el orden
     del TFG: exactitud y exactitud equilibrada → matriz de confusión → curva de pérdida → precisión por clase →
     recall y F1 por clase, con F1 macro → kappa de Cohen y ponderada (frente a la etiqueta y frente a Investing) →
     conclusión. Un rating ilegible o no emitido cuenta como fallo y vale −1,5.
  2. Tres clases (sube, neutral, baja) a 1, 5 y 21 sesiones desde el primer cierre posterior a la decisión, con una
     banda neutral de ±0,5·σ_h; σ_h es la volatilidad diaria de las 250 sesiones anteriores al inicio por √h (la
     mediana del universo para los valores sin esa historia). Exploratoria.
  3. Probabilidades (regresión logística y boosting): Brier, log loss y curva de calibración (ECE).
  4. Predicción numérica: rentabilidad implícita en el precio objetivo del PM a su horizonte y rentabilidad prevista
     por el ARIMA a 15 sesiones: MAE, RMSE, U de Theil y acierto direccional con Pesaran-Timmermann.
  5. Coeficiente de información por fecha (IC y Rank IC con su ICIR) entre los puntos de cada fuente (−2 a +2) y la
     rentabilidad a 15 sesiones; Pesaran-Timmermann de dirección; McNemar frente al PM; Diebold-Mariano frente al
     PM; Benjamini-Hochberg en cada familia exploratoria. Acierto y recompensa del PM según su convicción.
  6. Carteras del libro, netas de costes: rentabilidad, volatilidad, Sharpe, Sortino, Calmar, caída máxima y su
     duración, días ganadores, operaciones (ganadoras, factor de beneficio, ganancia media entre pérdida media),
     rotación anual; frente a 1/N comprar y mantener y frente al índice en euros: tracking error, information ratio,
     alfa de Jensen y beta; diferencia de Sharpe de Ledoit-Wolf frente a 1/N comprar y mantener; Sharpe deflactado
     con N = carteras probadas.
  7. Selección entre muchas fuentes y carteras: Model Confidence Set, Reality Check y SPA (frente al PM y frente a 1/N
     comprar y mantener) y PBO por validación cruzada combinatoria sobre el libro largo (diez años).
  8. Conclusión.
Con 19 sesiones, el MCS, el SPA, el Sharpe deflactado y el PBO del periodo darán evidencia insuficiente; el PBO solo
se calcula con el libro largo. Ninguna cifra de este informe se enseña al humano durante el estudio (H4).

Uso:
  python -m tfg.lod2_validacion.hipotesis.rendimiento_fuentes --senales referencias_finsaber/vivo/senales_puntuadas.csv \\
      --carteras libro_carteras/resultados --fichas registro_tesis/fichas.csv --estr estr.csv [--csv precios] \\
      [--inicio 2027-01-01 --fin 2027-01-31] [--mostrar]
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import tfg.comun.estadistica as es
import tfg.comun.etiquetado as et
import tfg.comun.rendimiento as rd
import tfg.comun.universo as un
from tfg.comun.escala import F_AGENTES, F_HUMANO, PUNTOS, SENTIDO
from tfg.comun.libro import INDICE, REFERENCIA, leer_catalogo, leer_libro, retorno_realizado
from tfg.comun.precios import cargar_ohlc, cargar_precios
from tfg.comun.presentacion import _estilo, _tabla_md, SERIES, TINTA, TINTA2
from tfg.lod1_back_office.libro_carteras import coste_proporcional
from tfg.lod1_front_office.fuentes import F_INVESTING
from tfg.lod1_front_office.modelos_referencia import F_ARIMA, F_GB, F_LOGIT, PROB

HORIZONTES = (1, 5, 21)                 # 1 día, 1 semana y 1 mes de sesiones
BANDA = 0.5                             # banda neutral: ±0,5·σ_h
H_IC = et.SESIONES_MAX                  # 15 sesiones, el horizonte de la etiqueta
TRES = ["baja", "neutral", "sube"]
MIN_SESIONES = 15                       # como la familia principal
MIN_DSR = 30                            # el plan: el Sharpe deflactado con al menos 30 rentabilidades


def _f(x, d=3) -> str:
    return "-" if x is None or not np.isfinite(x) else f"{x:.{d}f}"


def _pc(x, d=1) -> str:
    return "-" if x is None or not np.isfinite(x) else f"{x:.{d}%}"


def _pv(x) -> str:
    return "-" if x is None or not np.isfinite(x) else f"{x:.4f}"


def _orden(fuentes: list[str]) -> list[str]:
    primeras = [F_AGENTES, F_HUMANO, F_INVESTING]
    return [f for f in primeras if f in fuentes] + sorted(f for f in fuentes if f not in primeras)


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------

def leer_senales(ruta: str, inicio, fin) -> pd.DataFrame:
    s = pd.read_csv(ruta, parse_dates=["fecha"])
    s = s[(s["fecha"] >= pd.Timestamp(inicio)) & (s["fecha"] <= pd.Timestamp(fin))]
    return s[s["etiqueta"].isin(et.CLASES)].copy()


def rentabilidades_futuras(senales: pd.DataFrame, args, inicio) -> tuple[pd.DataFrame, dict]:
    """Por decisión: rentabilidad del primer cierre posterior a h sesiones después (h = 1, 5, 15, 21), en moneda
    local, y la σ diaria previa al periodo de cada valor (para la banda neutral)."""
    filas, sig = [], {}
    pares = senales[["valor", "fecha"]].drop_duplicates()
    for v, g in pares.groupby("valor"):
        try:
            c = cargar_ohlc(v, args, f"{pd.Timestamp(inicio).year - 2}-01-01")["Close"].dropna()
        except Exception as exc:          # noqa: BLE001 — un valor sin datos no detiene el informe
            print(f"  aviso: sin precios de {v} ({exc})")
            continue
        c.index = pd.to_datetime(c.index).tz_localize(None).normalize()
        previos = c[c.index < pd.Timestamp(inicio)].pct_change().dropna().tail(250)
        if len(previos) >= 250:
            sig[v] = float(previos.std(ddof=1))
        idx = c.index
        for f in g["fecha"]:
            e = idx.searchsorted(f, side="right")
            fila = {"valor": v, "fecha": f}
            for h in sorted(set(HORIZONTES) | {H_IC}):
                fila[f"r_{h}"] = float(c.iloc[e + h] / c.iloc[e] - 1) if e + h < len(idx) else np.nan
            filas.append(fila)
    med = float(np.median(list(sig.values()))) if sig else np.nan
    sig_all = {v: sig.get(v, med) for v in pares["valor"].unique()}
    return pd.DataFrame(filas), sig_all


def tres_clases(r: float, sigma: float, h: int) -> str | None:
    if not np.isfinite(r) or not np.isfinite(sigma):
        return None
    u = BANDA * sigma * np.sqrt(h)
    return "sube" if r > u else "baja" if r < -u else "neutral"


PRED_TRES = {"SB": "sube", "B": "sube", "H": "neutral", "S": "baja", "SS": "baja"}


# ---------------------------------------------------------------------------
# 1 a 5: fuentes
# ---------------------------------------------------------------------------

def clasificacion_fuentes(sen: pd.DataFrame, fuentes: list[str]) -> tuple[pd.DataFrame, dict]:
    inv = sen[sen["fuente"] == F_INVESTING][["valor", "fecha", "clase"]].rename(columns={"clase": "inv"})
    filas, cls = [], {}
    for f in fuentes:
        x = sen[sen["fuente"] == f]
        r = et.resumen(list(x["clase"]), list(x["etiqueta"]))
        cls[f] = r
        k_inv = np.nan
        if f != F_INVESTING and len(inv):
            y = x.merge(inv, on=["valor", "fecha"])
            y = y[y["clase"].isin(et.CLASES) & y["inv"].isin(et.CLASES)]
            if len(y) >= 10:
                k_inv = rd.clasificacion(list(y["clase"]), list(y["inv"]), et.CLASES)["kappa_ponderada"]
        filas.append({"fuente": f, "n": r["n"], "sin_decision": r["sin_decision"], "exactitud": r["exactitud"],
                      "exactitud_equilibrada": r["exactitud_equilibrada"], "acierto_direccional": r["acierto_direccional"],
                      "recompensa_media": r["recompensa_media"], "recompensa_normalizada": r["recompensa_normalizada"],
                      "f1_macro": r["f1_macro"], "kappa_cohen": r["kappa_cohen"], "kappa_ponderada": r["kappa_ponderada"],
                      "kappa_ponderada_investing": k_inv,
                      **{f"precision_{c}": r["precision"][c] for c in et.CLASES},
                      **{f"recall_{c}": r["recall"][c] for c in et.CLASES},
                      **{f"f1_{c}": r["f1"][c] for c in et.CLASES}})
    return pd.DataFrame(filas), cls


def tres_clases_fuentes(sen: pd.DataFrame, fut: pd.DataFrame, sig: dict, fuentes: list[str]) -> pd.DataFrame:
    x = sen.merge(fut, on=["valor", "fecha"], how="left")
    filas = []
    for h in HORIZONTES:
        x[f"real_{h}"] = [tres_clases(r, sig.get(v, np.nan), h) for r, v in zip(x[f"r_{h}"], x["valor"])]
        for f in fuentes:
            y = x[(x["fuente"] == f) & x[f"real_{h}"].notna()]
            c = rd.clasificacion([PRED_TRES.get(p) for p in y["clase"]], list(y[f"real_{h}"]), TRES)
            if not c.get("n"):
                continue
            filas.append({"horizonte": h, "fuente": f, "n": c["n"], "exactitud": c["exactitud"],
                          "exactitud_equilibrada": c["exactitud_equilibrada"], "f1_macro": c["f1_macro"],
                          "kappa_cohen": c["kappa_cohen"],
                          **{f"recall_{k}": c["recall"][k] for k in TRES}})
    return pd.DataFrame(filas)


def probabilidades_modelos(sen: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    filas, curvas = [], {}
    if not set(PROB) <= set(sen.columns):
        return pd.DataFrame(), {}
    for m in (F_LOGIT, F_GB):
        x = sen[(sen["fuente"] == m)].dropna(subset=PROB)
        if x.empty:
            continue
        p = rd.probabilidades(x[PROB].to_numpy(float), list(x["etiqueta"]), et.CLASES)
        if not p.get("n"):
            continue
        curvas[m] = p.pop("curva")
        filas.append({"modelo": m, **p})
    return pd.DataFrame(filas), curvas


def numerico(sen: pd.DataFrame, fut: pd.DataFrame, fichas: pd.DataFrame | None) -> pd.DataFrame:
    filas = []
    if fichas is not None and {"rent_implicita", "ret_h"} <= set(fichas.columns):
        y = fichas.dropna(subset=["rent_implicita", "ret_h"])
        e = rd.error_numerico(y["rent_implicita"], y["ret_h"])
        pt = es.pesaran_timmermann(y["rent_implicita"], y["ret_h"])
        filas.append({"fuente": f"{F_AGENTES}: precio objetivo", "horizonte": "el declarado", **e,
                      "pt": pt["est"], "p_pt": pt["p"]})
    if "rent_prevista" in sen:
        x = sen[sen["fuente"] == F_ARIMA].merge(fut, on=["valor", "fecha"], how="left").dropna(subset=["rent_prevista", f"r_{H_IC}"])
        if len(x):
            e = rd.error_numerico(x["rent_prevista"], x[f"r_{H_IC}"])
            pt = es.pesaran_timmermann(x["rent_prevista"], x[f"r_{H_IC}"])
            filas.append({"fuente": F_ARIMA, "horizonte": f"{H_IC} sesiones", **e, "pt": pt["est"], "p_pt": pt["p"]})
    return pd.DataFrame(filas)


def direccion_e_ic(sen: pd.DataFrame, fut: pd.DataFrame, fuentes: list[str], rng, n: int) -> pd.DataFrame:
    x = sen.merge(fut, on=["valor", "fecha"], how="left")
    x["puntos"] = x["clase"].map(PUNTOS)
    piv = x.pivot_table(index=["valor", "fecha"], columns="fuente", values="recompensa")
    acierto = x.pivot_table(index=["valor", "fecha"], columns="fuente", values="acierto")
    filas = []
    for f in fuentes:
        y = x[x["fuente"] == f]
        pt = es.pesaran_timmermann(y["clase"].map(SENTIDO).astype(float), y["etiqueta"].map(SENTIDO).astype(float))
        serie = rd.ic_por_fecha(y, "puntos", f"r_{H_IC}")
        ic = rd.resumen_ic(serie, H_IC)
        fila = {"fuente": f, "pt": pt["est"], "p_pt": pt["p"], "acierto_pt": pt["acierto"], "azar_pt": pt["acierto_azar"],
                "fechas_ic": ic.get("fechas", 0), "ic": ic.get("ic", np.nan), "rank_ic": ic.get("rank_ic", np.nan),
                "icir": ic.get("ic_ir", np.nan), "rank_icir": ic.get("rank_ic_ir", np.nan), "p_ic": ic.get("p_rank_ic", np.nan)}
        if f != F_AGENTES and F_AGENTES in piv and f in piv:
            z = piv.dropna(subset=[f, F_AGENTES]).reset_index()
            d = (z[f] - z[F_AGENTES]).groupby(z["fecha"]).mean()
            c = es.contraste_dm(d, H_IC, rng)
            a = acierto.dropna(subset=[f, F_AGENTES])
            mc = es.mcnemar(a[f], a[F_AGENTES])
            fila.update({"frente_pm": c["efecto"], "ic_lo": c["ic"][0], "ic_hi": c["ic"][1], "p_dm": c["p"],
                         "solo_fuente": mc["solo_a"], "solo_pm": mc["solo_b"], "p_mcnemar": mc["p"]})
        filas.append(fila)
    t = pd.DataFrame(filas)
    for c in ("p_pt", "p_ic", "p_dm", "p_mcnemar"):
        if c in t:
            t[c.replace("p_", "bh_")] = es.benjamini_hochberg(list(t[c]))
    return t


def por_conviccion(sen: pd.DataFrame, fichas: pd.DataFrame | None) -> pd.DataFrame:
    if fichas is None or "conviccion" not in fichas:
        return pd.DataFrame()
    pm = sen[sen["fuente"] == F_AGENTES].merge(fichas[["valor", "fecha", "conviccion"]].drop_duplicates(["valor", "fecha"]),
                                               on=["valor", "fecha"], how="left")
    pm["conviccion"] = pm["conviccion"].fillna("sin dato").astype(str).str.lower()
    g = pm.groupby("conviccion")
    return pd.DataFrame({"decisiones": g.size(), "recompensa_media": g["recompensa"].mean(),
                         "acierto_direccional": g["acierto"].mean(),
                         "exactitud": g.apply(lambda d: float(np.mean(d["clase"] == d["etiqueta"])))}).reset_index()


# ---------------------------------------------------------------------------
# 6 y 7: carteras y selección
# ---------------------------------------------------------------------------

def carteras(libro: dict, precios: pd.DataFrame, args, rf: float, inicio, fin, rng, n: int) -> pd.DataFrame:
    def corta(s):
        return s[(s.index >= pd.Timestamp(inicio)) & (s.index <= pd.Timestamp(fin))]
    r_ref = corta(retorno_realizado(libro[REFERENCIA])) if REFERENCIA in libro else None
    r_ind = corta(retorno_realizado(libro[INDICE])) if INDICE in libro else None
    series = {nombre: corta(retorno_realizado(df)) for nombre, df in libro.items()}
    pruebas = [nombre for nombre in series if nombre != INDICE and len(series[nombre]) > 1]
    sr_diarios = [(s - rd.rf_diario(rf)).mean() / s.std(ddof=1) for s in (series[p] for p in pruebas) if s.std(ddof=1) > 0]

    def coste(v, p):
        return coste_proporcional(v, args) + args.coste_orden / (args.capital * max(p, 1e-9))
    filas, ops_todas = [], []
    for nombre, df in libro.items():
        r = series[nombre]
        if r.empty:
            continue
        d = df[(df.index >= pd.Timestamp(inicio)) & (df.index <= pd.Timestamp(fin))]
        m = rd.resultados(r, r_ref if nombre != REFERENCIA else None, rf)
        fila = {"cartera": nombre, **m, "rotacion_anual": rd.rotacion_anual(d)}
        if r_ind is not None and nombre != INDICE:
            fi = rd.frente_a(r, r_ind, rf)
            fila.update({"te_indice": fi["tracking_error"], "ir_indice": fi["information_ratio"],
                         "alfa_jensen_diaria": fi["alfa_diaria"], "alfa_jensen_anual": fi["alfa_anual"], "t_alfa": fi["t_alfa"],
                         "beta_indice": fi["beta"]})
        if nombre not in (INDICE,) and len(precios):
            op = rd.operaciones(d, precios, coste)
            fila.update(rd.resumen_operaciones(op))
            ops_todas.append(op.assign(cartera=nombre))
        if r_ref is not None and nombre not in (REFERENCIA, INDICE):
            lw = es.sharpe_ledoit_wolf(r, r_ref, rf, rng, n)
            fila.update({"lw_diferencia_sharpe": lw["diferencia"], "lw_p": lw["p"]})
        if nombre != INDICE:
            ds = es.sharpe_deflactado(r, sr_diarios, rf)
            fila.update({"dsr": ds["dsr"] if len(r) >= MIN_DSR else np.nan, "psr_0": ds["psr_0"], "pruebas_dsr": ds["pruebas"],
                         "sr0_anual": ds["sr0_anual"]})
        filas.append(fila)
    t = pd.DataFrame(filas)
    if "lw_p" in t:
        t["lw_bh"] = es.benjamini_hochberg(list(t["lw_p"]))
    if ops_todas:
        pd.concat(ops_todas, ignore_index=True).to_csv(Path(args.carpeta) / "operaciones.csv", index=False)
    return t


def seleccion(sen: pd.DataFrame, libro: dict, libro_largo: dict, fuentes: list[str], inicio, fin, rng, n: int,
              grupos: int) -> dict:
    out = {}
    piv = sen.pivot_table(index="fecha", columns="fuente", values="recompensa", aggfunc="mean").reindex(columns=fuentes)
    piv = piv.dropna(axis=1)            # solo las fuentes con decisión todos los días (el humano decide a veces: va aparte, H4)
    if len(piv) >= MIN_SESIONES and piv.shape[1] >= 2:
        out["mcs_fuentes"] = es.model_confidence_set(-piv, rng, 0.10, n)
        if F_AGENTES in piv:
            out["spa_fuentes"] = es.spa(piv[F_AGENTES], piv.drop(columns=F_AGENTES), rng, n)
    out["sesiones_fuentes"] = len(piv)
    R = pd.DataFrame({k: retorno_realizado(v) for k, v in libro.items() if k != INDICE})
    R = R[(R.index >= pd.Timestamp(inicio)) & (R.index <= pd.Timestamp(fin))].dropna(axis=1, how="all").dropna()
    if len(R) >= MIN_SESIONES and R.shape[1] >= 2:
        out["mcs_carteras"] = es.model_confidence_set(-R, rng, 0.10, n)
        if REFERENCIA in R:
            out["spa_carteras"] = es.spa(R[REFERENCIA], R.drop(columns=REFERENCIA), rng, n)
    out["sesiones_carteras"] = len(R)
    if libro_largo:
        L = pd.DataFrame({k: retorno_realizado(v) for k, v in libro_largo.items() if k != INDICE}).dropna()
        L = L[L.index < pd.Timestamp(inicio)]          # solo lo que hubo antes del periodo: elegir la regla es un ex ante
        out["pbo"] = es.pbo(L, grupos)
        out["pbo"]["desde"] = str(L.index.min().date()) if len(L) else "-"
        out["pbo"]["hasta"] = str(L.index.max().date()) if len(L) else "-"
    return out


# ---------------------------------------------------------------------------
# Gráficos
# ---------------------------------------------------------------------------

def _principales(tabla: pd.DataFrame) -> list[str]:
    base = [f for f in (F_AGENTES, F_HUMANO, F_INVESTING) if f in set(tabla["fuente"])]
    resto = tabla[~tabla["fuente"].isin(base)].sort_values("recompensa_media", ascending=False)["fuente"].tolist()
    return (base + resto)[:4]


def grafico_perdida(sen: pd.DataFrame, fuentes: list[str], ruta: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 3.8), dpi=110)
    _estilo(ax)
    for i, f in enumerate(fuentes):
        d = -sen[sen["fuente"] == f].groupby("fecha")["recompensa"].mean().sort_index()
        c = d.expanding().mean()
        ax.plot(c.index, c.values, color=SERIES[i % len(SERIES)], lw=2, label=f)
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.set_ylabel("Pérdida media acumulada (−recompensa)", color=TINTA2, fontsize=8)
    ax.set_title("Curva de pérdida por fecha de decisión", loc="left", fontsize=10, color=TINTA)
    ax.legend(frameon=False, fontsize=8, labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def grafico_clases(tabla: pd.DataFrame, fuentes: list[str], medida: str, ruta: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 3.6), dpi=110)
    _estilo(ax)
    ancho = 0.8 / max(len(fuentes), 1)
    x = np.arange(len(et.CLASES))
    for i, f in enumerate(fuentes):
        fila = tabla[tabla["fuente"] == f].iloc[0]
        v = [fila[f"{medida}_{c}"] for c in et.CLASES]
        ax.bar(x + i * ancho, np.nan_to_num(np.array(v, float)) * 100, width=ancho - 0.03, color=SERIES[i % len(SERIES)], label=f)
    ax.set_xticks(x + ancho * (len(fuentes) - 1) / 2, et.CLASES, fontsize=8, color=TINTA)
    ax.set_ylabel(f"{medida.capitalize()} (%)", fontsize=8, color=TINTA2)
    ax.set_title(f"{medida.capitalize()} por clase", loc="left", fontsize=10, color=TINTA)
    ax.legend(frameon=False, fontsize=8, labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def grafico_calibracion(curvas: dict, ruta: Path) -> None:
    fig, ax = plt.subplots(figsize=(4.6, 4.2), dpi=110)
    _estilo(ax)
    ax.plot([0, 1], [0, 1], color="#bdbdbd", lw=1, label="Calibración perfecta")
    for i, (m, c) in enumerate(curvas.items()):
        ax.plot(c["prevista"], c["real"], marker="o", ms=5, lw=2, color=SERIES[i % len(SERIES)], label=m)
    ax.set_xlabel("Probabilidad prevista", fontsize=8, color=TINTA2)
    ax.set_ylabel("Frecuencia observada", fontsize=8, color=TINTA2)
    ax.legend(frameon=False, fontsize=8, labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


# ---------------------------------------------------------------------------
# Informe
# ---------------------------------------------------------------------------

def informe(args) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    inicio, fin = pd.Timestamp(args.inicio), pd.Timestamp(args.fin)
    rf, origen_rf = rd.resolver_rf(args, inicio, fin)
    sen = leer_senales(args.senales, inicio, fin) if args.senales else pd.DataFrame()
    fichas = None
    if args.fichas and Path(args.fichas).exists():
        fichas = pd.read_csv(args.fichas, parse_dates=["fecha"])
        fichas = fichas[(fichas["fecha"] >= inicio) & (fichas["fecha"] <= fin)]
    L = ["# Rendimiento de las fuentes y de las carteras\n",
         f"Periodo: {inicio.date()} a {fin.date()} · tipo libre de riesgo: {origen_rf} · una sola forma de medir: "
         "tfg.comun.rendimiento y tfg.comun.estadistica para todas las fuentes y todas las carteras.\n"]
    conclusion = []

    if len(sen):
        fuentes = _orden(sorted(sen["fuente"].unique()))
        fut, sig = rentabilidades_futuras(sen, args, inicio)
        tabla, cls = clasificacion_fuentes(sen, fuentes)
        tabla.to_csv(carpeta / "clasificacion.csv", index=False)
        pd.concat([c["matriz_confusion"].assign(fuente=f) for f, c in cls.items()]).to_csv(carpeta / "matrices.csv")
        princ = _principales(tabla)
        L += [f"Fuentes: {len(fuentes)} · decisiones con etiqueta: {len(sen[sen['fuente'] == fuentes[0]])} de la primera "
              f"fuente · sesiones: {sen['fecha'].nunique()}.\n",
              "## 1. Calidad de la recomendación (cinco niveles de Trading-R1)\n", "### 1.1 Exactitud\n",
              _tabla_md(pd.DataFrame({"Fuente": tabla["fuente"], "n": tabla["n"], "Sin decisión": tabla["sin_decision"],
                                      "Exactitud": tabla["exactitud"].map(_pc),
                                      "Exactitud equilibrada": tabla["exactitud_equilibrada"].map(_pc),
                                      "Acierto de dirección": tabla["acierto_direccional"].map(_pc),
                                      "Recompensa media": tabla["recompensa_media"].map(_f),
                                      "Recompensa normalizada": tabla["recompensa_normalizada"].map(_f)})),
              "\nLa exactitud equilibrada es la media del recall de las clases que se dieron: no premia decir siempre la "
              "clase más frecuente. Un rating ilegible o no emitido cuenta como fallo.\n",
              "### 1.2 Matriz de confusión\n"]
        for f in [x for x in (F_AGENTES, F_HUMANO) if x in cls]:
            L += [f"**{f}** (filas: lo que dijo; columnas: lo que pasó)\n", _tabla_md(cls[f]["matriz_confusion"].rename_axis("").reset_index()), ""]
        L += ["Las matrices de todas las fuentes están en matrices.csv.\n", "### 1.3 Curva de pérdida\n",
              "![Curva de pérdida](curva_perdida.png)\n",
              "Pérdida = −recompensa de Trading-R1, media acumulada por fecha de decisión: si baja, la fuente acierta "
              "más con el tiempo.\n", "### 1.4 Precisión por clase\n",
              _tabla_md(pd.DataFrame({"Fuente": tabla["fuente"], **{c: tabla[f"precision_{c}"].map(_pc) for c in et.CLASES}})),
              "\n![Precisión](precision.png)\n", "### 1.5 Recall y F1 por clase\n",
              _tabla_md(pd.DataFrame({"Fuente": tabla["fuente"], **{f"Recall {c}": tabla[f"recall_{c}"].map(_pc) for c in et.CLASES},
                                      **{f"F1 {c}": tabla[f"f1_{c}"].map(_f) for c in et.CLASES},
                                      "F1 macro": tabla["f1_macro"].map(_f)})),
              "\n![Recall](recall.png)\n", "### 1.6 Concordancia (kappa)\n",
              _tabla_md(pd.DataFrame({"Fuente": tabla["fuente"], "Kappa de Cohen": tabla["kappa_cohen"].map(_f),
                                      "Kappa ponderada": tabla["kappa_ponderada"].map(_f),
                                      "Kappa ponderada frente a Investing": tabla["kappa_ponderada_investing"].map(_f)})),
              "\nLa kappa de Cohen trata igual cualquier error; la ponderada cuadrática castiga más confundir Strong Buy con "
              "Strong Sell que con Buy. Frente a la etiqueta mide acierto; frente a Investing, parecido (H3, con su "
              "contraste de permutación, está en contrastes_principales.py).\n"]
        grafico_perdida(sen, princ, carpeta / "curva_perdida.png")
        grafico_clases(tabla, princ, "precision", carpeta / "precision.png")
        grafico_clases(tabla, princ, "recall", carpeta / "recall.png")

        t3 = tres_clases_fuentes(sen, fut, sig, fuentes)
        t3.to_csv(carpeta / "tres_clases.csv", index=False)
        L += ["## 2. Tres clases a 1, 5 y 21 sesiones (exploratoria)\n",
              f"Sube, neutral o baja según la rentabilidad del primer cierre posterior a la decisión a h sesiones después, "
              f"con banda neutral de ±{BANDA}·σ_h (σ diaria de las 250 sesiones anteriores al {inicio.date()} por √h). "
              "Buy y Overweight (Strong Buy y Buy) cuentan como sube; Hold, neutral; Underweight y Sell, baja. Las "
              "etiquetas a 21 sesiones se completan un mes después del fin del periodo.\n"]
        if len(t3):
            for h in HORIZONTES:
                x = t3[t3["horizonte"] == h]
                if len(x):
                    L += [f"**{h} {'sesión' if h == 1 else 'sesiones'}**\n",
                          _tabla_md(pd.DataFrame({"Fuente": x["fuente"], "n": x["n"], "Exactitud": x["exactitud"].map(_pc),
                                                  "Exactitud equilibrada": x["exactitud_equilibrada"].map(_pc),
                                                  "F1 macro": x["f1_macro"].map(_f), "Kappa de Cohen": x["kappa_cohen"].map(_f)})), ""]
        else:
            L.append("Aún no hay rentabilidades a esos horizontes.\n")

        tp, curvas = probabilidades_modelos(sen)
        L += ["## 3. Probabilidades de los modelos\n"]
        if len(tp):
            tp.to_csv(carpeta / "probabilidades.csv", index=False)
            pd.concat([c.assign(modelo=m) for m, c in curvas.items()]).to_csv(carpeta / "calibracion.csv", index=False)
            grafico_calibracion(curvas, carpeta / "calibracion.png")
            L += [_tabla_md(pd.DataFrame({"Modelo": tp["modelo"], "n": tp["n"], "Brier": tp["brier"].map(_f),
                                          "Log loss": tp["log_loss"].map(_f), "ECE": tp["ece"].map(_f)})),
                  f"\nReferencia sin información (las cinco clases con 1/5): Brier {1 - 1 / 5:.3f}, log loss {np.log(5):.3f}. "
                  "ECE: distancia media entre la probabilidad prevista y la frecuencia observada.\n",
                  "![Calibración](calibracion.png)\n"]
        else:
            L.append("Las emisiones no traen probabilidades (exporta de nuevo con modelos_referencia.py).\n")

        tn = numerico(sen, fut, fichas)
        L += ["## 4. Predicción numérica\n"]
        if len(tn):
            tn.to_csv(carpeta / "numerico.csv", index=False)
            L += [_tabla_md(pd.DataFrame({"Fuente": tn["fuente"], "Horizonte": tn["horizonte"], "n": tn["n"],
                                          "MAE": tn["mae"].map(lambda x: _pc(x, 2)), "RMSE": tn["rmse"].map(lambda x: _pc(x, 2)),
                                          "U de Theil": tn["u_theil"].map(_f), "Acierto direccional": tn["acierto_direccional"].map(_pc),
                                          "p Pesaran-Timmermann": tn["p_pt"].map(_pv)})),
                  "\nU de Theil = RMSE entre el RMSE de prever cero: por debajo de 1, la cifra mejora a no prever nada. Sin "
                  "MAPE (con rentabilidades cerca de cero explota).\n"]
        else:
            L.append("No hay cifras previstas (precio objetivo del PM o rentabilidad del ARIMA).\n")

        td = direccion_e_ic(sen, fut, fuentes, rng, args.bootstrap)
        td.to_csv(carpeta / "direccion_ic.csv", index=False)
        L += ["## 5. Dirección, coeficiente de información y comparación con el PM\n",
              _tabla_md(pd.DataFrame({"Fuente": td["fuente"], "Acierto sin Hold": td["acierto_pt"].map(_pc),
                                      "Por azar": td["azar_pt"].map(_pc), "p PT": td["p_pt"].map(_pv), "BH": td["bh_pt"].map(_pv),
                                      "Fechas IC": td["fechas_ic"], "Rank IC": td["rank_ic"].map(_f),
                                      "ICIR": td["rank_icir"].map(_f), "p IC": td["p_ic"].map(_pv),
                                      "BH IC": td["bh_ic"].map(_pv)})),
              f"\nPesaran-Timmermann: acierto de dirección (sin Hold) frente al que daría el azar con las mismas "
              f"proporciones; p unilateral. Rank IC: Spearman, fecha a fecha, entre los puntos de la fuente (−2 a +2) y la "
              f"rentabilidad a {H_IC} sesiones de los valores; ICIR = media entre desviación; p con Diebold-Mariano HAC.\n"]
        if "frente_pm" in td:
            x = td[td["fuente"] != F_AGENTES]
            L += [_tabla_md(pd.DataFrame({"Fuente": x["fuente"], "Recompensa frente al PM": x["frente_pm"].map(_f),
                                          "IC 95 %": [f"[{_f(a)}, {_f(b)}]" for a, b in zip(x["ic_lo"], x["ic_hi"])],
                                          "p DM": x["p_dm"].map(_pv), "BH DM": x["bh_dm"].map(_pv),
                                          "Solo la fuente acierta": x["solo_fuente"], "Solo el PM acierta": x["solo_pm"],
                                          "p McNemar": x["p_mcnemar"].map(_pv), "BH McNemar": x["bh_mcnemar"].map(_pv)})),
                  "\nDiebold-Mariano HAC (h = 15) de la media diaria de diferencias, con IC por bootstrap estacionario; McNemar "
                  "con los aciertos de dirección emparejados. Benjamini-Hochberg en cada columna (familias exploratorias); H1a, "
                  "H1b y H1c, con Holm y la nula calibrada, están en contrastes_principales.py.\n"]
        tc = por_conviccion(sen, fichas)
        if len(tc):
            tc.to_csv(carpeta / "conviccion.csv", index=False)
            L += ["**Portfolio Manager según su convicción**\n",
                  _tabla_md(pd.DataFrame({"Convicción": tc["conviccion"], "Decisiones": tc["decisiones"],
                                          "Recompensa media": tc["recompensa_media"].map(_f),
                                          "Acierto de dirección": tc["acierto_direccional"].map(_pc),
                                          "Exactitud": tc["exactitud"].map(_pc)})), ""]
        mejor = tabla.sort_values("recompensa_media", ascending=False).iloc[0]
        fila_pm = tabla[tabla["fuente"] == F_AGENTES]
        conclusion.append(f"La fuente con más recompensa media en el periodo es {mejor['fuente']} "
                          f"({_f(mejor['recompensa_media'])}; exactitud {_pc(mejor['exactitud'])}).")
        if len(fila_pm):
            pm = fila_pm.iloc[0]
            ptpm = td[td["fuente"] == F_AGENTES].iloc[0]
            conclusion.append(f"El Portfolio Manager: exactitud {_pc(pm['exactitud'])} (equilibrada {_pc(pm['exactitud_equilibrada'])}), "
                              f"F1 macro {_f(pm['f1_macro'])}, kappa ponderada {_f(pm['kappa_ponderada'])}; su acierto de dirección "
                              + ("supera al azar" if np.isfinite(ptpm["p_pt"]) and ptpm["p_pt"] < 0.05 else "no se distingue del azar")
                              + f" (Pesaran-Timmermann, p {_pv(ptpm['p_pt'])}).")
    else:
        fuentes, L = [], L + ["Sin señales puntuadas (--senales).\n"]

    libro = leer_libro(Path(args.carteras)) if args.carteras and Path(args.carteras, "catalogo.csv").exists() else {}
    libro_largo = leer_libro(Path(args.carteras), largo=True) if libro else {}
    if libro:
        cat = leer_catalogo(Path(args.carteras))
        valores = sorted(set(un.VALORES))
        base = SimpleNamespace(carpeta=args.carpeta, csv=args.csv, moneda_base="EUR")
        try:
            precios = cargar_precios(valores, f"{inicio.year - 1}-01-01", (fin + pd.Timedelta(days=45)).strftime("%Y-%m-%d"), base)
        except Exception as exc:              # noqa: BLE001
            print(f"  aviso: sin precios en euros ({exc}); sin operaciones")
            precios = pd.DataFrame()
        tc = carteras(libro, precios, args, rf, inicio, fin, rng, args.bootstrap)
        tc.to_csv(carpeta / "carteras.csv", index=False)
        orden = [n for n in cat["nombre"] if n in set(tc["cartera"])] if "nombre" in cat else list(tc["cartera"])
        tc = tc.set_index("cartera").reindex(orden).reset_index()
        L += ["## 6. Carteras del libro (rentabilidad real, después de costes, en euros)\n",
              _tabla_md(pd.DataFrame({"Cartera": tc["cartera"], "Sesiones": tc["sesiones"], "Rentabilidad": tc["rentabilidad"].map(_pc),
                                      "Anualizada": tc["rentabilidad_anualizada"].map(_pc), "Volatilidad": tc["volatilidad_anual"].map(_pc),
                                      "Sharpe": tc["sharpe"].map(_f), "Sortino": tc["sortino"].map(_f), "Calmar": tc["calmar"].map(_f),
                                      "Caída máxima": tc["caida_maxima"].map(_pc), "Duración": tc["duracion_maxima"],
                                      "Días ganadores": tc["dias_ganadores"].map(_pc), "Rotación anual": tc["rotacion_anual"].map(_f)})),
              f"\nAnualizada solo con {rd.MIN_ANUALIZAR} sesiones o más; Calmar con {rd.MIN_CALMAR}. Duración: sesiones de la "
              "caída más larga.\n", "**Operaciones** (cada estancia de un valor en la cartera, con sus costes)\n"]
        if "operaciones" in tc:
            to = tc[tc["cartera"] != INDICE]
            L += [_tabla_md(pd.DataFrame({"Cartera": to["cartera"], "Operaciones": to["operaciones"].map(lambda x: "-" if pd.isna(x) else int(x)),
                                          "Ganadoras": to["ganadoras"].map(_pc), "Factor de beneficio": to["factor_beneficio"].map(_f),
                                          "Ganancia media / pérdida media": to["ganancia_perdida"].map(_f),
                                          "Sesiones por operación": to["sesiones_medias"].map(lambda x: _f(x, 1))})),
                  "\nUna operación abierta al final se valora al último cierre. Factor de beneficio: aportación de las ganadoras "
                  "entre la de las perdedoras (sin perdedoras no se calcula).\n"]
        if "te_indice" in tc:
            L += [f"**Frente al índice ({INDICE}, en euros) y frente a {REFERENCIA}**\n",
                  _tabla_md(pd.DataFrame({"Cartera": tc["cartera"], "TE índice": tc["te_indice"].map(_pc),
                                          "IR índice": tc["ir_indice"].map(_f),
                                          "Alfa de Jensen diaria (pb)": tc["alfa_jensen_diaria"].map(lambda x: _f(x * 1e4, 1)),
                                          "Alfa anual": tc["alfa_jensen_anual"].map(_pc),
                                          "t alfa": tc["t_alfa"].map(lambda x: _f(x, 2)), "Beta": tc["beta_indice"].map(_f),
                                          f"TE {REFERENCIA}": tc["tracking_error"].map(_pc), f"IR {REFERENCIA}": tc["information_ratio"].map(_f),
                                          "Δ Sharpe (Ledoit-Wolf)": tc.get("lw_diferencia_sharpe", pd.Series(np.nan, index=tc.index)).map(_f),
                                          "p LW": tc.get("lw_p", pd.Series(np.nan, index=tc.index)).map(_pv),
                                          "BH LW": tc.get("lw_bh", pd.Series(np.nan, index=tc.index)).map(_pv),
                                          "Sharpe deflactado": tc.get("dsr", pd.Series(np.nan, index=tc.index)).map(_f)})),
                  "\nAlfa de Jensen con errores de Newey-West; anual solo con 63 sesiones o más. Ledoit-Wolf: diferencia de Sharpe anualizada frente a "
                  f"{REFERENCIA} con bootstrap studentizado. Sharpe deflactado: probabilidad de que el Sharpe supere al máximo "
                  f"que darían {int(tc['pruebas_dsr'].max()) if 'pruebas_dsr' in tc and tc['pruebas_dsr'].notna().any() else 0} "
                  f"carteras sin habilidad (solo con {MIN_DSR} sesiones o más).\n"]
        sel = seleccion(sen, libro, libro_largo, fuentes, inicio, fin, rng, args.bootstrap, args.grupos_pbo) if len(sen) else \
            seleccion(pd.DataFrame(columns=["fecha", "fuente", "recompensa"]), libro, libro_largo, [], inicio, fin, rng,
                      args.bootstrap, args.grupos_pbo)
        L += ["## 7. Selección entre muchas fuentes y carteras\n"]
        filas_sel = []
        for clave, quien, ref in (("fuentes", "fuentes (recompensa diaria)", F_AGENTES), ("carteras", "carteras (rentabilidad diaria)", REFERENCIA)):
            n_s = sel.get(f"sesiones_{clave}", 0)
            if f"mcs_{clave}" not in sel:
                L.append(f"- MCS y SPA de las {quien}: evidencia insuficiente ({n_s} sesiones comunes; hacen falta {MIN_SESIONES}).")
                continue
            m = sel[f"mcs_{clave}"]
            m.to_csv(carpeta / f"mcs_{clave}.csv", index=False)
            dentro = m[m["dentro"]]["modelo"].tolist()
            L.append(f"- Model Confidence Set al 90 % de las {quien}, {n_s} sesiones: {', '.join(dentro)}.")
            s = sel.get(f"spa_{clave}")
            if s:
                L.append(f"- SPA frente a {ref}: p {_pv(s['p_spa'])} (cotas {_pv(s['p_spa_l'])} y {_pv(s['p_spa_u'])}); Reality "
                         f"Check, p {_pv(s['p_rc'])}; la mejor alternativa es {s['mejor']}.")
                filas_sel.append({"conjunto": clave, "referencia": ref, **{k: v for k, v in s.items()}})
        if filas_sel:
            pd.DataFrame(filas_sel).to_csv(carpeta / "spa.csv", index=False)
        pb = sel.get("pbo")
        if pb and np.isfinite(pb.get("pbo", np.nan)):
            L.append(f"- PBO del libro largo ({pb['estrategias']} carteras sin LLM, {pb['desde']} a {pb['hasta']}, "
                     f"{pb['combinaciones']} combinaciones de {args.grupos_pbo} bloques): {_pc(pb['pbo'])}; la elegida dentro "
                     f"de muestra pierde fuera en el {_pc(pb['p_perdida'])} de los casos; degradación {_f(pb['degradacion'], 2)}.")
            pd.Series(pb).to_json(carpeta / "pbo.json", force_ascii=False, indent=1)
        else:
            L.append("- PBO: sin libro largo suficiente.")
        L += ["\nMCS: las fuentes o carteras que no se pueden descartar como las mejores (Hansen, Lunde y Nason, 2011). SPA: "
              "H0, ninguna alternativa supera a la referencia (Hansen, 2005; White, 2000). PBO: probabilidad de que la regla "
              "elegida por su Sharpe pasado quede por debajo de la mediana fuera de muestra (Bailey et al., 2017); con el "
              "libro anterior al periodo, porque elegir regla es una decisión ex ante.\n"]
        fila_ag = tc[tc["cartera"].str.startswith("Agentes")]
        if len(fila_ag):
            a = fila_ag.iloc[0]
            lw = a.get("lw_p", np.nan)
            conclusion.append(f"Cartera de los agentes: {_pc(a['rentabilidad'])} netos, Sharpe {_f(a['sharpe'])}, caída máxima "
                              f"{_pc(a['caida_maxima'])}; diferencia de Sharpe frente a {REFERENCIA} (Ledoit-Wolf): "
                              + (f"p {_pv(lw)}." if np.isfinite(lw) else f"evidencia insuficiente ({int(a['sesiones'])} sesiones; "
                                 "hacen falta 20)."))
        if pb and np.isfinite(pb.get("pbo", np.nan)):
            conclusion.append(f"Elegir la mejor regla sin LLM por su historia tiene un {_pc(pb['pbo'])} de probabilidad de "
                              "sobreajuste.")
    L += ["\n## 8. Conclusión\n"] + (conclusion or ["Sin datos."]) + [
        "\nCon un mes de sesiones, las diferencias pequeñas no son concluyentes: un p alto no prueba que no haya efecto."]
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    if date.today() <= pd.Timestamp(args.sombra_hasta).date() and not args.mostrar:
        print(f"Informe en sombra en {carpeta / 'informe.md'} (no se muestra hasta después del "
              f"{pd.Timestamp(args.sombra_hasta).date()}: el humano no debe ver cómo van las fuentes, H4).")
    else:
        print("\n".join(conclusion))
        print(f"Informe en {carpeta / 'informe.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Rendimiento de todas las fuentes y carteras con una sola forma de medir")
    ap.add_argument("--senales", default="referencias_finsaber/vivo/senales_puntuadas.csv")
    ap.add_argument("--carteras", default="libro_carteras/resultados")
    ap.add_argument("--fichas", help="registro_tesis/fichas.csv (precio objetivo y convicción del PM)")
    ap.add_argument("--csv", help="carpeta de precios en vez de yfinance")
    ap.add_argument("--carpeta", default="rendimiento_fuentes")
    ap.add_argument("--inicio", default=un.INICIO)
    ap.add_argument("--fin", default=un.FIN)
    ap.add_argument("--rf", type=float, help="tipo libre de riesgo anual (por defecto, el €STR medio de --estr)")
    ap.add_argument("--estr", help="estr.csv (fecha,tipo en %) con el €STR del BCE")
    ap.add_argument("--bootstrap", type=int, default=4999)
    ap.add_argument("--grupos-pbo", type=int, default=16)
    ap.add_argument("--coste-orden", type=float, default=1.0)
    ap.add_argument("--cambio", type=float, default=0.0025)
    ap.add_argument("--deslizamiento", type=float, default=0.0005)
    ap.add_argument("--capital", type=float, default=10000.0)
    ap.add_argument("--semilla", type=int, default=20270101)
    ap.add_argument("--sombra-hasta", default=un.FIN, help="hasta esta fecha el informe se escribe pero no se muestra")
    ap.add_argument("--mostrar", action="store_true")
    informe(ap.parse_args())


if __name__ == "__main__":
    main()
