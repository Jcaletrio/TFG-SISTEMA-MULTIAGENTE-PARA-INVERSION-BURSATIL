"""Sombra (H4): con los datos reales y el reloj en enero, las pestañas de resultados salen bloqueadas y la
sincronización no puede pedir sus prefijos; el 01/02/2027 se ven. Con los datos de prueba no hay sombra."""

from datetime import datetime

from django.test import SimpleTestCase, TestCase

from myapp import ui
from tfg_engine.datos import rutas, sombra

from .utiles import ZONA, dentro, reloj

EN_ENERO = datetime(2027, 1, 15, 12, tzinfo=ZONA)
EN_FEBRERO = datetime(2027, 2, 1, 0, 0, tzinfo=ZONA)
RESULTADOS = [p.slug for p in ui.PESTANAS if p.sombra == ui.TOTAL]
PARCIALES = [p.slug for p in ui.PESTANAS if p.sombra == ui.PARCIAL]


class PestanasEnSombra(TestCase):
    def test_en_enero_las_de_resultados_salen_bloqueadas(self):
        dentro(self.client, modo="real")
        with reloj(2027, 1, 15):
            for slug in RESULTADOS:
                r = self.client.get(f"/pestana/{slug}/")
                self.assertContains(r, "Se verá el 01/02/2027", msg_prefix=slug)
                self.assertContains(r, "bloqueado__icono", msg_prefix=slug)

    def test_en_enero_las_parciales_bloquean_su_parte_de_febrero(self):
        dentro(self.client, modo="real")
        with reloj(2027, 1, 15):
            for slug in PARCIALES:
                r = self.client.get(f"/pestana/{slug}/" if slug != "inicio" else "/")
                self.assertTrue(r.context["parte_bloqueada"], slug)
                self.assertContains(r, "Se verá el 01/02/2027", msg_prefix=slug)
                self.assertContains(r, "bloqueado__icono", msg_prefix=slug)

    def test_el_panel_lateral_lleva_candado_en_enero(self):
        dentro(self.client, modo="real")
        with reloj(2027, 1, 15):
            r = self.client.get("/")
        self.assertEqual(r.content.decode().count("panel__candado"), len(RESULTADOS))

    def test_el_1_de_febrero_se_ven(self):
        dentro(self.client, modo="real")
        with reloj(2027, 2, 1, 0, 0):
            for slug in RESULTADOS:
                self.assertNotContains(self.client.get(f"/pestana/{slug}/"), "bloqueado__icono", msg_prefix=slug)

    def test_con_datos_de_prueba_no_hay_sombra_y_sale_la_franja(self):
        dentro(self.client, modo="prueba")
        with reloj(2027, 1, 15):
            for p in ui.PESTANAS:
                r = self.client.get(p.url)
                self.assertEqual(r.status_code, 200, p.slug)
                self.assertNotContains(r, "bloqueado__icono", msg_prefix=p.slug)
                self.assertContains(r, "franja-demo", msg_prefix=p.slug)


class Sincronizacion(SimpleTestCase):
    def test_en_enero_no_se_piden_los_prefijos_en_sombra(self):
        for s in rutas.SALIDAS:
            if s.visible == rutas.SOMBRA and s.contenedor == "respaldo":
                self.assertFalse(sombra.permitido(s.prefijo + "x.json", EN_ENERO), s.clave)

    def test_los_informes_y_las_llamadas_de_la_api_estan_en_sombra(self):
        for ruta in ("fo/.tradingagents/logs/AMD/full_states_log_2027-01-05.json",
                     "fo/.tradingagents/llamadas/2027-01-05/AMD.jsonl",
                     "fo/.tradingagents/memory/trading_memory.md",
                     "lod2/validacion_lod2/sello.json", "mo/motor_riesgo/sombra/2027-01-05.json",
                     "una/carpeta/nueva/que/nadie/ha/clasificado.csv"):
            self.assertFalse(sombra.permitido(ruta, EN_ENERO), ruta)

    def test_en_enero_se_pide_lo_de_siempre(self):
        for ruta in ("intercambio/recomendaciones/2027-01-05/AMD.json", "intercambio/estado/fo/gasto_api.json",
                     "lod3/auditoria_lod3/cadena.csv", "intercambio/parada/lod2/estado.json",
                     "bo/tr_lectura/2027-01-06_0655Z/cartera_real.csv"):
            self.assertTrue(sombra.permitido(ruta, EN_ENERO), ruta)

    def test_en_febrero_se_pide_todo_lo_clasificado(self):
        for s in rutas.SALIDAS:
            if s.contenedor == "respaldo":
                self.assertTrue(sombra.permitido(s.prefijo + ("x.json" if s.prefijo.endswith("/") else ""),
                                                 EN_FEBRERO), s.clave)

    def test_el_modo_de_prueba_solo_recibe_datos_demo(self):
        self.assertEqual(rutas.raiz("prueba"), rutas.DATOS_DEMO)
        self.assertEqual(rutas.raiz("real"), rutas.RESPALDO_LOCAL)
        with self.assertRaises(ValueError):
            rutas.raiz("otro")

    def test_cada_pestana_del_inventario_existe(self):
        for s in rutas.SALIDAS:
            for p in s.pestanas:
                self.assertIn(p, ui.POR_SLUG, s.clave)
