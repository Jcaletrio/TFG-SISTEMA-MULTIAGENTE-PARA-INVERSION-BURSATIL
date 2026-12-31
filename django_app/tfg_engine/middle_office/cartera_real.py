"""Middle Office: el riesgo de la cartera real de Javier y su alerta (en sombra con los datos reales)."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L


def alerta(raiz: Path) -> dict | None:
    return L.json_de(L.base(raiz, "riesgo_cartera_real") / "alerta.json")


def registro(raiz: Path):
    return L.csv_de(L.base(raiz, "riesgo_cartera_real") / "registro.csv")


# ── Fase 6: la parte de febrero de Cartera real ─────────────────────────────────────────────────────────────────
def pyg_frente_var(raiz: Path, nivel: str = "99", metodo: str = "", pyg: str = "retorno") -> dict | None:
    """El P&L de cada sesión de tu cartera real frente al VaR que se previó la noche anterior (registro.csv de
    alerta_cartera_real.py): excepción cuando el P&L queda por debajo de −VaR, la misma condición que su alerta. `pyg`:
    «retorno» (real, sin ingresos ni retiradas) o «retorno_hipotetico» (pesos de la víspera)."""
    t = registro(raiz)
    columna = f"var{nivel.replace(',', '')}{metodo}"
    if t is None or columna not in t.columns or pyg not in t.columns:
        return None
    t = t.dropna(subset=[pyg, columna])
    t = t[t["invertido"] > 0] if "invertido" in t.columns else t
    r, v = t[pyg].astype(float), t[columna].astype(float)
    return {"fechas": [str(f)[:10] for f in t["fecha_resultado"]], "pyg": list(r), "var": list(v),
            "excepciones": list(r < -v), "columna": columna, "n": len(t), "n_excepciones": int((r < -v).sum())}


def backtesting(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "riesgo_cartera_real") / "backtesting.md")


def texto_alerta(raiz: Path) -> str | None:
    return L.texto_de(L.base(raiz, "riesgo_cartera_real") / "alerta.txt")
