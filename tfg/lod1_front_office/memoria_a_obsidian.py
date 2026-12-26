"""
Copia de solo lectura de la memoria de TradingAgents a una boveda de Obsidian.

Oficina: Front Office · Línea: primera línea (LoD1)
Propietario: Front Office (tfg-fo)
Cuándo corre: cada noche, después de los agentes (tfg-fo-memoria, en la rutina de noche)
Lee: ~/.tradingagents/memory/trading_memory.md
Escribe: notas de memoria en la bóveda de Obsidian (las ve el humano)

Lee el registro de memoria de TradingAgents (trading_memory.md, existente desde la
v0.2.4) y escribe una nota por valor con sus decisiones, resultados y reflexiones,
mas una nota indice. No modifica el registro original ni cambia lo que leen los
agentes: es una ventana para que tu lo consultes, no una memoria nueva.

Uso (en la VM lo lanza tfg-fo-memoria después de los agentes):
    python -m tfg.lod1_front_office.memoria_a_obsidian --boveda "/ruta/a/tu/boveda/TFG/Memoria agentes"
    python -m tfg.lod1_front_office.memoria_a_obsidian --registro ~/.tradingagents/memory/trading_memory.md --boveda ...

Las notas se regeneran en cada ejecucion: no las edites a mano. Escribe tus propias
notas en otra carpeta; si los agentes las leyeran, tu opinion contaminaria la
comparacion entre su recomendacion y tu decision.
"""

from __future__ import annotations

import argparse
import re
from datetime import datetime
from pathlib import Path

SEPARADOR = "<!-- ENTRY_END -->"
SENTIDO = {"Buy": 1, "Overweight": 1, "Hold": 0, "Underweight": -1, "Sell": -1}
_DECISION = re.compile(r"DECISION:\n(.*?)(?=\nREFLECTION:|\Z)", re.S)
_REFLEXION = re.compile(r"REFLECTION:\n(.*)$", re.S)


def _porcentaje(texto: str | None) -> float | None:
    try:
        return float(str(texto).strip().rstrip("%")) / 100
    except (TypeError, ValueError):
        return None


def leer_registro(ruta: Path) -> list[dict]:
    """Entradas del registro: fecha, valor, rating, resultado y reflexion."""
    entradas = []
    for bloque in ruta.read_text(encoding="utf-8").split(SEPARADOR):
        lineas = bloque.strip().splitlines()
        if not lineas:
            continue
        etiqueta = lineas[0].strip()
        if not (etiqueta.startswith("[") and etiqueta.endswith("]")):
            continue
        campos = [c.strip() for c in etiqueta[1:-1].split("|")]
        if len(campos) < 4:
            continue
        e = {"fecha": campos[0], "valor": campos[1], "rating": campos[2],
             "pendiente": campos[3] == "pending", "rentabilidad": None,
             "alfa": None, "ventana": "", "conocida": ""}
        if not e["pendiente"] and len(campos) >= 6:
            e["rentabilidad"], e["alfa"] = _porcentaje(campos[3]), _porcentaje(campos[4])
            e["ventana"] = campos[5]
            e["conocida"] = next((c.split(":", 1)[1] for c in campos[6:]
                                  if c.startswith("resolved:")), "")
        cuerpo = "\n".join(lineas[1:])
        m = _DECISION.search(cuerpo)
        e["decision"] = m.group(1).strip() if m else ""
        m = _REFLEXION.search(cuerpo)
        e["reflexion"] = m.group(1).strip() if m else ""
        entradas.append(e)
    return entradas


def _acierto(e: dict) -> bool | None:
    """Si el sentido del rating coincidio con el alfa; None si no aplica."""
    sentido = SENTIDO.get(e["rating"], 0)
    if e["pendiente"] or e["alfa"] is None or sentido == 0:
        return None
    return e["alfa"] * sentido > 0


def _estadisticas(entradas: list[dict]) -> dict:
    resueltas = [e for e in entradas if not e["pendiente"] and e["alfa"] is not None]
    juzgables = [a for a in (_acierto(e) for e in resueltas) if a is not None]
    return {
        "decisiones": len(entradas),
        "resueltas": len(resueltas),
        "acierto": sum(juzgables) / len(juzgables) if juzgables else None,
        "alfa_medio": sum(e["alfa"] for e in resueltas) / len(resueltas) if resueltas else None,
    }


