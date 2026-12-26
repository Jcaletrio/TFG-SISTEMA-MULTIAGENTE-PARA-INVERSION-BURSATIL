"""
Comprobación previa a cada ejecución de los agentes: configuración fijada y parada de la segunda línea.

Oficina: Front Office · Línea: primera línea (LoD1)
Propietario: Front Office (tfg-fo); las condiciones de parada las fija la Validación (parada.py)
Cuándo corre: cada noche laborable (22:35), desde ejecutar_agentes.sh, justo antes de lanzar TradingAgents
Lee: api_key/configuracion_agentes.env, el entorno del proceso y /srv/tfg/intercambio/parada/lod2/estado.json
Escribe: intercambio/parada/fo/ultima.txt (lo que se decidió y por qué; el PDF de Telegram lo lleva si hay parada)

Es el equivalente, para un sistema que no envía órdenes, de la «kill functionality» del RTS 6 de MiFID II: si la
segunda línea ha dicho que hay que parar (sello roto, modelo o parámetros distintos de los validados, dictamen de
adecuación «no adecuado»), o si la configuración del proceso no es la fijada, no se emiten recomendaciones esa noche
y queda escrito el motivo. Un estado de parada viejo o ausente no para (un fallo de la comprobación de la LoD2 de la
mañana no debe detener el estudio): se avisa.

Códigos de salida: 0 se puede ejecutar · 10 parada (no se lanzan los agentes).

Uso:
  python -m tfg.lod1_front_office.antes_de_ejecutar --config /srv/tfg/repo/api_key/configuracion_agentes.env \\
      --parada /srv/tfg/intercambio/parada/lod2/estado.json --salida /srv/tfg/intercambio/parada/fo/ultima.txt
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

import tfg.comun.gobierno as gb

CONFIG = gb.CONFIG_AGENTES


def decidir(config: Path, parada: Path, entorno: dict[str, str]) -> tuple[bool, list[str], list[str]]:
    """(ejecutar, motivos de parada, avisos)."""
    fijada = gb.leer_configuracion(config)
    motivos = [f"configuración fijada: {p}" for p in gb.problemas_configuracion(fijada)]
    motivos += [f"entorno distinto de lo fijado: {p}" for p in gb.comprobar_entorno(fijada, entorno)]
    parar, por_lod2, avisos = gb.leer_parada(parada)
    avisos = list(dict.fromkeys(gb.avisos_configuracion(fijada) + avisos))
    if parar:
        motivos += [f"parada de la segunda línea: {m}" for m in por_lod2]
    return not motivos, motivos, avisos


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="¿Se pueden lanzar los agentes esta noche?")
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--parada", default="/srv/tfg/intercambio/parada/lod2/estado.json")
    ap.add_argument("--salida", default="/srv/tfg/intercambio/parada/fo/ultima.txt")
    args = ap.parse_args(argv)
    ejecutar, motivos, avisos = decidir(Path(args.config), Path(args.parada), dict(os.environ))
    momento = datetime.now().strftime("%Y-%m-%d %H:%M")
    if ejecutar:
        texto = f"{momento} · agentes en marcha" + "".join(f"\n  aviso: {a}" for a in avisos)
    else:
        texto = (f"{momento} · RECOMENDACIONES SUSPENDIDAS por la gestión del riesgo de modelo:"
                 + "".join(f"\n  - {m}" for m in motivos) + "".join(f"\n  aviso: {a}" for a in avisos))
    try:
        Path(args.salida).parent.mkdir(parents=True, exist_ok=True)
        Path(args.salida).write_text(texto + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"  aviso: no se pudo escribir {args.salida} ({exc})", file=sys.stderr)
    print(texto, file=sys.stdout if ejecutar else sys.stderr)
    return 0 if ejecutar else 10


if __name__ == "__main__":
    sys.exit(main())
