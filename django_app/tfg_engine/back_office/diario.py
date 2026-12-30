"""
Back Office: el diario de decisiones del humano (lo que Javier anota antes de operar) y su resumen de Investing.
Siempre visible.

Dos copias:
  · la del portátil (rutas.DIARIO_LOCAL, la carpeta «diario» junto al repositorio): la que se escribe. Solo con los
    datos reales y solo con las funciones de maquina_virtual/portatil/diario.py (las mismas reglas que en la consola:
    escala del PM, universo, motivo obligatorio con la acción, «aprueba» solo si coincide con el PM, y solo se añaden
    filas al final);
  · la de la VM (intercambio/diario/ en la copia de Blob): la que aceptó la VM en su última ventana.
El estado de cada versión (pendiente, subida, aceptada o rechazada) sale de comparar las dos con las funciones de
maquina_virtual/diario_desde_blob.py (normalizar y es_ampliacion), las que usa la VM para aceptar o rechazar.
"""

from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import shutil
import tempfile
from pathlib import Path

from maquina_virtual import diario_desde_blob as vm_diario
from maquina_virtual.portatil import diario as portatil
from tfg_engine.datos import lector as L

ARCHIVOS = tuple(portatil.CABECERAS)                   # diario_decisiones.csv, investing.csv
ESCALA, ACCIONES, SENALES, VALORES = portatil.ESCALA, portatil.ACCIONES, portatil.SENALES, portatil.VALORES


def decisiones(raiz: Path):
    """intercambio/diario/diario_decisiones.csv (fecha, hora, valor, decisión, rating del PM, acción y motivo)."""
    return L.csv_de(L.base(raiz, "diario") / "diario_decisiones.csv")


def investing(raiz: Path):
    return L.csv_de(L.base(raiz, "diario") / "investing.csv")


def locales(carpeta: Path, nombre: str):
    """Una tabla de la copia del portátil."""
    return L.csv_de(Path(carpeta) / nombre, dtype=str, keep_default_na=False)


# ── escribir (con las funciones de la consola) ──────────────────────────────────────────────────────────────────
def _ejecutar(argumentos: list[str]) -> tuple[bool, str]:
    """Lanza maquina_virtual/portatil/diario.py con esos argumentos: (bien, lo que dijo)."""
    salida = io.StringIO()
    try:
        with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(salida):
            portatil.main(argumentos)
    except SystemExit as e:
        if isinstance(e.code, str):                    # raise SystemExit("motivo"): una regla del diario
            return False, e.code
        if e.code not in (0, None):                    # argparse: argumentos que no entiende
            return False, salida.getvalue().strip().splitlines()[-1] if salida.getvalue().strip() else "No se ha podido anotar"
    return True, salida.getvalue().strip()


def _argumentos_decision(valor: str, decision: str, pm: str, accion: str, motivo: str) -> list[str]:
    args = ["decision", valor, decision, f"--accion={accion}", f"--motivo={motivo}"]
    return args + ([f"--pm={pm}"] if pm else [])


def _probar(carpeta: Path, argumentos: list[str], nombre: str) -> tuple[bool, str, list[str]]:
    """Las mismas reglas sobre una copia temporal de la carpeta: dice si se puede añadir y qué fila quedaría, sin
    tocar el diario."""
    with tempfile.TemporaryDirectory(prefix="diario_") as tmp:
        origen = Path(carpeta) / nombre
        if origen.is_file():
            shutil.copyfile(origen, Path(tmp) / nombre)
        bien, mensaje = _ejecutar(["--carpeta", tmp, *argumentos])
        fila = []
        if bien:
            lineas = (Path(tmp) / nombre).read_text(encoding="utf-8").splitlines()
            fila = next(csv.reader([lineas[-1]])) if lineas else []
        return bien, mensaje, fila


def probar_decision(carpeta: Path, valor: str, decision: str, pm: str, accion: str, motivo: str):
    return _probar(carpeta, _argumentos_decision(valor, decision, pm, accion, motivo), "diario_decisiones.csv")


def anotar_decision(carpeta: Path, valor: str, decision: str, pm: str, accion: str, motivo: str):
    return _ejecutar(["--carpeta", str(carpeta), *_argumentos_decision(valor, decision, pm, accion, motivo)])


def probar_investing(carpeta: Path, valor: str, senal: str):
    return _probar(carpeta, ["investing", valor, senal], "investing.csv")


def anotar_investing(carpeta: Path, valor: str, senal: str):
    return _ejecutar(["--carpeta", str(carpeta), "investing", valor, senal])


def subir(carpeta: Path, cuenta: str) -> tuple[bool, str]:
    """«diario subir»: copia los dos archivos al contenedor «diario» (CLI de Azure, el usuario de Javier)."""
    return _ejecutar(["--carpeta", str(carpeta), "subir", "--cuenta", cuenta])


# ── estado de cada versión ──────────────────────────────────────────────────────────────────────────────────────
def huella(ruta: Path) -> str:
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest() if Path(ruta).is_file() else ""


def _filas(texto: str) -> int:
    return max(len([x for x in texto.split("\n") if x]) - 1, 0)


def estados(carpeta: Path, raiz: Path, subidas: dict[str, str] | None = None) -> list[dict]:
    """Por archivo: filas en el portátil y en la VM y en qué está la versión del portátil (según la última
    sincronización). `subidas` es la huella de lo último que se subió de cada archivo (la guarda la aplicación)."""
    subidas = subidas or {}
    estado_vm = L.leer_json(raiz, "diario_estado") or {}
    out = []
    for nombre in ARCHIVOS:
        local, vm = Path(carpeta) / nombre, L.base(raiz, "diario") / nombre
        texto_local = vm_diario.normalizar(local.read_bytes()) if local.is_file() else ""
        texto_vm = vm_diario.normalizar(vm.read_bytes()) if vm.is_file() else ""
        fila = {"archivo": nombre, "filas_portatil": _filas(texto_local), "filas_vm": _filas(texto_vm), "motivo": ""}
        rechazo = (estado_vm.get("rechazados") or {}).get(nombre)
        huella_norm = hashlib.sha256(texto_local.encode()).hexdigest()[:16]
        if not local.is_file():
            fila.update(estado="sin_diario", texto="Todavía no hay nada anotado en el portátil", tono="aviso")
        elif texto_local == texto_vm:
            fila.update(estado="aceptada", texto="Aceptada: la VM tiene esta misma versión", tono="bien")
        elif rechazo and (estado_vm.get("huella_rechazada") or {}).get(nombre) == huella_norm:
            fila.update(estado="rechazada", texto="Rechazada por la VM", tono="critico", motivo=rechazo)
        else:
            bien, motivo = vm_diario.es_ampliacion(texto_vm, texto_local)
            if not bien:
                fila.update(estado="no_amplia", texto="No amplía la copia de la VM: la rechazaría", tono="critico",
                            motivo=motivo)
            elif subidas.get(nombre) == huella(local):
                fila.update(estado="subida", texto="Subida: la VM la traerá en su próxima ventana", tono="aviso")
            else:
                n = fila["filas_portatil"] - fila["filas_vm"]
                fila.update(estado="pendiente", texto=f"Pendiente de subir ({n} fila{'s' if n != 1 else ''} nueva"
                                                      f"{'s' if n != 1 else ''})", tono="aviso")
        out.append(fila)
    return out
