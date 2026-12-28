"""Reúne las vistas de global.py (acceso) y server.py (pestañas) para que Django las encuentre. «global» es palabra
reservada de Python: se carga con importlib."""

import importlib

from . import server

acceso = importlib.import_module("myapp.global")

iniciar_sesion = acceso.iniciar_sesion
recuperar = acceso.recuperar
alta = acceso.alta
cerrar_sesion = acceso.cerrar_sesion
tr_conectar = acceso.tr_conectar
tr_estado = acceso.tr_estado
tr_reintentar = acceso.tr_reintentar
tr_codigo = acceso.tr_codigo
elegir_datos = acceso.elegir_datos

inicio = server.inicio
pestana = server.pestana
componentes = server.componentes
