"""Usuarios: bloqueo por intentos, alta completa (código, usuario, teléfono y PIN comprobados con Trade Republic antes de
guardarlos en Key Vault), recuperación con códigos de un solo uso, Mi cuenta y las órdenes de la consola. Sin red ni
Azure: Trade Republic y Key Vault son dobles en memoria (tests/__init__.py)."""

import ast
import importlib
import logging
import re
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.db import SessionStore
from django.db import connection
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from django.views.debug import SafeExceptionReporterFilter

from myapp.models import CodigoAlta, CodigoRecuperacion, IntentoAcceso, Perfil
from tfg_engine.trade_republic import key_vault

from .utiles import CONTRASENA, KV, PIN, TELEFONO, crear_usuario, dentro, reloj, tr_falso

acceso = importlib.import_module("myapp.global")
REPO = Path(__file__).resolve().parents[5]
RAPIDO = override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
NUEVA = "otra-contraseña-larga-nueva"


def _mas(minutos):
    """El reloj de la aplicación adelantado unos minutos."""
    return mock.patch("myapp.ui.ahora", return_value=timezone.now() + timedelta(minutes=minutos))


def _datos_alta(codigo, **cambios):
    datos = {"codigo_alta": codigo, "nombre": "Javier", "usuario": "javier", "contrasena": CONTRASENA,
             "repetir": CONTRASENA, "telefono": TELEFONO, "pin": PIN}
    datos.update(cambios)
    return {k: v for k, v in datos.items() if v is not None}


class _ConKeyVaultFalso:
    def setUp(self):
        super().setUp()
        self.kv = key_vault.KeyVaultFalso()
        parche = mock.patch.object(key_vault, "FALSO", self.kv)
        parche.start()
        self.addCleanup(parche.stop)

    def _alta(self, codigo, **cambios):
        """Envía el alta y, como haría la página, pregunta el estado de Trade Republic (aquí ya ha terminado)."""
        r = self.client.post("/acceso/alta/", _datos_alta(codigo, **cambios))
        if r.status_code != 302:
            return r, None
        self.assertEqual(r["Location"], "/acceso/alta/conectar/")
        return r, self.client.get("/acceso/alta/estado/", headers={"x-requested-with": "fetch"}).json()


# ── 5.1 bloqueo por intentos ────────────────────────────────────────────────────────────────────────────────────
@RAPIDO
class Bloqueo(TestCase):
    def setUp(self):
        crear_usuario()

    def _mal(self, usuario="javier", veces=1):
        for _ in range(veces):
            r = self.client.post("/acceso/", {"usuario": usuario, "contrasena": "mal"})
        return r

    def test_cinco_fallos_bloquean_quince_minutos(self):
        self.assertContains(self._mal(veces=4), "Usuario o contraseña incorrectos")
        self.assertContains(self._mal(), "Demasiados intentos")
        r = self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        self.assertContains(r, "Demasiados intentos")          # bloqueado aunque la contraseña sea buena
        self.assertNotIn("_auth_user_id", self.client.session)
        with _mas(16):
            r = self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        self.assertRedirects(r, "/trade-republic/conectar/", fetch_redirect_response=False)

    def test_no_distingue_mayusculas_ni_dice_si_el_usuario_existe(self):
        self._mal("JAVIER", 3)
        self.assertContains(self._mal("Javier", 2), "Demasiados intentos")
        self.assertContains(self._mal("nadie", 5), "Demasiados intentos")    # igual con uno que no existe

    def test_un_acierto_reinicia_la_cuenta(self):
        self._mal(veces=4)
        self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        self.client.post("/salir/")
        self.assertContains(self._mal(veces=4), "Usuario o contraseña incorrectos")

    def test_cada_intento_queda_anotado_sin_la_contrasena(self):
        self._mal(veces=5)
        self._mal()
        resultados = list(IntentoAcceso.objects.order_by("id").values_list("tipo", "resultado"))
        self.assertEqual(resultados, [("iniciar", "mal")] * 5 + [("iniciar", "bloqueado")])
        for intento in IntentoAcceso.objects.all():
            self.assertEqual(intento.usuario, "javier")
            self.assertNotIn("mal", intento.usuario)


