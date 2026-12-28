"""Acceso: inicio de sesión con error genérico y paso obligatorio (usuario → Trade Republic → modo)."""

from django.test import TestCase

from .utiles import CONTRASENA, crear_usuario, dentro


class InicioDeSesion(TestCase):
    def setUp(self):
        crear_usuario()

    def test_entra_con_lo_correcto_y_va_a_trade_republic(self):
        r = self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        self.assertRedirects(r, "/trade-republic/conectar/", fetch_redirect_response=False)

    def test_error_generico_con_lo_incorrecto(self):
        for datos in ({"usuario": "javier", "contrasena": "mal"}, {"usuario": "nadie", "contrasena": CONTRASENA}):
            r = self.client.post("/acceso/", datos)
            self.assertContains(r, "Usuario o contraseña incorrectos")
            self.assertNotContains(r, "no existe")

    def test_la_pantalla_tiene_los_tres_botones(self):
        r = self.client.get("/acceso/")
        for texto in ("Continuar", "¿Has olvidado tu contraseña?", "Crear un nuevo usuario"):
            self.assertContains(r, texto)


class PasoObligatorio(TestCase):
    def test_sin_usuario_todo_lleva_al_inicio_de_sesion(self):
        for url in ("/", "/pestana/rendimiento/", "/datos/elegir/", "/trade-republic/conectar/"):
            self.assertRedirects(self.client.get(url), "/acceso/", fetch_redirect_response=False)

    def test_sin_trade_republic_lleva_a_la_pantalla_5_4(self):
        dentro(self.client, tr=False)
        for url in ("/", "/pestana/diario/", "/datos/elegir/"):
            self.assertRedirects(self.client.get(url), "/trade-republic/conectar/", fetch_redirect_response=False)

    def test_sin_modo_lleva_a_elegir_los_datos(self):
        dentro(self.client)
        for url in ("/", "/pestana/validacion/"):
            self.assertRedirects(self.client.get(url), "/datos/elegir/", fetch_redirect_response=False)

    def test_la_consulta_sin_sesion_responde_401(self):
        r = self.client.get("/trade-republic/estado/", headers={"x-requested-with": "fetch"})
        self.assertEqual(r.status_code, 401)

    def test_cerrar_sesion_vacia_todo(self):
        dentro(self.client, modo="prueba")
        self.client.post("/salir/")
        self.assertNotIn("modo", self.client.session)
        self.assertRedirects(self.client.get("/"), "/acceso/", fetch_redirect_response=False)

    def test_al_volver_a_entrar_se_pide_otra_vez_trade_republic_y_el_modo(self):
        dentro(self.client, modo="prueba")
        self.client.post("/salir/")
        r = self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        self.assertRedirects(r, "/trade-republic/conectar/", fetch_redirect_response=False)
        self.assertNotIn("modo", self.client.session)
        self.assertNotIn("tr_ok", self.client.session)
        sesion = self.client.session
        sesion["tr_ok"] = True
        sesion.save()
        self.assertRedirects(self.client.get("/"), "/datos/elegir/", fetch_redirect_response=False)
