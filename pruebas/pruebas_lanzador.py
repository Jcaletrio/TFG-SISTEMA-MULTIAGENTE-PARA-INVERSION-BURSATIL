#!/usr/bin/env python3
"""
pruebas_lanzador.py — Pruebas sin red del lanzador de los 10 valores (ejecutar_universo.py).

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de sellar (27/12/2026) y en cada cambio del lanzador o de api_key/coste.py
Lee: una función de análisis falsa en lugar de TradingAgents y registros de llamadas fabricados
Escribe: carpeta temporal (sale con 1 si algo falla)

Comprueba: que un valor que falla no para a los demás; que el tope de gasto (día y mes) impide empezar valores nuevos y
lo dice; que después de la hora límite no se empieza ninguno; que con --paralelo 2 corren dos a la vez en procesos
aparte y salen todos; que cada recomendación queda en recomendaciones/<fecha>/<valor>.json y el estado sin secretos
en estado/; y los códigos de salida (0 todos, 3 alguno no, 4 ninguno).

Uso: PYTHONPATH=. python pruebas/pruebas_lanzador.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

import api_key.coste as ct
import tfg.lod1_front_office.ejecutar_universo as eu

PRECIOS = "claude-haiku-5-5=0.10/0.50/0.50/2.50@100000;claude-sonnet-5-5=2.00/10.00"


def analizar_falso(valor: str, fecha: str) -> dict:
    """Simula TradingAgents: AMD falla; el resto decide en 0,2 s (para ver el paralelismo)."""
    t0 = time.monotonic()
    time.sleep(0.2)
    if valor == "AMD":
        return {"valor": valor, "ok": False, "error": "APIStatusError", "detalle": "overloaded", "segundos": 0.2}
    return {"valor": valor, "ok": True, "rating": "Hold", "decision_pm": f"**Rating**: Hold\n\n**Executive Summary**: {valor}",
            "plan_trader": "plan", "segundos": round(time.monotonic() - t0, 2)}


def registro(raiz: Path, dia: str, valor: str, coste_tokens: int) -> None:
    d = raiz / dia
    d.mkdir(parents=True, exist_ok=True)
    lineas = [{"event": "run", "ticker": valor}, {"event": "end", "model": "claude-sonnet-5-5",
                                                   "usage": {"input_tokens": coste_tokens, "output_tokens": 0}},
              {"event": "summary"}]
    (d / f"{valor}_x.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lineas))


def main() -> int:
    fallos: list[str] = []

    def ok(c: bool, t: str) -> None:
        print(("  ✔ " if c else "  ✘ ") + t)
        if not c:
            fallos.append(t)

    valores = ["ANT", "AMD", "QBTS", "INTC"]
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        raiz = t / "llamadas"
        raiz.mkdir()
        cfg = {"TFG_PRECIOS_USD_MTOK": PRECIOS, "TFG_TOPE_DIARIO_USD": "4", "TFG_TOPE_MENSUAL_USD": "35",
               "TFG_COSTE_RESERVA_USD": "0.30", "TFG_RAICES_LLAMADAS": str(raiz)}
        r = eu.ejecutar(valores, "2027-01-05", cfg, 1, None, analizar_falso)
        ok(set(r["resultados"]) == set(valores) and not r["resultados"]["AMD"]["ok"]
           and all(r["resultados"][v]["ok"] for v in valores if v != "AMD"),
           "un valor que falla no para a los demás")
        t0 = time.monotonic()
        r = eu.ejecutar(valores, "2027-01-05", cfg, 2, None, analizar_falso)
        dur = time.monotonic() - t0
        ok(len(r["resultados"]) == 4 and dur < 0.75, f"con --paralelo 2 corren dos a la vez ({dur:.2f} s para 4 × 0,2 s)")
        registro(raiz, "2027-01-05", "NVDA", 1_950_000)            # 3,90 $ gastados hoy
        r = eu.ejecutar(valores, "2027-01-05", cfg, 1, None, analizar_falso)
        ok(not r["resultados"] and r["sin_empezar"] == valores and "diario" in r["motivo_sin_empezar"],
           f"tope diario: no empieza ningún valor ({r['motivo_sin_empezar']})")
        registro(raiz, "2027-01-04", "ORCL", 17_000_000)           # 34 $ en el mes
        r = eu.ejecutar(valores, "2027-01-06", {**cfg, "TFG_TOPE_DIARIO_USD": "100"}, 1, None, analizar_falso)
        ok(not r["resultados"] and "mensual" in r["motivo_sin_empezar"],
           f"tope mensual: no empieza ningún valor ({r['motivo_sin_empezar']})")
        cfg2 = {**cfg, "TFG_RAICES_LLAMADAS": str(t / "vacia")}
        r = eu.ejecutar(valores, "2027-01-07", cfg2, 1, "00:00", analizar_falso)
        ok(not r["resultados"] and "hora límite" in r["motivo_sin_empezar"], "después de la hora límite no se empieza ninguno")

        # main: salidas y códigos
        cfg_archivo = t / "config.env"
        cfg_archivo.write_text("".join(f"{k}={v}\n" for k, v in cfg2.items()))
        eu.analizar = analizar_falso
        rec, est = t / "recomendaciones", t / "estado"
        rc = eu.main(["--fecha", "2027-01-07", "--valores", ",".join(valores), "--paralelo", "2", "--config", str(cfg_archivo),
                      "--recomendaciones", str(rec), "--estado", str(est)])
        archivos = sorted(p.stem for p in (rec / "2027-01-07").glob("*.json"))
        estado = json.loads((est / "agentes_2027-01-07.json").read_text())
        gasto = json.loads((est / "gasto_api.json").read_text())
        ok(rc == 3 and archivos == ["ANT", "INTC", "QBTS"] and "AMD" in estado["fallidos"],
           "main: una recomendación por valor con decisión, el fallido anotado, código 3")
        ok(gasto["tope_mes_usd"] == 35.0 and "sk-ant" not in (est / "gasto_api.json").read_text(),
           "main: el estado del gasto para Telegram, sin secretos")
        rc = eu.main(["--fecha", "2027-01-07", "--valores", "ANT,QBTS", "--paralelo", "1", "--config", str(cfg_archivo)])
        ok(rc == 0, "main: código 0 cuando todos los valores tienen decisión")
        rc = eu.main(["--fecha", "2027-01-07", "--valores", "AMD", "--paralelo", "1", "--config", str(cfg_archivo)])
        ok(rc == 4, "main: código 4 cuando ninguno tiene decisión")
        ok(ct.presupuesto(cfg2, date(2027, 1, 7)).tope_mes == 35.0, "el lanzador usa los topes de la configuración fijada")
    print("Resultado:", "todo correcto" if not fallos else f"{len(fallos)} fallos")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
