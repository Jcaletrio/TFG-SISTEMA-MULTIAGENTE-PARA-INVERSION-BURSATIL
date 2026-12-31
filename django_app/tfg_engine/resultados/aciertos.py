"""Resultados: las señales puntuadas de cada fuente (para las matrices de confusión). En sombra con los reales."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def senales_puntuadas(raiz: Path):
    return L.csv_de(L.base(raiz, "senales_puntuadas") / "vivo" / "senales_puntuadas.csv")


def informe(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "senales_puntuadas") / "vivo" / "informe.md")


# ── Fase 6: pestaña Aciertos y matrices ─────────────────────────────────────────────────────────────────────────
CLASES = ("SS", "S", "H", "B", "SB")                       # tfg.comun.etiquetado.CLASES (de Strong Sell a Strong Buy)
TRES = ("baja", "neutral", "sube")
PM = "Agentes (Portfolio Manager)"


def fuentes(sen) -> list[str]:
    """Las fuentes puntuadas, en el orden de rendimiento_fuentes (PM, humano, Investing, consenso y modelos)."""
    from tfg.lod2_validacion.hipotesis.rendimiento_fuentes import _orden

    return _orden(list(dict.fromkeys(sen["fuente"]))) if sen is not None and len(sen) else []


def _de(sen, fuente: str, valor: str | None):
    x = sen[sen["fuente"] == fuente]
    return x[x["valor"] == valor] if valor else x


def clasificacion(sen, fuente: str, valor: str | None = None) -> dict | None:
    """Exactitud, matriz 5×5, precisión, recall y F1 por clase de una fuente (todos los valores o uno), con
    rendimiento_fuentes.clasificacion_fuentes, la misma función que escribe clasificacion.csv; y la de dirección
    3×3 con tfg.comun.rendimiento.clasificacion y la correspondencia de cinco a tres clases del mismo script."""
    import pandas as pd
    from tfg.comun import rendimiento as rd
    from tfg.lod2_validacion.hipotesis.rendimiento_fuentes import F_INVESTING, PRED_TRES, clasificacion_fuentes

    x = _de(sen, fuente, valor)
    x = x[x["etiqueta"].isin(CLASES)]
    if x.empty:
        return None
    # clasificacion_fuentes busca la kappa frente a Investing en el mismo conjunto: se le da también Investing
    inv = _de(sen, F_INVESTING, valor)
    tabla, cls = clasificacion_fuentes(x if fuente == F_INVESTING else pd.concat([x, inv]), [fuente])
    fila = tabla.iloc[0].to_dict()
    matriz = cls[fuente]["matriz_confusion"]
    tres = rd.clasificacion([PRED_TRES.get(p) for p in x["clase"]], [PRED_TRES.get(e) for e in x["etiqueta"]],
                            list(TRES))
    return {"fila": fila, "matriz": matriz, "tres": tres}


def perdida(sen, fuentes_: list[str], valor: str | None = None) -> dict:
    """La curva de pérdida de cada fuente, como en rendimiento_fuentes.grafico_perdida: la recompensa de Trading-R1
    cambiada de signo, media de cada fecha de decisión y media acumulada."""
    import pandas as pd

    fechas, series = set(), {}
    for f in fuentes_:
        x = _de(sen, f, valor)
        x = x[x["etiqueta"].isin(CLASES)]
        if x.empty:
            continue
        d = -x.groupby("fecha")["recompensa"].mean().sort_index()
        series[f] = d.expanding().mean()
        fechas |= set(d.index)
    fechas = sorted(fechas)
    return {"fechas": [str(f)[:10] for f in fechas],
            "series": {f: [None if pd.isna(v) else float(v) for v in s.reindex(fechas)] for f, s in series.items()}}


def acuerdo(sen, a: str, b: str, valor: str | None = None) -> dict | None:
    """Matriz de acuerdo entre dos fuentes el mismo valor y día (la de H3 es PM × Investing), con su kappa ponderada
    (tfg.comun.rendimiento.clasificacion)."""
    from tfg.comun import rendimiento as rd

    x = _de(sen, a, valor)[["valor", "fecha", "clase"]]
    y = _de(sen, b, valor)[["valor", "fecha", "clase"]]
    m = x.merge(y, on=["valor", "fecha"], suffixes=("_a", "_b"))
    m = m[m["clase_a"].isin(CLASES) & m["clase_b"].isin(CLASES)]
    if m.empty:
        return None
    c = rd.clasificacion(list(m["clase_a"]), list(m["clase_b"]), list(CLASES))
    return {"matriz": c["matriz"], "n": len(m), "kappa_ponderada": c["kappa_ponderada"], "coinciden": c["exactitud"]}


# El color fijo de cada fuente (índice de tema.SERIES), el mismo que en Rendimiento
COLOR = {PM: 0, "Humano": 1, "Investing": 2, "Consenso Yahoo": 3, "SMA 10/20 (5 niveles)": 4,
         "ARIMA(5,1,0) (5 niveles)": 5, "Regresión logística": 6, "Boosting de árboles": 7}


# ── Fase 6: el precio de un valor con los ratings del PM y su etiqueta (pestaña Recomendaciones, en febrero) ────────
def precio_y_etiquetas(raiz: Path, valor: str) -> dict | None:
    """El cierre de cada sesión del valor (de la última copia de precios del libro) y, en cada noche, el rating del PM
    con la etiqueta que se conoció después y si acertó (senales_puntuadas.csv: no se recalcula nada). Las etiquetas
    están en sombra con los datos reales hasta el 01/02/2027."""
    sen = senales_puntuadas(raiz)
    dias = L.valores_de(raiz, "precios", "fecha")
    if sen is None or not dias:
        return None
    precios = L.csv_de(L.base(raiz, "precios") / dias[-1] / f"{valor}.csv")
    pm = _de(sen, PM, valor).sort_values("fecha")
    if precios is None or not len(pm):
        return None
    precios = precios.dropna(subset=["Close"])
    precios = precios[precios["Date"] >= pm["fecha"].min()[:10]]
    decisiones = [{"fecha": str(f["fecha"])[:10], "clase": f["clase"], "etiqueta": f["etiqueta"],
                   "conocida_en": str(f.get("conocida_en") or "")[:10],
                   "acierto": None if f["acierto"] != f["acierto"] else bool(f["acierto"])}
                  for f in pm.to_dict("records")]
    return {"fechas": [str(d)[:10] for d in precios["Date"]], "cierres": [float(x) for x in precios["Close"]],
            "decisiones": decisiones, "copia": dias[-1]}
