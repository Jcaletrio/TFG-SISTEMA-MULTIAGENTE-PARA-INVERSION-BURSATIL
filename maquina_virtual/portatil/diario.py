"""
Tu diario en el portátil: añadir una decisión o el resumen de Investing.com con las reglas del estudio, y subirlo.

Oficina: el humano (decide y anota) · Línea: primera línea (LoD1); la conciliación y la LoD3 lo comprueban después
Propietario: tú, en tu portátil
Cuándo corre: cada vez que decides algo (antes de operar) y cuando anotas el resumen técnico de Investing.com
Lee: tu copia local del diario (por defecto, la carpeta «diario» junto al repositorio)
Escribe: añade filas al final de diario_decisiones.csv o investing.csv (nunca cambia ni borra una fila) y, con
  «subir», los copia al contenedor «diario» de la cuenta de almacenamiento (CLI de Azure, tu usuario), de donde la VM
  los trae al empezar cada ventana (maquina_virtual/diario_desde_blob.py)

Por qué un ayudante y no editar el CSV a mano: la VM solo acepta un diario que amplíe el anterior, línea a línea, y
Excel suele reescribir las fechas (05/01/2027 en vez de 2027-01-05) o las comillas al guardar, lo que cambia filas
antiguas y haría que la VM rechazara el diario. Este ayudante solo añade filas, ya validadas con la escala del
Portfolio Manager y el universo, y pone la fecha y la hora de Madrid del momento en que anotas (la conciliación
comprueba que anotaste antes de ejecutar).

Uso (en la carpeta del repositorio; Python 3.12, solo librería estándar):
  python -m maquina_virtual.portatil.diario decision NVDA Overweight --pm Buy --accion modifica --motivo "menos peso hasta resultados"
  python -m maquina_virtual.portatil.diario investing NVDA "Strong Buy"
  python -m maquina_virtual.portatil.diario subir --cuenta sttfg2xxxx
  python -m maquina_virtual.portatil.diario ver
Opciones comunes: --carpeta (dónde está tu diario), --fecha y --hora (solo para anotar algo de otro momento: queda
como lo escribas y la conciliación lo juzga).
"""

from __future__ import annotations

import argparse
import csv
import io
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("Europe/Madrid")
VALORES = ("ANT", "AMD", "QBTS", "INTC", "IONQ", "3350.T", "NFLX", "NVDA", "ORCL", "QNC")
ESCALA = ("Buy", "Overweight", "Hold", "Underweight", "Sell")
ESPANOL = {"comprar": "Buy", "sobreponderar": "Overweight", "mantener": "Hold", "infraponderar": "Underweight",
           "vender": "Sell"}
ACCIONES = ("aprueba", "modifica", "rechaza")
SENALES = ("Strong Buy", "Buy", "Neutral", "Sell", "Strong Sell")
CABECERAS = {"diario_decisiones.csv": ["fecha", "hora", "valor", "decision", "rating_pm", "accion", "motivo"],
             "investing.csv": ["fecha", "valor", "horizonte", "senal"]}


def escala(x: str | None) -> str:
    if not x:
        return ""
    for e in ESCALA:
        if x.strip().lower() == e.lower():
            return e
    if x.strip().lower() in ESPANOL:
        return ESPANOL[x.strip().lower()]
    raise SystemExit(f"«{x}» no es de la escala del PM: {', '.join(ESCALA)} (o en español)")


