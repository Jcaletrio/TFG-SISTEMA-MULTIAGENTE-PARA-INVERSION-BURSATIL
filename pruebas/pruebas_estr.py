#!/usr/bin/env python3
"""
pruebas_estr.py — Prueba de estr_bce.py (descarga del €STR) sin red.

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de cada versión de la descarga del €STR
Lee: respuestas fabricadas con el formato del portal de datos del BCE
Escribe: carpeta temporal

Comprueba que se lee el CSV del portal (TIME_PERIOD, OBS_VALUE), que el estr.csv que sale lo lee igual
tfg.comun.rendimiento, que una respuesta mala, truncada o un fallo de red no borran el archivo bueno ni rompen la noche
(código 0), que las correcciones del BCE sustituyen al dato viejo y que cada descarga queda anotada.

Uso: python pruebas_estr.py
"""
from __future__ import annotations

import sys
import tempfile
import urllib.error
from pathlib import Path

import pandas as pd

import tfg.comun.rendimiento as rd
import tfg.lod1_back_office.estr_bce as eb

CABECERA = ("KEY,FREQ,BENCHMARK_ITEM,DATA_TYPE_EST,TIME_PERIOD,OBS_VALUE,OBS_STATUS,OBS_CONF,OBS_PRE_BREAK,OBS_COM,"
            "TIME_FORMAT,BREAKS,COLLECTION,COMPILING_ORG,DISS_ORG,DOM_SER_IDS,PUBL_ECB,PUBL_MU,PUBL_PUBLIC,"
            "UNIT_INDEX_BASE,COMPILATION,COVERAGE,DECIMALS,NAT_TITLE,SOURCE_AGENCY,SOURCE_PUB,TITLE,TITLE_COMPL,UNIT,"
            "UNIT_MULT\n")


def respuesta(filas: list[tuple[str, str]]) -> bytes:
    cuerpo = "".join(f"EST.B.EU000A2X2A25.WT,B,EU000A2X2A25,WT,{f},{v},A,F,,,P1D,,A,,4F0,,,,,,,,3,,4F0,,"
                     f"Euro short-term rate - Volume-weighted trimmed mean rate,,PCT,0\n" for f, v in filas)
    return (CABECERA + cuerpo).encode("utf-8")


def main() -> int:
    fallos = []

    def ok(cond: bool, texto: str) -> None:
        print(("  ✔ " if cond else "  ✘ ") + texto)
        if not cond:
            fallos.append(texto)

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        carpeta = t / "estr"
        a = t / "a.csv"
        a.write_bytes(respuesta([("2026-12-30", "1.928"), ("2026-12-31", "1.931"), ("2027-01-04", "1.930"),
                                 ("2027-01-05", "1.934")]))
        ok(eb.main(["descargar", "--carpeta", str(carpeta), "--archivo", str(a)]) == 0, "lee el CSV del portal del BCE")
        d = pd.read_csv(carpeta / "estr.csv")
        ok(list(d.columns) == ["fecha", "tipo"] and len(d) == 4, "estr.csv sale con fecha,tipo y las cuatro fechas")
        ok(abs(rd.tipo_libre(carpeta / "estr.csv", "2027-01-01", "2027-01-31") - (1.930 + 1.934) / 2 / 100) < 1e-12,
           "tfg.comun.rendimiento lee la media del periodo en tanto por uno")

        b = t / "b.csv"
        b.write_bytes(respuesta([("2026-12-30", "1.928"), ("2026-12-31", "1.931"), ("2027-01-04", "1.929"),
                                 ("2027-01-05", "1.934"), ("2027-01-06", "1.933")]))
        eb.main(["descargar", "--carpeta", str(carpeta), "--archivo", str(b)])
        d = pd.read_csv(carpeta / "estr.csv").set_index("fecha")["tipo"]
        ok(len(d) == 5 and abs(d["2027-01-04"] - 1.929) < 1e-12, "un dato nuevo se añade y una corrección del BCE sustituye al viejo")

        antes = (carpeta / "estr.csv").read_bytes()
        corta = t / "corta.csv"
        corta.write_bytes(respuesta([("2026-12-30", "1.928"), ("2026-12-31", "1.931")]))
        ok(eb.main(["descargar", "--carpeta", str(carpeta), "--archivo", str(corta)]) == 0
           and (carpeta / "estr.csv").read_bytes() == antes, "una respuesta truncada no sobrescribe el archivo bueno")
        mala = t / "mala.csv"
        mala.write_bytes(respuesta([("2027-01-07", "193.4")]))
        ok(eb.main(["descargar", "--carpeta", str(carpeta), "--archivo", str(mala)]) == 0
           and (carpeta / "estr.csv").read_bytes() == antes, "un valor fuera de −2 % a 10 % no se acepta")
        rara = t / "rara.csv"
        rara.write_text("<html>error</html>\n")
        ok(eb.main(["descargar", "--carpeta", str(carpeta), "--archivo", str(rara)]) == 0
           and (carpeta / "estr.csv").read_bytes() == antes, "una respuesta que no es el CSV del BCE no rompe la noche")
        repe = t / "repe.csv"
        repe.write_bytes(respuesta([("2027-01-06", "1.933"), ("2027-01-06", "1.935")]))
        ok(eb.main(["descargar", "--carpeta", str(carpeta), "--archivo", str(repe)]) == 0
           and (carpeta / "estr.csv").read_bytes() == antes, "fechas repetidas no se aceptan")

        original = eb.bajar

        def sin_red(*_a, **_k):
            raise urllib.error.URLError("sin red")
        eb.bajar = sin_red
        try:
            ok(eb.main(["descargar", "--carpeta", str(carpeta)]) == 0 and (carpeta / "estr.csv").read_bytes() == antes,
               "sin red, código 0 y se conserva el estr.csv anterior")
            vacia = t / "vacia"
            ok(eb.main(["descargar", "--carpeta", str(vacia)]) == 0 and not (vacia / "estr.csv").exists(),
               "sin red y sin archivo previo, no se inventa ninguno")
        finally:
            eb.bajar = original
        log = pd.read_csv(carpeta / "descargas.csv")
        ok(len(log) == 7 and set(log["estado"].str.split(":").str[0]) == {"ok", "rechazada", "fallo"},
           "cada descarga queda anotada en descargas.csv (ok, rechazada o fallo)")
        ok(not list(carpeta.glob("*.tmp")), "la escritura es atómica: no quedan temporales")

    print("Resultado:", "todo correcto" if not fallos else f"{len(fallos)} fallos")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
