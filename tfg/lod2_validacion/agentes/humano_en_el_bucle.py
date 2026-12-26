"""
Humano en el bucle: cuánto sigue el humano a los agentes, qué aporta y si cae en el sesgo de automatización.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: al cierre del periodo (24/02/2027 para enero) y al final de cualquier periodo posterior; hasta
  --sombra-hasta escribe el informe sin mostrarlo (el humano no debe ver su propio resultado durante el estudio, H4)
Lee: el diario humano (diario_decisiones.csv), referencias_finsaber/vivo/senales_puntuadas.csv, registro_tesis/fichas.csv
  (convicción del PM), auditoria_cifras/informes_auditados.csv (cifras erróneas), el libro del Back Office y, si se da,
  alerta_cartera_real/registro.csv (rentabilidad de la cartera real)
Escribe: humano_en_el_bucle/

Tres carteras: la de los agentes tal cual (Agentes (1/N): se evalúa la recomendación bruta del PM, no la final), la
de los modelos (las del libro) y la final del humano (Humano · 1/N y, si se da, la cartera real de Trade Republic).

  1. Seguimiento: tasa de aprobación, modificación y rechazo de las propuestas del PM, en total, por rating, por
     convicción y por valor; kappa ponderada entre el humano y el PM. La acción es la anotada en el diario; si falta,
     sale de comparar la decisión con el rating que registró el PM ese día (el del control C3b).
  2. Qué se acepta y qué se rechaza: recompensa de Trading-R1 del PM en las propuestas aceptadas frente a las
     modificadas o rechazadas, y la del humano en cada grupo.
  3. Valor añadido del humano: H4 (recompensa del humano menos la del PM, con Diebold-Mariano; el contraste
     pre-registrado, con Holm y la nula calibrada, está en contrastes_principales.py), diferencia de exactitud y de
     acierto de dirección (McNemar) y diferencia de Sharpe de Ledoit-Wolf entre Humano · 1/N y Agentes (1/N), y de la
     cartera real frente a Agentes (1/N).
  4. Sesgo de automatización (Parasuraman y Manzey, 2010): ¿acepta el humano igual las propuestas de convicción baja
     que las de alta, y las que traen cifras erróneas que las correctas (Fisher)? Errores de comisión (aceptar una
     propuesta que falla) y de omisión (rechazar una que acierta).

Uso:
  python -m tfg.lod2_validacion.agentes.humano_en_el_bucle --humano diario_decisiones.csv \\
      --senales referencias_finsaber/vivo/senales_puntuadas.csv --fichas registro_tesis/fichas.csv \\
      [--cifras auditoria_cifras/resultados/informes_auditados.csv] [--carteras libro_carteras/resultados] \\
      [--registro-real alerta_cartera_real/registro.csv] [--estr estr.csv] [--mostrar]
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import tfg.comun.estadistica as es
import tfg.comun.etiquetado as et
import tfg.comun.rendimiento as rd
import tfg.comun.universo as un
from tfg.comun.escala import F_AGENTES, F_HUMANO, SENTIDO, leer_humano
from tfg.comun.libro import AGENTES, leer_libro, retorno_realizado
from tfg.comun.presentacion import _tabla_md

NIVEL = {"SS": "Sell", "S": "Underweight", "H": "Hold", "B": "Overweight", "SB": "Buy"}
ACCIONES = ["aprueba", "modifica", "rechaza"]


def _f(x, d=3) -> str:
    return "-" if x is None or not np.isfinite(x) else f"{x:.{d}f}"


def _pc(x, d=1) -> str:
    return "-" if x is None or not np.isfinite(x) else f"{x:.{d}%}"


def _pv(x) -> str:
    return "-" if x is None or not np.isfinite(x) else f"{x:.4f}"


def decisiones(args) -> pd.DataFrame:
    """Una fila por decisión humana con el rating del PM ese día, la acción, la convicción, las cifras erróneas y
    las recompensas del humano y del PM con su etiqueta."""
    h = leer_humano(args.humano)
    h["fecha"] = pd.to_datetime(h["fecha"]).dt.normalize()
    h = h[(h["fecha"] >= pd.Timestamp(args.inicio)) & (h["fecha"] <= pd.Timestamp(args.fin))]
    sen = pd.read_csv(args.senales, parse_dates=["fecha"])
    pm = sen[sen["fuente"] == F_AGENTES][["valor", "fecha", "clase", "etiqueta", "recompensa", "acierto"]].rename(
        columns={"clase": "clase_pm_registrada", "recompensa": "recompensa_pm", "acierto": "acierto_pm"})
    hu = sen[sen["fuente"] == F_HUMANO][["valor", "fecha", "recompensa", "acierto"]].rename(
        columns={"recompensa": "recompensa_humano", "acierto": "acierto_humano"})
    d = h.merge(pm.drop_duplicates(["valor", "fecha"]), on=["valor", "fecha"], how="left")
    d = d.merge(hu.drop_duplicates(["valor", "fecha"]), on=["valor", "fecha"], how="left")
    # El rating del PM: el registrado ese día (C3b); si no está, el anotado en el diario
    d["clase_pm"] = d["clase_pm_registrada"].where(d["clase_pm_registrada"].isin(et.CLASES),
                                                   d["clase_pm"] if "clase_pm" in d else np.nan)
    anotada = d["accion"] if "accion" in d else pd.Series(None, index=d.index, dtype=object)
    deducida = np.where(d["clase_pm"].isna(), None, np.where(d["clase"] == d["clase_pm"], "aprueba",
                        np.where(d["clase"].map(SENTIDO) * d["clase_pm"].map(SENTIDO) < 0, "rechaza", "modifica")))
    d["accion_final"] = anotada.where(anotada.notna(), pd.Series(deducida, index=d.index))
    d["origen_accion"] = np.where(anotada.notna(), "diario", np.where(d["accion_final"].notna(), "deducida", "sin PM"))
    if args.fichas and Path(args.fichas).exists():
        f = pd.read_csv(args.fichas, parse_dates=["fecha"])[["valor", "fecha", "conviccion"]].drop_duplicates(["valor", "fecha"])
        d = d.merge(f, on=["valor", "fecha"], how="left")
    if "conviccion" not in d:
        d["conviccion"] = np.nan
    d["conviccion"] = d["conviccion"].fillna("sin dato").astype(str).str.lower()
    if args.cifras and Path(args.cifras).exists():
        c = pd.read_csv(args.cifras, parse_dates=["fecha"]).rename(columns={"ticker": "valor"})
        c = c.groupby(["valor", "fecha"])["erroneas"].sum().reset_index()
        d = d.merge(c, on=["valor", "fecha"], how="left")
        d["cifras_erroneas"] = np.where(d["erroneas"].isna(), "sin auditar", np.where(d["erroneas"] > 0, "sí", "no"))
    else:
        d["cifras_erroneas"] = "sin auditar"
    return d


def tasas(d: pd.DataFrame, por: str | None) -> pd.DataFrame:
    x = d[d["accion_final"].isin(ACCIONES)]
    if x.empty:
        return pd.DataFrame()
    g = x.groupby(por) if por else [("Total", x)]
    filas = []
    for k, y in g:
        n = len(y)
        filas.append({"grupo": NIVEL.get(k, k) if por == "clase_pm" else k, "decisiones": n,
                      **{a: float((y["accion_final"] == a).mean()) for a in ACCIONES}})
    return pd.DataFrame(filas)


def informe(args) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    d = decisiones(args)
    d.to_csv(carpeta / "decisiones.csv", index=False)
    inicio, fin = pd.Timestamp(args.inicio), pd.Timestamp(args.fin)
    rf, origen_rf = rd.resolver_rf(args, inicio, fin)
    con_pm = d[d["accion_final"].isin(ACCIONES)]
    L = ["# Humano en el bucle\n",
         f"Periodo: {inicio.date()} a {fin.date()} · decisiones humanas: {len(d)} · con propuesta del PM ese día: "
         f"{len(con_pm)} (acción del diario: {int((d['origen_accion'] == 'diario').sum())}; deducida comparando con el "
         f"rating registrado: {int((d['origen_accion'] == 'deducida').sum())}) · tipo libre de riesgo: {origen_rf}.\n",
         "Se evalúa la recomendación bruta del PM (Agentes (1/N)), no la decisión final; la final es la del humano.\n",
         "## 1. Seguimiento de las propuestas del PM\n"]
    conclusion = []
    for titulo, por in (("Total", None), ("Por rating del PM", "clase_pm"), ("Por convicción del PM", "conviccion"),
                        ("Por valor", "valor")):
        t = tasas(con_pm, por)
        if len(t):
            t.to_csv(carpeta / f"tasas_{por or 'total'}.csv", index=False)
            L += [f"**{titulo}**\n", _tabla_md(pd.DataFrame({"Grupo": t["grupo"], "Decisiones": t["decisiones"],
                                                             **{a.capitalize(): t[a].map(_pc) for a in ACCIONES}})), ""]
    pares = con_pm[con_pm["clase_pm"].isin(et.CLASES)]
    k = rd.clasificacion(list(pares["clase"]), list(pares["clase_pm"]), et.CLASES) if len(pares) else {"n": 0}
    if k.get("n"):
        L.append(f"Concordancia humano–PM: kappa ponderada {_f(k['kappa_ponderada'])}, kappa de Cohen {_f(k['kappa_cohen'])} "
                 f"(n = {k['n']}).\n")
        tot = tasas(con_pm, None).iloc[0]
        conclusion.append(f"El humano aprobó el {_pc(tot['aprueba'])} de las propuestas del PM, modificó el "
                          f"{_pc(tot['modifica'])} y rechazó el {_pc(tot['rechaza'])}.")

    L += ["## 2. Qué se acepta y qué se rechaza\n"]
    x = con_pm.dropna(subset=["recompensa_pm"])
    if len(x):
        g = x.groupby("accion_final")
        t = pd.DataFrame({"decisiones": g.size(), "recompensa_pm": g["recompensa_pm"].mean(),
                          "recompensa_humano": g["recompensa_humano"].mean(), "acierto_pm": g["acierto_pm"].mean(),
                          "acierto_humano": g["acierto_humano"].mean()}).reindex(ACCIONES).dropna(how="all").reset_index()
        t.to_csv(carpeta / "aceptadas_rechazadas.csv", index=False)
        L += [_tabla_md(pd.DataFrame({"Acción": t["accion_final"], "Decisiones": t["decisiones"].astype(int),
                                      "Recompensa del PM": t["recompensa_pm"].map(_f),
                                      "Recompensa del humano": t["recompensa_humano"].map(_f),
                                      "Acierto de dirección del PM": t["acierto_pm"].map(_pc),
                                      "Acierto de dirección del humano": t["acierto_humano"].map(_pc)})),
              "\nSi el humano filtra bien, las propuestas que acepta tienen más recompensa que las que rechaza, y en las que "
              "modifica o rechaza su recompensa supera a la del PM.\n"]
        ac, re_ = x[x["accion_final"] == "aprueba"]["recompensa_pm"], x[x["accion_final"] != "aprueba"]["recompensa_pm"]
        if len(ac) and len(re_):
            conclusion.append(f"Recompensa del PM en lo aceptado {_f(ac.mean())} frente a {_f(re_.mean())} en lo modificado o "
                              "rechazado.")

    L += ["## 3. Valor añadido del humano\n"]
    y = d.dropna(subset=["recompensa_humano", "recompensa_pm"])
    filas = []
    if len(y):
        dif = (y["recompensa_humano"] - y["recompensa_pm"]).groupby(y["fecha"]).mean()
        c = es.contraste_dm(dif, et.SESIONES_MAX, rng)
        filas.append({"Medida": "Recompensa (H4, descriptiva aquí)", "Humano": _f(y["recompensa_humano"].mean()),
                      "PM": _f(y["recompensa_pm"].mean()), "Diferencia": _f(c["efecto"]),
                      "IC 95 %": f"[{_f(c['ic'][0])}, {_f(c['ic'][1])}]", "p": _pv(c["p"]), "Contraste": "Diebold-Mariano HAC"})
        ex_h = (y["clase"] == y["etiqueta"]).mean()
        ex_p = (y["clase_pm"] == y["etiqueta"]).mean()
        filas.append({"Medida": "Exactitud (cinco niveles)", "Humano": _pc(ex_h), "PM": _pc(ex_p), "Diferencia": _pc(ex_h - ex_p),
                      "IC 95 %": "-", "p": _pv(es.mcnemar(y["clase"] == y["etiqueta"], y["clase_pm"] == y["etiqueta"])["p"]),
                      "Contraste": "McNemar"})
        mc = es.mcnemar(y["acierto_humano"], y["acierto_pm"])
        filas.append({"Medida": "Acierto de dirección", "Humano": _pc(y["acierto_humano"].mean()), "PM": _pc(y["acierto_pm"].mean()),
                      "Diferencia": _pc(y["acierto_humano"].mean() - y["acierto_pm"].mean()), "IC 95 %": "-", "p": _pv(mc["p"]),
                      "Contraste": "McNemar"})
        conclusion.append(f"Valor añadido en recompensa: {_f(c['efecto'])} puntos por decisión (p {_pv(c['p'])}); "
                          f"exactitud {_pc(ex_h)} del humano frente a {_pc(ex_p)} del PM.")
    if args.carteras and Path(args.carteras, "catalogo.csv").exists():
        libro = leer_libro(Path(args.carteras))
        humano_1n = next((n for n in libro if n.startswith(F_HUMANO) and n.endswith("1/N")), None)
        if AGENTES in libro and humano_1n:
            def corta(s):
                return s[(s.index >= inicio) & (s.index <= fin)]
            ra, rh = corta(retorno_realizado(libro[AGENTES])), corta(retorno_realizado(libro[humano_1n]))
            lw = es.sharpe_ledoit_wolf(rh, ra, rf, rng, args.bootstrap)
            filas.append({"Medida": f"Sharpe: {humano_1n} frente a {AGENTES}", "Humano": _f(rd.sharpe(rh, rf)), "PM": _f(rd.sharpe(ra, rf)),
                          "Diferencia": _f(lw["diferencia"]), "IC 95 %": f"[{_f(lw['ic'][0])}, {_f(lw['ic'][1])}]",
                          "p": _pv(lw["p"]) if np.isfinite(lw["p"]) else f"evidencia insuficiente ({lw['sesiones']} sesiones)",
                          "Contraste": "Ledoit-Wolf"})
            if args.registro_real and Path(args.registro_real).exists():
                reg = pd.read_csv(args.registro_real, parse_dates=["fecha"]).set_index("fecha")
                rr = corta(reg["retorno"].dropna()) if "retorno" in reg else pd.Series(dtype=float)
                if len(rr):
                    lw = es.sharpe_ledoit_wolf(rr, ra, rf, rng, args.bootstrap)
                    filas.append({"Medida": f"Sharpe: cartera real frente a {AGENTES}", "Humano": _f(rd.sharpe(rr, rf)),
                                  "PM": _f(rd.sharpe(ra, rf)), "Diferencia": _f(lw["diferencia"]),
                                  "IC 95 %": f"[{_f(lw['ic'][0])}, {_f(lw['ic'][1])}]",
                                  "p": _pv(lw["p"]) if np.isfinite(lw["p"]) else f"evidencia insuficiente ({lw['sesiones']} sesiones)",
                                  "Contraste": "Ledoit-Wolf"})
    if filas:
        pd.DataFrame(filas).to_csv(carpeta / "valor_anadido.csv", index=False)
        L += [_tabla_md(pd.DataFrame(filas)), "\nLa cartera real lleva además las decisiones de ejecución y el efectivo del humano.\n"]
    else:
        L.append("Sin decisiones humanas con etiqueta.\n")

    L += ["## 4. Sesgo de automatización\n"]
    filas = []
    acepta = con_pm["accion_final"] == "aprueba"
    for etiqueta, col, a, b in (("Convicción baja frente a alta", "conviccion", "low", "high"),
                                ("Con cifras erróneas frente a sin ellas", "cifras_erroneas", "sí", "no")):
        ma, mb = con_pm[col] == a, con_pm[col] == b
        if ma.sum() and mb.sum():
            fp = es.fisher_proporciones(int((acepta & ma).sum()), int(ma.sum()), int((acepta & mb).sum()), int(mb.sum()))
            filas.append({"Comparación": etiqueta, "Aprobación (primer grupo)": _pc(fp["p1"]), "n1": int(ma.sum()),
                          "Aprobación (segundo grupo)": _pc(fp["p2"]), "n2": int(mb.sum()), "Diferencia": _pc(fp["diferencia"]),
                          "p Fisher": _pv(fp["p"])})
    z = con_pm.dropna(subset=["acierto_pm"])
    if len(z):
        ac = z[z["accion_final"] == "aprueba"]
        rec = z[z["accion_final"] != "aprueba"]
        comision = float((ac["acierto_pm"] == 0).mean()) if len(ac) else np.nan
        omision = float((rec["acierto_pm"] == 1).mean()) if len(rec) else np.nan
        L.append(f"Errores de comisión (aprobó una propuesta que falló de dirección): {_pc(comision)} de {len(ac)} aprobadas. "
                 f"Errores de omisión (se apartó de una propuesta que acertó): {_pc(omision)} de {len(rec)}.\n")
        conclusion.append(f"Errores de comisión {_pc(comision)} y de omisión {_pc(omision)}.")
    if filas:
        pd.DataFrame(filas).to_csv(carpeta / "automatizacion.csv", index=False)
        L += [_tabla_md(pd.DataFrame(filas)),
              "\nSesgo de automatización (Parasuraman y Manzey, 2010): si el humano aprueba igual las propuestas de convicción "
              "baja que las de alta, o las que traen cifras erróneas que las correctas, se fía del sistema sin vigilarlo.\n"]
    else:
        L.append("Sin convicción ni auditoría de cifras para comparar.\n")
    L += ["## 5. Conclusión\n"] + (conclusion or ["Sin datos."]) + [
        "\nCon pocas decisiones humanas, estas cifras son descriptivas; H4 se contrasta en contrastes_principales.py."]
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    if date.today() <= pd.Timestamp(args.sombra_hasta).date() and not args.mostrar:
        print(f"Informe en sombra en {carpeta / 'informe.md'} (no se muestra hasta después del "
              f"{pd.Timestamp(args.sombra_hasta).date()}, H4).")
    else:
        print("\n".join(conclusion))
        print(f"Informe en {carpeta / 'informe.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Humano en el bucle: seguimiento, valor añadido y sesgo de automatización")
    ap.add_argument("--humano", required=True, help="diario_decisiones.csv")
    ap.add_argument("--senales", default="referencias_finsaber/vivo/senales_puntuadas.csv")
    ap.add_argument("--fichas", help="registro_tesis/fichas.csv (convicción del PM)")
    ap.add_argument("--cifras", help="auditoria_cifras/.../informes_auditados.csv (cifras erróneas por informe)")
    ap.add_argument("--carteras", default="libro_carteras/resultados")
    ap.add_argument("--registro-real", help="alerta_cartera_real/registro.csv (rentabilidad de la cartera real)")
    ap.add_argument("--carpeta", default="humano_en_el_bucle")
    ap.add_argument("--inicio", default=un.INICIO)
    ap.add_argument("--fin", default=un.FIN)
    ap.add_argument("--rf", type=float, help="tipo libre de riesgo anual (por defecto, el €STR medio de --estr)")
    ap.add_argument("--estr", help="estr.csv (fecha,tipo en %) con el €STR del BCE")
    ap.add_argument("--bootstrap", type=int, default=4999)
    ap.add_argument("--semilla", type=int, default=20270101)
    ap.add_argument("--sombra-hasta", default=un.FIN)
    ap.add_argument("--mostrar", action="store_true")
    informe(ap.parse_args())


if __name__ == "__main__":
    main()
