"""Cierre (fase 7): lo que encontró la revisión independiente y las filas de la sección 8 que faltaban.

- Una conexión simulada (--demo) no vale en el arranque normal: la sesión de la VM no se ha renovado.
- El Historial solo enseña sincronizaciones con los datos reales, y un id raro no da un error 500.
- Al cambiar de modo se vacía la vista previa del diario (lleva lo que escribiste con los datos reales).
- CSRF de verdad, waitress solo en 127.0.0.1, el aviso si cambia FIN_SOMBRA y las órdenes de la VM sin red.
- Con el estudio de prueba completo (django_app/datos_demo/, si existe): las 14 pestañas se ven sin ningún lector
  que falle, y los contrastes principales salen «No concluyente» (los datos de prueba son neutros).
"""

import importlib.util
import io
import logging
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path
from unittest import mock, skipUnless

from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from myapp.models import Sincronizacion
from tfg_engine.datos import demo, rutas
from tfg_engine.datos.modo import PRUEBA, REAL
from tfg_engine.vm import maquina

from .utiles import CONTRASENA, crear_usuario, dentro

APP = Path(settings.APP)


class ConexionSimulada(TestCase):
    def _con_tr_simulado(self):
        dentro(self.client, modo=PRUEBA)
        s = self.client.session
        s["tr_simulado"] = True
        s.save()

    @override_settings(DEMO=False)
    def test_sin_demo_vuelve_a_pedir_trade_republic(self):
        self._con_tr_simulado()
        r = self.client.get("/cuenta/")
        self.assertRedirects(r, "/trade-republic/conectar/", fetch_redirect_response=False)
        self.assertNotIn("tr_ok", self.client.session)
        self.assertNotIn("tr_simulado", self.client.session)

    @override_settings(DEMO=True)
    def test_con_demo_sigue_valiendo(self):
        self._con_tr_simulado()
        self.assertEqual(self.client.get("/cuenta/").status_code, 200)
        self.assertTrue(self.client.session.get("tr_ok"))

    @override_settings(DEMO=False)
    def test_una_conexion_real_vale_sin_demo(self):
        dentro(self.client, modo=PRUEBA)
        self.assertEqual(self.client.get("/cuenta/").status_code, 200)


