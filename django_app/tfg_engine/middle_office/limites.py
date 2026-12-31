"""Middle Office: los límites de riesgo y los cortacircuitos de la cartera de los agentes (en sombra con los reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def archivos(raiz: Path) -> dict[str, Path]:
    """Lo que deja fo/limites (nombre relativo → ruta)."""
    carpeta = L.base(raiz, "limites")
    return {p.relative_to(carpeta).as_posix(): p for p in L.archivos(raiz, "limites", "**/*")}


def informe(raiz: Path, nombre: str = "informe.md") -> str | None:
    return L.texto_de(L.ultimo(raiz, "limites", f"**/{nombre}"))


# ── Fase 6: pestaña Límites y alertas ───────────────────────────────────────────────────────────────────────────
# Los límites de primera línea del plan, los mismos que los valores por defecto de tfg/lod1_front_office/limites.py
# (riesgo objetivo y límite por operación, calor total de cartera, y el stop entre 1 y 4 ATR(14)).
RIESGO_OBJETIVO, LIMITE_RIESGO, LIMITE_CALOR, ATR_MINIMO, ATR_MAXIMO = 0.01, 0.02, 0.06, 1.0, 4.0
DIRECCIONALES = ("SB", "B", "S", "SS")


def cortacircuitos(raiz: Path) -> dict | None:
    """Los cortacircuitos en sombra de la cartera de los agentes: la rentabilidad acumulada de la cartera tal cual y de
    sus dos variantes (de rentabilidades_con_y_sin.csv, compuesta como en el gráfico del propio script) y los disparos
    (fecha, regla, observado y hasta cuándo)."""
    import pandas as pd

    carpeta = L.base(raiz, "limites") / "cortacircuitos"
    r = L.csv_de(carpeta / "rentabilidades_con_y_sin.csv")
    if r is None or "fecha_resultado" not in r.columns:
        return None
    columnas = [c for c in r.columns if c != "fecha_resultado"]
    acumulada = {c: [float(x) for x in (1 + r[c].fillna(0.0).astype(float)).cumprod() - 1] for c in columnas}
    d = L.csv_de(carpeta / "disparos.csv")
    return {"fechas": [str(f)[:10] for f in r["fecha_resultado"]], "acumulada": acumulada,
            "disparos": d if d is not None else pd.DataFrame(columns=["fecha", "regla", "observado", "hasta"]),
            "sesiones": len(r), "informe": L.texto_de(carpeta / "informe.md")}


def operaciones(raiz: Path):
    """riesgo_por_operacion.csv: una fila por propuesta del Trader (tamaño, entrada, stop, distancia, ATR y riesgo)."""
    return L.csv_de(L.base(raiz, "limites") / "riesgo" / "riesgo_por_operacion.csv")


def alertas_operacion(df):
    """Las propuestas de compra o venta con alguna alerta, con las mismas condiciones que cuenta el informe de
    limites.py (sin stop, stop al otro lado, a menos de 1 o a más de 4 ATR, riesgo por encima del límite, sin
    tamaño). Devuelve las filas con la columna «alerta» (los motivos, separados por «; »)."""
    import pandas as pd

    if df is None or len(df) == 0:
        return None
    d = df[df["pm"].isin(DIRECCIONALES)].copy()
    reglas = (("sin stop", d["stop"].isna()),
              ("stop al otro lado del precio", d["stop_lado_correcto"].astype("object") == False),  # noqa: E712
              ("stop a menos de 1 ATR", d["stop_en_atr"] < ATR_MINIMO),
              ("stop a más de 4 ATR", d["stop_en_atr"] > ATR_MAXIMO),
              (f"riesgo por encima del {LIMITE_RIESGO:.0%}", d["riesgo"] > LIMITE_RIESGO),
              ("sin tamaño legible", d["tamano"].isna()))
    motivos = pd.Series([[] for _ in range(len(d))], index=d.index)
    for texto, cumple in reglas:
        for i in d.index[cumple.fillna(False).astype(bool)]:
            motivos[i].append(texto)
    d["alerta"] = motivos.map("; ".join)
    return d[d["alerta"] != ""].sort_values(["fecha", "valor"])


def calor(raiz: Path):
    """calor_de_cartera.csv: el riesgo total si se siguieran todas las compras abiertas, cada día."""
    return L.csv_de(L.base(raiz, "limites") / "riesgo" / "calor_de_cartera.csv")


def informe_riesgo(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "limites") / "riesgo" / "informe.md")
