"""Pestañas de enero (fase 5): Inicio, Recomendaciones, Mi diario, Cartera real, Operación y costes y la parte de enero
de Validación y Auditoría, con los datos de prueba y con una copia real falsa en enero. Comprueba que se ven con
contenido, que los informes completos y lo demás en sombra siguen bloqueados con los datos reales, que el gasto es el
de api_key.coste, que el diario solo añade filas (y nunca con los datos de prueba), que el PDF se descarga, que el modo
de prueba no abre nada de datos_locales ni del diario del portátil y que cada conexión con Trade Republic se anota.
Sin red ni Azure: el estudio de prueba es uno ligero (demo.generar sin los cálculos) en una carpeta temporal."""

import builtins
import csv
import io
import shutil
import tempfile
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase

from api_key import coste as api_coste
from myapp import ui
from myapp.models import ConexionTR, SubidaDiario
from tfg.lod3_auditoria.auditoria_lod3 import GENESIS, eslabon
from tfg_engine.back_office import diario as bo_diario
from tfg_engine.datos import demo, rutas, sincronizar
from tfg_engine.datos.modo import PRUEBA, REAL
from tfg_engine.operacion import estado as op_estado

from .test_datos import borrar
from .test_trade_republic import AJAX, RAPIDO, _ConDobles
from .utiles import CONTRASENA, ZONA, crear_usuario, dentro, reloj

ENERO = (2027, 1, 15)
PESTANAS = ("/", "/pestana/recomendaciones/", "/pestana/diario/", "/pestana/cartera-real/", "/pestana/operacion/",
            "/pestana/validacion/", "/pestana/auditoria/")
_ESTUDIO: list[Path] = []


def _dia_de(noche: str) -> str:
    from tfg_engine.front_office import recomendaciones as fo_rec

    return fo_rec.dia_de(noche)


def estudio() -> Path:
    """Un estudio de prueba ligero (sin los scripts de cálculo) para este módulo, con un PDF y una cadena de la LoD3
    hechos a mano (sin calcular no los hay)."""
    if not _ESTUDIO:
        raiz = Path(tempfile.mkdtemp(prefix="tfg_enero_")) / "datos_demo"
        demo.generar(raiz, calcular=False, progreso=lambda _t: None)
        noche = sorted(p.name for p in (raiz / "intercambio" / "recomendaciones").iterdir())[-1]
        from n8n_telegram.pdf_diario import nombre_pdf

        pdf = raiz / "intercambio" / "telegram" / noche / nombre_pdf(noche)          # con el día, desde el 31/12/2026
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(b"%PDF-1.4\n% DATOS DE PRUEBA\n")
        cadena = raiz / "lod3" / "auditoria_lod3" / "cadena.csv"
        cadena.parent.mkdir(parents=True, exist_ok=True)
        filas, anterior = [], GENESIS
        for n in (1, 2, 3):
            momento, huella = f"2027-01-0{n + 3}T22:00:00+00:00", f"{n:064x}"
            actual = eslabon(anterior, n, momento, huella)
            filas.append({"n": n, "momento_utc": momento, "archivos": 10 * n, "huella_manifiesto": huella,
                          "eslabon_anterior": anterior, "eslabon": actual})
            anterior = actual
        with cadena.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(filas[0]))
            w.writeheader()
            w.writerows(filas)
        _ESTUDIO.append(raiz)
    return _ESTUDIO[0]


def tearDownModule():
    if _ESTUDIO:
        borrar(_ESTUDIO[0].parent)


class _ConEstudio:
    def setUp(self):
        super().setUp()
        self.raiz = estudio()
        parche = mock.patch.object(rutas, "DATOS_DEMO", self.raiz)
        parche.start()
        self.addCleanup(parche.stop)


class _ConCopiaReal(_ConEstudio):
    """La copia real es el estudio de prueba copiado en datos_locales/respaldo (temporal de las pruebas): así los
    lectores la tratan como real y la sombra se aplica."""

    def setUp(self):
        super().setUp()
        borrar(rutas.RESPALDO_LOCAL)
        shutil.copytree(self.raiz, rutas.RESPALDO_LOCAL, ignore=shutil.ignore_patterns("_demo"))
        self.addCleanup(borrar, rutas.RESPALDO_LOCAL)
        self.reloj = reloj(*ENERO)
        self.reloj.start()
        self.addCleanup(self.reloj.stop)


