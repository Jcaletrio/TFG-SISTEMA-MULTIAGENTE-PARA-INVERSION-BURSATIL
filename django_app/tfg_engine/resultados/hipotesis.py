"""Resultados: los contrastes de las hipótesis y la potencia (en sombra con los datos reales hasta el 01/02/2027)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def contrastes(raiz: Path) -> dict[str, Path]:
    return {p.stem: p for p in L.archivos(raiz, "contrastes", "**/*.csv")}


def informe_contrastes(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "contrastes") / "informe.md")


def potencia(raiz: Path) -> dict | None:
    return L.json_de(L.base(raiz, "potencia") / "nula_calibrada.json")


def efecto_minimo(raiz: Path):
    return L.csv_de(L.base(raiz, "potencia") / "mde.csv")


# ── Fase 6: pestaña Hipótesis ───────────────────────────────────────────────────────────────────────────────────
def _numero(x) -> float | None:
    try:
        v = float(str(x).replace("+", ""))
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _ic(texto) -> tuple[float | None, float | None]:
    """«[-0.2030, +0.1262]» (como lo escribe contrastes_principales.py) → (−0,2030, 0,1262)."""
    import re

    m = re.match(r"\s*\[\s*([+\-]?[\d.eE+-]+)\s*,\s*([+\-]?[\d.eE+-]+)\s*\]", str(texto))
    return (_numero(m.group(1)), _numero(m.group(2))) if m else (None, None)


def frase(decision: str, efecto: float | None, p_holm: float | None) -> str:
    """Lo que significa la decisión en español llano: frases fijas que solo dependen de los números."""
    e = "—" if efecto is None else f"{efecto:+.4f}".replace(".", ",")
    p = "—" if p_holm is None else f"{p_holm:.3f}".replace(".", ",")
    if decision.startswith("Se rechaza"):
        return (f"La diferencia ({e}) es significativa aun corrigiendo por hacer varios contrastes (p de Holm {p}): "
                "es difícil que se deba al azar.")
    if decision.startswith("No concluyente"):
        return (f"Con estos datos no se puede distinguir la diferencia ({e}) del azar (p de Holm {p}): ni se confirma "
                "ni se descarta.")
    if decision.startswith("Descriptiva"):
        return f"Solo descriptiva: {decision[len('Descriptiva'):].strip(' ()')}; no se contrasta."
    return "Sin decisión: faltan datos para el contraste."


def _mde(raiz: Path) -> dict[str, list[tuple[int, float]]]:
    """Efecto mínimo detectable del §6 por contraste (H4 tiene uno por número de decisiones)."""
    t = efecto_minimo(raiz)
    out: dict[str, list[tuple[int, float]]] = {}
    if t is None:
        return out
    for f in t.itertuples():
        nombre = str(f.contraste)
        base, _, n = nombre.partition(" (")
        out.setdefault(base, []).append((int(n.rstrip(")")) if n else int(f.n), float(f.efecto_minimo)))
    return out


def familia(raiz: Path, nombre: str) -> list[dict]:
    """familia_principal.csv o familia_secundaria.csv de contrastes_principales.py, fila a fila."""
    t = L.csv_de(L.base(raiz, "contrastes") / f"familia_{nombre}.csv", index_col=0)
    if t is None:
        return []
    mde = _mde(raiz)
    filas = []
    for h, f in t.iterrows():
        d = f.to_dict()
        lo, hi = _ic(d.get("IC 95 %"))
        efecto, p_holm = _numero(d.get("Efecto")), _numero(d.get("p Holm"))
        n = _numero(d.get("n"))
        opciones = mde.get(str(h), [])
        m = min(opciones, key=lambda x: abs(x[0] - (n or 0)))[1] if opciones else None
        decision = str(d.get("Decisión", "-"))
        filas.append({"hipotesis": str(h), "familia": nombre, "comparacion": d.get("Comparación", ""),
                      "n": None if n is None else int(n), "sesiones": _numero(d.get("Sesiones")), "efecto": efecto,
                      "ic_lo": lo, "ic_hi": hi, "ic_texto": d.get("IC 95 %", "-"),
                      "ic_bootstrap": d.get("IC bootstrap (robustez)", ""), "p_nominal": _numero(d.get("p nominal")),
                      "p": _numero(d.get("p")), "p_holm": p_holm, "mde": m, "decision": decision,
                      "frase": frase(decision, efecto, p_holm)})
    return filas


def principales(raiz: Path) -> list[dict]:
    """Las dos familias del plan: la principal (H1a, H1b, H2, H3, H4) y la secundaria (H1c, H6)."""
    return familia(raiz, "principal") + familia(raiz, "secundaria")


def unidad(comparacion: str) -> str:
    """En qué se mide cada contraste, para no mezclar escalas en el gráfico de efectos."""
    c = comparacion.lower()
    if "recompensa" in c:
        return "Recompensa de Trading-R1"
    if "rentabilidad" in c:
        return "Rentabilidad diaria (EUR)"
    if "volatilidad" in c:
        return "Volatilidad anual"
    if "kappa" in c:
        return "Kappa ponderada"
    return "Otra medida"


def complementos(raiz: Path):
    return L.csv_de(L.base(raiz, "contrastes") / "complementos.csv")


def sensibilidad_sin_fallidas(raiz: Path):
    """Los contrastes repetidos sin las decisiones fallidas (m-6), con la hipótesis como primera columna."""
    t = L.csv_de(L.base(raiz, "contrastes") / "sensibilidad_sin_fallidas.csv", index_col=0)
    return None if t is None else t.rename_axis("Hipótesis").reset_index()


def informe_potencia(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "potencia") / "informe.md")
