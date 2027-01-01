"""
Piezas de seguridad de la aplicación (secciones 5 y 8 de docs/PROMPT_DJANGO_APP.md):

  PasoObligatorio     nadie entra al programa sin los tres pasos: usuario de la aplicación, Trade Republic
                      confirmado y modo de datos elegido. Cualquier URL lleva a la pantalla que falte.
  CabecerasSeguridad  cabeceras que Django no pone solo (permisos del navegador, sin caché de las páginas).
  TachaSensible       filtro de logging: tacha lo que tenga forma de teléfono, PIN, cookie o token.
"""

from __future__ import annotations

import logging
import re

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect

from tfg_engine.datos.modo import MODOS, PRUEBA

ACCESO = "/acceso/"
TR_CONECTAR = "/trade-republic/conectar/"
TR = "/trade-republic/"
ELEGIR = "/datos/elegir/"
LIBRES = ("/static/", ACCESO, "/salir/", "/favicon.ico")


class PasoObligatorio:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ruta = request.path
        if ruta.startswith(LIBRES) or (settings.DEV and ruta.startswith("/admin/")):
            return self.get_response(request)
        es_ajax = request.headers.get("x-requested-with") == "fetch"
        if not request.user.is_authenticated:
            return JsonResponse({"error": "sin sesión"}, status=401) if es_ajax else redirect(ACCESO)
        if request.session.get("tr_ok") and request.session.get("tr_simulado") and not settings.DEMO:
            # una conexión simulada (--demo) no vale en el arranque normal: la sesión de la VM no se ha renovado
            for clave in ("tr_ok", "tr_hasta", "tr_simulado"):
                request.session.pop(clave, None)
        if not request.session.get("tr_ok"):
            if ruta.startswith(TR):
                return self.get_response(request)
            return JsonResponse({"error": "falta Trade Republic"}, status=403) if es_ajax else redirect(TR_CONECTAR)
        modo = request.session.get("modo")
        if settings.DEMO and modo not in (None, PRUEBA):
            # --demo nunca enseña datos reales
            request.session["modo"] = modo = PRUEBA
        if modo not in MODOS:
            if ruta == ELEGIR or ruta.startswith(TR):
                return self.get_response(request)
            return JsonResponse({"error": "falta el modo"}, status=403) if es_ajax else redirect(ELEGIR)
        return self.get_response(request)


class CabecerasSeguridad:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        respuesta.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        respuesta.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if not request.path.startswith("/static/"):
            respuesta.headers["Cache-Control"] = "no-store"
        return respuesta


# ── registros ───────────────────────────────────────────────────────────────────────────────────────────────────
_PATRONES = (
    # un número largo (teléfono), pero no una fecha AAAA-MM-DD ni un trozo de otro número
    (re.compile(r"(?<!\d)(?!\d{4}-\d{2}-\d{2}(?!\d))\+?\d[\d\s().-]{7,}\d"), "[teléfono tachado]"),
    (re.compile(r"(?i)\b(pin|contrase(?:ñ|n)a|password|passwd)\b\s*[:=]?\s*\S+"), r"\1 [tachado]"),
    (re.compile(r"(?i)\b(bearer|token|cookie|set-cookie|session(?:id)?|tr_session|sk-ant-)[\s:=]*[\w.\-/+=]{6,}"),
     r"\1 [tachado]"),
    (re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"), "[jwt tachado]"),
    (re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"), "[secreto tachado]"),
)


def tachar(texto: str) -> str:
    for patron, cambio in _PATRONES:
        texto = patron.sub(cambio, texto)
    return texto


class TachaSensible(logging.Filter):
    """Reescribe el mensaje ya formateado sin nada que parezca un teléfono, un PIN, una cookie o un token."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            mensaje = record.getMessage()
        except Exception:
            mensaje = str(record.msg)
        record.msg, record.args = tachar(mensaje), ()
        if record.exc_info and record.exc_info[1] is not None:
            # de una excepción solo queda su tipo (como hace tr_lectura): su texto puede llevar datos
            record.msg += f" [{type(record.exc_info[1]).__name__}]"
            record.exc_info, record.exc_text = None, None
        return True
