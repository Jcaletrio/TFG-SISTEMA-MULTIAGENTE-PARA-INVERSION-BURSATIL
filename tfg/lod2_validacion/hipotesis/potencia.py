"""
Potencia y efecto mínimo detectable (MDE) de la familia principal, para fijarlos en el plan antes de sellarlo.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: antes del 27/12/2026 (calibra la nula y el efecto mínimo detectable)
Lee: salidas de la primera línea y del Middle Office en solo lectura, precios
Escribe: potencia/

Usa los mismos contrastes que contrastes_principales.py sobre ventanas reales de 19 sesiones de la historia
de los 10 valores, con etiquetas de Trading-R1 de verdad: así conserva el solapamiento de 15 sesiones de las
etiquetas, la correlación entre valores del mismo día y la variación de un mes a otro.

  H1a / H1b  Un PM sin habilidad (cadena de Markov persistente sobre las cinco clases) frente a SMA 10/20 o a
  (y H1c)    ARIMA(5,1,0) en cinco niveles (y a la regresión logística, H1c, familia secundaria), calculados
             con el congelado de modelos_referencia.py: los mismos ratings que se emitirán en enero. En las
             ventanas anteriores a 2027 la logística está dentro de su muestra de entrenamiento; como las
             diferencias se centran, eso no mueve la nula, que depende de su varianza y su persistencia. Las diferencias diarias se centran en su media histórica y se les
             suma un efecto δ (puntos de recompensa por decisión). Potencia = proporción de ventanas en que
             Diebold-Mariano HAC rechaza. Traducción: un PM que acierta la clase exacta en una fracción π
             adicional de decisiones gana π·(R_acierto − R_azar) de media.
  H2         Agentes 1/N simulados (los valores que ese PM pone en Buy o Strong Buy, a partes iguales, con
             costes) frente a 1/N comprar y mantener, en euros; δ en rentabilidad diaria.
  H3         Investing.com simulado con la réplica del resumen técnico diario (su persistencia real) y un PM
             que copia su clase con probabilidad ρ y si no sigue su cadena. Se da la kappa esperada para cada ρ
             y la potencia de la permutación de valores; con ρ = 0, también el tamaño real del bootstrap por
             bloques de fechas del borrador del plan.
  H4         Un humano sin habilidad con n decisiones al azar en el mes (30, 60, 100) frente al PM simulado.

Con δ = 0 se obtiene además el tamaño real de cada contraste (debería rondar α): con 19 sesiones y
etiquetas solapadas, Diebold-Mariano puede rechazar de más o de menos, y conviene saberlo antes.
α = 0,05 es el umbral de la última hipótesis en Holm; α = 0,01 el de la primera (0,05/5).

Las cifras dependen de supuestos sobre el PM (reparto de clases y persistencia): se dan con ellos y se
pueden cambiar con --reparto y --persistencia. Es una guía para leer los resultados, no un resultado.
Persistencia (I-5 de la revisión por pares): se calibra con el 60, el 80 y el 95 % (--persistencia admite varias,
separadas por comas) y, para cada contraste, se congela la nula de la persistencia que da el valor crítico de |t|
más alto al 5 %: la más exigente. H3 (permutación, sin valor crítico) usa la persistencia central.

Uso:
  python -m tfg.lod2_validacion.hipotesis.potencia [--csv precios] [--desde 2019-01-01] [--paso 5] [--simulaciones 4]
"""

from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import tfg.comun.estadistica as cest
import tfg.comun.etiquetado as et
import tfg.comun.precios as cpre
import tfg.comun.universo as un
import tfg.lod1_front_office.modelos_referencia as mref
import tfg.lod2_validacion.hipotesis.replica_investing as ri
from tfg.comun.presentacion import _estilo, _tabla_md, SERIES, TINTA, TINTA2


CL = et.CLASES                     # SS, S, H, B, SB
M = et._matriz("texto")            # recompensa[predicción, realidad]
SESIONES = 19


# ---------------------------------------------------------------------------
# Datos históricos
# ---------------------------------------------------------------------------

REFS = {"H1a": mref.F_SMA, "H1b": mref.F_ARIMA, "H1c": mref.F_LOGIT}


