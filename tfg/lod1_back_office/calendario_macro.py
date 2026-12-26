"""
Calendario macroeconómico de enero de 2027, fijado antes del periodo, y análisis exploratorio de las
decisiones del PM alrededor de esos días.

Oficina: Back Office · Línea: primera línea (LoD1)
Propietario: Back Office (tfg-bo); el subcomando evaluar es de la Validación (tfg-lod2)
Cuándo corre: congelar: antes del 27/12/2026; evaluar: 24/02/2027
Lee: calendario oficial de la Fed, el BCE y el BoJ (incluido en el código)
Escribe: calendario_macro/calendario_macro_2027_01.csv con su SHA-256

Las fechas se conocen de antemano (calendarios oficiales publicados en 2026), así que marcarlas no usa
información futura. Se congelan el 31/12/2026 con su huella SHA-256; si un organismo cambia una fecha
durante enero, se anota en el registro de desviaciones del plan y se usa la fecha real.

Cada evento se asigna a la sesión de cada bolsa que lo recoge primero:
  - EE. UU. (8:30 o 14:00, hora de Nueva York): esa misma sesión en Nueva York; en Tokio, la sesión
    siguiente (Tokio ha cerrado antes de que abra Nueva York).
  - Banco de Japón (decisión hacia las 12:00 de Tokio): esa sesión en Tokio; solo cuenta para Metaplanet.
  - Banco de Canadá (9:45, hora de Nueva York): esa sesión en Nueva York; solo cuenta para Quantum eMotion.
  - Los datos de EE. UU. y la Reserva Federal cuentan para todos los valores.

1) congelar — escribe calendario_macro_2027_01.csv y su huella.
2) evaluar  — con senales_puntuadas.csv (referencias_finsaber.py vivo): recompensa y acierto de
   dirección del PM en las decisiones tomadas la víspera o el mismo día de un evento de su bolsa, frente
   al resto; y movimiento absoluto medio de los valores en esas sesiones (contexto). Exploratorio y
   descriptivo: en enero hay pocos días de evento.

Uso:
  python -m tfg.lod1_back_office.calendario_macro congelar
  python -m tfg.lod1_back_office.calendario_macro evaluar --senales referencias_finsaber/vivo/senales_puntuadas.csv [--csv precios]
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import pandas as pd

import tfg.comun.universo as un
from tfg.comun.escala import F_AGENTES
from tfg.comun.presentacion import _tabla_md


SENTIDO = {"SS": -1, "S": -1, "H": 0, "B": 1, "SB": 1}

# fecha, hora local, zona, evento, organismo, fuente (consultadas el 21/12/2026)
EVENTOS = [
    ("2027-01-08", "08:30", "America/New_York", "Informe de empleo de diciembre de 2026", "BLS",
     "https://www.bls.gov/schedule/2027/01_sched_list.htm"),
    ("2027-01-13", "08:30", "America/New_York", "IPC de diciembre de 2026", "BLS",
     "https://www.bls.gov/schedule/news_release/cpi.htm"),
    ("2027-01-14", "08:30", "America/New_York", "Precios de producción de diciembre de 2026", "BLS",
     "https://www.bls.gov/schedule/2027/01_sched_list.htm"),
    ("2027-01-22", "12:00", "Asia/Tokyo", "Decisión del Banco de Japón e Informe de Perspectivas (reunión del 21 y 22)", "Banco de Japón",
     "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm"),
    ("2027-01-27", "09:45", "America/New_York", "Decisión de tipos e Informe de Política Monetaria", "Banco de Canadá",
     "https://www.bankofcanada.ca/2026/07/bank-canada-publishes-2027-schedule-policy-interest-rate-announcements-other-major-publications/"),
    ("2027-01-27", "14:00", "America/New_York", "Decisión de la Reserva Federal (reunión del 26 y 27)", "Reserva Federal",
     "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm"),
    ("2027-01-28", "08:30", "America/New_York", "PIB adelantado del cuarto trimestre de 2026", "BEA",
     "https://www.bea.gov/news/schedule/next-year"),
    ("2027-01-29", "08:30", "America/New_York", "Índice de costes laborales del cuarto trimestre de 2026", "BLS",
     "https://www.bls.gov/schedule/2027/01_sched_list.htm"),
]
NOTA_BCE = ("El BCE no tiene reunión de política monetaria en enero de 2027: la primera es el 3 y 4 de febrero "
            "(calendario operativo de 2027 del BCE, nota de prensa del 30/06/2026).")


def _sesion(moneda: str, fecha: str, inclusive: bool) -> pd.Timestamp:
    """Primera sesión de la bolsa en `fecha` (si inclusive y es hábil) o después."""
    ref = {"USD": "AMD", "JPY": "3350.T", "CAD": "QNC.V"}[moneda]
    d = pd.Timestamp(fecha)
    if inclusive:
        return un.siguiente_sesion(ref, d - pd.Timedelta(days=1))
    return un.siguiente_sesion(ref, d)


def tabla_eventos() -> pd.DataFrame:
    filas = []
    for f, hora, zona, ev, org, url in EVENTOS:
        if zona == "Asia/Tokyo":
            s_jp, s_us = _sesion("JPY", f, True), _sesion("USD", f, True)
        else:
            s_us, s_jp = _sesion("USD", f, True), _sesion("JPY", f, False)
        afecta = {"Banco de Japón": "3350.T", "Banco de Canadá": "QNC"}.get(org, "todos")
        filas.append({"fecha": f, "hora_local": hora, "zona": zona, "evento": ev, "organismo": org, "valores": afecta,
                      "sesion_nueva_york": s_us.date(), "sesion_tokio": s_jp.date(), "fuente": url})
    return pd.DataFrame(filas)


def congelar(args) -> None:
    dir_ = Path(args.carpeta)
    dir_.mkdir(parents=True, exist_ok=True)
    ruta = dir_ / "calendario_macro_2027_01.csv"
    t = tabla_eventos()
    t.to_csv(ruta, index=False)
    h = hashlib.sha256(ruta.read_bytes()).hexdigest()
    (dir_ / "calendario_macro_2027_01.sha256").write_text(f"{h}  {ruta.name}\n", encoding="utf-8")
    print(t[["fecha", "hora_local", "evento", "sesion_nueva_york", "sesion_tokio"]].to_string(index=False))
    print(f"\n{NOTA_BCE}\nGuardado en {ruta} (SHA-256 {h})")


def evaluar(args) -> None:
    dir_ = Path(args.carpeta)
    ruta = dir_ / "calendario_macro_2027_01.csv"
    if not ruta.exists():
        raise SystemExit("Primero: calendario_macro.py congelar (antes del 1 de enero).")
    guardada = (dir_ / "calendario_macro_2027_01.sha256").read_text().split()[0]
    if hashlib.sha256(ruta.read_bytes()).hexdigest() != guardada:
        print("  ATENCIÓN: el calendario no coincide con el congelado; anótalo en el registro de desviaciones")
    ev = pd.read_csv(ruta, parse_dates=["sesion_nueva_york", "sesion_tokio"])
    sen = pd.read_csv(args.senales, parse_dates=["fecha"])
    pm = sen[(sen["fuente"] == F_AGENTES) & sen["recompensa"].notna()].copy()

    def marca(fila) -> str | None:
        col = "sesion_tokio" if un.moneda_de(fila["valor"]) == "JPY" else "sesion_nueva_york"
        entrada = un.siguiente_sesion(fila["valor"], fila["fecha"])           # primer cierre tras la decisión
        cerca = ev[(ev[col] >= fila["fecha"]) & (ev[col] <= entrada)
                   & ((ev["valores"] == "todos") | (ev["valores"] == fila["valor"]))]
        return "; ".join(cerca["organismo"].unique()) if len(cerca) else None
    pm["evento"] = pm.apply(marca, axis=1)
    pm["con_evento"] = pm["evento"].notna()
    pm["acierto"] = [float(SENTIDO.get(a) == SENTIDO.get(b)) for a, b in zip(pm["clase"], pm["etiqueta"])]
    res = pm.groupby("con_evento").agg(decisiones=("recompensa", "size"), sesiones=("fecha", "nunique"),
                                       recompensa_media=("recompensa", "mean"), acierto=("acierto", "mean")).reset_index()
    res["con_evento"] = res["con_evento"].map({True: "Víspera o día de un evento de su bolsa", False: "Resto"})
    res["recompensa_media"] = res["recompensa_media"].map(lambda x: f"{x:+.3f}")
    res["acierto"] = res["acierto"].map(lambda x: f"{x:.1%}")
    por_org = pm[pm["con_evento"]].assign(org=pm["evento"].str.split("; ")).explode("org").groupby("org").agg(
        decisiones=("recompensa", "size"), recompensa_media=("recompensa", "mean")).reset_index()
    por_org["recompensa_media"] = por_org["recompensa_media"].map(lambda x: f"{x:+.3f}")
    L = ["# Decisiones del PM alrededor del calendario macro de enero (exploratorio)\n",
         f"Calendario congelado: {ruta.name} (SHA-256 {guardada[:16]}…). {NOTA_BCE}\n",
         "Una decisión cuenta como «con evento» si entre su fecha y su primer cierre (la entrada de la etiqueta) hay "
         "una sesión de evento de su bolsa.\n",
         _tabla_md(res.rename(columns={"con_evento": "Decisiones"})),
         "\n**Por organismo**\n", _tabla_md(por_org.rename(columns={"org": "Organismo"})) if len(por_org) else "Ninguna.",
         "\nDescriptivo: con unos pocos días de evento en el mes, la diferencia no se contrasta."]
    if args.csv:
        mov = []
        for v in un.VALORES:
            p = Path(args.csv) / f"{v}.csv"
            if not p.exists():
                continue
            c = pd.read_csv(p, index_col=0, parse_dates=True)["Close"]
            c.index = pd.to_datetime(c.index).tz_localize(None).normalize()
            r = c.pct_change().abs()
            r = r[(r.index >= pd.Timestamp(un.INICIO)) & (r.index <= pd.Timestamp(un.FIN))]
            col = "sesion_tokio" if un.moneda_de(v) == "JPY" else "sesion_nueva_york"
            dias = set(ev.loc[(ev["valores"] == "todos") | (ev["valores"] == v), col])
            mov.append({"valor": v, "evento": r[r.index.isin(dias)].mean(), "resto": r[~r.index.isin(dias)].mean()})
        if mov:
            m = pd.DataFrame(mov)
            L += ["\n**Movimiento absoluto medio de cada valor (contexto)**\n",
                  _tabla_md(m.assign(evento=m["evento"].map(lambda x: f"{x:.2%}"), resto=m["resto"].map(lambda x: f"{x:.2%}"))
                            .rename(columns={"evento": "Sesiones de evento", "resto": "Resto"}))]
    (dir_ / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    pm.to_csv(dir_ / "decisiones_marcadas.csv", index=False)
    print(f"Informe en {dir_ / 'informe.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Calendario macro de enero de 2027")
    ap.add_argument("--carpeta", default="calendario_macro")
    sub = ap.add_subparsers(dest="paso", required=True)
    sub.add_parser("congelar")
    e = sub.add_parser("evaluar")
    e.add_argument("--senales", required=True)
    e.add_argument("--csv", help="carpeta de precios para el movimiento en días de evento")
    args = ap.parse_args()
    {"congelar": congelar, "evaluar": evaluar}[args.paso](args)


if __name__ == "__main__":
    main()
