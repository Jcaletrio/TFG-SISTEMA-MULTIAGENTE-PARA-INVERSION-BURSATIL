"""VM: --apagar-vm se niega dentro de cada ventana y apaga fuera; --forzar apaga siempre; --estado-vm no cambia nada."""

from datetime import datetime

from django.test import SimpleTestCase

from tfg_engine.vm import maquina

from .utiles import ZONA


class AzureFalso:
    vm = "vm-tfg2"

    def __init__(self, estado="running"):
        self._estado, self.llamadas = estado, []

    def estado(self):
        return self._estado

    def encender(self):
        self.llamadas.append("encender")
        self._estado = "running"

    def apagar(self):
        self.llamadas.append("apagar")
        self._estado = "deallocated"


def momento(anio, mes, dia, h, m):
    return datetime(anio, mes, dia, h, m, tzinfo=ZONA)


# 2027-01-04 es lunes; 2027-01-05, martes; 2027-01-08, viernes; 2027-01-09, sábado; 2027-01-10, domingo;
# 2027-02-01, lunes y día 1. La mañana va de lunes a viernes desde el 30/12/2026.
DENTRO = [momento(2027, 1, 5, 22, 25), momento(2027, 1, 5, 23, 29), momento(2027, 1, 5, 7, 40),
          momento(2027, 1, 4, 7, 45), momento(2027, 1, 8, 8, 0), momento(2027, 2, 1, 9, 0), momento(2027, 2, 1, 13, 29)]
FUERA = [momento(2027, 1, 5, 23, 30), momento(2027, 1, 5, 22, 24), momento(2027, 1, 5, 7, 39),
         momento(2027, 1, 9, 8, 0), momento(2027, 1, 9, 22, 40), momento(2027, 1, 10, 12, 0), momento(2027, 2, 1, 13, 30)]


class Ventanas(SimpleTestCase):
    def test_ventanas(self):
        for t in DENTRO:
            self.assertIsNotNone(maquina.ventana_activa(t), t)
        for t in FUERA:
            self.assertIsNone(maquina.ventana_activa(t), t)

    def test_apagar_se_niega_dentro_de_una_ventana(self):
        for t in DENTRO:
            vm = AzureFalso()
            self.assertEqual(maquina.cmd_apagar(vm, t, imprimir=lambda *_: None), 2)
            self.assertEqual(vm.llamadas, [])

    def test_apagar_fuera_de_las_ventanas(self):
        for t in FUERA:
            vm = AzureFalso()
            self.assertEqual(maquina.cmd_apagar(vm, t, imprimir=lambda *_: None, pausa_s=0), 0)
            self.assertEqual(vm.llamadas, ["apagar"])

    def test_forzar_apaga_siempre(self):
        vm = AzureFalso()
        self.assertEqual(maquina.cmd_apagar(vm, DENTRO[0], forzar=True, imprimir=lambda *_: None, pausa_s=0), 0)
        self.assertEqual(vm.llamadas, ["apagar"])

    def test_estado_no_cambia_nada(self):
        vm = AzureFalso()
        textos = []
        self.assertEqual(maquina.cmd_estado(vm, DENTRO[0], imprimir=textos.append), 0)
        self.assertEqual(vm.llamadas, [])
        self.assertIn("encendida", textos[0])

    def test_encender_y_ya_encendida(self):
        vm = AzureFalso("deallocated")
        self.assertEqual(maquina.cmd_encender(vm, FUERA[0], imprimir=lambda *_: None, pausa_s=0), 0)
        self.assertEqual(vm.llamadas, ["encender"])
        self.assertEqual(maquina.cmd_encender(vm, FUERA[0], imprimir=lambda *_: None, pausa_s=0), 0)
        self.assertEqual(vm.llamadas, ["encender"])
