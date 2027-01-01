"""Resultados: el libro de carteras (riqueza, rendimiento y exposición de cada cartera), el €STR y el rendimiento de
cada fuente. En sombra con los datos reales hasta el 01/02/2027. No calcula nada: lo calculan los scripts de la VM."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def catalogo(raiz: Path):
    """catalogo.csv del libro de carteras (una fila por cartera)."""
    return L.csv_de(L.base(raiz, "libro_carteras") / "catalogo.csv")


def diario_cartera(raiz: Path, nombre: str):
    """diario_<cartera>.csv del libro: riqueza, rendimiento y exposición de cada sesión."""
    return L.csv_de(L.base(raiz, "libro_carteras") / f"diario_{nombre}.csv")


def estr(raiz: Path):
    return L.leer_csv(raiz, "estr")


def fuentes(raiz: Path) -> dict[str, Path]:
    """Las tablas de rendimiento_fuentes (nombre → ruta)."""
    return {p.stem: p for p in L.archivos(raiz, "rendimiento_fuentes", "**/*.csv")}


def informe_fuentes(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "rendimiento_fuentes") / "informe.md")


# ── Fase 6: pestaña Rendimiento ─────────────────────────────────────────────────────────────────────────────────
# Las carteras que se ven al abrir la pestaña (sección 6.6); con el interruptor «mínima varianza», las de cada fuente
# pasan a su versión de mínima varianza (Agentes (1/N) → Híbrida). Las referencias no tienen versión.
POR_DEFECTO = ("Agentes", "Humano", "Investing", "Referencia")

# Métricas de lod2/rendimiento_fuentes/carteras.csv en el orden del plan: (columna, etiqueta, formato)
METRICAS = (
    ("rentabilidad", "Rentabilidad acumulada", "pct"),
    ("rentabilidad_anualizada", "Rentabilidad anualizada", "pct"),
    ("volatilidad_anual", "Volatilidad anual", "pct"),
    ("sharpe", "Sharpe", "num"),
    ("sortino", "Sortino", "num"),
    ("omega", "Omega", "num"),
    ("caida_maxima", "Caída máxima", "pct"),
    ("duracion_maxima", "Duración de la caída máxima (sesiones)", "ent"),
    ("dias_ganadores", "Días ganadores", "pct"),
    ("tracking_error", "Tracking error frente a 1/N comprar y mantener", "pct"),
    ("information_ratio", "Information ratio frente a 1/N comprar y mantener", "num"),
    ("alfa_jensen_anual", "Alfa de Jensen anual frente al índice", "pct"),
    ("beta_indice", "Beta frente al índice", "num"),
    ("rotacion_anual", "Rotación anual", "num"),
    ("calmar", "Calmar", "num"),
)
MIN_ANUALIZADA = 63          # el plan: la rentabilidad anualizada, solo con 63 sesiones o más
MIN_CALMAR = 756             # y Calmar, solo con 756


def _libro(raiz: Path) -> Path:
    return L.base(raiz, "libro_carteras")


def carteras(raiz: Path) -> list[dict]:
    """Las carteras del catálogo, en su orden: nombre, fuente, regla y si sale por defecto (1/N o mínima varianza)."""
    from tfg.comun.libro import leer_catalogo

    carpeta = _libro(raiz)
    if not (carpeta / "catalogo.csv").is_file():
        return []
    cat = leer_catalogo(carpeta)
    return [{"nombre": f.nombre, "archivo": f.archivo, "fuente": f.fuente, "regla": f.regla,
             "defecto": f.fuente in POR_DEFECTO} for f in cat.itertuples()]


def elegir(catalogo: list[dict], pedidas: list[str] | None, variante: str) -> list[str]:
    """Las carteras que se dibujan: las pedidas que existen o, si no hay, las de por defecto en la variante (1/N o
    mín. var.); las referencias (comprar y mantener e índice) van siempre que estén pedidas o por defecto."""
    nombres = [c["nombre"] for c in catalogo]
    if pedidas:
        return [n for n in nombres if n in pedidas]
    regla = "mín. var." if variante == "min_var" else "1/N"
    return [c["nombre"] for c in catalogo if c["defecto"] and (c["fuente"] == "Referencia" or c["regla"] == regla)]


def _periodo(serie):
    """El periodo del estudio (tfg.comun.universo INICIO y FIN), el mismo corte que rendimiento_fuentes.carteras."""
    import pandas as pd
    from tfg.comun.universo import FIN, INICIO

    i = serie.index
    return serie[(i >= pd.Timestamp(INICIO)) & (i <= pd.Timestamp(FIN))]


def curvas(raiz: Path, nombres: list[str]) -> dict:
    """Rentabilidad acumulada y caída desde máximos de cada cartera en el periodo del estudio, por fecha en que se
    realiza cada sesión.

    Las rentabilidades son las del libro (tfg.comun.libro.retorno_realizado: en EUR y netas de costes), con el corte de
    rendimiento_fuentes.carteras, así que la última rentabilidad acumulada es la de carteras.csv. La caída es la
    de tfg.comun.rendimiento.caidas sesión a sesión (el capital inicial es el primer máximo): la caída máxima de cada
    curva es exactamente la de caidas() (misma fórmula; caidas() solo devuelve los escalares)."""
    import numpy as np
    import pandas as pd
    from tfg.comun.libro import leer_libro, retorno_realizado

    libro = leer_libro(_libro(raiz))
    series = {}
    for n in nombres:
        if n in libro:
            r = _periodo(retorno_realizado(libro[n]))
            if len(r):
                series[n] = r
    if not series:
        return {"fechas": [], "acumulada": {}, "caidas": {}}
    fechas = sorted(set().union(*[set(s.index) for s in series.values()]))
    acumulada, caidas = {}, {}
    for n, r in series.items():
        valor = np.concatenate([[1.0], np.cumprod(1 + np.asarray(r, float))])
        dd = valor / np.maximum.accumulate(valor) - 1
        a = pd.Series(valor[1:] - 1, index=r.index).reindex(fechas)
        c = pd.Series(dd[1:], index=r.index).reindex(fechas)
        acumulada[n] = [None if pd.isna(x) else float(x) for x in a]
        caidas[n] = [None if pd.isna(x) else float(x) for x in c]
    return {"fechas": [pd.Timestamp(f).strftime("%Y-%m-%d") for f in fechas], "acumulada": acumulada,
            "caidas": caidas, "retornos": series}


def metricas(raiz: Path, nombres: list[str]) -> dict:
    """La tabla de métricas de rendimiento_fuentes (carteras.csv) para esas carteras, en el orden del plan, y los
    costes de cada una: la suma de la columna coste de su diario, como «Costes» en el resumen de libro_carteras.py
    (fracción del capital)."""
    import pandas as pd

    tabla = L.csv_de(L.base(raiz, "rendimiento_fuentes") / "carteras.csv")
    if tabla is None:
        return {"columnas": [], "filas": [], "sesiones": None}
    tabla = tabla.set_index("cartera")
    cat = {c["nombre"]: c["archivo"] for c in carteras(raiz)}
    presentes = [n for n in nombres if n in tabla.index]
    filas = []
    sesiones = int(tabla["sesiones"].max()) if "sesiones" in tabla else None
    for col, etiqueta, formato in METRICAS:
        if col not in tabla.columns:
            continue
        nota = ""
        if col == "rentabilidad_anualizada" and (sesiones or 0) < MIN_ANUALIZADA:
            nota = f"solo con {MIN_ANUALIZADA} sesiones o más"
        if col == "calmar" and (sesiones or 0) < MIN_CALMAR:
            nota = "no aplica (solo con 756 sesiones)"
        celdas = [None if nota else (None if pd.isna(tabla.at[n, col]) else float(tabla.at[n, col])) for n in presentes]
        filas.append({"etiqueta": etiqueta, "formato": formato, "valores": celdas, "nota": nota})
    costes = []
    for n in presentes:
        d = diario_cartera(raiz, cat[n]) if n in cat else None
        if d is not None and "coste" in d:
            d = _periodo(d.assign(fecha=pd.to_datetime(d["fecha"])).set_index("fecha"))
        costes.append(float(d["coste"].sum()) if d is not None and "coste" in d else None)
    filas.append({"etiqueta": "Costes (sobre el capital)", "formato": "pct", "valores": costes, "nota": ""})
    return {"columnas": presentes, "filas": filas, "sesiones": sesiones}


# El color fijo de cada fuente en todas las pestañas (índice de tema.SERIES): la cartera de mínima varianza lleva el
# de su fuente con línea discontinua. Las demás fuentes, en gris («Otras»).
COLOR_FUENTE = {"Agentes": 0, "Humano": 1, "Investing": 2, "Consenso Yahoo": 3}
COLOR_REFERENCIA = {"1/N comprar y mantener": 4, "Índice": 5}


def colores(catalogo: list[dict]) -> dict[str, int]:
    out = {}
    for c in catalogo:
        out[c["nombre"]] = COLOR_REFERENCIA.get(c["nombre"], COLOR_FUENTE.get(c["fuente"], 99))
    return out


def discontinuas(catalogo: list[dict]) -> set[str]:
    return {c["nombre"] for c in catalogo if c["regla"] == "mín. var."}
