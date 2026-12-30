"""
Inicio de sesión en Trade Republic de la pantalla 5.4 (docs/PROMPT_DJANGO_APP.md), en solo lectura.

Un trabajo por sesión de Django, con estos estados: enviando → esperando (con la cuenta atrás) → comprobando → bien;
o codigo (código de la app de autenticación) y error (con el motivo en claro, sin detalles técnicos).

Tres clases de trabajo:
  · entrada  al iniciar sesión: lee el teléfono y el PIN de Key Vault, te manda la notificación y, cuando la confirmas en
             el móvil, guarda la sesión nueva en Key Vault («tr-sesion») para la VM. Sustituye a renovar_sesion.ps1.
  · alta     al crear el usuario: lo mismo con el teléfono y el PIN que acabas de escribir; solo si Trade Republic los
             acepta se guardan en Key Vault («tr-telefono», «tr-pin»). Un error al escribirlos no estropea los guardados.
  · cambio   «Cambiar el teléfono y el PIN»: igual que el alta, para un usuario que ya existe.

Lectura de la noche: de 23:00 a 23:30, de lunes a viernes, la VM lee la cartera con la sesión guardada (a las 23:05, tras
el cierre de Trade Republic; desde el 30/12/2026, antes por la mañana) y un inicio de sesión nuevo podría cortarla. En
esa franja la entrada no pide otra: si la guardada vale, entra con ella («no renovada»); si no, pide esperar a las 23:30.
El alta y el cambio, que necesitan una sesión nueva, esperan también. Antes de las 23:00 sí se puede: la VM vuelve a
mirar la sesión en Key Vault a las 23:00 y la lee a las 23:05.

La conexión real (TrabajoReal) usa las funciones de trade_republic/tr_lectura.py, exactamente como su orden «renovar»:
importar_pytr, acallar_pytr, neutralizar_llamadas_sueltas, clase_solo_login (solo el inicio de sesión: ni WebSocket ni
órdenes), proteger_http (solo api.traderepublic.com y solo las rutas de entrar y leer) y caducidad. Corre en un hilo
aparte; la página pregunta el estado cada 2 segundos. Las cookies van a una carpeta temporal que se borra pase lo que
pase. El teléfono y el PIN solo están en memoria, y ningún mensaje lleva el texto de una excepción.
Este módulo nunca importa pytr: solo tr_lectura lo hace.

TrabajoSimulado recorre los estados con el reloj y nunca toca la red, Key Vault ni pytr: es el de --demo y las pruebas.
"""

from __future__ import annotations

import tempfile
import threading
import time
from datetime import datetime, time as hora, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import key_vault as kv

ZONA = ZoneInfo("Europe/Madrid")
ESTADOS = ("enviando", "esperando", "comprobando", "bien", "codigo", "error")
TEXTO = {
    "enviando": "Enviando la notificación…",
    "esperando": "Esperando tu confirmación en el móvil",
    "comprobando": "Comprobando la sesión (solo lectura)…",
    "bien": "Sesión iniciada",
    "codigo": "Escribe el código de tu app de autenticación",
    "error": "No se ha podido iniciar la sesión",
}
ENTRADA, ALTA, CAMBIO = "entrada", "alta", "cambio"
DURACION_SESION = timedelta(hours=24)          # medida el 27–28/12/2026 (plan, §10)
CUENTA_ATRAS_S = 120
TIPO_COOKIES = "text/x-netscape-cookies"       # el que pone tr_lectura al guardar la sesión
VENTANA_LECTURA = (hora(23, 0), hora(23, 30))  # lunes a viernes (la VM lee la cartera a las 23:05)
MARGEN_SESION = timedelta(minutes=10)

# Motivos de error: siempre en claro y sin detalles técnicos
CREDENCIALES = "Trade Republic no ha aceptado ese teléfono y ese PIN."
CREDENCIALES_GUARDADOS = ("Trade Republic no ha aceptado el teléfono o el PIN guardados. Si los has cambiado, pulsa "
                          "«Cambiar el teléfono y el PIN».")
