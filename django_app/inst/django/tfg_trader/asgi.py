"""Punto de entrada ASGI (no se usa: la aplicación se sirve con waitress, que es WSGI)."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tfg_trader.settings")
application = get_asgi_application()