# ── 5.3 alta ────────────────────────────────────────────────────────────────────────────────────────────────────
@RAPIDO
class Alta(_ConKeyVaultFalso, TestCase):
    def test_sin_codigo_de_alta_no_se_crea(self):
        r, _ = self._alta("AAAA-BBBB-CCCC")
        self.assertContains(r, "--codigo-alta")
        self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(self.kv.escrituras, [])
        self.assertTrue(IntentoAcceso.objects.filter(tipo="alta", resultado="mal").exists())

    def test_el_formulario_no_pide_el_key_vault_ni_tiene_la_casilla(self):
        r = self.client.get("/acceso/alta/")
        for texto in ("Código de alta", "Nombre", "Usuario", "Contraseña", "Teléfono", "PIN",
                      "Se guardan en el Key Vault", "kv-prueba", "te llega una notificación de Trade Republic"):
            self.assertContains(r, texto)
        self.assertNotContains(r, "Usar el teléfono y el PIN")
        self.assertNotContains(r, 'name="key_vault"')

    def test_alta_completa_comprobada_con_trade_republic(self):
        codigo, _ = acceso.crear_codigo_alta()
        _r, estado = self._alta(codigo)
        self.assertEqual(estado["estado"], "bien")
        self.assertIn("guardada para la VM", estado["mensaje"])
        self.assertEqual(estado["siguiente"], "/acceso/alta/codigos/")
        usuario = get_user_model().objects.get(username="javier")
        self.assertEqual(usuario.first_name, "Javier")
        self.assertTrue(usuario.check_password(CONTRASENA))
        perfil = usuario.perfil
        self.assertEqual((perfil.key_vault, perfil.telefono_enmascarado), (KV, "+34 6** *** *22"))
        self.assertEqual((perfil.secreto_telefono, perfil.secreto_pin), ("tr-telefono", "tr-pin"))
        # en Key Vault: el teléfono, el PIN y la sesión para la VM (Key Vault encontrado solo, sin escribirlo)
        self.assertEqual({k: v for k, v in self.kv.secretos.items() if k != "tr-sesion"},
                         {"tr-telefono": TELEFONO, "tr-pin": PIN})
        self.assertIn("tr_refresh", self.kv.secretos["tr-sesion"])
        self.assertIn(("tr-sesion", "text/x-netscape-cookies"), self.kv.escrituras)
        self.assertEqual(self.kv.url, KV)
        self.assertIsNotNone(CodigoAlta.objects.get().usado)
        # dentro con Trade Republic en verde: una sola notificación
        self.assertEqual(int(self.client.session["_auth_user_id"]), usuario.pk)
        self.assertTrue(self.client.session["tr_ok"])
        # 10 códigos enseñados una vez y guardados solo con hash; después, a elegir los datos
        r = self.client.get("/acceso/alta/codigos/")
        claros = re.findall(r"codigos__codigo\">([A-Z2-9]{4}-[A-Z2-9]{4})<", r.content.decode())
        self.assertEqual(len(claros), 10)
        self.assertEqual(CodigoRecuperacion.objects.filter(usuario=usuario).count(), 10)
        hashes = " ".join(CodigoRecuperacion.objects.values_list("hash", flat=True))
        self.assertFalse(any(c in hashes for c in claros))
        for texto in ("Los he guardado", "data-descargar-codigos", 'action="/datos/elegir/"', "Continuar"):
            self.assertContains(r, texto)
        self.assertRedirects(self.client.get("/acceso/alta/codigos/"), "/", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/"), "/datos/elegir/", fetch_redirect_response=False)

    def test_si_trade_republic_no_acepta_el_pin_no_se_guarda_nada(self):
        codigo, _ = acceso.crear_codigo_alta()
        _r, estado = self._alta(codigo, pin="0000")
        self.assertEqual((estado["estado"], estado["motivo"]), ("error", "credenciales"))
        self.assertIn("no ha aceptado ese teléfono y ese PIN", estado["mensaje"])
        self.assertNotIn("detalle-interno-secreto", estado["mensaje"])
        self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(self.kv.escrituras, [])
        self.assertIsNone(CodigoAlta.objects.get().usado)
        r = self.client.get("/acceso/alta/conectar/")
        self.assertContains(r, "Volver al formulario")
        _r, estado = self._alta(codigo)                       # el mismo código sigue valiendo
        self.assertEqual(estado["estado"], "bien")

    def test_si_lo_rechazas_en_el_movil_no_se_crea(self):
        codigo, _ = acceso.crear_codigo_alta()
        parche, _clase = tr_falso("rechazo")
        with parche:
            _r, estado = self._alta(codigo)
        self.assertEqual(estado["motivo"], "rechazo")
        self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(self.kv.escrituras, [])

    def test_el_codigo_de_alta_no_sirve_dos_veces(self):
        codigo, _ = acceso.crear_codigo_alta()
        self._alta(codigo)
        self.client.post("/salir/")
        r, _ = self._alta(codigo, usuario="otro")
        self.assertContains(r, "--codigo-alta")
        self.assertFalse(get_user_model().objects.filter(username="otro").exists())

    def test_el_codigo_de_alta_caduca_a_los_15_minutos(self):
        codigo, caduca = acceso.crear_codigo_alta()
        self.assertAlmostEqual((caduca - timezone.now()).total_seconds(), 900, delta=5)
        with _mas(16):
            r, _ = self._alta(codigo)
        self.assertContains(r, "--codigo-alta")
        self.assertFalse(get_user_model().objects.exists())

    def test_si_no_encuentra_el_key_vault_lo_dice_y_no_hace_nada(self):
        def no_lo_encuentra():
            raise key_vault.ErrorKeyVault("No encuentro el Key Vault del sistema en tu Azure")
        codigo, _ = acceso.crear_codigo_alta()
        with mock.patch.object(key_vault, "BUSCADOR", no_lo_encuentra), \
                mock.patch("tfg_engine.trade_republic.conexion.FABRICA", side_effect=AssertionError("sin Trade Republic")):
            self.assertContains(self.client.get("/acceso/alta/"), "No encuentro el Key Vault")
            r, _ = self._alta(codigo)
        self.assertContains(r, "No encuentro el Key Vault")
        self.assertFalse(get_user_model().objects.exists())
        self.assertIsNone(CodigoAlta.objects.get().usado)

    def test_si_key_vault_falla_al_guardar_no_se_crea_ni_se_gasta_el_codigo(self):
        self.kv.error = "No hay una sesión de Azure válida en este portátil: ejecuta «az login»"
        codigo, _ = acceso.crear_codigo_alta()
        _r, estado = self._alta(codigo)
        self.assertEqual(estado["estado"], "error")
        self.assertIn("az login", estado["mensaje"])
        self.assertFalse(get_user_model().objects.exists())
        self.assertIsNone(CodigoAlta.objects.get().usado)

    def test_en_la_ventana_de_la_manana_espera(self):
        with reloj(2027, 1, 12, 7, 45):                      # martes, 07:45: la VM está leyendo la cartera
            codigo, _ = acceso.crear_codigo_alta()
            r, _ = self._alta(codigo)
        self.assertContains(r, "a partir de las 08:30")
        self.assertFalse(get_user_model().objects.exists())

    def test_comprueba_los_campos(self):
        codigo, _ = acceso.crear_codigo_alta()
        crear_usuario("javier")
        r, _ = self._alta(codigo, telefono="600111222", pin="12", repetir="otra")
        for texto in ("con el prefijo", "4 cifras", "no coinciden"):
            self.assertContains(r, texto)
        r, _ = self._alta(codigo, contrasena="corta", repetir="corta")
        self.assertContains(r, "Ya hay un usuario con ese nombre")
        self.assertEqual(self.kv.escrituras, [])
        self.assertIsNone(CodigoAlta.objects.get().usado)

    def test_ni_la_base_de_datos_ni_los_registros_guardan_el_telefono_ni_el_pin(self):
        registros = []

        class Captura(logging.Handler):
            def emit(self, record):
                registros.append(record.getMessage())

        raiz = logging.getLogger()
        captura, nivel = Captura(level=logging.DEBUG), raiz.level
        raiz.addHandler(captura)
        raiz.setLevel(logging.DEBUG)
        try:
            codigo, _ = acceso.crear_codigo_alta()
            self._alta(codigo)
            self.client.get("/acceso/alta/codigos/")
            self.client.post("/salir/")
            self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        finally:
            raiz.removeHandler(captura)
            raiz.setLevel(nivel)
        connection.ensure_connection()
        volcado = "\n".join(connection.connection.iterdump()) + "\n".join(registros)      # toda la base de datos
        self.assertIn("+34 6** *** *22", volcado)               # el volcado sí lleva los datos del perfil
        self.assertNotIn("600111222", volcado)
        self.assertIsNone(re.search(rf"(?<![0-9A-Za-z+/]){PIN}(?![0-9A-Za-z+/])", volcado))
        self.assertNotIn(CONTRASENA, volcado)
        self.assertNotIn("valor-de-prueba", volcado)            # ni las cookies de la sesión

    def test_la_vista_oculta_los_secretos_en_una_pagina_de_error(self):
        peticion = RequestFactory().post("/acceso/alta/", _datos_alta("AAAA-BBBB-CCCC"))
        peticion.session, peticion.user = SessionStore(), AnonymousUser()
        acceso.alta(peticion)
        parametros = SafeExceptionReporterFilter().get_post_parameters(peticion)
        for campo in ("codigo_alta", "contrasena", "repetir", "telefono", "pin"):
            self.assertNotIn(_datos_alta("AAAA-BBBB-CCCC")[campo], parametros[campo])
        self.assertEqual(parametros["usuario"], "javier")

    @override_settings(DEMO=True)
    def test_con_demo_usa_los_dobles_y_no_azure(self):
        codigo, _ = acceso.crear_codigo_alta()
        with mock.patch.object(key_vault, "FALSO", None), \
                mock.patch.object(key_vault, "KeyVault", side_effect=AssertionError("no debe tocar Azure")), \
                mock.patch.object(key_vault, "BUSCADOR", side_effect=AssertionError("no debe buscar en Azure")), \
                mock.patch("tfg_engine.trade_republic.conexion.FABRICA", side_effect=AssertionError("ni pytr")):
            self.assertContains(self.client.get("/acceso/alta/"), "kv-demo")
            r = self.client.post("/acceso/alta/", _datos_alta(codigo, telefono="+34611222345"))
            self.assertRedirects(r, "/acceso/alta/conectar/", fetch_redirect_response=False)
            self.assertContains(self.client.get("/acceso/alta/conectar/"), "Trade Republic simulado")
            with _mas(1):
                estado = self.client.get("/acceso/alta/estado/", headers={"x-requested-with": "fetch"}).json()
        self.assertEqual(estado["estado"], "bien")
        self.assertEqual(Perfil.objects.get().telefono_enmascarado, "+34 6** *** *45")
        self.assertEqual(key_vault.demo().secretos["tr-telefono"], "+34611222345")


# ── 5.2 recuperación ────────────────────────────────────────────────────────────────────────────────────────────
@RAPIDO
class Recuperacion(TestCase):
    def setUp(self):
        self.usuario = crear_usuario()
        self.codigos = acceso.codigos_nuevos(self.usuario)

    def _recuperar(self, codigo, contrasena=NUEVA, usuario="javier"):
        return self.client.post("/acceso/recuperar/", {"usuario": usuario, "codigo": codigo, "contrasena": contrasena,
                                                       "repetir": contrasena})

    def test_recupera_con_un_codigo_valido(self):
        r = self._recuperar(self.codigos[3].lower().replace("-", " "))     # admite minúsculas y espacios
        self.assertRedirects(r, "/acceso/", fetch_redirect_response=False)
        r = self.client.get("/acceso/")
        self.assertContains(r, "Contraseña cambiada. Te quedan 9 códigos de recuperación.")
        r = self.client.post("/acceso/", {"usuario": "javier", "contrasena": NUEVA})
        self.assertRedirects(r, "/trade-republic/conectar/", fetch_redirect_response=False)

    def test_el_mismo_codigo_no_sirve_dos_veces(self):
        self._recuperar(self.codigos[0])
        r = self._recuperar(self.codigos[0], contrasena="y-otra-contraseña-distinta")
        self.assertContains(r, "Usuario o código de recuperación incorrectos")
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(NUEVA))

    def test_error_generico_y_bloqueo(self):
        for _ in range(4):
            self.assertContains(self._recuperar("AAAA-BBBB"), "Usuario o código de recuperación incorrectos")
        self.assertContains(self._recuperar("AAAA-BBBB"), "Demasiados intentos")
        self.assertContains(self._recuperar(self.codigos[0]), "Demasiados intentos")     # ni con uno bueno
        self.assertEqual(IntentoAcceso.objects.filter(tipo="recuperar", resultado="mal").count(), 5)
        self.assertContains(self._recuperar("AAAA-BBBB", usuario="nadie"), "Usuario o código de recuperación")

    def test_una_contrasena_que_no_vale_no_gasta_el_codigo(self):
        r = self._recuperar(self.codigos[0], contrasena="corta")
        self.assertContains(r, "campo__error")
        self.assertEqual(acceso.codigos_que_quedan(self.usuario), 10)

    def test_la_pantalla_explica_la_consola_si_no_quedan_codigos(self):
        r = self.client.get("/acceso/recuperar/")
        for texto in ("Código de recuperación", "Nueva contraseña", "Repite la contraseña", "Cambiar contraseña",
                      "Volver a iniciar sesión", "--cambiar-contrasena"):
            self.assertContains(r, texto)

    def test_el_ultimo_codigo_avisa_de_generar_otros(self):
        ultimo = acceso._buscar_codigo_recuperacion(self.usuario, self.codigos[9])
        CodigoRecuperacion.objects.exclude(pk=ultimo.pk).update(usado=timezone.now())
        self.assertRedirects(self._recuperar(self.codigos[9]), "/acceso/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/acceso/"), "No te quedan códigos de recuperación")


