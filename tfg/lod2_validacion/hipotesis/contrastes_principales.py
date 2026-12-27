"""
Familia principal del plan pre-registrado (apartado 6): H1a, H1b, H2, H3 y H4, corregidas juntas con Holm
al 5 %. Antes no había un script que hiciera H2 y H3 tal como las define el plan; este reúne las cinco
con las reglas fijadas, y potencia.py usa estas mismas funciones para calcular el efecto mínimo detectable.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: 24/02/2027, con los datos congelados
Lee: salidas de la primera línea y del Middle Office en solo lectura, precios
Escribe: contrastes_principales/

  H1a  PM frente a SMA 10/20 en cinco       diferencia de recompensa Trading-R1   Diebold-Mariano HAC (h = 15), bilateral
       niveles (modelos_referencia.py)
  H1b  PM frente a ARIMA(5,1,0) en cinco     diferencia de recompensa Trading-R1   Diebold-Mariano HAC (h = 15), bilateral
       niveles (modelos_referencia.py)
  H2   Agentes 1/N frente a 1/N comprar y    diferencia de rentabilidad diaria,    Diebold-Mariano HAC (h = 1), bilateral
       mantener, netas, en euros              media
  H3   PM frente al resumen técnico diario   kappa ponderada cuadrática            permutación de valores (mismo día),
       de Investing.com                                                             unilateral. Sustituye al bootstrap por
                                                                                    bloques de fechas del borrador: con
                                                                                    ratings persistentes rechazaba de más
                                                                                    (tamaño real de un 33 %, potencia.py)
  H4   diario humano frente al PM            diferencia de recompensa Trading-R1   Diebold-Mariano HAC (h = 15), bilateral

Familia secundaria (Holm aparte): H1c, PM frente a la regresión logística de modelos_referencia.py, y H6, la
cartera híbrida frente a Agentes (1/N) en volatilidad y ES 97,5 % (bootstrap estacionario, unilateral; la p de H6
es la mayor de las dos, porque «reduce el riesgo» exige reducir las dos), calculadas aquí; H5, H9 y H10 salen de sus
scripts y se pasan con --p-secundarias para corregirlas juntas.

Complementos pre-registrados que no entran en Holm (complementos.csv):
  H1   Pesaran-Timmermann (1992) del acierto de dirección de cada fuente de H1 (PM, SMA, ARIMA, logística) y McNemar
       (1947) de los aciertos de dirección emparejados del PM frente a cada referencia.
  H2   diferencia de Sharpe de Ledoit y Wolf (2008), caída máxima y ES 97,5 % histórico de Agentes (1/N) y de 1/N
       comprar y mantener.
Las referencias de H1 dan los cinco niveles del PM con los mismos datos, frecuencia y etiqueta; hasta el
21/12/2026 daban solo dentro (B) o fuera (S), lo que las penalizaba de serie (apartado 11 del plan).

Unidad de inferencia: la media diaria, entre valores, de las diferencias emparejadas por valor y fecha.
p de H1, H2 y H4: el estadístico de Diebold-Mariano se compara con su distribución sin efecto en ventanas
históricas de 19 sesiones (potencia.py, nula_calibrada.json, congelada con el plan), porque con la t de
Student rechaza de más; se informa también el p nominal.
IC 95 % de H1, H2 y H4: media ± valor crítico calibrado al 5 % × error típico HAC de Diebold-Mariano
(estadistica.ic_calibrado), coherente con el p calibrado: excluye el cero si y solo si se rechaza al 5 % sin Holm. El
del bootstrap estacionario se informa como robustez (revisión por pares, 27/12/2026).
Sensibilidad sin decisiones fallidas (m-6, fuera de Holm, sensibilidad_sin_fallidas.csv): H1a, H1b y H4 sin los
pares (valor, día) en que el PM o la otra fuente no dio un rating legible y valió −1,5 (etiquetado.SIN_DECISION).
Menos de 15 sesiones con resultado → descriptiva (fuera de Holm). H4 con menos de 30 decisiones
humanas → descriptiva. Si no se rechaza, «no concluyente», nunca «no hay efecto».

Entradas (todas las producen otros scripts):
  --senales     referencias_finsaber/vivo/senales_puntuadas.csv (referencias_finsaber.py vivo, con --humano para H4)
  --carteras    libro_carteras/resultados (diario_agentes_1_n.csv) y los precios (--csv o yfinance) para H2
  --investing   CSV fecha,valor,horizonte,senal con las capturas diarias de Investing.com (solo horizonte diario)

Uso:
  python -m tfg.lod2_validacion.hipotesis.contrastes_principales --senales referencias_finsaber/vivo/senales_puntuadas.csv \\
      --carteras libro_carteras/resultados --investing investing.csv [--csv precios]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

import tfg.comun.etiquetado as et
from tfg.comun.escala import _leer_csv, a_clase, F_AGENTES, F_HUMANO, SENTIDO
import tfg.comun.estadistica as es
import tfg.comun.rendimiento as rd
import tfg.comun.universo as un
from tfg.comun.estadistica import contraste_dm, contraste_kappa_permutacion, holm
from tfg.comun.presentacion import _tabla_md
from tfg.lod1_front_office.modelos_referencia import F_ARIMA, F_LOGIT, F_SMA


H_RECOMPENSA = et.SESIONES_MAX          # 15: solapamiento de las etiquetas
MIN_SESIONES = 15
MIN_HUMANAS = 30
ALFA = 0.05
SMA, ARIMA, LOGIT = F_SMA, F_ARIMA, F_LOGIT


def diferencias_recompensa(senales: pd.DataFrame, a: str, b: str,
                           sin_fallidas: bool = False) -> tuple[pd.Series, int]:
    """Media diaria entre valores de recompensa(a) − recompensa(b), emparejadas por valor y fecha. Con
    sin_fallidas, sin los pares en que a o b no dio un rating legible (valió −1,5; sensibilidad m-6)."""
    piv = senales.pivot_table(index=["valor", "fecha"], columns="fuente", values="recompensa")
    if a not in piv or b not in piv:
        return pd.Series(dtype=float), 0
    y = piv.dropna(subset=[a, b])
    if sin_fallidas:
        leg = (senales.assign(legible=senales["clase"].isin(et.CLASES))
               .pivot_table(index=["valor", "fecha"], columns="fuente", values="legible", aggfunc="max"))
        ok = leg.reindex(y.index)[[a, b]].fillna(False).astype(bool).all(axis=1)
        y = y[ok]
    y = y.reset_index()
    return (y[a] - y[b]).groupby(y["fecha"]).mean().sort_index(), len(y)


def critico(nula: dict | None, clave: str, alfa: float = ALFA) -> float:
    """Valor crítico de |t| al nivel alfa de la nula calibrada (potencia.py); NaN si no está."""
    if not nula or clave not in nula or "criticos" not in nula[clave]:
        return np.nan
    c = nula[clave]["criticos"]
    v = c.get(str(alfa), c.get(alfa))
    return float(v) if v is not None else np.nan


def calibrar(r: dict, d, h: int, nula: dict | None, clave: str, nominal_si_falta: bool = False) -> dict:
    """Pasa el resultado de contraste_dm al p calibrado y al IC calibrado; guarda el p nominal y el IC del bootstrap
    como robustez. Sin nula calibrada, quedan los nominales; con nula pero sin esa clave, p NaN (como hasta ahora),
    salvo con nominal_si_falta (H1c)."""
    r["p_nominal"], r["ic_bootstrap"] = r["p"], r["ic"]
    if nula and clave in nula:
        r["p"] = p_calibrado(r["est"], nula, clave)
        r["ic"] = es.ic_calibrado(d, h, critico(nula, clave))
    elif nula and not nominal_si_falta:
        r["p"] = np.nan
    return r


def p_calibrado(est: float, nula: dict | None, clave: str) -> float:
    """p bilateral con la distribución de |t| sin efecto que guardó potencia.py en ventanas históricas:
    con 19 sesiones y etiquetas solapadas, la t de Student rechaza de más."""
    if nula is None or clave not in nula or not np.isfinite(est):
        return np.nan
    t0 = np.asarray(nula[clave]["abs_t"])
    return float((np.sum(t0 >= abs(est)) + 1) / (len(t0) + 1))


def _clave_h4(nula: dict | None, n: int) -> str:
    if not nula:
        return "H4 (30)"
    claves = [k for k in nula if k.startswith("H4 (")]
    return min(claves, key=lambda k: abs(int(k[4:-1]) - n)) if claves else "H4 (30)"


def decision(p_holm: float, descriptiva: str | None) -> str:
    if descriptiva:
        return f"Descriptiva ({descriptiva})"
    if not np.isfinite(p_holm):
        return "-"
    return "Se rechaza la nula" if p_holm < ALFA else "No concluyente"


def complementos_h1(sen: pd.DataFrame) -> list[dict]:
    """Pesaran-Timmermann de cada fuente de H1 y McNemar del PM frente a cada referencia (aciertos de dirección)."""
    out = []
    acierto = sen.pivot_table(index=["valor", "fecha"], columns="fuente", values="acierto")
    for f in (F_AGENTES, SMA, ARIMA, LOGIT):
        x = sen[sen["fuente"] == f]
        if x.empty:
            continue
        pt = es.pesaran_timmermann(x["clase"].map(SENTIDO).astype(float), x["etiqueta"].map(SENTIDO).astype(float))
        out.append({"hipotesis": "H1", "contraste": "Pesaran-Timmermann", "fuente": f, "n": pt["n"], "acierto": pt["acierto"],
                    "acierto_azar": pt["acierto_azar"], "estadistico": pt["est"], "p": pt["p"]})
        if f != F_AGENTES and F_AGENTES in acierto and f in acierto:
            a = acierto.dropna(subset=[F_AGENTES, f])
            mc = es.mcnemar(a[F_AGENTES], a[f])
            out.append({"hipotesis": "H1", "contraste": "McNemar", "fuente": f"PM frente a {f}", "n": mc["n"],
                        "solo_pm": mc["solo_a"], "solo_referencia": mc["solo_b"], "estadistico": mc["chi2"], "p": mc["p"]})
    return out


def _tabla_complementos(c: pd.DataFrame) -> pd.DataFrame:
    def v(fila, k, fmt):
        x = fila.get(k, np.nan)
        return "-" if x is None or (isinstance(x, float) and not np.isfinite(x)) else fmt(x)
    filas = []
    for _, f in c.iterrows():
        if f["contraste"] == "Pesaran-Timmermann":
            det = f"acierto {v(f, 'acierto', lambda x: f'{x:.1%}')} frente a {v(f, 'acierto_azar', lambda x: f'{x:.1%}')} por azar (n = {v(f, 'n', int)})"
        elif f["contraste"] == "McNemar":
            det = f"solo el PM acierta {v(f, 'solo_pm', int)}, solo la referencia {v(f, 'solo_referencia', int)}"
        elif f["contraste"] == "Ledoit-Wolf":
            det = (f"Δ Sharpe {v(f, 'diferencia_sharpe', lambda x: f'{x:+.3f}')} [{v(f, 'ic_lo', lambda x: f'{x:+.3f}')}, "
                   f"{v(f, 'ic_hi', lambda x: f'{x:+.3f}')}], {v(f, 'sesiones', int)} sesiones")
        else:
            det = (f"Sharpe {v(f, 'sharpe', lambda x: f'{x:.3f}')}, caída máxima {v(f, 'caida_maxima', lambda x: f'{x:.2%}')}, "
                   f"ES 97,5 % {v(f, 'es_975', lambda x: f'{x:.2%}')}")
        filas.append({"": f["hipotesis"], "Contraste": f["contraste"], "Fuente": f["fuente"], "Resultado": det,
                      "p": v(f, "p", lambda x: f"{x:.4f}")})
    return pd.DataFrame(filas)


def contraste_h6(r_h: pd.Series, r_a: pd.Series, rng, n: int) -> dict:
    """H6, la híbrida no reduce el riesgo: diferencias Híbrida − Agentes (1/N) de volatilidad y de ES 97,5 % histórico
    de la rentabilidad diaria real, con el bootstrap estacionario de los días emparejados. p unilateral de cada una
    (H1: la híbrida tiene menos), P(Δ* − Δ̂ ≤ Δ̂); la p de H6 es la mayor de las dos (intersección-unión)."""
    from tfg.lod2_middle_office.motor_riesgo import es_historico
    a = pd.concat([r_h.rename("h"), r_a.rename("a")], axis=1).dropna()
    T = len(a)
    if T < 10:
        return {"sesiones": T, "dif_vol": np.nan, "dif_es": np.nan, "p_vol": np.nan, "p_es": np.nan, "p": np.nan,
                "ic_vol": (np.nan, np.nan)}
    X = a.to_numpy()

    def medidas(M):
        return (M[:, 0].std(ddof=1) - M[:, 1].std(ddof=1), es_historico(M[:, 0], 0.975) - es_historico(M[:, 1], 0.975))
    dv, de = medidas(X)
    b = es.longitud_bloque(X[:, 0] - X[:, 1])
    boot = np.array([medidas(X[i]) for i in es.indices_estacionarios(T, b, n, rng)])
    p_vol = float((np.sum(boot[:, 0] - dv <= dv) + 1) / (len(boot) + 1))
    p_es = float((np.sum(boot[:, 1] - de <= de) + 1) / (len(boot) + 1))
    return {"sesiones": T, "dif_vol": float(dv * np.sqrt(252)), "dif_es": float(de), "p_vol": p_vol, "p_es": p_es,
            "p": max(p_vol, p_es), "ic_vol": tuple(np.percentile(boot[:, 0], [2.5, 97.5]) * np.sqrt(252))}


# ---------------------------------------------------------------------------

def sensibilidad_sin_fallidas(sen: pd.DataFrame, nula: dict | None, rng) -> pd.DataFrame:
    """m-6: H1a, H1b y H4 sin las decisiones fallidas (−1,5) de una u otra fuente, con el p y el IC calibrados."""
    filas = []
    for hid, a, b, nombre in (("H1a", F_AGENTES, SMA, "PM − SMA 10/20"), ("H1b", F_AGENTES, ARIMA, "PM − ARIMA(5,1,0)"),
                              ("H4", F_HUMANO, F_AGENTES, "Humano − PM")):
        d_todo, n_todo = diferencias_recompensa(sen, a, b)
        d, n = diferencias_recompensa(sen, a, b, sin_fallidas=True)
        clave = _clave_h4(nula, n) if hid == "H4" else hid
        r = calibrar(contraste_dm(d, H_RECOMPENSA, rng), d, H_RECOMPENSA, nula, clave)
        filas.append({"": hid, "Comparación": nombre, "n": n, "Pares quitados": n_todo - n, "Sesiones": r["sesiones"],
                      "Efecto": f"{r['efecto']:+.4f}" if np.isfinite(r["efecto"]) else "-",
                      "IC 95 %": f"[{r['ic'][0]:+.4f}, {r['ic'][1]:+.4f}]" if np.isfinite(r["ic"][0]) else "-",
                      "p": f"{r['p']:.4f}" if np.isfinite(r["p"]) else "-"})
    return pd.DataFrame(filas)


def principal(args) -> None:
    import json
    rng = np.random.default_rng(args.semilla)
    nula = None
    if args.nula and Path(args.nula).exists():
        nula = json.loads(Path(args.nula).read_text(encoding="utf-8"))
    else:
        print("  aviso: sin nula calibrada (potencia.py): H1, H2 y H4 usan el p nominal, que rechaza de más")
    filas, nula_h3, complementos = [], None, []
    rf, origen_rf = rd.resolver_rf(args, args.inicio, args.fin)
    sen = pd.read_csv(args.senales, parse_dates=["fecha"]) if args.senales else None
    if sen is not None:
        sen = sen[sen["recompensa"].notna()]
        for hid, ref, nombre in (("H1a", SMA, "PM − SMA 10/20 en cinco niveles (recompensa)"),
                                 ("H1b", ARIMA, "PM − ARIMA(5,1,0) en cinco niveles (recompensa)")):
            if ref not in set(sen["fuente"]):
                print(f"  aviso: {ref} no está en las señales: ejecuta referencias_finsaber.py vivo con --referencias")
            d, n = diferencias_recompensa(sen, F_AGENTES, ref)
            r = calibrar(contraste_dm(d, H_RECOMPENSA, rng), d, H_RECOMPENSA, nula, hid)
            filas.append({"id": hid, "Hipótesis": nombre, "n": n, **r,
                          "desc": None if r["sesiones"] >= MIN_SESIONES else f"{r['sesiones']} sesiones con resultado"})
        complementos += complementos_h1(sen)
        d, n = diferencias_recompensa(sen, F_HUMANO, F_AGENTES)
        r = calibrar(contraste_dm(d, H_RECOMPENSA, rng), d, H_RECOMPENSA, nula, _clave_h4(nula, n))
        desc = None
        if n < MIN_HUMANAS:
            desc = f"{n} decisiones humanas, menos de {MIN_HUMANAS}"
        elif r["sesiones"] < MIN_SESIONES:
            desc = f"{r['sesiones']} sesiones con resultado"
        filas.append({"id": "H4", "Hipótesis": "Humano − PM (recompensa)", "n": n, **r, "desc": desc})
    if args.carteras:
        from tfg.comun.libro import AGENTES, REFERENCIA, leer_libro, retorno_realizado
        from tfg.lod2_middle_office.motor_riesgo import es_historico
        libro = leer_libro(Path(args.carteras))
        if AGENTES in libro and REFERENCIA in libro:
            # las dos carteras del libro del Back Office, con la misma construcción y los mismos costes
            ref = retorno_realizado(libro[REFERENCIA])
            r_ag = retorno_realizado(libro[AGENTES])
            r_ag = r_ag[(r_ag.index >= pd.Timestamp(args.inicio)) & (r_ag.index <= pd.Timestamp(args.fin))]   # el periodo
            d = (r_ag - ref.reindex(r_ag.index)).dropna()
            r = calibrar(contraste_dm(d, 1, rng), d, 1, nula, "H2")
            filas.append({"id": "H2", "Hipótesis": "Agentes 1/N − 1/N comprar y mantener (rentabilidad diaria, EUR)",
                          "n": len(d), **r, "desc": None if r["sesiones"] >= MIN_SESIONES else f"{r['sesiones']} sesiones"})
            ref_p = ref.reindex(r_ag.index).dropna()
            lw = es.sharpe_ledoit_wolf(r_ag, ref_p, rf, rng, args.bootstrap)
            for nombre, serie in ((AGENTES, r_ag), (REFERENCIA, ref_p)):
                complementos.append({"hipotesis": "H2", "contraste": "Sharpe, caída máxima y ES 97,5 %", "fuente": nombre,
                                     "sharpe": rd.sharpe(serie, rf), "caida_maxima": rd.caidas(serie)["caida_maxima"],
                                     "es_975": es_historico(serie.to_numpy(), 0.975) if len(serie) else np.nan})
            complementos.append({"hipotesis": "H2", "contraste": "Ledoit-Wolf", "fuente": f"{AGENTES} − {REFERENCIA}",
                                 "diferencia_sharpe": lw["diferencia"], "ic_lo": lw["ic"][0], "ic_hi": lw["ic"][1], "p": lw["p"],
                                 "sesiones": lw["sesiones"]})
    if args.investing and sen is not None:
        inv = _leer_csv(args.investing)
        if "horizonte" in inv:
            inv = inv[inv["horizonte"].astype(str).str.lower().str.startswith(("d", "1d", "diar"))]
        inv = inv.assign(b=inv["senal"].map(a_clase))[["valor", "fecha", "b"]].dropna()
        pm = sen[(sen["fuente"] == F_AGENTES) & sen["clase"].isin(et.CLASES)][["valor", "fecha", "clase"]].rename(columns={"clase": "a"})
        pares = pm.merge(inv, on=["valor", "fecha"]).drop_duplicates(["valor", "fecha"], keep="last")
        r = contraste_kappa_permutacion(pares, rng, args.bootstrap)
        r.pop("kappa_nula_media", None)
        r["p_nominal"] = r["p"]
        nula_h3 = r.pop("nula_95")
        filas.append({"id": "H3", "Hipótesis": "Acuerdo PM – Investing.com (kappa ponderada)", "n": r.pop("n"), **r,
                      "desc": None if r["sesiones"] >= MIN_SESIONES else f"{r['sesiones']} sesiones con captura"})
    if not filas:
        raise SystemExit("No hay datos: indica --senales, --carteras o --investing.")
    orden = {"H1a": 0, "H1b": 1, "H2": 2, "H3": 3, "H4": 4}
    filas.sort(key=lambda f: orden[f["id"]])
    ps = [f["p"] if not f["desc"] else np.nan for f in filas]
    for f, ph in zip(filas, holm(ps)):
        f["p_holm"] = ph
    tabla = pd.DataFrame([{"": f["id"], "Comparación": f["Hipótesis"], "n": f["n"], "Sesiones": f["sesiones"],
                           "Efecto": f"{f['efecto']:+.4f}" if np.isfinite(f["efecto"]) else "-",
                           "IC 95 %": f"[{f['ic'][0]:+.4f}, {f['ic'][1]:+.4f}]" if np.isfinite(f["ic"][0]) else "-",
                           "IC bootstrap (robustez)": (f"[{f['ic_bootstrap'][0]:+.4f}, {f['ic_bootstrap'][1]:+.4f}]"
                                                       if "ic_bootstrap" in f and np.isfinite(f["ic_bootstrap"][0]) else "-"),
                           "p nominal": f"{f['p_nominal']:.4f}" if np.isfinite(f.get("p_nominal", np.nan)) else "-",
                           "p": f"{f['p']:.4f}" if np.isfinite(f["p"]) else "-",
                           "p Holm": f"{f['p_holm']:.4f}" if np.isfinite(f["p_holm"]) else "-",
                           "Decisión": decision(f["p_holm"], f["desc"])} for f in filas])
    dir_ = Path(args.carpeta)
    dir_.mkdir(parents=True, exist_ok=True)
    tabla.to_csv(dir_ / "familia_principal.csv", index=False)
    L = ["# Familia principal del plan pre-registrado\n",
         f"Holm al {ALFA:.0%} sobre las hipótesis contrastables; las descriptivas quedan fuera de la corrección.\n",
         _tabla_md(tabla),
         "\nEfecto: H1a, H1b y H4 en puntos de recompensa de Trading-R1 por decisión (media diaria entre valores); "
         "H2 en rentabilidad diaria; H3 es la kappa. IC 95 % de H1, H2 y H4: efecto ± valor crítico calibrado × error "
         "típico HAC, coherente con el p calibrado (sin nula calibrada, el del bootstrap); el del bootstrap estacionario "
         "va como robustez. H3 no lleva IC: "
         "su p sale de la permutación de valores. " + (
             f"Sin acuerdo propio de cada valor, la kappa de los emparejamientos cruzados queda entre "
             f"{nula_h3[0]:+.3f} y {nula_h3[1]:+.3f} (95 %). " if nula_h3 else "") + "Un resultado no significativo es no concluyente, no prueba de que no haya efecto."]
    if complementos:
        comp = pd.DataFrame(complementos)
        comp.to_csv(dir_ / "complementos.csv", index=False)
        L += ["\n## Complementos pre-registrados (fuera de Holm)\n", _tabla_md(_tabla_complementos(comp)),
              f"\nPesaran-Timmermann: acierto de dirección sin Hold frente al del azar con las mismas proporciones (p "
              f"unilateral). McNemar: aciertos de dirección emparejados del PM y de la referencia (p bilateral exacta). "
              f"Ledoit-Wolf: diferencia de Sharpe anualizada con bootstrap studentizado (al menos 20 sesiones). Tipo libre "
              f"de riesgo: {origen_rf}."]
    if sen is not None:
        sens = sensibilidad_sin_fallidas(sen, nula, rng)
        sens.to_csv(dir_ / "sensibilidad_sin_fallidas.csv", index=False)
        L += ["\n## Sensibilidad sin decisiones fallidas (m-6, fuera de Holm)\n", _tabla_md(sens),
              "\nLas mismas comparaciones sin los pares (valor, día) en que una de las dos fuentes no dio un rating "
              "legible (−1,5). El contraste principal es el de arriba, que las cuenta."]
    (dir_ / "familia_principal.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(tabla.to_string(index=False))
    print(f"\nInforme en {dir_ / 'familia_principal.md'}")
    secundaria(args, sen, nula, rng, dir_, rf)


def secundaria(args, sen, nula, rng, dir_: Path, rf: float) -> None:
    """Familia secundaria: H1c y H6 aquí; H5, H9 y H10 llegan con su p desde sus scripts."""
    filas = []
    h6 = None
    if args.carteras and Path(args.carteras, "catalogo.csv").exists():
        from tfg.comun.libro import AGENTES, HIBRIDA, leer_libro, retorno_realizado
        libro = leer_libro(Path(args.carteras))
        if AGENTES in libro and HIBRIDA in libro:
            def corta(x):
                return x[(x.index >= pd.Timestamp(args.inicio)) & (x.index <= pd.Timestamp(args.fin))]
            h6 = contraste_h6(corta(retorno_realizado(libro[HIBRIDA])), corta(retorno_realizado(libro[AGENTES])), rng,
                              args.bootstrap)
            filas.append({"id": "H6", "Comparación": "Híbrida − Agentes (1/N): volatilidad anual y ES 97,5 % (unilateral)",
                          "n": h6["sesiones"], "Sesiones": h6["sesiones"], "Efecto": h6["dif_vol"], "ic": h6["ic_vol"],
                          "p nominal": h6["p"], "p": h6["p"],
                          "desc": None if h6["sesiones"] >= MIN_SESIONES else f"{h6['sesiones']} sesiones"})
    if sen is not None and LOGIT in set(sen["fuente"]):
        d, n = diferencias_recompensa(sen, F_AGENTES, LOGIT)
        r = calibrar(contraste_dm(d, H_RECOMPENSA, rng), d, H_RECOMPENSA, nula, "H1c", nominal_si_falta=True)
        filas.append({"id": "H1c", "Comparación": "PM − regresión logística (recompensa)", "n": n,
                      "Sesiones": r["sesiones"], "Efecto": r["efecto"], "ic": r["ic"], "p nominal": r["p_nominal"],
                      "p": r["p"], "desc": None if r["sesiones"] >= MIN_SESIONES else f"{r['sesiones']} sesiones con resultado"})
    for trozo in filter(None, (args.p_secundarias or "").split(",")):
        k, _, v = trozo.partition("=")
        if k.strip() == "H6" and h6 is not None:
            print("  aviso: H6 se calcula aquí con el libro; se ignora la p de --p-secundarias")
            continue
        filas.append({"id": k.strip(), "Comparación": "de su script", "n": np.nan, "Sesiones": np.nan, "Efecto": np.nan,
                      "ic": (np.nan, np.nan), "p nominal": np.nan, "p": float(v), "desc": None})
    if not filas:
        return
    orden = {"H1c": 0, "H5": 1, "H6": 2, "H9": 3, "H10": 4}
    filas.sort(key=lambda f: orden.get(f["id"], 9))
    ps = [f["p"] if not f["desc"] else np.nan for f in filas]
    for f, ph in zip(filas, holm(ps)):
        f["p_holm"] = ph
    tabla = pd.DataFrame([{"": f["id"], "Comparación": f["Comparación"],
                           "n": "-" if not np.isfinite(f["n"]) else int(f["n"]),
                           "Efecto": f"{f['Efecto']:+.4f}" if np.isfinite(f["Efecto"]) else "-",
                           "IC 95 %": f"[{f['ic'][0]:+.4f}, {f['ic'][1]:+.4f}]" if np.isfinite(f["ic"][0]) else "-",
                           "p": f"{f['p']:.4f}" if np.isfinite(f["p"]) else "-",
                           "p Holm": f"{f['p_holm']:.4f}" if np.isfinite(f["p_holm"]) else "-",
                           "Decisión": decision(f["p_holm"], f["desc"])} for f in filas])
    tabla.to_csv(dir_ / "familia_secundaria.csv", index=False)
    faltan = [h for h in ("H5", "H6", "H9", "H10") if h not in set(tabla[""])]
    L = ["# Familia secundaria del plan pre-registrado\n",
         f"Holm al {ALFA:.0%} entre las hipótesis secundarias disponibles." +
         (f" Faltan {', '.join(faltan)}: pásalas con --p-secundarias para cerrar la familia." if faltan else "") + "\n",
         _tabla_md(tabla)]
    if h6 is not None and np.isfinite(h6["dif_vol"]):
        L.append(f"\nH6: volatilidad anual {h6['dif_vol']:+.2%} (p {h6['p_vol']:.4f}) y ES 97,5 % diario {h6['dif_es']:+.2%} "
                 f"(p {h6['p_es']:.4f}) de la híbrida frente a Agentes (1/N); la p de H6 es la mayor (reducir el riesgo exige "
                 "reducir las dos). Bootstrap estacionario de los días emparejados.")
    (dir_ / "familia_secundaria.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n" + tabla.to_string(index=False))


def main() -> None:
    ap = argparse.ArgumentParser(description="Familia principal del plan (H1a, H1b, H2, H3, H4) con Holm")
    ap.add_argument("--senales", help="senales_puntuadas.csv de referencias_finsaber.py vivo")
    ap.add_argument("--carteras", help="carpeta con los diario_*.csv de libro_carteras.py")
    ap.add_argument("--investing", help="CSV fecha,valor,horizonte,senal")
    ap.add_argument("--csv", help="carpeta de precios en vez de yfinance (H2)")
    ap.add_argument("--carpeta", default="contrastes_principales")
    ap.add_argument("--coste-orden", type=float, default=1.0)
    ap.add_argument("--cambio", type=float, default=0.0025)
    ap.add_argument("--deslizamiento", type=float, default=0.0005)
    ap.add_argument("--capital", type=float, default=10000.0)
    ap.add_argument("--bootstrap", type=int, default=4999)
    ap.add_argument("--nula", default="potencia/nula_calibrada.json", help="distribución sin efecto de potencia.py (congelada)")
    ap.add_argument("--inicio", default=un.INICIO, help="primer día de rentabilidad de H2 y H6")
    ap.add_argument("--fin", default=un.FIN, help="último día de rentabilidad de H2 y H6")
    ap.add_argument("--semilla", type=int, default=20270101)
    ap.add_argument("--p-secundarias", help="p de la familia secundaria de otros scripts: «H5=0.21,H9=…,H10=…» (H6 sale del libro)")
    ap.add_argument("--rf", type=float, help="tipo libre de riesgo anual (por defecto, el €STR medio de --estr)")
    ap.add_argument("--estr", help="estr.csv (fecha,tipo en %) con el €STR del BCE")
    principal(ap.parse_args())


if __name__ == "__main__":
    main()
