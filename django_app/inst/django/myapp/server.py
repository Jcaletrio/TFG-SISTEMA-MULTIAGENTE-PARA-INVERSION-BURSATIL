"""
Vistas de las 14 pestañas del programa (sección 6 de docs/PROMPT_DJANGO_APP.md). Cada vista es corta: pide a tfg_engine
lo que necesita pasando la raíz del modo de la sesión (ui.raiz) y lo da a la plantilla; ninguna lee archivos por su
cuenta ni calcula una métrica (eso es de tfg.comun y api_key, a través de tfg_engine).

Las pestañas de «Resultados del estudio» llevan @visible_desde: con los datos reales y antes del 01/02/2027 devuelven
el panel bloqueado sin ejecutarse. Las de sombra parcial (Recomendaciones, Cartera real, Validación y Auditoría)
enseñan su parte de enero y bloquean la de febrero con ui.en_sombra; si algo en sombra se pidiera igualmente, el
lector lanza ErrorSombra y la vista enseña el candado (_abrir).

Fase 5: Inicio, Recomendaciones, Mi diario, Cartera real, Operación y costes y la parte de enero de Validación y
Auditoría, en los dos modos. Fase 6: las pestañas de febrero.
"""

from __future__ import annotations

import logging
import random
import re

from django.conf import settings
from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.template.loader import select_template
from django.views.decorators.http import require_POST

from tfg.comun.universo import NOMBRES, VALORES
from tfg_engine.back_office import cartera as bo_cartera
from tfg_engine.back_office import conciliacion as bo_conciliacion
from tfg_engine.back_office import diario as bo_diario
from tfg_engine.datos import lector, rutas, sincronizar
from tfg_engine.datos.modo import PRUEBA, REAL
from tfg_engine.front_office import recomendaciones as fo_rec
from tfg_engine.graficos import figuras, tema
from tfg_engine.lod2 import gobierno as lod2
from tfg_engine.lod3 import auditoria as lod3
from tfg_engine.operacion import coste as op_coste
from tfg_engine.operacion import estado as op_estado

from . import ui
from .ui import visible_desde

registro = logging.getLogger("myapp")
FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MES = re.compile(r"^\d{4}-\d{2}$")


def _pestana(request, slug: str, contexto: dict | None = None):
    pestana = ui.POR_SLUG[slug]
    plantilla = select_template([f"myapp/pestanas/{slug}.html", "myapp/pestanas/pestana.html"])
    datos = {"pestana": pestana, "parte_bloqueada": pestana.sombra == ui.PARCIAL and ui.en_sombra(request)}
    datos.update(contexto or {})
    return render(request, plantilla.template.name, datos)


def _abrir(funcion, *args, defecto=None, **kwargs):
    """Llama a un lector: si lo pedido está en sombra (ErrorSombra) o el archivo no se puede leer, devuelve `defecto`
    y la plantilla enseña el candado o el estado vacío; el error de lectura se anota en el registro, sin datos."""
    try:
        return funcion(*args, **kwargs)
    except lector.ErrorSombra:
        return defecto
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
        registro.warning("No se ha podido leer (%s.%s): %s", getattr(funcion, "__module__", "?"),
                         getattr(funcion, "__name__", "?"), type(e).__name__)
        return defecto


def _prueba(request) -> bool:
    return ui.modo_de(request) == PRUEBA


def _fig(request, figura, serie_temporal: bool = False) -> dict:
    return tema.figura_json(figura, prueba=_prueba(request), serie_temporal=serie_temporal)


def _parametro(request, nombre: str, validos, defecto):
    valor = request.GET.get(nombre, "")
    return valor if valor in validos else defecto


def _fichas_del_dia(raiz, dia: dict | None) -> list[dict]:
    """Las 10 fichas de la noche, en el orden del universo, con el cambio frente a la noche anterior."""
    if not dia:
        return []
    antes = fo_rec.anterior(raiz, dia["fecha"])
    previos = {r.get("valor"): r.get("rating") for r in (_abrir(fo_rec.recomendaciones, raiz, antes, defecto=[]) if antes else [])}
    por_valor = {r.get("valor"): r for r in dia["recomendaciones"]}
    filas = []
    for v in VALORES:
        r = por_valor.get(v)
        rating = r.get("rating") if r else None
        filas.append({"valor": v, "nombre": NOMBRES[v], "rating": rating,
                      "cambio": fo_rec.cambio(rating, previos.get(v)),
                      "conviccion": (r or {}).get("campos", {}).get("Conviction", "") if r else "",
                      "niveles": fo_rec.niveles(r) if r else {}})
    return filas