class CodigosConArgon2(TestCase):
    def test_los_codigos_se_guardan_con_argon2_y_sin_0_O_1_I(self):
        usuario = crear_usuario()
        claros = acceso.codigos_nuevos(usuario)
        self.assertEqual(len(set(claros)), 10)
        for c in claros:
            self.assertRegex(c, r"^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$")
        self.assertTrue(all(h.startswith("argon2") for h in CodigoRecuperacion.objects.values_list("hash", flat=True)))


# ── 6.15 Mi cuenta ──────────────────────────────────────────────────────────────────────────────────────────────
@RAPIDO
class MiCuenta(TestCase):
    def setUp(self):
        self.usuario = dentro(self.client, modo="prueba")
        Perfil.objects.create(usuario=self.usuario, key_vault=KV, telefono_enmascarado="+34 6** *** *22")

    def test_ensena_los_datos(self):
        r = self.client.get("/cuenta/")
        for texto in ("Mi cuenta", "javier", "+34 6** *** *22", "kv-prueba", "0</span> de 10", "Cambiar la contraseña",
                      "Generar códigos nuevos", "Cerrar sesión", 'href="/trade-republic/credenciales/"'):
            self.assertContains(r, texto)
        self.assertNotContains(r, TELEFONO)

    def test_el_menu_lleva_a_mi_cuenta(self):
        self.assertContains(self.client.get("/"), 'href="/cuenta/"')

    def test_sin_los_tres_pasos_no_se_abre(self):
        self.client.post("/salir/")
        self.assertRedirects(self.client.get("/cuenta/"), "/acceso/", fetch_redirect_response=False)

    def test_cambiar_la_contrasena(self):
        r = self.client.post("/cuenta/", {"accion": "contrasena", "c-actual": "mal", "c-contrasena": NUEVA,
                                          "c-repetir": NUEVA})
        self.assertContains(r, "La contraseña actual no es correcta")
        r = self.client.post("/cuenta/", {"accion": "contrasena", "c-actual": CONTRASENA, "c-contrasena": NUEVA,
                                          "c-repetir": NUEVA})
        self.assertRedirects(r, "/cuenta/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/cuenta/"), "Contraseña cambiada.")      # sigue dentro
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(NUEVA))

    def test_generar_codigos_nuevos_anula_los_anteriores(self):
        viejos = acceso.codigos_nuevos(self.usuario)
        ids_viejos = set(CodigoRecuperacion.objects.values_list("id", flat=True))
        r = self.client.post("/cuenta/", {"accion": "codigos", "g-actual": "mal"})
        self.assertContains(r, "La contraseña actual no es correcta")
        r = self.client.post("/cuenta/", {"accion": "codigos", "g-actual": CONTRASENA})
        self.assertContains(r, "Guarda tus códigos de recuperación")
        self.assertContains(r, "Volver a Mi cuenta")
        self.assertEqual(CodigoRecuperacion.objects.filter(id__in=ids_viejos).count(), 0)
        self.assertEqual(acceso.codigos_que_quedan(self.usuario), 10)
        self.assertIsNone(acceso._buscar_codigo_recuperacion(self.usuario, viejos[0]))

    def test_la_pantalla_de_trade_republic_ensena_el_telefono_enmascarado(self):
        sesion = self.client.session
        sesion.pop("tr_ok")
        sesion.save()
        self.assertContains(self.client.get("/trade-republic/conectar/"), "+34 6** *** *22")


