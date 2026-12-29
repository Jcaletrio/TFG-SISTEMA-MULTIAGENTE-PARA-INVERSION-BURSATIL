"""Pruebas de la aplicación (sección 8 de docs/PROMPT_DJANGO_APP.md), sin red ni Azure.

Protección para todas: al cargar las pruebas, Trade Republic, Key Vault y la búsqueda del Key Vault se cambian por
dobles en memoria, y los trabajos de Trade Republic corren dentro de la petición (sin hilo). Ninguna prueba puede
llegar a Azure ni a Trade Republic aunque se olvide de ponerlos; cada prueba que necesita otro comportamiento pone el
suyo con mock.patch.
"""

from tfg_engine.trade_republic import conexion, key_vault

from .utiles import KV, PIN, TELEFONO, ClienteTRFalso

conexion.EN_HILO = False
conexion.FABRICA = ClienteTRFalso
key_vault.BUSCADOR = lambda: KV
key_vault.FALSO = key_vault.KeyVaultFalso({key_vault.SECRETO_TELEFONO: TELEFONO, key_vault.SECRETO_PIN: PIN})
