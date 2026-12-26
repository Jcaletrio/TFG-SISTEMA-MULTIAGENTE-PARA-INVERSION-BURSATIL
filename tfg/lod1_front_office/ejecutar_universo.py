"""
Lanzador diario de los agentes: TradingAgents para los 10 valores, con la fecha del día y un tope duro de gasto.

Oficina: Front Office · Línea: primera línea (LoD1)
Propietario: Front Office (tfg-fo)
Cuándo corre: cada noche laborable a las 22:35 (tfg-fo-agentes, después de antes_de_ejecutar.py); en las pruebas de
  la LoD2 (repetibilidad y sensibilidad), con sus propias carpetas
Lee: la configuración fijada de los agentes (por el entorno del proceso) y api_key/configuracion_agentes.env (precios
  y topes); los registros de llamadas, para saber lo gastado
Escribe: lo que escribe TradingAgents (logs, memoria, registro de llamadas, según su configuración);
  intercambio/recomendaciones/<fecha>/<valor>.json (lo que lleva el PDF del día); intercambio/estado/fo/
  (agentes_<fecha>.json y gasto_api.json, sin secretos)

Corre con el Python del entorno de TradingAgents (venv-ta) y con PYTHONPATH=/srv/tfg/repo, que es como encuentra este
paquete; no importa nada de la segunda línea ni de pytr (no están en ese entorno).

Tres reglas de operación, las mismas que aprendió el Sistema 1:
  1. Un valor que falla no para a los demás: se anota y se sigue.
  2. Tope duro de gasto: antes de empezar cada valor se suma lo gastado hoy (por la rutina o, si es una prueba de la
     LoD2, por las pruebas: cada una tiene su tope diario) y en el mes (todo) y lo previsto para los valores en curso;
     si el siguiente no cabe, no se empieza y se anota. Una prueba, además, no empieza si dejaría sin dinero a la
     rutina que queda del mes. Un valor empezado nunca se corta a mitad.
  3. Hora límite: después de --hasta no se empieza ningún valor nuevo, para que la máquina se apague con la rutina
     terminada.
Con --paralelo N, N valores a la vez en procesos aparte (fork: heredan las perturbaciones de la LoD2, si las hay).

Uso:
  PYTHONPATH=/srv/tfg/repo /srv/tfg/venv-ta/bin/python -m tfg.lod1_front_office.ejecutar_universo \\
      [--fecha AAAA-MM-DD] [--valores ANT,AMD,...] [--paralelo 2] [--hasta 23:10] \\
      [--recomendaciones /srv/tfg/intercambio/recomendaciones] [--estado /srv/tfg/intercambio/estado/fo]
Códigos de salida: 0 todos los valores con decisión · 3 alguno falló o no cupo · 4 ninguno tuvo decisión.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import api_key.coste as ct

ZONA = ZoneInfo("Europe/Madrid")


def analizar(valor: str, fecha: str) -> dict:
    """Una ejecución de TradingAgents. Nunca lanza: devuelve el resultado o el error."""
    t0 = time.monotonic()
    try:
        from tradingagents.default_config import DEFAULT_CONFIG
        from tradingagents.graph.trading_graph import TradingAgentsGraph

        ta = TradingAgentsGraph(debug=False, config=DEFAULT_CONFIG.copy())
        estado, rating = ta.propagate(valor, fecha)
        return {"valor": valor, "ok": True, "rating": str(rating),
                "decision_pm": str(estado.get("final_trade_decision") or ""),
                "plan_trader": str(estado.get("trader_investment_plan") or ""),
                "segundos": round(time.monotonic() - t0, 1)}
    except Exception as exc:                                   # noqa: BLE001 — aislamiento por valor
        return {"valor": valor, "ok": False, "error": type(exc).__name__, "detalle": str(exc)[:500],
                "traza": traceback.format_exc(limit=3)[-1500:], "segundos": round(time.monotonic() - t0, 1)}


def _escribir(ruta: Path, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(ruta)


def _hora_pasada(hasta: str | None) -> bool:
    if not hasta:
        return False
    h, m = (int(x) for x in hasta.split(":"))
    ahora = datetime.now(ZONA)
    return (ahora.hour, ahora.minute) >= (h, m)


def _tamano_universo() -> int:
    """Valores de la rutina (los del universo), para reservar su dinero frente a las pruebas."""
    try:
        from tfg.comun.universo import UNIVERSO
        return len(UNIVERSO)
    except ImportError:
        return 10


def ejecutar(valores: list[str], fecha: str, fijada: dict[str, str], paralelo: int, hasta: str | None,
             analizar_fn=None) -> dict:
    """Recorre los valores con el tope y la hora límite. analizar_fn se sustituye en las pruebas (por defecto, la
    función analizar del módulo en el momento de la llamada)."""
    analizar_fn = analizar_fn or globals()["analizar"]
    dia = date.fromisoformat(fecha)
    prueba = ct.es_prueba(fijada, dict(os.environ))       # repeticiones y perturbaciones de la LoD2: su tope diario
    valores_rutina = _tamano_universo()
    resultados: dict[str, dict] = {}
    pendientes = list(valores)

    def motivo_para_no_empezar(en_curso: int) -> str:
        if _hora_pasada(hasta):
            return f"hora límite {hasta}"
        cabe, motivo = ct.presupuesto(fijada, dia, prueba, valores_rutina).cabe(en_curso)
        return "" if cabe else motivo

    if paralelo <= 1:
        while pendientes:
            motivo = motivo_para_no_empezar(0)
            if motivo:
                break
            v = pendientes.pop(0)
            resultados[v] = analizar_fn(v, fecha)
    else:
        contexto = multiprocessing.get_context("fork")
        with ProcessPoolExecutor(max_workers=paralelo, mp_context=contexto) as pool:
            en_vuelo = {}
            motivo = ""
            while pendientes or en_vuelo:
                while pendientes and len(en_vuelo) < paralelo and not motivo:
                    motivo = motivo_para_no_empezar(len(en_vuelo))
                    if motivo:
                        break
                    v = pendientes.pop(0)
                    en_vuelo[pool.submit(analizar_fn, v, fecha)] = v
                if not en_vuelo:
                    break
                hechos, _ = wait(list(en_vuelo), return_when=FIRST_COMPLETED)
                for fut in hechos:
                    v = en_vuelo.pop(fut)
                    try:
                        resultados[v] = fut.result()
                    except Exception as exc:                   # noqa: BLE001 — el proceso murió
                        resultados[v] = {"valor": v, "ok": False, "error": type(exc).__name__,
                                         "detalle": str(exc)[:500]}
            motivo = motivo or ""
    sin_empezar = [v for v in valores if v not in resultados]
    motivo_final = motivo_para_no_empezar(0) if sin_empezar else ""
    return {"fecha": fecha, "resultados": resultados, "sin_empezar": sin_empezar,
            "motivo_sin_empezar": motivo_final}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="TradingAgents para los valores del estudio, con tope de gasto")
    ap.add_argument("--fecha", default=datetime.now(ZONA).date().isoformat())
    ap.add_argument("--valores", help="lista separada por comas; por defecto, los 10 del universo")
    ap.add_argument("--paralelo", type=int, default=2)
    ap.add_argument("--hasta", help="hora de Madrid (HH:MM) a partir de la que no se empieza ningún valor")
    ap.add_argument("--config", default=os.environ.get("TFG_CONFIG_AGENTES", str(ct.CONFIG)),
                    help="precios y topes (configuración fijada)")
    ap.add_argument("--recomendaciones", help="carpeta donde se deja cada recomendación para el PDF del día")
    ap.add_argument("--estado", help="carpeta del estado sin secretos (gasto y resultado de la noche)")
    args = ap.parse_args(argv)
    if args.valores:
        valores = [v.strip() for v in args.valores.split(",") if v.strip()]
    else:
        from tfg.comun.universo import UNIVERSO
        valores = list(UNIVERSO)
    fijada = ct.leer_config(args.config)
    inicio = datetime.now(timezone.utc)
    res = ejecutar(valores, args.fecha, fijada, args.paralelo, args.hasta)
    ok = [v for v, r in res["resultados"].items() if r.get("ok")]
    fallidos = {v: f"{r.get('error')}: {r.get('detalle', '')}" for v, r in res["resultados"].items() if not r.get("ok")}
    if args.recomendaciones:
        for v in ok:
            r = res["resultados"][v]
            _escribir(Path(args.recomendaciones) / args.fecha / f"{v}.json",
                      {"fecha": args.fecha, "valor": v, "rating": r["rating"], "decision_pm": r["decision_pm"],
                       "plan_trader": r["plan_trader"], "segundos": r["segundos"],
                       "generado_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    if args.estado:
        estado = Path(args.estado)
        _escribir(estado / f"agentes_{args.fecha}.json",
                  {"fecha": args.fecha, "inicio_utc": inicio.isoformat(timespec="seconds"),
                   "fin_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "con_decision": ok,
                   "fallidos": fallidos, "sin_empezar": res["sin_empezar"], "motivo": res["motivo_sin_empezar"]})
        _escribir(estado / "gasto_api.json", ct.resumen(fijada, date.fromisoformat(args.fecha)))
    print(f"{args.fecha}: {len(ok)} de {len(valores)} valores con decisión")
    for v, m in fallidos.items():
        print(f"  ✘ {v}: {m}", file=sys.stderr)
    if res["sin_empezar"]:
        print(f"  sin empezar ({res['motivo_sin_empezar']}): {', '.join(res['sin_empezar'])}", file=sys.stderr)
    if not ok:
        return 4
    return 3 if (fallidos or res["sin_empezar"]) else 0


if __name__ == "__main__":
    sys.exit(main())