def cargar(args):
    etiq = {}
    datos, indices = mref.cargar_todo(un.VALORES, args.csv, args.desde_precios)
    ohlc = {v: df[["Open", "High", "Low", "Close"]] for v, df in datos.items()}
    cong = mref.cargar_congelado(args.congelado)
    refs = {h: {} for h in REFS}
    senales = {v: et.senal_diaria(df["Close"]) for v, df in ohlc.items()}
    umb = et.umbrales_universo(senales, args.corte)
    for v, s in senales.items():
        u = umb[v][0]
        lab = pd.Series(et.etiquetar(s.shift(-1).to_numpy(), u), index=s.index)     # entra al cierre siguiente
        etiq[v] = lab.map({c: i for i, c in enumerate(CL)})
        rat = mref.ratings_serie(v, datos[v], indices.get(un.indice_local(v)), cong, list(REFS.values()))
        for h, m in REFS.items():
            refs[h][v] = rat[m]["senal"].map({c: i for i, c in enumerate(CL)}) if m in rat else None
    E = pd.DataFrame(etiq)
    E = E[E.index >= pd.Timestamp(args.desde)]
    E = E[E.notna().sum(axis=1) >= 5]                       # días con al menos 5 valores etiquetados
    return ohlc, E, refs


def ventanas(E: pd.DataFrame, paso: int) -> list[pd.DatetimeIndex]:
    fechas = E.index
    return [fechas[i:i + SESIONES] for i in range(0, len(fechas) - SESIONES + 1, paso)]


def cadena(rng, n_dias: int, n_val: int, reparto: np.ndarray, phi: float) -> np.ndarray:
    """Clases de un evaluador sin habilidad: se mantiene con probabilidad phi; si no, sortea según reparto."""
    x = np.empty((n_dias, n_val), dtype=int)
    x[0] = rng.choice(5, n_val, p=reparto)
    for t in range(1, n_dias):
        cambia = rng.random(n_val) > phi
        x[t] = np.where(cambia, rng.choice(5, n_val, p=reparto), x[t - 1])
    return x


def recompensa(pred: np.ndarray, real: np.ndarray) -> np.ndarray:
    out = np.full(real.shape, np.nan)
    ok = np.isfinite(real)
    out[ok] = M[pred[ok].astype(int), real[ok].astype(int)]
    return out


# ---------------------------------------------------------------------------
# Potencia
# ---------------------------------------------------------------------------

def curva(series: list[np.ndarray], h: int, rejilla: np.ndarray, alfas=(0.05, 0.01)) -> dict:
    """Potencia del Diebold-Mariano HAC para cada efecto sumado a las series diarias ya centradas: con el
    p nominal (t de Student) y con el valor crítico calibrado, el cuantil de |t| sin efecto (δ = 0) en
    las mismas ventanas, que fija el tamaño real en α."""
    t0 = np.array([cest.dm_hac(s, h)[0] for s in series])
    t0 = np.abs(t0[np.isfinite(t0)])
    criticos = {a: float(np.quantile(t0, 1 - a)) for a in alfas}
    out = {a: [] for a in alfas}
    cal = {a: [] for a in alfas}
    for d in rejilla:
        res = [cest.dm_hac(s + d, h) for s in series]
        ts = np.array([r[0] for r in res])
        ps = np.array([r[1] for r in res])
        ok = np.isfinite(ps)
        for a in alfas:
            out[a].append(float(np.mean(ps[ok] < a)) if ok.any() else np.nan)
            cal[a].append(float(np.mean(np.abs(ts[ok]) > criticos[a])) if ok.any() else np.nan)
    return {**{a: np.array(v) for a, v in out.items()}, "calibrada": {a: np.array(v) for a, v in cal.items()},
            "criticos": criticos, "nula": t0.tolist()}


def mde(rejilla: np.ndarray, pot: np.ndarray, objetivo: float = 0.80) -> float:
    """Menor efecto con potencia ≥ objetivo (interpolación lineal)."""
    for i in range(1, len(rejilla)):
        if pot[i] >= objetivo > pot[i - 1]:
            return float(rejilla[i - 1] + (objetivo - pot[i - 1]) * (rejilla[i] - rejilla[i - 1]) / (pot[i] - pot[i - 1]))
    return float(rejilla[0]) if pot[0] >= objetivo else np.nan