RECHAZO = "Has rechazado el inicio de sesión en el móvil, o Trade Republic lo ha cancelado."
CADUCADO = "La notificación ha caducado sin confirmarla. Vuelve a intentarlo."
TIEMPO = "Se ha acabado el tiempo sin confirmarlo en el móvil."
DEMASIADOS = "Trade Republic pide esperar: demasiados intentos seguidos. Prueba dentro de unos minutos."
CODIGO_MAL = "El código de la app de autenticación no es correcto."
BLOQUEO = "Bloqueo de seguridad: algo ha intentado salir de la solo lectura. No se ha guardado nada."
RED = ("No se ha podido llegar a Trade Republic: comprueba la conexión a Internet y que el antivirus no intercepta "
       "las conexiones.")
TR_ERROR = "Trade Republic ha respondido con un error. Vuelve a intentarlo dentro de un rato."
SIN_PYTR = "Falta pytr en el entorno de la aplicación: instálalo como explica el LEEME (apartado 2)."
VENTANA_SIN_SESION = ("De 23:00 a 23:30 la VM está leyendo tu cartera con la sesión guardada, y esa sesión ya no vale. "
                      "Vuelve a entrar a partir de las 23:30.")
VENTANA_NUEVA = ("De 23:00 a 23:30 la VM está leyendo tu cartera con Trade Republic y no se puede iniciar otra sesión: "
                 "vuelve a partir de las 23:30.")
_RED = {"ConnectionError", "Timeout", "ConnectTimeout", "ReadTimeout", "SSLError", "ProxyError"}

EN_HILO = True        # las pruebas lo ponen a False para que el trabajo corra dentro de la petición
FABRICA = None        # las pruebas ponen un cliente falso; None = cliente_tr (pytr a través de tr_lectura)


def en_ventana_lectura(ahora: datetime) -> bool:
    local = ahora.astimezone(ZONA)
    return local.isoweekday() in (1, 2, 3, 4, 5) and VENTANA_LECTURA[0] <= local.time() < VENTANA_LECTURA[1]


def hora_corta(instante: datetime) -> str:
    return instante.astimezone(ZONA).strftime("%d/%m %H:%M")


def cliente_tr(telefono: str, pin: str, cookies: Path):
    """El cliente de pytr solo para entrar, como en «tr_lectura.py renovar»."""
    from trade_republic import tr_lectura as trl

    api_mod, *_resto = trl.importar_pytr()
    trl.acallar_pytr()
    trl.neutralizar_llamadas_sueltas(api_mod)
    Clase = trl.clase_solo_login(api_mod.TradeRepublicApi)
    tr = Clase(phone_no=telefono, pin=pin, locale="de", save_cookies=True, cookies_file=str(cookies),
               use_v2_login=True, waf_token=None)
    trl.proteger_http(tr._websession, prefijos_login=trl.RUTAS_HTTP_LOGIN)
    return tr


def _caducidad(cookies: Path) -> datetime | None:
    """Hasta cuándo vale la sesión (tr_lectura.caducidad: solo nombres y fechas de las cookies, nunca sus valores)."""
    from trade_republic.tr_lectura import caducidad

    try:
        hasta = caducidad(cookies)["utilizable_hasta"]
    except SystemExit:                                   # SalidaControlada: el archivo no tiene formato de cookies
        return None
    return datetime.fromtimestamp(hasta, ZONA) if hasta else None


