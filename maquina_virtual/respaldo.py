"""
Copia de seguridad diaria a Azure Blob Storage y espejo de las notas de Obsidian para el portátil.

Oficina: Infraestructura (root) · Línea: fuera de las líneas
Propietario: root de la VM (tfg-vm-respaldo.service)
Cuándo corre: al final del cierre del día (hacia las 23:08, lunes a viernes) y de la ventana mensual
Lee: /srv/tfg/{fo,bo,mo,lod2,lod3,intercambio} (sin cachés ni temporales) y /etc/tfg/vm.env (TFG_STORAGE)
Escribe: en la cuenta de almacenamiento, el contenedor «respaldo» (todo, con la misma ruta relativa a /srv/tfg) y el
  contenedor «obsidian» (solo intercambio/obsidian, que copia_obsidian descarga en tu portátil en solo lectura);
  /var/lib/tfg-respaldo/manifiesto.json (qué se subió) e intercambio/estado/vm/respaldo.json (resumen sin secretos)

Incremental: solo sube lo que cambió desde la última vez (tamaño, fecha y huella SHA-256). La cuenta tiene activado el
control de versiones de blobs, así que un archivo que cambia conserva sus versiones anteriores (90 días). El coste es
de céntimos al mes: unos pocos GB en el nivel «Hot» con redundancia local.

El contenedor «respaldo» incluye las carpetas en sombra (mo/, fo/limites, lod2/...). Igual que en la VM, solo se pueden
abrir con permisos de administrador; durante enero no las abras (H4).

Uso (root): PYTHONPATH=/srv/tfg/repo /usr/bin/python3 -m maquina_virtual.respaldo [--simulado]
Códigos de salida: 0 todo subido · 3 algún archivo no se subió (se reintenta la próxima vez) · 5 configuración.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from maquina_virtual import azure_rest as az

RAIZ = Path("/srv/tfg")
CARPETAS = ("fo", "bo", "mo", "lod2", "lod3", "intercambio")
EXCLUIR = ("*/cache/*", "*/.cache/*", "*.tmp", "*/__pycache__/*", "*.pyc", "*/lost+found/*")
MANIFIESTO = Path("/var/lib/tfg-respaldo/manifiesto.json")
TIPOS = {".md": "text/markdown; charset=utf-8", ".csv": "text/csv; charset=utf-8", ".json": "application/json",
         ".jsonl": "application/x-ndjson", ".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8"}


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def archivos(raiz: Path):
    for carpeta in CARPETAS:
        base = raiz / carpeta
        if not base.is_dir():
            continue
        for dirpath, dirnames, nombres in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in ("cache", ".cache", "__pycache__", "lost+found")]
            for n in nombres:
                p = Path(dirpath) / n
                rel = p.relative_to(raiz).as_posix()
                if p.is_symlink() or not p.is_file() or any(fnmatch.fnmatch("/" + rel, pat) for pat in EXCLUIR):
                    continue
                yield p, rel


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Copia incremental a Azure Blob y espejo de Obsidian")
    ap.add_argument("--raiz", default=str(RAIZ))
    ap.add_argument("--cuenta", default=os.environ.get("TFG_STORAGE", ""))
    ap.add_argument("--manifiesto", default=str(MANIFIESTO))
    ap.add_argument("--estado", default=str(RAIZ / "intercambio" / "estado" / "vm" / "respaldo.json"))
    ap.add_argument("--simulado", action="store_true", help="dice qué subiría, sin subir nada")
    args = ap.parse_args(argv)
    if not args.cuenta:
        print("Falta TFG_STORAGE en /etc/tfg/vm.env", file=sys.stderr)
        return 5
    raiz, ruta_man = Path(args.raiz), Path(args.manifiesto)
    try:
        previo = json.loads(ruta_man.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previo = {}
    nuevo, subidos, iguales, fallos, bytes_ = {}, 0, 0, [], 0
    for p, rel in archivos(raiz):
        st = p.stat()
        firma = previo.get(rel)
        if firma and firma[0] == st.st_size and firma[1] == st.st_mtime_ns:
            nuevo[rel] = firma
            iguales += 1
            continue
        huella = sha256(p)
        if firma and firma[2] == huella:
            nuevo[rel] = [st.st_size, st.st_mtime_ns, huella]
            iguales += 1
            continue
        if args.simulado:
            print(f"subiría {rel}")
            continue
        try:
            datos = p.read_bytes()
            tipo = TIPOS.get(p.suffix.lower(), "application/octet-stream")
            az.subir_blob(args.cuenta, "respaldo", rel, datos, tipo)
            if rel.startswith("intercambio/obsidian/"):
                az.subir_blob(args.cuenta, "obsidian", rel[len("intercambio/obsidian/"):], datos, tipo)
            nuevo[rel] = [st.st_size, st.st_mtime_ns, huella]
            subidos += 1
            bytes_ += len(datos)
        except (az.ErrorAzure, OSError) as exc:
            fallos.append(f"{rel}: {exc}")
    if args.simulado:
        return 0
    ruta_man.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = ruta_man.with_suffix(".tmp")
    tmp.write_text(json.dumps(nuevo), encoding="utf-8")
    tmp.replace(ruta_man)
    resumen = {"momento_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "subidos": subidos,
               "sin_cambios": iguales, "fallos": len(fallos), "mb_subidos": round(bytes_ / 1e6, 2),
               "primeros_fallos": [f.split(":", 1)[0] for f in fallos[:10]]}
    destino = Path(args.estado)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.with_suffix(".tmp").write_text(json.dumps(resumen, indent=1), encoding="utf-8")
    os.chmod(destino.with_suffix(".tmp"), 0o644)
    destino.with_suffix(".tmp").replace(destino)
    print(f"Respaldo: {subidos} subidos ({resumen['mb_subidos']} MB), {iguales} sin cambios, {len(fallos)} fallos.")
    for f in fallos[:20]:
        print(f"  ✘ {f}", file=sys.stderr)
    return 3 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
