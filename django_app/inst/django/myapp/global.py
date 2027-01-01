"""
Usuarios y acceso (sección 5 de docs/PROMPT_DJANGO_APP.md): iniciar sesión, recuperar la contraseña, crear un usuario,
conectar con Trade Republic (pantalla 5.4), cambiar el teléfono y el PIN, elegir los datos (pantalla 5.5) y Mi cuenta
(6.15).

«global» es palabra reservada de Python: este módulo se carga con importlib.import_module("myapp.global").

Reglas (fase 2):
  · Error siempre genérico. 5 fallos con el mismo usuario en 15 minutos lo bloquean 15 minutos, contados desde el
    quinto; cuentan iniciar sesión y recuperar la contraseña, y un acierto (o el cambio desde la consola) lo libera.
    Cada intento queda anotado en IntentoAcceso (fecha, usuario escrito, resultado), nunca la contraseña.
  · 10 códigos de recuperación XXXX-XXXX con hash (make_password, Argon2) y de un solo uso; generar otros anula los
    anteriores. Los códigos en claro solo se enseñan una vez y no se guardan en ningún sitio.
  · Alta, como un registro completo: código de `run_django_app.py --codigo-alta` (15 minutos, un solo uso), nombre,
    usuario, contraseña, teléfono y PIN. El Key Vault lo encuentra la aplicación (key_vault.buscar_key_vault). Antes de
    guardar nada, Trade Republic comprueba el teléfono y el PIN: te llega la notificación y la confirmas en el móvil.
    Solo entonces se guardan en Key Vault el teléfono, el PIN y la sesión para la VM, se crea el usuario y se entra con
    el anillo en verde. Si Trade Republic no los acepta, no se guarda nada ni se gasta el código. En la base de datos
    solo queda el teléfono enmascarado; mientras se espera la confirmación, la contraseña solo está como hash y el
    teléfono y el PIN solo en la memoria del trabajo.
  · Iniciar sesión lanza la conexión real con Trade Republic (tfg_engine/trade_republic/conexion.py): el anillo solo se
    pone en verde cuando confirmas en el móvil, y la sesión nueva queda en Key Vault para la VM. De 23:00 a 23:30, de
    lunes a viernes, no se pide otra sesión (la VM la está usando para leer la cartera). Con --demo todo es simulado y Key Vault es un doble.
  · Las vistas con secretos llevan sensitive_post_parameters y sensitive_variables: ni una página de error de Django
    enseñaría la contraseña, el teléfono, el PIN ni los códigos.
"""

from __future__ import annotations

import json
import math
import secrets
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_POST

from tfg_engine.datos import sincronizar as sinc
from tfg_engine.datos.modo import MODOS, PRUEBA, REAL
from tfg_engine.trade_republic import conexion, key_vault
from tfg_engine.trade_republic.conexion import ALTA, CAMBIO, ENTRADA, Trabajo, TrabajoReal, TrabajoSimulado

from . import ui
from .forms import (FormularioAcceso, FormularioAlta, FormularioCambiarContrasena, FormularioCodigosNuevos,
                    FormularioRecuperar, FormularioTelefonoYPin)
from .models import CodigoAlta, CodigoRecuperacion, ConexionTR, IntentoAcceso, Perfil, Sincronizacion

ERROR_GENERICO = "Usuario o contraseña incorrectos"
ERROR_RECUPERAR = "Usuario o código de recuperación incorrectos"
ERROR_ALTA = ("El código de alta no vale o ha caducado. Genera otro en la consola: "
              "python run_django_app.py --codigo-alta")
MAX_FALLOS = 5
BLOQUEO = timedelta(minutes=15)
VALIDEZ_ALTA = timedelta(minutes=15)
N_CODIGOS = 10
ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"            # sin 0/O ni 1/I, que se confunden al copiarlos
CUENTAN = (IntentoAcceso.INICIAR, IntentoAcceso.RECUPERAR, IntentoAcceso.CONSOLA)
KEY_VAULT_DEMO = "https://kv-demo.vault.azure.net"
# Claves de la sesión que son de un modo: se vacían al cambiar de modo
CLAVES_DE_MODO = ("datos_", "diario_previa", "historico")
SIN_CUENTA = ("Este usuario no tiene guardada su cuenta de Trade Republic. Guárdala con «Cambiar el teléfono y el "
              "PIN».")
NOMBRE_OCUPADO = "Mientras confirmabas en el móvil se ha creado otro usuario con ese nombre: vuelve al formulario y elige otro."
_HASH_FICTICIO: str | None = None


# ── intentos y bloqueo ──────────────────────────────────────────────────────────────────────────────────────────
def anotar(usuario: str, tipo: str, resultado: str) -> None:
    IntentoAcceso.objects.create(fecha=ui.ahora(), usuario=(usuario or "")[:150], tipo=tipo, resultado=resultado)