class Trabajo:
    """Estado de un inicio de sesión, seguro entre hilos. La página lo consulta con estado()."""

    simulado = False

    def __init__(self, tipo: str, inicio: datetime):
        self.tipo, self.inicio = tipo, inicio
        self._cerrojo = threading.Lock()
        self._estado, self._mensaje, self._limite, self._hasta = "enviando", TEXTO["enviando"], None, None
        self.motivo: str | None = None
        self.renovada = True
        self.cancelado = threading.Event()
        self._codigo_listo = threading.Event()
        self._codigo: str | None = None
        self.visto = False            # la vista ya ha dado por buena la sesión (o ha creado el usuario)
        self.mascara = ""             # teléfono enmascarado (alta y cambio)
        self.key_vault = ""           # URL del Key Vault que usa
        self.pendiente: dict = {}     # alta: nombre, usuario, hash de la contraseña y código de alta (nunca claros)

    # ── estado ──
    def _poner(self, estado: str, mensaje: str | None = None, limite: float | None = None,
               hasta: datetime | None = None, motivo: str | None = None) -> None:
        with self._cerrojo:
            self._estado, self._mensaje = estado, mensaje or TEXTO[estado]
            self._limite, self.motivo = limite, motivo
            if hasta is not None:
                self._hasta = hasta

    def _bien(self, hasta: datetime | None, renovada: bool) -> None:
        self.renovada = renovada
        if renovada:
            texto = "Sesión iniciada" + (f" · válida hasta {hora_corta(hasta)}" if hasta else "") + " · guardada para la VM"
        else:
            texto = ("Sesión actual, no renovada (la VM la está usando de 23:00 a 23:30)"
                     + (f" · válida hasta {hora_corta(hasta)}" if hasta else ""))
        self._poner("bien", texto, hasta=hasta)

    def fallar(self, motivo: str, mensaje: str) -> "Trabajo":
        self._poner("error", mensaje, motivo=motivo)
        return self

    def estado(self, ahora: datetime) -> dict:
        with self._cerrojo:
            segundos = None
            if self._estado in ("esperando", "codigo") and self._limite:
                segundos = max(0, int(self._limite - time.time()))
            return {"estado": self._estado, "segundos": segundos, "mensaje": self._mensaje,
                    "hasta": self._hasta.isoformat() if self._hasta else None, "simulado": self.simulado,
                    "motivo": self.motivo, "renovada": self.renovada}

    @property
    def acabado(self) -> bool:
        with self._cerrojo:
            return self._estado in ("bien", "error")

    # ── código de la app de autenticación ──
    def recibir_codigo(self, codigo: str) -> bool:
        if not (len(codigo) == 6 and codigo.isdigit()):
            return False
        with self._cerrojo:
            if self._estado != "codigo":
                return False
            self._codigo = codigo
        self._codigo_listo.set()
        return True

    def cancelar(self) -> None:
        self.cancelado.set()
        self._codigo_listo.set()

    def arrancar(self) -> None:
        """Los trabajos que no hacen nada en segundo plano (un error fijo, el simulado) no arrancan nada."""


class TrabajoSimulado(Trabajo):
    """Trade Republic falso: recorre los estados con el reloj. Para --demo y las pruebas. `al_bien` se llama una vez al
    llegar a «bien» (el alta del --demo guarda ahí el teléfono y el PIN en el Key Vault simulado)."""

    simulado = True
    FASES = (("enviando", 1.0), ("esperando", 4.0), ("comprobando", 1.5))

    def __init__(self, inicio: datetime, resultado: str = "bien", tipo: str = ENTRADA,
                 motivo_error: str = "Has rechazado el inicio de sesión en el móvil.", al_bien=None):
        super().__init__(tipo, inicio)
        self.resultado, self.motivo_error, self._al_bien = resultado, motivo_error, al_bien
        self.codigo_recibido = False

    def recibir_codigo(self, codigo: str) -> bool:
        if not (len(codigo) == 6 and codigo.isdigit()):
            return False
        self.codigo_recibido = True
        return True

    def estado(self, ahora: datetime) -> dict:
        if self.acabado:
            return super().estado(ahora)
        t = (ahora - self.inicio).total_seconds()
        acumulado = 0.0
        for nombre, duracion in self.FASES:
            if nombre == "esperando" and self.resultado == "codigo" and not self.codigo_recibido and t >= acumulado:
                self._poner("codigo")
                return super().estado(ahora)
            if t < acumulado + duracion:
                limite = time.time() + CUENTA_ATRAS_S - (t - acumulado) if nombre == "esperando" else None
                self._poner(nombre, limite=limite)
                return super().estado(ahora)
            acumulado += duracion
        if self.resultado == "error":
            self.fallar("rechazo", self.motivo_error)
        else:
            try:
                if self._al_bien is not None:
                    self._al_bien(self)
            except kv.ErrorKeyVault as e:
                self.fallar("key_vault", str(e))
            else:
                hasta = self.inicio + DURACION_SESION
                self._poner("bien", f"Sesión simulada · válida hasta {hora_corta(hasta)}", hasta=hasta)
        return super().estado(ahora)


