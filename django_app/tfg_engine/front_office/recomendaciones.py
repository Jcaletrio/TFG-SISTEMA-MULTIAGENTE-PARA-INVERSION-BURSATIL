"""
Front Office: las recomendaciones de cada noche (rating, tesis y plan del trader), el estado de los agentes, la última
decisión de seguir o parar y, en sombra con los datos reales hasta el 01/02/2027, el registro de tesis, los informes
completos de los analistas y las llamadas a la API. Recibe la raíz del modo (rutas.raiz) y lee con datos/lector.py.
"""

from __future__ import annotations

from pathlib import Path

from tfg.comun.universo import VALORES
from tfg_engine.datos import lector as L


def _orden(valor: str) -> int:
    return VALORES.index(valor) if valor in VALORES else len(VALORES)


def fechas(raiz: Path) -> list[str]:
    """Noches con recomendaciones, de la más antigua a la más reciente."""
    return L.valores_de(raiz, "recomendaciones", "fecha")


def recomendaciones(raiz: Path, fecha: str | None = None) -> list[dict]:
    """Las recomendaciones de una noche (la última si no se dice), en el orden del universo."""
    fecha = fecha or (fechas(raiz) or [None])[-1]
    if fecha is None:
        return []
    filas = [L.json_de(p) for p in L.archivos(raiz, "recomendaciones", f"{fecha}/*.json")]
    return sorted((f for f in filas if isinstance(f, dict)), key=lambda f: _orden(f.get("valor", "")))


def estado_agentes(raiz: Path, fecha: str | None = None) -> dict | None:
    """agentes_<fecha>.json: cuántos valores tuvieron decisión, cuáles fallaron y por qué."""
    if fecha is None:
        return L.json_de(L.ultimo(raiz, "agentes_estado"))
    return L.leer_json(raiz, "agentes_estado", fecha=fecha)


def parada(raiz: Path) -> str | None:
    """Última línea de intercambio/parada/fo/ultima.txt (si la rutina siguió o paró, y por qué)."""
    texto = L.leer_texto(raiz, "parada_fo")
    return texto.strip().splitlines()[-1] if texto and texto.strip() else None


def fichas(raiz: Path):
    """fichas.csv del registro de tesis (en sombra con los datos reales)."""
    return L.csv_de(L.base(raiz, "registro_tesis") / "fichas.csv")


def informe(raiz: Path, valor: str, fecha: str) -> dict | None:
    """El full_states_log de TradingAgents de un valor y una noche (en sombra con los datos reales)."""
    return L.json_de(L.base(raiz, "informes_analistas") / valor / "TradingAgentsStrategy_logs" /
                     f"full_states_log_{fecha}.json")


def llamadas(raiz: Path, fecha: str) -> list[dict]:
    """Los registros de llamadas de una noche (uno por valor), en sombra con los datos reales."""
    return [{"archivo": p.name, "eventos": L.jsonl_de(p)} for p in L.archivos(raiz, "llamadas_api", f"{fecha}/*.jsonl")]
