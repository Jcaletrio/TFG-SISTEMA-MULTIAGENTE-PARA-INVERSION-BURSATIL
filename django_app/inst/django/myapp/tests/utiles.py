"""Ayudas de las pruebas: un usuario, una sesión con los tres pasos hechos, el reloj fijado y un Trade Republic falso."""

import time
from datetime import datetime
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model

ZONA = ZoneInfo("Europe/Madrid")
CONTRASENA = "una-contraseña-larga-de-prueba"
TELEFONO, PIN, KV = "+34600111222", "7395", "https://kv-prueba.vault.azure.net"


def crear_usuario(nombre="javier", perfil=False):
    usuario = get_user_model().objects.create_user(nombre, password=CONTRASENA, first_name="Javier")
    if perfil:
        from myapp.models import Perfil
        Perfil.objects.create(usuario=usuario, key_vault=KV, telefono_enmascarado="+34 6** *** *22",
                              creado=datetime.now(ZONA))
    return usuario


def dentro(cliente, modo=None, tr=True):
    """Deja al cliente dentro: usuario, Trade Republic confirmado y, si se da, el modo elegido."""
    usuario = get_user_model().objects.filter(username="javier").first() or crear_usuario()
    cliente.force_login(usuario)
    sesion = cliente.session
    if tr:
        sesion["tr_ok"] = True
        sesion["tr_hasta"] = "2030-01-01T09:00:00+01:00"
    if modo:
        sesion["modo"] = modo
    sesion.save()
    return usuario


def reloj(anio, mes, dia, hora=12, minuto=0):
    """Fija el reloj de la aplicación (myapp.ui.ahora)."""
    return mock.patch("myapp.ui.ahora", return_value=datetime(anio, mes, dia, hora, minuto, tzinfo=ZONA))


def escribir_cookies(ruta, horas=24.0):
    """Un archivo de cookies de Trade Republic con el formato de pytr y una cookie de refresco que caduca en `horas`."""
    caduca = int(time.time() + horas * 3600)
    ruta.write_text("# Netscape HTTP Cookie File\n"
                    f".traderepublic.com\tTRUE\t/\tTRUE\t{caduca}\ttr_refresh\tvalor-de-prueba\n"
                    f".traderepublic.com\tTRUE\t/\tTRUE\t{caduca}\ttr_session\totro-valor\n", encoding="utf-8")


class ClienteTRFalso:
    """Trade Republic falso con la misma forma que el cliente de pytr: acepta TELEFONO y PIN y, al confirmar, escribe
    las cookies. `resultado` elige el camino: bien, rechazo, tiempo, autenticador, red, bloqueo o raro."""

    resultado = "bien"
    creados: list = []                       # una entrada por cliente creado (sin el teléfono ni el PIN)
    carpetas: list = []                      # dónde dejó las cookies cada uno (para ver que se borran)

    def __init__(self, telefono, pin, cookies):
        self._acepta = (telefono == TELEFONO and pin == PIN)
        self._cookies = cookies
        type(self).creados.append(self.resultado)
        type(self).carpetas.append(cookies.parent)

    def initiate_weblogin(self):
        import requests
        if self.resultado == "red":
            raise requests.ConnectionError("detalle-interno-secreto")
        if not self._acepta:
            raise requests.HTTPError("400 Client Error: detalle-interno-secreto",
                                     response=SimpleNamespace(status_code=400))
        return 121

    @property
    def weblogin_needs_authenticator(self):
        return self.resultado == "autenticador"

    def complete_weblogin(self, codigo=None):
        if self.resultado == "rechazo":
            raise ValueError("Unexpected login process status: 'REJECTED' detalle-interno-secreto")
        if self.resultado == "tiempo":
            raise TimeoutError("The login was not confirmed in time.")
        if self.resultado == "bloqueo":
            raise PermissionError("HTTP bloqueado: POST api.traderepublic.com/api/v1/orden")
        if self.resultado == "raro":
            raise RuntimeError("detalle-interno-secreto")
        if self.resultado == "autenticador" and codigo != "123456":
            raise ValueError("That authenticator code is not correct.")
        escribir_cookies(self._cookies)

    def settings(self):
        return {}


def tr_falso(resultado="bien"):
    """Cambia el Trade Republic falso de las pruebas por uno que sigue el camino `resultado`."""
    clase = type("ClienteTRFalso_" + resultado, (ClienteTRFalso,), {"resultado": resultado, "creados": [],
                                                                      "carpetas": []})
    return mock.patch("tfg_engine.trade_republic.conexion.FABRICA", clase), clase
