"""Fase 4, los datos: el estudio de prueba (pequeño y sin los scripts, para que sea rápido), los lectores de cada oficina,
la sombra dentro de los lectores, la sincronización con un Blob falso, el historial y la neutralidad de los datos de
prueba. Sin red: Blob es un doble y la copia real es una carpeta temporal (tests/__init__.py)."""

from __future__ import annotations

import importlib
import json
import os
import shutil
import stat
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from django.test import SimpleTestCase, TestCase
from scipy import stats

from myapp.models import Sincronizacion
from tfg_engine.back_office import cartera, diario, investing
from tfg_engine.datos import demo, lector, reloj as reloj_fijo, rutas, sincronizar, sombra
from tfg_engine.front_office import recomendaciones
from tfg_engine.lod2 import gobierno
from tfg_engine.lod3 import auditoria
from tfg_engine.operacion import coste, estado

from .utiles import ZONA, dentro, reloj

EN_ENERO = datetime(2027, 1, 15, 12, tzinfo=ZONA)
EN_FEBRERO = datetime(2027, 2, 1, 0, 0, tzinfo=ZONA)
APP = Path(demo.__file__).resolve().parents[2]
PUNTOS = {"Buy": 2, "Overweight": 1, "Hold": 0, "Underweight": -1, "Sell": -2}
PUNTOS_INVESTING = {"Strong Buy": 2, "Buy": 1, "Neutral": 0, "Sell": -1, "Strong Sell": -2}


def borrar(carpeta: Path) -> None:
    def quitar_solo_lectura(func, ruta, _):
        os.chmod(ruta, stat.S_IWRITE | stat.S_IREAD)
        func(ruta)

    if carpeta.exists():
        shutil.rmtree(carpeta, onexc=quitar_solo_lectura)


class EstudioDePrueba:
    """Un estudio de prueba con todos los valores y las 21 noches, sin lanzar los scripts (unos segundos)."""

    _raiz: Path | None = None

    @classmethod
    def raiz(cls) -> Path:
        if cls._raiz is None:
            carpeta = Path(tempfile.mkdtemp(prefix="tfg_demo_")) / "datos_demo"
            demo.generar(carpeta, calcular=False, progreso=lambda _t: None)
            cls._raiz = carpeta
        return cls._raiz


def tearDownModule():
    if EstudioDePrueba._raiz is not None:
        borrar(EstudioDePrueba._raiz.parent)


# ── el estudio de prueba ────────────────────────────────────────────────────────────────────────────────────────
class DatosDePrueba(SimpleTestCase):
    def test_se_genera_con_su_marca_y_todo_dentro_de_su_carpeta(self):
        raiz = EstudioDePrueba.raiz()
        info = demo.info(raiz)
        self.assertEqual(info["marca"], "DATOS DE PRUEBA")
        self.assertEqual(info["semilla"], demo.SEMILLA)
        self.assertEqual(len(info["noches"]), 21)
        self.assertFalse(raiz.with_name(raiz.name + ".anterior").exists())      # el anterior se borra al acabar
        self.assertFalse(demo.generandose(raiz))
        for p in raiz.rglob("*"):
            self.assertTrue(p.resolve().is_relative_to(raiz.resolve()), p)

    def test_el_generador_nunca_mira_la_copia_real(self):
        for modulo in (demo, reloj_fijo, importlib.import_module("tfg_engine.datos.demo_textos")):
            codigo = Path(modulo.__file__).read_text(encoding="utf-8")
            for prohibido in ("RESPALDO_LOCAL", "OBSIDIAN_LOCAL", "DATOS_LOCALES", "datos_locales", "sincronizar"):
                self.assertNotIn(prohibido, codigo, f"{modulo.__name__} menciona {prohibido}")

    def test_los_scripts_corren_sin_red(self):
        env = demo._entorno()
        self.assertEqual(env["HTTPS_PROXY"], "http://127.0.0.1:9")
        self.assertEqual(env["TFG_DEMO"], "1")
        self.assertNotIn("SEC_EDGAR_USER_AGENT", env)

    def test_los_informes_llevan_la_marca_y_la_forma_de_tradingagents(self):
        raiz = EstudioDePrueba.raiz()
        f = recomendaciones.fechas(raiz)[0]
        inf = recomendaciones.informe(raiz, "NVDA", f)
        for clave in ("market_report", "sentiment_report", "news_report", "fundamentals_report",
                      "investment_debate_state", "trader_investment_plan", "risk_debate_state", "final_trade_decision"):
            self.assertIn(clave, inf)
        self.assertIn("DATOS DE PRUEBA", inf["market_report"])
        self.assertIn("**Rating**:", inf["final_trade_decision"])

    def test_los_precios_tienen_niveles_razonables(self):
        csv = EstudioDePrueba.raiz() / demo.META / "precios"
        for t, nivel in demo.NIVEL_2026.items():
            df = pd.read_csv(csv / f"{t}.csv", index_col="Date", parse_dates=True)
            cierre = df["Close"][df.index < demo.INICIO].iloc[-1]     # (en Japón, el 31/12 no hay sesión)
            self.assertTrue(0.8 < cierre / nivel < 1.25, f"{t}: {cierre:.2f} frente a {nivel}")


