"""
Modo de datos de la aplicación: datos de prueba o datos reales (sección 5.5 de docs/PROMPT_DJANGO_APP.md).

  prueba  datos sintéticos y neutros de django_app/datos_demo/: todas las pestañas abiertas, con la marca
          «DATOS DE PRUEBA» en cada pantalla, gráfico y archivo descargado. No hay sombra porque no son del estudio.
  real    la copia local de lo que la VM sube a Azure Blob, con la sombra hasta el 01/02/2027 (H4).

El modo vive en la sesión de Django y lo comprueba el servidor en cada vista; nunca se toma de la URL.
"""

from __future__ import annotations

PRUEBA = "prueba"
REAL = "real"
MODOS = (PRUEBA, REAL)
NOMBRE = {PRUEBA: "Datos de prueba", REAL: "Datos reales"}
MARCA_PRUEBA = "DATOS DE PRUEBA"


class ModoNoValido(ValueError):
    pass


def validar(modo: str | None) -> str:
    if modo not in MODOS:
        raise ModoNoValido(f"Modo de datos desconocido: {modo!r} (se espera «{PRUEBA}» o «{REAL}»)")
    return modo


def es_prueba(modo: str | None) -> bool:
    return modo == PRUEBA
