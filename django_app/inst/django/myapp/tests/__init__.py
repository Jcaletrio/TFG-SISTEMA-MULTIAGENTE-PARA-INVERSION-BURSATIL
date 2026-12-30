"""Pruebas de la aplicación (sección 8 de docs/PROMPT_DJANGO_APP.md), sin red ni Azure.

Protección para todas: al cargar las pruebas, Trade Republic, Key Vault, la búsqueda del Key Vault y Blob se cambian
por dobles en memoria, y los trabajos de Trade Republic y la sincronización corren dentro de la petición (sin hilo).
La carpeta datos_locales de los datos reales (copia de Blob, Obsidian, versiones, manifiestos e historial) y la del
diario del portátil se cambian por una temporal que se borra al acabar. Ninguna prueba puede llegar a Azure ni a Trade
Republic ni tocar la copia real del portátil aunque se olvide de ponerlos; cada prueba que necesita otro comportamiento
pone el suyo con mock.patch.
"""

import atexit
import importlib
import os
import shutil
import stat
import tempfile
from pathlib import Path

from tfg_engine.datos import rutas, sincronizar
from tfg_engine.trade_republic import conexion, key_vault

from .utiles import KV, PIN, TELEFONO, ClienteTRFalso

LOCALES_DE_PRUEBA = Path(tempfile.mkdtemp(prefix="tfg_pruebas_"))
rutas.DATOS_LOCALES = LOCALES_DE_PRUEBA
rutas.RESPALDO_LOCAL = LOCALES_DE_PRUEBA / "respaldo"
rutas.OBSIDIAN_LOCAL = LOCALES_DE_PRUEBA / "obsidian"
rutas.DIARIO_LOCAL = LOCALES_DE_PRUEBA / "diario"           # el diario del portátil: nunca el de verdad
sincronizar.FALSO = sincronizar.ClienteFalso({})
importlib.import_module("myapp.global").SINC_EN_HILO = False


def _borrar_locales_de_prueba() -> None:
    def quitar_solo_lectura(func, ruta, _):
        os.chmod(ruta, stat.S_IWRITE | stat.S_IREAD)
        func(ruta)

    shutil.rmtree(LOCALES_DE_PRUEBA, onexc=quitar_solo_lectura)


atexit.register(_borrar_locales_de_prueba)

conexion.EN_HILO = False
conexion.FABRICA = ClienteTRFalso
key_vault.BUSCADOR = lambda: KV
key_vault.FALSO = key_vault.KeyVaultFalso({key_vault.SECRETO_TELEFONO: TELEFONO, key_vault.SECRETO_PIN: PIN})
