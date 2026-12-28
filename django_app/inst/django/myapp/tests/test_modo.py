"""Modo de datos: se elige en la 5.5, vive en la sesión, no se fuerza por la URL y --demo nunca da los reales."""

from django.test import TestCase, override_settings

from .utiles import dentro


class Modo(TestCase):
    def test_la_pantalla_tiene_los_dos_botones_sin_ninguno_marcado(self):
        dentro(self.client)
        r = self.client.get("/datos/elegir/")
        self.assertContains(r, "Datos de prueba")
        self.assertContains(r, "Datos reales")
        self.assertNotContains(r, "checked")

    def test_elegir_guarda_el_modo_en_la_sesion(self):
        dentro(self.client)
        r = self.client.post("/datos/elegir/", {"modo": "prueba"})
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        self.assertEqual(self.client.session["modo"], "prueba")

    def test_un_modo_desconocido_no_se_acepta(self):
        dentro(self.client)
        self.client.post("/datos/elegir/", {"modo": "otro"})
        self.assertNotIn("modo", self.client.session)

    def test_un_parametro_en_la_url_no_cambia_el_modo(self):
        dentro(self.client, modo="real")
        self.client.get("/?modo=prueba")
        self.client.get("/pestana/rendimiento/?modo=prueba")
        self.assertEqual(self.client.session["modo"], "real")

    def test_cambiar_de_modo_vacia_los_datos_del_otro(self):
        dentro(self.client, modo="prueba")
        s = self.client.session
        s["datos_cache"] = {"algo": 1}
        s.save()
        self.client.post("/datos/elegir/", {"modo": "real"})
        self.assertNotIn("datos_cache", self.client.session)
        self.assertEqual(self.client.session["modo"], "real")

    def test_la_pastilla_dice_el_modo(self):
        dentro(self.client, modo="prueba")
        self.assertContains(self.client.get("/"), "pastilla--prueba")
        dentro(self.client, modo="real")
        self.assertContains(self.client.get("/"), "pastilla--real")

    @override_settings(DEMO=True)
    def test_con_demo_no_hay_datos_reales(self):
        dentro(self.client)
        self.client.post("/datos/elegir/", {"modo": "real"})
        self.assertNotIn("modo", self.client.session)
        dentro(self.client, modo="real")
        self.client.get("/")
        self.assertEqual(self.client.session["modo"], "prueba")
