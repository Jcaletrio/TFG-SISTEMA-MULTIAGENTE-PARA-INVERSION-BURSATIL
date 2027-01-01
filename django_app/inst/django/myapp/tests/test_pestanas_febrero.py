"""Pestañas de febrero (fase 6): las siete de resultados y la parte de febrero de Recomendaciones, Cartera real,
Validación y Auditoría. Con los datos de prueba se ven con contenido y sin textos de fase; con los datos reales en
enero salen con candado y no se abre ningún archivo en sombra; desde el 01/02/2027 se ven. Las cifras son las de los
archivos de los scripts, sin recalcular: las excepciones del P&L frente al VaR, las tarjetas de alerta.json, el
informe de la LoD3, el rating y la etiqueta de cada noche y las alertas de las propuestas del Trader.

Sin red ni Azure: el estudio de prueba es uno ligero (demo.generar sin los cálculos) en una carpeta temporal, con
algunos archivos de salida hechos a mano con cifras conocidas."""

import builtins
import io
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import pandas as pd
from django.test import SimpleTestCase, TestCase

from myapp import ui
from tfg_engine.datos import demo, rutas
from tfg_engine.datos.modo import PRUEBA, REAL
from tfg_engine.middle_office import limites as mo_limites

from .test_datos import borrar
from .utiles import dentro, reloj

RESULTADOS = ("rendimiento", "aciertos", "hipotesis", "fuentes", "riesgo", "limites", "modelos")
PARCIALES = ("recomendaciones", "cartera-real", "validacion", "auditoria")
_ESTUDIO: list[Path] = []

# registro.csv de alerta_cartera_real.py: seis sesiones; la cuarta no tenía nada invertido (no cuenta)
REGISTRO = pd.DataFrame({
    "fecha": ["2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08", "2027-01-11"],
    "fecha_resultado": ["2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08", "2027-01-11", "2027-01-12"],
    "valor_total": [1000.0] * 6, "invertido": [0.9, 0.9, 0.9, 0.0, 0.9, 0.9],
    "var99": [0.03] * 6, "var99_ewma": [0.05] * 6,
    "retorno": [0.01, -0.04, 0.002, -0.10, -0.031, 0.0],              # excepciones al 99 % histórico: 2.ª y 5.ª
    "retorno_hipotetico": [0.01, -0.02, 0.002, -0.10, -0.035, 0.0],   # hipotético: solo la 5.ª
})
ALERTA = {"fecha": "2027-01-12", "carteras": {},
          "real": {"valor_total": 1000.0, "invertido": 0.9, "n_valores": 3,
                   "cola": {"VaR 99 histórico": 0.05, "ES 97,5 histórico": 0.04},
                   "frtb": {"ES ajustado por liquidez": 0.12},
                   "alertas": ["ES 97,5 % (4.00%) por encima del límite (3.0%)"]}}
INFORME_LOD3 = """# Informe de auditoría interna (tercera línea)

Fecha: 2027-02-01 09:00 · Periodo: 2027-01-01 a 2027-01-31 · Auditor: ________

## 1. Dictamen

**Con salvedades.** 1 hallazgos de gravedad alta, 2 de gravedad media.

## 2. Alcance

- Cadena de huellas: 3 eslabones.

## 3. Integridad de registros, cadena y sellos

| ID | Ámbito | Gravedad | Hallazgo | Evidencia |
|---|---|---|---|---|
| L3-01 | Registros | Alta | intercambio/recomendaciones/x.json (inmutable) ha cambiado | a… → b… |
| L3-02 | Sello | Media | no se ha comprobado el sello de la LoD2 (faltan --sello y --repo) |  |

## 4. Accesos

| ID | Ámbito | Gravedad | Hallazgo | Evidencia |
|---|---|---|---|---|
| L3-01 | Accesos | Informativa | 4 accesos SSH aceptados en el periodo |  |

## 5. Cambios frente al registro de desviaciones

Sin hallazgos.

## 6. Supervisión humana y controles

| ID | Ámbito | Gravedad | Hallazgo | Evidencia |
|---|---|---|---|---|
| L3-01 | Supervisión | Media | los límites no se recalcularon 1 noches laborables | 2027-01-04 |

## Firma

Auditor: ________________________    Fecha: ____________
"""
# El PM con NVDA tres noches; el 18/01/2027 (Martin Luther King) no hay sesión en Nueva York
PM = "Agentes (Portfolio Manager)"
SENALES = pd.DataFrame({
    "valor": ["NVDA"] * 3 + ["AMD"], "fecha": ["2027-01-15", "2027-01-18", "2027-01-19", "2027-01-15"],
    "fuente": [PM, PM, PM, PM], "clase": ["B", "SS", "H", "SB"], "etiqueta": ["B", "H", None, "SB"],
    "conocida_en": ["2027-02-05", "2027-02-08", "", "2027-02-05"], "recompensa": [1.0, -1.0, None, 1.0],
    "acierto": [1.0, 0.0, None, 1.0]})
