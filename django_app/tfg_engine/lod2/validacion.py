"""LoD2, validación: el sello, la robustez, la sensibilidad, la auditoría de cifras, el control de anticipación, la
adecuación y las fichas de los modelos. Todo en sombra con los datos reales hasta el 01/02/2027."""

from __future__ import annotations

from pathlib import Path

from tfg_engine.datos import lector as L

CLAVES = ("sello_lod2", "robustez", "sensibilidad", "auditoria_cifras", "control_anticipacion", "adecuacion",
          "fichas_modelos")


def sello(raiz: Path) -> dict | None:
    return L.json_de(L.base(raiz, "sello_lod2") / "sello.json")


def informe(raiz: Path, clave: str, nombre: str = "informe.md") -> str | None:
    if clave not in CLAVES:
        raise KeyError(clave)
    p = L.base(raiz, clave) / nombre
    return L.texto_de(p if p.is_file() else L.ultimo(raiz, clave, f"**/{nombre}"))


def tablas(raiz: Path, clave: str) -> dict[str, Path]:
    if clave not in CLAVES:
        raise KeyError(clave)
    return {p.stem: p for p in L.archivos(raiz, clave, "**/*.csv")}


# ── Fase 6: la parte de febrero de Validación (LoD2) ────────────────────────────────────────────────────────────
SEMAFOROS = ("verde", "ámbar", "rojo")
RESULTADOS_PUNTO = ("cumple", "cumple con limitaciones", "no cumple", "sin evidencia")


def _semaforo(texto) -> str | None:
    t = str(texto or "").strip().lower()
    return {"ambar": "ámbar", "amarillo": "ámbar"}.get(t, t) if t else None


def seguimiento_historial(raiz: Path) -> dict:
    """El seguimiento de los modelos de cada noche como indicador × fecha (semáforo), los visibles en enero y los que
    estaban en sombra, de los JSON de seguimiento_modelos.py."""
    fechas: set[str] = set()
    filas: dict[str, dict[str, str | None]] = {}
    for clave, grupo in (("seguimiento_visible", "visible"), ("seguimiento_sombra", "sombra")):
        for p in L.archivos(raiz, clave, "20*.json"):
            d = L.json_de(p) or {}
            fecha = str(d.get("fecha") or p.stem)[:10]
            fechas.add(fecha)
            for i in d.get("indicadores") or []:
                nombre = str(i.get("indicador"))
                filas.setdefault((grupo, nombre), {})[fecha] = _semaforo(i.get("semaforo"))
    orden = sorted(fechas)
    return {"fechas": orden, "filas": [{"grupo": g, "indicador": n, "estados": [v.get(f) for f in orden]}
                                       for (g, n), v in filas.items()]}


def adecuacion(raiz: Path) -> dict[str, dict]:
    """Los dictámenes de adecuación (adecuacion_modelos.py): momento (inicial, final) → {"fecha", "tabla" (dictamen.csv:
    id, modelo, punto, nombre, resultado, evidencia, umbral, dictamen), "json", "informe"}."""
    out = {}
    carpeta = L.base(raiz, "adecuacion")
    if not carpeta.is_dir():
        return out
    for d in sorted(p for p in carpeta.iterdir() if p.is_dir()):
        momento = d.name.split("_", 1)[-1]
        out[momento] = {"fecha": d.name[:10], "tabla": L.csv_de(d / "dictamen.csv"),
                        "json": L.json_de(d / "dictamen.json"), "informe": L.texto_de(d / "informe.md")}
    return out


def repetibilidad(raiz: Path) -> dict | None:
    return L.json_de(L.base(raiz, "robustez") / "repetibilidad" / "repetibilidad.json")


def informes_robustez(raiz: Path) -> dict[str, str]:
    """Los informes de robustez.py por análisis (repetibilidad, retraso, sin un valor, fiabilidad)."""
    carpeta = L.base(raiz, "robustez")
    return {p.parent.name: L.texto_de(p) for p in sorted(carpeta.glob("*/informe.md"))} if carpeta.is_dir() else {}


def sensibilidad(raiz: Path) -> dict:
    """sensibilidad_agentes.py evaluar: resultados.csv (una fila por perturbación), estado.json e informe."""
    carpeta = L.base(raiz, "sensibilidad")
    return {"tabla": L.csv_de(carpeta / "resultados.csv"), "estado": L.json_de(carpeta / "estado.json"),
            "informe": L.texto_de(carpeta / "informe.md")}


def cifras(raiz: Path) -> dict[str, dict]:
    """auditoria_cifras.py por agente (mercado, fundamental): estado.json e informe."""
    carpeta = L.base(raiz, "auditoria_cifras")
    if not carpeta.is_dir():
        return {}
    return {d.name: {"estado": L.json_de(d / "estado.json"), "informe": L.texto_de(d / "informe.md")}
            for d in sorted(p for p in carpeta.iterdir() if p.is_dir())}


def anticipacion(raiz: Path) -> dict[str, dict]:
    """control_anticipacion.py por análisis (registro, memoria del modelo): estado.json e informe."""
    carpeta = L.base(raiz, "control_anticipacion")
    if not carpeta.is_dir():
        return {}
    return {d.name: {"estado": L.json_de(d / "estado.json"), "informe": L.texto_de(d / "informe.md")}
            for d in sorted(p for p in carpeta.iterdir() if p.is_dir())}
