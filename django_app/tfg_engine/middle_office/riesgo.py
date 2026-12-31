"""Middle Office: el motor de riesgo de cada mañana (VaR, ES y exposición de cada cartera; en sombra con los reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def del_dia(raiz: Path, fecha: str | None = None) -> dict | None:
    """El JSON del motor de riesgo de una mañana (la última si no se dice)."""
    if fecha:
        return L.json_de(L.base(raiz, "motor_riesgo") / "sombra" / f"{fecha}.json")
    return L.json_de(L.ultimo(raiz, "motor_riesgo", "sombra/20*.json"))


def registro(raiz: Path):
    return L.csv_de(L.base(raiz, "motor_riesgo") / "sombra" / "registro.csv")


# ── Fase 6: pestaña Riesgo de mercado ───────────────────────────────────────────────────────────────────────────
METODOS = ("histórico", "normal", "Cornish-Fisher", "EWMA", "t de Student", "GARCH-t", "HS filtrada", "Monte Carlo")
MEDIDAS = ("VaR 95", "VaR 97,5", "VaR 99", "ES 97,5")
# columnas de riesgo_<cartera>.csv de backtesting_var.py: sufijo de cada método
SUFIJO_BACKTESTING = {"histórico": "", "EWMA": "_ewma", "t de Student": "_t", "GARCH-t": "_garch", "HS filtrada": "_fhs"}


def fechas(raiz: Path) -> list[str]:
    """Las mañanas con JSON del motor de riesgo, de la más reciente a la más antigua."""
    return sorted((p.stem for p in L.archivos(raiz, "motor_riesgo", "sombra/20*.json")), reverse=True)


def informe_del_dia(raiz: Path, fecha: str) -> str | None:
    return L.texto_de(L.base(raiz, "motor_riesgo") / "sombra" / f"{fecha}.md")


def cola(cartera: dict) -> dict[str, list[float | None]]:
    """El VaR y el ES de una cartera por los ocho métodos del motor (una lista por medida, en el orden de METODOS)."""
    c = cartera.get("cola") or {}
    return {m: [c.get(f"{m} {metodo}") for metodo in METODOS] for m in MEDIDAS}


def pyg_frente_var(raiz: Path, cartera: str, metodo: str = "histórico", nivel: str = "99",
                   pyg: str = "hipotético") -> dict | None:
    """El P&L de cada sesión frente al VaR previsto (riesgo_<cartera>.csv de backtesting_var.py) y sus excepciones,
    como en su propio gráfico (_grafico_var): sesiones con algo invertido y P&L hipotético (o real) por debajo de −VaR
    en la misma fila."""
    from tfg.comun.libro import archivo
    from tfg.lod2_middle_office.backtesting_var import PYG

    t = L.csv_de(L.base(raiz, "backtesting_var") / f"riesgo_{archivo(cartera)}.csv")
    columna = f"var{nivel.replace(',', '')}{SUFIJO_BACKTESTING.get(metodo, '')}"
    retorno = PYG.get(pyg, "retorno_hipotetico")
    if t is None or columna not in t.columns or retorno not in t.columns:
        return None
    t = t.dropna(subset=[retorno, columna])
    if "invertido" in t.columns:
        t = t[t["invertido"] > 0]                    # como su gráfico: solo las sesiones con algo invertido
    r, v = t[retorno].astype(float), t[columna].astype(float)
    return {"fechas": [str(f)[:10] for f in t["fecha_resultado"]], "pyg": list(r), "var": list(v),
            "excepciones": list(r < -v), "columna": columna, "n": len(t), "n_excepciones": int((r < -v).sum())}