PRECIOS_NVDA = pd.DataFrame({"Date": ["2027-01-14", "2027-01-15", "2027-01-19", "2027-01-20"],
                             "Close": [100.0, 101.0, 99.0, 98.0]})
COPIA_PRECIOS = "2027-02-26"          # la copia de precios si el estudio ligero no tuviera ninguna posterior


def estudio() -> Path:
    """El estudio de prueba ligero de este módulo con las salidas de febrero hechas a mano (sin calcular no las hay)."""
    if not _ESTUDIO:
        raiz = Path(tempfile.mkdtemp(prefix="tfg_febrero_")) / "datos_demo"
        demo.generar(raiz, calcular=False, progreso=lambda _t: None)
        mo = raiz / "mo" / "alerta_cartera_real"
        mo.mkdir(parents=True, exist_ok=True)
        REGISTRO.to_csv(mo / "registro.csv", index=False)
        (mo / "alerta.json").write_text(json.dumps(ALERTA, ensure_ascii=False), encoding="utf-8")
        (mo / "backtesting.md").write_text("# Backtesting de la cartera real\n", encoding="utf-8")
        (mo / "alerta.txt").write_text("Riesgo a 2027-01-12\n", encoding="utf-8")
        lod3 = raiz / "lod3" / "auditoria_lod3"
        lod3.mkdir(parents=True, exist_ok=True)
        (lod3 / "informe_lod3.md").write_text(INFORME_LOD3, encoding="utf-8")
        vivo = raiz / "lod2" / "referencias_finsaber" / "vivo"
        vivo.mkdir(parents=True, exist_ok=True)
        SENALES.to_csv(vivo / "senales_puntuadas.csv", index=False)
        precios = raiz / "bo" / "libro_carteras" / "precios"
        copia = precios / max([COPIA_PRECIOS] + [p.name for p in precios.glob("20*")])   # la última copia
        copia.mkdir(parents=True, exist_ok=True)
        PRECIOS_NVDA.to_csv(copia / "NVDA.csv", index=False)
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
    """La copia real es el estudio de prueba copiado en datos_locales/respaldo (temporal de las pruebas)."""

    def setUp(self):
        super().setUp()
        borrar(rutas.RESPALDO_LOCAL)
        shutil.copytree(self.raiz, rutas.RESPALDO_LOCAL, ignore=shutil.ignore_patterns("_demo"))
        self.addCleanup(borrar, rutas.RESPALDO_LOCAL)