def _versiones(request, nombre: str) -> list[bytes] | None:
    """Las versiones de un archivo de la copia real que han pasado por las sincronizaciones (solo con la copia real de
    ahora). Con los datos de prueba, nunca: no se abre nada de datos_locales."""
    raiz = ui.raiz(request)
    if ui.modo_de(request) != REAL or not op_coste.es_copia_real_actual(raiz):
        return None
    return _abrir(sincronizar.versiones_de, nombre, defecto=None)


def _progreso(valor, tope) -> dict:
    """Para la barra de las tarjetas: ancho (0–100 % del tope) y tono (bien por debajo del 80 %, aviso hasta el tope,
    crítico al pasarlo). Las marcas del 80 % y del tope están en la plantilla."""
    try:
        x = float(valor) / float(tope)
    except (TypeError, ValueError, ZeroDivisionError):
        return {"progreso": None, "pct": 0, "tono": "bien"}
    return {"progreso": x, "pct": round(min(max(x, 0.0), 1.0) * 100),
            "tono": "bien" if x < 0.8 else ("aviso" if x < 1 else "critico")}


def _hora_local(iso: str | None):
    """Una hora UTC en ISO → datetime de Madrid (o None)."""
    from datetime import datetime

    if not iso:
        return None
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(op_estado.ZONA)
    except ValueError:
        return None


# Estados que escribe `tr_lectura.py estado` (estado_sesion y sus salidas de error) → (tono del chip, texto)
_ESTADOS_SESION_VM = {
    "ok": ("bien", "Válida"),
    "aviso": ("aviso", "Caduca antes de la próxima lectura"),
    "desconocida": ("aviso", "Caducidad desconocida"),
    "caducada": ("critico", "Caducada"),
    "sin_sesion": ("critico", "Sin sesión"),
    "error": ("critico", "No se pudo leer"),
}


def _chip_sesion_vm(sesion: dict | None) -> dict:
    """El chip de la sesión de Trade Republic que usa la VM: tono y texto según tr_sesion.json."""
    estado = (sesion or {}).get("estado")
    if not estado:
        return {"tono": "aviso", "texto": "Sin datos"}
    tono, texto = _ESTADOS_SESION_VM.get(estado, ("aviso", str(estado).replace("_", " ").capitalize()))
    return {"tono": tono, "texto": texto}


def _mes_de(fecha: str | None) -> str:
    return (fecha or ui.ahora().astimezone(op_estado.ZONA).strftime("%Y-%m-%d"))[:7]


