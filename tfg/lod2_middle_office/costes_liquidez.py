"""
Costes de negociación según la liquidez de cada valor (análisis de sensibilidad de H2).

Oficina: Middle Office (riesgo) · Línea: segunda línea (LoD2)
Propietario: Middle Office (tfg-mo)
Cuándo corre: horquilla y estimar: antes del 1/01/2027 (el 28/12/2026; se congela); sensibilidad: febrero de 2027
Lee: horquillas cotizadas, precios OHLCV, libro_carteras/resultados
Escribe: costes_liquidez/ (costes_liquidez.csv con SHA-256, informes)

El plan usa el mismo coste para todo el universo: 1 € por orden, 0,25 % de cambio fuera del euro y
0,05 % de deslizamiento. Quantum eMotion o Metaplanet no se negocian como NVIDIA: este script estima,
antes del periodo y solo con datos hasta el 31/12/2026, un coste por valor y repite H2 con él.

1) estimar — con las 250 sesiones hasta --hasta, para cada valor:
     volumen negociado medio en euros (mediana de 60 sesiones) e iliquidez de Amihud (|r| por millón
     de euros negociados);
     diferencial efectivo con tres estimadores de precios diarios, porque Yahoo no da horquillas
     históricas:
       Roll (1984): 2·√(−cov(Δp_t, Δp_t−1)); no existe si la covarianza es positiva;
       Corwin y Schultz (2012), con máximos y mínimos de dos días y el ajuste por saltos de cierre;
       Abdi y Ranaldo (2017), con cierre, máximo y mínimo: s² = 4·E[(c_t − η_t)(c_t − η_t+1)];
     estos estimadores fallan cuando la volatilidad diaria supera con creces al diferencial, que es lo normal
     en NVIDIA o AMD: con una horquilla real del 0,04 % y un 2 % de volatilidad, Corwin-Schultz da cerca del
     0,8 % y Abdi-Ranaldo oscila entre 0 y 0,6 % (validacion_lod2.py, A31). Por eso el diferencial que se usa es la
     horquilla cotizada (mediana de las capturas de «horquilla», que solo guarda los valores con su bolsa en
     sesión; el 28/12/2026, porque la VM se montó el 27/12); sin capturas, la mediana de Corwin-Schultz y Abdi-Ranaldo, marcada como sesgada;
     impacto de mercado con la ley de la raíz cuadrada: σ·√(orden / volumen medio), orden = capital/N.
   Coste de ida por valor = mitad del diferencial + impacto, en lugar del 0,05 % de deslizamiento (el
   0,25 % de cambio y el euro por orden se mantienen). Tramos: líquido (< 0,10 %), medio (0,10–0,30 %),
   ilíquido (> 0,30 %). La tabla se congela con su huella SHA-256 antes del 1 de enero.
   Trade Republic ejecuta en LS Exchange, en euros, con horquillas que no se publican: por eso se dan
   dos escenarios, el diferencial de la bolsa principal (×1) y el doble (×2).

2) sensibilidad — después del periodo, con los diario_*.csv de libro_carteras.py: recalcula el coste de
   cada reajuste con lo negociado en cada valor y repite la diferencia diaria de H2 (Agentes 1/N frente
   a 1/N comprar y mantener, que paga su compra inicial con los mismos costes) con el coste uniforme del
   plan y con los costes según liquidez (×1 y ×2). Es sensibilidad: el contraste principal no cambia.

Uso:
  python -m tfg.lod2_middle_office.costes_liquidez horquilla            (varias veces, con la bolsa abierta: NY y Tokio)
  python -m tfg.lod2_middle_office.costes_liquidez estimar [--csv precios] [--hasta 2026-12-31]
  python -m tfg.lod2_middle_office.costes_liquidez sensibilidad --carteras libro_carteras/resultados [--csv precios]
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

import tfg.comun.precios as cpre
import tfg.comun.universo as un
import tfg.comun.estadistica as cest
from tfg.comun.presentacion import _tabla_md


TRAMOS = ((0.0010, "líquido"), (0.0030, "medio"), (np.inf, "ilíquido"))


# ---------------------------------------------------------------------------
# Estimadores (los prueba validacion_lod2.py)
# ---------------------------------------------------------------------------

def roll(close: pd.Series) -> float:
    dp = np.log(close).diff().dropna().to_numpy()
    if len(dp) < 20:
        return np.nan
    c = np.cov(dp[1:], dp[:-1], ddof=1)[0, 1]
    return float(2 * np.sqrt(-c)) if c < 0 else np.nan


def corwin_schultz(high: pd.Series, low: pd.Series, close: pd.Series) -> float:
    """Media de los diferenciales de dos días (negativos a cero), con el ajuste por saltos de cierre."""
    h, l, c = high.to_numpy(float), low.to_numpy(float), close.to_numpy(float)
    h2, l2 = h[1:].copy(), l[1:].copy()
    sube = l2 > c[:-1]                      # el día siguiente abre por encima del cierre: baja su rango
    h2[sube] -= l2[sube] - c[:-1][sube]
    l2[sube] = c[:-1][sube]
    baja = h2 < c[:-1]
    l2[baja] += c[:-1][baja] - h2[baja]
    h2[baja] = c[:-1][baja]
    beta = np.log(h[:-1] / l[:-1]) ** 2 + np.log(h2 / l2) ** 2
    gamma = np.log(np.maximum(h[:-1], h2) / np.minimum(l[:-1], l2)) ** 2
    k = 3 - 2 * np.sqrt(2)
    alfa = (np.sqrt(2 * beta) - np.sqrt(beta)) / k - np.sqrt(gamma / k)
    s = 2 * (np.exp(alfa) - 1) / (1 + np.exp(alfa))
    s = np.where(np.isfinite(s), np.maximum(s, 0), np.nan)
    return float(np.nanmean(s)) if np.isfinite(s).sum() >= 20 else np.nan


def abdi_ranaldo(high: pd.Series, low: pd.Series, close: pd.Series) -> float:
    c = np.log(close.to_numpy(float))
    eta = (np.log(high.to_numpy(float)) + np.log(low.to_numpy(float))) / 2
    s2 = 4 * (c[:-1] - eta[:-1]) * (c[:-1] - eta[1:])
    s2 = s2[np.isfinite(s2)]
    if len(s2) < 20:
        return np.nan
    return float(np.sqrt(max(s2.mean(), 0.0)))


def amihud(r: pd.Series, volumen_eur: pd.Series) -> float:
    x = (r.abs() / volumen_eur).replace([np.inf, -np.inf], np.nan).dropna()
    return float(x.mean() * 1e6) if len(x) >= 20 else np.nan


def impacto(sigma: float, orden_eur: float, adv_eur: float, y: float = 1.0) -> float:
    """Ley de la raíz cuadrada: Y·σ·√(Q/ADV)."""
    if not (np.isfinite(sigma) and np.isfinite(adv_eur)) or adv_eur <= 0:
        return np.nan
    return float(y * sigma * np.sqrt(orden_eur / adv_eur))


def tramo(coste: float) -> str:
    return next(n for lim, n in TRAMOS if coste < lim) if np.isfinite(coste) else "sin datos"


# ---------------------------------------------------------------------------

# Sesión regular de cada bolsa, en hora local (Tokio para a comer de 11:30 a 12:30); los cierres, en universo.py
SESIONES = {"America/New_York": (("09:30", "16:00"),), "Asia/Tokyo": (("09:00", "11:30"), ("12:30", "15:30"))}


def en_sesion(valor: str, ahora) -> bool:
    """¿Está la bolsa del valor en su sesión regular en `ahora` (con zona)? Lunes a viernes; sin festivos."""
    zona = un._mercado(valor)[1]
    local = pd.Timestamp(ahora).tz_convert(zona)
    hhmm = local.strftime("%H:%M")
    return local.weekday() < 5 and any(a <= hhmm < b for a, b in SESIONES.get(zona, ()))


def horquilla(args) -> None:
    """Horquilla cotizada de cada valor ahora (Yahoo: bid y ask), solo de los valores con su bolsa en sesión:
    fuera de horario Yahoo da cero o una cotización vieja y más ancha, que sesgaría la mediana (27/12/2026)."""
    import yfinance as yf
    from datetime import datetime, timezone
    dir_ = Path(args.carpeta)
    dir_.mkdir(parents=True, exist_ok=True)
    ya = datetime.now(timezone.utc)
    ahora = ya.strftime("%Y-%m-%dT%H:%M:%SZ")
    filas = []
    for v in un.VALORES:
        if not en_sesion(v, ya):
            print(f"  {v}: su bolsa no está en sesión; no se captura")
            continue
        try:
            info = yf.Ticker(v).info
            bid, ask = info.get("bid"), info.get("ask")
        except Exception as exc:
            print(f"  aviso: {v}: {exc}")
            continue
        if bid and ask and ask > bid > 0:
            filas.append({"hora_utc": ahora, "valor": v, "bid": bid, "ask": ask, "horquilla": (ask - bid) / ((ask + bid) / 2)})
    if not filas:
        print("Ninguna horquilla válida (¿bolsa cerrada?). No se guarda nada.")
        return
    ruta = dir_ / "horquillas.csv"
    pd.DataFrame(filas).to_csv(ruta, mode="a", header=not ruta.exists(), index=False)
    print(f"{len(filas)} horquillas guardadas en {ruta}")


def _ohlcv(valor: str, args) -> pd.DataFrame:
    return cpre.cargar_ohlcv(valor, args, "2025-01-01")


def estimar(args) -> None:
    hasta = pd.Timestamp(args.hasta)
    fx = {}
    filas = []
    ruta_h = Path(args.carpeta) / "horquillas.csv"
    cotizadas = {}
    if ruta_h.exists():
        hq = pd.read_csv(ruta_h, parse_dates=["hora_utc"])
        hq = hq[hq["hora_utc"].dt.tz_localize(None) <= hasta + pd.Timedelta(days=1)]
        cotizadas = hq.groupby("valor")["horquilla"].agg(["median", "size"]).to_dict("index")
    for v in un.VALORES:
        try:
            df = _ohlcv(v, args)
        except Exception as exc:
            print(f"  aviso: sin datos de {v} ({exc})")
            continue
        df = df[df.index <= hasta].tail(args.sesiones)
        m = un.moneda_de(v)
        if m != "EUR" and m not in fx:
            serie = cpre._serie(f"EUR{m}=X", "2025-01-01", (hasta + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                              Path(args.carpeta), Path(args.csv) if args.csv else None)
            fx[m] = serie
        eur = 1.0 if m == "EUR" else (1 / fx[m].reindex(df.index).ffill()).to_numpy()
        vol_eur = df["Close"] * df["Volume"] * eur
        r = df["Close"].pct_change()
        adv = float(vol_eur.tail(60).median()) if vol_eur.notna().any() else np.nan
        sig = float(r.tail(60).std(ddof=1))
        e_roll, e_cs, e_ar = roll(df["Close"]), corwin_schultz(df["High"], df["Low"], df["Close"]), abdi_ranaldo(
            df["High"], df["Low"], df["Close"])
        if v in cotizadas:
            dif, origen = float(cotizadas[v]["median"]), f"cotizada ({int(cotizadas[v]['size'])} capturas)"
        else:
            dif = float(np.nanmedian([e_cs, e_ar])) if np.isfinite([e_cs, e_ar]).any() else np.nan
            origen = "precios diarios (sesgada al alza)" if np.isfinite(dif) else "sin datos"
        orden = args.capital / len(un.VALORES)
        imp = impacto(sig, orden, adv)
        ida = dif / 2 + (imp if np.isfinite(imp) else 0.0) if np.isfinite(dif) else np.nan
        filas.append({"valor": v, "moneda": m, "sesiones": len(df), "volumen_medio_eur": adv, "amihud_por_millon": amihud(r, vol_eur),
                      "roll": e_roll, "corwin_schultz": e_cs, "abdi_ranaldo": e_ar, "diferencial": dif, "origen": origen,
                      "volatilidad_diaria": sig, "impacto": imp, "coste_ida": ida, "tramo": tramo(ida)})
    t = pd.DataFrame(filas)
    dir_ = Path(args.carpeta)
    dir_.mkdir(parents=True, exist_ok=True)
    ruta = dir_ / "costes_liquidez.csv"
    t.to_csv(ruta, index=False)
    h = hashlib.sha256(ruta.read_bytes()).hexdigest()
    (dir_ / "costes_liquidez.sha256").write_text(f"{h}  {ruta.name}\n", encoding="utf-8")
    vista = t.assign(**{c: t[c].map(lambda x: f"{x:.2%}" if np.isfinite(x) else "-")
                        for c in ("roll", "corwin_schultz", "abdi_ranaldo", "diferencial", "impacto", "coste_ida")},
                     volumen_medio_eur=t["volumen_medio_eur"].map(lambda x: f"{x / 1e6:,.1f} M€" if np.isfinite(x) else "-"),
                     amihud_por_millon=t["amihud_por_millon"].map(lambda x: f"{x:.4f}" if np.isfinite(x) else "-"))
    L = [f"# Costes según liquidez (datos hasta {hasta.date()})\n",
         f"Orden tipo: {args.capital / len(un.VALORES):,.0f} € (capital/{len(un.VALORES)}). Coste de ida = mitad del diferencial "
         "(cotizada si hay capturas; si no, mediana de Corwin-Schultz y Abdi-Ranaldo, sesgada al alza) + impacto (raíz "
         "cuadrada). Sustituye al 0,05 % de deslizamiento; "
         "el cambio (0,25 %) y el euro por orden se mantienen.\n",
         _tabla_md(vista.drop(columns=["volatilidad_diaria"])),
         f"\nCongelado: {ruta.name} (SHA-256 {h}). Las horquillas de LS Exchange no se publican: la sensibilidad usa ×1 y ×2."]
    (dir_ / "estimacion.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(vista[["valor", "volumen_medio_eur", "diferencial", "origen", "impacto", "coste_ida", "tramo"]].to_string(index=False))
    print(f"\nGuardado en {ruta} (SHA-256 {h[:16]}…)")


def _coste_reajustes(df: pd.DataFrame, precios: pd.DataFrame, costes_ida: dict, mult: float, args) -> pd.Series:
    """Coste de cada día según lo negociado en cada valor: pesos después del reajuste frente a los
    pesos de la víspera movidos por los precios."""
    out, previos = [], {}
    for t, fila in df.iterrows():
        w = json.loads(fila["pesos"])
        coste = 0.0
        if fila["ordenes"] > 0:
            for v in set(w) | set(previos):
                dw = abs(w.get(v, 0.0) - previos.get(v, 0.0))
                if dw > 1e-4:
                    cambio = 0.0 if un.moneda_de(v) == "EUR" else args.cambio
                    coste += dw * (cambio + mult * costes_ida.get(v, args.deslizamiento))
            coste += fila["ordenes"] * args.coste_orden / args.capital
        out.append(coste)
        t1 = fila["fecha_resultado"]
        g = {v: (precios.at[t1, v] / precios.at[t, v]) if v in precios and t in precios.index and t1 in precios.index
             and np.isfinite(precios.at[t1, v] / precios.at[t, v]) else 1.0 for v in w}
        total = (1 - sum(w.values())) + sum(p * g[v] for v, p in w.items())
        previos = {v: p * g[v] / total for v, p in w.items()}
    return pd.Series(out, index=df.index)


def sensibilidad(args) -> None:
    from tfg.comun.libro import AGENTES, HIBRIDA, REFERENCIA, leer_libro
    dir_ = Path(args.carpeta)
    ruta = dir_ / "costes_liquidez.csv"
    if not ruta.exists():
        raise SystemExit("Primero: costes_liquidez.py estimar (antes del 1 de enero).")
    guardada = (dir_ / "costes_liquidez.sha256").read_text().split()[0]
    if hashlib.sha256(ruta.read_bytes()).hexdigest() != guardada:
        print("  ATENCIÓN: la tabla de costes no coincide con la congelada")
    tabla = pd.read_csv(ruta)
    costes_ida = {r.valor: r.coste_ida for r in tabla.itertuples() if np.isfinite(r.coste_ida)}
    libro = leer_libro(Path(args.carteras))
    if REFERENCIA not in libro:
        raise SystemExit(f"El libro de {args.carteras} no tiene {REFERENCIA}; ejecuta antes libro_carteras.py.")
    bh = libro[REFERENCIA].dropna(subset=["retorno_hipotetico"])
    vals = list(json.loads(bh["pesos"].iloc[0]))
    tickers = sorted({v for n in (AGENTES, HIBRIDA) if n in libro for p in libro[n]["pesos"] for v in json.loads(p)} | set(vals))
    hasta = (pd.Timestamp.today() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    precios = cpre.cargar_precios(tickers, args.desde_precios, hasta,
                                  SimpleNamespace(carpeta=str(dir_ / "cache"), csv=args.csv, moneda_base="EUR"))
    ini, fin = pd.Timestamp(args.inicio), pd.Timestamp(args.fin)
    filas = []
    rng = np.random.default_rng(1)
    for escenario, mult in (("Uniforme del plan (0,05 % de deslizamiento)", None), ("Según liquidez ×1", 1.0), ("Según liquidez ×2", 2.0)):
        # 1/N comprar y mantener del libro: su único coste es la entrada del primer día
        if mult is None:
            entrada = float(bh["coste"].iloc[0])
        else:
            entrada = (args.coste_orden * len(vals) / args.capital
                       + np.mean([args.cambio + mult * costes_ida.get(v, args.deslizamiento) for v in vals]))
        c_bh = pd.Series(0.0, index=bh.index)
        c_bh.iloc[0] = entrada
        ref = ((1 - c_bh) * (1 + bh["retorno_hipotetico"]) - 1).set_axis(bh["fecha_resultado"])
        for nombre in (AGENTES, HIBRIDA):
            df = libro.get(nombre)
            if df is None:
                continue
            df = df.dropna(subset=["retorno_hipotetico"])
            coste = df["coste"] if mult is None else _coste_reajustes(df, precios, costes_ida, mult, args)
            neto = ((1 - coste) * (1 + df["retorno_hipotetico"]) - 1).set_axis(df["fecha_resultado"]).dropna()
            neto = neto[(neto.index >= ini) & (neto.index <= fin)]
            d = (neto - ref.reindex(neto.index)).dropna()
            r = cest.contraste_dm(d, 1, rng)
            filas.append({"Escenario": escenario, "Cartera": nombre, "Coste total del mes": f"{coste[df['fecha_resultado'].between(ini, fin).to_numpy()].sum():.2%}",
                          "Entrada de 1/N comprar y mantener": f"{entrada:.2%}",
                          "Diferencia diaria media frente a 1/N": f"{r['efecto']:+.3%}", "Sesiones": r["sesiones"],
                          "p nominal (sensibilidad)": f"{r['p']:.3f}" if np.isfinite(r["p"]) else "-"})
    t = pd.DataFrame(filas)
    L = ["# Sensibilidad de H2 a los costes según liquidez\n",
         f"Rentabilidad de {ini.date()} a {fin.date()}. Se parte del P&L hipotético del libro (sin costes) y se le aplica "
         "el coste de cada escenario como en libro_carteras.py, (1 − coste)·(1 + r) − 1; la referencia es 1/N comprar y "
         "mantener del libro con su coste de entrada. No sustituye al contraste principal.\n", _tabla_md(t)]
    (dir_ / "sensibilidad_h2.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(t.to_string(index=False))
    print(f"\nInforme en {dir_ / 'sensibilidad_h2.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Costes de negociación según la liquidez de cada valor")
    ap.add_argument("--carpeta", default="costes_liquidez")
    ap.add_argument("--csv", help="carpeta con VALOR.csv (Date,Open,High,Low,Close,Volume) en vez de yfinance")
    ap.add_argument("--capital", type=float, default=10000.0)
    ap.add_argument("--coste-orden", type=float, default=1.0)
    ap.add_argument("--cambio", type=float, default=0.0025)
    ap.add_argument("--deslizamiento", type=float, default=0.0005)
    sub = ap.add_subparsers(dest="paso", required=True)
    sub.add_parser("horquilla")
    e = sub.add_parser("estimar")
    e.add_argument("--hasta", default="2026-12-31")
    e.add_argument("--sesiones", type=int, default=250)
    s = sub.add_parser("sensibilidad")
    s.add_argument("--carteras", default="libro_carteras/resultados")
    s.add_argument("--desde-precios", default="2026-01-01")
    s.add_argument("--inicio", default=un.INICIO)
    s.add_argument("--fin", default=un.FIN)
    args = ap.parse_args()
    {"horquilla": horquilla, "estimar": estimar, "sensibilidad": sensibilidad}[args.paso](args)


if __name__ == "__main__":
    main()