# ── con los datos de prueba ─────────────────────────────────────────────────────────────────────────────────────
class ConDatosDePrueba(_ConEstudio, TestCase):
    def setUp(self):
        super().setUp()
        dentro(self.client, PRUEBA)

    def test_las_pestanas_de_febrero_se_ven_sin_textos_de_fase(self):
        for slug in RESULTADOS + PARCIALES:
            r = self.client.get(f"/pestana/{slug}/")
            self.assertEqual(r.status_code, 200, slug)
            texto = r.content.decode()
            self.assertIn("DATOS DE PRUEBA", texto, slug)
            self.assertNotIn("fase 6", texto.lower(), slug)
            self.assertNotIn("bloqueado__icono", texto, slug)
            if slug in PARCIALES:
                self.assertFalse(r.context["parte_bloqueada"], slug)
                self.assertIn("febrero", r.context, slug)

    def test_las_clases_en_espanol(self):
        """Las matrices, las barras por clase y las tablas de los informes enseñan VF, V, M, C y CF, no SS … SB; los
        archivos de la VM siguen con sus abreviaturas."""
        for slug in ("aciertos", "fuentes", "modelos", "limites"):
            texto = self.client.get(f"/pestana/{slug}/").content.decode()
            for ingles in ('"SS"', '"SB"', ">SS<", ">SB<", ">pred_SB<", "· SB\"", "· SS\""):
                self.assertNotIn(ingles, texto, f"{slug}: {ingles}")
        self.assertIn('"CF"', self.client.get("/pestana/aciertos/").content.decode())

    def test_cartera_real_cuenta_las_excepciones_como_el_registro(self):
        f = self.client.get("/pestana/cartera-real/").context["febrero"]
        self.assertEqual((f["datos"]["n"], f["datos"]["n_excepciones"]), (5, 2))      # sin la sesión sin invertir
        self.assertTrue(f["titulo"].startswith("2 excepciones en 5 sesiones"))
        self.assertIn("se esperaban 0,1 al 99 %", f["titulo"])
        self.assertIsNotNone(f["grafico"])
        f = self.client.get("/pestana/cartera-real/?pyg=retorno_hipotetico").context["febrero"]
        self.assertEqual(f["datos"]["n_excepciones"], 1)
        f = self.client.get("/pestana/cartera-real/?metodo=EWMA").context["febrero"]
        self.assertEqual((f["datos"]["columna"], f["datos"]["n_excepciones"]), ("var99_ewma", 0))
        f = self.client.get("/pestana/cartera-real/?metodo=raro&nivel=12").context["febrero"]
        self.assertEqual((f["metodo"], f["nivel"]), ("histórico", "99"))

    def test_cartera_real_tarjetas_y_alertas_de_alerta_json(self):
        r = self.client.get("/pestana/cartera-real/")
        tarjetas = {t["etiqueta"]: t for t in r.context["febrero"]["tarjetas"]}
        self.assertEqual(tarjetas["VaR 99 % a un día"]["valor"], ui.porcentaje(0.05, 2))
        self.assertTrue(tarjetas["VaR 99 % a un día"]["pie"].startswith("50 €"))
        self.assertEqual(tarjetas["ES 97,5 % a 10 días"]["valor"], ui.porcentaje(0.12, 2))
        alerta = r.context["febrero"]["alertas"][0]
        self.assertEqual(" ".join(alerta.replace("\u202f", " ").split()), "ES 97,5 % (4,00 %) por encima del límite (3,0 %)")
        self.assertContains(r, "Backtesting de la cartera real")

    def test_auditoria_lee_el_informe_de_la_lod3(self):
        r = self.client.get("/pestana/auditoria/")
        f = r.context["febrero"]
        self.assertEqual(f["resumen"]["dictamen"], "Con salvedades")
        self.assertEqual(f["tono"], "grave")
        self.assertEqual([t["valor"] for t in f["tarjetas"]], ["1", "2", "1"])
        apartados = {a["apartado"]: a for a in f["por_apartado"]}
        self.assertEqual(len(apartados), 4)                                    # también el que no tiene hallazgos
        self.assertEqual(apartados["Cambios frente al registro de desviaciones"]["media"], 0)
        self.assertEqual(f["periodo"], "01/01/2027 a 31/01/2027")
        self.assertEqual(len(f["hallazgos"]), 4)
        alta = self.client.get("/pestana/auditoria/?gravedad=Alta").context["febrero"]["hallazgos"]
        self.assertEqual([(h["ambito"], h["tono"]) for h in alta], [("Registros", "critico")])
        self.assertEqual(len(self.client.get("/pestana/auditoria/?gravedad=raro").context["febrero"]["hallazgos"]), 4)

    def test_recomendaciones_precio_rating_y_etiqueta(self):
        f = self.client.get("/pestana/recomendaciones/?valor=NVDA").context["febrero"]
        self.assertEqual(f["titulo"], "El PM acierta 1 de 2 días con etiqueta")
        # por el día para el que valen (las noches del 19, 18 y 15/01 → los días 20, 19 y 18/01)
        self.assertEqual([(d["fecha"], d["rating"], d["etiqueta"]) for d in f["filas"]],
                         [("20/01/2027", "Hold", ""), ("19/01/2027", "Sell", "Hold"), ("18/01/2027", "Overweight",
                                                                                         "Overweight")])
        self.assertEqual(f["filas"][0]["conocida"], "")                       # sin etiqueta, sin fecha
        linea, *puntos = f["grafico"]["data"]
        cierres = dict(zip(linea["x"], linea["y"]))
        self.assertEqual(cierres["2027-01-18"], 101.0)                         # el festivo lleva el último cierre
        venta = next(p for p in puntos if p["name"] == "Vender")                # la leyenda, en español
        self.assertEqual((venta["x"], venta["y"]), (["2027-01-18"], [101.0]))   # y el punto cae sobre la línea


