"""
Límites de primera línea en sombra: cortacircuitos y riesgo por operación.

Oficina: Front Office · Línea: primera línea (LoD1)
Propietario: Front Office (tfg-fo); umbrales validados por la LoD2
Cuándo corre: riesgo: cada noche laborable (tfg-fo-riesgo); cortacircuitos: cada noche, en el cierre del día (tfg-fo-limites); en sombra (no se muestra hasta febrero); calibración antes del 27/12/2026
Lee: libro_carteras/resultados/diario_*.csv, logs de TradingAgents, precios
Escribe: limites/cortacircuitos/, limites/riesgo/

Ideas de claude-trading-skills (tradermonty): Drawdown Circuit Breaker y Position Sizer, rehechos con datos
que solo miran al pasado. Se aplican en sombra: no cambian las decisiones ni se muestran en enero (H4).

1) cortacircuitos: reglas aplicadas a una cartera diaria del libro (diario_*.csv), valoradas a mercado:
   pérdida diaria ≥ 2 %: detenida la sesión siguiente; caída en la semana ≥ 5 %: hasta el lunes; caída en el
   mes ≥ 8 %: hasta el mes siguiente; caída desde máximos ≥ 10 %: hasta recuperar a menos del 5 %; dos
   posiciones cerradas en pérdidas seguidas: pausa de una sesión. Dos formas de cumplirla («a liquidez» y
   «sin nuevas entradas») y comparación con la versión de tradermonty, que solo cuenta pérdidas realizadas.
   --historico DESDE: calibración con una 1/N del universo (cuántos disparos al año daría cada umbral).
2) riesgo: para cada propuesta del Trader, riesgo por operación = tamaño × distancia al stop; límite del 2 %
   (objetivo 1 %), stop entre 1 y 4 ATR(14), tamaño por fracción fija y «calor» de cartera (límite 6 %).

Uso:
  python -m tfg.lod1_front_office.limites cortacircuitos --diario libro_carteras/resultados/diario_agentes_1_n.csv
  python -m tfg.lod1_front_office.limites cortacircuitos --historico 2023-01-01 [--perdida-diaria 0.035]
  python -m tfg.lod1_front_office.limites riesgo --logs ~/.tradingagents/logs
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from tfg.comun.libro import nombre_de_archivo
from tfg.comun.escala import CINCO, SENTIDO
from tfg.comun.precios import cargar_ohlc
from tfg.comun.presentacion import _estilo, _pct, _tabla_md, SERIES, TINTA, TINTA2
from tfg.comun.registro import _estados, _rating, CAMPO_ENTRADA, campo_precio, CAMPO_STOP
from tfg.comun.universo import nombre, VALORES


REGLAS = {"perdida_diaria": 0.02, "semanal": 0.05, "mensual": 0.08, "desde_maximo": 0.10, "recupera": 0.05,
          "racha": 2, "pausa_sesiones": 1}


def precios_base(valores, args, desde: str) -> pd.DataFrame:
    """Cierres en la moneda base (EUR por defecto), como libro_carteras.py."""
    from tfg.comun.precios import cargar_precios
    hasta = (pd.Timestamp.today() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    return cargar_precios(sorted(set(valores)), desde, hasta, args)


def episodios(pesos: pd.DataFrame, rets: pd.DataFrame) -> pd.DataFrame:
    """Posiciones de principio a fin: contribución realizada a la cartera al cerrarse."""
    filas = []
    for v in pesos.columns:
        w = pesos[v].fillna(0.0)
        abierto, pnl, desde = False, 0.0, None
        for f, wf in w.items():
            r = rets.at[f, v] if v in rets.columns and f in rets.index and pd.notna(rets.at[f, v]) else 0.0
            if wf > 0:
                if not abierto:
                    abierto, pnl, desde = True, 0.0, f
                pnl += wf * r
            elif abierto:
                filas.append({"valor": v, "abre": desde, "cierra": f, "pnl": pnl})
                abierto = False
    return pd.DataFrame(filas, columns=["valor", "abre", "cierra", "pnl"])


def disparos(r: pd.Series, ep: pd.DataFrame | None, solo_realizado: bool = False) -> pd.DataFrame:
    """Reglas evaluadas al cierre de cada día; su efecto empieza en la sesión siguiente."""
    fechas = r.index
    eventos = []
    if solo_realizado:
        real = (ep.groupby("cierra")["pnl"].sum() if ep is not None and len(ep) else pd.Series(dtype=float)).reindex(fechas).fillna(0.0)
        base = real
    else:
        base = r
    nav = (1 + r).cumprod()
    pico = nav.cummax().clip(lower=1.0)
    racha, en_caida = 0, False
    ya_semana, ya_mes = None, None          # cada regla semanal o mensual salta una vez por periodo
    cerrados = ep.sort_values("cierra") if ep is not None and len(ep) else None
    for i, f in enumerate(fechas):
        sem = base[(fechas >= f - pd.Timedelta(days=f.weekday())) & (fechas <= f)]
        mes = base[(fechas.month == f.month) & (fechas.year == f.year) & (fechas <= f)]
        acum = (lambda x: x.sum()) if solo_realizado else (lambda x: (1 + x).prod() - 1)
        if base.iloc[i] <= -REGLAS["perdida_diaria"]:
            eventos.append({"fecha": f, "regla": "pérdida diaria", "observado": base.iloc[i], "hasta": "sesión siguiente"})
        semana, mes_id = (f - pd.Timedelta(days=f.weekday())).date(), (f.year, f.month)
        if acum(sem) <= -REGLAS["semanal"] and ya_semana != semana:
            ya_semana = semana
            eventos.append({"fecha": f, "regla": "caída semanal", "observado": acum(sem), "hasta": "lunes siguiente"})
        if acum(mes) <= -REGLAS["mensual"] and ya_mes != mes_id:
            ya_mes = mes_id
            eventos.append({"fecha": f, "regla": "caída mensual", "observado": acum(mes), "hasta": "mes siguiente"})
        if not solo_realizado:
            dd = nav.iloc[i] / pico.iloc[i] - 1
            if dd <= -REGLAS["desde_maximo"] and not en_caida:
                en_caida = True
                eventos.append({"fecha": f, "regla": "caída desde máximos", "observado": dd, "hasta": "recuperar a −5 %"})
            elif en_caida and dd > -REGLAS["recupera"]:
                en_caida = False
        if cerrados is not None:
            hoy = cerrados[cerrados["cierra"] == f]
            for p in hoy["pnl"]:
                racha = racha + 1 if p < 0 else 0
                if racha >= REGLAS["racha"]:
                    eventos.append({"fecha": f, "regla": "racha de pérdidas", "observado": racha, "hasta": "una sesión"})
                    racha = 0
    return pd.DataFrame(eventos, columns=["fecha", "regla", "observado", "hasta"])


def dias_detenida(r: pd.Series, ev: pd.DataFrame) -> pd.Series:
    """True en las sesiones (de resultado) en que la regla impide aumentar el riesgo."""
    fechas = r.index
    parada = pd.Series(False, index=fechas)
    nav = (1 + r).cumprod()
    for _, e in ev.iterrows():
        i = fechas.get_loc(e["fecha"])
        if i + 1 >= len(fechas):
            continue
        if e["regla"] in ("pérdida diaria", "racha de pérdidas"):
            fin = i + 1 + (REGLAS["pausa_sesiones"] - 1 if e["regla"] == "racha de pérdidas" else 0)
            parada.iloc[i + 1:fin + 1] = True
        elif e["regla"] == "caída semanal":
            lunes = e["fecha"] + pd.Timedelta(days=7 - e["fecha"].weekday())
            parada[(fechas > e["fecha"]) & (fechas < lunes)] = True
        elif e["regla"] == "caída mensual":
            sig = (e["fecha"] + pd.offsets.MonthBegin(1)).normalize()
            parada[(fechas > e["fecha"]) & (fechas < sig)] = True
        elif e["regla"] == "caída desde máximos":
            pico = nav.iloc[:i + 1].max()
            for j in range(i + 1, len(fechas)):
                parada.iloc[j] = True
                if nav.iloc[j] / max(pico, nav.iloc[:j + 1].max()) - 1 > -REGLAS["recupera"]:
                    break
    return parada


def _metricas(r: pd.Series) -> dict:
    nav = (1 + r).cumprod()
    return {"Rentabilidad": _pct(nav.iloc[-1] - 1), "Volatilidad anual": _pct(r.std() * np.sqrt(252)),
            "Caída máxima": _pct((nav / nav.cummax().clip(lower=1.0) - 1).min()),
            "Peor día": _pct(r.min()), "Sesiones": len(r)}


def paso_cortacircuitos(args) -> None:
    carpeta = Path(args.carpeta) / "cortacircuitos"
    carpeta.mkdir(parents=True, exist_ok=True)
    coste = args.cambio + args.deslizamiento
    for k in ("perdida_diaria", "semanal", "mensual", "desde_maximo"):
        if getattr(args, k, None) is not None:
            REGLAS[k] = getattr(args, k)
    if args.historico:
        valores = [v.strip() for v in args.valores.split(",")] if args.valores else VALORES
        p = precios_base(valores, args, args.historico)
        rets = p.pct_change(fill_method=None)
        rets = rets[rets.index >= pd.Timestamp(args.historico)]
        disponibles = rets.notna()
        pesos = disponibles.div(disponibles.sum(axis=1), axis=0).fillna(0.0)
        r = (pesos * rets.fillna(0.0)).sum(axis=1)
        r = r[disponibles.sum(axis=1) > 0]
        pesos = pesos.loc[r.index]
        nombre_cartera = f"1/N del universo desde {args.historico} (calibración, sin LLM)"
    else:
        if not Path(args.diario).exists():      # el libro aún no tiene dos sesiones (28/12/2026, §11)
            print(f"Aún no hay libro corto ({args.diario}): no hay cortacircuitos que medir hoy.")
            return
        d = pd.read_csv(args.diario, parse_dates=["fecha", "fecha_resultado"]).dropna(subset=["retorno"])
        if d.empty:
            print(f"El libro corto aún no tiene ninguna sesión con resultado ({args.diario}): nada que medir hoy.")
            return
        r = pd.Series(d["retorno"].to_numpy(), index=d["fecha_resultado"]).sort_index()
        pesos = pd.DataFrame([json.loads(x) if isinstance(x, str) and x.startswith("{") else {} for x in d["pesos"]],
                             index=d["fecha_resultado"]).fillna(0.0).sort_index()
        try:
            p = precios_base(list(pesos.columns), args, f"{r.index.min().year - 1}-01-01")
            rets = p.pct_change(fill_method=None).reindex(r.index)
        except Exception as exc:
            print(f"  aviso: sin precios por valor ({exc}); solo la versión «a liquidez»")
            rets = None
        nombre_cartera = nombre_de_archivo(Path(args.diario).parent, Path(args.diario))
    ep = episodios(pesos, rets) if rets is not None else None
    ev = disparos(r, ep)
    ev_real = disparos(r, ep, solo_realizado=True) if ep is not None else pd.DataFrame(columns=ev.columns)
    parada = dias_detenida(r, ev)
    # a liquidez: sin exposición en las sesiones detenidas, con el coste de salir y volver a entrar
    inv = pesos.sum(axis=1).reindex(r.index).fillna(1.0)
    cambios = parada.astype(int).diff().abs().fillna(parada.astype(int))
    r_liq = r.where(~parada, 0.0) - cambios * inv * coste
    out = {"Cartera tal cual": r, "Con cortacircuitos, a liquidez": r_liq}
    if rets is not None:
        w = pesos.reindex(r.index).fillna(0.0)
        tope = None
        w_sn = w.copy()
        for i, f in enumerate(r.index):
            if parada.iloc[i]:
                if tope is None:
                    tope = w.iloc[i - 1] if i > 0 else w.iloc[i]
                w_sn.iloc[i] = np.minimum(w.iloc[i], tope)
            else:
                tope = None
        # Mismas fechas que r: en la calibración, rets conserva los días sin ningún precio que r quita, y la resta
        # alinearía por la unión de fechas (una serie más larga, con huecos; pasó el 27/12/2026).
        out["Con cortacircuitos, sin nuevas entradas"] = r - ((w - w_sn) * rets.reindex(index=r.index, columns=w.columns)
                                                              .fillna(0.0)).sum(axis=1)
    pd.DataFrame(out).to_csv(carpeta / "rentabilidades_con_y_sin.csv")
    ev.to_csv(carpeta / "disparos.csv", index=False)
    tabla = pd.DataFrame([{"Cartera": k, **_metricas(v)} for k, v in out.items()])
    L = ["# Cortacircuitos en sombra\n", f"Cartera: {nombre_cartera}. Reglas: pérdida diaria ≥ {REGLAS['perdida_diaria']:.0%}, "
         f"semana ≥ {REGLAS['semanal']:.0%}, mes ≥ {REGLAS['mensual']:.0%}, desde máximos ≥ {REGLAS['desde_maximo']:.0%} "
         f"(hasta recuperar a menos del {REGLAS['recupera']:.0%}), {REGLAS['racha']} posiciones cerradas en pérdidas seguidas. "
         "Valoración diaria a mercado; cada regla se evalúa al cierre y actúa desde la sesión siguiente.\n",
         f"Disparos: {len(ev)}; sesiones detenidas: {int(parada.sum())} de {len(r)} ({_pct(parada.mean())}).\n"]
    if len(ev):
        vc = ev["regla"].value_counts()
        L.append(_tabla_md(pd.DataFrame([{"Regla": k, "Disparos": int(n)} for k, n in vc.items()])))
        if args.historico:
            anos = (r.index.max() - r.index.min()).days / 365.25
            # peor punto acumulado dentro de cada semana y de cada mes (lo que mira la regla)
            sem = (1 + r).groupby(r.index.to_period("W-FRI")).apply(lambda x: x.cumprod().min() - 1)
            mes = (1 + r).groupby(r.index.to_period("M")).apply(lambda x: x.cumprod().min() - 1)
            objetivo = args.disparos_objetivo
            cal = []
            for regla, serie, por_ano, clave in (("pérdida diaria", r, 252, "perdida_diaria"), ("caída semanal", sem, 52, "semanal"),
                                                 ("caída mensual", mes, 12, "mensual")):
                n = int((ev["regla"] == regla).sum())
                q = min(max(objetivo / por_ano, 1 / len(serie)), 0.5)
                cal.append({"Regla": regla, "Umbral actual": _pct(REGLAS[clave]), "Disparos al año con el actual": f"{n / anos:.1f}",
                            f"Umbral para unos {objetivo:g} al año": _pct(-float(np.quantile(serie, q)))})
            L += [f"\nCon estos umbrales saltarían {len(ev) / max(anos, 1e-9):.1f} veces al año y la cartera pasaría el "
                  f"{_pct(parada.mean())} de las sesiones detenida.\n", "## Calibración de los umbrales\n", _tabla_md(pd.DataFrame(cal)),
                  f"\nRegla del plan: si los umbrales de tradermonty saltan más de 6 veces al año en esta calibración, se fijan los de "
                  f"la última columna (unos {objetivo:g} disparos al año por regla) y se anotan en el plan antes del 1 de enero."]
        else:
            L.append("\n" + _tabla_md(ev.head(20).assign(fecha=ev["fecha"].dt.strftime("%d/%m/%Y"),
                                                         observado=ev["observado"].map(lambda z: _pct(z) if abs(z) < 1 else z))))
    L += ["\n## Con y sin cortacircuitos\n", _tabla_md(tabla),
          "\n«A liquidez» paga el coste de salir y volver a entrar; «sin nuevas entradas» no deja subir ningún peso sobre el que "
          "tenía al saltar la regla, como propone tradermonty."
          + (" Aquí «sin nuevas entradas» no cambia nada: la cartera ya estaba invertida y no añade posiciones mientras está "
             "detenida, así que esa regla no reduce el riesgo; solo lo hace la salida a liquidez."
             if "Con cortacircuitos, sin nuevas entradas" in out and np.allclose(out["Con cortacircuitos, sin nuevas entradas"], r) else "")
          + "\n"]
    if len(ev_real) or len(ev):
        solo_mtm = sorted(set(ev["regla"]) - set(ev_real["regla"]))
        L += ["## Solo pérdidas realizadas (como tradermonty) frente a valoración a mercado\n",
              f"Disparos contando solo posiciones cerradas: {len(ev_real)}; valorando a mercado: {len(ev)}."
              + (f" Reglas que solo salta la valoración a mercado: {', '.join(solo_mtm)}." if solo_mtm else "")
              + " Una cartera puede caer mucho sin cerrar posiciones, y la versión realizada no lo ve"
              + (" (esta cartera no cerró ninguna posición en todo el periodo)" if ep is None or ep.empty else "") + ".\n"]
    _grafico_cortacircuitos(out, parada, carpeta / "cortacircuitos.png")
    L.append("![Valor de la cartera con y sin cortacircuitos](cortacircuitos.png)\n")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[1:3]))
    print(_tabla_md(tabla))
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_cortacircuitos(out: dict, parada: pd.Series, ruta: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 3.8), dpi=110)
    _estilo(ax)
    for (nom, r), c in zip(out.items(), [TINTA2, SERIES[0], SERIES[2]]):
        ax.plot(r.index, 100 * (1 + r).cumprod(), color=c, lw=2, label=nom)
    bloques = parada.astype(int).diff().fillna(parada.astype(int))
    for ini in parada.index[bloques == 1]:
        fin = parada[ini:][~parada[ini:]].index
        ax.axvspan(ini, fin[0] if len(fin) else parada.index[-1], color="#f2a600", alpha=0.12, lw=0)
    ax.set_ylabel("Valor (base 100)", color=TINTA2, fontsize=9)
    ax.set_title("Sombreado: sesiones con la cartera detenida", fontsize=8, color=TINTA2, loc="left")
    ax.legend(frameon=False, fontsize=8, labelcolor=TINTA)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def tamano_de_texto(texto: str | None) -> tuple[float | None, str]:
    """«5% of portfolio» → (0.05, "tamaño"); «2-3%» → 0.025; «risk 1% of capital» → (0.01, "riesgo")."""
    if not texto or re.match(r"\s*(not provided|n/?a\b|none)", texto, re.I):
        return None, "sin dato"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%?\s*(?:-|–|to|a)\s*(\d+(?:[.,]\d+)?)\s*%", texto)
    if m:
        x = (float(m.group(1).replace(",", ".")) + float(m.group(2).replace(",", "."))) / 2
    else:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", texto)
        if not m:
            return None, "sin porcentaje"
        x = float(m.group(1).replace(",", "."))
    antes = texto[:m.start()].lower()
    tipo = "riesgo" if re.search(r"(risk|riesgo)\w*\s*(of|del?)?\s*$", antes) else "tamaño"
    return x / 100, tipo


def _atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def paso_riesgo(args) -> None:
    carpeta = Path(args.carpeta) / "riesgo"
    carpeta.mkdir(parents=True, exist_ok=True)
    filas = []
    for ruta in sorted(Path(args.logs).expanduser().rglob("full_states_log_*.json")):
        try:
            estados = _estados(ruta)
        except (ValueError, UnicodeDecodeError) as exc:
            print(f"  aviso: no se puede leer {ruta}: {exc}")
            continue
        for e in estados:
            tr = e.get("trader_investment_plan") or ""
            m = re.search(r"\*\*Position Sizing\*\*\s*:\s*([^\n]*)", tr, re.I)
            tam, tipo = tamano_de_texto(m.group(1) if m else None)
            entrada, _ = campo_precio(tr, CAMPO_ENTRADA)
            stop, _ = campo_precio(tr, CAMPO_STOP)
            pm = CINCO.get(str(e.get("final_rating") or "").lower()) or _rating(e.get("final_trade_decision"), "Rating", CINCO)
            filas.append({"valor": e.get("company_of_interest"), "fecha": str(e.get("trade_date"))[:10], "pm": pm,
                          "tamano": tam, "tipo_tamano": tipo, "entrada": entrada, "stop": stop})
    df = pd.DataFrame(filas)
    if df.empty:
        sys.exit(f"No hay full_states_log_*.json en {args.logs}")
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.normalize()
    df = df.drop_duplicates(["valor", "fecha"], keep="last").sort_values(["valor", "fecha"]).reset_index(drop=True)
    res = []
    for v, g in df.groupby("valor"):
        try:
            ohlc = cargar_ohlc(v, args, f"{g['fecha'].min().year - 1}-01-01")
        except Exception as exc:
            print(f"  aviso: sin precios de {v} ({exc})")
            ohlc = None
        atr = _atr(ohlc) if ohlc is not None else None
        for _, r in g.iterrows():
            fila = r.to_dict()
            ref = r["entrada"]
            if (ref is None or pd.isna(ref)) and ohlc is not None:
                c = ohlc["Close"][ohlc.index <= r["fecha"]]
                ref = float(c.iloc[-1]) if len(c) else None
            fila["precio_ref"] = ref
            s = SENTIDO.get(r["pm"], 0)
            if ref and r["stop"] and pd.notna(r["stop"]):
                dist = abs(ref - r["stop"]) / ref
                fila["distancia_stop"] = dist
                fila["stop_lado_correcto"] = bool((s > 0 and r["stop"] < ref) or (s < 0 and r["stop"] > ref)) if s else None
                if atr is not None:
                    a = atr[atr.index <= r["fecha"]]
                    if len(a) and a.iloc[-1] > 0:
                        fila["stop_en_atr"] = abs(ref - r["stop"]) / float(a.iloc[-1])
                if r["tamano"] is not None and pd.notna(r["tamano"]):
                    fila["riesgo"] = r["tamano"] if r["tipo_tamano"] == "riesgo" else r["tamano"] * dist
                fila["tamano_fraccion_fija"] = min(args.riesgo_objetivo / dist, args.tope) if dist > 0 else np.nan
            res.append(fila)
    x = pd.DataFrame(res)
    for c in ("riesgo", "distancia_stop", "stop_en_atr", "tamano_fraccion_fija", "stop_lado_correcto"):
        if c not in x:
            x[c] = np.nan
    x.to_csv(carpeta / "riesgo_por_operacion.csv", index=False)
    d = x[x["pm"].isin(["SB", "B", "S", "SS"])]
    filas_v = []
    for v, g in d.groupby("valor"):
        filas_v.append({"Valor": f"{nombre(v)} ({v})", "Decisiones": len(g), "Con tamaño": _pct(g["tamano"].notna().mean()),
                        "Con stop": _pct(g["stop"].notna().mean()),
                        "Distancia al stop (mediana)": _pct(g["distancia_stop"].median()),
                        "Stop en ATR (mediana)": f"{g['stop_en_atr'].median():.1f}" if g["stop_en_atr"].notna().any() else "-",
                        "Riesgo por operación (mediana)": _pct(g["riesgo"].median()),
                        f"Por encima del {args.limite_riesgo:.0%}": _pct((g["riesgo"] > args.limite_riesgo).mean()) if g["riesgo"].notna().any() else "-",
                        f"Tamaño para un {args.riesgo_objetivo:.0%} de riesgo": _pct(g["tamano_fraccion_fija"].median())})
    alertas = {
        "Sin stop": int(d["stop"].isna().sum()),
        "Stop al otro lado del precio": int((d["stop_lado_correcto"] == False).sum()),  # noqa: E712
        "Stop a menos de 1 ATR (dentro del ruido)": int((d["stop_en_atr"] < 1).sum()),
        "Stop a más de 4 ATR": int((d["stop_en_atr"] > 4).sum()),
        f"Riesgo por operación por encima del {args.limite_riesgo:.0%}": int((d["riesgo"] > args.limite_riesgo).sum()),
        "Sin tamaño legible": int(d["tamano"].isna().sum()),
    }
    # Calor: riesgo total si se siguieran todas las compras abiertas (la última decisión de cada valor)
    calor = []
    for f in sorted(x["fecha"].unique()):
        ult = x[x["fecha"] <= f].sort_values("fecha").groupby("valor").tail(1)
        largas = ult[ult["pm"].isin(["SB", "B"])]
        calor.append({"fecha": f, "compras_abiertas": len(largas), "calor": largas["riesgo"].fillna(args.riesgo_objetivo).sum()})
    calor = pd.DataFrame(calor)
    L = ["# Riesgo por operación de las propuestas del Trader\n",
         f"{len(x)} propuestas, {len(d)} de compra o venta. Riesgo = tamaño × distancia al stop (o el riesgo que el Trader "
         f"declare). Límites de primera línea fijados en el plan: objetivo {args.riesgo_objetivo:.0%}, límite "
         f"{args.limite_riesgo:.0%}, stop entre 1 y 4 ATR(14), tamaño máximo {args.tope:.0%}, calor total {args.limite_calor:.0%}.\n",
         _tabla_md(pd.DataFrame(filas_v)) if filas_v else "Sin decisiones de compra o venta.",
         "\n## Alertas\n", _tabla_md(pd.DataFrame([{"Alerta": k, "Casos": n} for k, n in alertas.items()])),
         "\n## Calor de cartera\n",
         f"Si se siguieran todas las compras abiertas, el riesgo total llegaría a un máximo de {_pct(calor['calor'].max())} "
         f"(media {_pct(calor['calor'].mean())}); días por encima del {args.limite_calor:.0%}: "
         f"{int((calor['calor'] > args.limite_calor).sum())} de {len(calor)}. Una compra sin riesgo legible cuenta como el "
         f"{args.riesgo_objetivo:.0%} objetivo."]
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    calor.to_csv(carpeta / "calor_de_cartera.csv", index=False)
    print(_tabla_md(pd.DataFrame([{"Alerta": k, "Casos": n} for k, n in alertas.items()])))
    print(f"Informe en {carpeta / 'informe.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Límites de primera línea en sombra: cortacircuitos y riesgo por operación")
    ap.add_argument("--carpeta", default="limites")
    ap.add_argument("--csv", help="carpeta con TICKER.csv (Date, Open, High, Low, Close) en vez de yfinance")
    sub = ap.add_subparsers(dest="paso", required=True)
    c = sub.add_parser("cortacircuitos")
    g = c.add_mutually_exclusive_group(required=True)
    g.add_argument("--diario", help="diario_*.csv del libro de carteras (libro_carteras.py)")
    g.add_argument("--historico", help="calibración: cartera 1/N del universo desde esta fecha")
    c.add_argument("--valores", help="valores de la calibración (por defecto, los de comun/universo.py)")
    c.add_argument("--moneda-base", default="EUR")
    c.add_argument("--cambio", type=float, default=0.0025, help="margen de cambio por orden")
    c.add_argument("--deslizamiento", type=float, default=0.0005)
    c.add_argument("--perdida-diaria", type=float, help="umbral de pérdida diaria (por defecto 0.02)")
    c.add_argument("--semanal", type=float, help="umbral de caída semanal (por defecto 0.05)")
    c.add_argument("--mensual", type=float, help="umbral de caída mensual (por defecto 0.08)")
    c.add_argument("--desde-maximo", type=float, help="umbral de caída desde máximos (por defecto 0.10)")
    c.add_argument("--disparos-objetivo", type=float, default=2, help="disparos al año por regla en la calibración")
    k = sub.add_parser("riesgo")
    k.add_argument("--logs", default="~/.tradingagents/logs")
    k.add_argument("--riesgo-objetivo", type=float, default=0.01)
    k.add_argument("--limite-riesgo", type=float, default=0.02)
    k.add_argument("--tope", type=float, default=0.20, help="tamaño máximo por valor")
    k.add_argument("--limite-calor", type=float, default=0.06)
    args = ap.parse_args()
    {"cortacircuitos": paso_cortacircuitos, "riesgo": paso_riesgo}[args.paso](args)


if __name__ == "__main__":
    main()