def fin_del_bloqueo(usuario: str):
    """Hasta cuándo está bloqueado ese usuario, o None. Se mira el usuario tal como se escribe (sin distinguir
    mayúsculas), exista o no: así el bloqueo no dice qué usuarios existen."""
    ahora = ui.ahora()
    intentos = IntentoAcceso.objects.filter(usuario__iexact=usuario, tipo__in=CUENTAN, fecha__lte=ahora)
    ultimo_bien = (intentos.filter(resultado=IntentoAcceso.BIEN).order_by("-fecha")
                   .values_list("fecha", flat=True).first())
    fallos = intentos.filter(resultado=IntentoAcceso.MAL)
    if ultimo_bien is not None:
        fallos = fallos.filter(fecha__gt=ultimo_bien)
    fechas = list(fallos.order_by("-fecha").values_list("fecha", flat=True)[:MAX_FALLOS])
    if len(fechas) < MAX_FALLOS or fechas[0] - fechas[-1] > BLOQUEO:
        return None
    fin = fechas[0] + BLOQUEO
    return fin if ahora < fin else None


def mensaje_bloqueo(fin) -> str:
    minutos = max(1, math.ceil((fin - ui.ahora()).total_seconds() / 60))
    return (f"Demasiados intentos fallidos con este usuario. Vuelve a probar dentro de {minutos} "
            f"minuto{'' if minutos == 1 else 's'}.")


# ── códigos ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _codigo(grupos: int) -> str:
    return "-".join("".join(secrets.choice(ALFABETO) for _ in range(4)) for _ in range(grupos))


def _hash_ficticio() -> str:
    global _HASH_FICTICIO
    if _HASH_FICTICIO is None:
        _HASH_FICTICIO = make_password(secrets.token_hex(8))
    return _HASH_FICTICIO


@sensitive_variables("claros")
def codigos_nuevos(usuario) -> list[str]:
    """10 códigos de recuperación nuevos, que anulan los anteriores. Devuelve los claros para enseñarlos una vez."""
    claros = [_codigo(2) for _ in range(N_CODIGOS)]
    ahora = ui.ahora()
    with transaction.atomic():
        usuario.codigos_recuperacion.all().delete()
        CodigoRecuperacion.objects.bulk_create(
            CodigoRecuperacion(usuario=usuario, hash=make_password(c), creado=ahora) for c in claros)
    return claros


def codigos_que_quedan(usuario) -> int:
    return usuario.codigos_recuperacion.filter(usado__isnull=True).count()


def texto_quedan(n: int) -> str:
    if n == 0:
        return "No te quedan códigos de recuperación: genera otros en Mi cuenta en cuanto entres."
    return f"Te queda{'' if n == 1 else 'n'} {n} código{'' if n == 1 else 's'} de recuperación."


@sensitive_variables("codigo")
def _buscar_codigo_recuperacion(usuario, codigo: str):
    """El código de recuperación del usuario que coincide (o None). Siempre compara 10 hashes, tenga el usuario los
    códigos que tenga o no exista, para que el tiempo de respuesta no lo delate."""
    pendientes = list(usuario.codigos_recuperacion.filter(usado__isnull=True)) if usuario else []
    acierto = None
    for c in pendientes:
        if check_password(codigo, c.hash) and acierto is None:
            acierto = c
    for _ in range(max(0, N_CODIGOS - len(pendientes))):
        check_password(codigo, _hash_ficticio())
    return acierto


def crear_codigo_alta():
    """Código de alta de un solo uso, válido 15 minutos (lo imprime --codigo-alta). Borra los caducados sin usar."""
    ahora = ui.ahora()
    CodigoAlta.objects.filter(usado__isnull=True, caduca__lte=ahora).delete()
    claro = _codigo(3)
    CodigoAlta.objects.create(hash=make_password(claro), creado=ahora, caduca=ahora + VALIDEZ_ALTA)
    return claro, ahora + VALIDEZ_ALTA


@sensitive_variables("codigo")
def _buscar_codigo_alta(codigo: str):
    for c in CodigoAlta.objects.filter(usado__isnull=True, caduca__gt=ui.ahora()):
        if check_password(codigo, c.hash):
            return c
    return None


def _pagina_codigos(request, usuario, claros, base, volver, volver_texto):
    return render(request, "myapp/acceso/codigos.html", {
        "codigos": claros, "nombre_usuario": usuario.username, "fecha": ui.ahora(),
        "base_plantilla": base, "volver": volver, "volver_texto": volver_texto,
    })


