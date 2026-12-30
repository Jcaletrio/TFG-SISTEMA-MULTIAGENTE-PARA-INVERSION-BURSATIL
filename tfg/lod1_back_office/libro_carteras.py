"""
Libro de las carteras simuladas (Back Office): una cartera por fuente y regla, todas con la misma construcción.

Oficina: Back Office · Línea: primera línea (LoD1)
Propietario: Back Office (tfg-bo)
Cuándo corre: cada noche laborable en el cierre del día, con los agentes de esa noche (tfg-bo-libro), con el libro largo;
              el backtesting mensual del Middle Office lee ese libro largo
Lee: ratings de cada fuente (fuentes.py), precios; reglas de construcción de carteras.py
Escribe: libro_carteras/resultados/catalogo.csv, diario_*.csv, diario_largo_*.csv, informe.md

Para cada fuente de ratings (agentes, humano, Investing, consenso de Yahoo, los cinco modelos de referencia, las
siete reglas de FINSABER, Siempre Overweight y Siempre Hold) lleva dos carteras con la misma regla (carteras.py):
1/N entre sus valores alcistas y mínima varianza entre esos mismos valores, con reajuste semanal y los mismos
costes. Añade 1/N comprar y mantener (la referencia de H2, con su coste de entrada) y el índice. Así agentes y
modelos se miden igual: mismo simulador, mismas reglas, mismos costes y un solo catálogo (catalogo.csv) que leen
el Middle Office, la Validación y la LoD3.

Cada fila es un día t: pesos fijados al cierre de t, órdenes, costes (1 € por orden, 0,05 % de deslizamiento y
0,25 % de cambio fuera del euro) y tres rentabilidades realizadas en t+1:
  retorno_hipotetico  w·r con los pesos de t fijos y sin costes (P&L hipotético del backtesting de MAR32);
  retorno             real: descontado el coste del reajuste de t, (1 − coste)·(1 + w·r) − 1 (P&L real);
  retorno_riesgo      w·r con las series del modelo de riesgo (con el relleno de valores sin historia): el P&L
                      teórico del modelo, para la prueba de atribución de P&L (PLA).
No calcula riesgo: el VaR y el ES de cada fila los pone el Middle Office (motor_riesgo.riesgo_libro).

El libro largo (diario_largo_*.csv) lleva desde --inicio-largo (por defecto, diez años antes del inicio) las
carteras que se pueden reconstruir sin sesgo de anticipación: reglas de FINSABER, Siempre Overweight, Siempre
Hold, 1/N comprar y mantener e índice. Los agentes y el humano no (no hay LLM ni decisiones hacia atrás) y los
modelos de referencia tampoco (se calibraron con esos años: estarían dentro de la muestra). El libro corre igual
cualquier día: no hay nada propio de enero salvo los valores por defecto del estudio.
Es un libro simulado: la cartera real la lee tr_lectura.py y la concilia conciliacion_back_office.py.

Uso:
  python -m tfg.lod1_back_office.libro_carteras --registro ~/.tradingagents/memory/trading_memory.md \\
         --humano diario_decisiones.csv --investing investing.csv --consenso consenso_yahoo/consenso.csv \\
         --referencias modelos_referencia/referencias_5niveles_vivo.csv --indice ^GSPC --moneda-base EUR
Recomendaciones del PM en otro formato: --recomendaciones recos.csv con columnas fecha,valor,rating.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import tfg.comun.rendimiento as rd
import tfg.comun.universo as un
import tfg.lod1_front_office.fuentes as fz
from tfg.comun.libro import (AGENTES, COLUMNAS_CATALOGO, HIBRIDA, INDICE, REFERENCIA, REGLA_1N, REGLA_BH,
                             REGLA_INDICE, REGLA_MV, archivo, nombre_cartera)
from tfg.comun.precios import cargar_precios, moneda_de, Universo
from tfg.lod1_front_office.carteras import COLORES, leer_recomendaciones, objetivos_fuente, objetivos_referencia


def coste_proporcional(valor: str, args) -> float:
    """Coste por unidad de volumen negociado: deslizamiento y, fuera del euro, margen de cambio (plan:
    1 € por orden + 0,25 % + 0,05 %; igual que referencias_finsaber.py)."""
    fuera = moneda_de(valor) not in (None, "EUR")
    return getattr(args, "deslizamiento", 0.0005) + (getattr(args, "cambio", 0.0025) if fuera else 0.0)


def simular(universo: Universo, objetivo, fechas: pd.DatetimeIndex, reajustes: set, args) -> pd.DataFrame:
    """Una fila por día t: pesos fijados al cierre de t, órdenes y costes, y las rentabilidades realizadas en t+1
    (hipotética, real y del modelo de riesgo). La última fila es la posición de hoy, con el resultado pendiente
    (fecha_resultado vacía): es la que miden esta noche el motor de riesgo y la alerta. El primer día siempre se reajusta; sin más reajustes, es comprar y
    mantener. El coste se paga al cierre de t con la cartera, así que la rentabilidad real es
    (1 − coste)·(1 + w·r) − 1: contabilidad exacta, la misma para todas las carteras (hasta el 22/12/2026 se
    restaba el coste sin el término cruzado)."""
    activos = list(universo.rets.columns)
    pos = universo.pos
    R = universo.rets.fillna(0.0).to_numpy()
    RR = universo.rets_riesgo.fillna(0.0).to_numpy()
    proporcional = np.array([coste_proporcional(a, args) for a in activos])
    w = np.zeros(len(activos))
    riqueza, filas = 1.0, []
    for i, t in enumerate(fechas):
        ordenes, coste, rotacion = 0, 0.0, 0.0
        if t in reajustes or i == 0:
            obj = objetivo(t)
            nuevo = np.array([obj.get(a, 0.0) for a in activos], dtype=float)
            cambio = np.abs(nuevo - w)
            negocia = cambio > 1e-4
            ordenes = int(negocia.sum())
            coste = ordenes * args.coste_orden / (args.capital * riqueza) + float((cambio * proporcional)[negocia].sum())
            rotacion = float(cambio.sum())
            w = nuevo
        fila = {"fecha": t, "fecha_resultado": pd.NaT, "retorno": np.nan, "retorno_hipotetico": np.nan,
                "retorno_riesgo": np.nan, "invertido": float(w.sum()), "n_valores": int((w > 0).sum()),
                "ordenes": ordenes, "coste": coste, "rotacion": rotacion,
                "pesos": json.dumps({a: round(float(x), 10) for a, x in zip(activos, w) if x > 0})}
        if i == len(fechas) - 1:          # posición de hoy: su resultado se conoce en la sesión siguiente
            filas.append(fila)
            break
        t1 = fechas[i + 1]
        r_act, r_rie = R[pos[t1]], RR[pos[t1]]
        hipotetico = float(w @ r_act)
        r_p = (1 - coste) * (1 + hipotetico) - 1
        riqueza *= 1 + r_p
        fila.update({"fecha_resultado": t1, "retorno": r_p, "retorno_hipotetico": hipotetico, "retorno_riesgo": float(w @ r_rie)})
        filas.append(fila)
        valor = w * (1 + r_act)
        w = valor / ((1 - w.sum()) + valor.sum())
    return pd.DataFrame(filas).set_index("fecha")


def fechas_reajuste(fechas: pd.DatetimeIndex, frecuencia: str) -> set:
    clave = fechas.to_period("W-FRI") if frecuencia == "semanal" else fechas.to_period("M")
    return set(pd.Series(fechas, index=fechas).groupby(clave).max())


def metricas(df: pd.DataFrame, rf: float) -> dict:
    """Métricas de la rentabilidad real (después de costes) con tfg.comun.rendimiento: la misma regla en todo el TFG
    (sin anualizar con menos de 63 sesiones, Calmar con 756 o más, tipo libre de riesgo del plan)."""
    df = df.dropna(subset=["retorno"])
    m = rd.resultados(df["retorno"], None, rf)
    return {"Rentab. acumulada": m.get("rentabilidad", np.nan), "Rentab. anualizada": m.get("rentabilidad_anualizada", np.nan),
            "Volatilidad anual": m.get("volatilidad_anual", np.nan),
            "Sharpe": m.get("sharpe", np.nan), "Sortino": m.get("sortino", np.nan),
            "Máx. caída": m.get("caida_maxima", np.nan), "Calmar": m.get("calmar", np.nan),
            "Días ganadores": m.get("dias_ganadores", np.nan), "Rotación anual": rd.rotacion_anual(df),
            "Invertido medio": df["invertido"].mean(), "Órdenes": int(df["ordenes"].sum()),
            "Costes": float(df["coste"].sum())}


def _fmt(v, pct=False) -> str:
    if isinstance(v, str):
        return v
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    if pct:
        return f"{v:.2%}"
    return f"{v:.3f}" if isinstance(v, float) else str(v)


def _tabla(filas: dict, pct_claves: set) -> list[str]:
    """Una fila por cartera (con muchas carteras, las columnas no caben)."""
    claves = list(next(iter(filas.values())))
    out = ["| Cartera | " + " | ".join(claves) + " |", "|---" * (len(claves) + 1) + "|"]
    for n, m in filas.items():
        out.append(f"| {n} | " + " | ".join(_fmt(m[k], k in pct_claves) for k in claves) + " |")
    return out


DESTACADAS = (AGENTES, HIBRIDA, REFERENCIA, INDICE, "Siempre Overweight · 1/N", "Siempre Overweight · mín. var.")


def graficos(res: dict, dir_res: Path, sufijo: str = "") -> None:
    """Curvas de las carteras destacadas; las demás, en gris de fondo."""
    fig, (ax, axd) = plt.subplots(2, 1, figsize=(11, 7), dpi=100, sharex=True,
                                  gridspec_kw={"height_ratios": [2, 1]})
    for nombre, df in sorted(res.items(), key=lambda x: x[0] in DESTACADAS):
        curva = (1 + df.dropna(subset=["retorno"]).set_index("fecha_resultado")["retorno"]).cumprod()
        if nombre in DESTACADAS:
            ax.plot(curva.index, curva, label=nombre, color=COLORES.get(nombre), lw=1.8)
            axd.plot(curva.index, curva / curva.cummax().clip(lower=1.0) - 1, color=COLORES.get(nombre), lw=1.4)
        else:
            ax.plot(curva.index, curva, color="#d0d0d0", lw=0.8, zorder=0)
    ax.set_ylabel("Valor (inicio = 1)")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    axd.set_ylabel("Caída desde máximo")
    axd.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(dir_res / f"curvas{sufijo}.png")
    plt.close(fig)


def catalogo(fuentes: list, universo: Universo, valores: list[str], args) -> list[dict]:
    """Una entrada por cartera: fuente, regla, si usa un LLM, si tiene libro largo y su función de pesos."""
    out = []
    for f in fuentes:
        obj = objetivos_fuente(universo, f.ratings, args)
        for regla in (REGLA_1N, REGLA_MV):
            out.append({"nombre": nombre_cartera(f.nombre, regla), "fuente": f.nombre, "regla": regla,
                        "reajuste": args.rebalanceo, "con_llm": f.con_llm, "historia_larga": f.historia_larga,
                        "descripcion": f.descripcion, "objetivo": obj[regla]})
    ref = objetivos_referencia(universo, valores, args)
    out.append({"nombre": REFERENCIA, "fuente": "Referencia", "regla": REGLA_BH, "reajuste": "ninguno",
                "con_llm": False, "historia_larga": True, "objetivo": ref[REGLA_BH],
                "descripcion": "todo el universo a partes iguales el primer día, sin reajustes (H2)"})
    if REGLA_INDICE in ref:
        out.append({"nombre": INDICE, "fuente": "Referencia", "regla": REGLA_INDICE, "reajuste": "ninguno",
                    "con_llm": False, "historia_larga": True, "objetivo": ref[REGLA_INDICE],
                    "descripcion": f"índice {args.indice}"})
    for e in out:
        e["archivo"] = archivo(e["nombre"])
    return out


def llevar_libro(args) -> None:
    pm = None
    if args.registro or args.recomendaciones:
        pm = leer_recomendaciones(Path(args.registro) if args.registro else None,
                                  Path(args.recomendaciones) if args.recomendaciones else None)
    valores = sorted(set(args.valores.split(",")) if args.valores
                     else set(un.VALORES) | (set(pm["valor"]) if pm is not None else set()))
    inicio = pd.Timestamp(args.inicio) if args.inicio else (pm["fecha"].min() if pm is not None else pd.Timestamp(un.INICIO))
    largo = not args.sin_historia_larga
    inicio_largo = pd.Timestamp(args.inicio_largo) if args.inicio_largo else inicio - pd.DateOffset(years=10)
    # Ancla fija de las reglas: la posición de un día no depende de si se lleva o no el libro largo.
    ancla = min(inicio, inicio_largo, fz.ancla_reglas(inicio))
    desde = (ancla - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
    hasta = (pd.Timestamp.today() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    tickers = valores + ([args.indice] if args.indice else [])
    precios = cargar_precios(tickers, desde, hasta, args)
    valores = [v for v in valores if v in precios]
    universo = Universo(precios, args.indice)
    for v, (k, esc) in universo.rellenos.items():
        print(f"  aviso: {v}: {k} sesiones anteriores a su cotización rellenadas con {args.indice} × {esc:.2f} (solo riesgo)")
    fin = pd.Timestamp(args.fin) if args.fin else precios.index[-1]
    fechas = precios.index[(precios.index >= inicio) & (precios.index <= fin)]
    if len(fechas) < 2:
        # No es un fallo: pasa los primeros días (el 1/01 es festivo en las dos bolsas). Se borra el libro corto de
        # otra ejecución para que nadie mida carteras viejas; el largo y el catálogo se conservan (28/12/2026, §11).
        dir_res = Path(args.carpeta) / "resultados"
        for viejo in dir_res.glob("diario_*.csv"):
            if not viejo.name.startswith("diario_largo_"):
                viejo.unlink()
        print(f"Aún no hay dos sesiones con precios desde el {inicio:%d/%m/%Y}: el libro corto empieza cuando las "
              f"haya (sesiones: {len(fechas)}). Nada que llevar hoy.")
        return
    reajustes = fechas_reajuste(fechas, args.rebalanceo)
    fuentes = fz.todas(args, valores, precios.index[precios.index <= fin], max(ancla, precios.index[0]))
    cat = catalogo(fuentes, universo, valores, args)
    dir_res = Path(args.carpeta) / "resultados"
    dir_res.mkdir(parents=True, exist_ok=True)
    for viejo in list(dir_res.glob("diario_*.csv")):       # un libro por ejecución: sin restos de otro catálogo
        viejo.unlink()

    res = {}
    for e in cat:
        df = simular(universo, e["objetivo"], fechas, set() if e["reajuste"] == "ninguno" else reajustes, args)
        df.to_csv(dir_res / f"diario_{e['archivo']}.csv")
        res[e["nombre"]] = df
    rf, origen_rf = rd.resolver_rf(args, fechas[0], fechas[-1])
    met = {n: metricas(df, rf) for n, df in res.items()}
    graficos(res, dir_res)

    L = ["# Libro de las carteras simuladas (Back Office)\n",
         f"Periodo: {fechas[0].date()} a {fechas[-1].date()} ({len(fechas) - 1} días) · universo: "
         f"{len(valores)} valores · {len(fuentes)} fuentes de ratings · {len(cat)} carteras · moneda: "
         f"{args.moneda_base or 'local de cada valor'} · reajuste {args.rebalanceo} · tope {args.tope:.0%} · vigencia "
         f"de los ratings {args.vigencia_dias} días · coste {args.coste_orden} por orden sobre {args.capital:,.0f} de "
         f"capital, más {args.deslizamiento:.2%} de deslizamiento y {args.cambio:.2%} de cambio fuera del euro\n",
         "Una sola construcción para todas las fuentes (carteras.py): 1/N y mínima varianza entre los valores con "
         "rating alcista vigente. Rentabilidad real, después de costes. El riesgo previsto y su backtesting son del "
         "Middle Office (motor_riesgo.py y backtesting_var.py), con el catálogo (catalogo.csv).\n",
         "## 1. Rendimiento\n"]
    L += _tabla(met, {"Rentab. acumulada", "Rentab. anualizada", "Volatilidad anual", "Máx. caída",
                      "Días ganadores", "Rotación anual", "Invertido medio", "Costes"})
    L.append(f"\nMétricas de tfg.comun.rendimiento, las mismas en todo el TFG: tipo libre de riesgo {origen_rf}; sin "
             "rentabilidad anualizada con menos de 63 sesiones ni Calmar con menos de 756. El informe de rendimiento "
             "completo (operaciones, frente al índice, contrastes) es de la segunda línea (rendimiento_fuentes.py).")
    if HIBRIDA in res:
        h = res[HIBRIDA]
        reaj = h[(h["ordenes"] > 0) & (h["n_valores"] > 0)]
        if len(reaj):
            iguales = np.mean([len(set(round(x, 3) for x in json.loads(p).values())) == 1 for p in reaj["pesos"]])
            L.append(f"\nLa cartera híbrida tuvo de media {reaj['n_valores'].mean():.1f} valores. En el "
                     f"{iguales:.0%} de los reajustes sus pesos salieron iguales, así que ahí no se distinguió "
                     "de la de los agentes (1/N). Si pasa a menudo, el tope está forzando pesos iguales: "
                     "súbelo por encima de 2 dividido por el número medio de valores.")
    L += ["\n![Curvas](curvas.png)\n"]

    largos = [e for e in cat if e["historia_larga"]]
    if largo and largos:
        fechas_l = precios.index[(precios.index >= inicio_largo) & (precios.index <= fin)]
        reaj_l = fechas_reajuste(fechas_l, args.rebalanceo)
        res_l = {}
        for e in largos:
            df = simular(universo, e["objetivo"], fechas_l, set() if e["reajuste"] == "ninguno" else reaj_l, args)
            df.to_csv(dir_res / f"diario_largo_{e['archivo']}.csv")
            res_l[e["nombre"]] = df
        graficos(res_l, dir_res, "_largo")
        L += ["\n## 2. Libro largo (carteras sin LLM ni calibración dentro de la muestra)\n",
              f"Desde {fechas_l[0].date()} ({len(fechas_l) - 1} días). Las reglas de FINSABER, las constantes, 1/N "
              "comprar y mantener y el índice no dependen de los agentes ni de datos del periodo, así que su libro se "
              "lleva años atrás sin sesgo de anticipación; el Middle Office lo usa para el backtesting del VaR y del ES "
              "con historia larga (diario_largo_*.csv). Los modelos de referencia no entran: se calibraron con esos años.\n"]
        L += _tabla({n: metricas(df, rf) for n, df in res_l.items()},
                    {"Rentab. acumulada", "Rentab. anualizada", "Volatilidad anual", "Máx. caída", "Días ganadores",
                     "Rotación anual", "Invertido medio", "Costes"})
        L += ["\n![Curvas largas](curvas_largo.png)\n"]

    pd.DataFrame([{k: e[k] for k in COLUMNAS_CATALOGO} for e in cat]).to_csv(dir_res / "catalogo.csv", index=False)
    L += ["\n## Notas\n",
          "- Solo largos; lo que no se invierte queda en efectivo sin remunerar.",
          "- Cuentan como alcistas SB y B (Buy y Overweight del PM; Strong Buy y Buy de Investing; invertida en las "
          "reglas de FINSABER). Hold, Underweight y Sell no entran; un rating ilegible no cuenta.",
          "- Si el tope no cabe (pocos valores), se relaja hasta pesos iguales.",
          "- Un rating fechado el día d solo cuenta en reajustes posteriores a d; los pesos se fijan al cierre del día "
          "de reajuste y rinden desde la sesión siguiente. Igual para todas las fuentes.",
          "- Siempre Overweight con 1/N es la antigua «1/N reajustada» del universo y con mínima varianza la antigua "
          "«Mínima varianza»; comprar y mantener de FINSABER coincide con Siempre Overweight y no se repite.",
          "- Este libro es simulado: la cartera real de Trade Republic la lee tr_lectura.py y la concilia "
          "conciliacion_back_office.py."]
    (dir_res / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Libro en {dir_res} ({len(cat)} carteras, catalogo.csv) e informe en {dir_res / 'informe.md'}")
    for n in DESTACADAS:
        if n in met:
            m = met[n]
            print(f"  {n:32s} rentab. {m['Rentab. acumulada']:+.2%}  Sharpe {_fmt(m['Sharpe'])}  "
                  f"máx. caída {m['Máx. caída']:.2%}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Libro de las carteras simuladas (Back Office)")
    ap.add_argument("--registro", help="trading_memory.md de TradingAgents")
    ap.add_argument("--recomendaciones", help="CSV con fecha,valor,rating del PM")
    ap.add_argument("--humano", help="diario humano (plantillas/diario_decisiones.csv)")
    ap.add_argument("--investing", help="resumen técnico de Investing.com (fecha,valor,horizonte,senal)")
    ap.add_argument("--consenso", help="consenso_yahoo/consenso.csv")
    ap.add_argument("--referencias", help="emisiones de modelos_referencia.py (exportar --origen vivo)")
    ap.add_argument("--sin-finsaber", action="store_true", help="sin las siete reglas de FINSABER")
    ap.add_argument("--valores", help="limita el universo (tickers separados por comas)")
    ap.add_argument("--indice", help="índice de referencia, p. ej. ^GSPC o ^NDX")
    ap.add_argument("--moneda-base", help="convierte todo a esta moneda, p. ej. EUR")
    ap.add_argument("--csv", help="carpeta con TICKER.csv (Date,...,Close) en vez de yfinance")
    ap.add_argument("--carpeta", default="libro_carteras")
    ap.add_argument("--tope", type=float, default=0.20, help="peso máximo por valor")
    ap.add_argument("--ventana-cov", type=int, default=252)
    ap.add_argument("--vigencia-dias", type=int, default=7, help="días naturales que sigue vigente un rating")
    ap.add_argument("--inicio", help="primer día (por defecto, la primera recomendación del PM)")
    ap.add_argument("--fin", help="último día (por defecto, el último precio)")
    ap.add_argument("--inicio-largo", help="primer día del libro largo (por defecto, diez años antes del inicio)")
    ap.add_argument("--sin-historia-larga", action="store_true", help="no lleva el libro largo")
    ap.add_argument("--rebalanceo", choices=["semanal", "mensual"], default="semanal")
    ap.add_argument("--capital", type=float, default=10000.0)
    ap.add_argument("--coste-orden", type=float, default=1.0)
    ap.add_argument("--cambio", type=float, default=0.0025, help="margen de cambio por volumen fuera del euro")
    ap.add_argument("--deslizamiento", type=float, default=0.0005, help="deslizamiento por volumen negociado")
    ap.add_argument("--rf", type=float, help="tipo libre de riesgo anual (por defecto, el €STR medio de --estr)")
    ap.add_argument("--estr", help="estr.csv (fecha,tipo en %) con el €STR del BCE")
    llevar_libro(ap.parse_args())


if __name__ == "__main__":
    main()
