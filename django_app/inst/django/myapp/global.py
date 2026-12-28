"""
Usuarios y acceso (sección 5 de docs/PROMPT_DJANGO_APP.md): iniciar sesión, recuperar la contraseña, crear un usuario,
conectar con Trade Republic (pantalla 5.4) y elegir los datos (pantalla 5.5).

«global» es palabra reservada de Python: este módulo se carga con importlib.import_module("myapp.global").

Fase 1: iniciar sesión con los usuarios de Django (sin el bloqueo por intentos ni el registro de intentos, que son de
la fase 2), Trade Republic simulado (la conexión real es la fase 3) y la elección de los datos completa.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.http import HttpResponseNotAllowed, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from tfg_engine.datos.modo import MODOS, PRUEBA, REAL
from tfg_engine.trade_republic import conexion

from . import ui
from .forms import FormularioAcceso

ERROR_GENERICO = "Usuario o contraseña incorrectos"


def _clave_sesion(request) -> str:
    if not request.session.session_key:
        request.session.save()
    return request.session.session_key


def _empezar_trade_republic(request) -> None:
    """Arranca en segundo plano el inicio de sesión de Trade Republic (fase 1: simulado)."""
    for clave in ("tr_ok", "tr_hasta"):
        request.session.pop(clave, None)
    conexion.REGISTRO.iniciar(_clave_sesion(request), ui.ahora())
    request.session["tr_simulado"] = True


# ── 5.1 Iniciar sesión ──────────────────────────────────────────────────────────────────────────────────────────
def iniciar_sesion(request):
    if request.user.is_authenticated and request.method == "GET":
        return redirect("/")
    formulario = FormularioAcceso(request.POST or None)
    error = None
    if request.method == "POST":
        if formulario.is_valid():
            usuario = authenticate(request, username=formulario.cleaned_data["usuario"],
                                   password=formulario.cleaned_data["contrasena"])
            if usuario is not None:
                login(request, usuario)
                # el mismo envío arranca Trade Republic: la notificación ya está llegando al abrir la 5.4
                _empezar_trade_republic(request)
                return redirect("/trade-republic/conectar/")
        error = ERROR_GENERICO
    return render(request, "myapp/acceso/iniciar.html", {"formulario": formulario, "error": error})


def recuperar(request):
    return render(request, "myapp/acceso/pendiente.html", {
        "titulo": "¿Has olvidado tu contraseña?",
        "texto": "La recuperación con códigos de un solo uso se construye en la fase 2.",
    })


def alta(request):
    return render(request, "myapp/acceso/pendiente.html", {
        "titulo": "Crear un nuevo usuario",
        "texto": "El alta con código de alta, teléfono y PIN a Key Vault se construye en la fase 2.",
    })


def cerrar_sesion(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if request.session.session_key:
        conexion.REGISTRO.olvidar(request.session.session_key)
    logout(request)                                   # vacía la sesión: modo, Trade Republic y datos en memoria
    return redirect("/acceso/")


# ── 5.4 Trade Republic ──────────────────────────────────────────────────────────────────────────────────────────
def tr_conectar(request):
    if request.session.get("tr_ok"):
        return redirect("/datos/elegir/")
    if conexion.REGISTRO.obtener(_clave_sesion(request)) is None:
        _empezar_trade_republic(request)
    return render(request, "myapp/trade_republic/conectar.html", {
        "simulado": request.session.get("tr_simulado", False),
        "telefono": "+34 *** *** ***" if request.session.get("tr_simulado") else "",
    })


def tr_estado(request):
    trabajo = conexion.REGISTRO.obtener(_clave_sesion(request))
    if trabajo is None:
        return JsonResponse({"estado": "error", "mensaje": "No hay ningún inicio de sesión en marcha.",
                             "segundos": None, "hasta": None})
    datos = trabajo.estado(ui.ahora())
    if datos["estado"] == "bien":
        request.session["tr_ok"] = True
        request.session["tr_hasta"] = datos["hasta"]
    return JsonResponse(datos)


@require_POST
def tr_reintentar(request):
    _empezar_trade_republic(request)
    return JsonResponse({"ok": True})


@require_POST
def tr_codigo(request):
    trabajo = conexion.REGISTRO.obtener(_clave_sesion(request))
    ok = trabajo is not None and trabajo.recibir_codigo(request.POST.get("codigo", "").strip())
    return JsonResponse({"ok": ok}, status=200 if ok else 400)


# ── 5.5 Elegir los datos ────────────────────────────────────────────────────────────────────────────────────────
def elegir_datos(request):
    if request.method == "POST":
        modo = request.POST.get("modo")
        if modo in MODOS and not (settings.DEMO and modo == REAL):
            anterior = request.session.get("modo")
            if anterior != modo:
                # al cambiar de modo se vacía cualquier dato del otro modo que estuviera en la sesión
                for clave in [k for k in request.session.keys() if k.startswith("datos_")]:
                    del request.session[clave]
            request.session["modo"] = modo
            return redirect("/")
    return render(request, "myapp/acceso/elegir_datos.html", {
        "real_disponible": not settings.DEMO,
        "en_sombra": ui.sombra.en_sombra(ui.ahora(), settings.FIN_SOMBRA),
        "PRUEBA": PRUEBA, "REAL": REAL,
    })
