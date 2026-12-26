"""
Backtesting del VaR y del ES de todas las carteras del libro (Middle Office).

Oficina: Middle Office (riesgo) · Línea: segunda línea (LoD2)
Propietario: Middle Office (tfg-mo)
Cuándo corre: el día 1 de cada mes (ventana mensual, 09:00, tfg-mo-backtesting), al cerrar el periodo del
              estudio (1/02/2027) y antes de cada sello de la LoD2
Lee: libro_carteras/resultados/catalogo.csv, diario_*.csv y diario_largo_*.csv, precios
Escribe: backtesting_var/resultados/ (riesgo_*.csv, backtesting_*.csv, informe.md, gráficos)

Lee el libro del Back Office (todas las carteras del catálogo: agentes, humano, Investing, consenso, modelos de
referencia, reglas de FINSABER, constantes, 1/N comprar y mantener e índice), calcula con el motor de riesgo el VaR y
el ES previstos en cada fila con cinco métodos (histórico, que es el modelo principal, EWMA, t de Student, GARCH-t y
simulación histórica filtrada) y los contrasta con el resultado del día siguiente, como MAR32:
  1. P&L hipotético (pesos de t fijos, sin costes) y P&L real (después de costes), por separado: excepciones,
     Kupiec, Christoffersen, cobertura condicional, semáforo de Basilea (250 días) y Z2 de Acerbi y Székely.
  2. Backtesting de mesa del FRTB: más de 12 excepciones al 99 % o de 30 al 97,5 % en 250 días (con el P&L real o
     con el hipotético) deja a la mesa sin modelo interno.
  3. Prueba de atribución de P&L (PLA): Spearman y Kolmogorov-Smirnov entre el P&L teórico del modelo (con las
     series de riesgo, que rellenan los valores sin historia) y el hipotético.
  4. Backtesting por valor: VaR 95 % histórico de cada acción frente a su rentabilidad del día siguiente (unas 190
     observaciones en un mes de diez valores), porque 19 sesiones por cartera no tienen potencia.
  5. Historia larga: lo mismo con el libro largo (desde diez años antes del inicio), que solo tiene las carteras sin
     LLM ni calibración dentro de la muestra.
  6. Alertas que habrían saltado (ES 97,5 % por encima del 3 %, salto del 50 % frente a su media de 20 días o
     pérdida peor que el VaR 99 %).
Funciona con cualquier periodo: lo que haya en el libro. En sombra hasta --sombra-hasta (plan, apartado 9).

Uso:
  python -m tfg.lod2_middle_office.backtesting_var --carteras libro_carteras/resultados --moneda-base EUR
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import tfg.comun.universo as un
from tfg.comun.libro import AGENTES, HIBRIDA, REFERENCIA, archivo, leer_libro
from tfg.comun.precios import cargar_precios, Universo
from tfg.comun.presentacion import _tabla_md
from tfg.lod2_middle_office.motor_riesgo import (COLUMNAS_LIBRO, DESDE_ESTRES, METODOS_LIBRO, _n, _p, backtesting_mesa,
                                                 kupiec, pla, riesgo_libro, tabla_backtesting, var_historico)

DESTACADAS = (AGENTES, HIBRIDA, REFERENCIA, "Siempre Overweight · mín. var.")
PYG = {"hipotético": "retorno_hipotetico", "real": "retorno"}


def alertas(df: pd.DataFrame, limite: float, salto: float) -> pd.DataFrame:
    """Marca, para cada día t, las alertas que habrían saltado al cierre de t (en sombra)."""
    a = pd.DataFrame(index=df.index)
    a["limite"] = df["es975"] > limite
    media20 = df["es975"].rolling(20).mean().shift(1)
    a["salto"] = df["es975"] > (1 + salto) * media20
    perdida_hoy = df["retorno"].shift(1)                  # rentabilidad realizada el día t
    a["excepcion"] = perdida_hoy < -df["var99"].shift(1)
    a["alguna"] = a[["limite", "salto", "excepcion"]].any(axis=1) & (df["invertido"] > 0)
    return a


def mesa_y_pla(df: pd.DataFrame) -> dict:
    """Backtesting de mesa (con el P&L real y con el hipotético) y PLA de una cartera, con el modelo principal."""
    d = df.dropna(subset=["retorno_hipotetico"])
    d = d[d["invertido"] > 0]
    out = {}
    for nombre, col in PYG.items():
        r = d[col].to_numpy()
        m = backtesting_mesa(r < -d["var975"].to_numpy(), r < -d["var99"].to_numpy())
        out[f"Mesa ({nombre})"] = f"{m['estado']} · {m['excepciones_99']} al 99 %, {m['excepciones_975']} al 97,5 %"
        out[f"_apta_{nombre}"] = m["estado"]
    p = pla(d["retorno_riesgo"].to_numpy(), d["retorno_hipotetico"].to_numpy()) if "retorno_riesgo" in d else {}
    out["PLA: Spearman"] = _n(p.get("spearman", np.nan))
    out["PLA: KS"] = _n(p.get("ks", np.nan), 3)
    out["PLA: zona"] = p.get("zona", "-")
    return out


def por_valor(universo: Universo, valores: list[str], desde: pd.Timestamp, hasta: pd.Timestamp, ventana: int) -> tuple:
    """VaR 95 % histórico de cada valor al cierre de t (serie de riesgo, ventana de `ventana` sesiones) frente a su
    rentabilidad realizada en t+1, para los días del libro."""
    fechas = universo.rets.index[(universo.rets.index >= desde) & (universo.rets.index < hasta)]
    filas, exc_todas = [], []
    for v in valores:
        if v not in universo.rets:
            continue
        exc = []
        for t in fechas:
            i = universo.pos[t]
            if i + 1 >= len(universo.rets) or not universo.cotiza(t, [v]):
                continue
            r1 = universo.rets[v].iloc[i + 1]
            if not np.isfinite(r1):
                continue
            exc.append(r1 < -var_historico(universo.ventana(t, [v], ventana)[:, 0], 0.95))
        if exc:
            x, esp, p = kupiec(np.array(exc), 0.05)
            filas.append({"Valor": v, "Días": len(exc), "Excepciones": x, "Esperadas": f"{esp:.1f}", "Kupiec (p)": _p(p)})
            exc_todas += exc
    if not exc_todas:
        return pd.DataFrame(), None
    x, esp, p = kupiec(np.array(exc_todas), 0.05)
    return pd.DataFrame(filas), {"Observaciones": len(exc_todas), "Excepciones": x, "Esperadas": f"{esp:.1f}", "Kupiec (p)": _p(p)}


def con_riesgo(libro: dict, universo: Universo, args) -> dict:
    return {n: df.drop(columns=[c for c in COLUMNAS_LIBRO if c in df])
            .join(riesgo_libro(universo, df, args.ventana, args.ventana_garch, args.reestimar))
            for n, df in libro.items()}


def tablas(res: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Backtesting de todas las carteras y métodos, con el P&L hipotético y con el real; y mesa y PLA."""
    filas = []
    for nombre, col in PYG.items():
        for n, df in res.items():
            for f in tabla_backtesting(df, col, METODOS_LIBRO):
                filas.append({"P&L": nombre, "Cartera": n, **f})
    mesa = pd.DataFrame([{"Cartera": n, **{k: v for k, v in mesa_y_pla(df).items() if not k.startswith("_")}}
                         for n, df in res.items() if (df["invertido"] > 0).any()])
    return pd.DataFrame(filas), mesa