def _fmt(x: float | None, signo: bool = True) -> str:
    if x is None:
        return "-"
    return f"{x:+.1%}" if signo else f"{x:.0%}"


def _nombre(valor: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", valor)


def _cita(texto: str) -> str:
    return "\n".join("> " + linea for linea in texto.splitlines())


def nota_valor(valor: str, entradas: list[dict], ahora: str) -> str:
    st = _estadisticas(entradas)
    lineas = [
        "---",
        f"valor: \"{valor}\"",
        f"decisiones: {st['decisiones']}",
        f"resueltas: {st['resueltas']}",
        f"acierto_direccion: {'' if st['acierto'] is None else round(st['acierto'], 3)}",
        f"alfa_medio: {'' if st['alfa_medio'] is None else round(st['alfa_medio'], 4)}",
        f"actualizado: {ahora}",
        "tags: [memoria-agentes]",
        "---",
        "",
        f"# {valor}",
        "",
        "Nota generada automáticamente desde la memoria de TradingAgents. No la edites.",
        "",
        "| Fecha | Rating | Rentabilidad | Alfa | Ventana | Acierto | Estado |",
        "|---|---|---|---|---|---|---|",
    ]
    for e in sorted(entradas, key=lambda x: x["fecha"], reverse=True):
        a = _acierto(e)
        lineas.append(
            f"| {e['fecha']} | {e['rating']} | {_fmt(e['rentabilidad'])} | {_fmt(e['alfa'])} | "
            f"{e['ventana'] or '-'} | {'-' if a is None else ('sí' if a else 'no')} | "
            f"{'pendiente' if e['pendiente'] else 'resuelta'} |"
        )
    for e in sorted(entradas, key=lambda x: x["fecha"], reverse=True):
        lineas += ["", f"## {e['fecha']} · {e['rating']}", ""]
        if e["reflexion"]:
            lineas += ["> [!tip] Lección", _cita(e["reflexion"]), ""]
        elif e["pendiente"]:
            lineas += ["*Aún sin resultado: se liquida cuando pasa la ventana.*", ""]
        if e["decision"]:
            lineas += ["> [!note]- Decisión completa", _cita(e["decision"])]
    return "\n".join(lineas) + "\n"


def nota_indice(por_valor: dict[str, list[dict]], ahora: str) -> str:
    total = _estadisticas([e for es in por_valor.values() for e in es])
    lineas = [
        "---", f"actualizado: {ahora}", "tags: [memoria-agentes]", "---", "",
        "# Memoria de los agentes", "",
        f"Decisiones: {total['decisiones']} · resueltas: {total['resueltas']} · "
        f"acierto de dirección: {_fmt(total['acierto'], False)} · alfa medio: {_fmt(total['alfa_medio'])}",
        "",
        "| Valor | Decisiones | Resueltas | Acierto | Alfa medio |",
        "|---|---|---|---|---|",
    ]
    for valor, es in sorted(por_valor.items()):
        st = _estadisticas(es)
        lineas.append(f"| [[{_nombre(valor)}]] | {st['decisiones']} | {st['resueltas']} | "
                      f"{_fmt(st['acierto'], False)} | {_fmt(st['alfa_medio'])} |")
    return "\n".join(lineas) + "\n"


def exportar(registro: Path, boveda: Path) -> int:
    entradas = leer_registro(registro)
    por_valor: dict[str, list[dict]] = {}
    for e in entradas:
        por_valor.setdefault(e["valor"], []).append(e)
    boveda.mkdir(parents=True, exist_ok=True)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M")
    for valor, es in por_valor.items():
        (boveda / f"{_nombre(valor)}.md").write_text(nota_valor(valor, es, ahora), encoding="utf-8")
    (boveda / "Memoria de los agentes.md").write_text(nota_indice(por_valor, ahora), encoding="utf-8")
    return len(entradas)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--registro", type=Path,
                    default=Path.home() / ".tradingagents" / "memory" / "trading_memory.md")
    ap.add_argument("--boveda", type=Path, required=True,
                    help="carpeta de tu boveda de Obsidian donde dejar las notas")
    args = ap.parse_args()
    n = exportar(args.registro.expanduser(), args.boveda.expanduser())
    print(f"{n} decisiones exportadas a {args.boveda}")