class TrabajoReal(Trabajo):
    """Inicio de sesión de verdad, en un hilo. `credenciales` (teléfono, PIN) solo en el alta y el cambio; en la entrada
    se leen de Key Vault. Con `solo_comprobar` (ventana de la mañana) no se entra: se mira si la sesión guardada vale."""

    def __init__(self, tipo: str, inicio: datetime, key_vault_url: str, credenciales: tuple[str, str] | None = None,
                 solo_comprobar: bool = False):
        super().__init__(tipo, inicio)
        self.key_vault = key_vault_url
        self._credenciales = credenciales
        self._solo_comprobar = solo_comprobar
        self._etapa = "inicio"

    def arrancar(self) -> None:
        if EN_HILO:
            threading.Thread(target=self.ejecutar, name=f"tfg-tr-{self.tipo}", daemon=True).start()
        else:
            self.ejecutar()

    def ejecutar(self) -> None:
        try:
            boveda = kv.abrir(self.key_vault)
            if self._solo_comprobar:
                self._comprobar_guardada(boveda)
            else:
                self._iniciar_sesion(boveda)
        except kv.ErrorKeyVault as e:
            self.fallar("key_vault", str(e))
        except (Exception, SystemExit) as e:          # SystemExit: SalidaControlada de tr_lectura (no para el servidor)
            self.fallar(*self._traducir(e))
        finally:
            self._credenciales = None

    def _iniciar_sesion(self, boveda) -> None:
        credenciales, self._credenciales = self._credenciales, None
        if credenciales:
            telefono, pin = credenciales
        else:
            telefono, pin = boveda.leer(kv.SECRETO_TELEFONO), boveda.leer(kv.SECRETO_PIN)
        try:
            with tempfile.TemporaryDirectory(prefix="tfg_tr_") as carpeta:
                cookies = Path(carpeta) / "cookies.txt"
                self._etapa = "cliente"
                tr = (FABRICA or cliente_tr)(telefono, pin, cookies)
                if not credenciales:
                    telefono = pin = None                # en la entrada ya no hacen falta fuera del cliente
                self._etapa = "inicio"
                limite = time.time() + int(tr.initiate_weblogin())
                if tr.weblogin_needs_authenticator:
                    self._etapa = "codigo"
                    self._poner("codigo", limite=limite)
                    if not self._codigo_listo.wait(max(1.0, limite - time.time())):
                        raise TimeoutError
                    if self.cancelado.is_set():
                        return
                    with self._cerrojo:
                        codigo, self._codigo = self._codigo, None
                    self._poner("comprobando")
                    tr.complete_weblogin(codigo)
                else:
                    self._etapa = "espera"
                    self._poner("esperando", limite=limite)
                    tr.complete_weblogin(None)
                if self.cancelado.is_set():
                    return
                self._etapa = "comprobacion"
                self._poner("comprobando")
                tr.settings()                              # solo lectura: confirma que la sesión sirve
                if self.cancelado.is_set():
                    return
                self._etapa = "guardar"
                tr = None
                boveda.guardar(kv.SECRETO_SESION, cookies.read_text(encoding="utf-8"), TIPO_COOKIES)
                if credenciales:
                    boveda.guardar(kv.SECRETO_TELEFONO, telefono)
                    boveda.guardar(kv.SECRETO_PIN, pin)
                    self.mascara = kv.enmascarar(telefono)
                hasta = _caducidad(cookies)
            self._bien(hasta, renovada=True)
        finally:
            telefono = pin = credenciales = tr = None   # noqa: F841 - fuera de la memoria cuanto antes

    def _comprobar_guardada(self, boveda) -> None:
        self._poner("comprobando", "Comprobando la sesión guardada…")
        valor = boveda.leer(kv.SECRETO_SESION)
        hasta = None
        with tempfile.TemporaryDirectory(prefix="tfg_tr_") as carpeta:
            cookies = Path(carpeta) / "cookies.txt"
            cookies.write_text(valor, encoding="utf-8")
            valor = None
            hasta = _caducidad(cookies)
        if hasta and hasta > self.inicio + MARGEN_SESION:
            self._bien(hasta, renovada=False)
        else:
            self.fallar("ventana", VENTANA_SIN_SESION)

    def _traducir(self, e: BaseException) -> tuple[str, str]:
        """La excepción, a un motivo en claro. Su texto solo se mira para clasificarla: nunca se enseña."""
        if isinstance(e, SystemExit):
            return ("pytr", SIN_PYTR) if self._etapa == "cliente" else ("trade_republic", TR_ERROR)
        if isinstance(e, PermissionError):
            return "bloqueo", BLOQUEO
        if type(e).__name__ in _RED:
            return "red", RED
        if isinstance(e, TimeoutError):
            return "tiempo", TIEMPO
        estado_http = getattr(getattr(e, "response", None), "status_code", None)
        texto = str(e).lower()
        if estado_http == 429 or "too many" in texto:
            return "demasiados", DEMASIADOS
        if self._etapa == "inicio" and (estado_http in (400, 401, 403, 404, 422) or isinstance(e, ValueError)):
            return "credenciales", CREDENCIALES_GUARDADOS if self.tipo == ENTRADA else CREDENCIALES
        if self._etapa == "espera" and isinstance(e, ValueError):
            return ("caducado", CADUCADO) if "expired" in texto else ("rechazo", RECHAZO)
        if self._etapa == "codigo" and isinstance(e, ValueError) and "code" in texto:
            return "codigo", CODIGO_MAL
        return "trade_republic", TR_ERROR