def _grafico_var(res: dict, ruta: Path, nombre: str) -> None:
    df = res.get(nombre)
    if df is None:
        return
    df = df.dropna(subset=["retorno_hipotetico"])
    df = df[df["invertido"] > 0]
    if df.empty:
        return
    fig, ax = plt.subplots(figsize=(11, 4), dpi=100)
    x = df["fecha_resultado"]
    ax.bar(x, df["retorno_hipotetico"], color="#999999", width=1.0, label="P&L hipotético del día siguiente")
    ax.plot(x, -df["var99"], color="#d7191c", lw=1.2, label="VaR 99 % histórico")
    ax.plot(x, -df["var99_fhs"], color="#2c7bb6", lw=1.0, label="VaR 99 % HS filtrada")
    ax.plot(x, -df["es975"], color="#fdae61", lw=1.0, ls="--", label="ES 97,5 % histórico")
    exc = df["retorno_hipotetico"] < -df["var99"]
    ax.scatter(x[exc], df["retorno_hipotetico"][exc], color="#d7191c", zorder=3, label="Excepción VaR 99 %")
    ax.set_title(nombre, loc="left")
    ax.legend(fontsize=8, ncol=3)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def _seccion(res: dict, titulo: str) -> list[str]:
    bt, mesa = tablas(res)
    principal = bt[bt["Método"] == "histórico"]
    L = [f"### {titulo}: modelo principal (simulación histórica), P&L hipotético y real\n"]
    cols = ["P&L", "Cartera", "Días", "Exc. 95 %", "Kupiec 95 %", "Christoffersen 95 %", "Cob. condicional 95 %",
            "Exc. 99 %", "Kupiec 99 %", "Cob. condicional 99 %", "Semáforo", "Z2 (ES 97,5)"]
    L += [_tabla_md(principal[[c for c in cols if c in principal]]) if len(principal) else "Sin días con resultado.",
          f"\n### {titulo}: los cinco métodos en las carteras destacadas (P&L hipotético)\n"]
    otros = bt[(bt["P&L"] == "hipotético") & bt["Cartera"].isin(DESTACADAS)]
    L += [_tabla_md(otros.drop(columns=["P&L"])) if len(otros) else "Sin carteras destacadas en este libro.",
          f"\n### {titulo}: mesa del FRTB y atribución de P&L\n", _tabla_md(mesa) if len(mesa) else "Sin carteras invertidas."]
    return L