# ── Key Vault ───────────────────────────────────────────────────────────────────────────────────────────────────
def _key_vault_del_sistema() -> str:
    """El Key Vault del sistema: con --demo uno inventado; si no, el que encuentra la aplicación en Azure."""
    return KEY_VAULT_DEMO if settings.DEMO else key_vault.buscar_key_vault()


def _key_vault_para_pantalla(usuario=None) -> tuple[str, str]:
    """(URL, error en claro): el del perfil del usuario si lo tiene; si no, el que se encuentra."""
    perfil = getattr(usuario, "perfil", None) if usuario is not None else None
    if perfil is not None and perfil.key_vault:
        return perfil.key_vault, ""
    try:
        return _key_vault_del_sistema(), ""
    except key_vault.ErrorKeyVault as e:
        return "", str(e)


# ── Trade Republic: los trabajos de la pantalla 5.4 ─────────────────────────────────────────────────────────────
def _clave_sesion(request) -> str:
    if not request.session.session_key:
        request.session.save()
    return request.session.session_key


def _trabajo_entrada(request) -> Trabajo:
    """Al iniciar sesión: el teléfono y el PIN salen de Key Vault. En la ventana de la mañana, solo se mira si la sesión
    guardada vale."""
    ahora = ui.ahora()
    if settings.DEMO:
        return TrabajoSimulado(inicio=ahora)
    perfil = getattr(request.user, "perfil", None)
    if perfil is None or not perfil.key_vault:
        return Trabajo(ENTRADA, ahora).fallar("sin_cuenta", SIN_CUENTA)
    return TrabajoReal(ENTRADA, ahora, perfil.key_vault, solo_comprobar=conexion.en_ventana_lectura(ahora))


@sensitive_variables("telefono", "pin")
def _trabajo_con_credenciales(tipo: str, telefono: str, pin: str, url: str) -> Trabajo:
    """Alta o cambio: Trade Republic comprueba el teléfono y el PIN escritos; solo si los acepta se guardan."""
    ahora = ui.ahora()
    if settings.DEMO:
        def guardar_en_el_doble(trabajo):
            boveda = key_vault.demo().para(url)
            boveda.guardar(key_vault.SECRETO_TELEFONO, telefono)
            boveda.guardar(key_vault.SECRETO_PIN, pin)
        trabajo = TrabajoSimulado(inicio=ahora, tipo=tipo, al_bien=guardar_en_el_doble)
    else:
        trabajo = TrabajoReal(tipo, ahora, url, credenciales=(telefono, pin))
    trabajo.key_vault, trabajo.mascara = url, key_vault.enmascarar(telefono)
    return trabajo


def _sin_ventana(ahora) -> str:
    """El aviso de la ventana de la mañana si ahora no se puede pedir una sesión nueva (nunca con --demo)."""
    return conexion.VENTANA_NUEVA if not settings.DEMO and conexion.en_ventana_lectura(ahora) else ""


def _empezar_trade_republic(request) -> Trabajo:
    """Arranca en segundo plano el inicio de sesión de Trade Republic de la entrada."""
    for clave in ("tr_ok", "tr_hasta"):
        request.session.pop(clave, None)
    return conexion.REGISTRO.iniciar(_clave_sesion(request), _trabajo_entrada(request))


def _pagina_tr(request, trabajo: Trabajo):
    """La pantalla del anillo (5.4) para la entrada, el alta o el cambio del teléfono y el PIN."""
    perfil = getattr(request.user, "perfil", None) if request.user.is_authenticated else None
    telefono = trabajo.mascara or (perfil.telefono_enmascarado if perfil else "")
    alta_ = trabajo.tipo == ALTA
    return render(request, "myapp/trade_republic/conectar.html", {
        "trabajo": trabajo,
        "simulado": trabajo.simulado,
        "telefono": telefono or ("+34 *** *** ***" if trabajo.simulado else ""),
        "titulo": "Comprobar tu cuenta de Trade Republic" if alta_ or trabajo.tipo == CAMBIO
        else "Conexión con Trade Republic (solo lectura)",
        "url_estado": "/acceso/alta/estado/" if alta_ else "/trade-republic/estado/",
        "url_codigo": "/acceso/alta/codigo/" if alta_ else "/trade-republic/codigo/",
        "url_reintentar": "/trade-republic/reintentar/" if trabajo.tipo == ENTRADA else "",
        "dentro": bool(request.session.get("tr_ok")),
    })


def _estado_json(trabajo: Trabajo | None, siguiente: str) -> dict:
    if trabajo is None:
        return {"estado": "error", "mensaje": "No hay ningún inicio de sesión en marcha.", "segundos": None,
                "hasta": None, "motivo": "sin_trabajo"}
    datos = trabajo.estado(ui.ahora())
    if datos["estado"] == "bien":
        datos["siguiente"] = siguiente
    return datos


