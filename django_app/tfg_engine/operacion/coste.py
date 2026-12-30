"""
Operación: el gasto de la API y el de Azure. Una sola forma: todo sale de api_key.coste.

  · Con los registros de llamadas a mano (los datos de prueba; los reales desde el 01/02/2027): api_key.coste.resumen y
    api_key.coste.ejecuciones sobre la copia local, con la configuración fijada (precios y topes).
  · Con los datos reales en enero, los registros de llamadas están en sombra (llevan los informes completos): el gasto
    sale del resumen que calcula api_key.coste.resumen en la VM cada noche (intercambio/estado/fo/gasto_api.json), uno
    por día con las versiones que han pasado por las sincronizaciones.

El coste de corte por análisis (≈ 0,164 $) es el mayor con el que la rutina de enero cabe en el tope del mes según la
regla del §7 (api_key.coste.plan_pruebas, «cabe_la_rutina»): se busca con esa función, no se repite la cuenta.
"""

from __future__ import annotations

import calendar
import json
import os
from collections import defaultdict
from datetime import date
from pathlib import Path

from api_key import coste as api_coste
from tfg_engine.datos import lector as L
from tfg_engine.datos import rutas

DIAS_RUTINA_ENERO, VALORES = 21, 10


def api(raiz: Path) -> dict | None:
    """El último resumen del gasto que dejó la VM (gasto_api.json)."""
    return L.leer_json(raiz, "gasto_api")


def azure(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "gasto_azure")


def configuracion() -> dict[str, str]:
    """La configuración fijada de los agentes (precios y topes): api_key/configuracion_agentes.env."""
    return api_coste.leer_config(api_coste.CONFIG)


def corte(tope_mes: float | None = None, dias: int = DIAS_RUTINA_ENERO, valores: int = VALORES) -> float:
    """El mayor coste medio por análisis con el que cabe la rutina del mes (regla del §7, api_key.coste)."""
    tope = float(tope_mes if tope_mes is not None else configuracion().get("TFG_TOPE_MENSUAL_USD") or 35)
    lo, hi = 0.0, tope
    for _ in range(40):
        medio = (lo + hi) / 2
        if api_coste.plan_pruebas(medio, tope, dias, valores)["cabe_la_rutina"]:
            lo = medio
        else:
            hi = medio
    return lo


def _ruta_para_config(p: Path) -> str:
    """api_key.coste separa las raíces con «:» (rutas de Linux): en Windows, la ruta va relativa a la carpeta actual
    para que no lleve la letra de la unidad."""
    texto = str(p)
    if ":" in texto:
        texto = os.path.relpath(p)
    return texto


def _fin_de_mes(mes: str) -> date:
    a, m = int(mes[:4]), int(mes[5:7])
    return date(a, m, calendar.monthrange(a, m)[1])


def de_llamadas(raiz: Path, mes: str) -> dict:
    """El gasto de un mes (AAAA-MM) con los registros de llamadas de la copia (api_key.coste). Lanza
    lector.ErrorSombra con los datos reales antes del 01/02/2027."""
    carpeta = L.base(raiz, "llamadas_api")
    fijada = dict(configuracion())
    fijada["TFG_RAICES_LLAMADAS"] = _ruta_para_config(carpeta)
    fijada.pop("TRADINGAGENTS_CALL_LOG_DIR", None)
    fijada["TFG_RAIZ_PRUEBAS"] = _ruta_para_config(Path(raiz) / "fo" / "pruebas_modelo")
    inicio, fin = date.fromisoformat(f"{mes}-01"), _fin_de_mes(mes)
    precios = api_coste.leer_precios(fijada.get("TFG_PRECIOS_USD_MTOK", ""))
    filas = api_coste.ejecuciones(api_coste.raices_de(fijada), inicio, fin, precios, fijada.get("TFG_RAIZ_PRUEBAS"))
    dias = sorted({f["fecha"] for f in filas})
    ultimo = date.fromisoformat(dias[-1]) if dias else fin
    resumen = api_coste.resumen(fijada, ultimo)
    rutina, pruebas = defaultdict(float), defaultdict(float)
    for f in filas:
        (pruebas if f["prueba"] else rutina)[f["fecha"]] += f["coste_usd"]
    return {"origen": "llamadas", "mes": mes, "dias": dias, "rutina": [round(rutina[d], 4) for d in dias],
            "pruebas": [round(pruebas[d], 4) for d in dias], "resumen": resumen,
            "ejecuciones": len([f for f in filas if f["ticker"]])}