def main() -> None:
    ap = argparse.ArgumentParser(description="Backtesting del VaR y del ES de las carteras del libro (Middle Office)")
    ap.add_argument("--carteras", default="libro_carteras/resultados", help="carpeta del libro (catalogo.csv)")
    ap.add_argument("--csv", help="carpeta con TICKER.csv en vez de yfinance")
    ap.add_argument("--carpeta", default="backtesting_var")
    ap.add_argument("--moneda-base", default="EUR")
    ap.add_argument("--indice", default="^GSPC", help="índice para rellenar valores con poca historia")
    ap.add_argument("--desde-precios", default=DESDE_ESTRES)
    ap.add_argument("--ventana", type=int, default=250, help="sesiones de la simulación histórica")
    ap.add_argument("--ventana-garch", type=int, default=1000)
    ap.add_argument("--reestimar", type=int, default=63, help="filas entre reestimaciones del GARCH")
    ap.add_argument("--sin-largo", action="store_true", help="sin el libro largo")
    ap.add_argument("--limite-es", type=float, default=0.03, help="límite del ES 97,5 %% a un día")
    ap.add_argument("--salto-es", type=float, default=0.50, help="subida del ES frente a su media de 20 días")
    ap.add_argument("--sombra-hasta", default=un.FIN)
    args = ap.parse_args()

    libro = leer_libro(Path(args.carteras))
    largo = {} if args.sin_largo else leer_libro(Path(args.carteras), largo=True)
    if not libro:
        raise SystemExit(f"No hay diario_*.csv en {args.carteras}; ejecuta antes "
                         "python -m tfg.lod1_back_office.libro_carteras.")
    tickers = sorted({v for d in [libro, largo] for df in d.values() for p in df["pesos"] if isinstance(p, str)
                      for v in json.loads(p)} | set(un.VALORES) | {args.indice})
    hasta = (pd.Timestamp.today() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    base = SimpleNamespace(carpeta=args.carpeta, csv=args.csv, moneda_base=args.moneda_base)
    precios = cargar_precios(tickers, args.desde_precios, hasta, base)
    universo = Universo(precios, args.indice)
    print(f"Riesgo previsto de {len(libro)} carteras del libro y {len(largo)} del libro largo...")
    res, res_l = con_riesgo(libro, universo, args), con_riesgo(largo, universo, args)

    dir_res = Path(args.carpeta) / "resultados"
    dir_res.mkdir(parents=True, exist_ok=True)
    columnas = ["fecha_resultado", "retorno", "retorno_hipotetico", "retorno_riesgo", "invertido", *COLUMNAS_LIBRO]
    for n, df in res.items():
        df[[c for c in columnas if c in df]].to_csv(dir_res / f"riesgo_{archivo(n)}.csv")
    for n, df in res_l.items():
        df[[c for c in columnas if c in df]].to_csv(dir_res / f"riesgo_largo_{archivo(n)}.csv")
    bt, mesa = tablas(res)
    bt.to_csv(dir_res / "backtesting.csv", index=False)
    mesa.to_csv(dir_res / "mesa_y_pla.csv", index=False)
    al = {n: alertas(df, args.limite_es, args.salto_es) for n, df in res.items()}
    _grafico_var(res, dir_res / "var_hibrida.png", HIBRIDA)
    primero = next(iter(res.values()))
    cerradas = primero.dropna(subset=["retorno"])
    valores = [v for v in un.VALORES if v in universo.rets]
    tabla_v, total_v = por_valor(universo, valores, cerradas.index.min(), cerradas["fecha_resultado"].max(), args.ventana)
    L = ["# Backtesting del VaR y del ES (Middle Office)\n",
         f"Libro del Back Office: {args.carteras} · {len(res)} carteras · {len(cerradas)} días con resultado, del "
         f"{cerradas.index.min().date()} al {cerradas['fecha_resultado'].max().date()} · motor de riesgo "
         f"(motor_riesgo.riesgo_libro), {args.ventana} sesiones en {args.moneda_base}.\n",
         "## 1. VaR y ES a un día (medias del periodo, modelo principal)\n",
         _tabla_md(pd.DataFrame([{"Cartera": n, "VaR 95 %": f"{df['var95'].mean():.2%}", "VaR 99 %": f"{df['var99'].mean():.2%}",
                                  "ES 97,5 %": f"{df['es975'].mean():.2%}", "ES 97,5 % GARCH-t": f"{df['es975_garch'].mean():.2%}",
                                  "ES 97,5 % HS filtrada": f"{df['es975_fhs'].mean():.2%}"}
                                 for n, df in res.items() if (df["invertido"] > 0).any()])),
         "\n## 2. Periodo del libro\n"]
    L += _seccion(res, "Periodo")
    L += ["\nCon menos de 250 días no hay semáforo ni mesa: son descriptivos. En el periodo en directo el contraste "
          "pre-registrado es el VaR al 95 % (Kupiec y Christoffersen), y el motor se valida con historia larga "
          "(sección 5) y por valor (sección 3). Todas las filas y métodos están en backtesting.csv.\n",
          "![VaR híbrida](var_hibrida.png)\n", "## 3. Backtesting por valor (VaR 95 % histórico)\n"]
    if total_v:
        L += [_tabla_md(tabla_v), "\nTodos juntos: " + ", ".join(f"{k} {v}" for k, v in total_v.items()) +
              ". Las excepciones de valores distintos el mismo día no son independientes (el mercado los mueve a la "
              "vez): el p conjunto es orientativo.\n"]
    else:
        L.append("Sin días con resultado.\n")
    L += ["## 4. Alertas en sombra\n",
          f"Reglas: ES 97,5 % por encima de {args.limite_es:.1%}; ES más de un {args.salto_es:.0%} por "
          "encima de su media de 20 días; o pérdida real del día peor que el VaR 99 % previsto.\n"]
    filas = []
    for n, a in al.items():
        sig = res[n]["retorno"]
        con, sin = sig[a["alguna"]], sig[~a["alguna"]]
        if (res[n]["invertido"] > 0).any():
            filas.append({"Cartera": n, "Días con alerta": int(a["alguna"].sum()), "Por límite": int(a["limite"].sum()),
                          "Por salto": int(a["salto"].sum()), "Por excepción": int(a["excepcion"].sum()),
                          "Rentab. día siguiente (con / sin)": f"{con.mean():.2%} / {sin.mean():.2%}" if len(con) else f"- / {sin.mean():.2%}"})
    L.append(_tabla_md(pd.DataFrame(filas)) if filas else "Sin carteras invertidas.")
    if res_l:
        bt_l, mesa_l = tablas(res_l)
        bt_l.to_csv(dir_res / "backtesting_largo.csv", index=False)
        mesa_l.to_csv(dir_res / "mesa_y_pla_largo.csv", index=False)
        _grafico_var(res_l, dir_res / "var_largo.png", "Siempre Overweight · mín. var.")
        desde_l = min(df.index.min() for df in res_l.values())
        L += ["\n## 5. Historia larga\n",
              f"Desde {desde_l.date()}, con el libro largo (diario_largo_*.csv): reglas de FINSABER, constantes, 1/N "
              "comprar y mantener e índice, que no dependen de los agentes ni se calibraron con estos años y se pueden "
              "llevar atrás sin sesgo de anticipación. Los agentes, el humano y los modelos de referencia no tienen "
              "historia larga.\n"]
        L += _seccion(res_l, "Historia larga")
        L += ["\n![VaR con historia larga](var_largo.png)\n"]
    L += ["\n## Notas\n",
          "- Previsión del día t frente al resultado de t+1, con los pesos que apuntó el Back Office. P&L hipotético: "
          "pesos de t fijos y sin costes; real: después del coste del reajuste de t.",
          "- Kupiec: proporción de excepciones; Christoffersen: independencia; cobertura condicional: las dos a la vez "
          "(χ² con 2 grados de libertad). Semáforo de Basilea con 250 días: verde hasta 4 excepciones al 99 %, ámbar "
          "de 5 a 9 y roja desde 10.",
          "- Z2 de Acerbi y Székely: cerca de 0 si el ES es correcto; por debajo de −0,70 indica que el ES infravalora "
          "las pérdidas (umbral del 5 %).",
          "- PLA: el P&L teórico usa las series del modelo de riesgo; con revaluación completa solo difiere del "
          "hipotético cuando el modelo usa un sustituto (relleno de un valor sin historia).",
          "- En sombra mientras dure el estudio: no llega al humano ni a los agentes (plan, apartado 9)."]
    (dir_res / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    if pd.Timestamp.today().normalize() <= pd.Timestamp(args.sombra_hasta):
        print(f"Informe en sombra en {dir_res / 'informe.md'} (no se abre hasta después del "
              f"{pd.Timestamp(args.sombra_hasta).date()}).")
    else:
        print(f"Informe en {dir_res / 'informe.md'}")


if __name__ == "__main__":
    main()
