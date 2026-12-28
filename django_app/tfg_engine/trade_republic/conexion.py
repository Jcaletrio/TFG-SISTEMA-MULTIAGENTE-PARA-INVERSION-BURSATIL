"""
Inicio de sesión en Trade Republic de la pantalla 5.4 (docs/PROMPT_DJANGO_APP.md), en solo lectura.

Un trabajo por sesión de Django, con estos estados: enviando → esperando (con la cuenta atrás) → comprobando → bien;
o codigo (código de la app de autenticación) y error (con el motivo en claro, sin detalles técnicos).

Fase 1: solo existe el Trade Republic simulado (TrabajoSimulado), el mismo que usan --demo y las pruebas: recorre los
estados con el reloj y nunca toca la red, Key Vault ni pytr. La conexión real, con las funciones de
trade_republic/tr_lectura.py (importar_pytr, clase_solo_login, proteger_http, neutralizar_llamadas_sueltas,
leer_secreto, guardar_secreto, caducidad) en un hilo y con la regla de la ventana de la mañana, es la fase 3.
Este módulo nunca importa pytr.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta

ESTADOS = ("enviando", "esperando", "comprobando", "bien", "codigo", "error")
TEXTO = {
    "enviando": "Enviando la notificación…",
    "esperando": "Esperando tu confirmación en el móvil",
    "comprobando": "Comprobando la sesión (solo lectura)…",
    "bien": "Sesión iniciada",
    "codigo": "Escribe el código de tu app de autenticación",
    "error": "No se ha podido iniciar la sesión",
}
DURACION_SESION = timedelta(hours=24)          # medida el 27–28/12/2026 (plan, §10)
CUENTA_ATRAS_S = 120


@dataclass
class TrabajoSimulado:
    """Trade Republic falso: recorre los estados con el reloj. Para --demo, las pruebas y la fase 1."""

    inicio: datetime
    fases: tuple[tuple[str, float], ...] = (("enviando", 1.0), ("esperando", 4.0), ("comprobando", 1.5))
    resultado: str = "bien"                     # «bien», «error» o «codigo» (para probar cada camino)
    motivo_error: str = "Has rechazado el inicio de sesión en el móvil."
    codigo_recibido: bool = False
    simulado: bool = field(default=True, init=False)

    def estado(self, ahora: datetime) -> dict:
        t = (ahora - self.inicio).total_seconds()
        acumulado = 0.0
        for nombre, duracion in self.fases:
            if nombre == "esperando" and self.resultado == "codigo" and not self.codigo_recibido and t >= acumulado:
                return self._respuesta("codigo", ahora)
            if t < acumulado + duracion:
                segundos = max(0, int(CUENTA_ATRAS_S - (t - acumulado))) if nombre == "esperando" else None
                return self._respuesta(nombre, ahora, segundos=segundos)
            acumulado += duracion
        if self.resultado == "error":
            return self._respuesta("error", ahora, mensaje=self.motivo_error)
        return self._respuesta("bien", ahora, hasta=(self.inicio + DURACION_SESION).isoformat())

    def recibir_codigo(self, codigo: str) -> bool:
        if not (len(codigo) == 6 and codigo.isdigit()):
            return False
        self.codigo_recibido = True
        return True

    @staticmethod
    def _respuesta(estado: str, ahora: datetime, segundos: int | None = None, mensaje: str | None = None,
                   hasta: str | None = None) -> dict:
        return {"estado": estado, "segundos": segundos, "mensaje": mensaje or TEXTO[estado], "hasta": hasta,
                "simulado": True}


class Registro:
    """Los trabajos en curso, uno por sesión de Django (el servidor es un solo proceso con varios hilos)."""

    def __init__(self):
        self._trabajos: dict[str, TrabajoSimulado] = {}
        self._cerrojo = threading.Lock()

    def iniciar(self, clave: str, ahora: datetime, **opciones) -> TrabajoSimulado:
        with self._cerrojo:
            trabajo = TrabajoSimulado(inicio=ahora, **opciones)
            self._trabajos[clave] = trabajo
            return trabajo

    def obtener(self, clave: str) -> TrabajoSimulado | None:
        with self._cerrojo:
            return self._trabajos.get(clave)

    def olvidar(self, clave: str) -> None:
        with self._cerrojo:
            self._trabajos.pop(clave, None)


REGISTRO = Registro()
