"""Pantallas: todas responden en el modo de prueba; Trade Republic simulado recorre sus estados; la galería solo con
--dev; la 5.5 sale tras confirmar Trade Republic."""

from datetime import datetime, timedelta

from django.test import TestCase, override_settings

from myapp import ui
from tfg_engine.trade_republic.conexion import TrabajoSimulado

from .utiles import ZONA, CONTRASENA, crear_usuario, dentro


class Pestanas(TestCase):
    def test_las_14_pestanas_responden_en_los_dos_modos(self):
        self.assertEqual(len(ui.PESTANAS), 14)
        for modo in ("prueba", "real"):
            dentro(self.client, modo=modo)
            for p in ui.PESTANAS:
                r = self.client.get(p.url)
                self.assertEqual(r.status_code, 200, f"{modo} {p.slug}")
                self.assertContains(r, p.pregunta, msg_prefix=p.slug)

    def test_una_pestana_que_no_existe(self):
        dentro(self.client, modo="prueba")
        self.assertEqual(self.client.get("/pestana/no-existe/").status_code, 404)

    def test_la_galeria_solo_con_dev_y_en_prueba(self):
        dentro(self.client, modo="prueba")
        self.assertEqual(self.client.get("/componentes/").status_code, 404)
        with override_settings(DEV=True):
            r = self.client.get("/componentes/")
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, "DATOS DE PRUEBA")
            dentro(self.client, modo="real")
            self.assertEqual(self.client.get("/componentes/").status_code, 404)


class TradeRepublicSimulado(TestCase):
    def test_recorre_los_estados_y_acaba_en_bien(self):
        t0 = datetime(2027, 1, 12, 9, tzinfo=ZONA)
        trabajo = TrabajoSimulado(inicio=t0)
        vistos = [trabajo.estado(t0 + timedelta(seconds=s))["estado"] for s in (0, 2, 6, 8)]
        self.assertEqual(vistos, ["enviando", "esperando", "comprobando", "bien"])
        final = trabajo.estado(t0 + timedelta(seconds=8))
        self.assertTrue(final["hasta"].startswith("2027-01-13T09:00"))

    def test_codigo_y_error(self):
        t0 = datetime(2027, 1, 12, 9, tzinfo=ZONA)
        con_codigo = TrabajoSimulado(inicio=t0, resultado="codigo")
        self.assertEqual(con_codigo.estado(t0 + timedelta(seconds=3))["estado"], "codigo")
        self.assertFalse(con_codigo.recibir_codigo("12a456"))
        self.assertTrue(con_codigo.recibir_codigo("123456"))
        self.assertEqual(con_codigo.estado(t0 + timedelta(seconds=9))["estado"], "bien")
        error = TrabajoSimulado(inicio=t0, resultado="error").estado(t0 + timedelta(seconds=9))
        self.assertEqual(error["estado"], "error")
        self.assertNotIn("Traceback", error["mensaje"])

    def test_de_la_5_1_a_la_5_5(self):
        crear_usuario()
        self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        self.assertContains(self.client.get("/trade-republic/conectar/"), "Conexión con Trade Republic (solo lectura)")
        # el simulado tarda unos segundos: se adelanta el reloj
        luego = datetime.now(ZONA) + timedelta(seconds=30)
        from unittest import mock
        with mock.patch("myapp.ui.ahora", return_value=luego):
            d = self.client.get("/trade-republic/estado/", headers={"x-requested-with": "fetch"}).json()
        self.assertEqual(d["estado"], "bien")
        self.assertTrue(self.client.session["tr_ok"])
        self.assertRedirects(self.client.get("/"), "/datos/elegir/", fetch_redirect_response=False)
