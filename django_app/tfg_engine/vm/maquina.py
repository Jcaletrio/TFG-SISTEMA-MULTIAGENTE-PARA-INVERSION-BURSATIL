"""
Estado, encendido y apagado de la VM del Sistema 2 desde la terminal del portátil (sección 3 de
docs/PROMPT_DJANGO_APP.md). Se usa con run_django_app.py --estado-vm, --encender-vm y --apagar-vm [--forzar].

Con el `az login` de Javier (azure-identity, AzureCliCredential) y la API REST de Azure Resource Manager: ninguna
clave en archivos y nada que pagar aparte. Apagar es «desasignar» (deallocate), como hace la Logic App la-tfg2-apagar,
para que el procesador deje de costar.

--apagar-vm no apaga en mitad de una ventana de la rutina salvo con --forzar:
  noche     lunes a viernes, de 22:25 a 23:30
  mañana    lunes a viernes, de 07:40 a 08:30 (hasta el 30/12/2026, de martes a sábado)
  día 1     de 09:00 a 13:30 (ventana mensual)

Equivalentes con la CLI de Azure (los mismos permisos):
  az vm get-instance-view -g rg-tfg-sistema2 -n vm-tfg2 --query "instanceView.statuses[1].displayStatus" -o tsv
  az vm start -g rg-tfg-sistema2 -n vm-tfg2
  az vm deallocate -g rg-tfg-sistema2 -n vm-tfg2
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import datetime, time as hora
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("Europe/Madrid")
GRUPO = os.environ.get("TFG_GRUPO", "rg-tfg-sistema2")
NOMBRE_VM = os.environ.get("TFG_VM", "vm-tfg2")
ARM = "https://management.azure.com"
API_VM = "2024-07-01"
API_GRUPOS = "2021-04-01"
API_SUSCRIPCIONES = "2022-12-01"

# (nombre, días de la semana con lunes = 0, desde, hasta)
VENTANAS = (
    ("noche", frozenset({0, 1, 2, 3, 4}), hora(22, 25), hora(23, 30)),
    ("mañana", frozenset({0, 1, 2, 3, 4}), hora(7, 40), hora(8, 30)),
)
MENSUAL = ("día 1", hora(9, 0), hora(13, 30))

TEXTO_ESTADO = {
    "running": "encendida",
    "starting": "encendiéndose",
    "stopping": "apagándose",
    "stopped": "detenida pero asignada (el procesador sigue costando)",
    "deallocating": "desasignándose",
    "deallocated": "apagada (desasignada, no cuesta el procesador)",
}
RECORDATORIO = ("Fuera de horario la rutina no corre aunque la VM esté encendida (todo lo lanza el temporizador "
                "tfg-rutina en sus ventanas), y la Logic App la-tfg2-apagar la apagará a las 08:30 o a las 23:30.")


class ErrorAzure(RuntimeError):
    """Un fallo de Azure explicado en claro, sin detalles que puedan llevar datos."""


@dataclass(frozen=True)
class Ventana:
    nombre: str
    desde: hora
    hasta: hora

    def __str__(self) -> str:
        return f"{self.nombre} ({self.desde:%H:%M}–{self.hasta:%H:%M})"


def ventana_activa(ahora: datetime) -> Ventana | None:
    """La ventana de la rutina en curso en ese instante (hora de Madrid), o None."""
    local = ahora.astimezone(ZONA)
    t = local.time()
    nombre, desde, hasta = MENSUAL
    if local.day == 1 and desde <= t < hasta:
        return Ventana(nombre, desde, hasta)
    for nombre, dias, desde, hasta in VENTANAS:
        if local.weekday() in dias and desde <= t < hasta:
            return Ventana(nombre, desde, hasta)
    return None


class AzureVM:
    """La VM real, con la API REST de Azure Resource Manager y el `az login` de Javier."""

    def __init__(self, suscripcion: str | None = None, grupo: str = GRUPO, vm: str = NOMBRE_VM,
                 credencial=None, http=None):
        self.grupo, self.vm = grupo, vm
        self._suscripcion = suscripcion or os.environ.get("AZURE_SUBSCRIPTION_ID") or None
        self._credencial, self._http = credencial, http

    # ── acceso ──────────────────────────────────────────────────────────────────────────────────────────────────
    def _cabeceras(self) -> dict[str, str]:
        if self._credencial is None:
            from azure.identity import AzureCliCredential
            self._credencial = AzureCliCredential(process_timeout=60)
        try:
            token = self._credencial.get_token(f"{ARM}/.default").token
        except Exception as e:  # CredentialUnavailableError, ClientAuthenticationError…
            raise ErrorAzure("No hay sesión de Azure en este portátil: escribe «az login», entra con tu cuenta y "
                             f"repite la orden ({type(e).__name__}).") from None
        return {"Authorization": f"Bearer {token}"}

    def _pedir(self, metodo: str, ruta: str, api: str):
        import requests

        if self._http is None:
            self._http = requests
        try:
            r = self._http.request(metodo, f"{ARM}{ruta}", params={"api-version": api}, headers=self._cabeceras(),
                                   timeout=60)
        except requests.exceptions.RequestException as e:   # sin red, antivirus, tiempo agotado…
            raise ErrorAzure(f"No se ha podido llegar a Azure ({type(e).__name__}): comprueba la conexión a Internet y "
                             "que el antivirus no intercepta management.azure.com, y repite la orden.") from None
        if r.status_code in (401, 403):
            raise ErrorAzure(f"Tu usuario no tiene permiso para esa operación sobre {self.vm} (HTTP {r.status_code}).")
        if r.status_code == 404:
            raise ErrorAzure(f"No encuentro la VM {self.vm} en el grupo {self.grupo} de tu suscripción.")
        if r.status_code >= 400:
            raise ErrorAzure(f"Azure ha respondido con un error (HTTP {r.status_code}).")
        return r

    def suscripcion(self) -> str:
        """La suscripción que tiene el grupo de recursos del Sistema 2 (o AZURE_SUBSCRIPTION_ID)."""
        if self._suscripcion:
            return self._suscripcion
        subs = self._pedir("GET", "/subscriptions", API_SUSCRIPCIONES).json().get("value", [])
        for s in subs:
            if s.get("state") != "Enabled":
                continue
            ruta = f"/subscriptions/{s['subscriptionId']}/resourcegroups/{self.grupo}"
            try:
                self._pedir("GET", ruta, API_GRUPOS)
            except ErrorAzure:
                continue
            self._suscripcion = s["subscriptionId"]
            return self._suscripcion
        raise ErrorAzure(f"Ninguna de tus suscripciones tiene el grupo {self.grupo}.")

    def _ruta_vm(self, accion: str = "") -> str:
        base = (f"/subscriptions/{self.suscripcion()}/resourceGroups/{self.grupo}"
                f"/providers/Microsoft.Compute/virtualMachines/{self.vm}")
        return f"{base}/{accion}" if accion else base

    # ── operaciones ─────────────────────────────────────────────────────────────────────────────────────────────
    def estado(self) -> str:
        """running, deallocated, stopped, starting, stopping, deallocating o desconocido."""
        vista = self._pedir("GET", self._ruta_vm("instanceView"), API_VM).json()
        for s in vista.get("statuses", []):
            codigo = s.get("code", "")
            if codigo.startswith("PowerState/"):
                return codigo.split("/", 1)[1]
        return "desconocido"

    def encender(self) -> None:
        self._pedir("POST", self._ruta_vm("start"), API_VM)

    def apagar(self) -> None:
        self._pedir("POST", self._ruta_vm("deallocate"), API_VM)


def _esperar(vm, objetivo: str, limite_s: int, pausa_s: float, imprimir) -> str:
    inicio = time.monotonic()
    estado = vm.estado()
    while estado != objetivo and time.monotonic() - inicio < limite_s:
        imprimir(f"  … {TEXTO_ESTADO.get(estado, estado)}")
        time.sleep(pausa_s)
        estado = vm.estado()
    return estado


def cmd_estado(vm, ahora: datetime, imprimir=print) -> int:
    estado = vm.estado()
    imprimir(f"{getattr(vm, 'vm', NOMBRE_VM)}: {TEXTO_ESTADO.get(estado, estado)}")
    v = ventana_activa(ahora)
    if v:
        imprimir(f"Ahora es la ventana de la {v}: si la VM está encendida, la rutina está trabajando.")
    return 0


def cmd_encender(vm, ahora: datetime, imprimir=print, limite_s: int = 600, pausa_s: float = 10.0) -> int:
    estado = vm.estado()
    if estado == "running":
        imprimir("Ya está encendida.")
        return 0
    imprimir(f"Encendiendo {getattr(vm, 'vm', NOMBRE_VM)} (suele tardar uno o dos minutos)…")
    vm.encender()
    estado = _esperar(vm, "running", limite_s, pausa_s, imprimir)
    if estado != "running":
        imprimir(f"Azure aún no la da por encendida ({TEXTO_ESTADO.get(estado, estado)}); mira --estado-vm en un rato.")
        return 1
    imprimir("Encendida. " + RECORDATORIO)
    return 0


def cmd_apagar(vm, ahora: datetime, forzar: bool = False, imprimir=print, limite_s: int = 600,
               pausa_s: float = 10.0) -> int:
    v = ventana_activa(ahora)
    if v and not forzar:
        imprimir(f"No la apago: ahora es la ventana de la {v} y la rutina puede estar trabajando. Apagarla a mitad "
                 "dejaría pasos sin hacer (y, por la noche, recomendaciones sin emitir). Si de verdad quieres "
                 "apagarla, repite la orden con --forzar.")
        return 2
    estado = vm.estado()
    if estado == "deallocated":
        imprimir("Ya está apagada (desasignada): no cuesta el procesador.")
        return 0
    if v:
        imprimir(f"Aviso: apagando en plena ventana de la {v} porque has puesto --forzar.")
    imprimir(f"Apagando {getattr(vm, 'vm', NOMBRE_VM)} (desasignar; suele tardar uno o dos minutos)…")
    vm.apagar()
    estado = _esperar(vm, "deallocated", limite_s, pausa_s, imprimir)
    if estado != "deallocated":
        imprimir(f"Azure aún no la da por apagada ({TEXTO_ESTADO.get(estado, estado)}); mira --estado-vm en un rato.")
        return 1
    imprimir("Apagada y desasignada: ya no cuesta el procesador.")
    return 0
