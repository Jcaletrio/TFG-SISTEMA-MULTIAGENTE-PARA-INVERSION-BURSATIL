"""Reúne las vistas de global.py (acceso) y server.py (pestañas) para que Django las encuentre. «global» es palabra
reservada de Python: se carga con importlib."""

import importlib

from . import server

acceso = importlib.import_module("myapp.global")

iniciar_sesion = acceso.iniciar_sesion
recuperar = acceso.recuperar
alta = acceso.alta
alta_conectar = acceso.alta_conectar
alta_estado = acceso.alta_estado
alta_codigo = acceso.alta_codigo
alta_codigos = acceso.alta_codigos
cerrar_sesion = acceso.cerrar_sesion
cuenta = acceso.cuenta
tr_conectar = acceso.tr_conectar
tr_estado = acceso.tr_estado
tr_reintentar = acceso.tr_reintentar
tr_codigo = acceso.tr_codigo
tr_credenciales = acceso.tr_credenciales
elegir_datos = acceso.elegir_datos
actualizar_datos = acceso.actualizar_datos
estado_datos = acceso.estado_datos
historial = acceso.historial

inicio = server.inicio
pestana = server.pestana
pdf_recomendaciones = server.pdf_recomendaciones
diario_anotar = server.diario_anotar
diario_subir = server.diario_subir
componentes = server.componentes