def _recibir_codigo(request, trabajo):
    ok = trabajo is not None and trabajo.recibir_codigo(request.POST.get("codigo", "").strip())
    return JsonResponse({"ok": ok}, status=200 if ok else 400)


# ── 5.1 Iniciar sesión ──────────────────────────────────────────────────────────────────────────────────────────
@sensitive_post_parameters("contrasena")
def iniciar_sesion(request):
    if request.user.is_authenticated and request.method == "GET":
        return redirect("/")
    formulario = FormularioAcceso(request.POST or None)
    error = None
    if request.method == "POST":
        if not formulario.is_valid():
            return render(request, "myapp/acceso/iniciar.html", {"formulario": formulario, "error": ERROR_GENERICO})
        nombre = formulario.cleaned_data["usuario"]
        fin = fin_del_bloqueo(nombre)
        if fin:
            anotar(nombre, IntentoAcceso.INICIAR, IntentoAcceso.BLOQUEADO)
            error = mensaje_bloqueo(fin)
        else:
            usuario = authenticate(request, username=nombre, password=formulario.cleaned_data["contrasena"])
            if usuario is not None:
                anotar(nombre, IntentoAcceso.INICIAR, IntentoAcceso.BIEN)
                login(request, usuario)
                # el mismo envío arranca Trade Republic: la notificación ya está llegando al abrir la 5.4
                _empezar_trade_republic(request)
                return redirect("/trade-republic/conectar/")
            anotar(nombre, IntentoAcceso.INICIAR, IntentoAcceso.MAL)
            fin = fin_del_bloqueo(nombre)
            error = mensaje_bloqueo(fin) if fin else ERROR_GENERICO
    return render(request, "myapp/acceso/iniciar.html", {"formulario": formulario, "error": error})


# ── 5.2 ¿Has olvidado tu contraseña? ────────────────────────────────────────────────────────────────────────────
@sensitive_post_parameters("codigo", "contrasena", "repetir")
@sensitive_variables("datos", "codigo")
def recuperar(request):
    formulario = FormularioRecuperar(request.POST or None)
    error = None
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        nombre = datos["usuario"]
        fin = fin_del_bloqueo(nombre)
        if fin:
            anotar(nombre, IntentoAcceso.RECUPERAR, IntentoAcceso.BLOQUEADO)
            error = mensaje_bloqueo(fin)
        else:
            try:
                validate_password(datos["contrasena"])       # antes de mirar el código: no gasta nada si no vale
            except ValidationError as e:
                formulario.add_error("contrasena", e)
            else:
                usuario = get_user_model().objects.filter(username=nombre, is_active=True).first()
                codigo = _buscar_codigo_recuperacion(usuario, datos["codigo"])
                if codigo is None:
                    anotar(nombre, IntentoAcceso.RECUPERAR, IntentoAcceso.MAL)
                    fin = fin_del_bloqueo(nombre)
                    error = mensaje_bloqueo(fin) if fin else ERROR_RECUPERAR
                else:
                    try:
                        validate_password(datos["contrasena"], usuario)     # ahora también contra su nombre
                    except ValidationError as e:
                        formulario.add_error("contrasena", e)
                    else:
                        with transaction.atomic():
                            gastado = CodigoRecuperacion.objects.filter(
                                pk=codigo.pk, usado__isnull=True).update(usado=ui.ahora())
                            if gastado:
                                usuario.set_password(datos["contrasena"])
                                usuario.save(update_fields=["password"])
                        if gastado:
                            anotar(nombre, IntentoAcceso.RECUPERAR, IntentoAcceso.BIEN)
                            messages.success(request, f"Contraseña cambiada. {texto_quedan(codigos_que_quedan(usuario))}")
                            return redirect("/acceso/")
                        error = ERROR_RECUPERAR
    return render(request, "myapp/acceso/recuperar.html", {"formulario": formulario, "error": error})


# ── 5.3 Crear un nuevo usuario ──────────────────────────────────────────────────────────────────────────────────
@sensitive_post_parameters("codigo_alta", "contrasena", "repetir", "telefono", "pin")
@sensitive_variables("datos")
def alta(request):
    formulario = FormularioAlta(request.POST or None)
    url, error_kv = _key_vault_para_pantalla()
    error = None
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        nombre = datos["usuario"]
        codigo = _buscar_codigo_alta(datos["codigo_alta"])
        if codigo is None:
            anotar(nombre, IntentoAcceso.ALTA, IntentoAcceso.MAL)
            error = ERROR_ALTA
        else:
            Usuario = get_user_model()
            if Usuario.objects.filter(username__iexact=nombre).exists():
                formulario.add_error("usuario", "Ya hay un usuario con ese nombre.")
            try:
                validate_password(datos["contrasena"], Usuario(username=nombre, first_name=datos["nombre"]))
            except ValidationError as e:
                formulario.add_error("contrasena", e)
            if not formulario.errors:
                error = error_kv or _sin_ventana(ui.ahora())
                if not error:
                    trabajo = _trabajo_con_credenciales(ALTA, datos["telefono"], datos["pin"], url)
                    # lo que hace falta para crear el usuario cuando confirmes: la contraseña, solo como hash
                    trabajo.pendiente = {"nombre": datos["nombre"], "usuario": nombre,
                                         "hash": make_password(datos["contrasena"]), "codigo": codigo.pk}
                    conexion.REGISTRO.iniciar(_clave_sesion(request), trabajo)
                    return redirect("/acceso/alta/conectar/")
    return render(request, "myapp/acceso/alta.html", {
        "formulario": formulario, "error": error, "error_kv": error_kv,
        "key_vault_nombre": key_vault.nombre_vault(url) if url else "",
    })


