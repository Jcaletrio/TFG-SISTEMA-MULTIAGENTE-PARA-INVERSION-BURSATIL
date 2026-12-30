"""Trade Republic de verdad (pantalla 5.4) con un cliente falso: la entrada lee el teléfono y el PIN de Key Vault y solo
se pone en verde al confirmar; cada motivo de error en claro; la franja de la lectura de la noche; el código de la app de
autenticación; «Cambiar el teléfono y el PIN»; el cliente de pytr con los bloqueos de tr_lectura; y la búsqueda del
Key Vault. Sin red ni Azure."""

import importlib
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from myapp.models import IntentoAcceso, Perfil
from tfg_engine.trade_republic import conexion, key_vault
from tfg_engine.trade_republic.conexion import ENTRADA, TrabajoReal

from .utiles import CONTRASENA, KV, PIN, TELEFONO, ZONA, crear_usuario, dentro, escribir_cookies, reloj, tr_falso

acceso = importlib.import_module("myapp.global")
RAPIDO = override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
AJAX = {"x-requested-with": "fetch"}


class _ConDobles:
    def setUp(self):
        super().setUp()
        self.kv = key_vault.KeyVaultFalso({key_vault.SECRETO_TELEFONO: TELEFONO, key_vault.SECRETO_PIN: PIN})
        parche = mock.patch.object(key_vault, "FALSO", self.kv)
        parche.start()
        self.addCleanup(parche.stop)

    def _entrar(self):
        self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        return self.client.get("/trade-republic/estado/", headers=AJAX).json()


# ── entrada ─────────────────────────────────────────────────────────────────────────────────────────────────────
@RAPIDO
class Entrada(_ConDobles, TestCase):
    def setUp(self):
        super().setUp()
        crear_usuario(perfil=True)

    def test_solo_entra_al_confirmar_y_guarda_la_sesion_para_la_vm(self):
        estado = self._entrar()
        self.assertEqual(estado["estado"], "bien")
        self.assertTrue(estado["renovada"])
        self.assertIn("guardada para la VM", estado["mensaje"])
        self.assertEqual(estado["siguiente"], "/datos/elegir/")
        self.assertFalse(estado["simulado"])
        self.assertTrue(self.client.session["tr_ok"])
        # lee el teléfono y el PIN, y solo escribe la sesión
        self.assertEqual(sorted(self.kv.lecturas), ["tr-pin", "tr-telefono"])
        self.assertEqual(self.kv.escrituras, [("tr-sesion", "text/x-netscape-cookies")])
        self.assertRedirects(self.client.get("/"), "/datos/elegir/", fetch_redirect_response=False)

    def test_la_pagina_no_dice_simulado(self):
        self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        r = self.client.get("/trade-republic/conectar/")
        self.assertContains(r, "Te hemos enviado una notificación a la app de Trade Republic")
        self.assertContains(r, "+34 6** *** *22")
        self.assertNotContains(r, "simulado")

    def test_antes_de_confirmar_no_se_entra(self):
        trabajo = TrabajoReal(ENTRADA, datetime.now(ZONA), KV)
        trabajo._poner("esperando", limite=time.time() + 90)
        with mock.patch.object(conexion.REGISTRO, "obtener", return_value=trabajo):
            crear_usuario("otro")
            self.client.post("/acceso/", {"usuario": "otro", "contrasena": CONTRASENA})
            estado = self.client.get("/trade-republic/estado/", headers=AJAX).json()
        self.assertEqual(estado["estado"], "esperando")
        self.assertGreater(estado["segundos"], 80)
        self.assertNotIn("tr_ok", self.client.session)
        self.assertRedirects(self.client.get("/"), "/trade-republic/conectar/", fetch_redirect_response=False)

    def test_cada_motivo_en_claro_y_sin_detalles(self):
        casos = {"rechazo": "rechazado", "tiempo": "Se ha acabado el tiempo", "red": "conexión a Internet",
                 "bloqueo": "Bloqueo de seguridad", "raro": "ha respondido con un error"}
        for resultado, texto in casos.items():
            parche, _clase = tr_falso(resultado)
            with parche:
                estado = self._entrar()
            self.assertEqual(estado["estado"], "error", resultado)
            self.assertIn(texto, estado["mensaje"], resultado)
            self.assertNotIn("detalle-interno-secreto", estado["mensaje"])
            self.assertNotIn("tr_ok", self.client.session)
            self.assertEqual(self.kv.escrituras, [], resultado)
            self.client.post("/salir/")

    def test_con_el_pin_guardado_mal_ofrece_cambiarlo(self):
        self.kv.secretos[key_vault.SECRETO_PIN] = "0000"
        estado = self._entrar()
        self.assertEqual(estado["motivo"], "credenciales")
        self.assertIn("Si los has cambiado", estado["mensaje"])
        r = self.client.get("/trade-republic/conectar/")
        for texto in ("Reintentar", "Cambiar el teléfono y el PIN", "Cerrar sesión"):
            self.assertContains(r, texto)

    def test_reintentar_vuelve_a_empezar(self):
        parche, _clase = tr_falso("rechazo")
        with parche:
            self.assertEqual(self._entrar()["estado"], "error")
        self.client.post("/trade-republic/reintentar/", headers=AJAX)
        self.assertEqual(self.client.get("/trade-republic/estado/", headers=AJAX).json()["estado"], "bien")

    def test_las_cookies_temporales_se_borran(self):
        parche, clase = tr_falso("bien")
        with parche:
            self._entrar()
        parche, clase_mal = tr_falso("rechazo")
        with parche:
            self.client.post("/salir/")
            self._entrar()
        for carpeta in clase.carpetas + clase_mal.carpetas:
            self.assertFalse(carpeta.exists(), carpeta)

    def test_usuario_sin_cuenta_de_trade_republic(self):
        Perfil.objects.all().delete()
        estado = self._entrar()
        self.assertEqual((estado["estado"], estado["motivo"]), ("error", "sin_cuenta"))
        self.assertIn("Cambiar el teléfono y el PIN", estado["mensaje"])

    def test_si_key_vault_falla_lo_dice(self):
        self.kv.error = "No hay una sesión de Azure válida en este portátil: ejecuta «az login»"
        estado = self._entrar()
        self.assertEqual((estado["estado"], estado["motivo"]), ("error", "key_vault"))
        self.assertIn("az login", estado["mensaje"])


