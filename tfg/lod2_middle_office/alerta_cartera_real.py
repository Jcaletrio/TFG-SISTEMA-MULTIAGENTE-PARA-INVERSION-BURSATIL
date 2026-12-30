"""
Riesgo diario de la cartera real y de la híbrida: los cuatro planos, el registro y su backtesting (Middle Office).

Oficina: Middle Office (riesgo) · Línea: segunda línea (LoD2)
Propietario: Middle Office (tfg-mo)
Cuándo corre: cada noche laborable, después de la instantánea de Trade Republic de las 23:05 y del libro
  (tfg-mo-cartera-real; en sombra hasta --sombra-hasta)
Lee: tr_lectura/<instantánea>/cartera_real.csv y movimientos.csv, el libro del Back Office (la híbrida), precios
Escribe: alerta_cartera_real/alerta.json, alerta.txt, registro.csv y backtesting.md

Mide la cartera real (la que lee el Back Office de Trade Republic, solo lectura) y la híbrida del libro con la misma
función que el motor para las carteras simuladas (motor_riesgo.medir_cartera): pérdida en la cola (VaR y ES con
ocho métodos, ES a 10 días con horizontes de liquidez y calibrado a estrés), sensibilidades y exposición, estrés
hipotético, histórico e inverso. Apunta cada noche en registro.csv el VaR y el ES previstos de la cartera real (los
cinco métodos del backtesting) y, al día siguiente, su resultado: el P&L hipotético (pesos de ayer fijos) y el real
(variación del valor menos los ingresos y retiradas de movimientos.csv). Con ese registro hace el backtesting de la
cartera real igual que el de las simuladas. Alertas: ES 97,5 % por encima del límite, salto frente a su media de
20 días y pérdida real peor que el VaR 99 % previsto ayer.
En sombra por diseño mientras dure el estudio: escribe sus archivos pero no imprime nada, porque la consola la
recoge nadie; desde --sombra-hasta (o con --mostrar) la imprime. Nunca llega a los agentes ni a Telegram.

Uso:
  python -m tfg.lod2_middle_office.alerta_cartera_real --carteras libro_carteras/resultados \\
         --cartera-real tr_lectura/<instantánea>/cartera_real.csv --movimientos tr_lectura/<instantánea>/movimientos.csv \\
         --moneda-base EUR --indice ^GSPC
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

import tfg.lod2_middle_office.motor_riesgo as mr
import tfg.comun.rendimiento as rd
import tfg.comun.universo as un
from tfg.comun.libro import HIBRIDA, leer_libro
from tfg.comun.precios import Universo

FLUJOS_EXTERNOS = ("Deposit", "Removal")          # ingresos y retiradas de efectivo (pytr)


def pesos_reales(real: pd.DataFrame, precios: pd.Series) -> tuple[dict, float]:
    """Pesos de la cartera real a los precios de cierre (en euros) y su valor total; EFECTIVO es el efectivo."""
    valor = {}
    for r in real.itertuples():
        v = str(r.valor)
        if v.upper() == "EFECTIVO":
            valor["EFECTIVO"] = float(r.cantidad)
        elif v in precios and np.isfinite(precios[v]):
            valor[v] = float(r.cantidad) * float(precios[v])
        else:
            print(f"  aviso: sin precio de {v}; queda fuera de la cartera real")
    total = float(sum(valor.values()))
    return {v: x / total for v, x in valor.items() if v != "EFECTIVO" and total > 0}, total


def flujos(movimientos: str | None, desde: pd.Timestamp, hasta: pd.Timestamp) -> float:
    """Ingresos menos retiradas de efectivo con fecha en (desde, hasta]: no son resultado de la cartera."""
    if not movimientos or not Path(movimientos).exists():
        return 0.0
    m = pd.read_csv(movimientos)
    m = m[m["tipo"].isin(FLUJOS_EXTERNOS)]
    f = pd.to_datetime(m["fecha_madrid"])
    return float(m.loc[(f > desde) & (f <= hasta), "importe_eur"].fillna(0.0).sum())


def actualizar_registro(ruta: Path, t: pd.Timestamp, valor: float, pesos: dict, riesgo: dict, eur: pd.DataFrame,
                        movimientos: str | None) -> pd.DataFrame:
    """Completa el resultado de la fila anterior y añade la de hoy (una por fecha; si se repite, se sustituye)."""
    reg = pd.read_csv(ruta, parse_dates=["fecha", "fecha_resultado"]) if ruta.exists() else pd.DataFrame()
    if len(reg):
        reg = reg[reg["fecha"] < t].copy()
    if len(reg):
        i = reg.index[-1]
        t0 = reg.at[i, "fecha"]
        w0 = json.loads(reg.at[i, "pesos"])
        r = (eur.loc[t].reindex(list(w0)) / eur.loc[t0].reindex(list(w0)) - 1).fillna(0.0) if w0 else pd.Series(dtype=float)
        reg.at[i, "fecha_resultado"] = t
        reg.at[i, "retorno_hipotetico"] = float(sum(w0[v] * r[v] for v in w0))
        v0 = reg.at[i, "valor_total"]
        reg.at[i, "flujos"] = flujos(movimientos, t0, t)
        reg.at[i, "retorno"] = float((valor - reg.at[i, "flujos"]) / v0 - 1) if v0 > 0 else np.nan
    fila = {"fecha": t, "fecha_resultado": pd.NaT, "valor_total": valor, "invertido": float(sum(pesos.values())),
            "pesos": json.dumps({v: round(p, 10) for v, p in pesos.items()}), **riesgo,
            "retorno_hipotetico": np.nan, "retorno": np.nan, "flujos": np.nan}
    reg = pd.concat([reg, pd.DataFrame([fila])], ignore_index=True)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    reg.to_csv(ruta, index=False)
    return reg


def motivos(m: dict, reg: pd.DataFrame | None, args) -> list[str]:
    cl = m.get("cola", {})
    if not cl:
        return []
    es, out = cl["ES 97,5 histórico"], []
    if es > args.limite_es:
        out.append(f"ES 97,5 % ({es:.2%}) por encima del límite ({args.limite_es:.1%})")
    if reg is not None and len(reg) > 1:
        previas = reg["es975"].iloc[:-1].tail(20)
        if len(previas) >= 5 and es > (1 + args.salto_es) * previas.mean():
            out.append(f"ES 97,5 % un {es / previas.mean() - 1:.0%} por encima de su media de {len(previas)} días")
        ayer = reg.iloc[-2]
        if np.isfinite(ayer.get("retorno", np.nan)) and ayer["retorno"] < -ayer["var99"]:
            out.append(f"la sesión de hoy ({ayer['retorno']:.2%}) superó el VaR 99 % previsto ({ayer['var99']:.2%})")
    return out


def alerta(args) -> None:
    libro = leer_libro(Path(args.carteras)) if args.carteras and Path(args.carteras, "catalogo.csv").exists() else {}
    carteras = {n: libro[n] for n in args.medir.split(",") if n in libro}
    real = None
    if args.cartera_real:
        real = pd.read_csv(args.cartera_real)
        real.columns = [c.strip().lower() for c in real.columns]
    extra = [v for v in (real["valor"] if real is not None else []) if str(v).upper() != "EFECTIVO"]
    d = mr.cargar(args, carteras=carteras, extra=extra)
    t = pd.Timestamp(args.fecha) if args.fecha else d.local.index[-1]
    t = d.local.index[d.local.index <= t][-1]
    d = d.hasta(t)
    universo = Universo(d.eur, d.indice)
    for v, (k, esc) in universo.rellenos.items():
        print(f"  aviso: {v}: {k} sesiones anteriores a su cotización rellenadas con {args.indice} × {esc:.2f} (solo riesgo)")
    pesos = {n: mr.pesos_en(df, t, d.eur)[0] for n, df in carteras.items()}
    w_real, total = pesos_reales(real, d.eur.loc[t]) if real is not None else ({}, 0.0)
    todos = sorted({v for w in [*pesos.values(), w_real] for v in w})
    b_mkt, b_btc, _ = mr._betas(d, todos, t, args.ventana)
    salida = {"fecha": str(t.date()), "carteras": {}}
    for n, w in pesos.items():
        m = mr.medir_cartera({v: p for v, p in w.items() if p > 1e-9}, d, t, args, universo, b_mkt, b_btc)
        m["alertas"] = motivos(m, None, args)
        salida["carteras"][n] = m
    reg = None
    if real is not None:
        m = mr.medir_cartera(w_real, d, t, args, universo, b_mkt, b_btc, total / args.capital if args.capital else 1.0)
        nombres = [v for v, p in w_real.items() if p > 0 and v in universo.rets]
        riesgo = {k: np.nan for k in mr.COLUMNAS_LIBRO}
        if nombres:
            wv = np.array([w_real[v] for v in nombres])
            X = universo.ventana(t, nombres, args.ventana)
            riesgo = mr.medidas_libro(X @ wv, X, wv, universo.ventana(t, nombres, args.ventana_garch) @ wv)
        reg = actualizar_registro(Path(args.carpeta) / "registro.csv", t, total, w_real, riesgo, d.eur, args.movimientos)
        m["valor_total"] = total
        m["alertas"] = motivos(m, reg, args)
        salida["real"] = m
        filas = mr.tabla_backtesting(reg.set_index("fecha"), "retorno", mr.METODOS_LIBRO)
        filas_h = mr.tabla_backtesting(reg.set_index("fecha"), "retorno_hipotetico", mr.METODOS_LIBRO)
        cerr = reg.dropna(subset=["retorno"])
        mesa = mr.backtesting_mesa((cerr["retorno"] < -cerr["var975"]).to_numpy(), (cerr["retorno"] < -cerr["var99"]).to_numpy())
        L = ["# Backtesting de la cartera real\n",
             f"{len(cerr)} sesiones con resultado en registro.csv · P&L real: variación del valor menos ingresos y retiradas; "
             "hipotético: pesos de la víspera fijos.\n", "## P&L real\n",
             mr._tabla_md(pd.DataFrame(filas)) if filas else "Aún no hay sesiones cerradas.",
             "\n## P&L hipotético\n", mr._tabla_md(pd.DataFrame(filas_h)) if filas_h else "Aún no hay sesiones cerradas.",
             f"\nMesa del FRTB (P&L real): {mesa['estado']} · {mesa['excepciones_99']} excepciones al 99 % y "
             f"{mesa['excepciones_975']} al 97,5 % en las últimas {min(mesa['dias'], 250)} sesiones.\n"]
        (Path(args.carpeta) / "backtesting.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    lineas = [f"Riesgo a {salida['fecha']} (VaR y ES a un día; ES a 10 días con liquidez)"]
    for n, m in salida["carteras"].items():
        cl, fr = m.get("cola", {}), m.get("frtb", {})
        if cl:
            lineas += [f"{n}: {m['n_valores']} valores, " + ", ".join(f"{v} {p:.0%}" for v, p in m["pesos"].items() if p > 0),
                       f"  VaR 99 %: {cl['VaR 99 histórico']:.2%} · ES 97,5 %: {cl['ES 97,5 histórico']:.2%} (límite "
                       f"{args.limite_es:.1%}) · ES 10 días: {fr.get('ES ajustado por liquidez', np.nan):.2%}"]
            lineas += [f"  ALERTA: {x}" for x in m["alertas"]] or ["  Sin alertas."]
        else:
            lineas.append(f"{n}: ningún valor con rating alcista vigente; todo en efectivo.")
    if "real" in salida:
        r, moneda = salida["real"], args.moneda_base or ""
        if r.get("cola"):
            cl, fr = r["cola"], r.get("frtb", {})
            lineas += [f"Tu cartera real: {r['valor_total']:,.0f} {moneda}, invertido {r['invertido']:.0%}",
                       f"  VaR 99 %: {cl['VaR 99 histórico']:.2%} ({cl['VaR 99 histórico'] * r['valor_total']:,.0f} {moneda}) · "
                       f"ES 97,5 %: {cl['ES 97,5 histórico']:.2%} ({cl['ES 97,5 histórico'] * r['valor_total']:,.0f} {moneda}) · "
                       f"ES 10 días: {fr.get('ES ajustado por liquidez', np.nan):.2%}"]
            lineas += [f"  ALERTA: {x}" for x in r["alertas"]] or ["  Sin alertas."]
        else:
            lineas.append(f"Tu cartera real: {r.get('valor_total', total):,.0f} {moneda}, todo en efectivo.")
    texto = "\n".join(lineas)
    Path(args.carpeta).mkdir(parents=True, exist_ok=True)
    (Path(args.carpeta) / "alerta.json").write_text(json.dumps(salida, indent=1, ensure_ascii=False, default=str),
                                                    encoding="utf-8")
    (Path(args.carpeta) / "alerta.txt").write_text(texto + "\n", encoding="utf-8")
    if mr.en_sombra(args, t):     # en sombra no se imprime nada que pudiera acabar en Telegram (H4)
        print(f"Alerta en sombra guardada en {Path(args.carpeta) / 'alerta.json'} (no se muestra hasta después del "
              f"{pd.Timestamp(args.sombra_hasta).date()}).")
    else:
        print(texto)


def main() -> None:
    ap = argparse.ArgumentParser(description="Riesgo de la cartera real y de la híbrida (Middle Office)")
    mr.argumentos(ap)
    ap.set_defaults(carpeta="alerta_cartera_real")
    ap.add_argument("--cartera-real", help="cartera_real.csv de tr_lectura.py (valor,cantidad; EFECTIVO para el efectivo)")
    ap.add_argument("--movimientos", help="movimientos.csv de tr_lectura.py (ingresos y retiradas para el P&L real)")
    ap.add_argument("--medir", default=HIBRIDA, help="carteras del libro que se miden además de la real (separadas por comas)")
    ap.add_argument("--fecha", help="por defecto, el último cierre")
    args = ap.parse_args()
    args.rf, args.origen_rf = rd.resolver_rf(args, un.INICIO, args.fecha)
    alerta(args)


if __name__ == "__main__":
    main()
