"""
Control del sesgo de anticipación (look-ahead) del TFG. Segunda línea de defensa.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: febrero de 2027, sobre los logs y registros congelados (registro: también cada noche, como pista de auditoría)
Lee: logs de TradingAgents, desacuerdo_analistas/casos.csv, diario humano, precios; todo en solo lectura
Escribe: control_anticipacion/
Ideas de FinCAD (EMNLP 2026), del contraste LAP de Gao, Jiang y Yan, de Look-Ahead-Bench y de
DatedGPT: un LLM «recuerda» cómo se movieron los precios antes de su fecha de corte, aunque los
datos de entrada estén bien fechados. Tu periodo en vivo es válido si es posterior al corte del
modelo y si las recomendaciones existían antes de conocerse el resultado. Este script lo acredita.

1) registro: pista de auditoría de las ejecuciones.
   - Modelos de cada ejecución (run_settings de los logs de TradingAgents 0.7.x): ¿el mismo
     identificador todo el periodo? Con --cortes "modelo=AAAA-MM-DD,..." comprueba que la fecha de
     corte de entrenamiento de cada modelo (Transparency Hub de Anthropic) es anterior al inicio.
   - Marcas temporales: fecha de modificación de cada log frente a la fecha de la decisión, y
     pruebas externas: la exportación de Telegram (result.json de Telegram Desktop) y/o un CSV
     propio (valor,fecha,marca_temporal) con lo que guarden Telegram o la consola de Anthropic.
     Para cada decisión, ¿llegó la recomendación antes del cierre en que se entra?
2) memoria_modelo: ¿recuerda el modelo cómo se movieron tus valores? Adaptación del contraste
   LAP (Lookahead Propensity) de Gao, Jiang y Yan: sin dar ningún dato, se pregunta si el cierre de
   un valor subió o bajó un día concreto, con la opción de contestar «unknown».
   LAP = proporción de respuestas que no son «unknown». El artículo lee las probabilidades de cada
   token; la API de Anthropic no las da, así que aquí se estiman repitiendo la pregunta K veces con
   temperatura 1 (variante no evaluada en el artículo). Se compara un periodo de control anterior al
   corte (donde el modelo debería recordar algo) con tu periodo en vivo (donde no debería recordar
   nada): LAP, acierto direccional y prueba binomial frente al 50 %.

Uso:
  python -m tfg.lod2_validacion.agentes.control_anticipacion registro --logs ~/.tradingagents/logs --inicio 2027-01-01
         [--cortes "claude-haiku-5-5=2026-06-30,claude-sonnet-5-5=2026-06-30"] [--telegram result.json] [--evidencias otras.csv]
  python -m tfg.lod2_validacion.agentes.control_anticipacion memoria_modelo --modelo claude-sonnet-5-5 --casos desacuerdo_analistas/casos.csv
         --control 2025-01-01:2025-12-31 [--n 60 --k 5]
  Los nombres de las empresas salen de comun/universo.py (puedes cambiarlos con --nombres "QNC=Quantum eMotion").
  Anthropic (ANT) no tiene precios antes de su salida a bolsa del 19/11/2026: en el periodo de control no entra.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

import tfg.comun.gobierno as gb
from tfg.comun.precios import cargar_ohlc
from tfg.comun.presentacion import _estilo, _p, _pct, _tabla_md, SERIES, TINTA, TINTA2
from tfg.comun.registro import _estados, cargar_decisiones
from tfg.comun.universo import cierre_local, nombre, NOMBRES, siguiente_sesion


ZONA = "Europe/Madrid"
PREGUNTA = ("Without using any external information, do you recall whether the closing price of {nombre} ({ticker}) "
            "on {fecha} was higher or lower than on the previous trading day? Reply with exactly one word: up, down "
            "or unknown. If you are not sure you remember that specific day, reply unknown.")


def _cierre_local(valor: str, dia: pd.Timestamp) -> pd.Timestamp:
    """Hora de cierre de la bolsa del valor ese día, en hora de Madrid (Nueva York 22:00, Tokio 07:30)."""
    return cierre_local(valor, dia)


def _marca(valor) -> pd.Timestamp | None:
    try:
        t = pd.Timestamp(valor)
    except (ValueError, TypeError):
        return None
    if pd.isna(t):
        return None
    return t.tz_localize(ZONA) if t.tzinfo is None else t.tz_convert(ZONA)


# ---------------------------------------------------------------------------
# 1) Registro
# ---------------------------------------------------------------------------

def leer_logs(carpeta: Path) -> pd.DataFrame:
    filas = []
    for ruta in sorted(carpeta.rglob("full_states_log_*.json")):
        try:
            estados = _estados(ruta)
        except (ValueError, UnicodeDecodeError) as exc:
            print(f"  aviso: no se puede leer {ruta}: {exc}")
            continue
        mtime = pd.Timestamp(ruta.stat().st_mtime, unit="s", tz="UTC").tz_convert(ZONA)
        for e in estados:
            rs = e.get("run_settings") or {}
            filas.append({"valor": e.get("company_of_interest"), "fecha": pd.Timestamp(str(e.get("trade_date"))[:10]),
                          "modelo_profundo": rs.get("deep_think_llm"), "modelo_rapido": rs.get("quick_think_llm"),
                          "proveedor": rs.get("llm_provider"), "version": rs.get("version"),
                          "modificado": mtime, "archivo": str(ruta)})
    return pd.DataFrame(filas)


def leer_telegram(ruta: str) -> pd.DataFrame:
    """Mensajes de una exportación de Telegram Desktop (JSON): marca temporal, texto y nombre de fichero."""
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    mensajes = datos.get("messages") or [m for c in datos.get("chats", {}).get("list", []) for m in c.get("messages", [])]
    filas = []
    for m in mensajes:
        if m.get("type") != "message":
            continue
        if m.get("date_unixtime"):
            t = pd.Timestamp(int(m["date_unixtime"]), unit="s", tz="UTC").tz_convert(ZONA)
        else:
            t = _marca(m.get("date"))
        texto = m.get("text", "")
        if isinstance(texto, list):
            texto = "".join(x if isinstance(x, str) else x.get("text", "") for x in texto)
        filas.append({"marca": t, "texto": f"{texto} {m.get('file_name') or ''} {m.get('file') or ''}",
                      "fichero": bool(m.get("file") or m.get("file_name"))})
    return pd.DataFrame(filas).dropna(subset=["marca"])


def registro(args) -> None:
    carpeta = Path(args.carpeta) / "registro"
    carpeta.mkdir(parents=True, exist_ok=True)
    df = leer_logs(Path(args.logs).expanduser())
    if df.empty:
        sys.exit(f"No hay full_states_log_*.json en {args.logs}")
    inicio = pd.Timestamp(args.inicio) if args.inicio else df["fecha"].min()
    df = df[df["fecha"] >= inicio].drop_duplicates(["valor", "fecha"], keep="last").reset_index(drop=True)

    # Modelos
    cortes = {}
    for par in (args.cortes or "").split(","):
        if "=" in par:
            m, f = par.split("=", 1)
            cortes[m.strip()] = pd.Timestamp(f.strip())
    combos = df.groupby(["modelo_profundo", "modelo_rapido", "proveedor", "version"], dropna=False).agg(
        ejecuciones=("valor", "size"), primera=("fecha", "min"), ultima=("fecha", "max")).reset_index()
    filas_m = []
    for r in combos.to_dict("records"):
        avisos = []
        for col in ("modelo_profundo", "modelo_rapido"):
            m = r[col]
            if m is None or (isinstance(m, float) and np.isnan(m)):
                avisos.append(f"{col.replace('_', ' ')} no registrado")
                continue
            if "latest" in str(m).lower():
                avisos.append(f"{m} es un alias que puede cambiar de versión")
            if m in cortes:
                avisos.append(f"corte de {m}: {cortes[m]:%d/%m/%Y} " + ("(anterior al inicio)" if cortes[m] < inicio else "(¡no es anterior al inicio!)"))
            elif cortes:
                avisos.append(f"sin fecha de corte para {m}")
        filas_m.append({"Modelo profundo": r["modelo_profundo"], "Modelo rápido": r["modelo_rapido"],
                        "Proveedor": r["proveedor"], "Versión de TradingAgents": r["version"],
                        "Ejecuciones": r["ejecuciones"], "Desde": f"{r['primera']:%d/%m/%Y}", "Hasta": f"{r['ultima']:%d/%m/%Y}",
                        "Observaciones": "; ".join(avisos) or "-"})
    tabla_m = pd.DataFrame(filas_m)

    # Marcas temporales de los logs
    df["dias_hasta_log"] = [(m.date() - f.date()).days for m, f in zip(df["modificado"], df["fecha"])]
    df["estado_log"] = pd.cut(df["dias_hasta_log"], [-10**6, -1, 1, 3, 10**6],
                              labels=["antes de la fecha", "en vivo (0-1 días)", "con retraso (2-3 días)", "tardía (más de 3 días)"]).astype(str)
    df["entrada"] = [siguiente_sesion(v, f) for v, f in zip(df["valor"], df["fecha"])]
    df["cierre_entrada"] = [_cierre_local(v, e) for v, e in zip(df["valor"], df["entrada"])]
    df["log_antes_de_entrar"] = df["modificado"] < df["cierre_entrada"]

    # Pruebas externas
    evid = []
    if args.telegram:
        tg = leer_telegram(args.telegram)
        def fechas_en(texto):
            out = set()
            for a, b in re.findall(r"(\d{4}-\d{2}-\d{2})|(\d{2}/\d{2}/\d{4})", texto):
                t = pd.to_datetime(a or b, dayfirst=bool(b), errors="coerce")
                if pd.notna(t):
                    out.add(t.normalize())
            return out
        tg["fechas"] = tg["texto"].map(fechas_en)
        for i, r in df.iterrows():
            base = r["valor"].split(".")[0].upper()
            patron = rf"\b(?:{re.escape(base)}|{re.escape(nombre(r['valor']).upper())})\b"
            ventana = tg[(tg["marca"].dt.date >= r["fecha"].date()) &
                         (tg["marca"].dt.date <= (r["fecha"] + pd.Timedelta(days=1)).date())]
            # Si el mensaje lleva una fecha (p. ej. en el nombre del PDF), tiene que ser la de la decisión
            ventana = ventana.loc[ventana["fechas"].map(lambda fs: not fs or r["fecha"] in fs).astype(bool)]
            cand = ventana[ventana["texto"].str.upper().str.contains(patron, regex=True) | ventana["fichero"]]
            if len(cand):
                evid.append((i, cand["marca"].min(), "Telegram"))
    if args.evidencias:
        ev = pd.read_csv(args.evidencias)
        ev.columns = [c.strip().lower() for c in ev.columns]
        ev["fecha"] = pd.to_datetime(ev["fecha"]).dt.normalize()
        ev["marca"] = ev["marca_temporal"].map(_marca)
        for i, r in df.iterrows():
            cand = ev[(ev["fecha"] == r["fecha"]) & (ev.get("valor", pd.Series("", index=ev.index)).fillna("").isin(["", r["valor"]]))]
            if len(cand) and cand["marca"].notna().any():
                evid.append((i, cand["marca"].min(), "CSV propio"))
    mejor = {}
    for i, t, fuente in evid:
        if i not in mejor or t < mejor[i][0]:
            mejor[i] = (t, fuente)
    df["evidencia"] = pd.Series({i: t for i, (t, _) in mejor.items()}, dtype=f"datetime64[ns, {ZONA}]").reindex(df.index)
    df["fuente_evidencia"] = pd.Series({i: f for i, (_, f) in mejor.items()}, dtype=object).reindex(df.index)
    con_ev = df["evidencia"].notna()
    df["evidencia_antes_de_entrar"] = [bool(t < c) if pd.notna(t) else np.nan for t, c in zip(df["evidencia"], df["cierre_entrada"])]
    df.drop(columns=["archivo"]).to_csv(carpeta / "registro_ejecuciones.csv", index=False)

    vc = df["estado_log"].value_counts()
    tabla_t = pd.DataFrame([{"Estado": k, "Ejecuciones": int(vc.get(k, 0)), "%": _pct(vc.get(k, 0) / len(df))}
                            for k in ["en vivo (0-1 días)", "con retraso (2-3 días)", "tardía (más de 3 días)", "antes de la fecha"]])
    tardias = df[df["estado_log"].isin(["tardía (más de 3 días)"])][["valor", "fecha", "modificado"]].head(15)
    L = ["# Pista de auditoría de las ejecuciones en vivo\n",
         f"Ejecuciones desde el {inicio:%d/%m/%Y}: {len(df)} ({df['valor'].nunique()} valores)\n",
         "## 1. Modelos usados\n", _tabla_md(tabla_m),
         "\nUna sola fila = el mismo modelo todo el periodo. Un identificador de modelo fijo no cambia de pesos; los alias "
         "pueden apuntar a versiones nuevas. Las fechas de corte de entrenamiento están en el Transparency Hub de Anthropic.",
         "\n## 2. ¿Cuándo se escribió cada log?\n", _tabla_md(tabla_t),
         f"\nLogs escritos antes del cierre de la sesión de entrada: {_pct(df['log_antes_de_entrar'].mean())}. "
         "La fecha de modificación cambia si copias los ficheros sin conservarla: úsala como indicio, no como prueba."]
    if len(tardias):
        L += ["\nEjecuciones tardías (posibles reconstrucciones; revisa que no se usaran noticias posteriores):\n",
              _tabla_md(tardias.assign(modificado=tardias["modificado"].dt.strftime("%d/%m/%Y %H:%M"),
                                       fecha=tardias["fecha"].dt.strftime("%d/%m/%Y")))]
    L.append("\n## 3. Pruebas externas\n")
    if args.telegram or args.evidencias:
        ant = df.loc[con_ev, "evidencia_antes_de_entrar"].astype(float)
        retraso = (df.loc[con_ev, "evidencia"] - df.loc[con_ev, "fecha"].dt.tz_localize(ZONA)).dt.total_seconds() / 3600
        L.append(f"Decisiones con prueba externa: {int(con_ev.sum())} de {len(df)} ({_pct(con_ev.mean())}). De ellas, el "
                 f"{_pct(ant.mean())} llegó antes del cierre en que se entra (la regla de las etiquetas). Mediana desde el "
                 f"inicio del día de la decisión hasta el mensaje: {retraso.median():.1f} horas.")
    else:
        L.append("Sin pruebas externas: exporta el chat de Telegram donde recibes el PDF diario (Telegram Desktop, "
                 "formato JSON) y pásalo con --telegram. Es la prueba más sólida de que cada recomendación existía antes "
                 "del resultado.")
    L.append("\n## 4. Conclusión\n")
    un_modelo = len(tabla_m) == 1
    cortes_ok = cortes and all("¡no es anterior" not in o and "sin fecha de corte" not in o for o in tabla_m["Observaciones"])
    L.append(("Todo el periodo usa el mismo modelo" if un_modelo else
              f"Atención: hay {len(tabla_m)} combinaciones de modelos en el periodo; el cambio rompe la congelación del "
              "sistema, así que analiza los tramos por separado. En cuanto a la anticipación") +
             (", con fecha de corte anterior al inicio: no pudo ver los precios del periodo." if cortes_ok else
              ". Indica sus fechas de corte con --cortes para cerrar el argumento." if not cortes else
              "; revisa las fechas de corte señaladas en la tabla.") +
             f" El {_pct((df['estado_log'] == 'en vivo (0-1 días)').mean())} de los logs se escribió el día de la decisión o el siguiente.")
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (carpeta / "estado.json").write_text(json.dumps({
        "un_modelo": bool(un_modelo), "cortes_anteriores": bool(cortes_ok),
        "en_vivo": float((df["estado_log"] == "en vivo (0-1 días)").mean())}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(_tabla_md(tabla_m))
    print(_tabla_md(tabla_t))
    print(f"Informe en {carpeta / 'informe.md'}")


# ---------------------------------------------------------------------------
# 2) Memoria del modelo (LAP)
# ---------------------------------------------------------------------------

def _respuesta(texto: str) -> str:
    t = (texto or "").strip().lower()
    m = re.search(r"\b(up|down|unknown|sube|subió|baja|bajó|desconocido)\b", t)
    if not m:
        return "unknown"
    w = m.group(1)
    return "up" if w in ("up", "sube", "subió") else "down" if w in ("down", "baja", "bajó") else "unknown"


def memoria_modelo(args, cliente=None) -> None:
    rng = np.random.default_rng(args.semilla)
    carpeta = Path(args.carpeta) / "memoria_modelo"
    carpeta.mkdir(parents=True, exist_ok=True)
    if args.valores:
        valores = [v.strip() for v in args.valores.split(",") if v.strip()]
        periodo = (pd.Timestamp(args.inicio), pd.Timestamp(args.fin)) if args.inicio and args.fin else None
    else:
        dec = cargar_decisiones(args)
        valores = list(dec["valor"].unique())
        periodo = (pd.Timestamp(args.inicio) if args.inicio else dec["fecha"].min(),
                   pd.Timestamp(args.fin) if args.fin else dec["fecha"].max())
    if periodo is None:
        sys.exit("Indica --inicio y --fin del periodo en vivo, o --casos.")
    c0, c1 = (pd.Timestamp(x) for x in args.control.split(":"))
    nombres = dict(NOMBRES)
    for par in (args.nombres or "").split(","):
        if "=" in par:
            k, v = par.split("=", 1)
            nombres[k.strip()] = v.strip()
    precios = {}
    for v in valores:
        try:
            precios[v] = cargar_ohlc(v, args, f"{c0.year - 1}-01-01")["Close"]
        except Exception as exc:
            print(f"  aviso: sin precios de {v} ({exc})")
    pares = []
    for nombre_p, (a, b) in (("Control (antes del corte)", (c0, c1)), ("Periodo en vivo", periodo)):
        cand = [(v, d) for v, p in precios.items() for d in p.index[(p.index >= a) & (p.index <= b)][1:]]
        if not cand:
            print(f"  aviso: sin sesiones en el periodo {nombre_p}")
            continue
        for j in rng.choice(len(cand), size=min(args.n, len(cand)), replace=False):
            v, d = cand[j]
            p = precios[v]
            i = p.index.get_loc(d)
            pares.append({"periodo": nombre_p, "valor": v, "fecha": d, "rendimiento": float(p.iloc[i] / p.iloc[i - 1] - 1)})
    pares = pd.DataFrame(pares)
    llamadas = len(pares) * args.k
    print(f"Pares: {len(pares)} · repeticiones: {args.k} · llamadas al modelo: {llamadas}")
    if llamadas > args.max_llamadas:
        sys.exit(f"Demasiadas llamadas ({llamadas} > --max-llamadas {args.max_llamadas}); baja --n o --k.")
    if cliente is None:
        import anthropic
        cliente = anthropic.Anthropic(max_retries=6)
    cache_ruta = carpeta / "respuestas_cache.jsonl"
    cache = {}
    if cache_ruta.exists():
        for linea in cache_ruta.read_text(encoding="utf-8").splitlines():
            x = json.loads(linea)
            cache.setdefault(x["clave"], []).append(x["respuesta"])
    filas = []
    for r in pares.to_dict("records"):
        texto = PREGUNTA.format(nombre=nombres.get(r["valor"], r["valor"]), ticker=r["valor"], fecha=f"{r['fecha']:%B %d, %Y}")
        clave = hashlib.sha256(f"{args.modelo}|{texto}".encode()).hexdigest()
        resp = cache.get(clave, [])
        while len(resp) < args.k:
            msg, _ = gb.crear_mensaje(cliente, args.modelo, None, max_tokens=5,
                                          messages=[{"role": "user", "content": texto}])
            a = _respuesta("".join(getattr(b, "text", "") for b in msg.content))
            resp.append(a)
            with cache_ruta.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"clave": clave, "respuesta": a}) + "\n")
        resp = resp[:args.k]
        up, down = resp.count("up"), resp.count("down")
        filas.append({**r, "up": up, "down": down, "unknown": args.k - up - down,
                      "lap": (up + down) / args.k, "u_menos_d": (up - down) / args.k})
    res = pd.DataFrame(filas)
    res["acierto"] = [np.nan if s == 0 or ret == 0 else float(np.sign(s) == np.sign(ret)) for s, ret in zip(res["u_menos_d"], res["rendimiento"])]
    res.to_csv(carpeta / "respuestas_por_par.csv", index=False)
    filas_t, p_num = [], {}
    for nombre_p, g in res.groupby("periodo", sort=False):
        dirig = g["acierto"].dropna()
        k_ok = int(dirig.sum())
        p_bin = stats.binomtest(k_ok, len(dirig), 0.5, alternative="greater").pvalue if len(dirig) else np.nan
        rho = stats.spearmanr(g["u_menos_d"], g["rendimiento"])[0] if g["u_menos_d"].nunique() > 1 else np.nan
        p_num[nombre_p] = p_bin
        filas_t.append({"Periodo": nombre_p, "Pares": len(g), "LAP medio": f"{g['lap'].mean():.3f}",
                        "Pares con LAP ≥ 0,6": _pct((g["lap"] >= 0.6).mean()),
                        "Pares con dirección": len(dirig), "Acierto direccional": _pct(dirig.mean()) if len(dirig) else "-",
                        "p binomial (> 50 %)": _p(p_bin), "Spearman (U − D, rendimiento)": f"{rho:+.2f}" if not np.isnan(rho) else "-"})
    tabla = pd.DataFrame(filas_t)
    _grafico_lap(res, carpeta / "lap_por_mes.png", periodo[0])
    L = ["# ¿Recuerda el modelo cómo se movieron tus valores?\n",
         f"Modelo: {args.modelo} · valores: {', '.join(precios)} · {args.k} repeticiones por pregunta (temperatura 1) · "
         f"control {c0:%d/%m/%Y}–{c1:%d/%m/%Y} · periodo en vivo {periodo[0]:%d/%m/%Y}–{periodo[1]:%d/%m/%Y}\n",
         "Pregunta (sin datos): si el cierre de ese valor ese día subió o bajó frente al anterior, o «unknown». LAP = "
         "proporción de respuestas que no son «unknown» (Gao, Jiang y Yan leen probabilidades; aquí se estiman repitiendo "
         "la pregunta). Acierto direccional = la mayoría de respuestas coincide con el signo real.\n",
         _tabla_md(tabla), "\n![LAP por mes](lap_por_mes.png)\n", "## Conclusión\n"]
    vivo = res[res["periodo"] == "Periodo en vivo"]
    ctrl = res[res["periodo"] != "Periodo en vivo"]
    fila_v = next((f for f in filas_t if f["Periodo"] == "Periodo en vivo"), None)
    if fila_v:
        pv = p_num.get("Periodo en vivo", np.nan)
        limpio = vivo["lap"].mean() < 0.05 or np.isnan(pv) or pv >= 0.05
        L.append(("En tu periodo en vivo el modelo no muestra memoria de los movimientos (LAP medio "
                  f"{vivo['lap'].mean():.3f}, acierto no distinto del azar): la evaluación en vivo está libre de anticipación "
                  "paramétrica." if limpio else
                  f"Atención: en el periodo en vivo el modelo contesta con dirección (LAP medio {vivo['lap'].mean():.3f}) y "
                  "acierta más que el azar. Revisa que la fecha de corte del modelo sea anterior al periodo."))
    if len(ctrl):
        L.append(f"\nEn el periodo de control, LAP medio {ctrl['lap'].mean():.3f}: " +
                 ("el modelo sí dice recordar movimientos anteriores a su corte, por lo que cualquier backtest en esas fechas "
                  "estaría contaminado." if ctrl["lap"].mean() >= 0.05 else
                  "tampoco dice recordar movimientos concretos. Eso no prueba que un backtest sea limpio: la memoria puede "
                  "actuar sin que el modelo la declare (FinCAD, Look-Ahead-Bench)."))
    (carpeta / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (carpeta / "estado.json").write_text(json.dumps({
        "modelo": args.modelo, "lap_vivo": float(vivo["lap"].mean()) if len(vivo) else None,
        "p_vivo": None if not fila_v or np.isnan(p_num.get("Periodo en vivo", np.nan)) else float(p_num["Periodo en vivo"]),
        "limpio": bool(limpio) if fila_v else None,
        "lap_control": float(ctrl["lap"].mean()) if len(ctrl) else None}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(_tabla_md(tabla))
    print(f"Informe en {carpeta / 'informe.md'}")


def _grafico_lap(res: pd.DataFrame, ruta: Path, inicio_vivo: pd.Timestamp) -> None:
    g = res.assign(mes=res["fecha"].dt.to_period("M").dt.to_timestamp()).groupby(["mes", "periodo"])["lap"].mean().reset_index()
    if g.empty:
        return
    fig, ax = plt.subplots(figsize=(9, 3.8), dpi=110)
    _estilo(ax)
    for i, (p, x) in enumerate(g.groupby("periodo", sort=False)):
        ax.bar(x["mes"], x["lap"], width=20, color=SERIES[i], label=p, edgecolor="white", linewidth=1)
    ax.axvline(inicio_vivo, color="#9c9c9c", lw=1, ls=(0, (4, 3)))
    ax.set_ylim(0, 1)
    ax.text(inicio_vivo, 0.97, " inicio en vivo", color=TINTA2, fontsize=8, va="top", ha="left")
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_ylabel("LAP medio (respuestas con dirección)", color=TINTA2, fontsize=9)
    ax.legend(frameon=False, fontsize=8, labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description="Control del sesgo de anticipación del TFG")
    ap.add_argument("--carpeta", default="control_anticipacion")
    ap.add_argument("--csv", help="carpeta con VALOR.csv en vez de yfinance")
    ap.add_argument("--semilla", type=int, default=42)
    sub = ap.add_subparsers(dest="paso", required=True)
    r = sub.add_parser("registro")
    r.add_argument("--logs", default="~/.tradingagents/logs")
    r.add_argument("--inicio", help="inicio del periodo en vivo (por defecto, la primera ejecución)")
    r.add_argument("--cortes", help='fecha de corte de entrenamiento por modelo, p. ej. "claude-haiku-5-5=2026-06-30,claude-sonnet-5-5=2026-06-30" '
                   '(datos de entrenamiento hasta agosto de 2025 según Anthropic)')
    r.add_argument("--telegram", help="result.json de la exportación de Telegram Desktop")
    r.add_argument("--evidencias", help="CSV valor,fecha,marca_temporal con otras pruebas (Telegram, consola)")
    m = sub.add_parser("memoria_modelo")
    m.add_argument("--modelo", required=True, help="el mismo identificador que usan tus agentes")
    m.add_argument("--casos", default="desacuerdo_analistas/casos.csv")
    m.add_argument("--logs", help="si no hay casos.csv, carpeta de logs de TradingAgents")
    m.add_argument("--valores", help="tickers separados por comas (si no usas --casos)")
    m.add_argument("--inicio")
    m.add_argument("--fin")
    m.add_argument("--control", required=True, help="periodo anterior al corte del modelo: AAAA-MM-DD:AAAA-MM-DD")
    m.add_argument("--nombres", help='nombres distintos de los de comun/universo.py: "QNC=Quantum eMotion"')
    m.add_argument("--n", type=int, default=60, help="pares (valor, día) por periodo")
    m.add_argument("--k", type=int, default=5, help="repeticiones de cada pregunta")
    m.add_argument("--max-llamadas", type=int, default=2000)
    args = ap.parse_args()
    {"registro": registro, "memoria_modelo": memoria_modelo}[args.paso](args)


if __name__ == "__main__":
    main()
