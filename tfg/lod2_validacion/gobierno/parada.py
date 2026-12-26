"""
Parada de las recomendaciones (equivalente a la «kill functionality» del RTS 6 para un sistema sin órdenes).

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2): es la única que decide parar; el Front Office solo lo cumple
Cuándo corre: cada mañana de martes a sábado, en tfg-lod2-comprobar, al final (después del inventario y del seguimiento); su estado vale
  para la ejecución siguiente de los agentes
Lee: configuración fijada, sello de la LoD2, comprobación del inventario de la noche, dictamen de adecuación
Escribe: /srv/tfg/intercambio/parada/lod2/estado.json (lo leen el Front Office, antes de lanzar los agentes, y Telegram,
  para decirlo en el PDF) y gobierno/parada/historial.csv

Se para (no se emiten recomendaciones) solo cuando el modelo que correría no es el validado o la validación lo ha
declarado no adecuado:
  - sello de la LoD2 roto (código, pruebas, VM, congelado o TradingAgents distintos de los validados);
  - configuración fijada con problemas, o distinta de la de las fichas, o ejecuciones que registraron otro modelo u
    otros ajustes, o huellas de los roles de TradingAgents cambiadas;
  - dictamen de adecuación «No adecuado» para el sistema multiagente (M01).
No se para por fallos operativos (errores de la API, ejecuciones que faltan, datos con incidencias, deriva, coste):
se ven en el seguimiento. Sin dictamen todavía, o sin comprobación del inventario, no se para: se avisa.
La parada no borra nada ni toca la cuenta: el Front Office no lanza los agentes y deja escrito el motivo; se levanta
sola la noche en que desaparece el motivo (por ejemplo, tras repetir la validación y anotar la desviación en el §11).

Uso:
  python -m tfg.lod2_validacion.gobierno.parada --carpeta /srv/tfg/lod2/gobierno --sello /srv/tfg/lod2/validacion_lod2/sello.json \\
      --tradingagents /srv/tfg/tradingagents --congelado /srv/tfg/fo/modelos_referencia/congelado \\
      --estado /srv/tfg/intercambio/parada/lod2/estado.json
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import pandas as pd

import tfg.comun.gobierno as gb
from tfg.lod2_validacion.gobierno.seguimiento_modelos import estado_sello, fidelidad_modelo

CONFIG = gb.CONFIG_AGENTES
DECISION = "M01"          # el modelo cuyas recomendaciones llegan al humano


def leer_dictamen(carpeta: Path) -> dict | None:
    """El dictamen de adecuación más reciente (gobierno/adecuacion/<fecha>_<momento>/dictamen.json)."""
    base = Path(carpeta) / "adecuacion"
    rutas = sorted(base.glob("*/dictamen.json")) if base.is_dir() else []
    return json.loads(rutas[-1].read_text(encoding="utf-8")) if rutas else None


def decidir(carpeta: Path, config: Path, sello: Path | None, tradingagents: str | None, congelado: str | None,
            dia: str) -> tuple[bool, list[str], list[str]]:
    fijada = gb.leer_configuracion(config)
    ruta_comp = Path(carpeta) / "inventario" / "comprobaciones" / f"{dia}.json"
    comp = json.loads(ruta_comp.read_text(encoding="utf-8")) if ruta_comp.is_file() else None
    indicadores = [fidelidad_modelo(comp, gb.problemas_configuracion(fijada)),
                   estado_sello(sello, tradingagents, congelado)]
    motivos = [f"{i['indicador']}: {i['detalle'] or i['valor']}" for i in indicadores if i["parada"]]
    avisos = [f"{i['indicador']}: {i['valor']}" for i in indicadores if not i["parada"] and i["semaforo"] != "verde"]
    avisos += gb.avisos_configuracion(fijada)
    dic = leer_dictamen(carpeta)
    if dic is None:
        avisos.append("todavía no hay dictamen de adecuación (adecuacion_modelos.py)")
    else:
        for m in dic.get("modelos", []):
            if m.get("dictamen") == "No adecuado":
                texto = f"dictamen de adecuación del {dic.get('fecha')}: {m['id']} {m['nombre']} «No adecuado»"
                (motivos if m["id"] == DECISION else avisos).append(texto)
    return bool(motivos), motivos, avisos


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Parada de las recomendaciones por la gestión del riesgo de modelo")
    ap.add_argument("--carpeta", default="gobierno")
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--sello")
    ap.add_argument("--tradingagents")
    ap.add_argument("--congelado")
    ap.add_argument("--fecha", default=date.today().isoformat())
    ap.add_argument("--estado", default="/srv/tfg/intercambio/parada/lod2/estado.json")
    args = ap.parse_args(argv)
    parar, motivos, avisos = decidir(Path(args.carpeta), Path(args.config), Path(args.sello) if args.sello else None,
                                     args.tradingagents, args.congelado, args.fecha)
    gb.escribir_parada(args.estado, parar, motivos, avisos)
    hist = Path(args.carpeta) / "parada" / "historial.csv"
    hist.parent.mkdir(parents=True, exist_ok=True)
    fila = pd.DataFrame([{"fecha": args.fecha, "parar": parar, "motivos": " | ".join(motivos), "avisos": " | ".join(avisos)}])
    previo = pd.read_csv(hist) if hist.is_file() else pd.DataFrame()
    if len(previo):
        previo = previo[previo["fecha"].astype(str) != args.fecha]
    pd.concat([previo, fila], ignore_index=True).to_csv(hist, index=False)
    print(("PARADA de las recomendaciones: " + "; ".join(motivos)) if parar else "Sin parada")
    for a in avisos:
        print(f"  aviso: {a}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
