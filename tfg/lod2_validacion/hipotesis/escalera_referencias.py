"""
Escalera de referencias y comparación vivo/recalculado (validación).

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: 24/02/2027
Lee: salidas de la primera línea y del Middle Office en solo lectura, precios
Escribe: modelos_referencia/escalera/

escalera: recompensa media de cada referencia y del PM con su IC, azar exacto y el PM barajado entre valores
el mismo día (exploratorio). comparar: coincidencia entre lo que emitieron en vivo los modelos de referencia
y lo recalculado el 24/02 (robustez). Sale de modelos_referencia.py (22/12/2026): el Front Office emite y la
Validación evalúa.

Uso:
  python -m tfg.lod2_validacion.hipotesis.escalera_referencias escalera --senales referencias_finsaber/vivo/senales_puntuadas.csv
  python -m tfg.lod2_validacion.hipotesis.escalera_referencias comparar
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import tfg.comun.etiquetado as et
from tfg.comun.escala import F_AGENTES
from tfg.comun.presentacion import _tabla_md
from tfg.lod1_front_office.modelos_referencia import CL, M


def comparar(args) -> None:
    raiz = Path(args.salida)
    a = pd.read_csv(args.vivo or raiz / "referencias_5niveles_vivo.csv")
    b = pd.read_csv(args.recalculado or raiz / "referencias_5niveles_recalculado.csv")
    x = a.merge(b, on=["fecha", "valor", "fuente"], suffixes=("_vivo", "_recalc"))
    x = x[x["senal_vivo"].notna()]
    filas = []
    for m, g in x.groupby("fuente", sort=False):
        filas.append({"Modelo": m, "Pares": len(g), "Mismo rating": f"{(g['senal_vivo'] == g['senal_recalc']).mean():.1%}",
                      "Datos distintos": int((g["datos_hasta_vivo"] != g["datos_hasta_recalc"]).sum())})
    t = pd.DataFrame(filas)
    texto = ("# Emisión en vivo frente a recálculo con la copia de precios del 24/02\n\n"
             "Las diferencias salen de datos revisados por Yahoo o de cierres que aún no estaban publicados a la hora "
             "de la emisión. El análisis principal usa lo emitido en vivo.\n\n" + _tabla_md(t) + "\n")
    (raiz / "comparacion_vivo_recalculado.md").write_text(texto, encoding="utf-8")
    print(texto)


def escalera(args) -> None:
    sen = pd.read_csv(args.senales, parse_dates=["fecha"])
    sen = sen[sen["etiqueta"].isin(CL)].copy()
    rng = np.random.default_rng(args.semilla)
    pm_nombre = args.pm
    reales = sen.drop_duplicates(["valor", "fecha"])["etiqueta"]
    pi_real = reales.value_counts(normalize=True).reindex(CL).fillna(0).to_numpy()

    def ic(serie):
        d = serie.groupby(sen.loc[serie.index, "fecha"]).mean().to_numpy()
        if len(d) < 3:
            return np.nan, np.nan
        b = max(1, round(len(d) ** (1 / 3)))
        medias = []
        for _ in range(2000):
            ini = rng.integers(0, len(d), int(np.ceil(len(d) / b)))
            idx = np.concatenate([np.arange(i, i + b) % len(d) for i in ini])[:len(d)]
            medias.append(d[idx].mean())
        return tuple(np.quantile(medias, [0.025, 0.975]))

    filas = []
    for f, g in sen.groupby("fuente", sort=False):
        lo, hi = ic(g["recompensa"])
        filas.append({"Fuente": f, "n": len(g), "Recompensa media": g["recompensa"].mean(), "IC 95 %": (lo, hi)})
    filas.append({"Fuente": "Azar con el reparto de las etiquetas (exacto)", "n": len(reales),
                  "Recompensa media": float(pi_real @ M @ pi_real), "IC 95 %": (np.nan, np.nan)})
    pm = sen[sen["fuente"] == pm_nombre]
    if len(pm):
        pi_pm = pm["clase"].value_counts(normalize=True).reindex(CL).fillna(0).to_numpy()
        filas.append({"Fuente": "Azar con el reparto del PM (exacto)", "n": len(pm),
                      "Recompensa media": float(pi_pm @ M @ pi_real), "IC 95 %": (np.nan, np.nan)})
        medias = []
        for _ in range(args.permutaciones):
            barajado = pm.groupby("fecha")["clase"].transform(lambda s: rng.permutation(s.to_numpy()))
            medias.append(float(np.mean(et.puntuar(list(barajado), list(pm["etiqueta"])))))
        real_pm = pm["recompensa"].mean()
        pct = float(np.mean(np.array(medias) < real_pm))
        filas.append({"Fuente": "PM barajado entre valores el mismo día", "n": len(pm),
                      "Recompensa media": float(np.mean(medias)),
                      "IC 95 %": tuple(np.quantile(medias, [0.025, 0.975]))})
    t = pd.DataFrame(filas).sort_values("Recompensa media", ascending=False)
    t["IC 95 %"] = [f"[{a:+.3f}, {b:+.3f}]" if np.isfinite(a) else "-" for a, b in t["IC 95 %"]]
    t["Recompensa media"] = t["Recompensa media"].map(lambda x: f"{x:+.3f}")
    destino = Path(args.carpeta)
    destino.mkdir(parents=True, exist_ok=True)
    t.to_csv(destino / "escalera.csv", index=False)
    L = ["# Escalera de referencias (exploratorio)\n",
         "Recompensa media de Trading-R1 por decisión, de mayor a menor, con IC por bootstrap estacionario de fechas. "
         "Sin corrección por comparaciones múltiples: los contrastes son los del apartado 6.\n",
         _tabla_md(t)]
    if len(pm):
        L.append(f"\nEl PM queda por encima del {pct:.0%} de sus propios ratings barajados entre valores el mismo día: "
                 "mide si elige bien qué valor, con su mismo reparto de clases y su mismo ánimo de cada día.")
    (destino / "escalera.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Escalera de referencias y comparación vivo/recalculado (validación, LoD2)")
    ap.add_argument("--salida", default="modelos_referencia", help="carpeta de modelos_referencia.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("comparar", help="coincidencia entre lo emitido en vivo y lo recalculado el 24/02")
    p.add_argument("--vivo")
    p.add_argument("--recalculado")
    p.set_defaults(f=comparar)
    p = sub.add_parser("escalera", help="recompensa media con IC, azar exacto y PM barajado (exploratorio)")
    p.add_argument("--senales", required=True)
    p.add_argument("--pm", default=F_AGENTES)
    p.add_argument("--permutaciones", type=int, default=2000)
    p.add_argument("--carpeta", default="escalera_referencias")
    p.add_argument("--semilla", type=int, default=20270224)
    p.set_defaults(f=escalera)
    args = ap.parse_args(argv)
    return args.f(args) or 0


if __name__ == "__main__":
    sys.exit(main())
