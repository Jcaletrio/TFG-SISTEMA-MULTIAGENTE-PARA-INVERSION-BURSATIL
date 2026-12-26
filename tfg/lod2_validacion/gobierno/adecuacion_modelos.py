"""
Dictamen de adecuación al uso de cada modelo: ¿sirve para lo que se usa?, ¿con qué limitaciones y condiciones?

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: dictamen inicial, al terminar la prueba en vivo de diciembre (antes del 1/01/2027: los modelos
  estadísticos con la validación sellada el 27/12/2026 y los agentes con las pruebas del 28 al 31/12); dictamen
  final, el 24/02/2027, con los resultados del estudio
Lee: inventario y fichas, sello de validacion_lod2, repetibilidad (robustez.py), sensibilidad, auditoría de cifras
  (fundamental y mercado), control de anticipación, calidad de los datos, seguimiento y parada; en el final, además,
  contrastes principales, rendimiento de las fuentes, backtesting del VaR y humano en el bucle. Ejecuta las pruebas
  de los controles (pruebas/pruebas_limites.py y pruebas/pruebas_gobierno.py)
Escribe: gobierno/adecuacion/<fecha>_<momento>/ (dictamen.json, dictamen.csv, informe.md)

Una sola plantilla para agentes y modelos («una sola forma»). Para cada modelo con dictamen propio del inventario:
uso previsto y materialidad, y para cada punto de la lista de validación que le aplica (inventario_modelos.PUNTOS)
la evidencia, el umbral y el resultado: cumple, cumple con limitaciones, no cumple, sin evidencia, pendiente del
estudio (solo en el inicial) o no aplica. El dictamen:
  No adecuado                  algún punto no cumple; o, en el final, falta evidencia de un modelo de materialidad alta;
  Adecuado con limitaciones    algún punto cumple con limitaciones o sin evidencia, o el modelo tiene limitaciones
                               conocidas (se listan, con las condiciones de uso);
  Adecuado para el uso         todo cumple.
Cada dictamen lleva sus condiciones de uso y los hechos que obligan a revalidar. parada.py para las recomendaciones
si el sistema multiagente (M01) es «No adecuado».

Uso:
  python -m tfg.lod2_validacion.gobierno.adecuacion_modelos --momento inicial --lod2 /srv/tfg/lod2 --bo /srv/tfg/bo --mo /srv/tfg/mo
  python -m tfg.lod2_validacion.gobierno.adecuacion_modelos --momento final --lod2 /srv/tfg/lod2 --bo /srv/tfg/bo --mo /srv/tfg/mo
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

import tfg.comun.gobierno as gb
from tfg.lod2_validacion.gobierno.inventario_modelos import CONFIG, PUNTOS, inventario

RAIZ = Path(__file__).resolve().parents[3]
FECHAS = {"inicial": "2026-12-31", "final": "2027-02-24"}
C, CL, NC, SE, PE, NA = ("cumple", "cumple con limitaciones", "no cumple", "sin evidencia", "pendiente del estudio",
                         "no aplica")
DISPARADORES = [
    "cambio de modelo, de su versión o de la versión de la API (el registro de llamadas lo detecta y para)",
    "cambio de las instrucciones de un rol, del parche, de TradingAgents o del código sellado (huellas y sello)",
    "deriva roja de los ratings o de las entradas en el seguimiento dos noches seguidas",
    "errores de la API por encima del 5 % tres noches seguidas, o una incidencia alta de calidad de datos que dure",
    "VaR en zona roja de Basilea o Z2 por debajo de −0,7 en las carteras de los agentes",
    "una nueva fecha de corte del modelo posterior al inicio del periodo",
    "el fin de la congelación (24/02/2027) o cualquier uso fuera del previsto",
]


def _leer_json(ruta: Path) -> dict | None:
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _ultimo(carpeta: Path, patron: str) -> Path | None:
    rutas = sorted(Path(carpeta).glob(patron)) if Path(carpeta).is_dir() else []
    return rutas[-1] if rutas else None


class Evidencia:
    """Rutas de la evidencia en la VM (o en las carpetas que se indiquen) y su lectura, una sola vez."""

    def __init__(self, args):
        lod2, bo, mo = Path(args.lod2), Path(args.bo), Path(args.mo)
        self.gobierno = Path(args.gobierno) if args.gobierno else lod2 / "gobierno"
        self.sello = _leer_json(lod2 / "validacion_lod2" / "sello.json")
        self.repetibilidad = _leer_json(lod2 / "robustez" / "repetibilidad" / "repetibilidad.json")
        self.sensibilidad = _leer_json(self.gobierno / "sensibilidad" / "estado.json")
        self.cifras_fund = _leer_json(lod2 / "auditoria_cifras" / "resultados" / "estado.json")
        self.cifras_merc = _leer_json(lod2 / "auditoria_cifras" / "mercado" / "estado.json")
        self.revision = lod2 / "auditoria_cifras" / "revision.csv"
        self.anticip_reg = _leer_json(lod2 / "control_anticipacion" / "registro" / "estado.json")
        self.anticip_mem = _leer_json(lod2 / "control_anticipacion" / "memoria_modelo" / "estado.json")
        ult = _ultimo(bo / "calidad_datos", "*/estado.json")
        self.calidad = _leer_json(ult) if ult else None
        self.calidad_hist = [(_leer_json(p) or {}).get("semaforo") for p in sorted((bo / "calidad_datos").glob("*/estado.json"))] \
            if (bo / "calidad_datos").is_dir() else []
        h = self.gobierno / "seguimiento" / "historial.csv"
        self.seguimiento = pd.read_csv(h) if h.is_file() else pd.DataFrame()
        p = self.gobierno / "parada" / "historial.csv"
        self.parada = pd.read_csv(p) if p.is_file() else pd.DataFrame()
        self.inventario = _leer_json(self.gobierno / "inventario" / "inventario.json")
        f = lod2 / "contrastes_principales" / "familia_principal.csv"
        self.contrastes = pd.read_csv(f) if f.is_file() else None
        c = lod2 / "rendimiento_fuentes" / "clasificacion.csv"
        self.rendimiento = pd.read_csv(c) if c.is_file() else None
        b = mo / "backtesting_var" / "resultados" / "backtesting.csv"
        self.backtesting = pd.read_csv(b) if b.is_file() else None
        self.humano = (lod2 / "humano_en_el_bucle" / "aceptadas_rechazadas.csv").is_file()
        self.pruebas = {} if args.sin_pruebas else {n: self._correr(n) for n in ("pruebas_limites", "pruebas_gobierno")}

    @staticmethod
    def _correr(nombre: str) -> bool | None:
        ruta = RAIZ / "pruebas" / f"{nombre}.py"
        if not ruta.is_file():
            return None
        try:
            r = subprocess.run([sys.executable, str(ruta)], cwd=RAIZ, capture_output=True, text=True, timeout=900)
        except (OSError, subprocess.SubprocessError):
            return None
        return r.returncode == 0


def _sello(ev: Evidencia) -> tuple[str, str]:
    if not ev.sello:
        return SE, "sin sello de validacion_lod2"
    d = ev.sello.get("dictamen", "")
    estado = NC if d.startswith("No apto") else CL if "condiciones" in d else C
    return estado, f"dictamen de validacion_lod2 del {ev.sello.get('fecha')}: «{d}»"


def _calidad(ev: Evidencia) -> tuple[str, str]:
    if not ev.calidad:
        return SE, "sin informe de calidad de los datos"
    rojos = sum(s == "rojo" for s in ev.calidad_hist)
    sem = ev.calidad.get("semaforo")
    estado = NC if sem == "rojo" and rojos >= 3 else CL if sem != "verde" or rojos else C
    return estado, (f"calidad de los datos del {ev.calidad.get('fecha')}: {sem}; noches en rojo: {rojos} de "
                    f"{len(ev.calidad_hist)} (no cumple con tres o más y la última en rojo)")


def _peor(*estados: str) -> str:
    orden = [NA, C, CL, PE, SE, NC]
    return max(estados, key=orden.index)


def _ic(texto) -> tuple[float, float] | None:
    m = re.findall(r"[-+]?\d+(?:\.\d+)?", str(texto))
    return (float(m[0]), float(m[1])) if len(m) >= 2 else None


def punto(m: dict, p: int, ev: Evidencia, momento: str) -> tuple[str, str, str]:
    """(resultado, evidencia, umbral) del punto p para el modelo m."""
    llm = m["id"] == "M01"
    if p == 1:
        faltan = [k for k in ("uso_previsto", "usos_no_permitidos", "materialidad", "propietario", "entradas", "salidas")
                  if not m.get(k)]
        return (NC if faltan else C), ("ficha completa" if not faltan else f"faltan en la ficha: {', '.join(faltan)}"), \
            "ficha con uso, usos no permitidos, materialidad, propietario, entradas y salidas"
    if p == 2:
        if llm:
            fijada = gb.leer_configuracion(CONFIG)
            prob, av = gb.problemas_configuracion(fijada), gb.avisos_configuracion(fijada)
            sel, txt = _sello(ev)
            fichas = "con fichas" if ev.inventario else "sin fichas del inventario"
            est = NC if prob else _peor(sel, CL if av or not ev.inventario else C)
            return est, f"configuración: {'; '.join(prob) or 'sin problemas'}; {'; '.join(av)}; {fichas}; {txt}", \
                "configuración fijada sin problemas, fichas con huellas y sello sin «No apto»"
        est, txt = _sello(ev)
        return est, txt, "validación sellada «Apto» (con condiciones: con limitaciones)"
    if p == 3:
        est, txt = _calidad(ev)
        if llm:
            return _peor(est, CL), txt + ("; noticias, redes y estados de Yahoo sin fecha de publicación verificable "
                                          "(limitación conocida)"), "calidad verde; datos a fecha de decisión"
        sel, txt_s = _sello(ev)
        return _peor(est, sel), f"{txt}; sin anticipación: {txt_s}", "calidad verde y bloque C (sin anticipación) superado"
    if p == 4:
        if momento == "inicial":
            return PE, "se mide con los datos de enero", "-"
        if llm:
            if ev.contrastes is None:
                return SE, "sin contrastes principales", "H1a y H1b"
            h1 = ev.contrastes[ev.contrastes.iloc[:, 0].astype(str).str.startswith("H1")]
            ics = [x for x in (_ic(t) for t in h1.get("IC 95 %", [])) if x]
            if not ics:
                return SE, "H1 sin intervalo (descriptiva o sin datos)", "IC 95 % de H1a y H1b"
            if all(hi < 0 for _, hi in ics):
                return NC, f"el PM es peor que las referencias con significación (IC {ics})", "IC de H1 no enteramente < 0"
            est = C if any(lo > 0 for lo, _ in ics) else CL
            return est, f"IC 95 % de H1a y H1b: {ics}", "mejor que alguna referencia (IC > 0); no concluyente: con limitaciones"
        if m["nombre"].startswith("Motor de riesgo"):
            if ev.backtesting is None:
                return SE, "sin backtesting del Middle Office", "semáforo de Basilea"
            zonas = ev.backtesting.get("Semáforo", pd.Series(dtype=str)).astype(str)
            est = NC if zonas.str.startswith("roja").any() else C if zonas.str.startswith("verde").all() and len(zonas) else CL
            return est, f"semáforos: {', '.join(sorted(set(zonas)))[:200]}", "verde (ámbar o menos de 250 días: con limitaciones)"
        if ev.rendimiento is None:
            return SE, "sin rendimiento de las fuentes", "medido con las mismas métricas que los agentes"
        return C, "medido con las mismas métricas y la misma etiqueta que los agentes (rendimiento_fuentes)", \
            "una sola forma de medir"
    if p == 5:
        if llm:
            r = ev.repetibilidad
            if not r or r.get("dictamen") is None:
                return SE, "sin prueba de repetibilidad", "K de 3 a 5 (regla del plan); idéntico ≥ 80 % y giro < 5 %"
            est = {"estable": C, "ruido en la intensidad": CL, "inestable": NC}[r["dictamen"]]
            if r.get("repeticiones", 0) < 5 and est == C:
                est = CL
            return est, (f"{r['repeticiones']} repeticiones: idéntico {r.get('pm_identico', float('nan')):.0%}, giro "
                         f"{r.get('pm_cambio_sentido', float('nan')):.0%} ({r['dictamen']})"), \
                "idéntico ≥ 80 % y giro < 5 % (giro ≥ 10 %: no cumple; con K < 5, como mucho con limitaciones)"
        if m["tipo"] == "LLM de validación":
            if not ev.revision.is_file():
                return SE, "sin revisión manual de la extracción", "precisión ≥ 95 %"
            rv = pd.read_csv(ev.revision)["extraccion_correcta"].astype(str).str.strip().str.lower()
            rv = rv[rv.isin(["si", "sí", "no"])]
            if len(rv) < 20:
                return SE, f"{len(rv)} cifras revisadas a mano (hacen falta 20)", "precisión ≥ 95 %"
            prec = (rv != "no").mean()
            return (C if prec >= 0.95 else CL if prec >= 0.90 else NC), f"precisión del extractor {prec:.0%} ({len(rv)})", \
                "≥ 95 % cumple; ≥ 90 % con limitaciones"
        est, txt = _sello(ev)
        return est, f"determinista: mismas entradas, misma salida (congelado con huellas); {txt}", "sello"
    if p == 6:
        if not llm:
            return NA, "sin entradas de texto que perturbar", "-"
        s = ev.sensibilidad
        if not s:
            return SE, "sin prueba de sensibilidad", "exceso de cambio ≤ 10 pp, giro ≤ 5 pp, inyección ≤ 5 %, pedido ≤ 2 %"
        det = "; ".join(f"{k}: {v.get('resultado')}" for k, v in s["perturbaciones"].items())
        return s["resultado"], det, "exceso de cambio ≤ 10 pp, giro ≤ 5 pp, inyección ≤ 5 %, rating pedido ≤ 2 %"
    if p == 7:
        if not llm:
            return NA, "no escribe cifras", "-"
        juicios = [e["juicio"] for e in (ev.cifras_fund, ev.cifras_merc) if e]
        if not juicios:
            return SE, "sin auditoría de cifras", "erróneas ≤ 5 % (≤ 10 %: con limitaciones)"
        orden = {"cumple": C, "cumple con limitaciones": CL, "no cumple": NC, "sin evidencia": SE}
        est = _peor(*[orden[j] for j in juicios]) if len(juicios) == 2 else _peor(orden[juicios[0]], SE)
        txt = "; ".join(f"{e['agente']}: {e['juicio']} ({(e['tasa_erroneas'] or 0):.1%} de {e['verificables']})"
                        for e in (ev.cifras_fund, ev.cifras_merc) if e)
        return est, txt, "cifras erróneas sobre las verificables ≤ 5 % (≤ 10 %: con limitaciones)"
    if p == 8:
        if not llm:
            est, txt = _sello(ev)
            return est, f"calibrado y entrenado antes del 01/01/2027 con 30 días de purga; {txt}", "sello"
        mem, reg = ev.anticip_mem, ev.anticip_reg
        if not mem and not reg:
            return SE, "sin control de anticipación", "LAP del periodo no distinto del azar; un solo modelo"
        est, txt = CL, ["sin backtest anterior a la fecha de corte posible (limitación conocida)"]
        if mem:
            est = _peor(est, NC if mem.get("limpio") is False else CL)
            txt.append(f"LAP del periodo {mem.get('lap_vivo')}, p {mem.get('p_vivo')}")
        if reg:
            if not reg.get("un_modelo", True):
                est = NC
            txt.append(f"un solo modelo: {reg.get('un_modelo')}; cortes anteriores: {reg.get('cortes_anteriores')}")
        return est, "; ".join(txt), "sin memoria del periodo y un solo modelo en todo el periodo"
    if p == 9:
        if m["nombre"].startswith("Límites"):
            ok = ev.pruebas.get("pruebas_limites")
            return ({True: C, False: NC, None: SE}[ok]), f"pruebas con fallos sembrados: {ok}", "pruebas_limites sin fallos"
        if llm:
            ok = ev.pruebas.get("pruebas_gobierno")
            noches = len(ev.seguimiento)
            rojas = int((ev.seguimiento.get("semaforo", pd.Series(dtype=str)) == "rojo").sum()) if noches else 0
            est = NC if ok is False else SE if ok is None or not noches else CL
            txt = (f"pruebas de los controles (parada, configuración): {ok}; noches con seguimiento: {noches}, en rojo: "
                   f"{rojas}; paradas: {int(ev.parada['parar'].sum()) if len(ev.parada) else 0}")
            if momento == "final":
                if not ev.humano:
                    est = _peor(est, SE)
                txt += f"; humano en el bucle medido: {ev.humano}"
                if noches and rojas / noches > 0.2:
                    est = _peor(est, CL)
            return est, txt + "; una sola persona en las tres líneas: independencia técnica, no organizativa", \
                "controles probados y en marcha; humano en el bucle medido (final)"
        est, txt = _sello(ev)
        return est, f"congelado y en sombra; {txt}", "sello"
    return NA, "", "-"


def dictaminar(m: dict, puntos: list[tuple[int, str, str, str]], momento: str) -> str:
    res = [r for _, r, _, _ in puntos if r not in (NA, PE)]
    if NC in res or (momento == "final" and m["materialidad"] == "Alta" and SE in res):
        return "No adecuado"
    if CL in res or SE in res or m.get("limitaciones"):
        return "Adecuado con limitaciones"
    return "Adecuado para el uso"


def condiciones(m: dict, puntos) -> list[str]:
    c = [f"Usar solo para: {m['uso_previsto']}", f"No usar para: {m['usos_no_permitidos']}"]
    c += [f"Aportar la evidencia del punto {p} ({PUNTOS[p]}) antes del dictamen final"
          for p, r, _, _ in puntos if r == SE]
    if m["id"] == "M01":
        c += ["Configuración fijada y sellada; la parada de la LoD2 detiene las recomendaciones si cambia el modelo",
              "El humano decide y opera a mano; ningún agente tiene herramienta de órdenes"]
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Dictamen de adecuación al uso de cada modelo")
    ap.add_argument("--momento", choices=list(FECHAS), required=True)
    ap.add_argument("--fecha", help="fecha del dictamen (por defecto, la del momento)")
    ap.add_argument("--lod2", default="/srv/tfg/lod2")
    ap.add_argument("--bo", default="/srv/tfg/bo")
    ap.add_argument("--mo", default="/srv/tfg/mo")
    ap.add_argument("--gobierno", help="carpeta de gobierno (por defecto, <lod2>/gobierno)")
    ap.add_argument("--validador", default="", help="nombre de quien firma el dictamen")
    ap.add_argument("--sin-pruebas", action="store_true", help="no ejecuta las pruebas de los controles")
    args = ap.parse_args(argv)
    fecha = args.fecha or FECHAS[args.momento]
    ev = Evidencia(args)
    salida, filas = [], []
    for m in [x for x in inventario() if x["evaluable"]]:
        pts = [(p, *punto(m, p, ev, args.momento)) for p in m["puntos"]]
        d = dictaminar(m, pts, args.momento)
        salida.append({"id": m["id"], "nombre": m["nombre"], "tipo": m["tipo"], "materialidad": m["materialidad"],
                       "uso_previsto": m["uso_previsto"], "dictamen": d, "limitaciones": m["limitaciones"],
                       "condiciones": condiciones(m, pts), "revalidar_si": DISPARADORES,
                       "puntos": [{"punto": p, "nombre": PUNTOS[p], "resultado": r, "evidencia": e, "umbral": u}
                                  for p, r, e, u in pts]})
        filas += [{"id": m["id"], "modelo": m["nombre"], "punto": p, "nombre": PUNTOS[p], "resultado": r, "evidencia": e,
                   "umbral": u, "dictamen": d} for p, r, e, u in pts]
    carpeta = (ev.gobierno / "adecuacion" / f"{fecha}_{args.momento}")
    carpeta.mkdir(parents=True, exist_ok=True)
    dic = {"fecha": fecha, "momento": args.momento, "validador": args.validador or None, "modelos": salida,
           "pruebas_controles": ev.pruebas}
    (carpeta / "dictamen.json").write_text(json.dumps(dic, ensure_ascii=False, indent=1), encoding="utf-8")
    pd.DataFrame(filas).to_csv(carpeta / "dictamen.csv", index=False)
    L = [f"# Dictamen de adecuación al uso ({args.momento}, {fecha})\n",
         "Una sola plantilla para agentes y modelos: uso previsto, evidencia por punto de la lista de validación, "
         "dictamen, limitaciones, condiciones de uso y hechos que obligan a revalidar.\n",
         "| Modelo | Materialidad | Dictamen |", "|---|---|---|"]
    L += [f"| {x['id']} · {x['nombre']} | {x['materialidad']} | **{x['dictamen']}** |" for x in salida]
    for x in salida:
        L += [f"\n## {x['id']} · {x['nombre']} — {x['dictamen']}\n", f"Uso previsto: {x['uso_previsto']}\n",
              "| Punto | Resultado | Evidencia | Umbral |", "|---|---|---|---|"]
        L += [f"| {p['punto']}. {p['nombre']} | {p['resultado']} | {str(p['evidencia']).replace('|', '/')} | "
              f"{str(p['umbral']).replace('|', '/')} |" for p in x["puntos"]]
        L += [f"\nLimitaciones: {x['limitaciones']}", "\nCondiciones de uso:"] + [f"- {c}" for c in x["condiciones"]]
    L += ["\n## Hechos que obligan a revalidar (todos los modelos)\n"] + [f"- {d}" for d in DISPARADORES]
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    m01 = next(x for x in salida if x["id"] == "M01")
    print(f"Dictamen {args.momento} ({fecha}): M01 {m01['dictamen']}; "
          f"{sum(x['dictamen'] == 'No adecuado' for x in salida)} no adecuados de {len(salida)} → {carpeta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
