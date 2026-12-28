"""Ayudas de las pruebas: un usuario, una sesión con los tres pasos hechos y el reloj fijado."""

from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model

ZONA = ZoneInfo("Europe/Madrid")
CONTRASENA = "una-contraseña-larga-de-prueba"


def crear_usuario(nombre="javier"):
    return get_user_model().objects.create_user(nombre, password=CONTRASENA, first_name="Javier")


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
