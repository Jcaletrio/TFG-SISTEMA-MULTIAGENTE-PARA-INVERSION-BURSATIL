"""
La única puerta por la que la aplicación abre un archivo del sistema. Los lectores de cada oficina (tfg_engine/
front_office, back_office, middle_office, lod2, lod3, operacion y resultados) la usan siempre con la raíz del modo
(rutas.raiz(modo)) y la clave de la salida en rutas.py, nunca con una ruta suelta.

Defensas de la sombra, además del decorador @visible_desde de las vistas:
  · con la copia real (rutas.RESPALDO_LOCAL) y antes del fin de la sombra, abrir una salida SOMBRA lanza ErrorSombra,
    aunque una vista se equivocara de pestaña;
  · cada modo tiene su raíz y nunca la del otro (rutas.raiz).
El reloj y el fin de la sombra los pone la aplicación al arrancar (apps.py): así las pruebas que fijan el reloj valen
también aquí.

Lo que falta no es un error: devuelve None o una lista vacía y cada pestaña dice «aún no hay datos».
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from . import rutas, sombra


class ErrorSombra(Exception):
    """Se ha pedido una salida en sombra de la copia real antes del fin de la sombra."""


def _ahora() -> datetime:
    return datetime.now(sombra.ZONA)


reloj = _ahora                                   # la aplicación pone aquí su reloj (ui.ahora)
fin_sombra = lambda: sombra.FIN_SOMBRA_PLAN      # noqa: E731 - y aquí settings.FIN_SOMBRA


def es_real(raiz: Path) -> bool:
    """¿Es la copia real (la actual o una sincronización anterior rehecha en datos_locales/historial/)?"""
    r = Path(raiz).resolve()
    if r == rutas.RESPALDO_LOCAL.resolve():
        return True
    try:
        r.relative_to((rutas.DATOS_LOCALES / "historial").resolve())
        return True
    except ValueError:
        return False


def _obsidian_real(raiz: Path) -> Path:
    """Las notas de Obsidian de la copia real: su espejo, o el de la sincronización anterior que se está viendo."""
    r = Path(raiz)
    return rutas.OBSIDIAN_LOCAL if r.resolve() == rutas.RESPALDO_LOCAL.resolve() else r.parent / "obsidian"


def salida(clave: str) -> rutas.Salida:
    try:
        return rutas.POR_CLAVE[clave]
    except KeyError:
        raise KeyError(f"«{clave}» no es una salida de rutas.py") from None


def comprobar(raiz: Path, clave: str) -> rutas.Salida:
    """La salida, si se puede abrir con esa raíz en este momento; si no, ErrorSombra."""
    s = salida(clave)
    if s.visible == rutas.SOMBRA and es_real(raiz) and sombra.en_sombra(reloj(), fin_sombra()):
        raise ErrorSombra(f"«{clave}» está en sombra hasta el {fin_sombra():%d/%m/%Y}")
    return s


def base(raiz: Path, clave: str) -> Path:
    """La carpeta (o el archivo fijo) de la salida. Las notas de Obsidian reales vienen de su propio contenedor."""
    s = comprobar(raiz, clave)
    if s.contenedor == "obsidian" and es_real(raiz):
        return _obsidian_real(raiz)
    return Path(raiz) / s.prefijo


def ruta(raiz: Path, clave: str, **marcadores: str) -> Path:
    """La ruta de la salida con sus marcadores puestos (ruta(r, "recomendaciones", fecha=..., valor=...))."""
    s = comprobar(raiz, clave)
    texto = s.ruta
    for k, v in marcadores.items():
        texto = texto.replace(f"<{k}>", str(v))
    if "<" in texto:
        raise ValueError(f"faltan marcadores en {texto}")
    if s.contenedor == "obsidian" and es_real(raiz):
        return _obsidian_real(raiz) / texto[len(s.prefijo):]
    return Path(raiz) / texto


def _patron(s: rutas.Salida) -> str:
    return re.sub(r"<[a-z]+>", "*", s.ruta)


def archivos(raiz: Path, clave: str, patron: str | None = None) -> list[Path]:
    """Los archivos de la salida, ordenados por nombre. Sin `patron`, los que encajan con su ruta en rutas.py; con
    `patron` (por ejemplo "*/informe.md"), los de ese patrón dentro de su carpeta."""
    s = comprobar(raiz, clave)
    if patron is None and "<" not in s.ruta and not s.ruta.endswith("/"):
        p = base(raiz, clave)
        return [p] if p.is_file() else []
    carpeta = base(raiz, clave)
    if patron is None:
        patron = _patron(s)[len(s.prefijo):]
    if not carpeta.is_dir():
        return []
    return sorted((p for p in carpeta.glob(patron) if p.is_file()), key=lambda p: p.as_posix())


def _regex(s: rutas.Salida) -> re.Pattern:
    """Expresión que reconoce la ruta de la salida y captura sus marcadores (uno repetido debe valer lo mismo)."""
    vistos: set[str] = set()

    def sustituir(m: re.Match) -> str:
        n = m.group(1)
        if n in vistos:
            return f"(?P={n})"
        vistos.add(n)
        return f"(?P<{n}>[^/]+)"

    return re.compile(re.sub(r"<([a-z]+)>", sustituir, re.escape(s.ruta)) + "$")


def valores_de(raiz: Path, clave: str, marcador: str = "fecha") -> list[str]:
    """Los valores distintos de un marcador (las fechas con recomendaciones, por ejemplo), ordenados."""
    s = comprobar(raiz, clave)
    if f"<{marcador}>" not in s.ruta:
        raise ValueError(f"{clave} no tiene el marcador <{marcador}>")
    patron, carpeta = _regex(s), base(raiz, clave)
    vistos = set()
    for p in archivos(raiz, clave):
        m = patron.match(s.prefijo + p.relative_to(carpeta).as_posix())
        if m:
            vistos.add(m.group(marcador))
    return sorted(vistos)


def json_de(p: Path | None):
    if p is None or not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def jsonl_de(p: Path | None) -> list[dict]:
    if p is None or not p.is_file():
        return []
    filas = []
    for linea in p.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea:
            try:
                filas.append(json.loads(linea))
            except ValueError:
                continue
    return filas


def csv_de(p: Path | None, **opciones):
    import pandas as pd

    if p is None or not p.is_file() or p.stat().st_size == 0:
        return None
    try:
        return pd.read_csv(p, **opciones)
    except (OSError, ValueError, pd.errors.EmptyDataError):
        return None


def texto_de(p: Path | None) -> str | None:
    if p is None or not p.is_file():
        return None
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return None


def leer_json(raiz: Path, clave: str, **marcadores: str):
    return json_de(ruta(raiz, clave, **marcadores))


def leer_csv(raiz: Path, clave: str, **marcadores: str):
    return csv_de(ruta(raiz, clave, **marcadores))


def leer_texto(raiz: Path, clave: str, **marcadores: str) -> str | None:
    return texto_de(ruta(raiz, clave, **marcadores))


def ultimo(raiz: Path, clave: str, patron: str | None = None) -> Path | None:
    lista = archivos(raiz, clave, patron)
    return lista[-1] if lista else None


def ultima_carpeta(raiz: Path, clave: str, patron: str = "20*") -> Path | None:
    """La última subcarpeta de la salida (por nombre: las de instante y fecha se ordenan solas)."""
    carpeta = base(raiz, clave)
    if not carpeta.is_dir():
        return None
    hijas = sorted(p for p in carpeta.glob(patron) if p.is_dir())
    return hijas[-1] if hijas else None
