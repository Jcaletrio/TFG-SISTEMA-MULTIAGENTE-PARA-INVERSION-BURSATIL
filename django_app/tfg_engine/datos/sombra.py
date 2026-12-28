"""
Qué se ve y desde cuándo con los datos reales (regla 4 de docs/PROMPT_DJANGO_APP.md y H4 del plan pre-registrado).

Mientras dura el estudio, ver el rendimiento, los aciertos, el riesgo, los límites, los modelos de referencia, los
contrastes, los informes completos de los analistas o los resultados de validación cambiaría las decisiones de Javier
y H4 dejaría de valer. Por eso, con los datos reales y antes de FIN_SOMBRA:
  - la sincronización solo descarga los prefijos marcados SIEMPRE en rutas.py (lista de permitidos);
  - cada vista bloqueada devuelve el panel con candado (decorador visible_desde de la aplicación).
El modo de prueba no tiene sombra: sus datos son sintéticos y nunca lee la copia real.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from . import rutas
from .modo import PRUEBA, validar

ZONA = ZoneInfo("Europe/Madrid")
# La fecha del plan. settings.FIN_SOMBRA debe valer lo mismo: si no, el arranque lo avisa y lo anota.
FIN_SOMBRA_PLAN = datetime(2027, 2, 1, 0, 0, tzinfo=ZONA)
DEFINITIVO = datetime(2027, 2, 24, 0, 0, tzinfo=ZONA)       # dictamen final y etiquetas completas


def en_sombra(ahora: datetime, fin_sombra: datetime = FIN_SOMBRA_PLAN) -> bool:
    return ahora < fin_sombra


def visible(visibilidad: str, modo: str, ahora: datetime, fin_sombra: datetime = FIN_SOMBRA_PLAN) -> bool:
    """¿Se puede enseñar algo con esta visibilidad (rutas.SIEMPRE o rutas.SOMBRA) en este modo y momento?"""
    validar(modo)
    if modo == PRUEBA or visibilidad == rutas.SIEMPRE:
        return True
    return not en_sombra(ahora, fin_sombra)


def prefijos_permitidos(ahora: datetime, fin_sombra: datetime = FIN_SOMBRA_PLAN) -> list[str]:
    """Prefijos del contenedor «respaldo» que la sincronización puede pedir en ese momento."""
    permitidos = rutas.prefijos(rutas.SIEMPRE)
    if not en_sombra(ahora, fin_sombra):
        permitidos += rutas.prefijos(rutas.SOMBRA)
    return sorted(set(permitidos), key=len)


def permitido(ruta_blob: str, ahora: datetime, fin_sombra: datetime = FIN_SOMBRA_PLAN) -> bool:
    """¿Se puede descargar este blob (ruta relativa a /srv/tfg) en ese momento?"""
    ruta = ruta_blob.lstrip("/")
    return any(ruta == p or (p.endswith("/") and ruta.startswith(p)) for p in prefijos_permitidos(ahora, fin_sombra))
