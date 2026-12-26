"""
Pruebas sin red del coste de la API: precio de cada llamada, topes duros, regla de las repeticiones y configuración.

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de sellar (27/12/2026) y cada vez que cambien los precios o los topes
Lee: registros de llamadas fabricados y api_key/configuracion_agentes.env
Escribe: carpeta temporal (sale con 1 si algo falla)

Comprueba: el precio de Haiku 5.5 y de Sonnet 5.5 con los tokens de salida (que incluyen el razonamiento); la regla de
contexto largo de Haiku 5.5 (más de 100.000 tokens de entrada: precio mayor para la petición entera); que una versión
fechada del modelo se cobra como su alias y un modelo desconocido al precio más caro, nunca a cero; que el tope diario
y el mensual paran el siguiente valor contando los que están en curso; que las pruebas de la LoD2 llevan su propio
tope diario y nunca se comen el dinero de la rutina que queda del mes; la marca «sin saldo»; la regla del plan para
las pruebas (diciembre y enero, sin pasar nunca de un tope); y que la configuración del repositorio tiene precio para los dos modelos fijados y topes que caben
en los 50 € al mes con IVA.

Uso: PYTHONPATH=. python -m api_key.pruebas_api_key
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import api_key.coste as ct


def registro(carpeta: Path, dia: str, valor: str, llamadas: list[tuple[str, int, int]], error: str | None = None,
             completa: bool = True) -> None:
    d = carpeta / dia
    d.mkdir(parents=True, exist_ok=True)
    lineas = [{"event": "run", "ticker": valor, "trade_date": dia}]
    for modelo, i, o in llamadas:
        lineas += [{"event": "start", "params": {"model": modelo}},
                   {"event": "end", "model": modelo, "usage": {"input_tokens": i, "output_tokens": o}}]
    if error:
        lineas.append({"event": "error", "error": "BadRequestError", "detail": error})
    if completa:
        lineas.append({"event": "summary", "rating": "Hold"})
    (d / f"{valor}_{dia.replace('-', '')}T213000Z.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lineas))


def main() -> int:
    fallos: list[str] = []

    def ok(c: bool, t: str) -> None:
        print(("  ✔ " if c else "  ✘ ") + t)
        if not c:
            fallos.append(t)

    precios = ct.leer_precios("claude-haiku-5-5=0.10/0.50/0.50/2.50@100000;claude-sonnet-5-5=2.00/10.00")
    h, s = precios["claude-haiku-5-5"], precios["claude-sonnet-5-5"]
    ok(abs(h.coste(20_000, 2_000) - (20_000 * 0.10 + 2_000 * 0.50) / 1e6) < 1e-12, "Haiku 5.5: 0,10 $ y 0,50 $ por millón")
    ok(abs(h.coste(120_000, 2_000) - (120_000 * 0.50 + 2_000 * 2.50) / 1e6) < 1e-12,
       "Haiku 5.5 con más de 100.000 tokens de entrada: la petición entera al precio largo")
    ok(abs(s.coste(30_000, 4_000) - (30_000 * 2 + 4_000 * 10) / 1e6) < 1e-12, "Sonnet 5.5: 2 $ y 10 $ por millón")
    ok(ct.precio_de("claude-sonnet-5-5-20260928", precios) is s, "una versión fechada se cobra como su alias")
    ok(ct.precio_de("claude-opus-5-5", precios) is s, "un modelo sin precio se cobra al más caro de la tabla, nunca a cero")

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        raiz = t / "llamadas"
        registro(raiz, "2027-01-04", "NVDA", [("claude-haiku-5-5", 20_000, 2_000)] * 10 + [("claude-sonnet-5-5", 30_000, 4_000)] * 2)
        registro(raiz, "2027-01-05", "AMD", [("claude-haiku-5-5", 20_000, 2_000)] * 10, error="Your credit balance is too low")
        registro(raiz, "2027-01-05", "ORCL", [("claude-haiku-5-5", 10_000, 1_000)], completa=False)
        fila = ct.coste_archivo(next((raiz / "2027-01-04").glob("*.jsonl")), precios)
        esperado = 10 * h.coste(20_000, 2_000) + 2 * s.coste(30_000, 4_000)
        ok(abs(fila["coste_usd"] - esperado) < 1e-9 and fila["ticker"] == "NVDA" and fila["completa"],
           f"coste de una ejecución: {fila['coste_usd']:.4f} $ (10 llamadas a Haiku y 2 a Sonnet)")
        amd = ct.coste_archivo(next((raiz / "2027-01-05").glob("AMD*.jsonl")), precios)
        ok("sin_saldo" in amd["tipos_error"], "marca «sin saldo» cuando la API dice que no queda crédito")
        cfg = {"TFG_PRECIOS_USD_MTOK": "claude-haiku-5-5=0.10/0.50/0.50/2.50@100000;claude-sonnet-5-5=2.00/10.00",
               "TFG_TOPE_DIARIO_USD": "4", "TFG_TOPE_DIARIO_PRUEBAS_USD": "10", "TFG_TOPE_MENSUAL_USD": "35",
               "TFG_COSTE_RESERVA_USD": "0.30", "TFG_RAICES_LLAMADAS": f"{raiz}:{t / 'pruebas_modelo'}",
               "TFG_RAIZ_PRUEBAS": str(t / "pruebas_modelo")}
        p = ct.presupuesto(cfg, date(2027, 1, 5))
        ok(p.gastado_mes > p.gastado_dia > 0 and p.coste_medio is not None, "presupuesto: gasto del día, del mes y coste medio")
        ok(p.cabe(0)[0], "con gasto bajo, el siguiente valor cabe")
        apretado = {**cfg, "TFG_TOPE_DIARIO_USD": f"{p.gastado_dia + 0.01:.4f}"}
        cabe, motivo = ct.presupuesto(apretado, date(2027, 1, 5)).cabe(0)
        ok(not cabe and "diario" in motivo, f"tope diario: no empieza el siguiente valor ({motivo})")
        cabe, motivo = ct.presupuesto({**cfg, "TFG_TOPE_DIARIO_USD": "100", "TFG_TOPE_MENSUAL_USD": f"{p.gastado_mes + 0.01:.4f}"},
                                      date(2027, 1, 5)).cabe(0)
        ok(not cabe and "mensual" in motivo, "tope mensual: no empieza el siguiente valor")
        holgado = {**cfg, "TFG_TOPE_DIARIO_USD": f"{p.gastado_dia + 1.5 * p.estimacion:.4f}"}
        q = ct.presupuesto(holgado, date(2027, 1, 5))
        ok(q.cabe(0)[0] and not q.cabe(1)[0], "los valores en curso cuentan: uno cabe solo, no con otro en vuelo")
        r = ct.resumen(cfg, date(2027, 1, 5))
        ok(r["tope_mes_usd"] == 35.0 and "sin_saldo" in r["errores_hoy"] and r["ejecuciones_mes"] == 3,
           "resumen para Telegram: topes, ejecuciones del mes y errores del día")

        # Pruebas de la LoD2: su propio tope diario y nunca a costa de la rutina que queda del mes
        pm = t / "pruebas_modelo" / "repeticiones" / "r1" / "llamadas"
        registro(pm, "2027-01-05", "NVDA", [("claude-haiku-5-5", 20_000, 2_000)] * 10 + [("claude-sonnet-5-5", 30_000, 4_000)] * 2)
        ok(ct.es_prueba(cfg, {"TRADINGAGENTS_CALL_LOG_DIR": str(pm)}) and
           not ct.es_prueba(cfg, {"TRADINGAGENTS_CALL_LOG_DIR": str(raiz)}) and not ct.es_prueba(cfg, {}),
           "es una prueba si su registro de llamadas va dentro de TFG_RAIZ_PRUEBAS; la rutina no")
        rut, pru = ct.presupuesto(cfg, date(2027, 1, 5)), ct.presupuesto(cfg, date(2027, 1, 5), prueba=True)
        ok(abs(rut.gastado_dia + pru.gastado_dia - ct.resumen(cfg, date(2027, 1, 5))["gasto_dia_usd"]) < 1e-9
           and pru.gastado_dia > 0 and rut.tope_dia == 4 and pru.tope_dia == 10,
           "la rutina y las pruebas llevan cada una su gasto del día y su tope diario; el mes es común")
        ok(pru.reserva_rutina > 0 and rut.reserva_rutina == 0,
           f"una prueba deja el dinero de la rutina que queda del mes ({pru.reserva_rutina:.2f} $)")
        justo = {**cfg, "TFG_TOPE_MENSUAL_USD": f"{pru.gastado_mes + pru.reserva_rutina + 0.5 * pru.estimacion:.4f}"}
        cabe_p, motivo_p = ct.presupuesto(justo, date(2027, 1, 5), prueba=True).cabe(0)
        cabe_r, _ = ct.presupuesto(justo, date(2027, 1, 5)).cabe(0)
        ok(not cabe_p and "rutina que queda" in motivo_p and cabe_r,
           f"con el mes justo, la prueba no empieza y la rutina sí ({motivo_p})")
        r2 = ct.resumen(cfg, date(2027, 1, 5))
        ok(r2["gasto_dia_pruebas_usd"] > 0 and r2["tope_dia_pruebas_usd"] == 10.0,
           "resumen: gasto y tope del día de las pruebas, aparte")

    # Regla del plan (§7): lo que dice es lo que el lanzador dejará correr, con los dos topes
    plan = ct.plan_pruebas(0.25, 35, 21, 10)
    ok(not plan["cabe_la_rutina"] and "haiku" in plan["decision"],
       "regla del plan: si la rutina no cabe en el tope, el nivel profundo pasa a Haiku 5.5 antes del sello")
    dic = ct.plan_mes("diciembre", 0.10, 35, 10, tope_dia_rutina=4)
    ok(dic["repeticiones_que_caben"] >= 3 and dic["perturbaciones_valores"] == 10 and dic["cabe_en_el_tope_diario"]
       and len(dic["dias"]) == 4, f"diciembre con 0,10 $: {dic['decision']} ({dic['coste_dia_de_prueba_usd']} $ por día)")
    dic = ct.plan_mes("diciembre", 0.15, 35, 10, tope_dia_rutina=4)
    ok(dic["repeticiones_que_caben"] == 3 and 0 < dic["perturbaciones_valores"] < 10 and dic["cabe_en_el_tope_diario"],
       f"diciembre con 0,15 $: las perturbaciones pasan a un subconjunto de valores ({dic['decision']})")
    ene = ct.plan_mes("enero", 0.10, 35, 10, tope_dia_rutina=4)
    ok(ene["dias"] == ["2027-01-13", "2027-01-20", "2027-01-27"] and ene["repeticiones_que_caben"] >= 3,
       f"enero con 0,10 $: {ene['decision']} los días 13, 20 y 27")
    ene = ct.plan_mes("enero", 0.12, 35, 10, tope_dia_rutina=4)
    ok(ene["dias"] == ["2027-01-13", "2027-01-27"] and ene["repeticiones_que_caben"] >= 3,
       f"enero con 0,12 $: si no caben tres días, dos (13 y 27): {ene['decision']}")
    ene = ct.plan_mes("enero", 0.15, 35, 10, tope_dia_rutina=4)
    ok(ene["dias"] == [] and ene["repeticiones_que_caben"] == 0 and ene["cabe_la_rutina"],
       f"enero con 0,15 $: la rutina cabe y la repetibilidad queda en diciembre ({ene['decision']})")
    malos = []
    for c in [x / 1000 for x in range(20, 260, 5)]:
        for mes in ("diciembre", "enero"):
            q = ct.plan_mes(mes, c, 35, 10, tope_dia_rutina=4)
            if q["repeticiones_que_caben"] and (not q["cabe_en_el_tope_diario"] or q["gasto_previsto_mes_usd"] > 35
                                                 or q["repeticiones_que_caben"] < 3):
                malos.append((mes, c, q["decision"]))
            if q["cabe_la_rutina"] and mes == "enero" and q["rutina_mes_usd"] > 35:
                malos.append((mes, c, "rutina fuera del tope"))
    ok(not malos, f"de 0,02 a 0,25 $ por análisis, ningún plan pasa de un tope ni baja de K = 3 ({malos[:3]})")
    ok(ct.plan_mes("diciembre", 0.10, 35, 10, gastado_mes=30)["repeticiones_que_caben"] == 0,
       "lo ya gastado en el mes cuenta: con 30 $ gastados, en diciembre no caben las pruebas")
    fijada = ct.leer_config(ct.CONFIG)
    pr = ct.leer_precios(fijada["TFG_PRECIOS_USD_MTOK"])
    ok(all(fijada[k] in pr for k in ("TRADINGAGENTS_DEEP_THINK_LLM", "TRADINGAGENTS_QUICK_THINK_LLM")),
       "configuración del repositorio: precio para los dos modelos fijados")
    tope = float(fijada["TFG_TOPE_MENSUAL_USD"])
    ok(float(fijada["TFG_TOPE_DIARIO_USD"]) >= 10 * 0.165 + ct.FACTOR_RESERVA * 0.165 * ct.PARALELO_RUTINA,
       "el tope diario de la rutina deja correr los 10 valores hasta el coste de corte (≈ 0,165 $ por análisis)")
    ok(tope * 1.21 / 1.05 + 9.6 <= 50.0,
       f"tope de la API ({tope:.0f} $) + Azure (≈ 9,6 € con IVA) cabe en 50 € con IVA aun con el euro a 1,05 $")
    ok(not fijada.get("TRADINGAGENTS_TEMPERATURE") and fijada.get("TRADINGAGENTS_ANTHROPIC_EFFORT") == "low",
       "sin temperatura (Haiku 5.5 y Sonnet 5.5 no la admiten) y con el esfuerzo fijado en low")
    print("Resultado:", "todo correcto" if not fallos else f"{len(fallos)} fallos")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
