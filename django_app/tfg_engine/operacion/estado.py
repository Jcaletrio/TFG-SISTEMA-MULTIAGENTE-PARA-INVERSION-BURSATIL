"""
Operación: las rutinas de cada ventana de la VM (qué pasos fueron bien, pararon o fallaron), el diario que bajó la VM,
la copia de seguridad, los avisos de Telegram, el PDF de cada mañana y la sesión de Trade Republic de cada día. Todo
visible siempre.

La cuadrícula ventana × paso usa los nombres legibles de n8n_telegram/avisos.py (NOMBRES_PASO). La hora de cada paso
sale del estado que escribe maquina_virtual/bin/rutina.sh: la hora de inicio de la ventana más lo que duraron los pasos
anteriores, con las esperas de rutina.sh: por la noche, la segunda comprobación de la sesión (si hace falta) no empieza
antes de las 23:00 y la lectura de Trade Republic no empieza antes de las 23:05, tras su cierre; por la mañana, el PDF
no sale antes de las 08:00 (desde el 30/12/2026; antes, la mañana esperaba a las 07:55 para leer la cartera).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from n8n_telegram.avisos import NOMBRES_PASO
from tfg_engine.datos import lector as L

ZONA = ZoneInfo("Europe/Madrid")
NOMBRE_VENTANA = {"noche": "noche", "manana": "mañana", "mensual": "mensual"}
TONO = {"bien": "bien", "parada": "aviso", "omitido": "omitido", "sin_tiempo": "grave", "fallo": "critico"}
PALABRA = {"bien": "bien", "parada": "parada", "omitido": "omitido", "sin_tiempo": "sin tiempo", "fallo": "falló"}
# (ventana, paso, vez) → hora de Madrid antes de la que rutina.sh no lo empieza (esperar_hasta)
ESPERAS = {("noche", "tfg-bo-tr-estado", 2): (23, 0), ("noche", "tfg-bo-tr", 1): (23, 5),
           ("manana", "tfg-tg-pdf", 1): (8, 0)}
CON_FECHA = ("tfg-bo-consenso@", "tfg-tg-pdf@")      # unidades con la fecha de los agentes en el nombre


def rutinas(raiz: Path) -> list[dict]:
    """Todas las rutinas, de la más antigua a la más reciente por su hora de inicio."""
    filas = [L.json_de(p) for p in L.archivos(raiz, "rutina")]
    return sorted((f for f in filas if isinstance(f, dict)), key=lambda f: f.get("inicio_utc", ""))


def ultima_rutina(raiz: Path) -> dict | None:
    lista = rutinas(raiz)
    return lista[-1] if lista else None


def diario(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "diario_estado")


def respaldo(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "respaldo_estado")


def avisos(raiz: Path) -> dict | None:
    return L.leer_json(raiz, "avisos")


def pdfs(raiz: Path) -> dict[str, Path]:
    """PDF de cada sesión (el que llega a las 08:00 de ese día): fecha de las decisiones → ruta."""
    out = {f: pdf(raiz, f) for f in L.valores_de(raiz, "pdf_diario", "fecha")}
    return {f: p for f, p in out.items() if p is not None}


def pdf(raiz: Path, fecha: str) -> Path | None:
    """El PDF de una noche, si existe (la fecha ya validada por quien llama). Desde el 31/12/2026 se llama con el día
    para el que valen las recomendaciones (pdf_diario.nombre_pdf); los de antes, con la noche: valen los dos."""
    from n8n_telegram.pdf_diario import nombre_pdf

    carpeta = L.ruta(raiz, "pdf_diario", fecha=fecha, sesion="x").parent
    for nombre in (nombre_pdf(fecha), f"recomendaciones_{fecha}.pdf"):
        if (carpeta / nombre).is_file():
            return carpeta / nombre
    return None


# Pasos de rutina.sh que avisos.py no nombra (avisos.py está sellado): sus nombres legibles, solo para la aplicación.
NOMBRES_EXTRA = {
    "tfg-tg-sesion": "aviso de la sesión de Trade Republic",
    "tfg-tg-avisos": "avisos al móvil",
}


def nombre_paso(unidad: str, vez: int = 1) -> str:
    base = unidad.split("@")[0]
    nombre = NOMBRES_PASO.get(base) or NOMBRES_EXTRA.get(base, base)
    return nombre + (" (otra vez, a las 23:00)" if vez > 1 else "")


def _pasos(r: dict) -> list[dict]:
    """Los pasos de una rutina con su hora de inicio (Madrid) y su clave (la unidad sin la instancia de la fecha)."""
    try:
        t = datetime.fromisoformat(str(r.get("inicio_utc")).replace("Z", "+00:00")).astimezone(ZONA)
    except ValueError:
        t = None
    vistos: dict[str, int] = {}
    out = []
    for p in r.get("pasos", []):
        unidad = str(p.get("unidad", "?"))
        base = unidad.split("@")[0] if unidad.startswith(CON_FECHA) else unidad
        vistos[base] = vistos.get(base, 0) + 1
        vez = vistos[base]
        espera = ESPERAS.get((r.get("ventana"), base, vez))
        if t is not None and espera is not None:
            t = max(t, t.replace(hour=espera[0], minute=espera[1], second=0))
        resultado = str(p.get("resultado", ""))
        out.append({"clave": base if vez == 1 else f"{base}#{vez}", "unidad": unidad, "nombre": nombre_paso(base, vez),
                    "resultado": resultado, "palabra": PALABRA.get(resultado, resultado),
                    "tono": TONO.get(resultado, "critico"), "codigo": p.get("codigo"),
                    "segundos": int(p.get("segundos") or 0), "hora": t.strftime("%H:%M") if t else ""})
        if t is not None:
            t = t + timedelta(seconds=int(p.get("segundos") or 0))
    return out


def dia_de_la_ventana(r: dict) -> str:
    """El día (AAAA-MM-DD, Madrid) en que corrió la ventana. La «fecha» de rutina.sh es la de los agentes: en la mañana,
    la de la noche anterior; para enseñar cuándo corrió se usa la hora de inicio."""
    try:
        return datetime.fromisoformat(str(r["inicio_utc"]).replace("Z", "+00:00")).astimezone(ZONA).strftime("%Y-%m-%d")
    except (KeyError, ValueError):
        return str(r.get("fecha", ""))


def cuadricula(raiz: Path, ventanas: list[dict]) -> dict:
    """Cuadrícula paso × ventana: una columna por rutina (en el orden dado) y una fila por paso, en el orden en que
    corren; None donde ese paso no es de esa ventana."""
    columnas, filas, orden = [], {}, []
    for r in ventanas:
        pasos = _pasos(r)
        inicio = pasos[0]["hora"] if pasos else ""
        fecha, corrio = str(r.get("fecha", "")), dia_de_la_ventana(r)
        columnas.append({"ventana": r.get("ventana"), "nombre": NOMBRE_VENTANA.get(r.get("ventana"), r.get("ventana")),
                         "fecha": fecha, "dia": f"{corrio[8:10]}/{corrio[5:7]}" if len(corrio) == 10 else corrio,
                         "inicio": inicio, "fallos": sum(p["tono"] in ("critico", "grave") for p in pasos)})
        for p in pasos:
            if p["clave"] not in filas:
                filas[p["clave"]] = {"clave": p["clave"], "nombre": p["nombre"], "celdas": {}}
                orden.append(p["clave"])
            filas[p["clave"]]["celdas"][len(columnas) - 1] = p
    return {"columnas": columnas,
            "filas": [{**filas[k], "celdas": [filas[k]["celdas"].get(i) for i in range(len(columnas))]}
                      for k in orden]}


def ultimas(raiz: Path, n: int = 7) -> dict:
    return cuadricula(raiz, rutinas(raiz)[-n:])


def del_mes(raiz: Path, mes: str, ventana: str) -> dict:
    """La cuadrícula de un mes (AAAA-MM) y un tipo de ventana (noche, manana o mensual)."""
    return cuadricula(raiz, [r for r in rutinas(raiz) if str(r.get("fecha", "")).startswith(mes)
                             and r.get("ventana") == ventana])


def meses(raiz: Path) -> list[str]:
    return sorted({str(r.get("fecha", ""))[:7] for r in rutinas(raiz) if r.get("fecha")})


def sesiones_tr(versiones: list[bytes]) -> list[dict]:
    """La sesión de Trade Republic que vio la VM cada día (de las versiones de tr_sesion.json que han pasado por las
    sincronizaciones): una fila por día con la última lectura de ese día."""
    por_dia: dict[str, dict] = {}
    for datos in versiones:
        try:
            s = json.loads(datos.decode("utf-8"))
            momento = datetime.fromisoformat(s["momento_utc"].replace("Z", "+00:00")).astimezone(ZONA)
        except (ValueError, KeyError, UnicodeDecodeError, AttributeError):
            continue
        hasta = s.get("utilizable_hasta_utc")
        try:
            hasta_l = datetime.fromisoformat(hasta.replace("Z", "+00:00")).astimezone(ZONA) if hasta else None
        except ValueError:
            hasta_l = None
        dia = momento.strftime("%Y-%m-%d")
        if dia not in por_dia or por_dia[dia]["momento"] < momento:
            por_dia[dia] = {"dia": dia, "momento": momento, "estado": s.get("estado", ""), "hasta": hasta_l,
                            "minutos": s.get("minutos_restantes")}
    return [por_dia[d] for d in sorted(por_dia)]


def proxima_ventana(momento: datetime) -> dict:
    """La próxima ventana de la VM desde `momento` (el horario de CLAUDE.md y del temporizador tfg-rutina): noche de
    22:30 a 23:30 de lunes a viernes, mañana de 07:45 a 08:30 de lunes a viernes y el día 1 de 09:00 a 13:30. Si una
    ventana está en marcha, esa. Devuelve el nombre, el inicio, el fin y si está en marcha."""
    local = momento.astimezone(ZONA)
    candidatas = []
    for k in range(0, 9):
        dia = (local + timedelta(days=k)).date()
        def hora(h, m):
            return datetime(dia.year, dia.month, dia.day, h, m, tzinfo=ZONA)
        if dia.day == 1:
            candidatas.append(("día 1", hora(9, 0), hora(13, 30)))
        if dia.weekday() in (0, 1, 2, 3, 4):                      # lunes a viernes (el PDF del día)
            candidatas.append(("mañana", hora(7, 45), hora(8, 30)))
        if dia.weekday() in (0, 1, 2, 3, 4):                      # lunes a viernes
            candidatas.append(("noche", hora(22, 30), hora(23, 30)))
    for nombre, inicio, fin in sorted(candidatas, key=lambda c: c[1]):
        if fin > local:
            return {"nombre": nombre, "inicio": inicio, "fin": fin, "en_marcha": inicio <= local}
    return {"nombre": "", "inicio": None, "fin": None, "en_marcha": False}


def falta(momento: datetime, hasta: datetime | None) -> str:
    """«dentro de 3 h 12 min» (o «en marcha»)."""
    if hasta is None:
        return ""
    segundos = int((hasta - momento).total_seconds())
    if segundos <= 0:
        return "en marcha"
    h, m = divmod(segundos // 60, 60)
    if h >= 24:
        return f"dentro de {h // 24} d {h % 24} h"
    return f"dentro de {h} h {m:02d} min" if h else f"dentro de {m} min"
