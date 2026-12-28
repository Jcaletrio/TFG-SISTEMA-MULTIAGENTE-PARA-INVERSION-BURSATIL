r"""Órdenes de Django para desarrollar (pruebas y migraciones). Para usar la aplicación: run_django_app.py.

  django_app\.venv\Scripts\python django_app\inst\django\manage.py test myapp
  django_app\.venv\Scripts\python django_app\inst\django\manage.py makemigrations myapp
"""

import os
import sys
from pathlib import Path

INST_DJANGO = Path(__file__).resolve().parent
APP = INST_DJANGO.parents[1]
# Las cachés de Python (__pycache__) van a datos_locales/: la aplicación no escribe nada en las carpetas
# selladas del repositorio (tfg/, api_key/…), ni siquiera al importar sus funciones.
sys.pycache_prefix = str(APP / "datos_locales" / "pycache")
for ruta in (INST_DJANGO, APP, APP.parent):          # myapp y tfg_trader, tfg_engine y el repositorio (solo lectura)
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tfg_trader.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