class Registro:
    """Los trabajos en curso, uno por sesión de Django (el servidor es un solo proceso con varios hilos)."""

    def __init__(self):
        self._trabajos: dict[str, Trabajo] = {}
        self._cerrojo = threading.Lock()

    def iniciar(self, clave: str, trabajo: Trabajo) -> Trabajo:
        """Guarda el trabajo (cancela el anterior de esa sesión) y lo arranca."""
        with self._cerrojo:
            anterior = self._trabajos.get(clave)
            self._trabajos[clave] = trabajo
        if anterior is not None:
            anterior.cancelar()
        trabajo.arrancar()
        return trabajo

    def obtener(self, clave: str) -> Trabajo | None:
        with self._cerrojo:
            return self._trabajos.get(clave)

    def trasladar(self, vieja: str, nueva: str) -> None:
        """El mismo trabajo bajo la clave nueva de la sesión (login() la cambia), sin arrancarlo otra vez."""
        with self._cerrojo:
            trabajo = self._trabajos.pop(vieja, None)
            if trabajo is not None:
                self._trabajos[nueva] = trabajo

    def olvidar(self, clave: str) -> None:
        with self._cerrojo:
            trabajo = self._trabajos.pop(clave, None)
        if trabajo is not None:
            trabajo.cancelar()


REGISTRO = Registro()