def _trabajo_de_alta(request):
    clave = request.session.session_key
    trabajo = conexion.REGISTRO.obtener(clave) if clave else None
    return trabajo if trabajo is not None and trabajo.tipo == ALTA else None


def alta_conectar(request):
    trabajo = _trabajo_de_alta(request)
    if trabajo is None:
        return redirect("/acceso/alta/")
    if trabajo.visto and request.user.is_authenticated:
        return redirect("/acceso/alta/codigos/")
    return _pagina_tr(request, trabajo)


def _crear_usuario_del_alta(trabajo):
    """Con Trade Republic confirmado: gasta el código, crea el usuario y su perfil. (usuario, error)."""
    p, ahora = trabajo.pendiente, ui.ahora()
    Usuario = get_user_model()
    with transaction.atomic():
        if Usuario.objects.filter(username__iexact=p["usuario"]).exists():
            return None, NOMBRE_OCUPADO
        if not CodigoAlta.objects.filter(pk=p["codigo"], usado__isnull=True).update(usado=ahora):
            return None, ERROR_ALTA
        usuario = Usuario(username=p["usuario"], first_name=p["nombre"], password=p["hash"])
        usuario.save()
        Perfil.objects.create(usuario=usuario, key_vault=trabajo.key_vault, telefono_enmascarado=trabajo.mascara,
                              creado=ahora)
    anotar(p["usuario"], IntentoAcceso.ALTA, IntentoAcceso.BIEN)
    trabajo.pendiente = {}
    return usuario, None


def _anotar_conexion(datos: dict, tipo: str, simulado: bool) -> None:
    """Deja constancia de una conexión correcta con Trade Republic (cuándo y hasta cuándo vale la sesión guardada para
    la VM). Solo horas: ni el teléfono ni la sesión."""
    try:
        hasta = datetime.fromisoformat(datos["hasta"]) if datos.get("hasta") else None
    except (TypeError, ValueError):
        hasta = None
    ConexionTR.objects.create(fecha=ui.ahora(), hasta=hasta, tipo=tipo, simulado=bool(simulado))


def alta_estado(request):
    trabajo = _trabajo_de_alta(request)
    datos = _estado_json(trabajo, "/acceso/alta/codigos/")
    if trabajo is not None and datos["estado"] == "bien" and not trabajo.visto:
        usuario, error = _crear_usuario_del_alta(trabajo)
        if error:
            trabajo.fallar("alta", error)
            return JsonResponse(_estado_json(trabajo, ""))
        trabajo.visto = True
        vieja = request.session.session_key
        login(request, usuario)                       # dentro con el anillo en verde: una sola notificación
        request.session["tr_ok"] = True
        request.session["tr_hasta"] = datos["hasta"]
        request.session["tr_simulado"] = bool(trabajo.simulado)   # con --demo: no vale en el arranque normal
        request.session["alta_codigos"] = True
        _anotar_conexion(datos, ConexionTR.ALTA, trabajo.simulado)
        conexion.REGISTRO.trasladar(vieja, _clave_sesion(request))
    return JsonResponse(datos)


@require_POST
def alta_codigo(request):
    return _recibir_codigo(request, _trabajo_de_alta(request))


@sensitive_variables("claros")
def alta_codigos(request):
    """Los 10 códigos de recuperación, una sola vez, justo después del alta."""
    if not request.user.is_authenticated or not request.session.pop("alta_codigos", False):
        return redirect("/")
    claros = codigos_nuevos(request.user)
    return _pagina_codigos(request, request.user, claros, "myapp/base_acceso.html", "/datos/elegir/", "Continuar")