class Historial(TestCase):
    def setUp(self):
        Sincronizacion.objects.create(inicio=timezone.now() - timedelta(hours=1), fin=timezone.now(),
                                      resultado="bien", archivos=88, bytes=300_000, detalle="{}",
                                      manifiesto_sha256="ab12" * 16)

    def test_con_los_datos_de_prueba_no_se_ensenan_las_reales(self):
        dentro(self.client, modo=PRUEBA)
        r = self.client.get("/cuenta/historial/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "ab12ab12")
        self.assertContains(r, "Solo con los datos reales")

    @override_settings(SIN_SINCRONIZAR=True)
    def test_con_los_datos_reales_si(self):
        dentro(self.client, modo=REAL)
        self.assertContains(self.client.get("/cuenta/historial/"), "ab12ab12")

    def test_un_id_raro_no_da_error(self):
        dentro(self.client, modo=REAL)
        for raro in ("abc", "", "1; drop", "-1"):
            r = self.client.post("/cuenta/historial/", {"id": raro})
            self.assertEqual(r.status_code, 302, raro)


class CambioDeModo(TestCase):
    def test_se_vacia_la_vista_previa_del_diario(self):
        dentro(self.client, modo=REAL)
        s = self.client.session
        s["diario_previa"] = {"tipo": "decision", "campos": {"motivo": "lo que escribí con los datos reales"}}
        s["historico"] = 7
        s.save()
        self.client.post("/datos/elegir/", {"modo": PRUEBA})
        self.assertNotIn("diario_previa", self.client.session)
        self.assertNotIn("historico", self.client.session)
        self.assertEqual(self.client.session["modo"], PRUEBA)


class Seguridad(TestCase):
    def test_csrf_de_verdad(self):
        crear_usuario()
        cliente = Client(enforce_csrf_checks=True)
        r = cliente.post("/acceso/", {"username": "javier", "password": CONTRASENA})
        self.assertEqual(r.status_code, 403)

    def test_la_sesion_caduca(self):
        self.assertEqual(settings.SESSION_COOKIE_AGE, 8 * 3600)
        self.assertTrue(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)
        self.assertEqual(settings.CSRF_COOKIE_SAMESITE, "Strict")


def _arranque():
    spec = importlib.util.spec_from_file_location("run_django_app_prueba", APP / "run_django_app.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class Arranque(SimpleTestCase):
    def test_waitress_solo_en_127_0_0_1(self):
        texto = (APP / "run_django_app.py").read_text(encoding="utf-8")
        llamadas = [l for l in texto.splitlines() if "serve(" in l and "def " not in l]
        self.assertTrue(llamadas)
        for l in llamadas:
            self.assertIn('host="127.0.0.1"', l)
        # El ejecutor de pruebas de Django añade «testserver»; fuera de las pruebas solo quedan estos dos.
        self.assertEqual([h for h in settings.ALLOWED_HOSTS if h != "testserver"], ["127.0.0.1", "localhost"])

    def test_avisa_si_cambia_fin_sombra(self):
        arranque = _arranque()
        salida = io.StringIO()
        with override_settings(FIN_SOMBRA=settings.FIN_SOMBRA - timedelta(days=10)), redirect_stdout(salida), \
                self.assertLogs("tfg.sombra", level="WARNING"):
            arranque.comprobar_fin_sombra()
        self.assertIn("ATENCIÓN: FIN_SOMBRA", salida.getvalue())

    def test_sin_aviso_con_la_fecha_del_plan(self):
        arranque = _arranque()
        salida = io.StringIO()
        with redirect_stdout(salida):
            arranque.comprobar_fin_sombra()
        self.assertEqual(salida.getvalue(), "")


class VMSinRed(SimpleTestCase):
    def test_un_corte_de_red_da_un_mensaje_claro(self):
        import requests

        class Credencial:
            def get_token(self, *_):
                return mock.Mock(token="t")

        class SinRed:
            def request(self, *a, **k):
                raise requests.exceptions.ConnectionError("sin red")

        vm = maquina.AzureVM(suscripcion="00000000-0000-0000-0000-000000000000", credencial=Credencial(),
                             http=SinRed())
        with self.assertRaises(maquina.ErrorAzure) as e:
            vm.estado()
        self.assertIn("No se ha podido llegar a Azure", str(e.exception))


@skipUnless(demo.info() is not None, "sin django_app/datos_demo/ (se genera con --generar-demo)")
class ConElEstudioDePruebaCompleto(TestCase):
    """Con los datos que generan los scripts del repositorio (no el estudio ligero de las otras pruebas)."""

    def setUp(self):
        dentro(self.client, modo=PRUEBA)

    def test_las_catorce_pestanas_sin_ningun_lector_que_falle(self):
        from myapp.ui import PESTANAS

        for p in PESTANAS:
            with self.assertNoLogs("myapp", level="WARNING"):
                r = self.client.get(p.url)
            self.assertEqual(r.status_code, 200, p.slug)
            self.assertContains(r, "DATOS DE PRUEBA", msg_prefix=p.slug)

    def test_las_pestanas_de_resultados_tienen_graficos(self):
        for slug in ("rendimiento", "aciertos", "hipotesis", "fuentes", "riesgo", "limites", "modelos"):
            r = self.client.get(f"/pestana/{slug}/")
            self.assertTrue(r.context.get("graficos"), slug)

    def test_los_contrastes_principales_salen_no_concluyentes(self):
        r = self.client.get("/pestana/hipotesis/")
        principales = r.context["principal"]
        self.assertTrue(principales)
        for f in principales:
            self.assertTrue(str(f["decision"]).startswith("No concluyente"), f"{f.get('contraste')}: {f['decision']}")
