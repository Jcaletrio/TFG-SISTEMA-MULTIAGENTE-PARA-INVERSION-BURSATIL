"""
Seguimiento continuo de los modelos: indicadores de cada noche con semáforo verde, ámbar o rojo.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2); los umbrales están en UMBRALES y se sellan con el repositorio
Cuándo corre: cada mañana de martes a sábado, en tfg-lod2-comprobar, después de inventario_modelos.py comprobar y antes de parada.py
Lee: configuración fijada de los agentes, registros de llamadas, comprobación del inventario, sello de la LoD2,
  calidad de los datos del Back Office, copia de precios; en sombra, además, el backtesting del Middle Office y los
  disparos de los límites
Escribe: gobierno/seguimiento/visible/AAAA-MM-DD.{json,md}, gobierno/seguimiento/historial.csv (lo operativo, que
  puede ver el humano) y gobierno/seguimiento/sombra/AAAA-MM-DD.{json,md} (rendimiento: solo la LoD2 hasta febrero)

Visible (operativo, sin ninguna cifra de rendimiento, H4):
  ejecuciones completas · errores de la API · ratings ilegibles · coste y tokens por decisión · latencia ·
  modelo y ajustes frente a la ficha (y huellas de los roles) · sello · calidad de los datos ·
  PSI de los ratings del PM y de las entradas (tokens que lee cada ejecución) frente a la prueba de diciembre.
Sombra (no se abre hasta febrero): recompensa de Trading-R1 y acierto direccional móviles del PM con las decisiones
  ya resueltas · semáforo de Basilea y excepciones del VaR de las carteras de los agentes · disparos de los límites.

Cada indicador dice si es motivo de parada. Solo lo son los que significan que el modelo que corre no es el validado
(modelo o ajustes distintos de la ficha, huellas de los roles cambiadas, sello roto); los fallos operativos (errores
de la API, ejecuciones que faltan, datos con incidencias, deriva) no paran: se ven, se anotan y se investigan.
Con pocas decisiones el PSI sale alto por azar, así que su semáforo exige PSI por encima del umbral y p pequeño
(permutación, tfg.comun.estadistica.contraste_psi).

Uso:
  python -m tfg.lod2_validacion.gobierno.seguimiento_modelos --carpeta /srv/tfg/lod2/gobierno \\
      --llamadas /srv/tfg/fo/.tradingagents/llamadas --sello /srv/tfg/lod2/validacion_lod2/sello.json \\
      --tradingagents /srv/tfg/tradingagents --calidad /srv/tfg/bo/calidad_datos --precios /srv/tfg/bo/libro_carteras/precios \\
      --backtesting /srv/tfg/mo/backtesting_var/resultados --limites /srv/tfg/fo/limites
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import tfg.comun.estadistica as es
import tfg.comun.etiquetado as et
import tfg.comun.gobierno as gb
import tfg.comun.universo as un
from tfg.comun.escala import CINCO
from tfg.lod1_back_office.calidad_datos import leer_copia

CONFIG = gb.CONFIG_AGENTES
REFERENCIA = ("2026-12-28", "2026-12-31")         # prueba en vivo de diciembre: referencia de la deriva
UMBRALES = {
    "ejecuciones": (1.0, 0.8),          # verde si completas/esperadas ≥ 1; ámbar ≥ 0,8; rojo por debajo
    "errores_api": (0.0, 0.05),         # verde 0; ámbar ≤ 5 % de las llamadas
    "ilegibles": (0.0, 0.10),           # verde 0; ámbar ≤ 10 % de las ejecuciones
    "coste": (1.0, 1.5),                # veces el presupuesto por decisión
    "latencia_p95": (1800.0, 3600.0),   # segundos por ejecución
    "psi": (0.10, 0.25),                # PSI: ámbar > 0,10 con p < 0,05; rojo > 0,25 con p < 0,01
    "ventana_psi": 5,                   # sesiones recientes frente a la referencia
    "ventana_sombra": 10,               # sesiones de decisiones resueltas en la sombra
    "minimo_sombra": 20,                # decisiones resueltas mínimas para dar semáforo
}
ORDEN = {"verde": 0, "gris": 0, "ámbar": 1, "rojo": 2}


def _ind(nombre: str, valor, semaforo: str, detalle: str = "", parada: bool = False) -> dict:
    return {"indicador": nombre, "valor": valor, "semaforo": semaforo, "detalle": detalle, "parada": bool(parada)}


def _escala(x: float, verde: float, ambar: float, mayor_es_mejor: bool = False) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "gris"
    if mayor_es_mejor:
        return "verde" if x >= verde else "ámbar" if x >= ambar else "rojo"
    return "verde" if x <= verde else "ámbar" if x <= ambar else "rojo"


def _clase(r) -> str | None:
    return CINCO.get(str(r).strip().lower()) if r is not None and not (isinstance(r, float) and np.isnan(r)) else None


def operativos(noche: pd.DataFrame, fijada: dict, esperadas: int) -> list[dict]:
    out = []
    completas = int(noche["completa"].sum()) if len(noche) else 0
    out.append(_ind("Ejecuciones completas", f"{completas}/{esperadas}",
                    _escala(completas / esperadas if esperadas else np.nan, *UMBRALES["ejecuciones"], mayor_es_mejor=True),
                    "un archivo sin línea final es una ejecución cortada"))
    llamadas = int(noche["llamadas"].sum()) if len(noche) else 0
    errores = int(noche["errores"].sum()) if len(noche) else 0
    tasa = errores / llamadas if llamadas else (np.nan if not len(noche) else 0.0)
    tipos = ",".join(sorted({t for x in noche.get("tipos_error", pd.Series(dtype=str)).fillna("") for t in x.split(",") if t}))
    out.append(_ind("Errores de la API", f"{errores} de {llamadas} llamadas", _escala(tasa, *UMBRALES["errores_api"]),
                    tipos))
    hechas = noche[noche["completa"]] if len(noche) else noche
    ileg = (hechas["rating"].map(_clase).isna().mean() if len(hechas) else np.nan)
    out.append(_ind("Ratings ilegibles", "-" if np.isnan(ileg) else f"{ileg:.0%}", _escala(ileg, *UMBRALES["ilegibles"]),
                    "rating final fuera de los cinco niveles"))
    tok = (hechas["tokens_entrada"] + hechas["tokens_salida"]).mean() if len(hechas) else np.nan
    costes = [gb.coste(f, fijada) for _, f in hechas.iterrows()]
    costes = [c for c in costes if c is not None]
    try:
        presupuesto = float(fijada.get("TFG_PRESUPUESTO_DECISION") or "nan")
    except ValueError:
        presupuesto = np.nan
    if costes:
        c = float(np.mean(costes))
        sem = "gris" if np.isnan(presupuesto) else _escala(c / presupuesto, *UMBRALES["coste"])
        out.append(_ind("Coste por decisión", f"{c:.2f} $ ({tok:,.0f} tokens)", sem,
                        "" if not np.isnan(presupuesto) else "sin presupuesto fijado: sin semáforo"))
    else:
        out.append(_ind("Coste por decisión", "-" if np.isnan(tok) else f"{tok:,.0f} tokens", "gris",
                        "sin precios por millón de tokens en la configuración"))
    seg = hechas["segundos"].dropna().astype(float) if len(hechas) else pd.Series(dtype=float)
    p95 = float(np.quantile(seg, 0.95)) if len(seg) else np.nan
    out.append(_ind("Latencia (p95)", "-" if np.isnan(p95) else f"{p95:.0f} s", _escala(p95, *UMBRALES["latencia_p95"])))
    return out


def fidelidad_modelo(comprobacion: dict | None, problemas_config: list[str]) -> dict:
    difs = [f"configuración: {p}" for p in problemas_config]
    if comprobacion is not None:
        difs = comprobacion["configuracion"] + comprobacion["huellas"] + comprobacion["registro"] + difs
    elif not difs:
        return _ind("Modelo y ajustes frente a la ficha", "sin comprobar", "ámbar",
                    "no hay comprobación del inventario de esta noche")
    return _ind("Modelo y ajustes frente a la ficha", "coincide" if not difs else f"{len(difs)} diferencias",
                "verde" if not difs else "rojo", "; ".join(difs[:6]), parada=bool(difs))


def estado_sello(sello: Path | None, tradingagents: str | None, congelado: str | None) -> dict:
    if sello is None:
        return _ind("Sello de la LoD2", "sin comprobar", "ámbar", "no se indicó el sello")
    from tfg.lod2_validacion.riesgo_y_modelos.validacion_lod2 import CONGELADO_MODELOS, diferencias_sello
    d = diferencias_sello(sello, tradingagents, Path(congelado) if congelado else CONGELADO_MODELOS)
    if d["sin_sello"]:
        return _ind("Sello de la LoD2", "no hay sello", "ámbar", f"falta {sello}")
    roto = d["cambiados"] + d["nuevos"]
    return _ind("Sello de la LoD2", "intacto" if not roto else f"{len(roto)} archivos distintos",
                "verde" if not roto else "rojo", "; ".join(roto[:6]), parada=bool(roto))


def estado_calidad(carpeta: Path | None, dia: str) -> dict:
    if carpeta is None or not Path(carpeta).is_dir():
        return _ind("Calidad de los datos", "sin informe", "gris")
    dias = sorted(p for p in Path(carpeta).iterdir() if p.is_dir() and p.name <= dia and (p / "estado.json").is_file())
    if not dias:
        return _ind("Calidad de los datos", "sin informe", "gris")
    e = json.loads((dias[-1] / "estado.json").read_text(encoding="utf-8"))
    sem = {"verde": "verde", "ámbar": "ámbar", "rojo": "rojo"}.get(e.get("semaforo"), "gris")
    return _ind("Calidad de los datos", f"{e.get('semaforo')} ({dias[-1].name})", sem,
                f"incidencias altas {e.get('incidencias_alta', 0)}, medias {e.get('incidencias_media', 0)}")


def deriva(ref: pd.DataFrame, act: pd.DataFrame, rng) -> list[dict]:
    out = []
    lim_a, lim_r = UMBRALES["psi"]
    for nombre, col, clases in [("PSI de los ratings del PM", "clase", et.CLASES),
                                ("PSI de las entradas (tokens por ejecución)", "tokens_entrada", None)]:
        if ref.empty or act.empty:
            out.append(_ind(nombre, "-", "gris", "sin referencia o sin ejecuciones recientes"))
            continue
        c = es.contraste_psi(ref[col], act[col], rng, clases=clases, n=999)
        if np.isnan(c["psi"]):
            out.append(_ind(nombre, "-", "gris"))
            continue
        sem = ("rojo" if c["psi"] > lim_r and c["p"] < 0.01 else "ámbar" if c["psi"] > lim_a and c["p"] < 0.05 else "verde")
        out.append(_ind(nombre, f"{c['psi']:.2f} (p = {c['p']:.3f})", sem,
                        f"{c['n_act']} ejecuciones recientes frente a {c['n_ref']} de referencia"))
    return out


def sombra(todas: pd.DataFrame, precios: dict, backtesting: Path | None, limites: Path | None, dia: str) -> list[dict]:
    out = []
    dec = todas[todas["completa"]].assign(clase=lambda d: d["rating"].map(_clase))
    dec = dec.dropna(subset=["clase"]).drop_duplicates(["valor", "fecha"], keep="last")
    if precios and len(dec):
        lab = et.etiquetas(dec[["valor", "fecha"]], precios, un.INICIO)
        d = dec.merge(lab, on=["valor", "fecha"], how="left")
        d = d[d["etiqueta"].isin(et.CLASES) & (d["conocida_en"] <= pd.Timestamp(dia))]
        sesiones = sorted(d["fecha"].unique())[-UMBRALES["ventana_sombra"]:]
        d = d[d["fecha"].isin(sesiones)]
        if len(d) >= UMBRALES["minimo_sombra"]:
            r = et.resumen(list(d["clase"]), list(d["etiqueta"]))
            con_sentido = d[d["clase"].map(lambda c: c in ("SB", "B", "S", "SS"))]
            aciertos = sum(1 for p, q in zip(con_sentido["clase"], con_sentido["etiqueta"])
                           if (p in ("SB", "B") and q in ("SB", "B")) or (p in ("S", "SS") and q in ("S", "SS")))
            p_peor = stats.binomtest(aciertos, len(con_sentido), 0.5, alternative="less").pvalue if len(con_sentido) else np.nan
            sem = ("rojo" if r["recompensa_normalizada"] < 0 and p_peor < 0.05 else
                   "ámbar" if r["recompensa_normalizada"] < 0 else "verde")
            out.append(_ind("Recompensa de Trading-R1 del PM (móvil)",
                            f"{r['recompensa_media']:+.3f} (azar {r['recompensa_azar']:+.3f}, normalizada "
                            f"{r['recompensa_normalizada']:+.3f})", sem,
                            f"{r['n']} decisiones resueltas de las últimas {len(sesiones)} sesiones; acierto direccional "
                            f"{r['acierto_direccional']:.0%} (p de ser peor que el azar = {p_peor:.3f})"))
        else:
            out.append(_ind("Recompensa de Trading-R1 del PM (móvil)", f"{len(d)} resueltas", "gris",
                            f"hacen falta {UMBRALES['minimo_sombra']} decisiones con etiqueta conocida"))
    else:
        out.append(_ind("Recompensa de Trading-R1 del PM (móvil)", "-", "gris", "sin precios o sin decisiones"))
    bt = Path(backtesting) / "backtesting.csv" if backtesting else None
    if bt is not None and bt.is_file():
        b = pd.read_csv(bt)
        if not {"Método", "P&L", "Cartera"} <= set(b.columns):
            b = b.iloc[0:0].assign(**{"Método": [], "P&L": [], "Cartera": []})
        b = b[(b["Método"] == "histórico") & (b["P&L"] == "hipotético") & b["Cartera"].astype(str).str.startswith(("Agentes", "Híbrida"))]
        for _, f in b.iterrows():
            zona = str(f.get("Semáforo", ""))
            sem = "rojo" if zona.startswith("roja") else "ámbar" if zona.startswith("ámbar") else \
                "verde" if zona.startswith("verde") else "gris"
            kup = f.get("Kupiec 99 %")
            out.append(_ind(f"VaR 99 % · {f['Cartera']}", f"{f.get('Exc. 99 %')} excepciones en {f.get('Días')} días",
                            sem if sem != "gris" else ("ámbar" if isinstance(kup, (int, float)) and kup < 0.05 else "gris"),
                            f"semáforo de Basilea: {zona}; Kupiec 99 %: {kup}"))
    else:
        out.append(_ind("VaR de las carteras de los agentes", "-", "gris", "sin backtesting del Middle Office"))
    dp = Path(limites) / "cortacircuitos" / "disparos.csv" if limites else None
    if dp is not None and dp.is_file():
        ev = pd.read_csv(dp, parse_dates=["fecha"])
        ev = ev[ev["fecha"] <= pd.Timestamp(dia)]
        out.append(_ind("Disparos de los límites (en sombra)", f"{len(ev)} en el periodo",
                        "ámbar" if len(ev) else "verde",
                        "; ".join(f"{r.fecha:%d/%m} {r.regla}" for r in ev.tail(5).itertuples())))
    return out


def _md(titulo: str, inds: list[dict], global_: str) -> str:
    L = [f"# {titulo}\n", f"Semáforo global: **{global_}**\n", "| Indicador | Valor | Semáforo | Parada | Detalle |",
         "|---|---|---|---|---|"]
    L += [f"| {i['indicador']} | {i['valor']} | {i['semaforo']} | {'sí' if i['parada'] else 'no'} | "
          f"{str(i['detalle']).replace('|', '/')} |" for i in inds]
    return "\n".join(L) + "\n"


def peor(inds: list[dict]) -> str:
    return max((i["semaforo"] for i in inds), key=lambda s: ORDEN.get(s, 0), default="gris")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Seguimiento nocturno de los modelos")
    ap.add_argument("--carpeta", default="gobierno")
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--llamadas", required=True, help="carpeta de los registros de llamadas")
    ap.add_argument("--fecha", help="sesión que se revisa (por defecto, la última con registros hasta hoy)")
    ap.add_argument("--esperadas", type=int, default=len(un.VALORES), help="ejecuciones esperadas por sesión")
    ap.add_argument("--sello", help="sello.json de validacion_lod2")
    ap.add_argument("--tradingagents")
    ap.add_argument("--congelado")
    ap.add_argument("--calidad", help="carpeta de calidad_datos del Back Office")
    ap.add_argument("--precios", help="copia de precios del Back Office (una carpeta por día) para la sombra")
    ap.add_argument("--backtesting", help="resultados de backtesting_var (sombra)")
    ap.add_argument("--limites", help="carpeta de limites del Front Office (sombra)")
    ap.add_argument("--referencia", default=",".join(REFERENCIA), help="desde,hasta de la referencia de la deriva")
    ap.add_argument("--semilla", type=int, default=20261222)
    args = ap.parse_args(argv)
    rng = np.random.default_rng(args.semilla)
    fijada = gb.leer_configuracion(args.config)
    todas = gb.leer_llamadas(args.llamadas, hasta=args.fecha or date.today().isoformat())
    if todas.empty:
        dia = args.fecha or date.today().isoformat()
        todas = pd.DataFrame(columns=["fecha", "valor", "completa", "rating", "llamadas", "respuestas", "errores",
                                      "tipos_error", "tokens_entrada", "tokens_salida", "modelos", "segundos", "ajustes",
                                      "temperaturas"])
    else:
        dia = args.fecha or pd.Timestamp(todas["fecha"].max()).date().isoformat()
    todas["fecha"] = pd.to_datetime(todas["fecha"])
    todas["completa"] = todas["completa"].astype(bool)
    noche = todas[todas["fecha"] == pd.Timestamp(dia)]
    ruta_comp = Path(args.carpeta) / "inventario" / "comprobaciones" / f"{dia}.json"
    comp = json.loads(ruta_comp.read_text(encoding="utf-8")) if ruta_comp.is_file() else None

    visibles = operativos(noche, fijada, args.esperadas)
    visibles.append(fidelidad_modelo(comp, gb.problemas_configuracion(fijada)))
    visibles.append(estado_sello(Path(args.sello) if args.sello else None, args.tradingagents, args.congelado))
    visibles.append(estado_calidad(Path(args.calidad) if args.calidad else None, dia))
    r0, r1 = [pd.Timestamp(x) for x in args.referencia.split(",")]
    hechas = todas[todas["completa"]].assign(clase=lambda d: d["rating"].map(_clase))
    ref = hechas[(hechas["fecha"] >= r0) & (hechas["fecha"] <= r1)]
    recientes = sorted(d for d in hechas["fecha"].unique() if d > r1 and d <= pd.Timestamp(dia))[-UMBRALES["ventana_psi"]:]
    visibles += deriva(ref, hechas[hechas["fecha"].isin(recientes)], rng)

    precios = {}
    if args.precios and Path(args.precios).is_dir():
        copias = sorted(p for p in Path(args.precios).iterdir() if p.is_dir() and p.name <= date.today().isoformat())
        if copias:
            precios = {k: v.dropna() for k, v in leer_copia(copias[-1]).items() if k in un.VALORES}
    sombras = sombra(todas, precios, Path(args.backtesting) if args.backtesting else None,
                     Path(args.limites) if args.limites else None, dia)

    base = Path(args.carpeta) / "seguimiento"
    for parte, inds, titulo in [("visible", visibles, f"Seguimiento de los modelos · {dia} (operativo)"),
                                ("sombra", sombras, f"Seguimiento de los modelos · {dia} (sombra: no se abre hasta febrero)")]:
        (base / parte).mkdir(parents=True, exist_ok=True)
        g = peor(inds)
        (base / parte / f"{dia}.json").write_text(json.dumps({"fecha": dia, "semaforo": g, "indicadores": inds},
                                                             ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        (base / parte / f"{dia}.md").write_text(_md(titulo, inds, g), encoding="utf-8")
    hist = base / "historial.csv"
    fila = pd.DataFrame([{"fecha": dia, "semaforo": peor(visibles), "parada": any(i["parada"] for i in visibles),
                          **{i["indicador"]: i["semaforo"] for i in visibles}}])
    previo = pd.read_csv(hist) if hist.is_file() else pd.DataFrame()
    if len(previo):
        previo = previo[previo["fecha"].astype(str) != dia]
    pd.concat([previo, fila], ignore_index=True).to_csv(hist, index=False)
    print(f"Seguimiento {dia}: operativo {peor(visibles)} · motivos de parada: "
          f"{sum(i['parada'] for i in visibles)} → {base}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
