"""
Tipo libre de riesgo del TFG: descarga cada día el €STR del portal de datos del BCE.

Oficina: Back Office · Línea: primera línea (LoD1)
Propietario: Back Office (tfg-bo)
Cuándo corre: cada noche laborable, en el cierre del día (hacia las 23:05), en tfg-bo-estr, antes del libro de carteras (y en cualquier
  periodo posterior, igual)
Lee: la API pública del portal de datos del BCE (sin clave ni credenciales), o un CSV descargado a mano (--archivo)
Escribe: estr/estr.csv (fecha,tipo en %) y estr/descargas.csv (una línea por descarga, con su SHA-256)

El €STR (euro short-term rate) es el tipo de interés al que los bancos de la zona del euro se prestan dinero sin
garantía de un día para otro. Lo calcula y publica el BCE cada día hábil a las 8:00 (hora de Fráncfort), con las
operaciones del día hábil anterior; es la referencia del «dinero sin riesgo» en euros. El TFG lo usa como tipo libre
de riesgo de Sharpe, Sortino y Omega (plan, apartado 9): la media del periodo, con la convención diaria
(1 + r)^(1/252) − 1, que aplica tfg.comun.rendimiento en todos los scripts.

Serie: EST.B.EU000A2X2A25.WT (media recortada ponderada por volumen, en %, diaria de días hábiles). La fecha de cada
dato es la de las operaciones, como en el portal. Cada noche se descarga la serie entera desde el 1/10/2019 (unas
1.900 filas): así se recogen también las correcciones del BCE. Reglas:
  - Un fallo de red o una respuesta rara no rompen la noche: se conserva el estr.csv anterior y se avisa (código 0,
    para que el libro y Trade Republic sigan corriendo).
  - No se sobrescribe con una serie que acabe antes que la guardada o tenga menos filas (respuesta truncada), ni con
    valores fuera de −2 % a 10 % o fechas repetidas.
  - La escritura es atómica (archivo temporal y renombrado): el libro nunca lee un estr.csv a medias.

Uso:
  python -m tfg.lod1_back_office.estr_bce descargar --carpeta /srv/tfg/bo/estr
  python -m tfg.lod1_back_office.estr_bce descargar --carpeta estr --archivo descarga_del_portal.csv   (sin red)
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

URL = "https://data-api.ecb.europa.eu/service/data/EST/B.EU000A2X2A25.WT"
DESDE = "2019-10-01"                 # primer día publicado del €STR
MINIMO, MAXIMO = -2.0, 10.0          # en %: fuera de aquí, la respuesta no es fiable
COLUMNAS = ["fecha", "tipo"]


def bajar(desde: str = DESDE, timeout: int = 60) -> bytes:
    """CSV de la serie tal como lo da la API (formato csvdata del portal de datos del BCE)."""
    url = f"{URL}?format=csvdata&startPeriod={desde}"
    req = urllib.request.Request(url, headers={"User-Agent": "TFG-sistema-multiagente/1.0 (Back Office, solo lectura)",
                                               "Accept": "text/csv"})
    with urllib.request.urlopen(req, timeout=timeout) as r:      # noqa: S310 — URL fija del BCE, https
        return r.read()


def leer_bce(contenido: bytes) -> pd.DataFrame:
    """fecha,tipo a partir del CSV del portal (columnas TIME_PERIOD y OBS_VALUE). Valida antes de devolver."""
    d = pd.read_csv(io.BytesIO(contenido))
    if not {"TIME_PERIOD", "OBS_VALUE"} <= set(d.columns):
        raise ValueError(f"la respuesta no trae TIME_PERIOD y OBS_VALUE (columnas: {list(d.columns)[:8]})")
    out = pd.DataFrame({"fecha": pd.to_datetime(d["TIME_PERIOD"], errors="coerce"),
                        "tipo": pd.to_numeric(d["OBS_VALUE"], errors="coerce")}).dropna()
    return validar(out)


def validar(d: pd.DataFrame) -> pd.DataFrame:
    if d.empty:
        raise ValueError("la serie llega vacía")
    if d["fecha"].duplicated().any():
        raise ValueError(f"fechas repetidas: {sorted(d.loc[d['fecha'].duplicated(), 'fecha'].dt.date.astype(str))[:3]}")
    fuera = d[(d["tipo"] < MINIMO) | (d["tipo"] > MAXIMO)]
    if len(fuera):
        raise ValueError(f"{len(fuera)} valores fuera de {MINIMO} % a {MAXIMO} %: {fuera['tipo'].head(3).tolist()}")
    return d.sort_values("fecha").reset_index(drop=True)


def guardado(ruta: Path) -> pd.DataFrame | None:
    if not ruta.exists():
        return None
    d = pd.read_csv(ruta, parse_dates=["fecha"])
    return d if {"fecha", "tipo"} <= set(d.columns) and len(d) else None


def aceptable(nueva: pd.DataFrame, vieja: pd.DataFrame | None) -> str | None:
    """Motivo para no sobrescribir, o None."""
    if vieja is None:
        return None
    if nueva["fecha"].max() < vieja["fecha"].max():
        return (f"la serie descargada acaba el {nueva['fecha'].max().date()} y la guardada el "
                f"{vieja['fecha'].max().date()}")
    comunes = vieja[vieja["fecha"] >= nueva["fecha"].min()]
    if len(nueva) < len(comunes):
        return f"la serie descargada tiene {len(nueva)} filas y la guardada {len(comunes)} en el mismo tramo"
    return None


def escribir(d: pd.DataFrame, ruta: Path) -> str:
    """Escritura atómica; devuelve el SHA-256 del archivo escrito."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    texto = d.assign(fecha=d["fecha"].dt.strftime("%Y-%m-%d"))[COLUMNAS].to_csv(index=False, float_format="%.3f")
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(texto, encoding="utf-8")
    os.replace(tmp, ruta)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def anotar(carpeta: Path, origen: str, estado: str, filas: int, ultima: str, huella: str) -> None:
    ruta = carpeta / "descargas.csv"
    nuevo = not ruta.exists()
    with open(ruta, "a", encoding="utf-8") as f:
        if nuevo:
            f.write("momento_utc,origen,estado,filas,ultima_fecha,sha256\n")
        f.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')},{origen},{estado},{filas},{ultima},{huella}\n")