class Neutralidad(SimpleTestCase):
    """Ninguna fuente del estudio de prueba acierta más que el azar (regla de los datos de prueba neutros)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        raiz = EstudioDePrueba.raiz()
        cls.raiz = raiz
        cierres = {}
        for p in (raiz / demo.META / "precios").glob("*.csv"):
            cierres[p.stem] = pd.read_csv(p, index_col="Date", parse_dates=True)["Close"]
        cls.cierres = cierres

    def _adelante(self, valor: str, fecha: str, sesiones: int = 5) -> float | None:
        s = self.cierres[valor]
        i = s.index.searchsorted(pd.Timestamp(fecha), side="right") - 1
        if i < 0 or i + sesiones >= len(s):
            return None
        return float(np.log(s.iloc[i + sesiones] / s.iloc[i]))

    def _sin_relacion(self, filas: list[tuple[float, float]], quien: str) -> None:
        x, y = zip(*filas)
        rho, p = stats.spearmanr(x, y)
        self.assertGreater(p, 0.05, f"{quien}: rho={rho:.3f}, p={p:.4f} (acierta más que el azar)")

    def test_los_agentes_no_aciertan_mas_que_el_azar(self):
        filas = []
        for f in recomendaciones.fechas(self.raiz):
            for r in recomendaciones.recomendaciones(self.raiz, f):
                y = self._adelante(r["valor"], f)
                if y is not None:
                    filas.append((PUNTOS[r["rating"]], y))
        self.assertGreater(len(filas), 150)
        self._sin_relacion(filas, "Agentes")

    def test_el_humano_no_acierta_mas_que_el_azar(self):
        d = diario.decisiones(self.raiz)
        filas = [(PUNTOS[x.decision], y) for x in d.itertuples() if (y := self._adelante(x.valor, x.fecha)) is not None]
        self._sin_relacion(filas, "Humano")

    def test_el_pm_el_humano_e_investing_reparten_igual_los_cinco_niveles(self):
        # con la recompensa de Trading-R1, una fuente con más Hold o más ventas ganaría o perdería por construcción
        pm = [PUNTOS[r["rating"]] for f in recomendaciones.fechas(self.raiz)
              for r in recomendaciones.recomendaciones(self.raiz, f)]
        hu = [PUNTOS[x] for x in diario.decisiones(self.raiz)["decision"]]
        iv = [PUNTOS_INVESTING[x] for x in investing.senales(self.raiz)["senal"]]
        tabla = [[lista.count(n) for n in (2, 1, 0, -1, -2)] for lista in (pm, hu, iv)]
        tabla = [fila for fila in zip(*tabla) if sum(fila) >= 15]             # niveles con casos suficientes
        p = stats.chi2_contingency(np.array(tabla).T)[1]
        self.assertGreater(p, 0.01, f"repartos distintos: {tabla}")

    def test_investing_no_acierta_mas_que_el_azar(self):
        d = investing.senales(self.raiz)
        filas = [(PUNTOS_INVESTING[x.senal], y) for x in d.itertuples()
                 if (y := self._adelante(x.valor, x.fecha)) is not None]
        self._sin_relacion(filas, "Investing")


# ── lectores ────────────────────────────────────────────────────────────────────────────────────────────────────
class Lectores(SimpleTestCase):
    def test_cada_oficina_lee_el_estudio_de_prueba(self):
        raiz = EstudioDePrueba.raiz()
        f = recomendaciones.fechas(raiz)
        self.assertEqual(len(f), 21)
        recs = recomendaciones.recomendaciones(raiz)
        self.assertEqual(len(recs), 10)
        self.assertEqual([r["valor"] for r in recs], list(recomendaciones.VALORES))   # en el orden del universo
        self.assertIn("QNC", recomendaciones.estado_agentes(raiz, "2027-01-14")["fallidos"])
        self.assertTrue(cartera.instantes(raiz))
        self.assertIn("EFECTIVO", set(cartera.cartera(raiz)["valor"]))
        self.assertIsNotNone(cartera.sesion_tr(raiz))
        self.assertGreater(len(diario.decisiones(raiz)), 50)
        self.assertGreater(len(investing.senales(raiz)), 100)
        self.assertFalse(gobierno.parada(raiz)["parar"])
        self.assertTrue(estado.rutinas(raiz))
        self.assertIn(estado.ultima_rutina(raiz)["ventana"], ("noche", "manana"))
        self.assertIsNotNone(coste.api(raiz))
        self.assertIsNone(auditoria.cabeza(raiz))         # la cadena la hacen los scripts (aquí no se lanzan)

    def test_lo_que_falta_no_es_un_error(self):
        vacia = Path(tempfile.mkdtemp(prefix="tfg_vacia_"))
        try:
            self.assertEqual(recomendaciones.recomendaciones(vacia), [])
            self.assertIsNone(cartera.cartera(vacia))
            self.assertIsNone(gobierno.parada(vacia))
            self.assertEqual(estado.rutinas(vacia), [])
        finally:
            borrar(vacia)

    def test_con_la_copia_real_lo_que_esta_en_sombra_no_se_abre_en_enero(self):
        real = rutas.RESPALDO_LOCAL
        with reloj(2027, 1, 15):
            for clave in [s.clave for s in rutas.SALIDAS if s.visible == rutas.SOMBRA]:
                with self.assertRaises(lector.ErrorSombra, msg=clave):
                    lector.base(real, clave)
            for clave in [s.clave for s in rutas.SALIDAS if s.visible == rutas.SIEMPRE]:
                lector.base(real, clave)                     # lo visible sí
        with reloj(2027, 2, 1, 0, 0):
            for clave in [s.clave for s in rutas.SALIDAS]:
                lector.base(real, clave)

    def test_con_los_datos_de_prueba_no_hay_sombra(self):
        raiz = EstudioDePrueba.raiz()
        with reloj(2027, 1, 15):
            self.assertIsNotNone(recomendaciones.informe(raiz, "NVDA", recomendaciones.fechas(raiz)[0]))

    def test_una_sincronizacion_anterior_cuenta_como_copia_real(self):
        historica = rutas.DATOS_LOCALES / "historial" / "00001" / "respaldo"
        self.assertTrue(lector.es_real(historica))
        with reloj(2027, 1, 15), self.assertRaises(lector.ErrorSombra):
            lector.base(historica, "motor_riesgo")


# ── reloj fijado de los scripts del estudio de prueba ───────────────────────────────────────────────────────────
class RelojFijado(SimpleTestCase):
    def test_los_modulos_del_repositorio_ven_la_hora_fijada(self):
        import n8n_telegram.pdf_diario as pdf

        antes = {n: dict(datetime=vars(m).get("datetime"), date=vars(m).get("date")) for n, m in list(sys.modules.items())
                 if m is not None and n.split(".")[0] in reloj_fijo.PAQUETES}
        try:
            self.assertGreater(reloj_fijo.fijar(datetime.fromisoformat("2027-01-04T22:10:00+00:00")), 0)
            self.assertEqual(pdf.datetime.now(ZONA).strftime("%d/%m/%Y %H:%M"), "04/01/2027 23:10")
            self.assertEqual(pdf.datetime.now().strftime("%H:%M"), "23:10")            # sin zona: hora de Madrid
            self.assertEqual(pdf.date.today().isoformat(), "2027-01-04")
            self.assertTrue(pdf.datetime.fromisoformat("2027-01-05T08:00:00+01:00") > pdf.datetime.now(ZONA))
        finally:                                   # el resto de las pruebas vuelve a ver el reloj de verdad
            for n, clases in antes.items():
                for atributo, clase in clases.items():
                    if clase is not None:
                        setattr(sys.modules[n], atributo, clase)
        with self.assertRaises(ValueError):
            reloj_fijo.clases(datetime(2027, 1, 4, 22, 10))


# ── sincronización ──────────────────────────────────────────────────────────────────────────────────────────────
def blobs() -> dict:
    return {"respaldo": {"intercambio/recomendaciones/2027-01-14/NVDA.json": b'{"valor": "NVDA", "rating": "Hold"}',
                         "intercambio/estado/vm/rutina_manana_2027-01-15.json":
                             b'{"ventana": "manana", "fecha": "2027-01-15", "inicio_utc": "2027-01-15T06:31:00+00:00"}',
                         "lod3/publico/cabeza.txt": b"LoD3 \xc2\xb7 eslab\xc3\xb3n 1",
                         "mo/motor_riesgo/sombra/2027-01-15.json": b'{"secreto": 1}',
                         "lod2/contrastes_principales/informe.md": b"# en sombra",
                         "intercambio/diario/../../fuera.txt": b"no"},
            "obsidian": {"Tesis/NVDA.md": b"# NVDA"}}


class SincronizacionConBlobFalso(SimpleTestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="tfg_sinc_"))
        self.addCleanup(borrar, self.d)

    def _sinc(self, ahora, cliente):
        return sincronizar.sincronizar(ahora, cliente, self.d / "respaldo", self.d / "obsidian", self.d)

    def test_en_enero_solo_baja_lo_visible(self):
        c = sincronizar.ClienteFalso(blobs())
        r = self._sinc(EN_ENERO, c)
        self.assertEqual(r.resultado, "bien")
        bajados = {n for _, n in c.bajados}
        self.assertIn("intercambio/recomendaciones/2027-01-14/NVDA.json", bajados)
        self.assertNotIn("mo/motor_riesgo/sombra/2027-01-15.json", bajados)
        self.assertNotIn("lod2/contrastes_principales/informe.md", bajados)
        listados = [p for cont, p in c.listados if cont == "respaldo"]
        for p in listados:                                   # ni siquiera pide los prefijos en sombra
            self.assertTrue(any(p.startswith(q) or q.startswith(p) for q in rutas.prefijos(rutas.SIEMPRE)), p)
        self.assertFalse((self.d / "respaldo/mo").exists())
        self.assertFalse((self.d / "fuera.txt").exists())
        self.assertTrue((self.d / "obsidian/Tesis/NVDA.md").is_file())

    def test_el_01_02_baja_tambien_lo_que_estaba_en_sombra(self):
        self._sinc(EN_ENERO, sincronizar.ClienteFalso(blobs()))
        c = sincronizar.ClienteFalso(blobs())
        r = self._sinc(EN_FEBRERO, c)
        self.assertEqual({n for _, n in c.bajados},
                         {"mo/motor_riesgo/sombra/2027-01-15.json", "lod2/contrastes_principales/informe.md"})
        self.assertEqual(r.descargados, 2)

    def test_solo_baja_lo_que_cambia_y_guarda_la_version_anterior(self):
        self._sinc(EN_ENERO, sincronizar.ClienteFalso(blobs()))
        cambiados = blobs()
        cambiados["respaldo"]["lod3/publico/cabeza.txt"] = b"LoD3 eslabon 2"
        c = sincronizar.ClienteFalso(cambiados)
        r = self._sinc(EN_ENERO, c)
        self.assertEqual([n for _, n in c.bajados], ["lod3/publico/cabeza.txt"])
        self.assertEqual(r.descargados, 1)
        self.assertEqual(len([p for p in (self.d / "versiones").rglob("*") if p.is_file()]), 1)

    def test_los_archivos_quedan_de_solo_lectura(self):
        self._sinc(EN_ENERO, sincronizar.ClienteFalso(blobs()))
        for p in (self.d / "respaldo").rglob("*"):
            if p.is_file():
                self.assertFalse(os.access(p, os.W_OK), p)

    def test_el_manifiesto_lleva_la_huella_de_cada_archivo_y_se_puede_rehacer(self):
        r1 = self._sinc(EN_ENERO, sincronizar.ClienteFalso(blobs()))
        cuerpo = json.loads(Path(r1.manifiesto).read_text(encoding="utf-8"))
        self.assertEqual(len(r1.manifiesto_sha256), 64)
        self.assertIn("respaldo/lod3/publico/cabeza.txt", cuerpo["archivos"])
        cambiados = blobs()
        cambiados["respaldo"]["lod3/publico/cabeza.txt"] = b"LoD3 eslabon 2"
        self._sinc(EN_ENERO, sincronizar.ClienteFalso(cambiados))
        n = sincronizar.restaurar(Path(r1.manifiesto), self.d / "antes", self.d / "respaldo", self.d / "obsidian",
                                  self.d / "versiones")
        self.assertEqual(n, len(cuerpo["archivos"]))
        self.assertEqual((self.d / "antes/respaldo/lod3/publico/cabeza.txt").read_bytes(), blobs()["respaldo"]
                         ["lod3/publico/cabeza.txt"])

    def test_un_error_de_azure_se_explica_y_no_rompe_nada(self):
        r = self._sinc(EN_ENERO, sincronizar.ClienteFalso(error="No hay una sesión de Azure válida en este portátil"))
        self.assertEqual(r.resultado, "error")
        self.assertIn("az login", sincronizar._traducir(type("CredentialUnavailableError", (Exception,), {})(), "x")
                      .args[0])
        self.assertIn("Storage Blob Data Reader", sincronizar._traducir(
            type("E", (Exception,), {"response": type("R", (), {"status_code": 403})()})(), "x").args[0])

    def test_rechaza_nombres_peligrosos(self):
        base = self.d / "r"
        for malo in ("../x", "/x", "a/../../x", "a\\b", "a:b", "con espacio al final /x", ""):
            self.assertIsNone(sincronizar.ruta_local(base, malo), malo)
        self.assertEqual(sincronizar.ruta_local(base, "bo/tr_lectura/2027-01-05_0636Z/cartera_real.csv"),
                         base / "bo" / "tr_lectura" / "2027-01-05_0636Z" / "cartera_real.csv")


# ── la aplicación: sincronizar, frescura e historial ────────────────────────────────────────────────────────────
class SincronizarEnLaAplicacion(TestCase):
    def setUp(self):
        borrar(rutas.DATOS_LOCALES)
        rutas.DATOS_LOCALES.mkdir(parents=True)
        parche = mock.patch.object(sincronizar, "FALSO", sincronizar.ClienteFalso(blobs()))
        parche.start()
        self.addCleanup(parche.stop)

    def test_elegir_los_datos_reales_sincroniza_solo(self):
        dentro(self.client)
        with reloj(2027, 1, 15, 9, 14):
            self.client.post("/datos/elegir/", {"modo": "real"})
            r = self.client.get("/")
        fila = Sincronizacion.objects.get()
        self.assertEqual(fila.resultado, "bien")
        self.assertEqual(len(fila.manifiesto_sha256), 64)
        self.assertContains(r, "Ventana de la mañana del 15/01, sincronizado ")
        self.assertFalse((rutas.RESPALDO_LOCAL / "mo").exists())        # nada en sombra

    def test_con_sin_sincronizar_no_sincroniza_al_elegir(self):
        dentro(self.client)
        with self.settings(SIN_SINCRONIZAR=True), reloj(2027, 1, 15):
            self.client.post("/datos/elegir/", {"modo": "real"})
            r = self.client.get("/")
        self.assertFalse(Sincronizacion.objects.exists())
        self.assertContains(r, "Sin sincronizar todavía")

    def test_actualizar_datos_y_estado(self):
        dentro(self.client, modo="real")
        with reloj(2027, 1, 15):
            r = self.client.post("/datos/actualizar/", {"siguiente": "/pestana/operacion/"})
            self.assertRedirects(r, "/pestana/operacion/", fetch_redirect_response=False)
            e = self.client.get("/datos/estado/").json()
        self.assertFalse(e["sincronizando"])
        self.assertIn("sincronizado", e["frescura"])
        self.assertEqual(Sincronizacion.objects.count(), 1)

    def test_actualizar_no_redirige_fuera_de_la_aplicacion(self):
        dentro(self.client, modo="real")
        with reloj(2027, 1, 15):
            r = self.client.post("/datos/actualizar/", {"siguiente": "https://ejemplo.com/"})
        self.assertRedirects(r, "/", fetch_redirect_response=False)

    def test_con_los_datos_de_prueba_no_se_sincroniza(self):
        dentro(self.client, modo="prueba")
        with reloj(2027, 1, 15):
            self.client.post("/datos/actualizar/")
            r = self.client.get("/")
        self.assertFalse(Sincronizacion.objects.exists())
        self.assertContains(r, "Datos de prueba ·")
        self.assertNotContains(r, "Actualizar datos")

    def test_un_error_sale_en_la_linea_de_frescura(self):
        dentro(self.client, modo="real")
        with mock.patch.object(sincronizar, "FALSO", sincronizar.ClienteFalso(
                error="No hay una sesión de Azure válida: ejecuta «az login»")), reloj(2027, 1, 15):
            self.client.post("/datos/actualizar/")
            r = self.client.get("/")
        self.assertContains(r, "ha fallado")
        self.assertContains(r, "az login")

    def test_historial_y_ver_una_sincronizacion_anterior(self):
        dentro(self.client, modo="real")
        with reloj(2027, 1, 15):
            self.client.post("/datos/actualizar/")
        primera = Sincronizacion.objects.get()
        cambiados = blobs()
        cambiados["respaldo"]["intercambio/recomendaciones/2027-01-14/NVDA.json"] = b'{"valor": "NVDA", "rating": "Buy"}'
        with mock.patch.object(sincronizar, "FALSO", sincronizar.ClienteFalso(cambiados)), reloj(2027, 1, 16):
            self.client.post("/datos/actualizar/")
            r = self.client.get("/cuenta/historial/")
        self.assertContains(r, "Ver así</button>", count=2)
        with reloj(2027, 1, 16):
            self.client.post("/cuenta/historial/", {"id": primera.pk})
            r = self.client.get("/")
        self.assertContains(r, "Viendo la sincronización del")
        self.assertContains(r, "Volver a los datos actuales")
        antes = rutas.DATOS_LOCALES / "historial" / f"{primera.pk:05d}" / "respaldo"
        self.assertEqual(json.loads((antes / "intercambio/recomendaciones/2027-01-14/NVDA.json")
                                    .read_text(encoding="utf-8"))["rating"], "Hold")
        with reloj(2027, 1, 16):
            self.client.post("/cuenta/historial/", {"accion": "volver"})
            r = self.client.get("/")
        self.assertNotContains(r, "Viendo la sincronización")

    def test_la_cinta_lleva_el_rating_de_anoche(self):
        dentro(self.client, modo="real")
        with reloj(2027, 1, 15):
            self.client.post("/datos/actualizar/")
            r = self.client.get("/")
        self.assertRegex(r.content.decode(), r'<b>NVDA</b>\s*<span style="color: [^"]+">[^<]* Mantener</span>')
        self.assertRegex(r.content.decode(), r'<b>AMD</b>\s*<span class="cinta__sin"')        # sin datos: «—»


class FrescuraDePrueba(TestCase):
    def test_dice_cuando_se_generaron(self):
        dentro(self.client, modo="prueba")
        info = {"generado_utc": "2026-12-29T17:30:00+00:00"}
        with mock.patch("myapp.ui._info_demo", return_value=info):
            r = self.client.get("/")
        self.assertContains(r, "Datos de prueba · generados el 29/12/2026 a las 18:30")

    def test_si_aun_no_hay_datos_de_prueba_dice_como_generarlos(self):
        dentro(self.client, modo="prueba")
        with mock.patch("myapp.ui._info_demo", return_value=None), \
                mock.patch.object(rutas, "DATOS_DEMO", rutas.DATOS_LOCALES / "no_existe"):
            r = self.client.get("/")
        self.assertContains(r, "--generar-demo")


class DosGeneracionesALaVez(SimpleTestCase):
    def test_no_se_pisan(self):
        d = Path(tempfile.mkdtemp(prefix="tfg_dos_")) / "datos_demo"
        self.addCleanup(borrar, d.parent)
        (d / demo.META).mkdir(parents=True)
        (d / demo.META / demo.GENERANDO).write_text("en marcha\n", encoding="utf-8")
        self.assertTrue(demo.generandose(d))
        with self.assertRaises(RuntimeError):
            demo.generar(d, valores=["NVDA"], dias=["2027-01-04"], calcular=False, progreso=lambda _t: None)
        self.assertTrue((d / demo.META / demo.GENERANDO).is_file())           # la otra sigue a lo suyo
        viejo = (d / demo.META / demo.GENERANDO).stat().st_mtime - 3 * 3600
        os.utime(d / demo.META / demo.GENERANDO, (viejo, viejo))
        self.assertFalse(demo.generandose(d))                                 # una marca de una generación cortada

    def test_si_falla_vuelve_el_anterior(self):
        d = Path(tempfile.mkdtemp(prefix="tfg_falla_")) / "datos_demo"
        self.addCleanup(borrar, d.parent)
        demo.generar(d, valores=["NVDA"], dias=["2027-01-04"], calcular=False, progreso=lambda _t: None)
        antes = demo.info(d)["generado_utc"]
        with mock.patch.object(demo, "humano", side_effect=RuntimeError("falla a propósito")), \
                self.assertRaises(RuntimeError):
            demo.generar(d, valores=["NVDA"], dias=["2027-01-04"], calcular=False, progreso=lambda _t: None)
        self.assertEqual(demo.info(d)["generado_utc"], antes)
        self.assertFalse(d.with_name(d.name + ".anterior").exists())
        self.assertFalse(demo.generandose(d))
