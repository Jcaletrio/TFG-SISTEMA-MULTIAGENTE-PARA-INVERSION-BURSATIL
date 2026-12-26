#!/usr/bin/env python3
"""
pruebas_conciliacion.py — Prueba de conciliacion_back_office.py con roturas sembradas.

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de cada versión de la conciliación
Lee: datos sintéticos
Escribe: carpeta temporal

Fabrica dos instantáneas con el formato de tr_lectura.py (selladas con sus huellas), siembra una
rotura de cada tipo y comprueba que la conciliación encuentra exactamente esas, y que detecta una
instantánea retocada después de sellar. No usa la red ni Trade Republic.

Uso: python pruebas_conciliacion.py [--csv carpeta_de_precios]
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import pandas as pd

import tfg.lod1_back_office.conciliacion_back_office as cb
from tfg.comun.universo import UNIVERSO


ISIN = {v: d["isin"] for v, d in UNIVERSO.items()}
ETF = "IE00B4K6B022"


def sellar(carpeta: Path, raiz: Path, momento: str) -> None:
    lineas = [f"{cb.sha256(p)}  {p.name}" for p in sorted(carpeta.iterdir()) if p.name != "huellas.sha256"]
    (carpeta / "huellas.sha256").write_text("\n".join(lineas) + "\n")
    libro = raiz / "huellas.csv"
    nuevo = not libro.exists()
    with open(libro, "a") as f:
        if nuevo:
            f.write("instantanea,archivo,sha256,momento_utc\n")
        for ln in lineas:
            h, n = ln.split("  ", 1)
            f.write(f"{carpeta.name},{n},{h},{momento}\n")


def instantanea(raiz: Path, nombre: str, momento: str, desde: str, posiciones: dict, efectivo: float,
                movs: list[dict], ordenes: list[dict] | None = None) -> Path:
    c = raiz / nombre
    c.mkdir(parents=True)
    filas = [{"valor": v, "cantidad": q, "isin": ISIN.get(v, v), "precio_medio_eur": "", "en_universo": v in ISIN}
             for v, q in posiciones.items()]
    filas.append({"valor": "EFECTIVO", "cantidad": efectivo, "isin": "", "precio_medio_eur": "", "en_universo": False})
    pd.DataFrame(filas).to_csv(c / "cartera_real.csv", index=False)
    cols = ["id_evento", "momento_utc", "fecha_madrid", "tipo", "tipo_tr", "estado_tr", "automatico", "isin", "valor",
            "en_universo", "titulos", "importe_eur", "comision_eur", "impuestos_eur", "precio_bruto_eur", "nota"]
    pd.DataFrame(movs, columns=cols).to_csv(c / "movimientos.csv", index=False)
    pd.DataFrame(ordenes or [], columns=["id_orden", "isin", "valor", "sentido", "modo", "estado", "titulos",
                                         "limite", "creada"]).to_csv(c / "ordenes_abiertas.csv", index=False)
    (c / "meta.json").write_text(json.dumps({"momento_utc": momento, "desde": desde}))
    sellar(c, raiz, momento)
    return c


def mov(i, momento, tipo, valor, titulos=None, importe=0.0, comision=0.0, automatico=False, tipo_tr="ORDER_EXECUTED"):
    isin = ISIN.get(valor, valor)
    precio = None
    if tipo in ("Buy", "Sell") and titulos:
        precio = (abs(importe) - comision) / titulos if tipo == "Buy" else (importe + comision) / titulos
    m = pd.Timestamp(momento)
    return {"id_evento": f"e{i}", "momento_utc": m.isoformat(), "fecha_madrid": m.tz_convert("Europe/Madrid").date(),
            "tipo": tipo, "tipo_tr": tipo_tr, "estado_tr": "EXECUTED", "automatico": automatico, "isin": isin,
            "valor": valor, "en_universo": valor in ISIN, "titulos": titulos, "importe_eur": importe,
            "comision_eur": comision, "impuestos_eur": 0.0, "precio_bruto_eur": precio, "nota": ""}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", help="carpeta con VALOR.csv para probar el coste implícito")
    args = ap.parse_args()
    fallos = []

    def ok(cond, texto):
        print(f"  {'✔' if cond else '✘'} {texto}")
        if not cond:
            fallos.append(texto)

    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        raiz = d / "tr_lectura"
        humano = d / "humano.csv"
        pd.DataFrame([("2027-01-07", "", "NVDA", "Overweight"), ("2027-01-09", "", "QBTS", "Sell"),
                      ("2027-01-08", "", "AMD", "Hold"), ("2027-01-06", "", "ORCL", "Buy"),
                      ("2027-01-08", "12:30", "IONQ", "Buy")],
                     columns=["fecha", "hora", "valor", "decision"]).to_csv(humano, index=False)
        instantanea(raiz, "2027-01-07_2115Z", "2027-01-07T21:15:00+00:00", "2026-12-28",
                    {"NVDA": 10, "QBTS": 40}, 1000.0, [])
        movs = [mov(1, "2027-01-08T15:40:00Z", "Buy", "NVDA", 2, -241.0, 1.0),          # respaldada
                mov(2, "2027-01-08T15:41:00Z", "Sell", "QBTS", 10, 49.0, 1.0),           # diario posterior
                mov(3, "2027-01-08T15:42:00Z", "Buy", "AMD", 1, -151.0, 1.0),            # Hold antes
                mov(4, "2027-01-08T15:43:00Z", "Buy", "INTC", 5, -102.0, 2.0),           # sin decisión; 2 €
                mov(5, "2027-01-08T08:00:00Z", "Buy", ETF, 0.5, -25.0, 0.0, True, "SAVINGS_PLAN_EXECUTED"),
                mov(6, "2027-01-08T09:00:00Z", "Deposit", "", None, 500.0),
                mov(7, "2027-01-08T10:00:00Z", "Buy", "IONQ", 1, -41.0, 1.0)]               # 11:00 < 12:30
        actual = instantanea(raiz, "2027-01-08_2115Z", "2027-01-08T21:15:00+00:00", "2027-01-04",
                             {"NVDA": 12, "QBTS": 30, "AMD": 1, "INTC": 4, "IONQ": 1, ETF: 0.5}, 988.0, movs,
                             [{"id_orden": "o1", "isin": ISIN["IONQ"], "valor": "IONQ", "sentido": "buy",
                               "modo": "limit", "estado": "open", "titulos": "3", "limite": "40", "creada": ""}])
        salida = d / "conciliacion"
        base = ["--raiz", str(raiz), "--humano", str(humano), "--salida", str(salida)]
        print("Conciliación con roturas sembradas")
        codigo = cb.main(base + (["--precios", "--csv", args.csv] if args.csv else []))
        r = pd.read_csv(salida / actual.name / "roturas.csv")
        cruce = pd.read_csv(salida / actual.name / "ejecuciones_vs_diario.csv")
        ok(codigo == 1, "sale con código 1 porque hay roturas altas")
        ok(not (r["control"] == "C0 Integridad").any(), "C0: las dos instantáneas cuadran con sus huellas")
        c1 = r[r["control"] == "C1 Posiciones"]
        ok(list(c1["valor"]) == ["INTC"] and c1["esperado"].iloc[0] == 5 and c1["observado"].iloc[0] == 4,
           "C1: solo INTC descuadra (5 esperados, 4 observados); el plan de ahorro sí cuadra")
        c2 = r[r["control"] == "C2 Efectivo"]
        ok(len(c2) == 1 and abs(c2["esperado"].iloc[0] - 989.0) < 1e-9 and c2["observado"].iloc[0] == 988.0,
           "C2: efectivo esperado 989 €, observado 988 €")
        estados = dict(zip(cruce["valor"], cruce["estado"]))
        ok(estados == {"NVDA": "respaldada", "QBTS": "decisión anotada después de ejecutar",
                       "AMD": "Hold antes de operar", "INTC": "ejecución sin decisión en el diario",
                       "ORCL": "decisión no ejecutada", "IONQ": "decisión anotada después de ejecutar"},
           f"C3: {estados}")
        ok(set(r.loc[r["gravedad"] == "Alta", "control"]) == {"C1 Posiciones", "C3 Diario"}
           and set(r[(r["control"] == "C3 Diario") & (r["gravedad"] == "Alta")]["valor"]) == {"QBTS", "IONQ"},
           "gravedad alta solo para el descuadre de títulos y el diario anotado después (otro día o a otra hora)")
        ok(ETF not in set(cruce["valor"]), "el plan de ahorro automático no entra en el cruce con el diario")
        c4 = r[r["control"] == "C4 Costes"]
        ok(len(c4) == 1 and "1 de 5" in c4["detalle"].iloc[0], "C4: una orden de 5 con comisión distinta de 1 €")
        ok({"C6 Órdenes abiertas", "C6 Fuera del universo"} <= set(r["control"]), "C6: orden abierta y ETF fuera del universo")
        texto = (salida / actual.name / "informe.md").read_text()
        ok("rentab" not in texto.lower().replace("no muestra rentabilidades", ""),
           "el informe no muestra rentabilidades")
        if args.csv:
            impl = salida / actual.name / "coste_implicito.csv"
            ok(impl.is_file() and len(pd.read_csv(impl)) > 0, "C5: coste implícito calculado con los cierres previos")

        # Retoque después de sellar
        f = raiz / "2027-01-07_2115Z" / "cartera_real.csv"
        f.write_text(f.read_text().replace("QBTS,40", "QBTS,41"))
        cb.main(base)
        r = pd.read_csv(salida / actual.name / "roturas.csv")
        ok(((r["control"] == "C0 Integridad") & (r["gravedad"] == "Alta")).any(),
           "C0: detecta la instantánea retocada después de sellar")
        # C3b y columnas nuevas del diario: rating del PM anotado, acción y motivo
        f.write_text(f.read_text().replace("QBTS,41", "QBTS,40"))          # se deshace el retoque
        pd.DataFrame([("2027-01-07", "", "NVDA", "Overweight", "Buy", "modifica", "tamaño prudente"),
                      ("2027-01-06", "", "ORCL", "Buy", "Buy", "aprueba", ""),
                      ("2027-01-09", "", "QBTS", "Sell", "Hold", "rechaza", "")],
                     columns=["fecha", "hora", "valor", "decision", "rating_pm", "accion", "motivo"]).to_csv(humano, index=False)
        casos = d / "casos.csv"
        pd.DataFrame([("NVDA", "2027-01-07", "SB"), ("ORCL", "2027-01-06", "B")],
                     columns=["valor", "fecha", "portfolio_manager"]).to_csv(casos, index=False)
        cb.main(base + ["--casos", str(casos)])
        r = pd.read_csv(salida / actual.name / "roturas.csv")
        c3b = r[r["control"] == "C3b Rating del PM"]
        ok(set(c3b["valor"]) == {"ORCL", "QBTS"} and (c3b["gravedad"] == "Media").all(),
           "C3b: ORCL anotado Buy con el PM en Overweight y QBTS sin ejecución de los agentes; NVDA cuadra")
        humano.write_text("fecha,valor,decision,rating_pm,accion\n2027-01-07,NVDA,Overweight,Buy,aprueba\n")
        try:
            cb.main(base)
            ok(False, "accion = aprueba con una decisión distinta del PM se rechaza")
        except SystemExit as exc:
            ok("aprueba" in str(exc.code), "accion = aprueba con una decisión distinta del PM se rechaza")
        humano.write_text("fecha,valor,decision,rating_pm,accion\n2027-01-07,NVDA,Buy,Buy,quizás\n")
        try:
            cb.main(base)
            ok(False, "una acción fuera de aprueba, modifica o rechaza se rechaza")
        except SystemExit as exc:
            ok("aprueba, modifica o rechaza" in str(exc.code), "una acción fuera de aprueba, modifica o rechaza se rechaza")
        # Diario fuera de escala
        humano.write_text("fecha,valor,decision\n2027-01-07,NVDA,Comprar mucho\n")  # noqa
        try:
            cb.main(base)
            ok(False, "el diario fuera de escala se rechaza")
        except SystemExit as exc:
            ok("fuera de la escala" in str(exc.code), "el diario fuera de escala se rechaza en vez de perderse")

    print("Resultado:", "todo correcto" if not fallos else f"{len(fallos)} fallos")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