def descargar(args) -> int:
    carpeta = Path(args.carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / "estr.csv"
    vieja = guardado(ruta)
    origen = args.archivo or URL
    try:
        contenido = Path(args.archivo).read_bytes() if args.archivo else bajar(args.desde, args.timeout)
        nueva = leer_bce(contenido)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, pd.errors.ParserError) as exc:
        print(f"  aviso: no se pudo actualizar el €STR ({exc}); se conserva el estr.csv anterior"
              + ("" if vieja is not None else " (no hay ninguno: los scripts usarán 0 % y lo dirán)"))
        anotar(carpeta, origen, f"fallo: {type(exc).__name__}", 0, "-", "-")
        return 0
    motivo = aceptable(nueva, vieja)
    if motivo:
        print(f"  aviso: no se sobrescribe estr.csv: {motivo}")
        anotar(carpeta, origen, "rechazada", len(nueva), str(nueva["fecha"].max().date()), "-")
        return 0
    if vieja is not None:                       # lo anterior al tramo descargado se conserva
        nueva = pd.concat([vieja[vieja["fecha"] < nueva["fecha"].min()][COLUMNAS], nueva], ignore_index=True)
    huella = escribir(nueva, ruta)
    ultima = nueva["fecha"].max()
    anotar(carpeta, origen, "ok", len(nueva), str(ultima.date()), huella)
    print(f"€STR: {len(nueva)} días, del {nueva['fecha'].min().date()} al {ultima.date()} (último: "
          f"{nueva['tipo'].iloc[-1]:.3f} %) → {ruta}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="€STR del BCE: el tipo libre de riesgo del TFG")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("descargar", help="descarga la serie y actualiza estr.csv")
    d.add_argument("--carpeta", default="estr")
    d.add_argument("--desde", default=DESDE)
    d.add_argument("--archivo", help="CSV del portal de datos del BCE descargado a mano (en vez de la API)")
    d.add_argument("--timeout", type=int, default=60)
    args = ap.parse_args(argv)
    return descargar(args)


if __name__ == "__main__":
    sys.exit(main())