# ── franja de la lectura de la noche (23:00–23:30) ─────────────────────────────────────────────────────────────
@RAPIDO
class VentanaDeLaLectura(_ConDobles, TestCase):
    def setUp(self):
        super().setUp()
        crear_usuario(perfil=True)

    def test_la_franja(self):
        casos = {(2027, 1, 12, 23, 0): True,      # martes: la VM lee la cartera a las 23:05
                 (2027, 1, 12, 23, 29): True,
                 (2027, 1, 12, 23, 30): False,
                 (2027, 1, 11, 23, 5): True,      # lunes
                 (2027, 1, 15, 23, 10): True,     # viernes
                 (2027, 1, 16, 23, 10): False,    # sábado
                 (2027, 1, 17, 23, 10): False,    # domingo
                 (2027, 1, 12, 22, 40): False,    # antes de las 23:00 sí: la VM vuelve a mirar la sesión a las 23:00
                 (2027, 1, 12, 7, 45): False}     # por la mañana la VM solo manda el PDF
        for fecha, esperado in casos.items():
            self.assertEqual(conexion.en_ventana_lectura(datetime(*fecha, tzinfo=ZONA)), esperado, fecha)

    def _sesion_guardada(self, horas):
        """Una sesión guardada que caduca `horas` después del reloj fijado de las pruebas (12/01/2027 23:10)."""
        import tempfile
        from pathlib import Path
        reloj_fijado = datetime(2027, 1, 12, 23, 10, tzinfo=ZONA)
        horas += (reloj_fijado - datetime.now(ZONA)).total_seconds() / 3600
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "c.txt"
            escribir_cookies(ruta, horas)
            self.kv.secretos[key_vault.SECRETO_SESION] = ruta.read_text(encoding="utf-8")

    def test_con_la_sesion_guardada_vigente_entra_sin_renovarla(self):
        self._sesion_guardada(5)
        parche, clase = tr_falso("bien")
        with parche, reloj(2027, 1, 12, 23, 10):
            estado = self._entrar()
        self.assertEqual(estado["estado"], "bien")
        self.assertFalse(estado["renovada"])
        self.assertIn("no renovada", estado["mensaje"])
        self.assertEqual(clase.creados, [])                    # no se ha pedido otra sesión a Trade Republic
        self.assertEqual(self.kv.escrituras, [])

    def test_con_la_sesion_guardada_caducada_pide_esperar(self):
        self._sesion_guardada(-1)
        with reloj(2027, 1, 12, 23, 10):
            estado = self._entrar()
        self.assertEqual((estado["estado"], estado["motivo"]), ("error", "ventana"))
        self.assertIn("a partir de las 23:30", estado["mensaje"])


