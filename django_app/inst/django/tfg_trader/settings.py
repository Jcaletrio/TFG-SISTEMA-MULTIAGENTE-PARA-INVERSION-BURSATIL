"""
Ajustes de la aplicación Django del TFG (sección 8 de docs/PROMPT_DJANGO_APP.md).

Corre solo en el portátil de Javier, en http://127.0.0.1:8000, servida con waitress por run_django_app.py. DEBUG y el
panel de administración solo con --dev. La SECRET_KEY se genera en el primer arranque dentro de datos_locales/
(fuera de git). La base de datos solo guarda usuarios, códigos con hash e historiales: los datos del estudio se leen de
los archivos (copia local de Blob o datos_demo/), nunca se guardan aquí.
"""

from __future__ import annotations

import os
import secrets
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from django.utils.csp import CSP

INST_DJANGO = Path(__file__).resolve().parents[1]          # django_app/inst/django
APP = INST_DJANGO.parents[1]                                # django_app
REPO = APP.parent
DATOS_LOCALES = APP / "datos_locales"
REGISTROS = DATOS_LOCALES / "registros"
REGISTROS.mkdir(parents=True, exist_ok=True)

DEV = os.environ.get("TFG_DJANGO_DEV") == "1"               # --dev
DEMO = os.environ.get("TFG_DJANGO_DEMO") == "1"             # --demo: solo datos de prueba, sin Azure
SIN_SINCRONIZAR = os.environ.get("TFG_DJANGO_SIN_SINCRONIZAR") == "1"   # --sin-sincronizar
DEBUG = DEV
PRUEBAS = sys.argv[1:2] == ["test"]                         # manage.py test: no se escribe en el registro real

# Fin de la sombra del plan pre-registrado (H4). Si alguien lo cambia, run_django_app.py lo avisa y lo anota.
FIN_SOMBRA = datetime(2027, 2, 1, 0, 0, tzinfo=ZoneInfo("Europe/Madrid"))
# El análisis final (24/02/2027): hasta entonces faltan etiquetas a 15 sesiones y los contrastes reales son provisionales
ANALISIS_FINAL = datetime(2027, 2, 24, 0, 0, tzinfo=ZoneInfo("Europe/Madrid"))


def _clave_secreta() -> str:
    ruta = DATOS_LOCALES / "secret_key.txt"
    if not ruta.exists():
        ruta.write_text(secrets.token_urlsafe(64), encoding="utf-8")
        try:
            os.chmod(ruta, 0o600)                           # en Windows basta con que esté en la carpeta del usuario
        except OSError:
            pass
    return ruta.read_text(encoding="utf-8").strip()


SECRET_KEY = _clave_secreta()
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "myapp",
]
if DEV:
    INSTALLED_APPS.insert(0, "django.contrib.admin")

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "myapp.middleware.CabecerasSeguridad",
    "myapp.middleware.PasoObligatorio",
]

ROOT_URLCONF = "tfg_trader.urls"
WSGI_APPLICATION = "tfg_trader.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.csp",
                "myapp.ui.contexto",
            ],
        },
    },
]

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": DATOS_LOCALES / "app.sqlite3"}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Contraseñas: Argon2 y al menos 12 caracteres
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "/acceso/"

LANGUAGE_CODE = "es-es"
TIME_ZONE = "Europe/Madrid"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

# Sesión y cabeceras
SESSION_COOKIE_AGE = 8 * 3600
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Strict"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Strict"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
# Solo recursos propios: todo (Plotly y las fuentes incluidos) va dentro de static/. Plotly pone estilos en línea.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "img-src": [CSP.SELF, "data:", "blob:"],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}

# Registros: un filtro tacha teléfonos, PIN, cookies y tokens antes de escribir nada
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"tacha": {"()": "myapp.middleware.TachaSensible"}},
    "formatters": {"simple": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {
        "consola": {"class": "logging.StreamHandler", "filters": ["tacha"], "formatter": "simple"},
        "archivo": {"class": "logging.handlers.RotatingFileHandler", "filename": REGISTROS / "app.log",
                    "maxBytes": 2_000_000, "backupCount": 5, "encoding": "utf-8", "filters": ["tacha"],
                    "formatter": "simple"},
    },
    "root": {"handlers": ["consola", "archivo"], "level": "INFO"},
    # «django» se declara para que no conserve el manejador de consola de Django (sin el filtro) con --dev
    "loggers": {"django": {"handlers": ["consola", "archivo"], "level": "INFO", "propagate": False},
                "django.request": {"level": "WARNING"}, "waitress": {"level": "WARNING"}},
}
if PRUEBAS:
    LOGGING["handlers"]["archivo"] = {"class": "logging.NullHandler"}
