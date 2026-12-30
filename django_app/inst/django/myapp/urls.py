from django.urls import path

from . import views

urlpatterns = [
    # acceso (secciones 5.1 a 5.5)
    path("acceso/", views.iniciar_sesion, name="acceso"),
    path("acceso/recuperar/", views.recuperar, name="recuperar"),
    path("acceso/alta/", views.alta, name="alta"),
    path("acceso/alta/conectar/", views.alta_conectar, name="alta_conectar"),
    path("acceso/alta/estado/", views.alta_estado, name="alta_estado"),
    path("acceso/alta/codigo/", views.alta_codigo, name="alta_codigo"),
    path("acceso/alta/codigos/", views.alta_codigos, name="alta_codigos"),
    path("salir/", views.cerrar_sesion, name="salir"),
    path("trade-republic/conectar/", views.tr_conectar, name="tr_conectar"),
    path("trade-republic/estado/", views.tr_estado, name="tr_estado"),
    path("trade-republic/reintentar/", views.tr_reintentar, name="tr_reintentar"),
    path("trade-republic/codigo/", views.tr_codigo, name="tr_codigo"),
    path("trade-republic/credenciales/", views.tr_credenciales, name="tr_credenciales"),
    path("datos/elegir/", views.elegir_datos, name="elegir_datos"),
    path("datos/actualizar/", views.actualizar_datos, name="actualizar_datos"),
    path("datos/estado/", views.estado_datos, name="estado_datos"),
    path("cuenta/historial/", views.historial, name="historial"),
    # programa principal (sección 6)
    path("", views.inicio, name="inicio"),
    path("cuenta/", views.cuenta, name="cuenta"),
    path("pestana/recomendaciones/pdf/<str:fecha>/", views.pdf_recomendaciones, name="pdf_recomendaciones"),
    path("pestana/diario/anotar/", views.diario_anotar, name="diario_anotar"),
    path("pestana/diario/subir/", views.diario_subir, name="diario_subir"),
    path("pestana/<slug:slug>/", views.pestana, name="pestana"),
    path("componentes/", views.componentes, name="componentes"),
]