def cerrar_sesion(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if request.session.session_key:
        conexion.REGISTRO.olvidar(request.session.session_key)
    logout(request)                                   # vacía la sesión: modo, Trade Republic y datos en memoria
    return redirect("/acceso/")


# ── 6.15 Mi cuenta ──────────────────────────────────────────────────────────────────────────────────────────────
@sensitive_post_parameters("c-actual", "c-contrasena", "c-repetir", "g-actual")
@sensitive_variables("datos", "claros")
def cuenta(request):
    usuario = request.user
    form_contrasena = FormularioCambiarContrasena(prefix="c")
    form_codigos = FormularioCodigosNuevos(prefix="g")
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "contrasena":
            form_contrasena = FormularioCambiarContrasena(request.POST, prefix="c")
            if form_contrasena.is_valid():
                datos = form_contrasena.cleaned_data
                if not usuario.check_password(datos["actual"]):
                    anotar(usuario.username, IntentoAcceso.CUENTA, IntentoAcceso.MAL)
                    form_contrasena.add_error("actual", "La contraseña actual no es correcta.")
                else:
                    try:
                        validate_password(datos["contrasena"], usuario)
                    except ValidationError as e:
                        form_contrasena.add_error("contrasena", e)
                    else:
                        usuario.set_password(datos["contrasena"])
                        usuario.save(update_fields=["password"])
                        update_session_auth_hash(request, usuario)        # no te echa de la sesión
                        anotar(usuario.username, IntentoAcceso.CUENTA, IntentoAcceso.BIEN)
                        messages.success(request, "Contraseña cambiada.")
                        return redirect("/cuenta/")
        elif accion == "codigos":
            form_codigos = FormularioCodigosNuevos(request.POST, prefix="g")
            if form_codigos.is_valid():
                if not usuario.check_password(form_codigos.cleaned_data["actual"]):
                    anotar(usuario.username, IntentoAcceso.CUENTA, IntentoAcceso.MAL)
                    form_codigos.add_error("actual", "La contraseña actual no es correcta.")
                else:
                    claros = codigos_nuevos(usuario)
                    anotar(usuario.username, IntentoAcceso.CUENTA, IntentoAcceso.BIEN)
                    return _pagina_codigos(request, usuario, claros, "myapp/base.html", "/cuenta/",
                                           "Volver a Mi cuenta")
    perfil = getattr(usuario, "perfil", None)
    return render(request, "myapp/cuenta.html", {
        "perfil": perfil,
        "key_vault_nombre": key_vault.nombre_vault(perfil.key_vault) if perfil else "",
        "quedan": codigos_que_quedan(usuario),
        "n_codigos": N_CODIGOS,
        "form_contrasena": form_contrasena,
        "form_codigos": form_codigos,
    })


# ── 5.4 Trade Republic ──────────────────────────────────────────────────────────────────────────────────────────
def _siguiente(request, trabajo: Trabajo | None = None) -> str:
    if trabajo is not None and trabajo.tipo == CAMBIO and request.session.get("modo"):
        return "/cuenta/"
    return "/" if request.session.get("modo") else "/datos/elegir/"


def tr_conectar(request):
    trabajo = conexion.REGISTRO.obtener(_clave_sesion(request))
    if trabajo is None or trabajo.visto or trabajo.tipo == ALTA:
        if request.session.get("tr_ok"):
            return redirect(_siguiente(request))
        trabajo = _empezar_trade_republic(request)
    return _pagina_tr(request, trabajo)


def tr_estado(request):
    trabajo = conexion.REGISTRO.obtener(_clave_sesion(request))
    if trabajo is not None and trabajo.tipo == ALTA:
        trabajo = None
    datos = _estado_json(trabajo, _siguiente(request, trabajo))
    if trabajo is not None and datos["estado"] == "bien" and not trabajo.visto:
        trabajo.visto = True
        request.session["tr_ok"] = True
        request.session["tr_hasta"] = datos["hasta"]
        request.session["tr_simulado"] = bool(trabajo.simulado)   # con --demo: no vale en el arranque normal
        _anotar_conexion(datos, ConexionTR.CAMBIO if trabajo.tipo == CAMBIO else ConexionTR.ENTRADA, trabajo.simulado)
        if trabajo.tipo == CAMBIO:
            perfil, _creado = Perfil.objects.get_or_create(usuario=request.user, defaults={"creado": ui.ahora()})
            perfil.key_vault, perfil.telefono_enmascarado = trabajo.key_vault, trabajo.mascara
            perfil.save(update_fields=["key_vault", "telefono_enmascarado"])
            messages.success(request, "Teléfono y PIN de Trade Republic guardados en Key Vault.")
    return JsonResponse(datos)


@require_POST
def tr_reintentar(request):
    _empezar_trade_republic(request)
    return JsonResponse({"ok": True})


@require_POST
def tr_codigo(request):
    return _recibir_codigo(request, conexion.REGISTRO.obtener(_clave_sesion(request)))


@sensitive_post_parameters("actual", "telefono", "pin")
@sensitive_variables("datos")
def tr_credenciales(request):
    """Cambiar el teléfono y el PIN de Trade Republic: se comprueban con Trade Republic antes de guardarlos."""
    formulario = FormularioTelefonoYPin(request.POST or None)
    url, error_kv = _key_vault_para_pantalla(request.user)
    error = None
    if request.method == "POST" and formulario.is_valid():
        datos = formulario.cleaned_data
        if not request.user.check_password(datos["actual"]):
            anotar(request.user.username, IntentoAcceso.CUENTA, IntentoAcceso.MAL)
            formulario.add_error("actual", "La contraseña no es correcta.")
        else:
            error = error_kv or _sin_ventana(ui.ahora())
            if not error:
                anotar(request.user.username, IntentoAcceso.CUENTA, IntentoAcceso.BIEN)
                trabajo = _trabajo_con_credenciales(CAMBIO, datos["telefono"], datos["pin"], url)
                conexion.REGISTRO.iniciar(_clave_sesion(request), trabajo)
                return redirect("/trade-republic/conectar/")
    return render(request, "myapp/trade_republic/credenciales.html", {
        "formulario": formulario, "error": error, "error_kv": error_kv,
        "key_vault_nombre": key_vault.nombre_vault(url) if url else "",
        "volver": "/cuenta/" if request.session.get("tr_ok") else "/trade-republic/conectar/",
    })


# ── 5.5 Elegir los datos ────────────────────────────────────────────────────────────────────────────────────────
def elegir_datos(request):
    if request.method == "POST":
        modo = request.POST.get("modo")
        if modo in MODOS and not (settings.DEMO and modo == REAL):
            anterior = request.session.get("modo")
            if anterior != modo:
                # al cambiar de modo se vacía cualquier dato del otro modo que estuviera en la sesión (también la
                # vista previa del diario, que lleva lo que escribiste con los datos reales)
                for clave in [k for k in request.session.keys() if k.startswith(CLAVES_DE_MODO)]:
                    del request.session[clave]
            request.session["modo"] = modo
            request.session.pop("historico", None)
            if modo == REAL and not settings.SIN_SINCRONIZAR:
                empezar_sincronizacion()                      # al elegir los datos reales se sincroniza sola
            return redirect("/")
    return render(request, "myapp/acceso/elegir_datos.html", {
        "real_disponible": not settings.DEMO,
        "en_sombra": ui.sombra.en_sombra(ui.ahora(), settings.FIN_SOMBRA),
        "PRUEBA": PRUEBA, "REAL": REAL,
    })


# ── Sincronización de los datos reales (regla 4) ───────────────────────────────────────────────────────────────────
# Corre en un hilo aparte: la página sigue funcionando y la línea de frescura dice «Sincronizando con Azure…» hasta que
# acaba (app.js pregunta a /datos/estado/ y recarga). Cada sincronización queda en la tabla Sincronizacion.
_SINC_CERROJO = threading.Lock()
_SINC: dict = {"hilo": None}
SINC_EN_HILO = True                     # las pruebas lo ponen a False: la sincronización corre dentro de la petición


def sincronizando() -> bool:
    hilo = _SINC["hilo"]
    return hilo is not None and hilo.is_alive()


def empezar_sincronizacion() -> bool:
    """Lanza la sincronización si no hay otra en marcha. Con --demo no hay datos reales ni Azure."""
    if settings.DEMO:
        return False
    if not SINC_EN_HILO:
        _sincronizar_en_hilo(cerrar=False)
        return True
    with _SINC_CERROJO:
        if sincronizando():
            return False
        hilo = threading.Thread(target=_sincronizar_en_hilo, name="sincronizacion", daemon=True)
        _SINC["hilo"] = hilo
        hilo.start()
        return True


def _sincronizar_en_hilo(cerrar: bool = True) -> None:
    from django.db import connection

    fila = Sincronizacion.objects.create(resultado="en_marcha")
    try:
        r = sinc.sincronizar(ahora=ui.ahora(), fin_sombra=settings.FIN_SOMBRA)
        fila.resultado, fila.archivos, fila.bytes = r.resultado, r.descargados, r.bytes
        fila.detalle, fila.manifiesto_sha256 = r.detalle(), r.manifiesto_sha256
    except Exception as e:                                   # sincronizar() no lanza; esto es por si acaso
        fila.resultado = "error"
        fila.detalle = json.dumps({"mensaje": f"La sincronización ha fallado ({type(e).__name__})."})
    finally:
        fila.fin = timezone.now()
        fila.save()
        if cerrar:                                           # el hilo cierra su conexión con la base de datos
            connection.close()


def _volver(request) -> str:
    destino = request.POST.get("siguiente") or "/"
    seguro = url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}, require_https=False)
    return destino if seguro and destino.startswith("/") else "/"


