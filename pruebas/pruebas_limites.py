#!/usr/bin/env python3
"""
pruebas_limites.py — Pruebas de los límites de primera línea con incumplimientos sembrados.

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de sellar (27/12/2026) y en cada dictamen de adecuación (adecuacion_modelos.py las ejecuta)
Lee: series fabricadas con incumplimientos conocidos
Escribe: nada

Un control que no se ha visto disparar no está probado. Cada regla de limites.py (pérdida diaria, caída semanal,
caída mensual, caída desde máximos, racha de pérdidas) recibe una serie donde se sabe en qué sesión tiene que saltar,
y otra donde no debe saltar; se comprueba también qué sesiones quedan detenidas, que la regla actúa la sesión
siguiente (sin anticipación), que un umbral justo en el límite salta (≤) y la lectura del tamaño de la posición.

Uso: python pruebas/pruebas_limites.py
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

import tfg.lod1_front_office.limites as lim


def serie(valores: list[float], inicio: str = "2027-01-04") -> pd.Series:
    return pd.Series(valores, index=pd.bdate_range(inicio, periods=len(valores)), dtype=float)


def main() -> int:
    fallos = []

    def ok(cond: bool, texto: str) -> None:
        print(("  ✔ " if cond else "  ✘ ") + texto)
        if not cond:
            fallos.append(texto)

    R = lim.REGLAS
    # 1) Pérdida diaria: −2,5 % el 3.º día → detenida la sesión siguiente (y solo esa)
    r = serie([0.001, 0.002, -0.025, 0.003, 0.001, 0.002])
    ev = lim.disparos(r, None)
    ok(list(ev["regla"]) == ["pérdida diaria"] and ev["fecha"].iloc[0] == r.index[2],
       "pérdida diaria: salta el día de la pérdida sembrada y solo ese")
    par = lim.dias_detenida(r, ev)
    ok(list(par[par].index) == [r.index[3]], "pérdida diaria: detenida solo la sesión siguiente (sin anticipación)")
    ok(lim.disparos(serie([0.001, -0.019, 0.002]), None).empty, "pérdida diaria: −1,9 % no salta")
    ok(not lim.disparos(serie([0.0, -R["perdida_diaria"], 0.0]), None).empty, "pérdida diaria: justo −2 % salta (≤)")
    # 2) Caída semanal: −1,8 % tres días seguidos de una semana (≈ −5,3 %) → hasta el lunes
    r = serie([0.0, -0.018, -0.018, -0.018, 0.0, 0.004, 0.004], inicio="2027-01-04")     # lunes 4 de enero
    ev = lim.disparos(r, None)
    sem = ev[ev["regla"] == "caída semanal"]
    ok(len(sem) == 1 and sem["fecha"].iloc[0] == r.index[3], "caída semanal: salta el jueves en que la semana pasa del −5 %")
    par = lim.dias_detenida(r, ev)
    ok(bool(par[r.index[4]]) and not par[r.index[5]], "caída semanal: detenida el viernes y libre el lunes siguiente")
    # 3) Caída mensual: −8 % repartido en el mes, sin pérdida diaria ni semanal
    r = serie([-0.009] * 10 + [0.001] * 5, inicio="2027-01-04")
    ev = lim.disparos(r, None)
    mes = ev[ev["regla"] == "caída mensual"]
    ok(len(mes) == 1 and (1 + r[:mes["fecha"].iloc[0]]).prod() - 1 <= -R["mensual"],
       "caída mensual: salta una vez, cuando el mes acumula el −8 %")
    par = lim.dias_detenida(r, ev)
    ok(par[par.index > mes["fecha"].iloc[0]].all(), "caída mensual: detenida el resto del mes")
    # 4) Caída desde máximos: sube un 5 % y cae un 15 % en pasos de −0,9 % → detenida hasta recuperar a −5 %
    r = serie([0.05] + [-0.009] * 18 + [0.02] * 10, inicio="2027-03-01")
    ev = lim.disparos(r, None)
    dd = ev[ev["regla"] == "caída desde máximos"]
    nav = (1 + r).cumprod()
    pico = nav.cummax()
    primera = (nav / pico - 1 <= -R["desde_maximo"]).idxmax()
    ok(len(dd) == 1 and dd["fecha"].iloc[0] == primera, "caída desde máximos: salta el primer día por debajo del −10 %")
    par = lim.dias_detenida(r, ev)
    recupera = [f for f in r.index if f > primera and nav[f] / pico[:f].max() - 1 > -R["recupera"]]
    ok(par[(par.index > primera) & (par.index <= recupera[0])].all() and not par[par.index > recupera[0]].any(),
       "caída desde máximos: detenida hasta recuperar a menos del −5 % y libre después")
    # 5) Racha de pérdidas: dos posiciones cerradas en pérdidas seguidas → pausa de una sesión
    r = serie([0.001] * 6)
    ep = pd.DataFrame({"cierra": [r.index[1], r.index[2], r.index[4]], "pnl": [-10.0, -5.0, 3.0]})
    ev = lim.disparos(r, ep)
    racha = ev[ev["regla"] == "racha de pérdidas"]
    ok(len(racha) == 1 and racha["fecha"].iloc[0] == r.index[2], "racha de pérdidas: salta al cerrar la segunda pérdida")
    ok(lim.dias_detenida(r, ev)[r.index[3]], "racha de pérdidas: pausa la sesión siguiente")
    ep2 = pd.DataFrame({"cierra": [r.index[1], r.index[2]], "pnl": [-10.0, 4.0]})
    ok(lim.disparos(r, ep2).empty, "racha de pérdidas: una pérdida y una ganancia no saltan")
    # 6) Versión de tradermonty: solo pérdidas realizadas (sin posiciones cerradas no salta aunque el mercado caiga)
    r = serie([0.0, -0.03, 0.0])
    ok(lim.disparos(r, pd.DataFrame(columns=["cierra", "pnl"]), solo_realizado=True).empty,
       "solo realizadas: una caída sin cierres no dispara (por eso se compara con la regla a mercado)")
    # 7) Serie tranquila: ninguna regla salta y nada queda detenido
    rng = np.random.default_rng(7)
    r = serie(list(rng.normal(0.0005, 0.004, 60)), inicio="2027-01-04")
    ev = lim.disparos(r, None)
    ok(ev.empty and not lim.dias_detenida(r, ev).any(), "serie tranquila: ningún disparo ni sesión detenida")
    # 8) Lectura del tamaño de la posición en el texto del Trader
    v, tipo = lim.tamano_de_texto("5% of the portfolio")
    ok(v is not None and abs(v - 0.05) < 1e-12, f"tamaño: lee «5% of the portfolio» como 0,05 ({v}, {tipo})")
    v, tipo = lim.tamano_de_texto("not provided")
    ok(v is None, f"tamaño: «not provided» queda sin dato ({tipo})")

    print(f"\n{len(fallos)} fallos")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