# ── Día a día ───────────────────────────────────────────────────────────────────────────────────────────────────
def inicio(request):
    raiz, momento = ui.raiz(request), ui.ahora()
    dia = _abrir(fo_rec.dia, raiz)
    agentes = (dia or {}).get("agentes") or {}
    con_decision = len(agentes.get("con_decision") or []) if agentes else len((dia or {}).get("recomendaciones") or [])
    parada = _abrir(lod2.parada, raiz) or {}
    sesion = _abrir(bo_cartera.sesion_tr, raiz) or {}
    ventana = op_estado.proxima_ventana(momento)
    mes = _mes_de((dia or {}).get("fecha"))
    gasto = _abrir(op_coste.gasto_api, raiz, mes, _versiones(request, "intercambio/estado/fo/gasto_api.json"))
    gastado = (gasto or {}).get("acumulado", [0])[-1] if (gasto or {}).get("acumulado") else 0.0
    tope_mes = ((gasto or {}).get("topes") or {}).get("mes") or 35.0
    azure = _abrir(op_coste.azure, raiz) or {}
    eslabones = _abrir(lod3.eslabones, raiz, defecto=[]) or []
    ultimo = eslabones[-1] if eslabones else None
    cuadricula = _abrir(op_estado.ultimas, raiz, 7, defecto={"columnas": [], "filas": []})
    return _pestana(request, "inicio", {
        "dia": dia, "fichas": _fichas_del_dia(raiz, dia), "con_decision": con_decision,
        "fallidos": agentes.get("fallidos") or {},
        "pie_recs": f"Noche del {dia['fecha'][8:10]}/{dia['fecha'][5:7]}/{dia['fecha'][:4]}" if dia else "",
        "variacion_recs": (f"✕ {len(agentes.get('fallidos') or {})} valor(es) sin decisión"
                           if agentes.get("fallidos") else ""),
        "parada": parada, "parado": parada.get("parar") is True,
        "motivos_parada": parada.get("motivos") or [], "avisos_parada": parada.get("avisos") or [],
        "sesion_vm": sesion, "chip_sesion_vm": _chip_sesion_vm(sesion), "ventana": ventana, "falta": op_estado.falta(momento, ventana.get("inicio")),
        "sesion_vm_hasta": _hora_local(sesion.get("utilizable_hasta_utc")),
        "gasto": gasto, "gastado": gastado, "tope_mes": tope_mes, "barra_api": _progreso(gastado, tope_mes),
        "pie_api": f"Tope del mes: {ui.moneda(tope_mes, '$', 0)} · {mes[5:7]}/{mes[:4]}",
        "azure": azure,
        "barra_azure": _progreso(azure.get("gasto_mes"), azure.get("presupuesto_eur") or 12) if azure else None,
        "ultimo_eslabon": ultimo, "eslabones_bien": all(e["verifica"] for e in eslabones) if eslabones else None,
        "cuadricula": cuadricula,
    })


def recomendaciones(request):
    raiz = ui.raiz(request)
    fechas = _abrir(fo_rec.fechas, raiz, defecto=[]) or []
    fecha = _parametro(request, "fecha", fechas, fechas[-1] if fechas else None)
    valor = _parametro(request, "valor", VALORES, VALORES[0])
    dia = _abrir(fo_rec.dia, raiz, fecha) if fecha else None
    historial = _abrir(fo_rec.historial, raiz, defecto={}) or {}
    rec = next((r for r in (dia or {}).get("recomendaciones", []) if r.get("valor") == valor), None)
    graficos = {}
    if historial:
        graficos["mapa"] = _fig(request, figuras.mapa_ratings(list(historial), VALORES, NOMBRES, historial))
        graficos["escalones"] = _fig(request, figuras.escalones(list(historial),
                                                                  [historial[f].get(valor) for f in historial],
                                                                  NOMBRES[valor]))
    informe_bloqueado = ui.en_sombra(request)
    informe = None if informe_bloqueado or not fecha else _abrir(fo_rec.informe_completo, raiz, valor, fecha)
    pdf = op_estado.pdf(raiz, fecha) if fecha and _abrir(lector.comprobar, raiz, "pdf_diario") else None
    return _pestana(request, "recomendaciones", {
        "fechas": list(reversed(fechas)), "fecha": fecha, "valor": valor, "valores": VALORES, "nombres": NOMBRES,
        "dia": dia, "fichas": _fichas_del_dia(raiz, dia), "rec": rec,
        "ficha": fo_rec.ficha(rec) if rec else None, "niveles": fo_rec.niveles(rec) if rec else None,
        "nota": _abrir(fo_rec.nota_tesis, raiz, valor), "graficos": graficos,
        "informe": informe, "informe_bloqueado": informe_bloqueado, "hay_pdf": pdf is not None,
        "historial_tabla": [{"fecha": f, "rating": historial[f].get(valor)} for f in reversed(list(historial))],
    })


def pdf_recomendaciones(request, fecha: str):
    """El PDF de una noche (el mismo que llega por Telegram), para descargar."""
    if not FECHA.match(fecha) or ui.modo_de(request) not in (PRUEBA, REAL):
        raise Http404("No hay PDF de esa noche")
    raiz = ui.raiz(request)
    ruta = _abrir(op_estado.pdf, raiz, fecha)
    if ruta is None:
        raise Http404("No hay PDF de esa noche")
    sufijo = "_DATOS_DE_PRUEBA" if _prueba(request) else ""
    return FileResponse(open(ruta, "rb"), as_attachment=True, filename=f"recomendaciones_{fecha}{sufijo}.pdf",
                        content_type="application/pdf")


