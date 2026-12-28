"""Estructura: nadie en django_app importa pytr; tfg_engine no importa Django; global.py se carga con importlib."""

import ast
import importlib
from pathlib import Path

from django.test import SimpleTestCase

APP = Path(__file__).resolve().parents[4]          # django_app/
EXCLUIR = {".venv", "datos_locales", "node_modules"}


def _modulos(raiz: Path):
    for p in raiz.rglob("*.py"):
        if not EXCLUIR.intersection(p.relative_to(APP).parts):
            yield p


def _importados(p: Path) -> set[str]:
    arbol = ast.parse(p.read_text(encoding="utf-8"))
    nombres = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.Import):
            nombres.update(a.name.split(".")[0] for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            nombres.add(n.module.split(".")[0])
        elif isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "import_module" and n.args:
            if isinstance(n.args[0], ast.Constant):
                nombres.add(str(n.args[0].value).split(".")[0])
    return nombres


class Estructura(SimpleTestCase):
    def test_nadie_importa_pytr(self):
        culpables = [str(p.relative_to(APP)) for p in _modulos(APP) if "pytr" in _importados(p)]
        self.assertEqual(culpables, [])

    def test_el_motor_no_importa_django(self):
        culpables = [str(p.relative_to(APP)) for p in _modulos(APP / "tfg_engine") if "django" in _importados(p)]
        self.assertEqual(culpables, [])

    def test_global_se_carga_con_importlib(self):
        modulo = importlib.import_module("myapp.global")
        self.assertTrue(callable(modulo.iniciar_sesion))

    def test_las_caches_de_python_van_a_datos_locales(self):
        import sys
        self.assertTrue(sys.pycache_prefix and "datos_locales" in sys.pycache_prefix)