# ── consola ─────────────────────────────────────────────────────────────────────────────────────────────────────
@RAPIDO
class Consola(TestCase):
    def test_codigo_de_alta(self):
        salida = []
        self.assertEqual(acceso.consola_codigo_alta(escribir=salida.append), 0)
        self.assertRegex(salida[0], r"^Código de alta: [A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$")
        self.assertIn("15 minutos", salida[1])
        self.assertEqual(CodigoAlta.objects.count(), 1)
        self.assertNotIn(salida[0][-14:], CodigoAlta.objects.get().hash)

    def test_cambiar_la_contrasena_libera_el_bloqueo(self):
        usuario = crear_usuario()
        for _ in range(5):
            self.client.post("/acceso/", {"usuario": "javier", "contrasena": "mal"})
        respuestas = iter(["corta", "corta", NUEVA, "distinta-de-la-otra", NUEVA, NUEVA])
        salida = []
        codigo = acceso.consola_cambiar_contrasena("javier", pedir=lambda _: next(respuestas), escribir=salida.append)
        self.assertEqual(codigo, 0)
        self.assertIn("No vale", salida[0])
        self.assertIn("No coinciden", salida[1])
        usuario.refresh_from_db()
        self.assertTrue(usuario.check_password(NUEVA))
        r = self.client.post("/acceso/", {"usuario": "javier", "contrasena": NUEVA})
        self.assertRedirects(r, "/trade-republic/conectar/", fetch_redirect_response=False)

    def test_usuario_que_no_existe(self):
        salida = []
        self.assertEqual(acceso.consola_cambiar_contrasena("nadie", pedir=lambda _: "", escribir=salida.append), 1)
        self.assertIn("No hay ningún usuario", salida[0])