def anadir(ruta: Path, fila: list[str]) -> None:
    cab = CABECERAS[ruta.name]
    nuevo = not ruta.exists() or ruta.stat().st_size == 0
    if not nuevo:
        datos = ruta.read_bytes()
        primera = datos.decode("utf-8-sig").splitlines()[0] if datos else ""
        if primera.split(",")[:len(cab)] != cab:
            raise SystemExit(f"{ruta} no tiene la cabecera esperada ({','.join(cab)})")
        if datos and not datos.endswith(b"\n"):
            with ruta.open("ab") as f:
                f.write(b"\n")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    if nuevo:
        w.writerow(cab)
    w.writerow(fila)
    with ruta.open("a", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())
    print(f"Añadido a {ruta.name}: {','.join(fila)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Diario del humano en el portátil")
    ap.add_argument("--carpeta", default=str(Path.cwd().parent / "diario"), help="carpeta de tu diario local")
    sub = ap.add_subparsers(dest="orden", required=True)
    d = sub.add_parser("decision")
    d.add_argument("valor")
    d.add_argument("decision")
    d.add_argument("--pm", help="rating del Portfolio Manager que tenías delante (PDF de Telegram)")
    d.add_argument("--accion", choices=ACCIONES)
    d.add_argument("--motivo", default="")
    d.add_argument("--fecha")
    d.add_argument("--hora")
    i = sub.add_parser("investing")
    i.add_argument("valor")
    i.add_argument("senal")
    i.add_argument("--fecha")
    s = sub.add_parser("subir")
    s.add_argument("--cuenta", required=True, help="cuenta de almacenamiento del Sistema 2 (sttfg2...)")
    sub.add_parser("ver")
    args = ap.parse_args(argv)
    carpeta = Path(args.carpeta).expanduser()
    carpeta.mkdir(parents=True, exist_ok=True)
    ahora = datetime.now(ZONA)

    if args.orden == "decision":
        valor = args.valor.upper()
        if valor not in VALORES:
            raise SystemExit(f"«{args.valor}» no está en el universo: {', '.join(VALORES)}")
        dec, pm = escala(args.decision), escala(args.pm)
        if args.accion and not args.motivo.strip():
            raise SystemExit("Con --accion hace falta --motivo (también al aprobar: es la prueba de que lo revisaste)")
        if args.accion == "aprueba" and pm and dec != pm:
            raise SystemExit("«aprueba» exige que tu decisión sea la del PM; si es otra, usa «modifica»")
        anadir(carpeta / "diario_decisiones.csv",
               [args.fecha or ahora.date().isoformat(), args.hora or ahora.strftime("%H:%M"), valor, dec, pm,
                args.accion or "", args.motivo.replace("\n", " ").strip()])
    elif args.orden == "investing":
        valor = args.valor.upper()
        if valor not in VALORES:
            raise SystemExit(f"«{args.valor}» no está en el universo: {', '.join(VALORES)}")
        senal = next((x for x in SENALES if x.lower() == args.senal.strip().lower()), None)
        if not senal:
            raise SystemExit(f"Señal no válida: {', '.join(SENALES)}")
        anadir(carpeta / "investing.csv", [args.fecha or ahora.date().isoformat(), valor, "diario", senal])
    elif args.orden == "ver":
        for n in CABECERAS:
            r = carpeta / n
            print(f"--- {n}" + ("" if r.exists() else " (todavía no existe)"))
            if r.exists():
                print("\n".join(r.read_text(encoding="utf-8").splitlines()[-10:]))
    else:
        az = shutil.which("az") or shutil.which("az.cmd")
        if not az:
            raise SystemExit("No encuentro la CLI de Azure (az). Instálala: winget install Microsoft.AzureCLI")
        for n in CABECERAS:
            r = carpeta / n
            if not r.exists():
                continue
            orden = [az, "storage", "blob", "upload", "--auth-mode", "login", "--account-name", args.cuenta,
                     "--container-name", "diario", "--name", n, "--file", str(r), "--overwrite", "--only-show-errors",
                     "--content-type", "text/csv; charset=utf-8"]
            if subprocess.run(orden).returncode != 0:
                raise SystemExit(f"No se pudo subir {n} (¿az login? ¿rol Storage Blob Data Contributor?)")
            print(f"Subido {n}. La VM lo traerá al empezar su próxima ventana de noche (22:31, lunes a viernes).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
