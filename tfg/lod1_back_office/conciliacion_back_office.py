#!/usr/bin/env python3
"""
conciliacion_back_office.py — Conciliación diaria del Back Office con Trade Republic (primera línea).

Oficina: Back Office · Línea: primera línea (LoD1)
Propietario: Back Office (tfg-bo)
Cuándo corre: cada noche laborable, después de la instantánea de Trade Republic de las 23:05 (tfg-bo-conciliacion),
  y al cierre del periodo
Lee: tr_lectura/<instantánea>/, diario de decisiones del humano, precios (opcional)
Escribe: conciliacion/ (informe de excepciones C0–C6, C3b y C3c; sin rendimiento)

Compara dos instantáneas de tr_lectura.py entre sí y con tu diario de decisiones. No se conecta a
Trade Republic, no lee credenciales y no muestra rentabilidades ni riesgo, para no contaminar H4
durante enero.

Controles
  C0 Integridad      las huellas SHA-256 de cada instantánea cuadran con sus ficheros y con el libro
                     tr_lectura/huellas.csv (nadie ha retocado una instantánea).
  C1 Posiciones      títulos anteriores + compras − ventas (+ splits y traspasos) = títulos actuales.
  C2 Efectivo        efectivo anterior + importes netos de todos los movimientos = efectivo actual.
  C3 Diario          cada compra o venta tuya de un valor del universo tiene en el diario una decisión
                     del mismo sentido, anotada ese día o hasta --max-sesiones antes. Una decisión
                     anotada DESPUÉS de ejecutar es la señal de que el diario se ha rellenado a
                     posteriori (sesgo de anticipación): gravedad alta.
  C3b Rating del PM  (opcional, --casos o --logs) el rating del PM que anotaste en el diario (rating_pm)
                     es el que registraron los agentes para ese valor y ese día: si no, anotaste otro día
                     u otro valor (gravedad media). Sin columna rating_pm, no se hace.
  C3c Motivo        cada decisión del diario con acción (aprueba, modifica o rechaza) lleva motivo, también
                     las que aprueban: sin motivo no queda prueba de que se revisó la propuesta (gravedad
                     media; un día con muchas aprobaciones sin motivo y a la misma hora lo ve la LoD3).
  C4 Costes          comisión real por orden frente a la del plan (1 €).
  C5 Coste implícito (opcional, --precios) precio de ejecución frente al último cierre anterior en
                     euros, el precio de la decisión porque los agentes deciden tras el cierre.
                     Exploratorio: con pocas órdenes mezcla coste y movimiento del mercado.
  C6 Órdenes abiertas y posiciones fuera del universo (informativo).

El diario usa la escala del Portfolio Manager (Buy, Overweight, Hold, Underweight, Sell) y se lee
con tfg.comun.escala.leer_humano, igual que en H4 (plantilla: plantillas/diario_decisiones.csv).

Uso
  python -m tfg.lod1_back_office.conciliacion_back_office --humano humano.csv
  python -m tfg.lod1_back_office.conciliacion_back_office --instantanea tr_lectura/2027-01-08_2115Z --anterior tr_lectura/2027-01-07_2115Z \\
      --humano humano.csv --inicio 2027-01-01 --fin 2027-01-31 [--precios --csv precios]
Salida: conciliacion/<instantánea>/ con roturas.csv, ejecuciones_vs_diario.csv, costes.csv, informe.md
y huellas.sha256. Código de salida 1 si hay alguna rotura de gravedad alta.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

import tfg.comun.universo as un
from tfg.comun.escala import _codigo, leer_humano, SENTIDO
from tfg.comun.registro import cargar_decisiones


VERSION = "1.0"
DELTA_TITULOS = {"Buy": 1, "Sell": -1, "Split": 1, "Transfer (Inbound)": 1, "Transfer (Outbound)": -1}
SOCIETARIAS = {"Spinoff", "Swap"}
ORDEN_GRAVEDAD = {"Alta": 0, "Media": 1, "Baja": 2, "Informativa": 3}
ZONA = "Europe/Madrid"


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def cargar(carpeta: Path) -> dict:
    if not (carpeta / "meta.json").is_file():
        sys.exit(f"{carpeta} no es una instantánea de tr_lectura.py")
    meta = json.loads((carpeta / "meta.json").read_text(encoding="utf-8"))
    cartera = pd.read_csv(carpeta / "cartera_real.csv", dtype={"isin": str}, keep_default_na=False,
                          na_values={"cantidad": [""], "precio_medio_eur": [""]})
    movs = pd.read_csv(carpeta / "movimientos.csv", dtype={"isin": str, "nota": str}, keep_default_na=False,
                       na_values={c: [""] for c in ("titulos", "importe_eur", "comision_eur",
                                                    "impuestos_eur", "precio_bruto_eur")})
    movs["momento_utc"] = pd.to_datetime(movs["momento_utc"], utc=True)
    movs["fecha_madrid"] = pd.to_datetime(movs["fecha_madrid"])
    movs["automatico"] = movs["automatico"].astype(str).str.lower() == "true"
    movs["en_universo"] = movs["en_universo"].astype(str).str.lower() == "true"
    cartera["en_universo"] = cartera["en_universo"].astype(str).str.lower() == "true"
    ordenes = pd.read_csv(carpeta / "ordenes_abiertas.csv", dtype=str, keep_default_na=False)
    return {"carpeta": carpeta, "meta": meta, "momento": pd.Timestamp(meta["momento_utc"]),
            "cartera": cartera, "movs": movs, "ordenes": ordenes}


def rotura(control, gravedad, detalle, valor="", isin="", esperado=np.nan, observado=np.nan) -> dict:
    dif = observado - esperado if not (pd.isna(esperado) or pd.isna(observado)) else np.nan
    return {"control": control, "gravedad": gravedad, "valor": valor, "isin": isin, "esperado": esperado,
            "observado": observado, "diferencia": dif, "detalle": detalle}


# ---------------------------------------------------------------------------
# Controles
# ---------------------------------------------------------------------------

def c0_integridad(ins: dict) -> list[dict]:
    carpeta, filas = ins["carpeta"], []
    lineas = (carpeta / "huellas.sha256").read_text().splitlines() if (carpeta / "huellas.sha256").is_file() else []
    if not lineas:
        return [rotura("C0 Integridad", "Alta", f"{carpeta.name}: falta huellas.sha256")]
    for ln in lineas:
        h, nombre = ln.split("  ", 1)
        ruta = carpeta / nombre
        if not ruta.is_file() or sha256(ruta) != h:
            filas.append(rotura("C0 Integridad", "Alta", f"{carpeta.name}/{nombre} no cuadra con su huella"))
    libro = carpeta.parent / "huellas.csv"
    if libro.is_file():
        l = pd.read_csv(libro, dtype=str)
        l = l[l["instantanea"] == carpeta.name]
        propias = dict(ln.split("  ", 1)[::-1] for ln in lineas)
        for r in l.itertuples():
            if r.archivo != "huellas.sha256" and propias.get(r.archivo) != r.sha256:
                filas.append(rotura("C0 Integridad", "Alta", f"{carpeta.name}/{r.archivo}: el libro de huellas no cuadra"))
        if l.empty:
            filas.append(rotura("C0 Integridad", "Media", f"{carpeta.name} no figura en el libro de huellas"))
    else:
        filas.append(rotura("C0 Integridad", "Media", "no existe tr_lectura/huellas.csv"))
    sin_huella = {p.relative_to(carpeta).as_posix() for p in carpeta.rglob("*") if p.is_file()} \
        - {ln.split("  ", 1)[1] for ln in lineas} - {"huellas.sha256"}
    for nombre in sorted(sin_huella):
        filas.append(rotura("C0 Integridad", "Media", f"{carpeta.name}/{nombre} se añadió después de sellar"))
    return filas


def _titulos(cartera: pd.DataFrame) -> pd.Series:
    c = cartera[~cartera["valor"].astype(str).str.startswith("EFECTIVO")]
    return c.groupby("isin")["cantidad"].sum()


def _efectivo(cartera: pd.DataFrame) -> float:
    return float(cartera.loc[cartera["valor"] == "EFECTIVO", "cantidad"].sum())


def ventana(act: dict, ant: dict) -> pd.DataFrame:
    m = act["movs"]
    return m[(m["momento_utc"] > ant["momento"]) & (m["momento_utc"] <= act["momento"])]


def c1_posiciones(act, ant, tol) -> list[dict]:
    mov = ventana(act, ant)
    delta = (mov.assign(d=mov["tipo"].map(DELTA_TITULOS) * mov["titulos"])
             .dropna(subset=["d"]).groupby("isin")["d"].sum())
    prev, ahora = _titulos(ant["cartera"]), _titulos(act["cartera"])
    societarias = set(mov.loc[mov["tipo"].isin(SOCIETARIAS), "isin"])
    valor_de = dict(zip(act["cartera"]["isin"], act["cartera"]["valor"])) | dict(zip(mov["isin"], mov["valor"]))
    filas = []
    for isin in sorted(set(prev.index) | set(ahora.index) | set(delta.index)):
        if not isin:
            continue
        esperado = float(prev.get(isin, 0.0) + delta.get(isin, 0.0))
        observado = float(ahora.get(isin, 0.0))
        if abs(observado - esperado) > tol * max(1.0, abs(esperado)):
            grav, det = ("Baja", "operación societaria en la ventana: revisa a mano") if isin in societarias else \
                ("Alta", "los títulos no cuadran con los movimientos")
            filas.append(rotura("C1 Posiciones", grav, det, valor_de.get(isin, isin), isin, esperado, observado))
    return filas


def c2_efectivo(act, ant, tol) -> list[dict]:
    mov = ventana(act, ant)
    esperado = _efectivo(ant["cartera"]) + float(mov["importe_eur"].fillna(0).sum())
    observado = _efectivo(act["cartera"])
    if abs(observado - esperado) <= tol:
        return []
    det = "el efectivo no cuadra con los importes netos"
    if len(act["ordenes"]):
        det += f"; hay {len(act['ordenes'])} órdenes abiertas que pueden retener efectivo"
    return [rotura("C2 Efectivo", "Media", det, "EFECTIVO", "", esperado, observado)]


def c3_diario(act, humano, inicio, fin, max_ses) -> tuple[list[dict], pd.DataFrame]:
    m = act["movs"]
    ops = m[m["tipo"].isin(["Buy", "Sell"]) & ~m["automatico"] & m["en_universo"]
            & m["fecha_madrid"].between(inicio, fin)].copy()
    filas, cruce, usadas = [], [], set()
    if "hora" in humano:        # con hora se comprueba también el orden dentro del mismo día
        texto = humano["fecha"].dt.strftime("%Y-%m-%d") + " " + humano["hora"].astype(str).str.strip()
        humano = humano.assign(momento_decision=pd.to_datetime(texto, errors="coerce", format="mixed")
                               .dt.tz_localize(ZONA, ambiguous="NaT", nonexistent="NaT"))
    else:
        humano = humano.assign(momento_decision=pd.NaT)
    for r in ops.itertuples():
        sentido = 1 if r.tipo == "Buy" else -1
        h = humano[humano["valor"] == r.valor]
        desde = r.fecha_madrid - pd.offsets.BDay(max_ses)
        tarde = h["momento_decision"].notna() & (h["momento_decision"] > r.momento_utc.tz_convert(ZONA))
        previas = h[(h["fecha"] <= r.fecha_madrid) & (h["fecha"] >= desde) & ~tarde].sort_values("fecha")
        posteriores = h[((h["fecha"] > r.fecha_madrid) | ((h["fecha"] == r.fecha_madrid) & tarde))
                        & (h["fecha"] <= r.fecha_madrid + pd.offsets.BDay(5))]
        if len(previas):
            d = previas.iloc[-1]
            s = SENTIDO.get(d["clase"], 0)
            estado = "respaldada" if s == sentido else "Hold antes de operar" if s == 0 else "dirección contraria"
            fecha_dec, clase = d["fecha"].date(), d["clase"]
        else:
            estado = "decisión anotada después de ejecutar" if len(posteriores) else "ejecución sin decisión en el diario"
            fecha_dec = posteriores["fecha"].min().date() if len(posteriores) else None
            clase = posteriores.sort_values("fecha").iloc[0]["clase"] if len(posteriores) else None
            if len(posteriores):
                usadas.add((r.valor, posteriores["fecha"].min()))
        cruce.append({"fecha_ejecucion": r.fecha_madrid.date(), "momento_utc": r.momento_utc.isoformat(),
                      "valor": r.valor, "operacion": r.tipo, "titulos": r.titulos, "fecha_decision": fecha_dec,
                      "clase_decision": clase, "estado": estado, "id_evento": r.id_evento})
        if estado != "respaldada":
            grav = "Alta" if estado == "decisión anotada después de ejecutar" else "Media"
            filas.append(rotura("C3 Diario", grav, f"{r.tipo} del {r.fecha_madrid.date()}: {estado}", r.valor, r.isin))
    # decisiones de compra o venta sin ejecución (permitido: informativo)
    dec = humano[humano["fecha"].between(inicio, fin) & humano["clase"].map(lambda c: SENTIDO.get(c, 0) != 0)]
    for d in dec.itertuples():
        if (d.valor, d.fecha) in usadas:          # ya ligada a una ejecución anterior a ella
            continue
        s = SENTIDO[d.clase]
        hasta = d.fecha + pd.offsets.BDay(max_ses)
        hecha = ops[(ops["valor"] == d.valor) & ops["fecha_madrid"].between(d.fecha, hasta)
                    & (ops["tipo"] == ("Buy" if s > 0 else "Sell"))]
        if hecha.empty:
            cruce.append({"fecha_ejecucion": None, "momento_utc": None, "valor": d.valor, "operacion": None,
                          "titulos": None, "fecha_decision": d.fecha.date(), "clase_decision": d.clase,
                          "estado": "decisión no ejecutada", "id_evento": None})
    tabla = pd.DataFrame(cruce, columns=["fecha_ejecucion", "momento_utc", "valor", "operacion", "titulos",
                                         "fecha_decision", "clase_decision", "estado", "id_evento"])
    return filas, tabla


def c3b_rating_pm(humano: pd.DataFrame, pm: pd.DataFrame, inicio, fin) -> tuple[list[dict], pd.DataFrame]:
    """El rating del PM anotado en el diario frente al que registraron los agentes ese día."""
    if "clase_pm" not in humano:
        return [], pd.DataFrame()
    h = humano[humano["fecha"].between(inicio, fin) & humano["clase_pm"].notna()]
    x = h.merge(pm, on=["valor", "fecha"], how="left")
    filas = []
    for r in x.itertuples():
        if r.clase_pm_agentes is None or (isinstance(r.clase_pm_agentes, float) and np.isnan(r.clase_pm_agentes)):
            filas.append(rotura("C3b Rating del PM", "Media", f"decisión del {r.fecha.date()}: no hay ejecución de los "
                                "agentes para ese valor y ese día", r.valor))
        elif r.clase_pm != r.clase_pm_agentes:
            filas.append(rotura("C3b Rating del PM", "Media", f"decisión del {r.fecha.date()}: anotaste {r.clase_pm} y "
                                f"el PM registró {r.clase_pm_agentes}", r.valor))
    return filas, x


def c3c_motivo(humano: pd.DataFrame, inicio, fin) -> list[dict]:
    if "accion" not in humano:
        return []
    h = humano[(humano["fecha"] >= inicio) & (humano["fecha"] <= fin) & humano["accion"].notna()]
    if "motivo" not in humano:
        return [rotura("C3c Motivo", "Media", f"el diario no tiene columna motivo ({len(h)} decisiones con acción)")] if len(h) else []
    vacio = h["motivo"].isna() | (h["motivo"].astype(str).str.strip() == "")
    return [rotura("C3c Motivo", "Media", f"decisión del {r.fecha.date()} ({r.accion}) sin motivo", r.valor)
            for r in h[vacio].itertuples()]


def c4_costes(act, inicio, fin, coste_orden) -> tuple[list[dict], pd.DataFrame]:
    m = act["movs"]
    ops = m[m["tipo"].isin(["Buy", "Sell"]) & ~m["automatico"] & m["fecha_madrid"].between(inicio, fin)].copy()
    if ops.empty:
        return [], ops
    distintas = ops[(ops["comision_eur"].fillna(0) - coste_orden).abs() > 0.005]
    filas = []
    if len(distintas):
        filas.append(rotura("C4 Costes", "Media",
                            f"{len(distintas)} de {len(ops)} órdenes con comisión distinta de {coste_orden:g} €: "
                            "revisa el supuesto de costes del plan", esperado=coste_orden * len(ops),
                            observado=float(ops["comision_eur"].fillna(0).sum())))
    return filas, ops


def c5_implicito(ops: pd.DataFrame, args) -> pd.DataFrame:
    from tfg.comun.precios import cargar_precios
    ops = ops[ops["en_universo"] & ops["precio_bruto_eur"].notna()].copy()
    if ops.empty:
        return pd.DataFrame()
    desde = (ops["fecha_madrid"].min() - pd.Timedelta(days=15)).strftime("%Y-%m-%d")
    hasta = (ops["fecha_madrid"].max() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    precios = cargar_precios(sorted(ops["valor"].unique()), desde, hasta,
                             Namespace(carpeta=args.carpeta, csv=args.csv, moneda_base="EUR"))
    filas = []
    for r in ops.itertuples():
        if r.valor not in precios:
            continue
        s = precios[r.valor].dropna()
        previo = s[s.index < r.fecha_madrid.normalize()]
        if previo.empty:
            continue
        ref = float(previo.iloc[-1])
        signo = 1 if r.tipo == "Buy" else -1
        filas.append({"fecha": r.fecha_madrid.date(), "valor": r.valor, "operacion": r.tipo,
                      "precio_ejecucion_eur": r.precio_bruto_eur, "cierre_previo_eur": ref,
                      "coste_implicito_pb": signo * (r.precio_bruto_eur / ref - 1) * 1e4})
    return pd.DataFrame(filas)


# ---------------------------------------------------------------------------
# Informe
# ---------------------------------------------------------------------------

def informe(act, ant, roturas, cruce, ops, impl, args) -> str:
    n_alta = int((roturas["gravedad"] == "Alta").sum()) if len(roturas) else 0
    lineas = [f"# Conciliación del Back Office — {act['carpeta'].name}", "",
              f"Instantánea actual {act['carpeta'].name}" + (f", anterior {ant['carpeta'].name}" if ant else ", sin anterior")
              + f". Diario del {args.inicio} al {args.fin}. Script {VERSION}.", "",
              "Este informe no muestra rentabilidades ni riesgo, para no contaminar H4.", ""]
    if not len(roturas):
        lineas.append("Todo cuadra: integridad, posiciones, efectivo, diario y costes.")
    else:
        resumen = roturas.groupby("gravedad").size().reindex(list(ORDEN_GRAVEDAD)).dropna().astype(int)
        lineas.append("Roturas: " + ", ".join(f"{n} de gravedad {g.lower()}" for g, n in resumen.items()) + ".")
        lineas += ["", "| Control | Gravedad | Valor | Esperado | Observado | Detalle |", "|---|---|---|---|---|---|"]
        for r in roturas.itertuples():
            f = (lambda x: "" if pd.isna(x) else f"{x:,.6g}")
            lineas.append(f"| {r.control} | {r.gravedad} | {r.valor} | {f(r.esperado)} | {f(r.observado)} | {r.detalle} |")
    if len(cruce):
        cuenta = cruce["estado"].value_counts()
        lineas += ["", "Diario frente a ejecuciones: " + ", ".join(f"{n} {e}" for e, n in cuenta.items()) + "."]
    if len(ops):
        lineas += ["", f"Costes explícitos: {len(ops)} órdenes, comisión media {ops['comision_eur'].fillna(0).mean():.2f} €."]
    if impl is not None and len(impl):
        q = impl["coste_implicito_pb"].quantile([0.25, 0.5, 0.75])
        lineas += [f"Coste implícito (exploratorio, {len(impl)} órdenes): mediana {q[0.5]:+.0f} pb "
                   f"(rango intercuartílico {q[0.25]:+.0f} a {q[0.75]:+.0f} pb) frente a "
                   f"{(args.cambio + args.deslizamiento) * 1e4:.0f} pb del plan fuera del euro."]
        if abs(q[0.5]) > 500:
            lineas.append("Una mediana de más de 500 pb no es un coste: revisa la moneda o los precios de referencia.")
    if n_alta:
        lineas += ["", f"Hay {n_alta} roturas de gravedad alta: revísalas antes del próximo ciclo."]
    return "\n".join(lineas) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raiz", default="tr_lectura", help="carpeta de las instantáneas")
    ap.add_argument("--instantanea", help="por defecto, la última")
    ap.add_argument("--anterior", help="por defecto, la penúltima")
    ap.add_argument("--humano", required=True, help="CSV fecha,valor,decision")
    ap.add_argument("--inicio", default=un.INICIO, help="primer día del diario que se concilia (el inicio del estudio)")
    ap.add_argument("--fin", default=max(pd.Timestamp.today(), pd.Timestamp(un.FIN)).strftime("%Y-%m-%d"),
                    help="último día (por defecto, el fin del estudio o, si ya pasó, hoy: la conciliación sigue después)")
    ap.add_argument("--max-sesiones", type=int, default=3, help="sesiones entre la decisión y la ejecución")
    ap.add_argument("--coste-orden", type=float, default=1.0)
    ap.add_argument("--cambio", type=float, default=0.0025)
    ap.add_argument("--deslizamiento", type=float, default=0.0005)
    ap.add_argument("--tolerancia-titulos", type=float, default=1e-6)
    ap.add_argument("--tolerancia-efectivo", type=float, default=0.01)
    ap.add_argument("--precios", action="store_true", help="calcular el coste implícito (C5)")
    ap.add_argument("--carpeta", default="conciliacion", help="caché de precios (tfg.comun.precios)")
    ap.add_argument("--csv", help="carpeta con VALOR.csv en vez de descargar")
    ap.add_argument("--salida", default="conciliacion")
    ap.add_argument("--casos", help="desacuerdo_analistas/casos.csv, para el control C3b")
    ap.add_argument("--logs", help="logs de TradingAgents, para el control C3b si no hay casos.csv")
    args = ap.parse_args(argv)

    raiz = Path(args.raiz)
    todas = sorted(p for p in raiz.glob("20??-??-??_????Z") if (p / "meta.json").is_file())
    act_dir = Path(args.instantanea) if args.instantanea else (todas[-1] if todas else None)
    if act_dir is None:
        sys.exit(f"No hay instantáneas en {raiz}")
    if args.anterior:
        ant_dir = Path(args.anterior)
    else:
        previas = [p for p in todas if p.name < act_dir.name]
        ant_dir = previas[-1] if previas else None
    act = cargar(act_dir)
    ant = cargar(ant_dir) if ant_dir else None
    inicio, fin = pd.Timestamp(args.inicio), pd.Timestamp(args.fin)
    humano = leer_humano(args.humano)

    filas = c0_integridad(act) + (c0_integridad(ant) if ant else [])
    if ant:
        if pd.Timestamp(act["meta"]["desde"]).tz_localize("UTC") > ant["momento"]:
            filas.append(rotura("C1 Posiciones", "Media", "la instantánea actual no cubre los movimientos "
                                "desde la anterior: repítela con --desde anterior"))
        else:
            filas += c1_posiciones(act, ant, args.tolerancia_titulos)
            filas += c2_efectivo(act, ant, args.tolerancia_efectivo)
    f3, cruce = c3_diario(act, humano, inicio, fin, args.max_sesiones)
    if (args.casos or args.logs) and "clase_pm" in humano:
        dec = cargar_decisiones(SimpleNamespace(casos=args.casos or str(Path(args.salida) / ".sin_casos.csv"), logs=args.logs))
        pm = dec.assign(clase_pm_agentes=dec["portfolio_manager"].map(_codigo))[["valor", "fecha", "clase_pm_agentes"]]
        f3b, _ = c3b_rating_pm(humano, pm, inicio, fin)
        f3 += f3b
    f3 += c3c_motivo(humano, inicio, fin)
    f4, ops = c4_costes(act, inicio, fin, args.coste_orden)
    filas += f3 + f4
    for r in act["ordenes"].itertuples():
        filas.append(rotura("C6 Órdenes abiertas", "Informativa", f"orden {r.sentido} {r.modo} abierta", r.valor, r.isin))
    fuera = act["cartera"][~act["cartera"]["en_universo"] & ~act["cartera"]["valor"].astype(str).str.startswith("EFECTIVO")]
    for r in fuera.itertuples():
        filas.append(rotura("C6 Fuera del universo", "Informativa", "posición fuera del estudio: el motor de riesgo no la ve",
                            r.valor, r.isin))
    impl = c5_implicito(ops, args) if args.precios and len(ops) else None

    roturas = pd.DataFrame(filas, columns=["control", "gravedad", "valor", "isin", "esperado", "observado",
                                           "diferencia", "detalle"])
    roturas = roturas.sort_values("gravedad", key=lambda s: s.map(ORDEN_GRAVEDAD), kind="stable")
    salida = Path(args.salida) / act_dir.name
    salida.mkdir(parents=True, exist_ok=True)
    roturas.to_csv(salida / "roturas.csv", index=False)
    cruce.to_csv(salida / "ejecuciones_vs_diario.csv", index=False)
    if len(ops):
        ops.drop(columns=["nota"], errors="ignore").to_csv(salida / "costes.csv", index=False)
    if impl is not None and len(impl):
        impl.to_csv(salida / "coste_implicito.csv", index=False)
    texto = informe(act, ant, roturas, cruce, ops, impl, args)
    (salida / "informe.md").write_text(texto, encoding="utf-8")
    (salida / "huellas.sha256").write_text(
        "".join(f"{sha256(p)}  {p.name}\n" for p in sorted(salida.iterdir()) if p.name != "huellas.sha256"))
    print(texto)
    return 1 if (roturas["gravedad"] == "Alta").any() else 0


if __name__ == "__main__":
    sys.exit(main())