@require_POST
def actualizar_datos(request):
    if ui.modo_de(request) == REAL:
        request.session.pop("historico", None)
        empezar_sincronizacion()
    if request.headers.get("X-Requested-With") == "fetch":
        return JsonResponse({"sincronizando": sincronizando(), "frescura": ui.frescura(request)})
    return redirect(_volver(request))


def estado_datos(request):
    return JsonResponse({"sincronizando": sincronizando(), "frescura": ui.frescura(request)})


def _detalle(fila: Sincronizacion) -> dict:
    try:
        return json.loads(fila.detalle or "{}")
    except ValueError:
        return {}


def _carpeta_historica(fila: Sincronizacion) -> Path:
    return sinc.carpeta(sinc.HISTORIAL) / f"{fila.pk:05d}"


def historial(request):
    """Las sincronizaciones anteriores (el «Run History»): con «Ver así» la aplicación enseña los datos reales tal como
    estaban en una de ellas (se rehacen en datos_locales/historial/ con sus huellas; la sombra se sigue aplicando)."""
    if request.method == "POST":
        if request.POST.get("accion") == "volver":
            request.session.pop("historico", None)
            return redirect("/cuenta/historial/")
        if not str(request.POST.get("id", "")).isdigit():
            messages.error(request, "Esa sincronización no se puede volver a ver.")
            return redirect("/cuenta/historial/")
        fila = get_object_or_404(Sincronizacion, pk=int(request.POST["id"]), resultado__in=("bien", "con_fallos"))
        manifiesto = _detalle(fila).get("manifiesto")
        if ui.modo_de(request) != REAL or not manifiesto:
            messages.error(request, "Esa sincronización no se puede volver a ver.")
            return redirect("/cuenta/historial/")
        carpeta = _carpeta_historica(fila)
        if not carpeta.is_dir():
            n = sinc.restaurar(sinc.carpeta(sinc.MANIFIESTOS) / manifiesto, carpeta)
            if n == 0:
                if carpeta.exists():
                    shutil.rmtree(carpeta, ignore_errors=True)
                messages.error(request, "No quedan los archivos de esa sincronización.")
                return redirect("/cuenta/historial/")
        request.session["historico"] = fila.pk
        return redirect("/")
    filas = []
    # Las sincronizaciones son de los datos reales: con los datos de prueba no se enseñan (regla de los dos modos)
    for fila in (Sincronizacion.objects.all()[:200] if ui.modo_de(request) == REAL else []):
        d = _detalle(fila)
        filas.append({"fila": fila, "mensaje": d.get("mensaje", ""), "sin_cambios": d.get("sin_cambios"),
                      "fallos": len(d.get("fallos", [])), "se_puede_ver": bool(d.get("manifiesto"))
                      and fila.resultado in ("bien", "con_fallos")})
    return render(request, "myapp/historial.html", {"filas": filas, "historico": request.session.get("historico"),
                                                    "es_real": ui.modo_de(request) == REAL})