# ── Mi diario ───────────────────────────────────────────────────────────────────────────────────────────────────
def _carpeta_diario():
    return rutas.DIARIO_LOCAL


def _subidas() -> dict:
    from .models import SubidaDiario

    ultima = SubidaDiario.objects.first()
    return dict(ultima.huellas) if ultima else {}


def _pm_de_hoy(raiz) -> dict:
    """El rating del PM de la última noche de cada valor: el que se propone en el formulario de la decisión."""
    return {r.get("valor"): r.get("rating") for r in (_abrir(fo_rec.recomendaciones, raiz, defecto=[]) or [])}


def diario(request):
    raiz, prueba = ui.raiz(request), _prueba(request)
    carpeta = _carpeta_diario()
    pm = _pm_de_hoy(raiz)
    contexto = {
        "valores": [(v, NOMBRES[v]) for v in VALORES], "escala": bo_diario.ESCALA, "acciones": bo_diario.ACCIONES,
        "senales": bo_diario.SENALES, "pm": pm, "deshabilitado": prueba,
        "vista_previa": request.session.pop("diario_previa", None),
    }
    if prueba:
        contexto["tabla_decisiones"] = _abrir(bo_diario.decisiones, raiz)
        contexto["tabla_investing"] = _abrir(bo_diario.investing, raiz)
    else:
        contexto["estados"] = _abrir(bo_diario.estados, carpeta, raiz, _subidas(), defecto=[])
        contexto["tabla_decisiones"] = _abrir(bo_diario.locales, carpeta, "diario_decisiones.csv")
        contexto["tabla_investing"] = _abrir(bo_diario.locales, carpeta, "investing.csv")
        contexto["carpeta_diario"] = str(carpeta)
    for clave in ("tabla_decisiones", "tabla_investing"):
        tabla = contexto.get(clave)
        if tabla is not None:
            tabla = tabla.fillna("").astype(str).iloc[::-1]
            orden = [c for c in ("fecha", "hora") if c in tabla.columns]
            if orden:
                tabla = tabla.sort_values(orden, ascending=False, kind="stable")
            contexto[clave] = {"columnas": list(tabla.columns), "filas": tabla.values.tolist()}
    return _pestana(request, "diario", contexto)


def _campos_decision(post) -> dict:
    return {"valor": post.get("valor", ""), "decision": post.get("decision", ""), "pm": post.get("pm", ""),
            "accion": post.get("accion", ""), "motivo": post.get("motivo", "").strip()}


@require_POST
def diario_anotar(request):
    """Añadir una decisión o una señal de Investing en dos pasos: «Revisar» (comprueba con las reglas del diario sobre
    una copia temporal y enseña la fila que quedaría) y «Confirmar» (la añade al final del diario del portátil). Solo
    con los datos reales: con los de prueba no se escribe nada."""
    if _prueba(request) or ui.modo_de(request) != REAL:
        messages.error(request, "Con los datos de prueba el diario no se escribe: elige «Datos reales» para anotar.")
        return redirect("/pestana/diario/")
    carpeta = _carpeta_diario()
    tipo, paso = request.POST.get("tipo"), request.POST.get("paso")
    if tipo == "decision":
        c = _campos_decision(request.POST)
        if paso == "confirmar":
            bien, mensaje = bo_diario.anotar_decision(carpeta, c["valor"], c["decision"], c["pm"], c["accion"], c["motivo"])
        else:
            bien, mensaje, fila = bo_diario.probar_decision(carpeta, c["valor"], c["decision"], c["pm"], c["accion"],
                                                            c["motivo"])
            if bien:
                request.session["diario_previa"] = {"tipo": "decision", "campos": c, "fila": fila,
                                                    "cabeceras": ["fecha", "hora", "valor", "decision", "rating_pm",
                                                                  "accion", "motivo"]}
                return redirect("/pestana/diario/#confirmar")
    elif tipo == "investing":
        c = {"valor": request.POST.get("valor", ""), "senal": request.POST.get("senal", "")}
        if paso == "confirmar":
            bien, mensaje = bo_diario.anotar_investing(carpeta, c["valor"], c["senal"])
        else:
            bien, mensaje, fila = bo_diario.probar_investing(carpeta, c["valor"], c["senal"])
            if bien:
                request.session["diario_previa"] = {"tipo": "investing", "campos": c, "fila": fila,
                                                    "cabeceras": ["fecha", "valor", "horizonte", "senal"]}
                return redirect("/pestana/diario/#confirmar")
    else:
        raise Http404("Petición no válida")
    if bien:
        messages.success(request, "Anotado en tu diario del portátil. Súbelo a la VM cuando acabes.")
    else:
        messages.error(request, f"No se ha anotado: {mensaje}")
    return redirect("/pestana/diario/")


