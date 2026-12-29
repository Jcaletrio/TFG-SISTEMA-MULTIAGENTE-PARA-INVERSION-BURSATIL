"""URL del proyecto: las de myapp, los estáticos (servidos por la propia aplicación: es local y sin Internet) y el panel
de administración solo con --dev."""

from django.conf import settings
from django.contrib.staticfiles.views import serve
from django.urls import include, path, re_path


def estaticos(request, path):
    # insecure=True: sin DEBUG, Django no sirve estáticos; aquí no hay otro servidor y todo es local (127.0.0.1)
    respuesta = serve(request, path, insecure=True)
    # no-cache: el navegador pregunta cada vez si el archivo ha cambiado (si no, 304 sin cuerpo). Sin esto, Chrome
    # siguió usando un app.js de la víspera y la pantalla de Trade Republic se quedó en «Enviando la notificación…».
    respuesta["Cache-Control"] = "no-cache"
    return respuesta


urlpatterns = [
    re_path(r"^static/(?P<path>.*)$", estaticos),
    path("", include("myapp.urls")),
]

if settings.DEV:
    from django.contrib import admin

    urlpatterns.insert(0, path("admin/", admin.site.urls))
