"""LoD3: la cadena de huellas y su cabeza (visibles siempre) y el informe de auditoría (en sombra con los reales)."""

from __future__ import annotations

import re
from pathlib import Path

from tfg_engine.datos import lector as L


def cabeza(raiz: Path) -> str | None:
    texto = L.leer_texto(raiz, "cabeza")
    return texto.strip() if texto else None


def cadena(raiz: Path):
    """cadena.csv, todo como texto: una huella hexadecimal que solo tuviera cifras no debe leerse como número."""
    return L.csv_de(L.ruta(raiz, "cadena"), dtype=str, keep_default_na=False)


def informe(raiz: Path) -> str | None:
    return L.leer_texto(raiz, "informe_lod3")


def eslabones(raiz: Path) -> list[dict]:
    """La cadena de huellas con la comprobación de cada eslabón: enlaza con el anterior y es la huella de sus datos
    (con auditoria_lod3.eslabon, la función que lo calcula en la VM). Los manifiestos no se copian al portátil: su
    huella se comprueba en la VM (auditoria_lod3.py verificar)."""
    from tfg.lod3_auditoria.auditoria_lod3 import GENESIS, eslabon

    tabla = cadena(raiz)
    if tabla is None:
        return []
    out, anterior = [], GENESIS
    for i, f in enumerate(tabla.astype(str).to_dict("records"), start=1):
        enlaza = f.get("eslabon_anterior") == anterior and str(f.get("n")) == str(i)
        try:
            propia = eslabon(f["eslabon_anterior"], int(f["n"]), f["momento_utc"], f["huella_manifiesto"]) == f["eslabon"]
        except (KeyError, ValueError):
            propia = False
        out.append({"n": f.get("n"), "momento_utc": f.get("momento_utc"), "archivos": f.get("archivos"),
                    "eslabon": f.get("eslabon", ""), "corto": f.get("eslabon", "")[:16],
                    "verifica": enlaza and propia,
                    "motivo": "" if enlaza and propia else ("no enlaza con el anterior" if not enlaza
                                                             else "no es la huella de sus datos")})
        anterior = f.get("eslabon", "")
    return out


# ── El informe de auditoría como datos (fase 6) ─────────────────────────────────────────────────────────────────
GRAVEDADES = ("Alta", "Media", "Informativa")
_FILA = re.compile(r"^\|\s*(L3-\d+)\s*\|\s*(.*?)\s*\|\s*(Alta|Media|Informativa)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*$")


def resumen(raiz: Path) -> dict | None:
    """informe_lod3.md leído como datos, sin recalcular nada: fecha, periodo, dictamen y los hallazgos de cada apartado
    (las filas de sus tablas; el informe numera los hallazgos desde L3-01 en cada apartado)."""
    texto = informe(raiz)
    if not texto:
        return None
    cab = re.search(r"Fecha:\s*(.+?)\s*·\s*Periodo:\s*(\S+)\s+a\s+(\S+)", texto)
    dic = re.search(r"##\s*1\.\s*Dictamen\s+\*\*(.+?)\.\*\*\s*(.*)", texto)
    hallazgos, apartados, apartado = [], [], ""
    for linea in texto.splitlines():
        m = re.match(r"^##\s*(\d+)\.\s*(.+?)\s*$", linea)
        if m:
            apartado = m.group(2)
            if int(m.group(1)) >= 3:              # 1 y 2 son el dictamen y el alcance
                apartados.append(apartado)
            continue
        m = _FILA.match(linea)
        if m:
            hallazgos.append({"apartado": apartado, "id": m.group(1), "ambito": m.group(2), "gravedad": m.group(3),
                              "hallazgo": m.group(4), "evidencia": m.group(5)})
    return {"fecha": cab.group(1) if cab else None, "inicio": cab.group(2) if cab else None,
            "fin": cab.group(3) if cab else None, "dictamen": dic.group(1) if dic else None,
            "detalle": dic.group(2).strip() if dic else "", "apartados": apartados, "hallazgos": hallazgos}