@require_POST
def diario_subir(request):
    """«Subir a la VM»: copia los dos archivos al contenedor «diario» (CLI de Azure con tu usuario)."""
    from .models import SubidaDiario

    if _prueba(request) or ui.modo_de(request) != REAL:
        messages.error(request, "Con los datos de prueba el diario no se sube.")
        return redirect("/pestana/diario/")
    carpeta = _carpeta_diario()
    try:
        cuenta = sincronizar.buscar_cuenta()
    except sincronizar.ErrorSincronizacion as e:
        messages.error(request, f"No se ha subido: {e}")
        return redirect("/pestana/diario/")
    bien, mensaje = bo_diario.subir(carpeta, cuenta)
    if bien:
        SubidaDiario.objects.create(fecha=ui.ahora(), huellas={n: bo_diario.huella(carpeta / n) for n in bo_diario.ARCHIVOS})
        messages.success(request, "Diario subido: la VM lo traerá al empezar su próxima ventana.")
    else:
        messages.error(request, f"No se ha subido: {mensaje}")
    return redirect("/pestana/diario/")


# ── Cartera real ────────────────────────────────────────────────────────────────────────────────────────────────
def cartera_real(request):
    raiz = ui.raiz(request)
    instantes = _abrir(bo_cartera.instantes, raiz, defecto=[]) or []
    instante = _parametro(request, "instante", instantes, instantes[-1] if instantes else None)
    pos = _abrir(bo_cartera.posiciones, raiz, instante) if instante else None
    graficos = {}
    if pos and pos.get("total"):
        filas = [f for f in pos["filas"] if f.get("peso") is not None]
        nombres = [f["nombre"] for f in filas] + (["Efectivo"] if pos.get("peso_efectivo") is not None else [])
        pesos = [f["peso"] for f in filas] + ([pos["peso_efectivo"]] if pos.get("peso_efectivo") is not None else [])
        graficos["pesos"] = _fig(request, figuras.pesos(nombres, pesos))
    exc = _abrir(bo_conciliacion.excepciones, raiz)
    if exc:
        exc = {**exc, "roturas": _con_nombres_de_rating(exc["roturas"]), "cruce": _con_nombres_de_rating(exc["cruce"])}
    pie_precio = (f"Al cierre del {pos['fecha_precio'][8:10]}/{pos['fecha_precio'][5:7]}" if pos and pos.get("fecha_precio")
                  else "Sin copia de precios: solo títulos y precio medio")
    return _pestana(request, "cartera-real", {
        "instantes": [(i, _etiqueta_instante(i)) for i in reversed(instantes)], "instante": instante, "pos": pos,
        "excepciones": exc, "graficos": graficos, "sesion_vm": _abrir(bo_cartera.sesion_tr, raiz),
        "pie_precio": pie_precio,
        "pie_efectivo": f"{ui.porcentaje(pos['peso_efectivo'])} del total" if pos and pos.get("peso_efectivo") is not None else "",
        "n_roturas": len(exc["roturas"]) if exc else 0,
        "pie_conciliacion": (f"{len(exc['cruce'])} sin pareja en el cruce con tu diario · lectura "
                             f"{_etiqueta_instante(exc['instante'])}") if exc and exc.get("instante") else "",
        "columnas_roturas": _columnas_con_datos((exc or {}).get("roturas")),
        "columnas_cruce": _columnas_con_datos((exc or {}).get("cruce")),
    })


def _columnas_con_datos(filas: list[dict] | None) -> list[str]:
    """Las columnas de una lista de filas, sin las que están vacías en todas."""
    if not filas:
        return []
    return [k for k in dict.fromkeys(k for f in filas for k in f) if any(str(f.get(k, "")).strip() for f in filas)]