# ── consola (run_django_app.py) ─────────────────────────────────────────────────────────────────────────────────
def consola_codigo_alta(escribir=print) -> int:
    claro, caduca = crear_codigo_alta()
    escribir(f"Código de alta: {claro}")
    escribir(f"Vale para un solo usuario hasta las {caduca.astimezone(ui.sombra.ZONA):%H:%M} (15 minutos). "
             "Escríbelo en «Crear un nuevo usuario».")
    return 0


@sensitive_variables("nueva", "repetida")
def consola_cambiar_contrasena(nombre: str, pedir=None, escribir=print) -> int:
    """Cambia la contraseña desde la consola (para quien no tiene códigos de recuperación). Libera el bloqueo."""
    if pedir is None:
        import getpass
        pedir = getpass.getpass
    usuario = get_user_model().objects.filter(username=nombre).first()
    if usuario is None:
        escribir(f"No hay ningún usuario «{nombre}». Los usuarios se crean en «Crear un nuevo usuario».")
        return 1
    for _ in range(3):
        nueva = pedir("Nueva contraseña (no se ve al escribir): ")
        repetida = pedir("Repítela: ")
        if nueva != repetida:
            escribir("No coinciden. Otra vez.")
            continue
        try:
            validate_password(nueva, usuario)
        except ValidationError as e:
            escribir("No vale: " + " ".join(e.messages))
            continue
        usuario.set_password(nueva)
        usuario.save(update_fields=["password"])
        anotar(nombre, IntentoAcceso.CONSOLA, IntentoAcceso.BIEN)
        escribir("Contraseña cambiada. Ya puedes iniciar sesión (si el usuario estaba bloqueado, ya no lo está).")
        return 0
    escribir("Sin cambios: tres intentos sin una contraseña válida.")
    return 1