# ── código de la app de autenticación (con el hilo de verdad) ───────────────────────────────────────────────────
@RAPIDO
class CodigoDeAutenticacion(_ConDobles, TestCase):
    def test_espera_el_codigo_y_sigue(self):
        crear_usuario(perfil=True)
        parche, _clase = tr_falso("autenticador")
        with parche, mock.patch.object(conexion, "EN_HILO", True):
            self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
            estado = self._esperar(lambda e: e["estado"] == "codigo")
            self.assertEqual(estado["estado"], "codigo")
            self.assertEqual(self.client.post("/trade-republic/codigo/", {"codigo": "12a456"}, headers=AJAX).status_code,
                             400)
            self.assertEqual(self.client.post("/trade-republic/codigo/", {"codigo": "123456"}, headers=AJAX).status_code,
                             200)
            estado = self._esperar(lambda e: e["estado"] in ("bien", "error"))
        self.assertEqual(estado["estado"], "bien")

    def test_un_codigo_que_no_vale(self):
        crear_usuario(perfil=True)
        parche, _clase = tr_falso("autenticador")
        with parche, mock.patch.object(conexion, "EN_HILO", True):
            self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
            self._esperar(lambda e: e["estado"] == "codigo")
            self.client.post("/trade-republic/codigo/", {"codigo": "654321"}, headers=AJAX)
            estado = self._esperar(lambda e: e["estado"] in ("bien", "error"))
        self.assertEqual((estado["estado"], estado["motivo"]), ("error", "codigo"))

    def _esperar(self, condicion, segundos=5):
        fin = time.time() + segundos
        while True:
            estado = self.client.get("/trade-republic/estado/", headers=AJAX).json()
            if condicion(estado) or time.time() > fin:
                return estado
            time.sleep(0.05)


