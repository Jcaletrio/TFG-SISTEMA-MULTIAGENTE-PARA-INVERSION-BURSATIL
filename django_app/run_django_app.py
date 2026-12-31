"""
Arranque de la aplicación Django del TFG (docs/PROMPT_DJANGO_APP.md), en el portátil de Javier.

Uso, desde la carpeta del repositorio y con el entorno de la aplicación (ver LEEME_DJANGO_APP.md):
  django_app\\.venv\\Scripts\\python django_app\\run_django_app.py              http://127.0.0.1:8000 con waitress
  django_app\\.venv\\Scripts\\python django_app\\run_django_app.py --demo       solo datos de prueba: sin Azure, sin
                                                                            Blob y con Trade Republic simulado
  ... --dev                     DEBUG, panel de administración y galería de componentes (solo para desarrollar)
  ... --puerto 8001             otro puerto (siempre en 127.0.0.1)
  ... --sin-sincronizar         no sincronizar los datos reales al elegirlos (se puede con «Actualizar datos»)
  ... --generar-demo            (re)genera los datos de prueba (django_app/datos_demo/, unos 10 minutos) y termina
  ... --generar-demo --validacion-completa   lo mismo y, además, la validación de verdad de la LoD2 (unos 45 minutos más)
  ... --codigo-alta             código de un solo uso, válido 15 minutos, para crear un usuario (no arranca el servidor)
  ... --cambiar-contrasena U    cambiar la contraseña del usuario U desde la consola (no arranca el servidor)
  ... --estado-vm               estado de vm-tfg2 (no cambia nada)
  ... --encender-vm             encenderla fuera de sus horarios
  ... --apagar-vm [--forzar]    apagarla (desasignarla); no lo hace en mitad de una ventana de la rutina sin --forzar

Las órdenes de la VM usan el `az login` de Javier (azure-identity) y no arrancan el servidor.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parent
INST_DJANGO = APP / "inst" / "django"
REPO = APP.parent
# Las cachés de Python (__pycache__) van a datos_locales/: la aplicación no escribe nada en las carpetas
# selladas del repositorio (tfg/, api_key/…), ni siquiera al importar sus funciones.
sys.pycache_prefix = str(APP / "datos_locales" / "pycache")
for ruta in (INST_DJANGO, APP, REPO):          # myapp y tfg_trader, tfg_engine y el repositorio (solo lectura)
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))


def argumentos(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="run_django_app.py", description="Aplicación Django del TFG (Sistema 2).")
    ap.add_argument("--demo", action="store_true", help="solo datos de prueba, sin Azure y con Trade Republic simulado")
    ap.add_argument("--dev", action="store_true", help="DEBUG, panel de administración y galería de componentes")
    ap.add_argument("--puerto", type=int, default=8000, help="puerto en 127.0.0.1 (8000)")
    ap.add_argument("--sin-sincronizar", action="store_true", help="no sincronizar al elegir los datos reales")
    ap.add_argument("--generar-demo", action="store_true", help="(re)genera los datos de prueba y termina")
    ap.add_argument("--validacion-completa", action="store_true",
                    help="con --generar-demo: pasa también validacion_lod2.py sobre los datos de prueba (unos 45 minutos)")
    ap.add_argument("--codigo-alta", action="store_true", help="imprime un código de alta de un solo uso (15 min)")
    ap.add_argument("--cambiar-contrasena", metavar="USUARIO", help="cambia la contraseña de USUARIO")
    vm = ap.add_mutually_exclusive_group()
    vm.add_argument("--estado-vm", action="store_true", help="estado de la VM (no cambia nada)")
    vm.add_argument("--encender-vm", action="store_true", help="enciende la VM")
    vm.add_argument("--apagar-vm", action="store_true", help="apaga (desasigna) la VM")
    ap.add_argument("--forzar", action="store_true", help="con --apagar-vm: apagar aunque sea una ventana de la rutina")
    ap.add_argument("--suscripcion", help="suscripción de Azure (si no, la que tenga el grupo rg-tfg-sistema2)")
    args = ap.parse_args(argv)
    if args.forzar and not args.apagar_vm:
        ap.error("--forzar solo vale con --apagar-vm")
    return args


def ordenes_vm(args) -> int:
    from tfg_engine.vm import maquina

    ahora = datetime.now(maquina.ZONA)
    try:
        vm = maquina.AzureVM(suscripcion=args.suscripcion)
        if args.estado_vm:
            return maquina.cmd_estado(vm, ahora)
        if args.encender_vm:
            return maquina.cmd_encender(vm, ahora)
        return maquina.cmd_apagar(vm, ahora, forzar=args.forzar)
    except maquina.ErrorAzure as e:
        print(f"No se ha podido: {e}")
        return 1


def preparar_django(args) -> None:
    os.environ["TFG_DJANGO_DEV"] = "1" if args.dev else "0"
    os.environ["TFG_DJANGO_DEMO"] = "1" if args.demo else "0"
    os.environ["TFG_DJANGO_SIN_SINCRONIZAR"] = "1" if args.sin_sincronizar else "0"
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tfg_trader.settings")
    import django

    django.setup()


def comprobar_fin_sombra() -> None:
    """Si alguien ha cambiado settings.FIN_SOMBRA, lo avisa en la consola y lo anota en el registro."""
    from django.conf import settings

    from tfg_engine.datos.sombra import FIN_SOMBRA_PLAN

    if settings.FIN_SOMBRA != FIN_SOMBRA_PLAN:
        aviso = (f"ATENCIÓN: FIN_SOMBRA en settings.py es {settings.FIN_SOMBRA:%d/%m/%Y %H:%M} y el plan dice "
                 f"{FIN_SOMBRA_PLAN:%d/%m/%Y %H:%M}. Ver resultados antes de tiempo invalida H4.")
        print(aviso)
        logging.getLogger("tfg.sombra").warning(aviso)


def generar_demo(validacion_lod2: bool = False) -> int:
    """Genera el estudio de prueba en primer plano, con su progreso en la consola."""
    from tfg_engine.datos import demo

    try:
        info = demo.generar(progreso=print, validacion_lod2=validacion_lod2)
    except RuntimeError as e:
        print(f"No se generan: {e}.")
        return 1
    return 1 if info["fallidos"] else 0


def datos_de_prueba_en_segundo_plano() -> None:
    """Si todavía no hay datos de prueba, los genera en un hilo aparte mientras la aplicación ya funciona (la línea de
    frescura dice «Generando los datos de prueba…» hasta que acaban)."""
    import threading

    from tfg_engine.datos import demo

    if demo.info() is not None or demo.generandose():
        return
    print("Aún no hay datos de prueba: se están generando en segundo plano (unos 10 minutos).")

    def hilo():
        try:
            demo.generar(progreso=lambda _texto: None)
            print("Datos de prueba generados.")
        except Exception as e:                                      # se ve en la consola y se reintenta al arrancar
            print(f"No se han podido generar los datos de prueba ({type(e).__name__}): prueba con --generar-demo.")

    threading.Thread(target=hilo, name="datos-de-prueba", daemon=True).start()


def main(argv=None) -> int:
    args = argumentos(argv)
    if args.estado_vm or args.encender_vm or args.apagar_vm:
        return ordenes_vm(args)
    if args.generar_demo:
        return generar_demo(validacion_lod2=args.validacion_completa)

    preparar_django(args)
    comprobar_fin_sombra()
    from django.core.management import call_command

    call_command("migrate", interactive=False, verbosity=0)

    if args.codigo_alta or args.cambiar_contrasena:
        import importlib

        acceso = importlib.import_module("myapp.global")       # «global» es palabra reservada de Python
        if args.codigo_alta:
            return acceso.consola_codigo_alta()
        return acceso.consola_cambiar_contrasena(args.cambiar_contrasena)

    from waitress import serve

    from tfg_trader.wsgi import application

    datos_de_prueba_en_segundo_plano()
    modo = "solo datos de prueba (--demo)" if args.demo else "datos de prueba o reales, a elegir al entrar"
    print(f"Aplicación del TFG en http://127.0.0.1:{args.puerto}  ·  {modo}{'  ·  --dev' if args.dev else ''}")
    print("Para pararla: Ctrl + C")
    serve(application, host="127.0.0.1", port=args.puerto, threads=8, ident="tfg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