def _con_nombres_de_rating(filas: list[dict]) -> list[dict]:
    """Las columnas de clase (SB, B, H, S, SS de tfg.comun.escala) con el nombre del rating."""
    from tfg.comun.escala import CINCO

    nombres = {codigo: nombre.capitalize() for nombre, codigo in CINCO.items()}
    return [{k: (nombres.get(v, v) if k.startswith("clase") else v) for k, v in f.items()} for f in filas]


def _etiqueta_instante(instante: str) -> str:
    """«2027-01-05_0636Z» (UTC) → «05/01/2027 07:36» (Madrid)."""
    from datetime import datetime, timezone

    try:
        dt = datetime.strptime(str(instante), "%Y-%m-%d_%H%MZ").replace(tzinfo=timezone.utc).astimezone(op_estado.ZONA)
    except ValueError:
        return str(instante)
    return f"{dt:%d/%m/%Y %H:%M}"


# ── Operación y costes ──────────────────────────────────────────────────────────────────────────────────────────
def operacion(request):
    raiz, prueba = ui.raiz(request), _prueba(request)
    versiones_gasto = _versiones(request, "intercambio/estado/fo/gasto_api.json")
    con_gasto = sorted(_abrir(op_coste.meses_con_gasto, raiz, versiones_gasto, defecto=[]) or [])
    meses = sorted(set(con_gasto) | set(_abrir(op_estado.meses, raiz, defecto=[]) or []))
    # Por defecto, el último mes con gasto de la API (el que tiene análisis); si no hay ninguno, el último con rutinas
    mes = _parametro(request, "mes", meses, (con_gasto or meses or [_mes_de(None)])[-1])
    gasto = _abrir(op_coste.gasto_api, raiz, mes, versiones_gasto)
    graficos = {}
    if gasto and gasto.get("dias"):
        topes = gasto["topes"]
        graficos["rutina"] = _fig(request, figuras.barras_con_tope(gasto["dias"], gasto["rutina"], topes["dia_rutina"],
                                                                   "Rutina", 0))
        if any(gasto["pruebas"]):
            graficos["pruebas"] = _fig(request, figuras.barras_con_tope(gasto["dias"], gasto["pruebas"],
                                                                        topes["dia_pruebas"], "Pruebas", 1))
        resumen = gasto.get("resumen") or {}
        graficos["acumulado"] = _fig(request, figuras.acumulado_mes(
            gasto["dias"], gasto["acumulado"], topes["mes"], gasto["fin_de_mes"], resumen.get("proyeccion_mes_usd")),
            serie_temporal=False)
    resumen = (gasto or {}).get("resumen") or {}
    medio = resumen.get("coste_medio_ejecucion_usd") if (gasto or {}).get("dias") else None
    if prueba:
        versiones_tr = None
        ruta_tr = _abrir(lector.ruta, raiz, "tr_sesion")
        actual = ruta_tr.read_bytes() if ruta_tr is not None and ruta_tr.is_file() else None
        sesiones = op_estado.sesiones_tr([actual] if actual else [])
        conexiones = []
    else:
        versiones_tr = _versiones(request, "intercambio/estado/bo/tr_sesion.json")
        if not versiones_tr:
            ruta_tr = _abrir(lector.ruta, raiz, "tr_sesion")
            versiones_tr = [ruta_tr.read_bytes()] if ruta_tr is not None and ruta_tr.is_file() else []
        sesiones = op_estado.sesiones_tr(versiones_tr)
        from .models import ConexionTR

        conexiones = list(ConexionTR.objects.filter(simulado=False)[:30])
    azure = _abrir(op_coste.azure, raiz) or {}
    return _pestana(request, "operacion", {
        "meses": list(reversed(meses)), "mes": mes, "gasto": gasto, "graficos": graficos, "resumen": resumen,
        "coste_medio": medio, "corte": (gasto or {}).get("corte"),
        "barra_corte": _progreso(medio, (gasto or {}).get("corte")) if medio else None,
        "barra_mes": _progreso(((gasto or {}).get("acumulado") or [0])[-1], ((gasto or {}).get("topes") or {}).get("mes")),
        "gastado": ((gasto or {}).get("acumulado") or [0])[-1],
        "azure": azure, "barra_azure": _progreso(azure.get("gasto_mes"), azure.get("presupuesto_eur") or 12) if azure else None,
        "noche": _abrir(op_estado.del_mes, raiz, mes, "noche", defecto={"columnas": [], "filas": []}),
        "manana": _abrir(op_estado.del_mes, raiz, mes, "manana", defecto={"columnas": [], "filas": []}),
        "mensual": _abrir(op_estado.del_mes, raiz, mes, "mensual", defecto={"columnas": [], "filas": []}),
        "respaldo": _filas_respaldo(_abrir(op_estado.respaldo, raiz)),
        "avisos_lista": _lista_avisos(_abrir(op_estado.avisos, raiz)),
        "sesiones": [{**s, "chip": _chip_sesion_vm(s)} for s in reversed(sesiones)], "conexiones": conexiones,
        "pie_mes": f"Tope del mes: {ui.moneda(((gasto or {}).get('topes') or {}).get('mes'), '$', 0)}",
        "pie_corte": (f"Corte: {ui.moneda((gasto or {}).get('corte'), '$', 3)} (regla del §7: con más, la rutina del mes "
                      "no cabe en el tope)") if (gasto or {}).get("corte") else "",
        "fuente_gasto": ("fo/.tradingagents/llamadas/ (api_key.coste)" if (gasto or {}).get("origen") == "llamadas"
                         else "intercambio/estado/fo/gasto_api.json"),
    })


