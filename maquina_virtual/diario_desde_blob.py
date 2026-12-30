"""
Diario del humano: lo traes del portátil a la VM, y solo se acepta si amplía el anterior.

Oficina: Infraestructura (root), al servicio del humano · Línea: fuera de las líneas (la LoD3 audita el resultado)
Propietario: root de la VM (tfg-vm-diario.service)
Cuándo corre: al empezar la ventana de noche (22:31, lunes a viernes), antes que nada de lo que lee el diario
Lee: el contenedor «diario» de la cuenta de almacenamiento (diario_decisiones.csv e investing.csv, que subes desde el
  portátil con maquina_virtual/portatil/diario.py subir) y la copia actual de /srv/tfg/intercambio/diario/
Escribe: /srv/tfg/intercambio/diario/{diario_decisiones.csv,investing.csv} (dueño: tu usuario; grupo tfg-bo; 0640, y
  las ACL de la carpeta dan lectura a tfg-fo, n8n y tfg-lod2, como antes); las versiones rechazadas en
  intercambio/diario/rechazados/; intercambio/estado/vm/diario.json (para el aviso)

Por qué existe: la VM solo está encendida de 22:30 a 23:30 y de 07:45 a 08:30, y tú decides durante el día, antes de
operar. El diario vive en tu portátil (una sola copia que editas tú) y la VM lo trae cada noche.

Regla «el diario solo se amplía», aplicada aquí y no solo auditada: una versión nueva se acepta si sus primeras líneas
son exactamente las de la copia actual (se pueden añadir filas al final, no cambiar ni borrar las que ya había). Si no,
se guarda aparte, no sustituye a la actual y te llega un aviso. Se normalizan los finales de línea, la marca BOM y la
codificación (UTF-8, o Windows-1252 si Excel guardó en ANSI), para que guardar desde Windows no cuente como un cambio.

Uso (root): PYTHONPATH=/srv/tfg/repo /usr/bin/python3 -m maquina_virtual.diario_desde_blob [--simulado]
Códigos de salida: 0 bien (también si no había nada nuevo) · 3 alguna versión rechazada · 4 Azure no respondió ·
5 configuración.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
try:  # solo existen en Linux (la VM); en otros sistemas el módulo se importa igual (pruebas de estructura)
    import pwd
    import grp
except ImportError:  # pragma: no cover
    pwd = grp = None
import sys
from datetime import datetime, timezone
from pathlib import Path

from maquina_virtual import azure_rest as az

ARCHIVOS = ("diario_decisiones.csv", "investing.csv")


def normalizar(datos: bytes) -> str:
    try:
        texto = datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = datos.decode("cp1252")
    lineas = [ln.rstrip("\r") for ln in texto.replace("\r\n", "\n").split("\n")]
    while lineas and not lineas[-1].strip():
        lineas.pop()
    return "\n".join(lineas) + ("\n" if lineas else "")


def es_ampliacion(actual: str, nuevo: str) -> tuple[bool, str]:
    a = [ln for ln in actual.split("\n") if ln != ""]
    n = [ln for ln in nuevo.split("\n") if ln != ""]
    if len(n) < len(a):
        return False, f"tiene {len(n)} líneas y la copia actual {len(a)} (se han borrado filas)"
    for i, (x, y) in enumerate(zip(a, n), start=1):
        if x != y:
            return False, f"la línea {i} ha cambiado («{x[:60]}» → «{y[:60]}»)"
    return True, ""


def escribir(ruta: Path, texto: str, usuario: str, grupo: str) -> None:
    tmp = ruta.with_name(f".{ruta.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
    os.chown(tmp, pwd.getpwnam(usuario).pw_uid, grp.getgrnam(grupo).gr_gid)
    os.replace(tmp, ruta)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Trae el diario del portátil (Blob) si solo amplía el anterior")
    ap.add_argument("--cuenta", default=os.environ.get("TFG_STORAGE", ""))
    ap.add_argument("--humano", default=os.environ.get("TFG_HUMANO", ""))
    ap.add_argument("--carpeta", default="/srv/tfg/intercambio/diario")
    ap.add_argument("--estado", default="/srv/tfg/intercambio/estado/vm/diario.json")
    ap.add_argument("--simulado", action="store_true")
    args = ap.parse_args(argv)
    if not args.cuenta or not args.humano:
        print("Faltan TFG_STORAGE o TFG_HUMANO en /etc/tfg/vm.env", file=sys.stderr)
        return 5
    carpeta = Path(args.carpeta)
    rechazados, aceptados, huellas = {}, [], {}
    for nombre in ARCHIVOS:
        try:
            datos = az.bajar_blob(args.cuenta, "diario", nombre)
        except az.ErrorAzure as exc:
            print(f"No se pudo traer {nombre}: {exc}", file=sys.stderr)
            return 4
        if datos is None:
            print(f"{nombre}: no está en el contenedor «diario» (todavía no lo has subido)")
            continue
        nuevo = normalizar(datos)
        ruta = carpeta / nombre
        actual = normalizar(ruta.read_bytes()) if ruta.is_file() else ""
        if nuevo == actual:
            print(f"{nombre}: sin cambios")
            continue
        bien, motivo = es_ampliacion(actual, nuevo)
        if not bien:
            huella = hashlib.sha256(nuevo.encode()).hexdigest()[:16]
            rechazados[nombre], huellas[nombre] = motivo, huella
            print(f"{nombre}: RECHAZADO, {motivo}", file=sys.stderr)
            if not args.simulado:
                destino = carpeta / "rechazados"
                destino.mkdir(exist_ok=True)
                escribir(destino / f"{nombre}.{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}", nuevo, args.humano, "tfg-bo")
            continue
        n_nuevas = len([x for x in nuevo.split("\n") if x]) - len([x for x in actual.split("\n") if x])
        print(f"{nombre}: {n_nuevas} filas nuevas")
        if not args.simulado:
            escribir(ruta, nuevo, args.humano, "tfg-bo")
        aceptados.append(nombre)
    if not args.simulado:
        estado = Path(args.estado)
        estado.parent.mkdir(parents=True, exist_ok=True)
        tmp = estado.with_suffix(".tmp")
        tmp.write_text(json.dumps({"momento_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                   "aceptados": aceptados, "rechazados": rechazados, "huella_rechazada": huellas},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.chmod(tmp, 0o644)
        tmp.replace(estado)
    return 3 if rechazados else 0


if __name__ == "__main__":
    sys.exit(main())
