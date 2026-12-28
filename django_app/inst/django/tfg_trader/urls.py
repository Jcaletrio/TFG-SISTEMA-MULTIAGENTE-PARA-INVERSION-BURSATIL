"""URL del proyecto: las de myapp, los estáticos (servidos por la propia aplicación: es local y sin Internet) y el panel
de administración solo con --dev."""

from django.conf import settings
from django.contrib.staticfiles.views import serve
from django.urls import include, path, re_path


def estaticos(request, path):
    # insecure=True: sin DEBUG, Django no sirve estáticos; aquí no hay otro servidor y todo es local (127.0.0.1)
    return serve(request, path, insecure=True)


urlpatterns = [
    re_path(r"^static/(?P<path>.*)$", estaticos),
    path("", include("myapp.urls")),
]

if settings.DEV:
    from django.contrib import admin

    urlpatterns.insert(0, path("admin/", admin.site.urls))
