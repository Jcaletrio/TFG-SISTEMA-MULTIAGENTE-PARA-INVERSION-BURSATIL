"""LoD3: la cadena de huellas y su cabeza (visibles siempre) y el informe de auditoría (en sombra con los reales)."""

from __future__ import annotations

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
