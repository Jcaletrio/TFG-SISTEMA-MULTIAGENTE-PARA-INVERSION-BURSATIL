"""
Lanza un script del repositorio con el reloj fijado en un momento del estudio de prueba. Solo lo usa demo.py.

Algunos scripts sellados escriben «ahora» en sus salidas: la hora de la captura del consenso, el «Generado el» del PDF,
el momento de una emisión de los modelos de referencia. En el estudio de prueba ese «ahora» tiene que ser el de la
noche o la mañana que se simula, no el del día en que se generan los datos.

Este lanzador importa el script, sustituye las clases datetime y date por otras con el reloj fijado en los módulos del
repositorio ya cargados (tfg, n8n_telegram, api_key y trade_republic) y llama a su main(). No toca el código sellado ni
nada de lo que mide: solo la hora que escribe. Los scripts que no tienen main() se lanzan tal cual.

Uso: python -m tfg_engine.datos.reloj <momento ISO con zona> <módulo> [argumentos del script…]
"""

from __future__ import annotations

import datetime as _dt
import importlib
import runpy
import sys
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("Europe/Madrid")
PAQUETES = ("tfg", "n8n_telegram", "api_key", "trade_republic")


def clases(momento: _dt.datetime) -> tuple[type, type]:
    """Subclases de datetime y date cuyo «ahora» es `momento` (que lleva zona)."""
    if momento.tzinfo is None:
        raise ValueError("el momento del reloj tiene que llevar zona horaria")

    class DatetimeFijo(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return momento.astimezone(tz) if tz is not None else momento.astimezone(ZONA).replace(tzinfo=None)

        @classmethod
        def utcnow(cls):
            return momento.astimezone(_dt.timezone.utc).replace(tzinfo=None)

        @classmethod
        def today(cls):
            return cls.now()

    class DateFijo(_dt.date):
        @classmethod
        def today(cls):
            return momento.astimezone(ZONA).date()

    return DatetimeFijo, DateFijo


def fijar(momento: _dt.datetime) -> int:
    """Pone el reloj fijado en los módulos del repositorio cargados; devuelve cuántos ha cambiado."""
    fijo_dt, fijo_d = clases(momento)
    cambiados = 0
    for nombre, modulo in list(sys.modules.items()):
        if modulo is None or nombre.split(".")[0] not in PAQUETES:
            continue
        if getattr(modulo, "datetime", None) is _dt.datetime:
            modulo.datetime = fijo_dt
            cambiados += 1
        if getattr(modulo, "date", None) is _dt.date:
            modulo.date = fijo_d
            cambiados += 1
    return cambiados


def lanzar(momento: str, nombre: str, argumentos: list[str]) -> int:
    instante = _dt.datetime.fromisoformat(momento)
    modulo = importlib.import_module(nombre)
    sys.argv = [nombre, *argumentos]
    if not callable(getattr(modulo, "main", None)):
        runpy.run_module(nombre, run_name="__main__", alter_sys=True)
        return 0
    fijar(instante)
    resultado = modulo.main()
    return resultado if isinstance(resultado, int) else 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        sys.exit(2)
    sys.exit(lanzar(sys.argv[1], sys.argv[2], sys.argv[3:]))
