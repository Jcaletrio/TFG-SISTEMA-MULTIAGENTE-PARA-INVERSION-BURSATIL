"""Seguridad: cabeceras, cookies, Argon2 y el filtro que tacha datos sensibles de los registros."""

import logging

from django.conf import settings
from django.contrib.auth.hashers import get_hasher
from django.test import SimpleTestCase, TestCase

from myapp.middleware import TachaSensible, tachar

from .utiles import CONTRASENA, crear_usuario, dentro


class Cabeceras(TestCase):
    def test_cabeceras_de_seguridad(self):
        r = self.client.get("/acceso/")
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        csp = r.headers["Content-Security-Policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")

    def test_cookies_estrictas(self):
        crear_usuario()
        r = self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        cookie = r.cookies[settings.SESSION_COOKIE_NAME]
        self.assertEqual(cookie["samesite"], "Strict")
        self.assertTrue(cookie["httponly"])

    def test_sin_debug_ni_admin(self):
        self.assertFalse(settings.DEBUG)
        dentro(self.client, modo="prueba")
        self.assertEqual(self.client.get("/admin/").status_code, 404)   # sin --dev, el panel no existe

    def test_los_estaticos_se_revalidan_siempre(self):
        """Sin no-cache, el navegador puede seguir con un app.js viejo después de actualizar la aplicación."""
        r = self.client.get("/static/myapp/js/app.js")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Cache-Control"], "no-cache")
        b"".join(r.streaming_content)
        r2 = self.client.get("/static/myapp/js/app.js", headers={"if-modified-since": r["Last-Modified"]})
        self.assertEqual(r2.status_code, 304)                              # sin cambios: sin volver a bajarlo

    def test_argon2(self):
        self.assertEqual(get_hasher().algorithm, "argon2")
        self.assertTrue(crear_usuario("otro").password.startswith("argon2"))


class Registros(SimpleTestCase):
    def test_tacha_telefono_pin_y_tokens(self):
        texto = tachar("Llamando al +34 600 111 222 con pin 1234 y Bearer abcdefghijklmnop.qrstu sk-ant-api03-xyzxyz")
        for secreto in ("600 111 222", "1234", "abcdefghijklmnop", "api03-xyzxyz"):
            self.assertNotIn(secreto, texto)

    def test_las_pruebas_no_escriben_en_el_registro_real(self):
        """manage.py test cambia el archivo de registro (datos_locales/registros/app.log) por uno nulo."""
        self.assertTrue(settings.PRUEBAS)
        self.assertEqual(settings.LOGGING["handlers"]["archivo"]["class"], "logging.NullHandler")
        raiz = logging.getLogger()
        self.assertFalse([h for h in raiz.handlers if isinstance(h, logging.FileHandler)])

    def test_de_una_excepcion_solo_queda_su_tipo(self):
        try:
            raise RuntimeError("cookie tr_session=SECRETO123456789")
        except RuntimeError as e:
            registro = logging.LogRecord("x", logging.ERROR, "", 0, "Falló Trade Republic", (), (type(e), e, None))
        TachaSensible().filter(registro)
        self.assertNotIn("SECRETO", registro.getMessage())
        self.assertIn("RuntimeError", registro.getMessage())
        self.assertIsNone(registro.exc_info)