def de_resumenes(raiz: Path, mes: str, versiones: list[bytes] | None = None) -> dict:
    """El gasto de un mes con los resúmenes que dejó la VM cada noche (gasto_api.json): el último de cada día. Con la
    copia real, `versiones` trae los de días anteriores (sincronizar.versiones_de); si no, solo el actual."""
    actuales = versiones if versiones is not None else []
    if not actuales:
        p = L.ruta(raiz, "gasto_api")
        actuales = [p.read_bytes()] if p.is_file() else []
    por_dia: dict[str, dict] = {}
    for datos in actuales:
        try:
            r = json.loads(datos.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        f = str(r.get("fecha", ""))
        if f.startswith(mes) and (f not in por_dia or por_dia[f].get("momento_utc", "") <= r.get("momento_utc", "")):
            por_dia[f] = r
    dias = sorted(por_dia)
    return {"origen": "resumenes", "mes": mes, "dias": dias,
            "rutina": [float(por_dia[d].get("gasto_dia_rutina_usd") or 0) for d in dias],
            "pruebas": [float(por_dia[d].get("gasto_dia_pruebas_usd") or 0) for d in dias],
            "acumulado_vm": [float(por_dia[d].get("gasto_mes_usd") or 0) for d in dias],
            "resumen": por_dia[dias[-1]] if dias else None,
            "ejecuciones": (por_dia[dias[-1]].get("ejecuciones_mes") if dias else 0)}


def meses_con_gasto(raiz: Path, versiones: list[bytes] | None = None) -> list[str]:
    """Los meses con gasto que se puede enseñar: los de los registros de llamadas si se pueden abrir; si no, los de
    los resúmenes."""
    try:
        carpeta = L.base(raiz, "llamadas_api")
        meses = {p.name[:7] for p in carpeta.iterdir() if p.is_dir() and len(p.name) == 10} if carpeta.is_dir() else set()
        if meses:
            return sorted(meses)
    except L.ErrorSombra:
        pass
    datos = versiones or ([L.ruta(raiz, "gasto_api").read_bytes()] if L.ruta(raiz, "gasto_api").is_file() else [])
    out = set()
    for d in datos:
        try:
            out.add(str(json.loads(d.decode("utf-8")).get("fecha", ""))[:7])
        except (ValueError, UnicodeDecodeError):
            continue
    return sorted(m for m in out if m)


def gasto_api(raiz: Path, mes: str, versiones: list[bytes] | None = None) -> dict:
    """El gasto del mes por la mejor vía que se pueda abrir (llamadas; si están en sombra, resúmenes), con los topes
    de la configuración fijada y el acumulado del mes día a día."""
    try:
        datos = de_llamadas(raiz, mes)
    except L.ErrorSombra:
        datos = de_resumenes(raiz, mes, versiones)
    fijada = configuracion()
    acumulado, total = [], 0.0
    for r, p in zip(datos["rutina"], datos["pruebas"]):
        total += r + p
        acumulado.append(round(total, 4))
    datos["acumulado"] = datos.get("acumulado_vm") or acumulado
    datos["topes"] = {"dia_rutina": float(fijada.get("TFG_TOPE_DIARIO_USD") or 0),
                      "dia_pruebas": float(fijada.get("TFG_TOPE_DIARIO_PRUEBAS_USD") or 0),
                      "mes": float(fijada.get("TFG_TOPE_MENSUAL_USD") or 0)}
    datos["fin_de_mes"] = _fin_de_mes(mes).isoformat()
    datos["corte"] = corte(datos["topes"]["mes"] or None)
    return datos


def es_copia_real_actual(raiz: Path) -> bool:
    """¿Es la copia real de ahora (no una sincronización anterior ni los datos de prueba)? Solo esa tiene versiones."""
    return Path(raiz).resolve() == rutas.RESPALDO_LOCAL.resolve()
