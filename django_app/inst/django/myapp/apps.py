from django.apps import AppConfig


class MyappConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "myapp"
    verbose_name = "Sistema multiagente en apoyo a la inversión bursátil"

    def ready(self):
        # Los lectores de tfg_engine usan el reloj y el fin de la sombra de la aplicación (las pruebas los fijan)
        from django.conf import settings

        from tfg_engine.datos import lector

        from . import ui

        lector.reloj = lambda: ui.ahora()
        lector.fin_sombra = lambda: settings.FIN_SOMBRA