# ── cambiar el teléfono y el PIN ────────────────────────────────────────────────────────────────────────────────
@RAPIDO
class CambiarTelefonoYPin(_ConDobles, TestCase):
    def setUp(self):
        super().setUp()
        self.usuario = crear_usuario(perfil=True)
        dentro(self.client, modo="prueba")

    def _cambiar(self, **datos):
        datos = {"actual": CONTRASENA, "telefono": "+34 611 222 345", "pin": "4321", **datos}
        r = self.client.post("/trade-republic/credenciales/", datos)
        if r.status_code != 302:
            return r, None
        self.assertEqual(r["Location"], "/trade-republic/conectar/")
        return r, self.client.get("/trade-republic/estado/", headers=AJAX).json()

    def test_la_pantalla(self):
        r = self.client.get("/trade-republic/credenciales/")
        for texto in ("Cambiar el teléfono y el PIN", "Contraseña de la aplicación", "Teléfono", "PIN", "kv-prueba",
                      "Comprobar y guardar", 'href="/cuenta/"'):
            self.assertContains(r, texto)

    def test_cambia_solo_si_trade_republic_los_acepta(self):
        parche, clase = tr_falso("bien")
        clase.__init__ = lambda s, t, p, c: (setattr(s, "_acepta", (t, p) == ("+34611222345", "4321")),
                                             setattr(s, "_cookies", c), clase.creados.append(1),
                                             clase.carpetas.append(c.parent)) and None
        with parche:
            _r, estado = self._cambiar()
        self.assertEqual(estado["estado"], "bien")
        self.assertEqual(estado["siguiente"], "/cuenta/")
        self.assertEqual(self.kv.secretos["tr-telefono"], "+34611222345")
        self.assertEqual(self.kv.secretos["tr-pin"], "4321")
        self.assertEqual(Perfil.objects.get().telefono_enmascarado, "+34 6** *** *45")
        self.assertContains(self.client.get("/cuenta/"), "Teléfono y PIN de Trade Republic guardados en Key Vault")

    def test_si_no_los_acepta_no_cambia_nada(self):
        _r, estado = self._cambiar()                             # el falso solo acepta TELEFONO y PIN
        self.assertEqual((estado["estado"], estado["motivo"]), ("error", "credenciales"))
        self.assertEqual(self.kv.escrituras, [])
        self.assertEqual(Perfil.objects.get().telefono_enmascarado, "+34 6** *** *22")
        r = self.client.get("/trade-republic/conectar/")
        self.assertContains(r, "Volver a escribirlos")
        self.assertContains(r, "Volver a Mi cuenta")
        self.assertTrue(self.client.session["tr_ok"])            # sigue dentro con la sesión de antes

    def test_pide_la_contrasena_de_la_aplicacion(self):
        r, _ = self._cambiar(actual="mal")
        self.assertContains(r, "La contraseña no es correcta")
        self.assertTrue(IntentoAcceso.objects.filter(tipo="cuenta", resultado="mal").exists())
        self.assertEqual(self.kv.escrituras, [])

    def test_en_la_lectura_de_la_noche_espera(self):
        with reloj(2027, 1, 12, 23, 10):
            r, _ = self._cambiar()
        self.assertContains(r, "a partir de las 23:30")

    def test_se_puede_llegar_desde_el_anillo_rojo_sin_estar_dentro(self):
        sesion = self.client.session
        sesion.pop("tr_ok")
        sesion.save()
        r = self.client.get("/trade-republic/credenciales/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'href="/trade-republic/conectar/"')


# ── el cliente de pytr: los bloqueos de tr_lectura ─────────────────────────────────────────────────────────────
class ClienteDePytr(SimpleTestCase):
    def test_cliente_tr_usa_los_bloqueos_de_tr_lectura(self):
        import requests

        class ApiFalsa:
            def __init__(self, phone_no, pin, locale, save_cookies, cookies_file, use_v2_login, waf_token):
                self.parametros = (locale, save_cookies, use_v2_login, waf_token)
                self._websession = requests.Session()

            def market_order(self, *a, **k):
                return "orden enviada"

            def initiate_weblogin(self):
                return 120

        api_mod = SimpleNamespace(requests=requests, TradeRepublicApi=ApiFalsa)
        with mock.patch("trade_republic.tr_lectura.importar_pytr", return_value=(api_mod, None, None, None, "0.4.10")):
            from pathlib import Path
            tr = conexion.cliente_tr(TELEFONO, PIN, Path("cookies.txt"))
        self.assertEqual(tr.parametros, ("de", True, True, None))           # v2, sin WAF, cookies a su archivo
        with self.assertRaises(PermissionError):                            # ninguna orden
            tr.market_order("AAPL", 1)
        with self.assertRaises(PermissionError):                            # solo las rutas de entrar y leer
            tr._websession.request("POST", "https://api.traderepublic.com/api/v1/orders")
        with self.assertRaises(PermissionError):                            # solo Trade Republic
            tr._websession.request("GET", "https://ejemplo.com/")
        with self.assertRaises(PermissionError):                            # ni llamadas sueltas de requests
            api_mod.requests.post("https://api.traderepublic.com/x")

    def test_sin_pytr_lo_explica(self):
        trabajo = TrabajoReal(ENTRADA, datetime.now(ZONA), KV)
        with mock.patch.object(key_vault, "FALSO", key_vault.KeyVaultFalso({"tr-telefono": TELEFONO, "tr-pin": PIN})), \
                mock.patch.object(conexion, "FABRICA", side_effect=SystemExit(5)):
            trabajo.ejecutar()
        estado = trabajo.estado(datetime.now(ZONA))
        self.assertEqual((estado["estado"], estado["motivo"]), ("error", "pytr"))

    def test_cancelado_no_guarda_nada(self):
        kv = key_vault.KeyVaultFalso({"tr-telefono": TELEFONO, "tr-pin": PIN})
        trabajo = TrabajoReal(ENTRADA, datetime.now(ZONA), KV)
        trabajo.cancelar()
        with mock.patch.object(key_vault, "FALSO", kv):
            trabajo.ejecutar()
        self.assertEqual(kv.escrituras, [])


# ── buscar el Key Vault ─────────────────────────────────────────────────────────────────────────────────────────
class BuscarKeyVault(SimpleTestCase):
    def setUp(self):
        key_vault.olvidar_key_vault()
        self.addCleanup(key_vault.olvidar_key_vault)

    def _azure(self, por_suscripcion):
        """Azure Resource Manager falso: dos suscripciones y, en cada una, los Key Vault del grupo (o 404)."""
        def get(url, timeout):
            if url.endswith("/subscriptions?api-version=2022-12-01"):
                cuerpo = {"value": [{"subscriptionId": s, "state": "Enabled"} for s in por_suscripcion]}
                return SimpleNamespace(status_code=200, json=lambda: cuerpo, raise_for_status=lambda: None)
            s = url.split("/subscriptions/")[1].split("/")[0]
            if por_suscripcion[s] is None:
                return SimpleNamespace(status_code=404, json=lambda: {}, raise_for_status=lambda: None)
            cuerpo = {"value": [{"name": n} for n in por_suscripcion[s]]}
            return SimpleNamespace(status_code=200, json=lambda: cuerpo, raise_for_status=lambda: None)
        sesion = SimpleNamespace(headers={}, get=get)
        credencial = mock.Mock()
        credencial.return_value.get_token.return_value = SimpleNamespace(token="t")
        return (mock.patch("requests.Session", return_value=sesion),
                mock.patch("azure.identity.DefaultAzureCredential", credencial))

    def _buscar(self, por_suscripcion):
        a, b = self._azure(por_suscripcion)
        with a, b, mock.patch.object(key_vault, "BUSCADOR", None), mock.patch.dict("os.environ", {"TFG_KEY_VAULT": ""}):
            return key_vault.buscar_key_vault()

    def test_encuentra_el_unico_del_grupo(self):
        url = self._buscar({"s1": None, "s2": ["kv-tfg2-abc123", "otro-kv"]})
        self.assertEqual(url, "https://kv-tfg2-abc123.vault.azure.net")

    def test_ninguno_o_varios_lo_dice(self):
        with self.assertRaisesRegex(key_vault.ErrorKeyVault, "No encuentro el Key Vault del sistema"):
            self._buscar({"s1": None, "s2": ["otro-kv"]})
        key_vault.olvidar_key_vault()
        with self.assertRaisesRegex(key_vault.ErrorKeyVault, "más de un Key Vault"):
            self._buscar({"s1": ["kv-tfg2-aaaaaa"], "s2": ["kv-tfg2-bbbbbb"]})

    def test_tfg_key_vault_manda(self):
        with mock.patch.object(key_vault, "BUSCADOR", None), \
                mock.patch.dict("os.environ", {"TFG_KEY_VAULT": "kv-tfg2-zzzzzz"}):
            self.assertEqual(key_vault.buscar_key_vault(), "https://kv-tfg2-zzzzzz.vault.azure.net")

    def test_sin_az_login_lo_explica(self):
        from azure.identity import CredentialUnavailableError

        credencial = mock.Mock()
        credencial.return_value.get_token.side_effect = CredentialUnavailableError("detalle-interno-secreto")
        with mock.patch("azure.identity.DefaultAzureCredential", credencial), \
                mock.patch.object(key_vault, "BUSCADOR", None), mock.patch.dict("os.environ", {"TFG_KEY_VAULT": ""}):
            with self.assertRaises(key_vault.ErrorKeyVault) as e:
                key_vault.buscar_key_vault()
        self.assertIn("az login", str(e.exception))
        self.assertNotIn("detalle-interno-secreto", str(e.exception))


# ── --demo: todo simulado ───────────────────────────────────────────────────────────────────────────────────────
@RAPIDO
@override_settings(DEMO=True)
class ConDemo(TestCase):
    def test_la_entrada_es_simulada_y_no_toca_nada(self):
        crear_usuario()
        with mock.patch.object(conexion, "FABRICA", side_effect=AssertionError("ni pytr")), \
                mock.patch.object(key_vault, "FALSO", None), \
                mock.patch.object(key_vault, "KeyVault", side_effect=AssertionError("ni Azure")):
            self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
            self.assertContains(self.client.get("/trade-republic/conectar/"), "Trade Republic simulado (--demo)")
            with mock.patch("myapp.ui.ahora", return_value=datetime.now(ZONA) + timedelta(seconds=30)):
                estado = self.client.get("/trade-republic/estado/", headers=AJAX).json()
        self.assertEqual(estado["estado"], "bien")
        self.assertTrue(estado["simulado"])
