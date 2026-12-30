"""
Consenso de analistas de Yahoo Finance: captura diaria y comparación con el Portfolio Manager (exploratorio).

Oficina: Back Office · Línea: primera línea (LoD1)
Propietario: Back Office (tfg-bo); el subcomando evaluar es de la Validación (tfg-lod2)
Cuándo corre: capturar: cada noche laborable de enero, en el cierre del día (tfg-bo-consenso@<fecha>, hacia las
  23:01), con la fecha de esa noche; evaluar: 24/02/2027
Lee: consenso de analistas de Yahoo Finance
Escribe: consenso_yahoo/capturas/, consenso_yahoo/consenso.csv; evaluacion/ (febrero)

Yahoo no guarda el histórico del consenso: si no se captura cada día del periodo, no se puede reconstruir
después. Por eso se captura en vivo, con la hora de captura y la huella SHA-256 de cada archivo, y no se usa para
decidir: el PM no lo ve. La VM solo está encendida de 22:30 a 23:30 y de 07:45 a 08:30: la captura se hace por la
noche, en el cierre del día (después del cierre de Nueva York), y se fecha con el día de la decisión de los agentes de
esa noche (--fecha), porque recoge el consenso tal como quedó tras ese cierre. Hasta el 30/12/2026 se hacía a las 07:40
de la mañana siguiente, con la misma fecha.

1) capturar — una vez al día, para cada valor del universo:
     recomendaciones del mes (Strong Buy, Buy, Hold, Sell, Strong Sell), media de recomendación de Yahoo
     (1 = Strong Buy … 5 = Sell) y número de analistas; precio objetivo (medio, mediano, alto y bajo) y precio;
     tendencia del beneficio por acción (actual y hace 7, 30, 60 y 90 días; trimestre y año en curso y
     siguientes); revisiones al alza y a la baja (7 y 30 días); cambios de recomendación de los últimos 7 días.
   Guarda la respuesta completa en capturas/AAAA-MM-DD.json, su huella en capturas/huellas.csv y una fila
   por valor en consenso.csv. Un valor que falla no detiene la captura: se anota el error.
   En la VM: tfg-bo-consenso@<fecha>.service, en el cierre del día (lunes a viernes).

2) evaluar — después del periodo, con referencias_finsaber.py vivo → senales_puntuadas.csv:
     a) acuerdo PM–consenso (clases): exacto, de dirección y kappa ponderada, con la misma permutación de
        valores que H3;
     b) el consenso como señal: recompensa de Trading-R1 del consenso frente a la del PM, mismas decisiones;
     c) precio objetivo del PM (registro_tesis.py, --logs) frente al objetivo medio del consenso: si apuntan
        al mismo lado del precio y cuánto difieren;
     d) revisiones del beneficio por acción a 30 días frente al rating del PM (Spearman).
   Todo es exploratorio: los p se dan sin corregir y con esa etiqueta. El consenso mira a 12 meses y el PM
   a sesiones: se mide acuerdo, no acierto del consenso.

Uso:
  python -m tfg.lod1_back_office.consenso_yahoo capturar [--simulado]
  python -m tfg.lod1_back_office.consenso_yahoo evaluar --senales referencias_finsaber/vivo/senales_puntuadas.csv [--logs ~/.tradingagents/logs]
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from scipy import stats

import tfg.comun.etiquetado as et
import tfg.comun.universo as un
import tfg.comun.estadistica as cest
from tfg.comun.escala import F_AGENTES
from tfg.comun.estadistica import dm_hac
from tfg.comun.presentacion import _tabla_md


PUNTOS = {"SS": -2, "S": -1, "H": 0, "B": 1, "SB": 2}


def clase_de_media(m: float | None) -> str | None:
    """Media de Yahoo (1 = Strong Buy … 5 = Sell) → clase de cinco niveles."""
    if m is None or not np.isfinite(m):
        return None
    for corte, c in ((1.5, "SB"), (2.5, "B"), (3.5, "H"), (4.5, "S")):
        if m <= corte:
            return c
    return "SS"


def _tabla(df) -> list | None:
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    d = df.reset_index()
    for c in d.columns:
        # Con pandas 3, las columnas de texto son StringDtype y np.issubdtype da TypeError (27/12/2026).
        if pd.api.types.is_datetime64_any_dtype(d[c]):
            d[c] = d[c].astype(str)
    return json.loads(d.to_json(orient="records", date_format="iso"))


def _consultar(valor: str) -> dict:
    import yfinance as yf
    t = yf.Ticker(valor)
    out = {"valor": valor}
    for nombre, f in (("info", lambda: t.info), ("recomendaciones", lambda: _tabla(t.recommendations)),
                      ("objetivos", lambda: t.analyst_price_targets), ("tendencia_bpa", lambda: _tabla(t.eps_trend)),
                      ("revisiones_bpa", lambda: _tabla(t.eps_revisions)),
                      ("cambios", lambda: _tabla(t.upgrades_downgrades.loc[
                          t.upgrades_downgrades.index >= pd.Timestamp.now() - pd.Timedelta(days=7)]
                          if t.upgrades_downgrades is not None and not t.upgrades_downgrades.empty else None))):
        try:
            x = f()
            if nombre == "info" and isinstance(x, dict):
                x = {k: x.get(k) for k in ("recommendationMean", "recommendationKey", "numberOfAnalystOpinions",
                                           "targetMeanPrice", "targetMedianPrice", "targetHighPrice", "targetLowPrice",
                                           "currentPrice", "regularMarketPrice", "currency")}
            out[nombre] = x
        except Exception as exc:
            out[nombre] = None
            out.setdefault("errores", {})[nombre] = f"{type(exc).__name__}: {exc}"[:200]
    return out


def _simulado(valor: str, rng) -> dict:
    m = float(np.clip(rng.normal(2.2, 0.6), 1, 5))
    n = int(rng.integers(0, 40))
    reparto = rng.multinomial(n, [0.25, 0.4, 0.25, 0.07, 0.03]) if n else [0] * 5
    precio = float(rng.uniform(10, 300))
    cur = float(rng.normal(2, 1))
    return {"valor": valor, "simulado": True,
            "info": {"recommendationMean": m if n else None, "numberOfAnalystOpinions": n, "targetMeanPrice": precio * rng.uniform(0.9, 1.4),
                     "targetMedianPrice": precio * rng.uniform(0.9, 1.4), "currentPrice": precio, "currency": un.moneda_de(valor)},
            "recomendaciones": [{"period": "0m", "strongBuy": int(reparto[0]), "buy": int(reparto[1]), "hold": int(reparto[2]),
                                 "sell": int(reparto[3]), "strongSell": int(reparto[4])}],
            "objetivos": None,
            "tendencia_bpa": [{"period": "0y", "current": cur, "7daysAgo": cur * rng.uniform(0.98, 1.02),
                               "30daysAgo": cur * rng.uniform(0.9, 1.1), "60daysAgo": cur, "90daysAgo": cur}],
            "revisiones_bpa": [{"period": "0y", "upLast7days": int(rng.integers(0, 4)), "upLast30days": int(rng.integers(0, 8)),
                                "downLast30days": int(rng.integers(0, 8)), "downLast7Days": int(rng.integers(0, 4))}],
            "cambios": None}


def _fila(fecha: str, hora: str, c: dict) -> dict:
    info = c.get("info") or {}
    rec = next((r for r in (c.get("recomendaciones") or []) if str(r.get("period")) == "0m"), {})
    tb = next((r for r in (c.get("tendencia_bpa") or []) if str(r.get("period") or r.get("index")) == "0y"), {})
    rv = next((r for r in (c.get("revisiones_bpa") or []) if str(r.get("period") or r.get("index")) == "0y"), {})
    precio = info.get("currentPrice") or info.get("regularMarketPrice")
    obj = info.get("targetMeanPrice") or (c.get("objetivos") or {}).get("mean")
    media = info.get("recommendationMean")

    def g(d, *k):
        for x in k:
            if d.get(x) is not None:
                return d.get(x)
        return None
    actual, hace30 = g(tb, "current"), g(tb, "30daysAgo")
    return {"fecha": fecha, "hora_captura_utc": hora, "valor": c["valor"], "n_analistas": info.get("numberOfAnalystOpinions"),
            "media_recomendacion": media, "clase_consenso": clase_de_media(media if media is not None else np.nan),
            "strong_buy": rec.get("strongBuy"), "buy": rec.get("buy"), "hold": rec.get("hold"), "sell": rec.get("sell"),
            "strong_sell": rec.get("strongSell"), "precio": precio, "objetivo_medio": obj,
            "objetivo_mediano": info.get("targetMedianPrice") or (c.get("objetivos") or {}).get("median"),
            "potencial": (obj / precio - 1) if obj and precio else None, "moneda": info.get("currency"),
            "bpa_ano_actual": actual, "cambio_bpa_30d": (actual / hace30 - 1) if actual and hace30 else None,
            "revisiones_arriba_30d": g(rv, "upLast30days"), "revisiones_abajo_30d": g(rv, "downLast30days", "downLast30Days"),
            "cambios_7d": len(c.get("cambios") or []), "errores": json.dumps(c.get("errores"), ensure_ascii=False) if c.get("errores") else ""}


def capturar(args) -> None:
    ahora = datetime.now(timezone.utc)
    fecha = ahora.astimezone(ZoneInfo(un.ZONA_USUARIO)).strftime("%Y-%m-%d") if not args.fecha else args.fecha
    if args.fecha and not args.simulado:
        dias = (ahora.astimezone(ZoneInfo(un.ZONA_USUARIO)).date() - datetime.fromisoformat(args.fecha).date()).days
        if not 0 <= dias <= 3:
            raise SystemExit(f"--fecha {args.fecha}: una captura en vivo solo se asigna a la sesión de hoy o a una de los "
                             "tres días anteriores (la noche de los agentes)")
    hora = ahora.strftime("%Y-%m-%dT%H:%M:%SZ")
    rng = np.random.default_rng(abs(hash(fecha)) % 2 ** 32)
    dir_ = Path(args.carpeta)
    (dir_ / "capturas").mkdir(parents=True, exist_ok=True)
    capturas = [(_simulado(v, rng) if args.simulado else _consultar(v)) for v in (args.valores.split(",") if args.valores else un.VALORES)]
    bruto = {"fecha": fecha, "hora_captura_utc": hora, "simulado": bool(args.simulado), "capturas": capturas}
    try:
        import yfinance
        bruto["yfinance"] = yfinance.__version__
    except ImportError:
        bruto["yfinance"] = None
    ruta = dir_ / "capturas" / f"{fecha}.json"
    if ruta.exists() and not args.sobrescribir:
        raise SystemExit(f"Ya hay captura de {fecha}; no se sobrescribe (usa --sobrescribir solo si la anterior falló entera).")
    ruta.write_text(json.dumps(bruto, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
    huella = hashlib.sha256(ruta.read_bytes()).hexdigest()
    with open(dir_ / "capturas" / "huellas.csv", "a", encoding="utf-8") as f:
        f.write(f"{fecha},{hora},{ruta.name},{huella}\n")
    filas = pd.DataFrame([_fila(fecha, hora, c) for c in capturas])
    csv = dir_ / "consenso.csv"
    if csv.exists():
        viejo = pd.read_csv(csv)
        filas = pd.concat([viejo[viejo["fecha"] != fecha], filas], ignore_index=True)
    filas.sort_values(["fecha", "valor"]).to_csv(csv, index=False)
    fallos = sum(1 for c in capturas if c.get("errores"))
    print(f"Captura del {fecha} ({hora}): {len(capturas)} valores, {fallos} con algún error. SHA-256 {huella[:16]}…")


# ---------------------------------------------------------------------------

def evaluar(args) -> None:
    rng = np.random.default_rng(args.semilla)
    cons = pd.read_csv(args.consenso, parse_dates=["fecha"])
    sen = pd.read_csv(args.senales, parse_dates=["fecha"])
    pm = sen[sen["fuente"] == F_AGENTES][["valor", "fecha", "clase", "etiqueta", "recompensa"]]
    x = pm.merge(cons[["valor", "fecha", "clase_consenso", "cambio_bpa_30d", "potencial", "objetivo_medio", "precio",
                       "n_analistas"]], on=["valor", "fecha"], how="inner")
    x = x[x["clase_consenso"].isin(et.CLASES) & x["clase"].isin(et.CLASES)]
    dir_ = Path(args.carpeta) / "evaluacion"
    dir_.mkdir(parents=True, exist_ok=True)
    if x.empty:
        raise SystemExit("No hay días con decisión del PM y consenso capturado a la vez.")
    sentido = {c: np.sign(PUNTOS[c]) for c in et.CLASES}
    exacto = float((x["clase"] == x["clase_consenso"]).mean())
    direccion = float(np.mean([sentido[a] == sentido[b] for a, b in zip(x["clase"], x["clase_consenso"])]))
    perm = cest.contraste_kappa_permutacion(x.rename(columns={"clase": "a", "clase_consenso": "b"})[["valor", "fecha", "a", "b"]],
                                          rng, args.permutaciones)
    conf = pd.crosstab(pd.Categorical(x["clase"], et.CLASES), pd.Categorical(x["clase_consenso"], et.CLASES),
                       rownames=["PM"], colnames=["Consenso"], dropna=False)
    L = ["# Consenso de Yahoo Finance frente al Portfolio Manager (exploratorio)\n",
         f"{len(x)} decisiones con consenso capturado el mismo día, {x['fecha'].nunique()} sesiones, {x['valor'].nunique()} valores. "
         "Los p son exploratorios, sin corregir.\n",
         "## a) Acuerdo\n",
         f"Exacto {exacto:.1%} · misma dirección {direccion:.1%} · kappa ponderada {perm['efecto']:+.3f} "
         f"(permutación de valores: p = {perm['p']:.3f}; sin acuerdo propio, entre {perm['nula_95'][0]:+.3f} y "
         f"{perm['nula_95'][1]:+.3f})\n", _tabla_md(conf.reset_index())]
    y = x[x["etiqueta"].notna()].copy()
    if len(y):
        y["r_consenso"] = et.puntuar(list(y["clase_consenso"]), list(y["etiqueta"]))
        d = (y["recompensa"] - y["r_consenso"]).groupby(y["fecha"]).mean()
        est, p = dm_hac(d.to_numpy(), et.SESIONES_MAX)
        L += ["\n## b) El consenso como señal (recompensa de Trading-R1)\n",
              f"PM {y['recompensa'].mean():+.3f} · consenso {y['r_consenso'].mean():+.3f} por decisión · diferencia media diaria "
              f"{d.mean():+.3f} (Diebold-Mariano, p nominal = {p:.3f}, exploratorio; con 19 sesiones el p nominal rechaza de más: "
              "ver potencia.py)\n"]
    if args.logs:
        import tfg.lod1_back_office.registro_tesis as rt
        dec = rt.leer_decisiones(Path(args.logs).expanduser())
        dec["fecha"] = pd.to_datetime(dec["fecha"])
        z = dec.merge(cons, on=["valor", "fecha"])
        z = z[z["objetivo"].notna() & z["objetivo_medio"].notna() & z["precio"].notna()]
        if len(z):
            lado = np.mean(np.sign(z["objetivo"] - z["precio"]) == np.sign(z["objetivo_medio"] - z["precio"]))
            ratio = (z["objetivo"] / z["objetivo_medio"]).median()
            L += ["\n## c) Precio objetivo\n",
                  f"{len(z)} decisiones con objetivo del PM y del consenso. Mismo lado del precio: {lado:.1%}. "
                  f"Objetivo del PM / objetivo medio del consenso (mediana): {ratio:.2f}. El precio de Yahoo es el de la "
                  "captura y el del PM el de su informe: una diferencia pequeña de hora no cambia el lado salvo muy cerca del precio.\n"]
    w = x.dropna(subset=["cambio_bpa_30d"])
    if len(w) >= 10:
        rho, p = stats.spearmanr(w["cambio_bpa_30d"], w["clase"].map(PUNTOS))
        L += ["\n## d) Revisiones del beneficio por acción\n",
              f"Spearman entre la revisión a 30 días del BPA del año y el rating del PM: {rho:+.2f} (p nominal = {p:.3f}, "
              f"exploratorio; {len(w)} decisiones, no independientes entre días).\n"]
    L += ["\n## Cobertura\n", _tabla_md(x.groupby("valor").agg(decisiones=("clase", "size"),
                                                                analistas_medios=("n_analistas", "mean")).round(1).reset_index())]
    (dir_ / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    x.to_csv(dir_ / "pares.csv", index=False)
    print(f"Informe en {dir_ / 'informe.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Consenso de analistas de Yahoo: captura diaria y evaluación")
    ap.add_argument("--carpeta", default="consenso_yahoo")
    sub = ap.add_subparsers(dest="paso", required=True)
    c = sub.add_parser("capturar")
    c.add_argument("--valores", help="tickers separados por comas (por defecto, el universo)")
    c.add_argument("--simulado", action="store_true", help="datos inventados para probar, sin red")
    c.add_argument("--fecha", help="fecha a la que se asigna la captura: la de la decisión de los agentes de esa "
                                    "noche (la pasa el cierre del día); la hora real queda en hora_captura_utc")
    c.add_argument("--sobrescribir", action="store_true")
    e = sub.add_parser("evaluar")
    e.add_argument("--senales", required=True, help="senales_puntuadas.csv de referencias_finsaber.py vivo")
    e.add_argument("--consenso", default="consenso_yahoo/consenso.csv")
    e.add_argument("--logs", help="logs de TradingAgents para el precio objetivo del PM (registro_tesis.py)")
    e.add_argument("--permutaciones", type=int, default=4999)
    e.add_argument("--semilla", type=int, default=20270101)
    args = ap.parse_args()
    # La comprobación de --fecha en una captura en vivo está en capturar(): solo la sesión de hoy o una de los tres
    # días anteriores (la noche de los agentes). La de aquí, anterior al 24/12, la rechazaba siempre y paraba la
    # captura de cada mañana (visto el 27/12/2026).
    {"capturar": capturar, "evaluar": evaluar}[args.paso](args)


if __name__ == "__main__":
    main()