class AlertasDeLasPropuestas(SimpleTestCase):
    def test_las_mismas_condiciones_que_el_informe_de_limites(self):
        df = pd.DataFrame({
            "fecha": ["2027-01-04"] * 5, "valor": ["A", "B", "C", "D", "E"], "pm": ["SB", "B", "S", "H", "SS"],
            "stop": [None, 90.0, 110.0, None, 95.0], "stop_lado_correcto": [None, True, True, None, False],
            "stop_en_atr": [None, 2.0, 5.0, None, 2.0], "riesgo": [0.01, 0.03, 0.01, 0.0, 0.01],
            "tamano": [0.1, 0.1, 0.1, None, None]})
        alertas = mo_limites.alertas_operacion(df).set_index("valor")["alerta"].to_dict()
        self.assertEqual(alertas, {"A": "sin stop", "B": "riesgo por encima del 2%", "C": "stop a más de 4 ATR",
                                   "E": "stop al otro lado del precio; sin tamaño legible"})    # Hold no cuenta


# ── con los datos reales ────────────────────────────────────────────────────────────────────────────────────────
class ConDatosRealesEnEnero(_ConCopiaReal, TestCase):
    def setUp(self):
        super().setUp()
        dentro(self.client, REAL)
        self.reloj = reloj(2027, 1, 15)
        self.reloj.start()
        self.addCleanup(self.reloj.stop)

    def test_las_partes_de_febrero_con_candado_y_sin_abrir_la_sombra(self):
        abiertos = []
        abrir_original = builtins.open

        def espia(archivo, *args, **kwargs):
            if isinstance(archivo, (str, Path)):
                abiertos.append(Path(archivo).resolve())
            return abrir_original(archivo, *args, **kwargs)

        with mock.patch.object(builtins, "open", espia), mock.patch.object(io, "open", espia):
            for slug in PARCIALES:
                r = self.client.get(f"/pestana/{slug}/?valor=NVDA")
                self.assertEqual(r.status_code, 200, slug)
                self.assertTrue(r.context["parte_bloqueada"], slug)
                self.assertNotIn("febrero", r.context, slug)
                self.assertContains(r, "Se verá el 01/02/2027", msg_prefix=slug)
            for slug in RESULTADOS:
                self.assertContains(self.client.get(f"/pestana/{slug}/"), "bloqueado__icono", msg_prefix=slug)
        base = rutas.RESPALDO_LOCAL.resolve()
        sombra = [base / "mo" / "alerta_cartera_real", base / "lod3" / "auditoria_lod3" / "informe_lod3.md",
                  base / "lod2" / "referencias_finsaber"]
        leidos = [p for p in abiertos if any(p == s or p.is_relative_to(s) for s in sombra)]
        self.assertEqual(leidos, [])

    def test_desde_febrero_se_ven(self):
        self.reloj.stop()
        with reloj(2027, 2, 1, 10):
            cartera = self.client.get("/pestana/cartera-real/")
            auditoria = self.client.get("/pestana/auditoria/")
            recomendaciones = self.client.get("/pestana/recomendaciones/?valor=NVDA")
        self.reloj.start()
        self.assertFalse(cartera.context["parte_bloqueada"])
        self.assertEqual(cartera.context["febrero"]["datos"]["n_excepciones"], 2)
        self.assertEqual(auditoria.context["febrero"]["resumen"]["dictamen"], "Con salvedades")
        self.assertEqual(recomendaciones.context["febrero"]["titulo"], "El PM acierta 1 de 2 días con etiqueta")
        self.assertNotContains(cartera, "DATOS DE PRUEBA</span>")
