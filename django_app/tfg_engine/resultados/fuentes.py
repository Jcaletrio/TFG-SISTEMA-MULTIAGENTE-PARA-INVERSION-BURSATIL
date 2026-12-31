"""Resultados: el humano en el bucle, el concurso de fuentes y la réplica de Investing (en sombra con los reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L

CLAVES = ("humano_en_el_bucle", "concurso_fuentes", "replica_investing")


def informe(raiz: Path, clave: str) -> str | None:
    if clave not in CLAVES:
        raise KeyError(clave)
    return L.texto_de(L.base(raiz, clave) / "informe.md")


def tablas(raiz: Path, clave: str) -> dict[str, Path]:
    if clave not in CLAVES:
        raise KeyError(clave)
    return {p.stem: p for p in L.archivos(raiz, clave, "**/*.csv")}


# ── Fase 6: pestaña Contraste de fuentes ────────────────────────────────────────────────────────────────────────
HUMANO = ("tasas_total", "tasas_clase_pm", "tasas_conviccion", "tasas_valor", "aceptadas_rechazadas", "valor_anadido",
          "automatizacion")


def humano(raiz: Path) -> dict:
    """Las tablas de humano_en_el_bucle.py (H4 en detalle): seguimiento de las propuestas del PM por grupo, qué pasó
    con las aceptadas, modificadas y rechazadas, el valor añadido y el sesgo de automatización."""
    b = L.base(raiz, "humano_en_el_bucle")
    return {n: L.csv_de(b / f"{n}.csv") for n in HUMANO}


def pesos_concurso(raiz: Path, principales: int = 3) -> dict | None:
    """El peso de cada fuente en el concurso (H7), día a día, como lo escribe concurso_fuentes.py: las `principales`
    de mayor peso final (a igual peso, la de mayor utilidad) y el resto sumado, para no pasar de cuatro curvas."""
    t = L.csv_de(L.base(raiz, "concurso_fuentes") / "concurso" / "pesos_diarios.csv")
    if t is None or t.empty:
        return None
    p = t.pivot_table(index="fecha", columns="fuente", values="peso", aggfunc="last").sort_index()
    ultimo = t[t["fecha"] == t["fecha"].max()].sort_values(["peso", "utilidad"], ascending=False)
    arriba = list(ultimo["fuente"][:principales])            # mayor peso final; a igual peso, mayor utilidad
    resto = [c for c in p.columns if c not in arriba]
    series = {c: [float(v) for v in p[c].fillna(0)] for c in arriba}
    if resto:
        series[f"Resto ({len(resto)} fuentes)"] = [float(v) for v in p[resto].fillna(0).sum(axis=1)]
    lam = t.groupby("fecha")["lambda"].last().reindex(p.index)
    activo = next((f for f, v in lam.items() if v and v > 0), None)
    return {"fechas": [str(f)[:10] for f in p.index], "series": series, "primer_dia_activo": activo,
            "lambda_final": float(lam.iloc[-1]) if len(lam) else None, "n_fuentes": len(p.columns)}


def informe_concurso(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "concurso_fuentes") / "concurso" / "informe.md")


def informe_finsaber(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "senales_puntuadas") / "vivo" / "informe.md")


def informe_consenso(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "consenso_yahoo") / "evaluacion" / "informe.md")


def informe_replica(raiz: Path, parte: str) -> str | None:
    if parte not in ("validacion", "evaluacion"):
        raise KeyError(parte)
    return L.texto_de(L.base(raiz, "replica_investing") / parte / "informe.md")


def clasificacion_fuentes(raiz: Path):
    """lod2/rendimiento_fuentes/clasificacion.csv: una fila por fuente, todos los valores (rendimiento_fuentes.py)."""
    return L.csv_de(L.base(raiz, "rendimiento_fuentes") / "clasificacion.csv")


NIVELES = ("Strong Sell", "Sell", "Neutral", "Buy", "Strong Buy")


def replica_frente_investing(raiz: Path, alineacion: str = "dia_anterior") -> dict | None:
    """La matriz Investing × réplica del resumen técnico diario (validacion/comparacion.csv de replica_investing.py),
    con la coincidencia y la kappa ponderada de tfg.comun.rendimiento.clasificacion."""
    from tfg.comun import rendimiento as rd

    t = L.csv_de(L.base(raiz, "replica_investing") / "validacion" / "comparacion.csv")
    columna = f"replica_{alineacion}"
    if t is None or columna not in t.columns:
        return None
    t = t[(t["horizonte"] == "diario") & t["investing"].isin(NIVELES) & t[columna].isin(NIVELES)]
    if t.empty:
        return None
    c = rd.clasificacion(list(t[columna]), list(t["investing"]), list(NIVELES))
    return {"matriz": c["matriz"].T, "n": len(t), "coinciden": c["exactitud"], "kappa_ponderada": c["kappa_ponderada"]}
