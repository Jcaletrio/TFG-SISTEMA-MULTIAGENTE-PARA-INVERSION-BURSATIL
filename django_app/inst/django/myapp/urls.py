from django.urls import path

from . import views

urlpatterns = [
    # acceso (secciones 5.1 a 5.5)
    path("acceso/", views.iniciar_sesion, name="acceso"),
    path("acceso/recuperar/", views.recuperar, name="recuperar"),
    path("acceso/alta/", views.alta, name="alta"),
    path("salir/", views.cerrar_sesion, name="salir"),
    path("trade-republic/conectar/", views.tr_conectar, name="tr_conectar"),
    path("trade-republic/estado/", views.tr_estado, name="tr_estado"),
    path("trade-republic/reintentar/", views.tr_reintentar, name="tr_reintentar"),
    path("trade-republic/codigo/", views.tr_codigo, name="tr_codigo"),
    path("datos/elegir/", views.elegir_datos, name="elegir_datos"),
    # programa principal (sección 6)
    path("", views.inicio, name="inicio"),
    path("pestana/<slug:slug>/", views.pestana, name="pestana"),
    path("componentes/", views.componentes, name="componentes"),
]