# ── con los datos de prueba ─────────────────────────────────────────────────────────────────────────────────────
class ConDatosDePrueba(_ConEstudio, TestCase):
    def setUp(self):
        super().setUp()
        dentro(self.client, PRUEBA)

    def test_las_siete_pestanas_de_enero_tienen_contenido(self):
        for url in PESTANAS:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            texto = r.content.decode()
            self.assertIn("DATOS DE PRUEBA", texto, url)
            self.assertNotIn("se generan en la fase 4", texto, url)
            self.assertNotIn("se construye en la fase 5", texto, url)
            self.assertNotIn("Aún no hay datos de prueba", texto, url)

    def test_inicio_con_las_diez_fichas_y_la_cuadricula(self):
        r = self.client.get("/")
        self.assertEqual(len(r.context["fichas"]), 10)
        self.assertTrue(all(f["rating"] for f in r.context["fichas"]))
        self.assertTrue(r.context["cuadricula"]["columnas"])
        self.assertContains(r, "Recomendaciones del día")
        self.assertContains(r, "Últimas 7 ventanas")

    def test_recomendaciones_con_ficha_historial_e_informe_completo(self):
        noche = sorted(p.name for p in (self.raiz / "intercambio" / "recomendaciones").iterdir())[-1]
        r = self.client.get(f"/pestana/recomendaciones/?fecha={noche}&valor=NVDA")
        self.assertEqual(r.context["valor"], "NVDA")
        self.assertIsNotNone(r.context["ficha"])
        self.assertIn("mapa", r.context["graficos"])
        self.assertIn("DATOS DE PRUEBA", str(r.context["graficos"]["mapa"]["layout"]["title"]))
        informe = r.context["informe"]
        self.assertIsNotNone(informe)
        self.assertGreaterEqual(len(informe["secciones"]), 5)
        self.assertContains(r, informe["secciones"][0]["titulo"])
        self.assertFalse(r.context["informe_bloqueado"])

    def test_se_busca_por_el_dia_para_el_que_valen(self):
        from tfg_engine.front_office import recomendaciones as fo_rec

        noche = sorted(p.name for p in (self.raiz / "intercambio" / "recomendaciones").iterdir())[-1]
        dia = fo_rec.dia_de(noche)
        self.assertGreater(dia, noche)
        r = self.client.get(f"/pestana/recomendaciones/?dia={dia}&valor=NVDA")
        self.assertEqual((r.context["dia_sel"], r.context["fecha"]), (dia, noche))
        self.assertEqual(r.context["fechas"][0]["dia"], dia)                 # el selector, con días
        self.assertContains(r, f"Recomendaciones para el {fo_rec.texto_dia(dia)}")
        self.assertContains(r, f"decididas la noche del {fo_rec.texto_dia(noche)}")
        self.assertContains(r, 'title="Horizonte en sesiones">Horizonte</th>')
        self.assertContains(r, f'href="?dia={dia}&amp;valor=ANT"')
        self.assertEqual(r.context["historial_tabla"][0]["fecha"], dia)
        # el enlace antiguo, con la noche, lleva al mismo día
        self.assertEqual(self.client.get(f"/pestana/recomendaciones/?fecha={noche}").context["dia_sel"], dia)

    def test_la_ficha_en_espanol(self):
        r = self.client.get("/pestana/recomendaciones/?valor=NVDA")
        ficha, html = r.context["ficha"], r.content.decode()
        self.assertIn(ficha["conviccion"], ("baja", "media", "alta"))
        self.assertTrue(ficha["horizonte"].isdigit())
        self.assertRegex(ficha["objetivo"], r"^[\d.]+,\d\d USD$")
        etiquetas = [e for e, _v in ficha["plan"]]
        self.assertEqual(etiquetas[0], "Acción")
        self.assertIn(dict(ficha["plan"])["Acción"], ("Comprar", "Mantener", "Vender"))
        self.assertIn("Precio de entrada", etiquetas)
        for ingles in ("FINAL TRANSACTION PROPOSAL", "not provided", ">Overweight<", ">Underweight<", "PDF de la noche"):
            self.assertNotIn(ingles, html)
        for f in r.context["fichas"]:
            self.assertIn(f["conviccion"], ("baja", "media", "alta"))
            self.assertTrue(f["horizonte"].isdigit())

    def test_el_pdf_se_encuentra_con_el_nombre_antiguo_y_con_el_nuevo(self):
        from tfg_engine.operacion import estado as op_estado

        noches = sorted(p.name for p in (self.raiz / "intercambio" / "recomendaciones").iterdir())
        antigua = noches[-2]                                      # sin PDF en este estudio ligero
        pdf = self.raiz / "intercambio" / "telegram" / antigua / f"recomendaciones_{antigua}.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(b"%PDF-1.4\n")
        try:
            self.assertEqual(op_estado.pdf(self.raiz, antigua), pdf)
            self.assertEqual(set(op_estado.pdfs(self.raiz)), {antigua, noches[-1]})
            self.assertEqual(op_estado.pdf(self.raiz, noches[-1]).name, f"recomendaciones_{_dia_de(noches[-1])}.pdf")
        finally:
            pdf.unlink()
            pdf.parent.rmdir()

    def test_un_parametro_raro_no_rompe_nada(self):
        r = self.client.get("/pestana/recomendaciones/?fecha=../../etc&valor=<script>")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "<script>alert")
        self.assertEqual(r.context["valor"], "ANT")

    def test_el_pdf_se_descarga_con_la_marca_en_el_nombre(self):
        from tfg_engine.front_office import recomendaciones as fo_rec

        noche = sorted(p.name for p in (self.raiz / "intercambio" / "telegram").iterdir() if p.is_dir())[-1]
        dia = fo_rec.dia_de(noche)
        r = self.client.get(f"/pestana/recomendaciones/pdf/{dia}/")                # se pide por el día
        self.assertEqual(r.status_code, 200)
        self.assertIn(f"recomendaciones_{dia}_DATOS_DE_PRUEBA.pdf", r["Content-Disposition"])
        self.assertEqual(b"".join(r.streaming_content)[:8], b"%PDF-1.4")
        self.assertEqual(self.client.get("/pestana/recomendaciones/pdf/2027-01-01/").status_code, 404)
        self.assertEqual(self.client.get("/pestana/recomendaciones/pdf/no-es-fecha/").status_code, 404)

    def test_operacion_cuadra_con_api_key_coste(self):
        r = self.client.get("/pestana/operacion/?mes=2027-01")
        gasto = r.context["gasto"]
        self.assertEqual(gasto["origen"], "llamadas")
        fijada = dict(api_coste.leer_config(api_coste.CONFIG))
        precios = api_coste.leer_precios(fijada.get("TFG_PRECIOS_USD_MTOK", ""))
        carpeta = self.raiz / "fo" / ".tradingagents" / "llamadas"
        filas = api_coste.ejecuciones([carpeta], date(2027, 1, 1), date(2027, 1, 31), precios,
                                      str(self.raiz / "fo" / "pruebas_modelo"))
        self.assertAlmostEqual(gasto["acumulado"][-1], sum(f["coste_usd"] for f in filas), places=2)
        self.assertAlmostEqual(gasto["acumulado"][-1], gasto["resumen"]["gasto_mes_usd"], places=2)
        self.assertEqual(gasto["topes"]["mes"], float(fijada["TFG_TOPE_MENSUAL_USD"]))
        self.assertIn("rutina", r.context["graficos"])
        self.assertIn("acumulado", r.context["graficos"])
        self.assertEqual(r.context["conexiones"], [])          # las conexiones de la cuenta real no salen aquí

    def test_validacion_con_los_treinta_modelos_y_las_comprobaciones(self):
        r = self.client.get("/pestana/validacion/")
        self.assertEqual(len(r.context["modelos"]), 30)
        self.assertTrue(r.context["comprobaciones"])
        self.assertContains(r, "Coincide")
        self.assertIn("febrero", r.context)                               # con los de prueba, también lo de febrero

    def test_auditoria_verifica_la_cadena_y_detecta_un_eslabon_cambiado(self):
        r = self.client.get("/pestana/auditoria/")
        self.assertTrue(r.context["todos_bien"])
        self.assertEqual(len(r.context["eslabones"]), 3)
        cadena = self.raiz / "lod3" / "auditoria_lod3" / "cadena.csv"
        original = cadena.read_bytes()
        self.addCleanup(cadena.write_bytes, original)
        filas = list(csv.DictReader(io.StringIO(original.decode())))
        filas[1]["huella_manifiesto"] = "f" * 64                       # el eslabón 2 ya no es la huella de sus datos
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(filas[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(filas)
        cadena.write_text(buf.getvalue(), encoding="utf-8")
        r = self.client.get("/pestana/auditoria/")
        self.assertFalse(r.context["todos_bien"])
        self.assertEqual([e["n"] for e in r.context["rotos"]], ["2"])
        self.assertContains(r, "no verifican")

    def test_cartera_real_valorada_con_la_copia_de_precios(self):
        r = self.client.get("/pestana/cartera-real/")
        pos = r.context["pos"]
        self.assertIsNotNone(pos)
        self.assertIsNotNone(pos["total"])
        self.assertIn("pesos", r.context["graficos"])
        self.assertAlmostEqual(sum(f["peso"] or 0 for f in pos["filas"]) + (pos["peso_efectivo"] or 0), 1.0, places=6)

    def test_el_diario_no_se_escribe_ni_se_sube(self):
        r = self.client.get("/pestana/diario/")
        self.assertTrue(r.context["deshabilitado"])
        self.assertContains(r, "fieldset class=\"formulario__grupo\" disabled")
        datos = {"tipo": "decision", "paso": "confirmar", "valor": "NVDA", "decision": "Hold", "pm": "Hold",
                 "accion": "aprueba", "motivo": "prueba"}
        self.assertRedirects(self.client.post("/pestana/diario/anotar/", datos), "/pestana/diario/",
                             fetch_redirect_response=False)
        with mock.patch.object(bo_diario, "subir") as subir:
            self.client.post("/pestana/diario/subir/")
        subir.assert_not_called()
        self.assertFalse((rutas.DIARIO_LOCAL / "diario_decisiones.csv").exists())
        self.assertEqual(SubidaDiario.objects.count(), 0)

    def test_el_modo_de_prueba_no_abre_nada_real(self):
        """Ninguna pestaña de enero abre un archivo de datos_locales ni del diario del portátil."""
        rutas.DIARIO_LOCAL.mkdir(parents=True, exist_ok=True)
        (rutas.DIARIO_LOCAL / "diario_decisiones.csv").write_text("fecha,hora,valor,decision,rating_pm,accion,motivo\n",
                                                                   encoding="utf-8")
        self.addCleanup(borrar, rutas.DIARIO_LOCAL)
        abiertos = []
        abrir_original = builtins.open

        def espia(archivo, *args, **kwargs):
            if isinstance(archivo, (str, Path)):
                abiertos.append(Path(archivo).resolve())
            return abrir_original(archivo, *args, **kwargs)

        with mock.patch.object(builtins, "open", espia), mock.patch.object(io, "open", espia):
            for url in PESTANAS:
                self.assertEqual(self.client.get(url).status_code, 200, url)
        prohibidas = (rutas.DATOS_LOCALES.resolve(), rutas.DIARIO_LOCAL.resolve())
        reales = [p for p in abiertos if any(p.is_relative_to(x) for x in prohibidas)]
        self.assertEqual(reales, [])
        self.assertTrue(any(p.is_relative_to(self.raiz.resolve()) for p in abiertos))     # sí lee el de prueba


# ── con los datos reales, en enero ──────────────────────────────────────────────────────────────────────────────
class ConDatosRealesEnEnero(_ConCopiaReal, TestCase):
    def setUp(self):
        super().setUp()
        dentro(self.client, REAL)

    def test_las_pestanas_de_enero_se_ven_sin_errores_de_sombra(self):
        for url in PESTANAS:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertNotIn("DATOS DE PRUEBA</span>", r.content.decode(), url)

    def test_el_informe_completo_sigue_bloqueado(self):
        noche = sorted(p.name for p in (rutas.RESPALDO_LOCAL / "intercambio" / "recomendaciones").iterdir())[-1]
        r = self.client.get(f"/pestana/recomendaciones/?fecha={noche}&valor=NVDA")
        self.assertTrue(r.context["informe_bloqueado"])
        self.assertIsNone(r.context["informe"])
        self.assertContains(r, "no se ven durante el estudio")
        self.assertIsNotNone(r.context["ficha"])                          # lo que trae el PDF sí se ve

    def test_el_gasto_sale_de_los_resumenes_de_la_vm(self):
        r = self.client.get("/pestana/operacion/")
        self.assertEqual(r.context["gasto"]["origen"], "resumenes")
        self.assertContains(r, "están en sombra hasta el 01/02/2027")

    def test_las_partes_de_febrero_con_candado(self):
        for url in ("/pestana/cartera-real/", "/pestana/validacion/", "/pestana/auditoria/"):
            r = self.client.get(url)
            self.assertTrue(r.context["parte_bloqueada"], url)
            self.assertContains(r, "Se verá el 01/02/2027")

    def test_desde_febrero_el_informe_se_ve(self):
        self.reloj.stop()
        with reloj(2027, 2, 1, 10):
            noche = sorted(p.name for p in (rutas.RESPALDO_LOCAL / "intercambio" / "recomendaciones").iterdir())[-1]
            r = self.client.get(f"/pestana/recomendaciones/?fecha={noche}&valor=NVDA")
        self.reloj.start()
        self.assertFalse(r.context["informe_bloqueado"])
        self.assertIsNotNone(r.context["informe"])


class MiDiarioConDatosReales(_ConCopiaReal, TestCase):
    def setUp(self):
        super().setUp()
        dentro(self.client, REAL)
        borrar(rutas.DIARIO_LOCAL)
        self.addCleanup(borrar, rutas.DIARIO_LOCAL)
        self.diario = rutas.DIARIO_LOCAL / "diario_decisiones.csv"

    def _decision(self, paso, **cambios):
        datos = {"tipo": "decision", "paso": paso, "valor": "NVDA", "decision": "Hold", "pm": "Hold",
                 "accion": "aprueba", "motivo": "revisado el PDF"}
        datos.update(cambios)
        return self.client.post("/pestana/diario/anotar/", datos)

    def test_revisar_no_escribe_y_confirmar_anade_al_final(self):
        self._decision("revisar")
        previa = self.client.session["diario_previa"]
        self.assertEqual(previa["fila"][2:], ["NVDA", "Hold", "Hold", "aprueba", "revisado el PDF"])
        self.assertFalse(self.diario.exists())
        self._decision("confirmar")
        primera = self.diario.read_bytes()
        self.assertEqual(len(primera.decode().splitlines()), 2)                    # cabecera y una fila
        self._decision("confirmar", valor="AMD", decision="Underweight", pm="Hold", accion="modifica",
                       motivo="menos peso")
        segunda = self.diario.read_bytes()
        self.assertTrue(segunda.startswith(primera))                              # solo se añade al final
        self.assertEqual(len(segunda.decode().splitlines()), 3)

    def test_las_reglas_del_diario_se_aplican(self):
        r = self._decision("revisar", decision="Buy", pm="Hold", accion="aprueba")
        self.assertRedirects(r, "/pestana/diario/", fetch_redirect_response=False)
        self.assertNotIn("diario_previa", self.client.session)
        mensajes = [str(m) for m in r.wsgi_request._messages]
        self.assertTrue(any("aprueba" in m for m in mensajes), mensajes)
        self._decision("confirmar", valor="NOEXISTE")
        self.assertFalse(self.diario.exists())

    def test_investing_en_dos_pasos(self):
        self.client.post("/pestana/diario/anotar/", {"tipo": "investing", "paso": "revisar", "valor": "ORCL",
                                                     "senal": "Strong Buy"})
        self.assertEqual(self.client.session["diario_previa"]["fila"][1:], ["ORCL", "diario", "Strong Buy"])
        self.client.post("/pestana/diario/anotar/", {"tipo": "investing", "paso": "confirmar", "valor": "ORCL",
                                                     "senal": "Strong Buy"})
        self.assertIn("ORCL,diario,Strong Buy", (rutas.DIARIO_LOCAL / "investing.csv").read_text(encoding="utf-8"))

    def test_subir_anota_las_huellas_y_el_estado_pasa_a_subida(self):
        self._decision("confirmar")
        with mock.patch.object(sincronizar, "buscar_cuenta", return_value="cuentadeprueba"), \
                mock.patch.object(bo_diario, "subir", return_value=(True, "subido")) as subir:
            self.client.post("/pestana/diario/subir/")
        subir.assert_called_once_with(rutas.DIARIO_LOCAL, "cuentadeprueba")
        subida = SubidaDiario.objects.get()
        self.assertEqual(subida.huellas["diario_decisiones.csv"], bo_diario.huella(self.diario))
        r = self.client.get("/pestana/diario/")
        estado = {e["archivo"]: e["estado"] for e in r.context["estados"]}
        self.assertIn(estado["diario_decisiones.csv"], ("subida", "no_amplia"))


# ── conexiones con Trade Republic ───────────────────────────────────────────────────────────────────────────────
@RAPIDO
class ConexionesAnotadas(_ConDobles, TestCase):
    def test_cada_entrada_correcta_se_anota_sin_datos(self):
        crear_usuario(perfil=True)
        self.client.post("/acceso/", {"usuario": "javier", "contrasena": CONTRASENA})
        self.assertEqual(self.client.get("/trade-republic/estado/", headers=AJAX).json()["estado"], "bien")
        conexion = ConexionTR.objects.get()
        self.assertEqual(conexion.tipo, ConexionTR.ENTRADA)
        self.assertIsNotNone(conexion.hasta)
        self.assertFalse(conexion.simulado)
        self.client.get("/trade-republic/estado/", headers=AJAX)                   # repetir no la duplica
        self.assertEqual(ConexionTR.objects.count(), 1)


# ── piezas sueltas ──────────────────────────────────────────────────────────────────────────────────────────────
class PiezasSueltas(SimpleTestCase):
    def _en(self, *fecha):
        return op_estado.proxima_ventana(datetime(*fecha, tzinfo=ZONA))

    def test_proxima_ventana(self):
        v = self._en(2027, 1, 4, 20, 0)                       # lunes por la tarde → noche
        self.assertEqual((v["nombre"], v["inicio"].hour, v["en_marcha"]), ("noche", 22, False))
        v = self._en(2027, 1, 4, 22, 45)
        self.assertTrue(v["en_marcha"])
        v = self._en(2027, 1, 5, 7, 0)                        # martes temprano → la mañana del PDF, a las 07:45
        self.assertEqual((v["nombre"], v["inicio"].hour, v["inicio"].minute), ("mañana", 7, 45))
        v = self._en(2027, 1, 9, 7, 0)                        # sábado → no hay mañana: la del lunes
        self.assertEqual((v["nombre"], v["inicio"].day, v["inicio"].hour), ("mañana", 11, 7))
        v = self._en(2027, 1, 8, 23, 45)                      # viernes después de la noche → la mañana del lunes
        self.assertEqual((v["nombre"], v["inicio"].day), ("mañana", 11))
        v = self._en(2027, 2, 1, 8, 45)                       # el día 1 (lunes) → la ventana larga
        self.assertEqual((v["nombre"], v["inicio"].hour), ("día 1", 9))

    def test_falta(self):
        ahora = datetime(2027, 1, 4, 20, 0, tzinfo=ZONA)
        self.assertEqual(op_estado.falta(ahora, datetime(2027, 1, 4, 22, 30, tzinfo=ZONA)), "dentro de 2 h 30 min")
        self.assertEqual(op_estado.falta(ahora, datetime(2027, 1, 4, 20, 5, tzinfo=ZONA)), "dentro de 5 min")

    def test_el_markdown_escapa_el_html(self):
        html = ui.markdown_seguro("# Título\n- **uno** <script>alert(1)</script>\n\ntexto <b>x</b>")
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("<strong>uno</strong>", html)
        self.assertIn('<h3 class="md__titulo">Título</h3>', html)

    def test_las_tablas_de_markdown_son_tablas_y_escapan(self):
        html = ui.markdown_seguro("| Indicador | Valor |\n|---|---|\n| RSI <b>14</b> | 54 |\n\n> nota")
        self.assertIn('<table class="md__tabla-html">', html)
        self.assertIn("<th>Indicador</th>", html)
        self.assertIn('<td class="num">54</td>', html)
        self.assertIn("RSI &lt;b&gt;14&lt;/b&gt;", html)
        self.assertIn('<blockquote class="md__cita">nota</blockquote>', html)
        # Una tabla que no cuadra (filas de distinto ancho) se queda como texto monoespaciado
        self.assertIn('<pre class="md__tabla">', ui.markdown_seguro("| a | b |\n|---|---|\n| solo uno |"))

    def test_el_chip_de_la_sesion_de_la_vm(self):
        from myapp.server import _chip_sesion_vm

        self.assertEqual(_chip_sesion_vm({"estado": "ok"}), {"tono": "bien", "texto": "Válida"})
        self.assertEqual(_chip_sesion_vm({"estado": "caducada"})["tono"], "critico")
        self.assertEqual(_chip_sesion_vm({"estado": "aviso"})["tono"], "aviso")
        self.assertEqual(_chip_sesion_vm(None), {"tono": "aviso", "texto": "Sin datos"})

    def test_la_ficha_quita_la_propuesta_final_del_trader(self):
        from tfg_engine.front_office import recomendaciones as fo_recs

        f = fo_recs.ficha({"decision_pm": "", "plan_trader": "**Action**: Hold\n**Position Sizing**: 4% of portfolio\n"
                                                             "FINAL TRANSACTION PROPOSAL: **HOLD**"})
        self.assertEqual(f["tamano"], "4% of portfolio")

    def test_cabeceras_y_decimales(self):
        from myapp.templatetags.ui_tags import decimal_es, etiqueta_columna

        self.assertEqual(etiqueta_columna("rating_pm"), "Rating del PM")
        self.assertEqual(etiqueta_columna("fecha_decision"), "Fecha de la decisión")
        self.assertEqual(etiqueta_columna("clase_decision"), "Clase de la decisión")
        self.assertEqual(etiqueta_columna("dias_sin_ejecucion"), "Días sin ejecución")
        self.assertEqual(etiqueta_columna("Solo acierta el PM"), "Solo acierta el PM")
        self.assertEqual(decimal_es("0.167 $"), "0,167 $")
        self.assertEqual(decimal_es("10 de 10"), "10 de 10")

    def test_lo_que_se_ve_en_espanol(self):
        """Lo que la VM deja en inglés se enseña en español; el texto de los agentes y los nombres propios, no."""
        from tfg_engine.idioma import figura_es, nombre_es, texto_es

        for ingles, espanol in (("Overweight", "Sobreponderar"), ("Strong Buy", "Compra fuerte"), ("medium", "media"),
                                ("Siempre Hold · 1/N", "Siempre Mantener · 1/N"), ("Frente a Hold", "Frente a Mantener"),
                                ("Réplica Strong Sell", "Réplica venta fuerte"), ("Overweight (64)", "Sobreponderar (64)"),
                                ("Agentes (Portfolio Manager)", "Agentes (PM)"), ("True", "sí"), ("nan", "—"),
                                ("Tracking error", "Error de seguimiento"), ("Information ratio", "Ratio de información"),
                                ("Investing", "Investing"), ("ARIMA (5,1,0)", "ARIMA (5,1,0)"), ("NVDA", "NVDA")):
            self.assertEqual(nombre_es(ingles), espanol)
        self.assertEqual(texto_es("razonan con esfuerzo low; un solo modelo: True"),
                         "razonan con esfuerzo bajo; un solo modelo: sí")
        self.assertEqual(texto_es("Agente Market Analyst (de M01)"), "Agente analista de mercado (de M01)")
        self.assertEqual(texto_es("Overweight y Underweight se descartaban"), "Sobreponderar e Infraponderar se descartaban")
        self.assertEqual(texto_es("| high | 20 | 90,0 % |\n| x | nan |"), "| alta | 20 | 90,0 % |\n| x | — |")
        self.assertEqual(texto_es("precisión, recall, F1"), texto_es(texto_es("precisión, recall, F1")))
        self.assertIn("exhaustividad (recall)", texto_es("precisión, recall, F1"))
        fig = figura_es({"data": [{"name": "Siempre Overweight · 1/N", "y": ["Hold (53)", "2027-01-04"],
                                   "x": [0.5, 0.2], "customdata": [["Hold"]], "hovertemplate": "%{y}: %{x}"}],
                         "layout": {"title": {"text": "Recall por clase"}}})
        self.assertEqual(fig["data"][0]["name"], "Siempre Sobreponderar · 1/N")
        self.assertEqual(fig["data"][0]["y"], ["Mantener (53)", "2027-01-04"])
        self.assertEqual(fig["data"][0]["customdata"], [["Hold"]])        # lo que usa el JavaScript, tal cual
        self.assertEqual(fig["layout"]["title"]["text"], "Exhaustividad (recall) por clase")
        from tfg_engine.front_office.recomendaciones import etiquetas_es, hablantes_es

        self.assertEqual(etiquetas_es("**Rating**: Overweight\n**Overall Sentiment:** **Mixed** (Score: 5.1/10)\n"
                                      "**Price Target**: 85.62\n**Catalysts**: not provided\n**Action**: Hold"),
                         "**Rating**: Sobreponderar\n**Sentimiento general:** **Mixto** (Puntuación: 5.1/10)\n"
                         "**Precio objetivo**: 85.62\n**Catalizadores**: no indicado\n**Acción**: Mantener")

        self.assertEqual(hablantes_es("Bull Analyst: sube.\n**Bear Analyst**: baja; el Bull Analyst dijo"),
                         "Investigador alcista: sube.\n**Investigador bajista**: baja; el Bull Analyst dijo")

    def test_los_pasos_que_avisos_no_nombra(self):
        self.assertEqual(op_estado.nombre_paso("tfg-tg-sesion"), "aviso de la sesión de Trade Republic")
        self.assertEqual(op_estado.nombre_paso("tfg-bo-tr-estado", 2),
                         "comprobación de la sesión de Trade Republic (otra vez, a las 23:00)")

    def test_las_esperas_de_la_rutina(self):
        """La hora de cada paso respeta las esperas de rutina.sh: 23:00 y 23:05 por la noche, 08:00 por la mañana; y el
        PDF, con la fecha en el nombre de la unidad, va en una sola fila."""
        noche = {"ventana": "noche", "fecha": "2027-01-12", "inicio_utc": "2027-01-12T21:31:00Z",
                 "pasos": [{"unidad": "tfg-bo-tr-estado", "resultado": "bien", "segundos": 5},
                           {"unidad": "tfg-fo-agentes", "resultado": "bien", "segundos": 900},
                           {"unidad": "tfg-bo-tr-estado", "resultado": "bien", "segundos": 5},
                           {"unidad": "tfg-bo-tr", "resultado": "bien", "segundos": 60},
                           {"unidad": "tfg-bo-conciliacion", "resultado": "bien", "segundos": 5}]}
        horas = [p["hora"] for p in op_estado._pasos(noche)]
        self.assertEqual(horas, ["22:31", "22:31", "23:00", "23:05", "23:06"])
        mananas = [{"ventana": "manana", "fecha": f, "inicio_utc": i,
                    "pasos": [{"unidad": "tfg-bo-tr-estado", "resultado": "bien", "segundos": 3},
                              {"unidad": f"tfg-tg-pdf@{f}", "resultado": "bien", "segundos": 20}]}
                   for f, i in (("2027-01-08", "2027-01-11T06:47:00Z"), ("2027-01-11", "2027-01-12T06:47:00Z"))]
        c = op_estado.cuadricula(None, mananas)
        self.assertEqual([f["clave"] for f in c["filas"]], ["tfg-bo-tr-estado", "tfg-tg-pdf"])
        self.assertEqual([p["hora"] for p in c["filas"][1]["celdas"]], ["08:00", "08:00"])
        self.assertEqual([col["dia"] for col in c["columnas"]], ["11/01", "12/01"])