def _filas_respaldo(r: dict | None) -> dict | None:
    """Lo que dice respaldo.json de la última copia a Blob, con etiquetas en español."""
    if not r:
        return None
    hora = _hora_local(r.get("momento_utc"))
    return {"Cuándo": f"{hora:%d/%m/%Y %H:%M}" if hora else "—", "Archivos subidos": r.get("subidos", "—"),
            "Sin cambios": r.get("sin_cambios", "—"), "Fallos": r.get("fallos", "—"),
            "MB subidos": ui.num_es(r.get("mb_subidos"), 1) if r.get("mb_subidos") is not None else "—"}


def _lista_avisos(avisos: dict | None, n: int = 12) -> list[str]:
    """Los últimos avisos que mandó la VM al móvil (avisos_enviados.json), en frases."""
    if not isinstance(avisos, dict):
        return []
    filas = []
    for clave in avisos:
        partes = str(clave).split(":")
        fecha = next((x for x in partes if FECHA.match(x)), "")
        dia = f"{fecha[8:10]}/{fecha[5:7]}" if fecha else ""
        if partes[0] == "rutina" and len(partes) >= 4:
            texto = f"{dia} · {op_estado.NOMBRE_VENTANA.get(partes[1], partes[1])} · falló «{op_estado.nombre_paso(partes[3])}»"
        elif partes[0] == "tr":
            texto = f"{dia} · sesión de Trade Republic: {partes[1] if len(partes) > 1 else ''}"
        else:
            texto = f"{dia} · {' '.join(p for p in partes if p != fecha)}"
        filas.append((fecha, texto))
    return [x for _, x in sorted(filas, reverse=True)[:n]]


# ── Resultados del estudio (en sombra con los datos reales hasta el 01/02/2027) ─────────────────────────────────
@visible_desde("rendimiento")
def rendimiento(request):
    return _pestana(request, "rendimiento")


@visible_desde("aciertos")
def aciertos(request):
    return _pestana(request, "aciertos")


@visible_desde("hipotesis")
def hipotesis(request):
    return _pestana(request, "hipotesis")


@visible_desde("fuentes")
def fuentes(request):
    return _pestana(request, "fuentes")


@visible_desde("riesgo")
def riesgo(request):
    return _pestana(request, "riesgo")


@visible_desde("limites")
def limites(request):
    return _pestana(request, "limites")


@visible_desde("modelos")
def modelos(request):
    return _pestana(request, "modelos")