# ── Key Vault ───────────────────────────────────────────────────────────────────────────────────────────────────
class KeyVault(SimpleTestCase):
    def test_los_nombres_de_los_secretos_son_los_de_tr_lectura(self):
        arbol = ast.parse((REPO / "trade_republic" / "tr_lectura.py").read_text(encoding="utf-8"))
        valores = {}
        for n in arbol.body:
            if isinstance(n, ast.Assign):
                for destino in n.targets:
                    nombres = destino.elts if isinstance(destino, ast.Tuple) else [destino]
                    vals = n.value.elts if isinstance(n.value, ast.Tuple) else [n.value]
                    for d, v in zip(nombres, vals):
                        if isinstance(d, ast.Name) and isinstance(v, ast.Constant):
                            valores[d.id] = v.value
        for nombre in ("SECRETO_SESION", "SECRETO_TELEFONO", "SECRETO_PIN", "TAM_MAX_SECRETO"):
            self.assertEqual(getattr(key_vault, nombre), valores[nombre], nombre)

    def test_url_del_key_vault(self):
        self.assertEqual(key_vault.url_vault("kv-tfg2-abc123"), "https://kv-tfg2-abc123.vault.azure.net")
        self.assertEqual(key_vault.url_vault(" https://kv-x.vault.azure.net/ "), "https://kv-x.vault.azure.net")
        for malo in ("http://kv-x.vault.azure.net", "https://kv-x.example.com", "https://kv-x.vault.azure.net/secrets",
                     "", "https://kv-x.vault.azure.net?x=1"):
            with self.assertRaises(key_vault.ErrorKeyVault, msg=malo):
                key_vault.url_vault(malo)

    def test_enmascarar(self):
        self.assertEqual(key_vault.enmascarar("+34600111222"), "+34 6** *** *22")
        self.assertEqual(key_vault.enmascarar("+34 600 11 12 22"), "+34 6** *** *22")
        self.assertEqual(key_vault.enmascarar("pendiente"), "")

    def test_los_errores_de_azure_se_explican_sin_su_texto(self):
        from azure.core import exceptions as az
        from azure.identity import CredentialUnavailableError

        prohibido = az.HttpResponseError(message="detalle-interno-secreto")
        prohibido.status_code = 403
        casos = [(CredentialUnavailableError("x"), "az login"), (prohibido, "Key Vault Secrets Officer"),
                 (az.ResourceNotFoundError("x"), "Cambiar el teléfono y el PIN"), (az.ServiceRequestError("x"), "antivirus"),
                 (ValueError("detalle-interno-secreto"), "(ValueError)")]
        for excepcion, esperado in casos:
            mensaje = str(key_vault._traducir(excepcion, "https://kv-tfg2-abc123.vault.azure.net"))
            self.assertIn(esperado, mensaje)
            self.assertNotIn("detalle-interno-secreto", mensaje)
        self.assertIn("kv-tfg2-abc123", str(key_vault._traducir(prohibido, "https://kv-tfg2-abc123.vault.azure.net")))

    def test_el_tamano_se_comprueba_antes_de_conectar(self):
        kv = key_vault.KeyVault("kv-x")
        with mock.patch.object(kv, "_sdk", side_effect=AssertionError("no debe conectar")):
            with self.assertRaises(key_vault.ErrorKeyVault):
                kv.guardar("tr-sesion", "x" * (key_vault.TAM_MAX_SECRETO + 1))
