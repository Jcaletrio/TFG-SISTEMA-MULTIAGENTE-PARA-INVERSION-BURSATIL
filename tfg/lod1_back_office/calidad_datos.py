"""
Calidad de los datos de mercado: control nocturno de la copia de precios que usan el libro, los modelos y el motor.

Oficina: Back Office · Línea: primera línea (LoD1)
Propietario: Back Office (tfg-bo); los umbrales los revisa la Validación (seguimiento_modelos.py lee el resultado)
Cuándo corre: cada noche laborable, en el cierre del día (hacia las 23:05), en tfg-bo-libro, después del libro de carteras (y en
  cualquier periodo posterior, igual)
Lee: la copia de precios del día (<carpeta del libro>/precios/AAAA-MM-DD/*.csv) y la de la noche anterior, o --csv
Escribe: calidad_datos/AAAA-MM-DD/ (incidencias.csv, resumen.csv, estado.json, informe.md)

Punto 3 de la lista de validación (datos «point-in-time», huecos, marcas temporales). Para cada serie de la copia
(valores, índices y tipos de cambio), sobre las últimas --ventana sesiones de su bolsa:
  frescura      la última fecha es la última sesión de su índice local (Alta si se queda atrás);
  huecos        sesiones de su bolsa sin precio (Media; el libro las rellena con el cierre anterior);
  no válidos    cierres no positivos (Alta);
  congelado     el mismo cierre tres sesiones seguidas o más (Media: precio que no se actualiza);
  salto         una rentabilidad diaria por encima de 8 desviaciones robustas (MAD) de su historia, y al menos del
                25 % (Baja, «a revisar»: puede ser un resultado trimestral, o un split mal ajustado);
  revisión      un cierre de un día ya pasado que cambia más de un 0,5 % entre la copia de ayer y la de hoy (Media:
                split, dividendo o corrección del proveedor; la historia que vio el sistema ya no es la misma).
Semáforo: rojo con alguna incidencia Alta, ámbar con alguna Media, verde si no. El sesgo de supervivencia del universo
(diez valores elegidos en diciembre de 2026) no se puede corregir con datos: está en las limitaciones del plan.

Uso:
  python -m tfg.lod1_back_office.calidad_datos --cache /srv/tfg/bo/libro_carteras/precios --carpeta /srv/tfg/bo/calidad_datos
  python -m tfg.lod1_back_office.calidad_datos --csv precios --carpeta calidad_datos        (sin revisiones)
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import tfg.comun.universo as un

UMBRAL_REVISION = 0.005
DESVIACIONES_SALTO, SALTO_MINIMO = 8.0, 0.25
CONGELADO = 3
GRAVEDAD = {"frescura": "Alta", "no válido": "Alta", "hueco": "Media", "congelado": "Media", "revisión": "Media",
            "salto": "Baja"}


def leer_copia(carpeta: Path) -> dict[str, pd.Series]:
    out = {}
    for ruta in sorted(carpeta.glob("*.csv")):
        try:
            d = pd.read_csv(ruta, index_col=0, parse_dates=True)
        except (pd.errors.ParserError, ValueError):
            continue
        if "Close" not in d:
            continue
        s = pd.to_numeric(d["Close"], errors="coerce")
        s.index = pd.to_datetime(s.index, errors="coerce").tz_localize(None).normalize()
        out[ruta.stem] = s[s.index.notna()].sort_index()
    return out


def calendario(ticker: str, series: dict[str, pd.Series]) -> pd.DatetimeIndex | None:
    """Sesiones de la bolsa del ticker: las de su índice local si está en la copia."""
    if ticker.startswith("^") or ticker.endswith("=X"):
        return None
    ind = un.indice_local(ticker)
    return series[ind].dropna().index if ind in series else None


def revisar_serie(t: str, s: pd.Series, cal: pd.DatetimeIndex | None, ventana: int,
                  anterior: pd.Series | None) -> list[dict]:
    inc = []
    s = s[~s.index.duplicated()]
    valida = s.dropna()
    if valida.empty:
        return [{"serie": t, "tipo": "no válido", "fecha": None, "detalle": "serie vacía"}]
    for f, v in valida[valida <= 0].items():
        inc.append({"serie": t, "tipo": "no válido", "fecha": f.date(), "detalle": f"cierre {v}"})
    if cal is not None and len(cal):
        cal = cal[cal >= valida.index.min()]
        reciente = cal[-ventana:]
        if valida.index.max() < reciente.max():
            atras = int((reciente > valida.index.max()).sum())
            inc.append({"serie": t, "tipo": "frescura", "fecha": valida.index.max().date(),
                        "detalle": f"último cierre {valida.index.max().date()}, {atras} sesiones por detrás de su índice"})
        for f in reciente.difference(valida.index):
            if f <= valida.index.max():
                inc.append({"serie": t, "tipo": "hueco", "fecha": f.date(), "detalle": "sesión de su bolsa sin cierre"})
    ult = valida.iloc[-ventana:]
    racha = (ult != ult.shift()).cumsum()
    for _, g in ult.groupby(racha):
        if len(g) >= CONGELADO:
            inc.append({"serie": t, "tipo": "congelado", "fecha": g.index[-1].date(),
                        "detalle": f"{len(g)} sesiones con el cierre {g.iloc[0]} ({g.index[0].date()} a {g.index[-1].date()})"})
    r = np.log(valida[valida > 0]).diff().dropna()
    if len(r) > 30:
        hist = r.iloc[-260:-1] if len(r) > 60 else r
        mad = 1.4826 * float(np.median(np.abs(hist - np.median(hist))))
        for f, x in r.iloc[-ventana:].items():
            if mad > 0 and abs(x) > DESVIACIONES_SALTO * mad and abs(np.expm1(x)) >= SALTO_MINIMO:
                inc.append({"serie": t, "tipo": "salto", "fecha": f.date(),
                            "detalle": f"rentabilidad {np.expm1(x):+.1%} ({abs(x) / mad:.0f} desviaciones robustas)"})
    if anterior is not None:
        comun = valida.index.intersection(anterior.dropna().index)
        if len(comun):
            dif = (valida[comun] / anterior[comun] - 1).abs()
            malos = dif[dif > UMBRAL_REVISION]
            if len(malos):
                inc.append({"serie": t, "tipo": "revisión", "fecha": malos.index[-1].date(),
                            "detalle": f"{len(malos)} cierres pasados cambian más de un {UMBRAL_REVISION:.1%} "
                                       f"(máximo {malos.max():.1%}, el {malos.idxmax().date()})"})
    return inc


def controlar(hoy: dict[str, pd.Series], ayer: dict[str, pd.Series] | None, ventana: int) -> pd.DataFrame:
    filas = []
    for t, s in hoy.items():
        filas += revisar_serie(t, s, calendario(t, hoy), ventana, (ayer or {}).get(t))
    for v in un.VALORES:
        if v not in hoy:
            filas.append({"serie": v, "tipo": "frescura", "fecha": None, "detalle": "falta en la copia del día"})
    inc = pd.DataFrame(filas, columns=["serie", "tipo", "fecha", "detalle"])
    inc["gravedad"] = inc["tipo"].map(GRAVEDAD)
    return inc


def semaforo(inc: pd.DataFrame) -> str:
    if (inc["gravedad"] == "Alta").any():
        return "rojo"
    return "ámbar" if (inc["gravedad"] == "Media").any() else "verde"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Calidad de los datos de mercado de la noche")
    ap.add_argument("--cache", help="carpeta con una copia por día (precios/AAAA-MM-DD/)")
    ap.add_argument("--csv", help="carpeta de CSV (sin copia anterior: sin control de revisiones)")
    ap.add_argument("--fecha", default=date.today().isoformat(), help="copia que se controla")
    ap.add_argument("--ventana", type=int, default=60, help="sesiones recientes que se revisan")
    ap.add_argument("--carpeta", default="calidad_datos")
    args = ap.parse_args(argv)
    ayer = None
    if args.cache:
        dias = sorted(p for p in Path(args.cache).iterdir() if p.is_dir() and p.name <= args.fecha)
        if not dias:
            print(f"  aviso: no hay copias de precios en {args.cache}")
            return 0
        hoy = leer_copia(dias[-1])
        ayer = leer_copia(dias[-2]) if len(dias) > 1 else None
        dia = dias[-1].name
    elif args.csv:
        hoy, dia = leer_copia(Path(args.csv)), args.fecha
    else:
        ap.error("indica --cache o --csv")
    inc = controlar(hoy, ayer, args.ventana)
    sal = Path(args.carpeta) / dia
    sal.mkdir(parents=True, exist_ok=True)
    inc.to_csv(sal / "incidencias.csv", index=False)
    resumen = (inc.groupby(["serie", "tipo"]).size().unstack(fill_value=0) if len(inc) else pd.DataFrame())
    resumen.to_csv(sal / "resumen.csv")
    sem = semaforo(inc)
    estado = {"fecha": dia, "semaforo": sem, "series": len(hoy), "con_copia_anterior": ayer is not None,
              **{f"incidencias_{g.lower()}": int((inc["gravedad"] == g).sum()) for g in ("Alta", "Media", "Baja")}}
    (sal / "estado.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    L = [f"# Calidad de los datos de mercado · {dia}\n",
         f"Semáforo: **{sem}** · series: {len(hoy)} · incidencias altas {estado['incidencias_alta']}, medias "
         f"{estado['incidencias_media']}, bajas {estado['incidencias_baja']}"
         + ("" if ayer is not None else " · sin copia anterior: no se controlan revisiones") + ".\n"]
    if len(inc):
        L.append(inc.sort_values(["gravedad", "serie"]).to_markdown(index=False))
    (sal / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Calidad de datos {dia}: {sem} ({len(inc)} incidencias) → {sal}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