def h1(E, ref_clases: dict, ven, args, rng) -> dict:
    """ref_clases: {valor: serie de índices de clase del modelo de referencia en cinco niveles}."""
    vals = list(E.columns)
    series, ref_medias, pm_medias = [], [], []
    for w in ven:
        real = E.loc[w, vals].to_numpy(float)
        ref = np.column_stack([ref_clases[v].reindex(w).to_numpy(float) if ref_clases.get(v) is not None
                               else np.full(len(w), np.nan) for v in vals])
        ok = np.isfinite(ref) & np.isfinite(real)
        if ok.sum(axis=1).min() == 0 or ok.sum() < len(w) * 3:
            continue
        r_ref = np.where(ok, recompensa(np.nan_to_num(ref).astype(int), np.where(ok, real, np.nan)), np.nan)
        for _ in range(args.simulaciones):
            pm = cadena(rng, len(w), len(vals), args.reparto, args.persistencia)
            r_pm = np.where(ok, recompensa(pm, np.where(ok, real, np.nan)), np.nan)
            series.append(np.nanmean(r_pm - r_ref, axis=1))
            pm_medias.append(np.nanmean(r_pm))
            ref_medias.append(np.nanmean(r_ref))
    if not series:
        return {}
    centro = np.mean([s.mean() for s in series])
    series = [s - centro for s in series]
    rejilla = np.round(np.arange(0, 2.01, 0.025), 3)
    pot = curva(series, et.SESIONES_MAX, rejilla)
    # Traducción a fracción de aciertos exactos: R_acierto (diagonal según el reparto real de etiquetas)
    reales = E.to_numpy(float).ravel()
    reales = reales[np.isfinite(reales)].astype(int)
    r_acierto = M[reales, reales].mean()
    r_azar = float(np.mean(pm_medias))
    return {"rejilla": rejilla, "pot": pot, "n": len(series), "sd_diaria": float(np.mean([s.std(ddof=1) for s in series])),
            "unidad": "puntos de recompensa por decisión", "por_pi": r_acierto - r_azar,
            "nota": f"{len(series)} ventanas × simulaciones; PM sin habilidad: recompensa media {r_azar:+.2f}; "
                    f"referencia {np.mean(ref_medias):+.2f}"}


def h2(E, args, rng, ven) -> dict:
    hasta = (E.index[-1] + pd.Timedelta(days=30)).strftime("%Y-%m-%d")
    precios = cpre.cargar_precios(list(E.columns), args.desde_precios, hasta,
                                SimpleNamespace(carpeta=args.carpeta, csv=args.csv, moneda_base="EUR"))
    R = precios.pct_change(fill_method=None)
    coste = args.coste_pct
    series = []
    for w in ven:
        pos = R.index.searchsorted(w[0])
        dias = R.index[pos:pos + len(w) + 1]
        if len(dias) < len(w) + 1:
            continue
        r = R.loc[dias[1:], E.columns].to_numpy(float)              # rentabilidad de t+1
        listos = np.isfinite(precios.loc[dias[0], E.columns].to_numpy(float))
        if listos.sum() < 3:
            continue
        r = np.where(np.isfinite(r), r, 0.0)
        # 1/N comprar y mantener desde el cierre del primer día
        valor = np.cumprod(1 + r[:, listos], axis=0).mean(axis=1)
        r_bh = np.diff(np.r_[1.0, valor])
        for _ in range(args.simulaciones):
            pm = cadena(rng, len(w), len(E.columns), args.reparto, args.persistencia)
            largo = (pm >= CL.index("B")) & listos
            w_prev = np.zeros(len(E.columns))
            r_ag = np.empty(len(w))
            for t in range(len(w)):
                n = largo[t].sum()
                w_t = largo[t] / n if n else np.zeros(len(E.columns))
                giro = np.abs(w_t - w_prev).sum()
                ordenes = int((np.abs(w_t - w_prev) > 1e-9).sum())
                r_ag[t] = w_t @ r[t] - giro * coste - ordenes * args.coste_orden / args.capital
                w_prev = w_t * (1 + r[t]) / max(1 + w_t @ r[t], 1e-9) if n else w_t
            series.append(r_ag - r_bh)
    if not series:
        return {}
    centro = np.mean([s.mean() for s in series])
    series = [s - centro for s in series]
    rejilla = np.round(np.arange(0, 0.0201, 0.0005), 5)
    return {"rejilla": rejilla, "pot": curva(series, 1, rejilla), "n": len(series),
            "sd_diaria": float(np.mean([s.std(ddof=1) for s in series])), "unidad": "rentabilidad diaria",
            "nota": f"{len(series)} ventanas × simulaciones; costes {coste:.2%} del giro + {args.coste_orden:.0f} € por orden"}


