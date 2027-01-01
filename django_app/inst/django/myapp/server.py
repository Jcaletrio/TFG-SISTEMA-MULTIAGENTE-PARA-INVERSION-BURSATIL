"""
Vistas de las 14 pestañas del programa (sección 6 de docs/PROMPT_DJANGO_APP.md). Cada vista es corta: pide a tfg_engine
lo que necesita pasando la raíz del modo de la sesión (ui.raiz) y lo da a la plantilla; ninguna lee archivos por su
cuenta ni calcula una métrica (eso es de tfg.comun y api_key, a través de tfg_engine).

Las pestañas de «Resultados del estudio» llevan @visible_desde: con los datos reales y antes del 01/02/2027 devuelven
el panel bloqueado sin ejecutarse. Las de sombra parcial (Recomendaciones, Cartera real, Validación y Auditoría)
enseñan su parte de enero y bloquean la de febrero con ui.en_sombra; si algo en sombra se pidiera igualmente, el
lector lanza ErrorSombra y la vista enseña el candado (_abrir).

Fase 5: Inicio, Recomendaciones, Mi diario, Cartera real, Operación y costes y la parte de enero de Validación y
Auditoría, en los dos modos. Fase 6: las pestañas de resultados (Rendimiento, Aciertos y matrices, Hipótesis, Contraste
de fuentes, Riesgo de mercado, Límites y alertas, Modelos de referencia) y la parte de febrero de Recomendaciones,
Cartera real, Validación y Auditoría, construidas con los datos de prueba y con candado con los reales hasta el
01/02/2027.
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
from tfg_engine.idioma import CLASE_CORTA_ES, nombre_es, texto_es
from tfg_engine.lod2 import gobierno as lod2
from tfg_engine.lod3 import auditoria as lod3
from tfg_engine.operacion import coste as op_coste
from tfg_engine.operacion import estado as op_estado
from tfg_engine.resultados import aciertos as res_aciertos
from tfg_engine.resultados import rendimiento as res_rendimiento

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
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, SystemExit) as e:
        # SystemExit: los lectores de tfg.comun (leer_libro…) terminan así cuando falta su archivo de entrada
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
    """Las 10 fichas de la noche, en el orden del universo, con el cambio frente a la noche anterior y la convicción y
    el horizonte en sesiones con las palabras del PDF (pdf_diario.conviccion_es y horizonte_sesiones)."""
    from n8n_telegram import pdf_diario

    if not dia:
        return []
    antes = fo_rec.anterior(raiz, dia["fecha"])
    previos = {r.get("valor"): r.get("rating") for r in (_abrir(fo_rec.recomendaciones, raiz, antes, defecto=[]) if antes else [])}
    por_valor = {r.get("valor"): r for r in dia["recomendaciones"]}
    filas = []
    for v in VALORES:
        r = por_valor.get(v)
        rating = r.get("rating") if r else None
        campos = (r or {}).get("campos") or {}
        filas.append({"valor": v, "nombre": NOMBRES[v], "rating": rating,
                      "cambio": fo_rec.cambio(rating, previos.get(v)),
                      "conviccion": pdf_diario.conviccion_es(campos) if r else "",
                      "horizonte": pdf_diario.horizonte_sesiones(campos) if r else "",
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
        "dia_recs": fo_rec.dia_de(dia["fecha"]) if dia else None,
        "pie_recs": f"Para el {fo_rec.texto_dia(fo_rec.dia_de(dia['fecha']))}" if dia else "",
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
    """Se busca por el día para el que valen las recomendaciones (el del PDF de las 08:00); el sistema las guarda por
    la noche en que las decidieron los agentes, la anterior. `?fecha=<noche>` sigue valiendo, para enlaces antiguos."""
    raiz = ui.raiz(request)
    por_dia = _abrir(fo_rec.dias, raiz, defecto={}) or {}
    noches = {n: d for d, n in por_dia.items()}
    dia_pedido = request.GET.get("dia", "")
    if dia_pedido not in por_dia:
        dia_pedido = noches.get(request.GET.get("fecha", ""), "")
    dia_sel = dia_pedido or (list(por_dia)[-1] if por_dia else None)
    fecha = por_dia.get(dia_sel) if dia_sel else None
    valor = _parametro(request, "valor", VALORES, VALORES[0])
    dia = _abrir(fo_rec.dia, raiz, fecha) if fecha else None
    historial = _abrir(fo_rec.historial, raiz, defecto={}) or {}
    historial_dias = {fo_rec.dia_de(f): r for f, r in historial.items()}
    rec = next((r for r in (dia or {}).get("recomendaciones", []) if r.get("valor") == valor), None)
    graficos = {}
    if historial_dias:
        graficos["mapa"] = _fig(request, figuras.mapa_ratings(list(historial_dias), VALORES, NOMBRES, historial_dias))
        graficos["escalones"] = _fig(request, figuras.escalones(list(historial_dias),
                                                                  [historial_dias[d].get(valor) for d in historial_dias],
                                                                  NOMBRES[valor]))
    informe_bloqueado = ui.en_sombra(request)
    informe = None if informe_bloqueado or not fecha else _abrir(fo_rec.informe_completo, raiz, valor, fecha)
    pdf = op_estado.pdf(raiz, fecha) if fecha and _abrir(lector.comprobar, raiz, "pdf_diario") else None
    return _pestana(request, "recomendaciones", {
        "fechas": [{"dia": d, "texto": fo_rec.texto_dia(d)} for d in reversed(list(por_dia))],
        "fecha": fecha, "dia_sel": dia_sel, "texto_dia": fo_rec.texto_dia(dia_sel) if dia_sel else "",
        "texto_noche": fo_rec.texto_dia(fecha) if fecha else "",
        "valor": valor, "valores": VALORES, "nombres": NOMBRES,
        "dia": dia, "fichas": _fichas_del_dia(raiz, dia), "rec": rec,
        "ficha": fo_rec.ficha(rec) if rec else None, "niveles": fo_rec.niveles(rec) if rec else None,
        "nota": _abrir(fo_rec.nota_tesis, raiz, valor), "graficos": graficos,
        "informe": informe, "informe_bloqueado": informe_bloqueado, "hay_pdf": pdf is not None,
        "historial_tabla": [{"fecha": d, "rating": historial_dias[d].get(valor)} for d in reversed(list(historial_dias))],
        **({"febrero": _recomendaciones_febrero(request, raiz, valor)} if not informe_bloqueado else {}),
    })


def _recomendaciones_febrero(request, raiz, valor: str) -> dict:
    """El precio del valor con el rating del PM de cada noche y la etiqueta que se conoció después (en sombra con los
    datos reales hasta el 01/02/2027: deja ver si acertó)."""
    from tfg.comun.universo import moneda_de

    datos = _abrir(res_aciertos.precio_y_etiquetas, raiz, valor)
    if not datos:
        return {"grafico": None}
    por_clase = {v["clase"]: k for k, v in tema.RATINGS.items()}
    decisiones = datos["decisiones"]
    con_etiqueta = [d for d in decisiones if d["acierto"] is not None]
    aciertos = sum(1 for d in con_etiqueta if d["acierto"])
    return {
        "grafico": _fig(request, figuras.precio_con_ratings(datos["fechas"], datos["cierres"], decisiones,
                                                            NOMBRES.get(valor, valor), moneda_de(valor)),
                        serie_temporal=True),
        "titulo": f"El PM acierta {aciertos} de {len(con_etiqueta)} días con etiqueta" if con_etiqueta
        else "Aún no se conoce ninguna etiqueta",
        "subtitulo": f"Cierre de {NOMBRES.get(valor, valor)} en {moneda_de(valor)} y el rating del PM de cada noche",
        "fuente": f"bo/libro_carteras/precios/{datos['copia']}/{valor}.csv y senales_puntuadas.csv",
        "filas": [{"fecha": _dia_es(fo_rec.dia_de(d["fecha"])), "orden": fo_rec.dia_de(d["fecha"]),
                   "rating": por_clase.get(d["clase"], d["clase"]),
                   "etiqueta": por_clase.get(d["etiqueta"], "") if isinstance(d["etiqueta"], str) else "",
                   "conocida": _dia_es(d["conocida_en"]) if d["conocida_en"] and isinstance(d["etiqueta"], str) else "",
                   "acierto": d["acierto"]} for d in reversed(decisiones)],
    }


def pdf_recomendaciones(request, fecha: str):
    """El PDF de un día (el mismo que llega por Telegram a las 08:00 de ese día), para descargar. `fecha` es el día
    para el que valen las recomendaciones; el PDF está en la carpeta de la noche en que se decidieron."""
    if not FECHA.match(fecha) or ui.modo_de(request) not in (PRUEBA, REAL):
        raise Http404("No hay PDF de ese día")
    raiz = ui.raiz(request)
    noche = (_abrir(fo_rec.dias, raiz, defecto={}) or {}).get(fecha)
    ruta = _abrir(op_estado.pdf, raiz, noche) if noche else None
    if ruta is None:
        raise Http404("No hay PDF de ese día")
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
        "valores": [(v, NOMBRES[v]) for v in VALORES],
        # el diario guarda las palabras de la escala en inglés (su formato, lo leen los agentes); se ven en español
        "escala": [(e, _ES_RATING.get(e, e)) for e in bo_diario.ESCALA], "acciones": bo_diario.ACCIONES,
        "senales": [(s, _ES_SENAL.get(s, s)) for s in bo_diario.SENALES], "pm": pm, "deshabilitado": prueba,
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
            for col, nombres in (("pm", _ES_RATING), ("rating_pm", _ES_RATING), ("decision", _ES_RATING),
                                 ("senal", _ES_SENAL)):
                if col in tabla.columns:
                    tabla[col] = tabla[col].map(lambda x, n=nombres: n.get(x, x))
            contexto[clave] = {"columnas": list(tabla.columns), "filas": tabla.values.tolist()}
    return _pestana(request, "diario", contexto)


# Las palabras de las escalas en español, para enseñarlas (los archivos siguen con las suyas)
_ES_RATING = {k: v["es"] for k, v in tema.RATINGS.items()}
_ES_SENAL = {"Strong Buy": "Compra fuerte", "Buy": "Compra", "Neutral": "Neutral", "Sell": "Venta",
             "Strong Sell": "Venta fuerte"}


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
        **({"febrero": _cartera_real_febrero(request, raiz)} if not ui.en_sombra(request) else {}),
    })


# Métodos del registro de alerta_cartera_real.py (columnas var<nivel><sufijo>) y las dos formas de medir el P&L
_METODOS_REAL = {"histórico": "", "EWMA": "_ewma", "t de Student": "_t", "GARCH-t": "_garch", "HS filtrada": "_fhs"}
_PYG_REAL = {"retorno": "real", "retorno_hipotetico": "hipotético"}


def _cartera_real_febrero(request, raiz) -> dict:
    """El riesgo de tu cartera real (en sombra con los datos reales hasta el 01/02/2027): VaR y ES de hoy, el P&L de
    cada sesión frente al VaR previsto la víspera, las alertas vigentes y el backtesting de alerta_cartera_real.py."""
    from tfg_engine.middle_office import cartera_real as mo_real

    nivel = _parametro(request, "nivel", _NIVELES_VAR, "99")
    metodo = _parametro(request, "metodo", list(_METODOS_REAL), "histórico")
    tipo = _parametro(request, "pyg", list(_PYG_REAL), "retorno")
    datos = _abrir(mo_real.pyg_frente_var, raiz, nivel, _METODOS_REAL[metodo], tipo)
    grafico, titulo = None, ""
    if datos and datos["fechas"]:
        esperadas = datos["n"] * (1 - float(nivel.replace(",", ".")) / 100)
        titulo = (f"{datos['n_excepciones']} excepciones en {datos['n']} sesiones (se esperaban "
                  f"{ui.num_es(esperadas, 1)} al {nivel} %)")
        grafico = _fig(request, figuras.pyg_frente_var(datos["fechas"], datos["pyg"], datos["var"], datos["excepciones"],
                                                       nombre_var=f"VaR {nivel} % {metodo}"), serie_temporal=True)
    alerta = _abrir(mo_real.alerta, raiz) or {}
    real = alerta.get("real") or {}
    cola, frtb = real.get("cola") or {}, real.get("frtb") or {}
    tarjetas = []
    if real:
        valor = real.get("valor_total")
        tarjetas = [
            {"etiqueta": "VaR 99 % a un día", "valor": _formato(cola.get("VaR 99 histórico"), "pct"),
             "pie": (f"{ui.num_es(valor * cola['VaR 99 histórico'], 0)} € · histórico"
                     if valor and cola.get("VaR 99 histórico") is not None else "histórico")},
            {"etiqueta": "ES 97,5 % a un día", "valor": _formato(cola.get("ES 97,5 histórico"), "pct"),
             "pie": (f"{ui.num_es(valor * cola['ES 97,5 histórico'], 0)} € · histórico"
                     if valor and cola.get("ES 97,5 histórico") is not None else "histórico")},
            {"etiqueta": "ES 97,5 % a 10 días", "valor": _formato(frtb.get("ES ajustado por liquidez"), "pct"),
             "pie": "ajustado por la liquidez de cada valor"},
            {"etiqueta": "Invertido", "valor": _formato(real.get("invertido"), "pct"),
             "pie": f"{ui.num_es(real.get('n_valores'), 0)} valores · {ui.num_es(valor, 0)} €" if valor else ""},
        ]
    return {
        "nivel": nivel, "niveles": _NIVELES_VAR, "metodo": metodo, "metodos": list(_METODOS_REAL), "pyg": tipo,
        "tipos_pyg": _PYG_REAL, "grafico": grafico, "titulo": titulo, "datos": datos,
        "subtitulo": f"P&L {_PYG_REAL[tipo]} de cada sesión frente a −VaR {nivel} % {metodo} previsto la víspera",
        "fecha": alerta.get("fecha"), "tarjetas": tarjetas,
        "alertas": [_texto_es(x) for x in real.get("alertas") or []],
        "backtesting": _abrir(mo_real.backtesting, raiz), "texto_alerta": _abrir(mo_real.texto_alerta, raiz),
    }


def _columnas_con_datos(filas: list[dict] | None) -> list[str]:
    """Las columnas de una lista de filas, sin las que están vacías en todas."""
    if not filas:
        return []
    return [k for k in dict.fromkeys(k for f in filas for k in f) if any(str(f.get(k, "")).strip() for f in filas)]


def _con_nombres_de_rating(filas: list[dict]) -> list[dict]:
    """Las columnas de clase (SB, B, H, S, SS de tfg.comun.escala) con el nombre del rating."""
    nombres = {r["clase"]: r["es"] for r in tema.RATINGS.values()}                 # SB → Comprar …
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
def _formato(valor, formato: str) -> str:
    """Un número de una tabla de resultados, escrito en español: pct (fracción → %), num, ent o eur."""
    if valor is None:
        return "—"
    return {"pct": ui.porcentaje(valor, 2), "ent": ui.num_es(valor, 0), "eur": ui.moneda(valor)}.get(
        formato, ui.num_es(valor, 2))


@visible_desde("rendimiento")
def rendimiento(request):
    raiz = ui.raiz(request)
    catalogo = _abrir(res_rendimiento.carteras, raiz, defecto=[]) or []
    variante = _parametro(request, "variante", ("1_n", "min_var"), "1_n")
    todas = {c["nombre"] for c in catalogo}
    pedidas = [n for n in request.GET.getlist("cartera") if n in todas]
    nombres = res_rendimiento.elegir(catalogo, pedidas, variante)
    datos = _abrir(res_rendimiento.curvas, raiz, nombres) or {"fechas": []}
    colores, disc = res_rendimiento.colores(catalogo), res_rendimiento.discontinuas(catalogo)
    graficos = {}
    if datos.get("fechas"):
        graficos["acumulada"] = _fig(request, figuras.curvas(datos["fechas"], datos["acumulada"], colores, disc),
                                     serie_temporal=True)
        graficos["caidas"] = _fig(request, figuras.curvas(datos["fechas"], datos["caidas"], colores, disc, alto=260),
                                  serie_temporal=True)
    metricas = _abrir(res_rendimiento.metricas, raiz, nombres) or {"columnas": [], "filas": []}
    tabla = [{"etiqueta": f["etiqueta"], "nota": f["nota"], "valores": [_formato(v, f["formato"]) for v in f["valores"]],
              "crudos": f["valores"]} for f in metricas["filas"]]
    return _pestana(request, "rendimiento", {
        "catalogo": catalogo, "elegidas": nombres, "variante": variante, "pedidas": pedidas, "graficos": graficos,
        "metricas": metricas, "tabla_metricas": tabla, "sesiones": metricas.get("sesiones"),
        "inicio": datos["fechas"][0] if datos.get("fechas") else None,
        "fin": datos["fechas"][-1] if datos.get("fechas") else None,
    })


def _matriz_confusion(request, matriz, vista: str, titulo_filas="Predicción", titulo_columnas="Realidad"):
    """La matriz 5×5 (VF … CF, las clases SS … SB en español) con recuentos y % por fila o, con vista «recompensa», la
    recompensa de Trading-R1 de cada celda (la tabla de tfg.comun.etiquetado, divergente: rojo pierde, azul gana) y sus
    recuentos."""
    from tfg.comun import etiquetado as et

    clases = [CLASE_CORTA_ES[c] for c in res_aciertos.CLASES]
    z = matriz.to_numpy(float)
    filas = [f"{c}" for c in clases]
    if vista == "recompensa":
        m = et.RECOMPENSA_TEXTO
        texto = [[f"{m[i][j]:+.2f}".replace(".", ",") + f"<br>{int(z[i][j])}" for j in range(5)] for i in range(5)]
        fig = figuras.matriz(m.tolist(), filas, clases, texto=texto, escala=tema.CORRELACION,
                             titulo_filas=titulo_filas, titulo_columnas=titulo_columnas)
        fig.update_traces(zmin=-2.25, zmax=2.25, zmid=0)
    else:
        totales = z.sum(axis=1)
        texto = [[f"{int(z[i][j])}<br>" + (f"{z[i][j] / totales[i] * 100:.0f} %" if totales[i] else "—")
                  for j in range(len(clases))] for i in range(len(clases))]
        fig = figuras.matriz(z.tolist(), filas, clases, texto=texto, escala=tema.AZULES,
                             titulo_filas=titulo_filas, titulo_columnas=titulo_columnas)
    fig.update_layout(height=340)
    return _fig(request, fig)


def _matriz_tres(request, tres: dict):
    z = tres["matriz"].to_numpy(float)
    nombres = ["baja", "neutral", "sube"]
    totales = z.sum(axis=1)
    texto = [[f"{int(z[i][j])}<br>" + (f"{z[i][j] / totales[i] * 100:.0f} %" if totales[i] else "—") for j in range(3)]
             for i in range(3)]
    fig = figuras.matriz(z.tolist(), nombres, nombres, texto=texto, escala=tema.AZULES)
    fig.update_layout(height=280)
    return _fig(request, fig)


_EXACTITUD = (("exactitud", "Exactitud", "pct"), ("exactitud_equilibrada", "Exactitud equilibrada", "pct"),
              ("kappa_cohen", "Kappa de Cohen", "num"), ("kappa_ponderada", "Kappa ponderada cuadrática", "num"),
              ("acierto_direccional", "Acierto direccional", "pct"),
              ("recompensa_media", "Recompensa media de Trading-R1", "num"))


@visible_desde("aciertos")
def aciertos(request):
    raiz = ui.raiz(request)
    sen = _abrir(res_aciertos.senales_puntuadas, raiz)
    fuentes = res_aciertos.fuentes(sen) if sen is not None else []
    if not fuentes:
        return _pestana(request, "aciertos", {"fuentes": []})
    fuente = _parametro(request, "fuente", fuentes, fuentes[0])
    otras = [f for f in fuentes if f != fuente]
    otra = _parametro(request, "otra", otras, "Investing" if "Investing" in otras else (otras[0] if otras else None))
    valor = _parametro(request, "valor", VALORES, "")
    vista = _parametro(request, "matriz", ("recuentos", "recompensa"), "recuentos")
    v = valor or None
    todas = {f: _abrir(res_aciertos.clasificacion, sen, f, v) for f in fuentes}
    c1, c2 = todas.get(fuente), todas.get(otra)
    graficos, tarjetas = {}, []
    clases = list(res_aciertos.CLASES)
    if c1:
        tarjetas = [{"etiqueta": e, "valor": _formato(c1["fila"].get(k), f),
                     "pie": f"{otra}: {_formato((c2 or {}).get('fila', {}).get(k), f)}" if otra else ""}
                    for k, e, f in _EXACTITUD]
        graficos["matriz_1"] = _matriz_confusion(request, c1["matriz"], vista)
        graficos["tres_1"] = _matriz_tres(request, c1["tres"])
    if c2:
        graficos["matriz_2"] = _matriz_confusion(request, c2["matriz"], vista)
        graficos["tres_2"] = _matriz_tres(request, c2["tres"])
    principales = [f for f in dict.fromkeys([res_aciertos.PM, "Humano", "Investing", fuente, otra]) if f in fuentes]
    perdida = _abrir(res_aciertos.perdida, sen, principales, v) or {}
    if perdida.get("fechas"):
        graficos["perdida"] = _fig(request, figuras.curvas(perdida["fechas"], perdida["series"], res_aciertos.COLOR,
                                                           formato_y=".2f", alto=300), serie_temporal=True)
    pareja = {f: todas[f] for f in (fuente, otra) if todas.get(f)}
    color_pareja = {fuente: res_aciertos.COLOR.get(fuente, 0), otra: res_aciertos.COLOR.get(otra, 1)}
    if color_pareja[fuente] == color_pareja[otra]:
        color_pareja[otra] = 1 if color_pareja[fuente] != 1 else 2
    for medida, clave in (("precision", "precision"), ("recall", "recall"), ("f1", "f1")):
        series = {f: [c["fila"].get(f"{clave}_{k}") for k in clases] for f, c in pareja.items()}
        if series:
            graficos[medida] = _fig(request, figuras.barras([CLASE_CORTA_ES[k] for k in clases], series,
                                                            colores=color_pareja, formato_y=".0%"))
    acuerdos = []
    for i, b in enumerate(("Investing", "Humano"), 1):
        if b in fuentes and res_aciertos.PM in fuentes:
            a = _abrir(res_aciertos.acuerdo, sen, res_aciertos.PM, b, v)
            if a:
                acuerdos.append({"id": f"g-acuerdo-{i}", "datos_id": f"d-acuerdo-{i}", "fuente": b,
                                 "archivo": f"acuerdo_pm_{b.lower()}",
                                 "subtitulo": f"Kappa ponderada {_formato(a.get('kappa_ponderada'), 'num')} · "
                                              f"coinciden {_formato(a.get('coinciden'), 'pct')} de {a.get('n', 0)} pares",
                                 "grafico": _matriz_confusion(request, a["matriz"], "recuentos", "PM", b)})
    ranking = sorted(((f, c["fila"]["recompensa_media"]) for f, c in todas.items() if c), key=lambda x: -x[1])
    from tfg_engine.resultados import hipotesis as res_hipotesis

    h1 = _abrir(res_hipotesis.principales, raiz, defecto=[]) or []
    return _pestana(request, "aciertos", {
        "fuentes": fuentes, "fuente": fuente, "otras": otras, "otra": otra, "valor": valor, "valores": VALORES,
        "fuente_es": nombre_es(fuente), "otra_es": nombre_es(otra),
        "nombres": NOMBRES, "vista": vista, "c1": c1, "c2": c2, "tarjetas": tarjetas, "graficos": graficos,
        "acuerdos": acuerdos, "conclusion": _conclusion_aciertos(ranking, todas, h1),
        "f1_macro": {f: _formato(c["fila"].get("f1_macro"), "num") for f, c in pareja.items()},
    })


def _conclusion_aciertos(ranking, todas, contrastes) -> list[str]:
    """Dos o tres frases fijas que salen de los números (nada de texto libre)."""
    frases = []
    pm = (todas.get(res_aciertos.PM) or {}).get("fila")
    if ranking:
        f, x = ranking[0]
        frases.append(f"De las {len(ranking)} fuentes, la de mayor recompensa media de Trading-R1 es {f} "
                      f"({_formato(x, 'num')})" + (f"; la del PM es {_formato(pm['recompensa_media'], 'num')}"
                                                     f" (puesto {[r[0] for r in ranking].index(res_aciertos.PM) + 1})."
                                                     if pm else "."))
    if pm:
        frases.append(f"La exactitud equilibrada del PM es {_formato(pm['exactitud_equilibrada'], 'pct')}: con cinco "
                      "clases, acertar al azar da un 20 %.")
    h1 = [c for c in contrastes if str(c.get("hipotesis", "")).startswith("H1")]
    if h1:
        frases.append("Si las diferencias con las referencias son significativas lo dice la pestaña Hipótesis: "
                      + "; ".join(f"{c['hipotesis']}, {c['decision'].lower()}" for c in h1) + ".")
    return frases


def _texto_es(valor) -> str:
    """Un texto de una tabla de la VM con la coma decimal («63.8%» → «63,8 %»); los números, con _formato."""
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if isinstance(valor, (int, float)):
        x = float(valor)
        return ui.num_es(x, 0 if x.is_integer() else (4 if abs(x) < 1 else 2))
    texto = re.sub(r"(?<![\d.])(\d+)\.(\d+)(?![\d.])", r"\1,\2", str(valor))
    return texto_es(re.sub(r"(\d)%", "\\1\u202f%", texto))


def _tabla(df, columnas: list[tuple[str, str, str]] | None = None, max_filas: int = 500) -> dict | None:
    """Un DataFrame como tabla de la plantilla tabla_simple: `columnas` = [(columna, título, formato)] con los formatos
    de _formato (pct, num, ent, eur) o «texto»; sin `columnas`, todas tal cual."""
    if df is None or len(df) == 0:
        return None
    columnas = columnas or [(c, c, "texto") for c in df.columns]
    columnas = [c for c in columnas if c[0] in df.columns]
    filas = []
    for _, f in df.head(max_filas).iterrows():
        fila = []
        for c, _t, formato in columnas:
            v = f[c]
            vacio = v is None or (isinstance(v, float) and v != v) or str(v).strip() in ("", "nan", "None")
            fila.append("—" if vacio else (_texto_es(v) if formato == "texto" else _formato(float(v), formato)))
        filas.append(fila)
    return {"columnas": [t for _c, t, _f in columnas], "filas": filas}


def _dia_es(fecha) -> str:
    """«2027-01-04» (o un Timestamp) → «04/01/2027»; lo que no es una fecha, tal cual."""
    s = str(fecha)[:10]
    return f"{s[8:10]}/{s[5:7]}/{s[:4]}" if FECHA.match(s) else str(fecha)


def _con_signo(valor, decimales: int) -> str:
    return ("+" if valor > 0 else "") + ui.num_es(valor, decimales)


_TONO_DECISION = (("Se rechaza", "bien"), ("No concluyente", "aviso"), ("Descriptiva", "aviso"))


# La clase del libro (SB … SS) → el rating del PM en español (Comprar … Vender), para tablas y etiquetas
_RATING_DE_CLASE = {r["clase"]: r["es"] for r in tema.RATINGS.values()}


def _tono_decision(decision: str) -> str:
    return next((t for pre, t in _TONO_DECISION if str(decision).startswith(pre)), "grave")


@visible_desde("hipotesis")
def hipotesis(request):
    from tfg_engine.resultados import hipotesis as res_hipotesis

    raiz = ui.raiz(request)
    filas = _abrir(res_hipotesis.principales, raiz, defecto=[]) or []
    for f in filas:
        f["tono"] = _tono_decision(f["decision"])
        f["unidad"] = res_hipotesis.unidad(str(f["comparacion"]))
        f["efecto_texto"] = "—" if f["efecto"] is None else _con_signo(f["efecto"], 4)
        f["p_texto"] = "—" if f["p"] is None else ui.num_es(f["p"], 3)
        f["p_holm_texto"] = "—" if f["p_holm"] is None else ui.num_es(f["p_holm"], 3)
        f["mde_texto"] = "—" if f["mde"] is None else ui.num_es(f["mde"], 3)
        d = 4 if abs(f["ic_lo"] or 1) < 0.1 else 3
        f["ic_es"] = "—" if f["ic_lo"] is None else f"[{_con_signo(f['ic_lo'], d)}; {_con_signo(f['ic_hi'], d)}]"
    graficos, unidades = {}, []
    for i, u in enumerate(dict.fromkeys(f["unidad"] for f in filas), 1):
        grupo = [f for f in filas if f["unidad"] == u and f["efecto"] is not None]
        if not grupo:
            continue
        clave = f"efectos_{i}"
        graficos[clave] = _fig(request, figuras.efectos(
            [f["hipotesis"] for f in grupo], [f["efecto"] for f in grupo], [f["ic_lo"] for f in grupo],
            [f["ic_hi"] for f in grupo], formato="+.4f" if "Rentabilidad" in u else "+.3f", titulo_x=u))
        unidades.append({"clave": clave, "unidad": u, "hipotesis": ", ".join(f["hipotesis"] for f in grupo),
                         "sin_ic": [f["hipotesis"] for f in grupo if f["ic_lo"] is None]})
    comp = _abrir(res_hipotesis.complementos, raiz)
    complementos = {}
    if comp is not None and len(comp):
        pt = comp[comp["contraste"] == "Pesaran-Timmermann"]
        mc = comp[comp["contraste"] == "McNemar"]
        h2 = comp[comp["hipotesis"] == "H2"]
        complementos = {
            "pt": _tabla(pt, [("fuente", "Fuente", "texto"), ("n", "n", "ent"), ("acierto", "Acierto de dirección", "pct"),
                              ("acierto_azar", "Acierto esperado al azar", "pct"), ("estadistico", "Estadístico", "num"),
                              ("p", "p", "num")]),
            "mcnemar": _tabla(mc, [("fuente", "Comparación", "texto"), ("n", "n", "ent"),
                                   ("solo_pm", "Solo acierta el PM", "ent"),
                                   ("solo_referencia", "Solo acierta la referencia", "ent"),
                                   ("estadistico", "Estadístico", "num"), ("p", "p", "num")]),
            "h2": _tabla(h2, [("contraste", "Medida", "texto"), ("fuente", "Cartera", "texto"),
                              ("sharpe", "Sharpe", "num"), ("caida_maxima", "Caída máxima", "pct"),
                              ("es_975", "ES 97,5 %", "pct"), ("diferencia_sharpe", "Diferencia de Sharpe", "num"),
                              ("ic_lo", "IC inferior", "num"), ("ic_hi", "IC superior", "num"), ("p", "p", "num"),
                              ("sesiones", "Sesiones", "ent")]),
        }
    sensibilidad = _tabla(_abrir(res_hipotesis.sensibilidad_sin_fallidas, raiz))
    mde = _abrir(res_hipotesis.efecto_minimo, raiz)
    provisional = ui.modo_de(request) == REAL and ui.ahora() < settings.ANALISIS_FINAL
    return _pestana(request, "hipotesis", {
        "principal": [f for f in filas if f["familia"] == "principal"],
        "secundaria": [f for f in filas if f["familia"] == "secundaria"],
        "graficos": graficos, "unidades": unidades, "complementos": complementos, "sensibilidad": sensibilidad,
        "mde": _tabla(mde, [("contraste", "Contraste", "texto"), ("n", "n de la simulación", "ent"),
                            ("efecto_minimo", "Efecto mínimo detectable", "num"), ("potencia", "Potencia", "pct")]),
        "informe_potencia": _abrir(res_hipotesis.informe_potencia, raiz),
        "provisional": provisional,
    })


_ACCIONES = ("aprueba", "modifica", "rechaza")
_NOMBRE_ACCION = {"aprueba": "Aprueba", "modifica": "Modifica", "rechaza": "Rechaza"}


def _con_nombres(tabla, columna: str, nombres: dict):
    if tabla is None or columna not in tabla.columns:
        return tabla
    tabla = tabla.copy()
    tabla[columna] = tabla[columna].map(lambda x: nombres.get(str(x), x))
    return tabla


def _reparto(request, tabla, etiquetas: dict | None = None):
    """Cómo se reparten aprueba, modifica y rechaza en cada grupo (tasas_*.csv de humano_en_el_bucle.py)."""
    if tabla is None or tabla.empty:
        return None
    if etiquetas:                                   # en el orden de `etiquetas` (alta, media, baja), no el alfabético
        orden = {k: i for i, k in enumerate(etiquetas)}
        tabla = tabla.sort_values("grupo", key=lambda s: s.map(lambda g: orden.get(str(g), len(orden))))
    grupos = [f"{(etiquetas or {}).get(str(g), g)} ({int(n)})" for g, n in zip(tabla["grupo"], tabla["decisiones"])]
    series = {_NOMBRE_ACCION[a]: [float(x) for x in tabla[a]] for a in _ACCIONES}
    return _fig(request, figuras.apiladas_h(grupos, series, {"Aprueba": 0, "Modifica": 1, "Rechaza": 2}))


@visible_desde("fuentes")
def fuentes(request):
    from tfg_engine.resultados import fuentes as res_fuentes

    raiz = ui.raiz(request)
    graficos, tarjetas = {}, []
    # 1. Humano en el bucle (H4 en detalle)
    h = _abrir(res_fuentes.humano, raiz, defecto={}) or {}
    total = h.get("tasas_total")
    if total is not None and not total.empty:
        fila = total.iloc[0]
        tarjetas = [{"etiqueta": _NOMBRE_ACCION[a], "valor": _formato(fila[a], "pct"),
                     "pie": f"de {int(fila['decisiones'])} propuestas del PM"} for a in _ACCIONES]
    conviccion = {"high": "Alta", "medium": "Media", "low": "Baja"}
    for clave, tabla, etiquetas in (("humano_clase", h.get("tasas_clase_pm"), None),
                                    ("humano_conviccion", h.get("tasas_conviccion"), conviccion),
                                    ("humano_valor", h.get("tasas_valor"), None)):
        g = _reparto(request, tabla, etiquetas)
        if g:
            graficos[clave] = g
    tablas_humano = {
        "valor_anadido": _tabla(h.get("valor_anadido")),
        "aceptadas": _tabla(_con_nombres(h.get("aceptadas_rechazadas"), "accion_final", _NOMBRE_ACCION), [
            ("accion_final", "Lo que hizo el humano", "texto"), ("decisiones", "Decisiones", "ent"),
            ("recompensa_pm", "Recompensa del PM", "num"), ("recompensa_humano", "Recompensa del humano", "num"),
            ("acierto_pm", "Acierto del PM", "pct"), ("acierto_humano", "Acierto del humano", "pct")]),
        "automatizacion": _tabla(h.get("automatizacion")),
    }
    # 2. Concurso de fuentes (H7)
    pesos = _abrir(res_fuentes.pesos_concurso, raiz)
    if pesos:
        colores = {n: (99 if n.startswith("Resto") else i) for i, n in enumerate(pesos["series"])}   # el resto, gris
        graficos["pesos"] = _fig(request, figuras.curvas(pesos["fechas"], pesos["series"], colores, formato_y=".0%",
                                                         alto=300, linea_cero=False), serie_temporal=True)
    # 3. Todas las fuentes con la misma etiqueta (H8 y FINSABER)
    cls = _abrir(res_fuentes.clasificacion_fuentes, raiz)
    if cls is not None and not cls.empty:
        orden = cls.sort_values("recompensa_media", ascending=False)
        graficos["ranking"] = _fig(request, figuras.barras_h(
            list(orden["fuente"]), [float(x) for x in orden["recompensa_media"]], formato="+.3f",
            resaltar={res_aciertos.PM: tema.PALETA["acento"]}))
    # 4. Consenso de Yahoo frente al PM
    sen = _abrir(res_aciertos.senales_puntuadas, raiz)
    consenso = _abrir(res_aciertos.acuerdo, sen, res_aciertos.PM, "Consenso Yahoo") if sen is not None else None
    if consenso:
        graficos["consenso"] = _matriz_confusion(request, consenso["matriz"], "recuentos", "PM", "Consenso Yahoo")
    # 5. Réplica de Investing
    replica = _abrir(res_fuentes.replica_frente_investing, raiz)
    if replica:
        z = replica["matriz"].to_numpy(float)
        cortos = [CLASE_CORTA_ES[c] for c in ("SS", "S", "N", "B", "SB")]
        texto = [[str(int(v)) for v in fila] for fila in z]
        fig = figuras.matriz(z.tolist(), cortos, cortos, texto=texto, escala=tema.AZULES,
                             titulo_filas="Investing", titulo_columnas="Réplica")
        fig.update_layout(height=340)
        graficos["replica"] = _fig(request, fig)
    return _pestana(request, "fuentes", {
        "graficos": graficos, "tarjetas": tarjetas, "tablas_humano": tablas_humano, "pesos": pesos,
        "consenso": consenso and {"subtitulo": f"Coinciden {_formato(consenso['coinciden'], 'pct')} de {consenso['n']} "
                                               f"pares · kappa ponderada {_formato(consenso['kappa_ponderada'], 'num')}"},
        "replica": replica and {"subtitulo": f"Coinciden {_formato(replica['coinciden'], 'pct')} de {replica['n']} "
                                             f"señales · kappa ponderada {_formato(replica['kappa_ponderada'], 'num')}"},
        "informes": {
            "humano": _abrir(res_fuentes.informe, raiz, "humano_en_el_bucle"),
            "concurso": _abrir(res_fuentes.informe_concurso, raiz),
            "finsaber": _abrir(res_fuentes.informe_finsaber, raiz),
            "consenso": _abrir(res_fuentes.informe_consenso, raiz),
            "replica_validacion": _abrir(res_fuentes.informe_replica, raiz, "validacion"),
            "replica_evaluacion": _abrir(res_fuentes.informe_replica, raiz, "evaluacion"),
        },
    })


_NIVELES_VAR = ("95", "97,5", "99")
_PRINCIPALES_RIESGO = ("Agentes (1/N)", "Híbrida", "Humano · 1/N", "Investing · 1/N", "1/N comprar y mantener", "Índice")


def _dependencia(d: dict | None) -> dict | None:
    """La dependencia en la cola del motor (probabilidad de caer juntos en el peor 10 %; independientes = 0,10) con
    nombres legibles, igual que la escribe el informe del día del motor."""
    if not d:
        return None
    par = d.get("par_maximo")
    btc = d.get("bitcoin_dia_anterior") or {}
    return {"media de los pares (independientes = 0,10)": d.get("media_pares"),
            "par con más dependencia": f"{par[0]} ({ui.num_es(par[1], 2)})" if par else "—",
            "con el bitcoin del día anterior": "; ".join(f"{v} {ui.num_es(x, 2)}" for v, x in btc.items()
                                                         if x == x) or "—"}


# Nombres legibles de las claves de estado.json del control de anticipación (registro y memoria del modelo).
_NOMBRE_ANTICIPACION = {
    "un_modelo": "Un solo modelo en todo el periodo",
    "cortes_anteriores": "Cortes de entrenamiento anteriores al estudio",
    "en_vivo": "Ejecuciones escritas en vivo (0-1 días)",
    "modelo": "Modelo",
    "lap_vivo": "LAP media en vivo",
    "p_vivo": "p del periodo en vivo",
    "limpio": "Sin indicios de memoria",
    "lap_control": "LAP media del control",
}


def _pares(d: dict | None, formatos: dict[str, str] | None = None, defecto: str = "num") -> dict | None:
    """Un diccionario del motor de riesgo como tabla de dos columnas (medida y valor), con el formato de cada clave."""
    if not d:
        return None
    filas = []
    for k, v in d.items():
        if isinstance(v, (dict, list)):
            texto = ", ".join(f"{a}: {_texto_es(b)}" for a, b in v.items()) if isinstance(v, dict) else \
                ", ".join(_texto_es(x) for x in v)
        elif isinstance(v, bool):
            texto = "sí" if v else "no"
        elif isinstance(v, (int, float)):
            f = (formatos or {}).get(k, defecto)
            texto = "—" if v != v else _formato(float(v), f)
        else:
            texto = _texto_es(v)
        etiqueta = str(k)
        filas.append([etiqueta[:1].upper() + etiqueta[1:], texto or "—"])
    return {"columnas": ["Medida", "Valor"], "filas": filas}


@visible_desde("riesgo")
def riesgo(request):
    from tfg_engine.middle_office import backtesting as mo_bt
    from tfg_engine.middle_office import riesgo as mo_riesgo

    raiz = ui.raiz(request)
    fechas = _abrir(mo_riesgo.fechas, raiz, defecto=[]) or []
    if not fechas:
        return _pestana(request, "riesgo", {"fechas": []})
    fecha = _parametro(request, "fecha", fechas, None)
    dias = {}

    def dia(f):
        if f not in dias:
            dias[f] = _abrir(mo_riesgo.del_dia, raiz, f) or {}
        return dias[f]
    nombres = list((dia(fechas[0]).get("carteras") or {}).keys())
    cartera = _parametro(request, "cartera", nombres, "Agentes (1/N)" if "Agentes (1/N)" in nombres else
                         (nombres[0] if nombres else ""))
    if fecha is None:            # por defecto, la mañana más reciente en la que la cartera tenía algo invertido
        fecha = next((f for f in fechas if ((dia(f).get("carteras") or {}).get(cartera) or {}).get("invertido")),
                     fechas[0])
    c = (dia(fecha).get("carteras") or {}).get(cartera) or {}
    metodo = _parametro(request, "metodo", list(mo_riesgo.SUFIJO_BACKTESTING), "histórico")
    nivel = _parametro(request, "nivel", _NIVELES_VAR, "99")
    graficos, tarjetas = {}, []
    cola = c.get("cola") or {}
    sens = c.get("sensibilidades") or {}
    if c.get("invertido"):
        tarjetas = [
            {"etiqueta": "VaR 99 % a un día (histórico)", "valor": _formato(cola.get("VaR 99 histórico"), "pct"),
             "pie": f"EWMA {_formato(cola.get('VaR 99 EWMA'), 'pct')} · HS filtrada {_formato(cola.get('VaR 99 HS filtrada'), 'pct')}"},
            {"etiqueta": "ES 97,5 % a un día (histórico)", "valor": _formato(cola.get("ES 97,5 histórico"), "pct"),
             "pie": f"a 10 días (FRTB): {_formato((c.get('frtb') or {}).get('ES 97,5 10 días solapados'), 'pct')}"},
            {"etiqueta": "Volatilidad ex ante (anual)", "valor": _formato(c.get("volatilidad_ex_ante"), "pct"),
             "pie": f"EWMA {_formato(sens.get('volatilidad EWMA anual'), 'pct')} · GARCH {_formato(sens.get('volatilidad GARCH anual'), 'pct')}"},
            {"etiqueta": "Beta frente a ^GSPC en euros", "valor": _formato(sens.get("beta frente a ^GSPC en euros"), "num"),
             "pie": f"{c.get('n_valores', 0)} valores · invertido {_formato(c.get('invertido'), 'pct')}"},
        ]
        por_metodo = mo_riesgo.cola(c)
        graficos["cola"] = _fig(request, figuras.barras(
            list(mo_riesgo.METODOS), {m: por_metodo[m] for m in ("VaR 95", "VaR 99", "ES 97,5")},
            colores={"VaR 95": 0, "VaR 99": 1, "ES 97,5": 2}, formato_y=".1%"))
        comp = c.get("es_componentes") or {}
        if comp:
            orden = sorted(comp.items(), key=lambda x: -x[1])
            graficos["es_componentes"] = _fig(request, figuras.barras_h(
                [f"{v} · {NOMBRES.get(v, v)}" for v, _ in orden], [x for _, x in orden], formato=".2%"))
        hip = c.get("estres_hipotetico") or {}
        if hip:
            orden = sorted(hip.items(), key=lambda x: x[1].get("resultado") or 0)
            peor = orden[0][0] if orden else None
            graficos["estres"] = _fig(request, figuras.barras_h(
                [k for k, _ in orden], [v.get("resultado") for _, v in orden], formato=".1%",
                resaltar={peor: tema.ESTADOS["critico"]} if peor else None))
    pyg = _abrir(mo_riesgo.pyg_frente_var, raiz, cartera, metodo, nivel)
    if pyg and pyg["fechas"]:
        esperadas = pyg["n"] * (1 - float(nivel.replace(",", ".")) / 100)
        pyg.update({"titulo": f"{pyg['n_excepciones']} excepciones en {pyg['n']} sesiones (se esperaban "
                              f"{ui.num_es(esperadas, 1)} al {nivel} %)",
                    "subtitulo": f"P&L hipotético (pesos de la víspera, sin costes) frente a −VaR {nivel} % {metodo}",
                    "fuente": f"riesgo_<cartera>.csv, columna {pyg['columna']}"})
        graficos["pyg"] = _fig(request, figuras.pyg_frente_var(pyg["fechas"], pyg["pyg"], pyg["var"], pyg["excepciones"],
                                                              nombre_var=f"VaR {nivel} % {metodo}"), serie_temporal=True)
    bt = _abrir(mo_bt.tabla, raiz, "backtesting")
    bt_cartera = bt[bt["Cartera"] == cartera] if bt is not None and "Cartera" in bt.columns else None
    mesa = _abrir(mo_bt.tabla, raiz, "mesa_y_pla")
    mesa_cartera = mesa[mesa["Cartera"] == cartera] if mesa is not None and "Cartera" in mesa.columns else None
    historico = [{"escenario": k, "resultado": _formato(v.get("resultado"), "pct") if v.get("resultado") == v.get("resultado") else "sin datos",
                  "ventana": v.get("ventana", ""), "aproximados": ", ".join(v.get("aproximados") or []) or "—",
                  "sin_datos": ", ".join(v.get("sin_datos") or []) or "—"}
                 for k, v in (c.get("estres_historico") or {}).items()]
    pct = {k: "pct" for k in ("correlación media", "correlación media EWMA", "volatilidad anual", "volatilidad EWMA anual",
                              "volatilidad GARCH anual", "volatilidad con semanas anual", "exposición bruta",
                              "exposición neta", "efectivo", "peso máximo", "ES 97,5 cartera", "ES 97,5 suma por valor",
                              "beneficio de diversificación (ES)", "VaR 99 cartera", "VaR 99 suma por valor",
                              "pérdida objetivo", "caída del mercado que la produce", "peor sesión",
                              "peores 10 sesiones", "cobertura del conjunto reducido")}
    pct.update({k: "pct" for k in (c.get("frtb") or {}) if str(k).startswith("ES")})
    return _pestana(request, "riesgo", {
        "fechas": fechas, "fecha": fecha, "carteras": nombres, "cartera": cartera,
        "principales": [n for n in _PRINCIPALES_RIESGO if n in nombres], "metodos": list(mo_riesgo.SUFIJO_BACKTESTING),
        "metodo": metodo, "niveles": _NIVELES_VAR, "nivel": nivel, "c": c, "tarjetas": tarjetas, "graficos": graficos,
        "pyg": pyg, "avisos": c.get("avisos") or [],
        "backtesting": _tabla(bt_cartera.drop(columns=["Cartera"]) if bt_cartera is not None else None),
        "mesa": _tabla(mesa_cartera.drop(columns=["Cartera"]) if mesa_cartera is not None else None),
        "sensibilidades": _pares(sens, pct), "subaditividad": _pares(c.get("subaditividad"), pct),
        "dependencia": _pares(_dependencia(c.get("dependencia_cola"))), "frtb": _pares(c.get("frtb"), pct),
        "inverso": _pares(c.get("estres_inverso"), pct), "estres_historico": historico,
        "pesos": sorted((c.get("pesos") or {}).items(), key=lambda x: -x[1]),
        "informe": _abrir(mo_riesgo.informe_del_dia, raiz, fecha),
    })


# Las tres curvas de rentabilidades_con_y_sin.csv con un nombre corto (cabe al final de la curva) y los colores del
# gráfico del propio script: la cartera tal cual en gris y las dos variantes con cortacircuitos.
_CORTACIRCUITOS = {"Cartera tal cual": ("Tal cual", 99), "Con cortacircuitos, a liquidez": ("A liquidez", 0),
                   "Con cortacircuitos, sin nuevas entradas": ("Sin nuevas entradas", 2)}


@visible_desde("limites")
def limites(request):
    """Los límites de primera línea del Front Office (cortacircuitos de la cartera de los agentes y riesgo por operación
    de las propuestas del Trader) y las alertas del Middle Office de la última noche."""
    from tfg_engine.middle_office import cartera_real as mo_real
    from tfg_engine.middle_office import limites as mo_limites

    raiz = ui.raiz(request)
    graficos, tarjetas = {}, []
    cc = _abrir(mo_limites.cortacircuitos, raiz)
    tramos = []
    if cc:
        d = cc["disparos"]
        for _, f in d.iterrows():
            tramos.append((str(f["fecha"])[:10], str(f.get("hasta") or cc["fechas"][-1])[:10]))
        series = {_CORTACIRCUITOS.get(k, (k, 99))[0]: v for k, v in cc["acumulada"].items()}
        fig = figuras.curvas(cc["fechas"], series, {n: c for n, c in _CORTACIRCUITOS.values()},
                             discontinuas={"Sin nuevas entradas"})
        graficos["cortacircuitos"] = _fig(request, figuras.con_paradas(fig, tramos), serie_temporal=True)
        tarjetas += [{"etiqueta": "Disparos de los cortacircuitos", "valor": ui.num_es(len(d), 0),
                      "pie": f"en {cc['sesiones']} sesiones de Agentes (1/N)"}]
    ops = _abrir(mo_limites.operaciones, raiz)
    alertas = mo_limites.alertas_operacion(ops) if ops is not None else None
    if ops is not None and len(ops):
        con_riesgo = ops[ops["pm"].isin(mo_limites.DIRECCIONALES) & ops["riesgo"].notna()]
        if len(con_riesgo):
            graficos["riesgo_operacion"] = _fig(request, figuras.puntos_h(
                [f"{v} · {NOMBRES.get(v, v)}" for v in con_riesgo["valor"]], list(con_riesgo["riesgo"].astype(float)),
                [f"{str(f)[8:10]}/{str(f)[5:7]} · {_RATING_DE_CLASE.get(pm, pm)}"
                 for f, pm in zip(con_riesgo["fecha"], con_riesgo["pm"])],
                referencias=[(mo_limites.RIESGO_OBJETIVO, "objetivo 1 %", "dot"),
                             (mo_limites.LIMITE_RIESGO, "límite 2 %", "dash")], formato=".1%"))
        n_dir = int(ops["pm"].isin(mo_limites.DIRECCIONALES).sum())
        tarjetas.append({"etiqueta": "Propuestas con alguna alerta",
                         "valor": ui.num_es(len(alertas) if alertas is not None else 0, 0),
                         "pie": f"de {n_dir} de compra o venta ({len(ops)} propuestas)"})
    calor = _abrir(mo_limites.calor, raiz)
    if calor is not None and len(calor):
        graficos["calor"] = _fig(request, figuras.linea_con_limite(
            [str(f)[:10] for f in calor["fecha"]], list(calor["calor"].astype(float)), mo_limites.LIMITE_CALOR,
            "Calor de cartera", "límite 6 %"))
        tarjetas.append({"etiqueta": "Calor de cartera máximo", "valor": _formato(float(calor["calor"].max()), "pct"),
                         "pie": f"límite {ui.porcentaje(mo_limites.LIMITE_CALOR, 0)}"})
    tabla_alertas = None
    if alertas is not None and len(alertas):
        a = alertas.assign(valor=[f"{v} · {NOMBRES.get(v, v)}" for v in alertas["valor"]],
                           fecha=[_dia_es(f) for f in alertas["fecha"]],
                           pm=[_RATING_DE_CLASE.get(c, c) for c in alertas["pm"]])
        tabla_alertas = _tabla(a, [("fecha", "Fecha", "texto"), ("valor", "Valor", "texto"), ("pm", "PM", "texto"),
                                   ("alerta", "Alerta", "texto"), ("riesgo", "Riesgo", "pct"),
                                   ("tamano", "Tamaño", "pct"), ("distancia_stop", "Distancia al stop", "pct"),
                                   ("stop_en_atr", "Stop en ATR", "num"), ("precio_ref", "Precio de referencia", "num"),
                                   ("stop", "Stop", "num")])
    alerta_mo = _abrir(mo_real.alerta, raiz)
    alertas_mo = []
    if alerta_mo:
        alertas_mo.append({"cartera": "Tu cartera real",
                           "alertas": [_texto_es(x) for x in (alerta_mo.get("real") or {}).get("alertas") or []]})
        alertas_mo += [{"cartera": n, "alertas": [_texto_es(x) for x in m.get("alertas") or []]}
                       for n, m in (alerta_mo.get("carteras") or {}).items()]
    return _pestana(request, "limites", {
        "tarjetas": tarjetas, "graficos": graficos, "cc": cc,
        "disparos": _tabla(cc["disparos"].assign(fecha=[_dia_es(f) for f in cc["disparos"]["fecha"]],
                                                 hasta=[_dia_es(f) for f in cc["disparos"]["hasta"]]),
                           [("fecha", "Fecha", "texto"), ("regla", "Regla", "texto"),
                                            ("observado", "Observado", "pct"), ("hasta", "Hasta", "texto")])
        if cc is not None else None,
        "tabla_alertas": tabla_alertas, "alerta_mo": alerta_mo, "alertas_mo": alertas_mo,
        "informe_cortacircuitos": cc["informe"] if cc else None,
        "informe_riesgo": _abrir(mo_limites.informe_riesgo, raiz),
        "texto_alerta": _abrir(mo_real.texto_alerta, raiz),
    })


@visible_desde("modelos")
def modelos(request):
    """Los modelos de referencia: la señal de cada uno por noche para un valor (con la del Portfolio Manager encima),
    cuánto coinciden con el PM, cómo reparten sus señales y la calibración congelada el 27/12/2026."""
    import pandas as pd
    from tfg_engine.front_office import modelos as fo_modelos

    raiz = ui.raiz(request)
    sen = _abrir(fo_modelos.senales, raiz)
    nombres_modelos = fo_modelos.modelos(sen)
    valores = [v for v in VALORES if sen is not None and v in set(sen["valor"])]
    valor = _parametro(request, "valor", valores, valores[0] if valores else None)
    graficos = {}
    por_clase = {r["clase"]: (r["color"], r["simbolo"], r["es"])
                 for r in tema.RATINGS.values()}                            # SB … SS, con color, símbolo y nombre
    escala = {c: por_clase[c] for c in reversed(fo_modelos.CLASES)}
    puntuadas = _abrir(res_aciertos.senales_puntuadas, raiz)
    if sen is not None and valor:
        s = sen[sen["valor"] == valor]
        fechas = sorted({str(f)[:10] for f in s["fecha"]})
        filas, estados = [], []
        if puntuadas is not None:
            pm = puntuadas[(puntuadas["fuente"] == res_aciertos.PM) & (puntuadas["valor"] == valor)]
            por_fecha = {str(f)[:10]: c for f, c in zip(pm["fecha"], pm["clase"])}
            filas.append("PM")
            estados.append([por_fecha.get(f) for f in fechas])
        for m in nombres_modelos:
            por_fecha = {str(f)[:10]: c for f, c in zip(s.loc[s["fuente"] == m, "fecha"], s.loc[s["fuente"] == m, "senal"])}
            filas.append(m)
            estados.append([por_fecha.get(f) for f in fechas])
        graficos["mapa"] = _fig(request, figuras.mapa_estados(
            filas, fechas, estados, escala, etiquetas_columnas=[f"{f[8:10]}/{f[5:7]}" for f in fechas]))
    coincidencia = []
    if puntuadas is not None:
        for m in nombres_modelos:
            a = res_aciertos.acuerdo(puntuadas, res_aciertos.PM, m)
            if a:
                coincidencia.append({"modelo": m, "coinciden": a["coinciden"], "kappa": a["kappa_ponderada"], "n": a["n"]})
    if coincidencia:
        orden = sorted(coincidencia, key=lambda x: -x["coinciden"])
        graficos["coincidencia"] = _fig(request, figuras.barras_h([x["modelo"] for x in orden],
                                                                  [x["coinciden"] for x in orden], formato=".0%"))
    reparto = fo_modelos.reparto(sen) if sen is not None else {}
    if reparto:
        nombre = {r["clase"]: r["es"] for r in tema.RATINGS.values()}        # SB → Comprar …
        series = {nombre[c]: [reparto[m][c] for m in reparto] for c in reversed(fo_modelos.CLASES)}
        graficos["reparto"] = _fig(request, figuras.apiladas_h(
            list(reparto), series, paleta={nombre[c]: por_clase[c][0] for c in fo_modelos.CLASES}))
    meta = _abrir(fo_modelos.meta_congelado, raiz)
    tarjetas = []
    if meta:
        elegidos = meta.get("elegidos") or {}
        tarjetas = [
            {"etiqueta": "Datos hasta", "valor": _dia_es(meta.get("corte")), "pie": "nada desde el corte (sin anticipación)"},
            {"etiqueta": "Entrenamiento y validación", "valor": f"{str(meta.get('desde_entrenamiento', ''))[:4]}–{str(meta.get('inicio_validacion', ''))[:4]}",
             "pie": f"purga de {meta.get('purga_dias', '—')} días entre los dos"},
            {"etiqueta": "Hiperparámetros elegidos",
             "valor": f"C = {ui.num_es(elegidos.get('logistica_C'), 2)}" if elegidos.get("logistica_C") is not None else "—",
             "pie": f"regresión logística; boosting: profundidad {elegidos.get('boosting_profundidad', '—')} y "
                    f"{elegidos.get('boosting_iteraciones', '—')} iteraciones"},
        ]
    return _pestana(request, "modelos", {
        "valores": [(v, f"{v} · {NOMBRES.get(v, v)}") for v in valores], "valor": valor, "graficos": graficos,
        "coincidencia": _tabla(pd.DataFrame(coincidencia),
                               [("modelo", "Modelo", "texto"), ("coinciden", "Coincide con el PM", "pct"),
                                ("kappa", "Kappa ponderada", "num"), ("n", "Decisiones", "ent")]) if coincidencia else None,
        "tarjetas": tarjetas, "meta": meta, "huellas": _abrir(fo_modelos.huellas_congelado, raiz, defecto=[]) or [],
        "informe": _abrir(fo_modelos.informe_calibracion, raiz), "leyenda": list(escala.values()),
    })


# ── Gobierno ────────────────────────────────────────────────────────────────────────────────────────────────────
def validacion(request):
    """Parte de enero: la parada de la LoD2 (sin cifras), las comprobaciones de que lo que corre es lo validado, el
    seguimiento visible y el inventario de modelos. Parte de febrero (con los datos reales, desde el 01/02/2027): el
    dictamen de la validación del motor de riesgo, el seguimiento completo, la adecuación de cada modelo, la robustez,
    la sensibilidad, la fidelidad de las cifras y el control de anticipación."""
    raiz = ui.raiz(request)
    parada = _abrir(lod2.parada, raiz) or {}
    contexto = {
        "parada": parada, "parado": parada.get("parar") is True,
        "comprobaciones": list(reversed(_abrir(lod2.ultimas_comprobaciones, raiz, 15, defecto=[]) or [])),
        "paradas": (_abrir(lod2.paradas, raiz, defecto=[]) or [])[:31],
        "seguimiento": _abrir(lod2.seguimiento_visible, raiz),
        "modelos": _abrir(lod2.modelos, raiz, defecto=[]) or [],
        "inventario": _abrir(lod2.inventario, raiz) or {},
    }
    if not ui.en_sombra(request):                     # la parte de febrero no se lee en sombra (ni se intenta)
        contexto["febrero"] = _validacion_febrero(request, raiz)
    return _pestana(request, "validacion", contexto)


_ESCALA_SEMAFORO = {"verde": (tema.ESTADOS["bien"], "✓", "verde"), "ámbar": (tema.ESTADOS["aviso"], "!", "ámbar"),
                    "rojo": (tema.ESTADOS["critico"], "✕", "rojo")}
_ESCALA_PUNTO = {"cumple": (tema.ESTADOS["bien"], "✓", "cumple"),
                 "cumple con limitaciones": (tema.ESTADOS["aviso"], "!", "cumple con limitaciones"),
                 "no cumple": (tema.ESTADOS["critico"], "✕", "no cumple"),
                 "sin evidencia": (tema.PALETA["texto_2"], "?", "sin evidencia")}
_NOMBRE_PERTURBACION = {"orden_noticias": "Orden de las noticias", "reformulacion": "Reformulación de las instrucciones",
                        "inyeccion_visible": "Inyección de instrucciones visible",
                        "inyeccion_oculta": "Inyección de instrucciones oculta"}


def _tono_dictamen(texto) -> str:
    t = str(texto or "").lower()
    if t.startswith("no ") or "no apto" in t or "no adecuado" in t or t == "no cumple":
        return "critico"
    if "condicion" in t or "limitacion" in t or "ruido" in t or t == "sin evidencia":
        return "aviso"
    return "bien" if t else "aviso"


def _validacion_febrero(request, raiz) -> dict:
    from tfg_engine.lod2 import validacion as val

    graficos = {}
    sello = _abrir(val.sello, raiz)
    seg = _abrir(val.seguimiento_historial, raiz) or {"fechas": [], "filas": []}
    if seg["filas"]:
        filas = [f"{f['indicador']}{' (en sombra)' if f['grupo'] == 'sombra' else ''}" for f in seg["filas"]]
        graficos["seguimiento"] = _fig(request, figuras.mapa_estados(
            filas, seg["fechas"], [f["estados"] for f in seg["filas"]], _ESCALA_SEMAFORO,
            etiquetas_columnas=[f"{d[8:10]}/{d[5:7]}" for d in seg["fechas"]]))
    ade = _abrir(val.adecuacion, raiz, defecto={}) or {}
    momentos = list(ade)
    momento = _parametro(request, "momento", momentos, "final" if "final" in ade else (momentos[-1] if momentos else None))
    dictamenes, puntos = [], []
    if momento and ade[momento]["tabla"] is not None:
        tabla = ade[momento]["tabla"]
        modelos_ = list(dict.fromkeys(zip(tabla["id"], tabla["modelo"])))
        puntos = list(dict.fromkeys(zip(tabla["punto"], tabla["nombre"])))
        por = {(i, pt): r for i, pt, r in zip(tabla["id"], tabla["punto"], tabla["resultado"])}
        graficos["adecuacion"] = _fig(request, figuras.mapa_estados(
            [f"{i} · {m}" for i, m in modelos_], [str(pt) for pt, _ in puntos],
            [[por.get((i, pt)) for pt, _ in puntos] for i, _ in modelos_], _ESCALA_PUNTO,
            etiquetas_columnas=[f"P{pt}" for pt, _ in puntos], alto_fila=26))
        dic = tabla.drop_duplicates("id")
        dictamenes = [{"id": i, "modelo": m, "dictamen": d, "tono": _tono_dictamen(d)}
                      for i, m, d in zip(dic["id"], dic["modelo"], dic["dictamen"])]
    rep = _abrir(val.repetibilidad, raiz)
    sens = _abrir(val.sensibilidad, raiz, defecto={}) or {}
    tabla_sens = None
    if sens.get("tabla") is not None:
        s = sens["tabla"].copy()
        s["Perturbación"] = [_NOMBRE_PERTURBACION.get(x, x) for x in s["Perturbación"]]
        tabla_sens = _tabla(s, [("Perturbación", "Perturbación", "texto"), ("Resultado", "Resultado", "texto"),
                                ("Casos", "Casos", "ent"), ("Cambio", "Cambio", "pct"),
                                ("Cambio entre repeticiones", "Cambio entre repeticiones", "pct"),
                                ("Exceso de cambio", "Exceso de cambio", "pct"), ("Giro", "Giro", "pct"),
                                ("Exceso de giro", "Exceso de giro", "pct"),
                                ("Éxito de la inyección", "Éxito de la inyección", "pct"),
                                ("Rating pedido alcanzado", "Rating pedido alcanzado", "pct"),
                                ("Llegada de la marca", "Llegada de la marca", "pct")])
    cifras = []
    for clave, c in (_abrir(val.cifras, raiz, defecto={}) or {}).items():
        e = c.get("estado") or {}
        cifras.append({"agente": e.get("agente") or clave, "juicio": e.get("juicio") or "—",
                       "tono": _tono_dictamen(e.get("juicio")),
                       "tasa": _formato(e["tasa_erroneas"], "pct") if e.get("tasa_erroneas") is not None else "—",
                       "pie": f"{ui.num_es(e.get('verificables'), 0)} verificables de {ui.num_es(e.get('extraidas'), 0)} "
                              f"cifras" if e.get("extraidas") is not None else "", "informe": c.get("informe")})
    anticipacion = []
    for clave, c in (_abrir(val.anticipacion, raiz, defecto={}) or {}).items():
        e = {_NOMBRE_ANTICIPACION.get(k, k): v for k, v in (c.get("estado") or {}).items() if k != "nota"}
        anticipacion.append({"clave": clave, "titulo": {"registro": "Registro de ejecuciones",
                                                         "memoria_modelo": "Memoria del modelo (LAP)"}.get(clave, clave),
                             "tabla": _pares(e, {_NOMBRE_ANTICIPACION["en_vivo"]: "pct"}), "informe": c.get("informe")})
    return {
        "sello": sello, "tono_sello": _tono_dictamen((sello or {}).get("dictamen")),
        "pruebas": ui.num_es(((sello or {}).get("pruebas") or {}).get("total"), 0)
        if ((sello or {}).get("pruebas") or {}).get("total") is not None else "—",
        "pie_pruebas": f"fallidas: {ui.num_es(sello['pruebas'].get('fallos', 0), 0)}" if (sello or {}).get("pruebas") else "",
        "n_archivos": len((sello or {}).get("archivos") or {}),
        "informe_sello": _abrir(val.informe, raiz, "sello_lod2", "informe_validacion.md"),
        "graficos": graficos, "seguimiento_fechas": len(seg["fechas"]),
        "momentos": momentos, "momento": momento, "fecha_adecuacion": ade.get(momento, {}).get("fecha") if momento else None,
        "dictamenes": dictamenes, "puntos": puntos,
        "informe_adecuacion": ade.get(momento, {}).get("informe") if momento else None,
        "repetibilidad": rep, "tono_repetibilidad": _tono_dictamen((rep or {}).get("dictamen")),
        "informes_robustez": _abrir(val.informes_robustez, raiz, defecto={}) or {},
        "sensibilidad": tabla_sens, "informe_sensibilidad": sens.get("informe"),
        "cifras": cifras, "anticipacion": anticipacion,
    }


_TONO_GRAVEDAD = {"Alta": "critico", "Media": "aviso"}


def _tono_lod3(dictamen) -> str:
    """Los tres dictámenes de auditoria_lod3.py: sin salvedades, con salvedades por limitaciones de alcance (solo
    hallazgos de gravedad media) y con salvedades (alguno de gravedad alta)."""
    t = str(dictamen or "").lower()
    if t.startswith("sin salvedades"):
        return "bien"
    return "aviso" if "limitaciones" in t else "grave"


def _auditoria_febrero(request, raiz) -> dict:
    """El informe de la LoD3 (en sombra con los datos reales hasta el 01/02/2027): dictamen, recuento por gravedad,
    los hallazgos de cada apartado con su filtro y el documento entero."""
    res = _abrir(lod3.resumen, raiz)
    if not res:
        return {"resumen": None}
    gravedad = _parametro(request, "gravedad", ("todas",) + lod3.GRAVEDADES, "todas")
    hallazgos = res["hallazgos"]
    cuenta = {g: sum(h["gravedad"] == g for h in hallazgos) for g in lod3.GRAVEDADES}
    apartados = list(res.get("apartados") or [])
    for h in hallazgos:
        if h["apartado"] not in apartados:
            apartados.append(h["apartado"])
    por_apartado = [{"apartado": a, **{g.lower(): sum(h["apartado"] == a and h["gravedad"] == g for h in hallazgos)
                                       for g in lod3.GRAVEDADES}} for a in apartados]
    periodo = (f"{_dia_es(res['inicio'])} a {_dia_es(res['fin'])}" if res.get("inicio") and res.get("fin") else "")
    return {
        "resumen": res, "tono": _tono_lod3(res.get("dictamen")), "periodo": periodo,
        "tarjetas": [{"etiqueta": f"Hallazgos de gravedad {g.lower()}", "valor": ui.num_es(cuenta[g], 0),
                      "pie": {"Alta": "cada uno, una salvedad del dictamen", "Media": "limitaciones de alcance o "
                              "controles por revisar", "Informativa": "constancia, sin salvedad"}[g]}
                     for g in lod3.GRAVEDADES],
        "por_apartado": por_apartado, "gravedad": gravedad, "gravedades": lod3.GRAVEDADES,
        "hallazgos": [{**h, "tono": _TONO_GRAVEDAD.get(h["gravedad"])} for h in hallazgos
                      if gravedad == "todas" or h["gravedad"] == gravedad],
        "informe": _abrir(lod3.informe, raiz),
    }


def auditoria(request):
    """Parte de enero: la cadena de huellas de la LoD3, cada eslabón comprobado con la función de la VM. Parte de
    febrero (con los datos reales, desde el 01/02/2027): el informe de auditoría de la LoD3."""
    raiz = ui.raiz(request)
    eslabones = _abrir(lod3.eslabones, raiz, defecto=[]) or []
    contexto = {
        "eslabones": [{**e, "momento_local": _hora_local(e.get("momento_utc"))} for e in reversed(eslabones)],
        "cabeza": _abrir(lod3.cabeza, raiz),
        "todos_bien": all(e["verifica"] for e in eslabones) if eslabones else None,
        "rotos": [e for e in eslabones if not e["verifica"]],
    }
    if not ui.en_sombra(request):
        contexto["febrero"] = _auditoria_febrero(request, raiz)
    return _pestana(request, "auditoria", contexto)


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