# ── Gobierno ────────────────────────────────────────────────────────────────────────────────────────────────────
def validacion(request):
    """Parte de enero: la parada de la LoD2 (sin cifras), las comprobaciones de que lo que corre es lo validado, el
    seguimiento visible y el inventario de modelos. Los resultados de la validación, en febrero (fase 6)."""
    raiz = ui.raiz(request)
    parada = _abrir(lod2.parada, raiz) or {}
    return _pestana(request, "validacion", {
        "parada": parada, "parado": parada.get("parar") is True,
        "comprobaciones": list(reversed(_abrir(lod2.ultimas_comprobaciones, raiz, 15, defecto=[]) or [])),
        "paradas": (_abrir(lod2.paradas, raiz, defecto=[]) or [])[:31],
        "seguimiento": _abrir(lod2.seguimiento_visible, raiz),
        "modelos": _abrir(lod2.modelos, raiz, defecto=[]) or [],
        "inventario": _abrir(lod2.inventario, raiz) or {},
    })


def auditoria(request):
    """Parte de enero: la cadena de huellas de la LoD3, cada eslabón comprobado con la función de la VM. El informe de
    auditoría, en febrero (fase 6)."""
    raiz = ui.raiz(request)
    eslabones = _abrir(lod3.eslabones, raiz, defecto=[]) or []
    return _pestana(request, "auditoria", {
        "eslabones": [{**e, "momento_local": _hora_local(e.get("momento_utc"))} for e in reversed(eslabones)],
        "cabeza": _abrir(lod3.cabeza, raiz),
        "todos_bien": all(e["verifica"] for e in eslabones) if eslabones else None,
        "rotos": [e for e in eslabones if not e["verifica"]],
    })


VISTAS = {
    "inicio": inicio, "recomendaciones": recomendaciones, "diario": diario, "cartera-real": cartera_real,
    "operacion": operacion, "rendimiento": rendimiento, "aciertos": aciertos, "hipotesis": hipotesis,
    "fuentes": fuentes, "riesgo": riesgo, "limites": limites, "modelos": modelos, "validacion": validacion,
    "auditoria": auditoria,
}


def pestana(request, slug: str):
    vista = VISTAS.get(slug)
    if vista is None or slug == "inicio":
        raise Http404("Esa pestaña no existe")
    return vista(request)


# ── Galería de componentes (solo con --dev y en el modo de prueba) ──────────────────────────────────────────────
def componentes(request):
    """Los componentes de la sección 7 con datos de muestra aleatorios y neutros, marcados «DATOS DE PRUEBA»:
    para revisar el aspecto antes de tener los datos de prueba de la fase 4. No es una pestaña del programa."""
    if not settings.DEV or ui.modo_de(request) != PRUEBA:
        raise Http404("Solo con --dev y en el modo de prueba")
    azar = random.Random(20270101)
    fechas = [f"2027-01-{d:02d}" for d in (4, 5, 6, 7, 8, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22)]
    series = {}
    for nombre in ("Cartera A", "Cartera B", "Cartera C"):
        nivel, valores = 0.0, []
        for _ in fechas:
            nivel += azar.gauss(0, 0.8)
            valores.append(round(nivel, 2))
        series[nombre] = valores
    clases = ["SS", "S", "H", "B", "SB"]
    recuentos = [[azar.randint(0, 9) for _ in clases] for _ in clases]
    texto = [[str(v) for v in fila] for fila in recuentos]
    barras = {"Fuente A": [round(azar.uniform(0.1, 0.4), 2) for _ in clases],
              "Fuente B": [round(azar.uniform(0.1, 0.4), 2) for _ in clases]}
    graficos = {
        "lineas": tema.figura_json(figuras.lineas(fechas, series, sufijo=" %"), prueba=True, serie_temporal=True),
        "barras": tema.figura_json(figuras.barras(clases, barras), prueba=True),
        "matriz": tema.figura_json(figuras.matriz(recuentos, clases, clases, texto=texto, escala=tema.AZULES),
                                   prueba=True),
    }
    filas = [{"valor": v, "rating": azar.choice(tema.ORDEN_RATINGS), "entrada": azar.uniform(10, 300),
              "peso": azar.uniform(0, 0.2)} for v in ui.VALORES]
    return render(request, "myapp/galeria.html", {
        "graficos": graficos, "filas": filas, "ratings": [(r, tema.RATINGS[r]) for r in tema.ORDEN_RATINGS],
        "estados_anillo": [("enviando", "enviando"), ("esperando", "esperando"), ("comprobando", "comprobando"),
                           ("bien", "bien"), ("codigo", "código"), ("error", "error")],
    })