def h3(ohlc, E, ven, args, rng) -> dict:
    inv = {}
    for v, df in ohlc.items():
        rep = ri.replica_diaria(df)["resumen"].map(ri.CLASE)
        inv[v] = rep.map({c: i for i, c in enumerate(CL)})
    I = pd.DataFrame(inv).reindex(E.index)
    vals = list(I.columns)
    ven = ven[::max(1, args.paso_h3 // args.paso)]
    rhos = np.round(np.arange(0, 0.61, 0.05), 2)
    pot, kap, tam_boot = {0.05: [], 0.01: []}, [], np.nan
    persist = float(np.nanmean((I.shift(1) == I).where(I.notna() & I.shift(1).notna())))
    pb = []
    for rho in rhos:
        ps, ks = [], []
        for w in ven:
            iw = I.loc[w, vals].to_numpy(float)
            pm = cadena(rng, len(w), len(vals), args.reparto, args.persistencia)
            copia = rng.random(pm.shape) < rho
            pm = np.where(copia & np.isfinite(iw), np.nan_to_num(iw).astype(int), pm)
            filas = [(w[t], CL[pm[t, j]], CL[int(iw[t, j])]) for t in range(len(w)) for j in range(len(vals))
                     if np.isfinite(iw[t, j])]
            if len(filas) < 30:
                continue
            pares = pd.DataFrame(filas, columns=["fecha", "a", "b"])
            pares["valor"] = [vals[j] for t in range(len(w)) for j in range(len(vals)) if np.isfinite(iw[t, j])]
            r = cest.contraste_kappa_permutacion(pares, rng, args.bootstrap)
            ps.append(r["p"])
            ks.append(r["efecto"])
            if rho == 0:
                pb.append(cest.contraste_kappa(pares, rng, args.bootstrap)["p"])
        ps = np.array(ps)
        if rho == 0 and pb:
            tam_boot = float(np.mean(np.array(pb) < 0.05))
        for a in pot:
            pot[a].append(float(np.mean(ps < a)) if len(ps) else np.nan)
        kap.append(float(np.nanmean(ks)) if ks else np.nan)
    return {"rejilla": rhos, "pot": {a: np.array(x) for a, x in pot.items()}, "kappa": np.array(kap), "n": len(ven),
            "unidad": "probabilidad de que el PM copie a Investing (ρ)",
            "tam_bootstrap": tam_boot,
            "nota": f"{len(ven)} ventanas; persistencia diaria de la réplica de Investing {persist:.0%}; {args.bootstrap} "
                    f"permutaciones. El bootstrap por bloques de fechas del borrador rechaza sin efecto el "
                    f"{tam_boot:.0%} de las veces al 5 %: no es válido con ratings persistentes y se sustituye por la "
                    "permutación de valores"}


def h4(E, ven, args, rng, n_hum: int) -> dict:
    vals = list(E.columns)
    series = []
    for w in ven:
        real = E.loc[w, vals].to_numpy(float)
        celdas = np.argwhere(np.isfinite(real))
        if len(celdas) < n_hum:
            continue
        for _ in range(args.simulaciones):
            pm = cadena(rng, len(w), len(vals), args.reparto, args.persistencia)
            hum = cadena(rng, len(w), len(vals), args.reparto, args.persistencia)
            elegidas = celdas[rng.choice(len(celdas), n_hum, replace=False)]
            d = pd.Series([M[hum[t, j], int(real[t, j])] - M[pm[t, j], int(real[t, j])] for t, j in elegidas],
                          index=[t for t, _ in elegidas])
            series.append(d.groupby(level=0).mean().sort_index().to_numpy())
    if not series:
        return {}
    centro = np.mean([s.mean() for s in series])
    series = [s - centro for s in series]
    rejilla = np.round(np.arange(0, 3.01, 0.05), 3)
    return {"rejilla": rejilla, "pot": curva(series, et.SESIONES_MAX, rejilla), "n": len(series),
            "sd_diaria": float(np.mean([s.std(ddof=1) for s in series])), "unidad": "puntos de recompensa por decisión",
            "nota": f"{n_hum} decisiones humanas al azar en cada ventana"}


# ---------------------------------------------------------------------------

def _grafico(res: dict, ruta: Path) -> None:
    claves = [k for k in res if res[k]]
    fig, ejes = plt.subplots(2, 3, figsize=(11, 6.4), dpi=110)
    for ax, k in zip(ejes.ravel(), claves):
        r = res[k]
        _estilo(ax)
        x = r["rejilla"] * (100 if k == "H2" else 1)
        base = r["pot"].get("calibrada", r["pot"])
        ax.plot(x, base[0.05], color=SERIES[0], lw=2, label="α = 0,05 (última de Holm)")
        ax.plot(x, base[0.01], color=SERIES[1], lw=2, label="α = 0,01 (primera de Holm)")
        ax.axhline(0.8, color="#9e9e9e", lw=1, ls="--")
        ax.set_ylim(0, 1.02)
        ax.set_title(k, loc="left", fontsize=10, color=TINTA)
        ax.set_xlabel({"H2": "efecto (% diario)", "H3": "ρ (copia de Investing)"}.get(k, "efecto (recompensa por decisión)"),
                      fontsize=8, color=TINTA2)
        ax.set_ylabel("potencia", fontsize=8, color=TINTA2)
    for ax in ejes.ravel()[len(claves):]:
        ax.axis("off")
    h, lab = ejes.ravel()[0].get_legend_handles_labels()
    fig.legend(h, lab, frameon=False, fontsize=8, ncol=2, loc="lower center", labelcolor=TINTA, bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(ruta, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description="Potencia y efecto mínimo detectable de la familia principal")
    ap.add_argument("--csv", help="carpeta con VALOR.csv (Date,Open,High,Low,Close) en vez de yfinance")
    ap.add_argument("--carpeta", default="potencia")
    ap.add_argument("--desde-precios", default="2018-01-01")
    ap.add_argument("--desde", default="2021-01-01", help="primera ventana")
    ap.add_argument("--corte", default=un.INICIO, help="los umbrales de las etiquetas usan la historia anterior")
    ap.add_argument("--paso", type=int, default=5, help="sesiones entre inicios de ventana")
    ap.add_argument("--paso-h3", type=int, default=10)
    ap.add_argument("--simulaciones", type=int, default=4, help="PM simulados por ventana")
    ap.add_argument("--bootstrap", type=int, default=299, help="permutaciones (y réplicas del bootstrap) de H3 por ventana")
    ap.add_argument("--reparto", default="0.05,0.15,0.35,0.30,0.15", help="reparto de clases del PM (SS,S,H,B,SB)")
    ap.add_argument("--persistencia", default="0.6,0.8,0.95",
                    help="probabilidades de que el PM repita su clase al día siguiente, separadas por comas; para cada "
                         "contraste se fija la que da el valor crítico más alto (I-5)")
    ap.add_argument("--coste-pct", type=float, default=0.0030, help="coste proporcional del giro (cambio + deslizamiento)")
    ap.add_argument("--coste-orden", type=float, default=1.0)
    ap.add_argument("--capital", type=float, default=10000.0)
    ap.add_argument("--semilla", type=int, default=20261221)
    ap.add_argument("--congelado", default="modelos_referencia/congelado",
                    help="congelado de modelos_referencia.py calibrar (las referencias de H1)")
    args = ap.parse_args()
    args.reparto = np.array([float(x) for x in args.reparto.split(",")])
    args.reparto = args.reparto / args.reparto.sum()
    persistencias = [float(x) for x in str(args.persistencia).split(",") if x.strip()]
    dir_ = Path(args.carpeta)
    dir_.mkdir(parents=True, exist_ok=True)
    print("Cargando historia y etiquetas...")
    ohlc, E, refs = cargar(args)
    ven = ventanas(E, args.paso)
    print(f"{len(ven)} ventanas de {SESIONES} sesiones desde {E.index[0].date()}")
    corridas = {}
    for pers in persistencias:
        # La misma semilla en cada persistencia: solo cambia el supuesto sobre el PM.
        args.persistencia = pers
        rng = np.random.default_rng(args.semilla)
        print(f"== PM que repite su clase con probabilidad {pers:.0%}")
        r_p = {}
        for h, m in REFS.items():
            print(f"{h} ({m})...")
            r_p[h] = h1(E, refs[h], ven, args, rng)
        print("H2...")
        r_p["H2"] = h2(E, args, rng, ven)
        print("H3...")
        r_p["H3"] = h3(ohlc, E, ven, args, rng)
        for n in (30, 60, 100):
            print(f"H4 con {n} decisiones...")
            r_p[f"H4 ({n})"] = h4(E, ven, args, rng, n)
        corridas[pers] = r_p
    # I-5: para cada contraste, la persistencia con el valor crítico de |t| más alto al 5 % (la más exigente);
    # H3 se contrasta con la permutación de valores, sin valor crítico: la persistencia central.
    central = persistencias[len(persistencias) // 2]
    res, elegida = {}, {}
    for k in corridas[persistencias[0]]:
        cand = [q for q in persistencias if corridas[q][k] and "criticos" in corridas[q][k]["pot"]]
        q_k = max(cand, key=lambda q: corridas[q][k]["pot"]["criticos"][0.05]) if cand else central
        res[k], elegida[k] = corridas[q_k][k], q_k

    def criticos_por_persistencia(k: str) -> str:
        return "; ".join(f"{q:.0%}: {corridas[q][k]['pot']['criticos'][0.05]:.2f}" for q in persistencias
                         if corridas[q][k] and "criticos" in corridas[q][k]["pot"]) or "permutación"

    import hashlib
    import json
    nula = {k: {"h": 1 if k == "H2" else et.SESIONES_MAX, "abs_t": r["pot"]["nula"], "criticos": r["pot"]["criticos"],
                "persistencia": elegida[k]}
            for k, r in res.items() if r and k != "H3"}
    nula["_parametros"] = {"desde": str(E.index[0].date()), "hasta": str(E.index[-1].date()), "paso": args.paso,
                           "simulaciones": args.simulaciones, "reparto": [round(x, 4) for x in args.reparto],
                           "persistencias": persistencias, "criterio": "valor crítico de |t| más alto al 5 % (I-5)",
                           "persistencia_por_contraste": elegida, "semilla": args.semilla, "sesiones": SESIONES}
    ruta_nula = dir_ / "nula_calibrada.json"
    ruta_nula.write_text(json.dumps(nula, ensure_ascii=False), encoding="utf-8")
    huella = hashlib.sha256(ruta_nula.read_bytes()).hexdigest()
    filas = []
    for k, r in res.items():
        if not r:
            filas.append({"Hipótesis": k, "Unidad": "-", "Persistencia del PM": "-",
                          "Valor crítico |t| al 5 % por persistencia": "-", "Tamaño real al 5 % con el p nominal": "-",
                          "Valor crítico calibrado |t| (5 % / 1 %)": "-", "MDE (α 0,05)": "sin datos",
                          "MDE (α 0,01)": "-", "Lectura": "-"})
            continue
        calibrada = "calibrada" in r["pot"]
        base = r["pot"]["calibrada"] if calibrada else r["pot"]
        m5, m1 = mde(r["rejilla"], base[0.05]), mde(r["rejilla"], base[0.01])
        if k == "H3":
            def kp(rho):
                return float(np.interp(rho, r["rejilla"], r["kappa"])) if np.isfinite(rho) else np.nan
            lect = (f"kappa esperada en el MDE: {kp(m5):.2f} (α 0,05) y {kp(m1):.2f} (α 0,01)"
                    if np.isfinite(m5) else "no se alcanza el 80 % en la rejilla")
            f5, f1 = (f"ρ = {m5:.2f}" if np.isfinite(m5) else "> 0,60"), (f"ρ = {m1:.2f}" if np.isfinite(m1) else "> 0,60")
        elif k == "H2":
            lect = (f"≈ {m5 * SESIONES:.1%} en el mes; σ diaria de la diferencia {r['sd_diaria']:.2%}" if np.isfinite(m5) else "-")
            f5, f1 = (f"{m5:.2%} diario" if np.isfinite(m5) else "> 2 %"), (f"{m1:.2%} diario" if np.isfinite(m1) else "> 2 %")
        else:
            pi = r.get("por_pi")
            lect = (f"σ diaria {r['sd_diaria']:.2f}; " + (f"equivale a acertar la clase exacta en un {m5 / pi:.0%} más de decisiones"
                                                         if pi and np.isfinite(m5) else "")).strip("; ")
            tope = r["rejilla"][-1]
            f5, f1 = (f"{m5:.2f}" if np.isfinite(m5) else f"> {tope:g}"), (f"{m1:.2f}" if np.isfinite(m1) else f"> {tope:g}")
        filas.append({"Hipótesis": k, "Unidad": r["unidad"], "Persistencia del PM": f"{elegida[k]:.0%}",
                      "Valor crítico |t| al 5 % por persistencia": criticos_por_persistencia(k),
                      "Tamaño real al 5 % con el p nominal": (f"{r['pot'][0.05][0]:.1%}" if calibrada else
                                                              f"permutación {r['pot'][0.05][0]:.1%}; bootstrap de fechas "
                                                              f"{r.get('tam_bootstrap', np.nan):.1%}"),
                      "Valor crítico calibrado |t| (5 % / 1 %)": (f"{r['pot']['criticos'][0.05]:.2f} / {r['pot']['criticos'][0.01]:.2f}"
                                                                  if calibrada else "permutación"),
                      "MDE (α 0,05)": f5, "MDE (α 0,01)": f1, "Lectura": lect})
    tabla = pd.DataFrame(filas)
    tabla.to_csv(dir_ / "mde.csv", index=False)
    _grafico(res, dir_ / "curvas_potencia.png")
    L = ["# Potencia y efecto mínimo detectable de la familia principal\n",
         f"Ventanas reales de {SESIONES} sesiones desde {E.index[0].date()} (cada {args.paso} sesiones), "
         f"{args.simulaciones} PM simulados por ventana. PM sin habilidad: reparto SS–SB "
         + ", ".join(f"{x:.0%}" for x in args.reparto) + f", repite su clase con probabilidad del " + ", ".join(f"{q:.0%}" for q in persistencias)
         + " (I-5: cada contraste usa la persistencia con el valor crítico más alto al 5 %, la más exigente; H3, la "
         f"central, {central:.0%}). "
         "MDE: menor efecto con un 80 % de potencia, con el contraste calibrado (H1, H2, H4: valor crítico de |t| "
         "tomado de las mismas ventanas sin efecto; H3: permutación de valores). Tamaño real con el p nominal: rechazos "
         "sin efecto con la t de Student (debería rondar el 5 %).\n",
         _tabla_md(tabla), "\n![Curvas de potencia](curvas_potencia.png)\n", "## Notas\n"]
    L += [f"- {k}: {r['nota']}" for k, r in res.items() if r]
    L += [f"\nNula calibrada para contrastes_principales.py: {ruta_nula.name} (SHA-256 {huella}). Se congela con el plan.",
          "\nUn tamaño real muy por encima del 5 % indica que el contraste rechaza de más con 19 sesiones; muy por "
          "debajo, que es conservador. Los MDE son la guía para leer «no concluyente»: un efecto menor que el MDE "
          "difícilmente se detecta en un mes."]
    (dir_ / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(tabla.to_string(index=False))
    print(f"\nInforme en {dir_ / 'informe.md'}")


if __name__ == "__main__":
    main()
