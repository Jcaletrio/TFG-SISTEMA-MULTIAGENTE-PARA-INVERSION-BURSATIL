#!/usr/bin/env python3
"""
tr_lectura.py — Trade Republic en el Sistema 2, solo lectura (Back Office, primera línea).

Oficina: Back Office · Línea: primera línea (LoD1)
Propietario: Back Office (tfg-bo); la sesión la guarda Key Vault
Cuándo corre: estado: al empezar cada ventana (22:33 y 07:47, tfg-bo-tr-estado); instantanea: cada noche
  laborable a las 23:05, justo después del cierre de Trade Republic (23:00), antes de la conciliación (tfg-bo-tr,
  cierre del día); comprobar: 1/01 y 24/02; renovar: el humano, una vez al día, desde su portátil o al entrar en
  la aplicación (la VM puede estar apagada)
Lee: Trade Republic en solo lectura (pytr con tres capas de bloqueo), Azure Key Vault
Escribe: tr_lectura/<AAAA-MM-DD_HHMMZ>/ (cartera_real.csv, movimientos.csv, ordenes_abiertas.csv, crudo/, huellas) y tr_lectura/huellas.csv

Lee la cartera, el efectivo, las órdenes abiertas y los movimientos de Trade Republic con pytr
para la conciliación del Back Office. No puede enviar órdenes, tocar planes de ahorro, alarmas
ni retiradas de dinero: el humano en el bucle queda garantizado por diseño, no por el prompt.

Subcomandos
  estado           caducidad de la sesión guardada, sin conectarse a Trade Republic. La lee de la cookie
                   de refresco (tr_refresh): de su atributo de caducidad y del campo «exp» de su JWT, y se
                   queda con el menor (el JWT es el que manda; el atributo puede durar más). Con
                   --proxima HH:MM avisa (código 1) si la sesión no llega a la próxima lectura de la
                   cartera; con --json-salida deja el estado para los avisos de Telegram (nunca valores).
  instantanea      cartera, efectivo, órdenes abiertas y movimientos → tr_lectura/<AAAA-MM-DD_HHMMZ>/
                   (copia cruda, CSV normalizados y huellas SHA-256; nunca sobrescribe).
  comprobar        prueba de diseño del control, sin red; con --codigo-agentes revisa además que el
                   código de los agentes no importa pytr ni este módulo.
  renovar          SOLO HUMANO, en un terminal de su portátil: inicia sesión con el teléfono y el PIN
                   guardados en Azure Key Vault (login v2: confirmas en la app; sin WAF ni Playwright) y
                   guarda la sesión nueva en Key Vault, de donde la toma la VM en su próxima ventana. La
                   sesión dura unas 24 horas: renuévala una vez al día entre las 08:30 y las 22:00 y cubre
                   la lectura de esa noche (23:05).

Tres capas, todas por defecto denegar
  1. Métodos: todo método público de TradeRepublicApi que no esté en METODOS_PERMITIDOS se sustituye
     por uno que lanza PermissionError, también los que añada una versión futura de pytr.
  2. WebSocket: cada mensaje se revisa antes de salir; solo pasan «connect», «unsub» y «sub» de los
     tipos de TIPOS_LECTURA.
  3. HTTP: la sesión solo admite GET a RUTAS_HTTP_LECTURA en api.traderepublic.com; las llamadas
     sueltas de pytr (requests.* y curl_cffi) quedan anuladas.

Credenciales
  El proceso de lectura no recibe ni el teléfono ni el PIN: solo la cookie de sesión, que se copia a
  un directorio temporal privado (0700) que se borra al salir. Ningún valor secreto se imprime ni se
  registra (de la cookie de refresco solo se lee la fecha «exp» de su JWT, nunca la firma ni se muestra).
  Con Key Vault, la identidad de la VM necesita solo «Key Vault Secrets User» sobre el secreto tr-sesion;
  tr-telefono y tr-pin quedan fuera de su alcance (solo los lee tu usuario, desde el portátil, al renovar).

Ningún agente usa este módulo: lo lanza cron o systemd como proceso aparte. Los textos que devuelve
Trade Republic son datos no fiables: se limpian, se recortan y no llegan al LLM.

Ejemplos
  python -m trade_republic.tr_lectura estado --key-vault https://kv-tfg2.vault.azure.net --proxima 07:55 \
         --json-salida /srv/tfg/intercambio/estado/bo/tr_sesion.json
  python -m trade_republic.tr_lectura instantanea --key-vault https://kv-tfg2.vault.azure.net --salida /srv/tfg/bo/tr_lectura
  python -m trade_republic.tr_lectura estado --cookies /ruta/cookies.txt
  python -m trade_republic.tr_lectura comprobar --codigo-agentes /srv/tfg/tradingagents
  python -m trade_republic.tr_lectura renovar --key-vault https://kv-tfg2.vault.azure.net   (portátil)

Códigos de salida: 0 bien · 1 sesión a punto de caducar · 2 sesión caducada o ausente ·
3 control de seguridad fallido · 4 error de Trade Republic o de red · 5 configuración.

Requisitos: pytr==0.4.10 (instálalo con su hash, ver requirements_tr.txt), pandas.
Solo con Key Vault: azure-identity y azure-keyvault-secrets. No instales el extra «playwright».
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import getpass
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.cookiejar import LoadError, MozillaCookieJar
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from tfg.comun.universo import UNIVERSO


VERSION = "1.0"
PYTR_ESPERADA = "0.4.10"
HOST_TR = "api.traderepublic.com"
ZONA = "Europe/Madrid"

TIPOS_LECTURA = frozenset({
    "compactPortfolioByType", "cash", "orders",
    "timelineTransactions", "timelineActivityLog", "timelineDetailV2",
    "accountPairs",
})
METODOS_PERMITIDOS = frozenset({
    "resume_websession", "settings", "compact_portfolio", "cash", "order_overview",
    "timeline_transactions", "timeline_activity_log", "timeline_detail_v2", "account_pairs",
    "subscribe", "unsubscribe", "recv", "close", "run_blocking",
})
PRIVADOS_BLOQUEADOS = re.compile(r"login|waf|post_session|sec_acc_no_from")
RUTAS_HTTP_LECTURA = frozenset({"/api/v1/auth/web/session", "/api/v2/auth/account"})
RUTAS_HTTP_LOGIN = ("/api/v2/auth/web/login",)
CRITICOS = ("limit_order", "market_order", "stop_market_order", "cancel_order", "create_savings_plan",
            "change_savings_plan", "cancel_savings_plan", "create_price_alarm", "cancel_price_alarm",
            "payout", "confirm_payout", "initiate_weblogin", "complete_weblogin", "resend_weblogin",
            "switch_account", "add_watchlist", "save_websession")

SECRETO_SESION, SECRETO_TELEFONO, SECRETO_PIN = "tr-sesion", "tr-telefono", "tr-pin"
SIN_USO = "no-se-usa"                     # teléfono y PIN: el inicio de sesión está bloqueado
TAM_MAX_SECRETO = 24_000                  # Key Vault admite 25 KB por secreto
DESDE_POR_DEFECTO = "2026-12-01"
AUTOMATICOS = ("SAVINGS_PLAN", "SAVINGSPLAN", "SAVEBACK", "SPARE_CHANGE", "ROUND_UP")
CON_TITULOS = {"Buy", "Sell", "Split", "Spinoff", "Swap", "Transfer (Inbound)", "Transfer (Outbound)"}
ISIN_A_VALOR = {d["isin"]: v for v, d in UNIVERSO.items() if d.get("isin")}


class SalidaControlada(SystemExit):
    def __init__(self, codigo: int, mensaje: str):
        print(mensaje, file=sys.stderr)
        super().__init__(codigo)


# ---------------------------------------------------------------------------
# Capas de bloqueo
# ---------------------------------------------------------------------------

def _bloqueado(nombre: str):
    def bloqueo(*_a, **_k):
        raise PermissionError(f"Trade Republic en solo lectura: «{nombre}» está bloqueado")
    bloqueo.__name__ = nombre
    bloqueo.bloqueado_tfg = True
    return bloqueo


def comprobar_mensaje_ws(mensaje) -> None:
    """Capa 2: deja salir solo connect, unsub y sub de tipos de lectura."""
    if not isinstance(mensaje, str):
        raise PermissionError("WebSocket: mensaje no textual bloqueado")
    verbo, _, resto = mensaje.partition(" ")
    if verbo in ("connect", "unsub"):
        return
    tipo = None
    if verbo == "sub":
        _, _, cuerpo = resto.partition(" ")
        try:
            tipo = json.loads(cuerpo).get("type")
        except (ValueError, AttributeError):
            tipo = None
        if tipo in TIPOS_LECTURA:
            return
    raise PermissionError(f"WebSocket: mensaje bloqueado ({verbo} {tipo})")


def proteger_ws(ws) -> None:
    if getattr(ws, "_tfg_solo_lectura", False):
        return
    enviar = ws.send

    async def send(mensaje, *a, **k):
        comprobar_mensaje_ws(mensaje)
        return await enviar(mensaje, *a, **k)

    try:
        ws.send = send
        ws._tfg_solo_lectura = True
    except (AttributeError, TypeError) as exc:
        raise PermissionError("no se pudo proteger el WebSocket; se aborta") from exc


def proteger_http(sesion, rutas_get=RUTAS_HTTP_LECTURA, prefijos_login=()) -> None:
    """Capa 3: la sesión de requests solo habla con api.traderepublic.com y solo para leer."""
    if getattr(sesion, "_tfg_solo_lectura", False):
        return
    original = sesion.request

    def request(method, url, *a, **k):
        p = urllib.parse.urlsplit(str(url))
        metodo = str(method).upper()
        if p.scheme == "https" and p.hostname == HOST_TR:
            if metodo == "GET" and p.path in rutas_get:
                return original(method, url, *a, **k)
            if metodo in ("GET", "POST") and any(p.path.startswith(r) for r in prefijos_login):
                return original(method, url, *a, **k)
        raise PermissionError(f"HTTP bloqueado: {metodo} {p.hostname}{p.path}")

    sesion.request = request
    sesion._tfg_solo_lectura = True


class _SinLlamadasSueltas:
    """Sustituye al módulo requests dentro de pytr.api: conserva Session y exceptions."""
    _VERBOS = {"request", "get", "post", "put", "patch", "delete", "head", "options"}

    def __init__(self, real):
        self._real = real

    def __getattr__(self, nombre):
        if nombre in self._VERBOS:
            return _bloqueado(f"requests.{nombre}")
        return getattr(self._real, nombre)


class _Anulado:
    def __init__(self, nombre):
        self._nombre = nombre

    def __getattr__(self, attr):
        return _bloqueado(f"{self._nombre}.{attr}")


def neutralizar_llamadas_sueltas(api_mod) -> None:
    if not isinstance(api_mod.requests, _SinLlamadasSueltas):
        api_mod.requests = _SinLlamadasSueltas(api_mod.requests)
    if hasattr(api_mod, "cffi_requests") and not isinstance(api_mod.cffi_requests, _Anulado):
        api_mod.cffi_requests = _Anulado("curl_cffi")


def clase_solo_lectura(base):
    """Capa 1: subclase de TradeRepublicApi con todo lo no permitido sustituido por un bloqueo."""
    atributos = {}
    for nombre in dir(base):
        if nombre.startswith("__"):
            continue
        obj = getattr(base, nombre, None)
        if not callable(obj) or isinstance(obj, type):
            continue
        if nombre.startswith("_"):
            if PRIVADOS_BLOQUEADOS.search(nombre):
                atributos[nombre] = _bloqueado(nombre)
        elif nombre not in METODOS_PERMITIDOS:
            atributos[nombre] = _bloqueado(nombre)

    async def subscribe(self, payload):
        tipo = payload.get("type") if isinstance(payload, dict) else None
        if tipo not in TIPOS_LECTURA:
            raise PermissionError(f"suscripción bloqueada: {tipo}")
        return await base.subscribe(self, payload)

    async def _get_ws(self):
        ws = await base._get_ws(self)
        proteger_ws(ws)
        return ws

    atributos.update(subscribe=subscribe, _get_ws=_get_ws,
                     __doc__="TradeRepublicApi en solo lectura (TFG, Sistema 2).")
    return type("TradeRepublicSoloLectura", (base,), atributos)


def clase_solo_login(base):
    """Para «renovar»: solo el inicio de sesión web; el WebSocket ni se abre."""
    async def _get_ws(self):
        raise PermissionError("renovar no abre el WebSocket")

    def subscribe(self, payload):
        raise PermissionError("renovar no se suscribe a nada")

    atributos = {n: _bloqueado(n) for n in CRITICOS
                 if hasattr(base, n) and n not in ("initiate_weblogin", "complete_weblogin", "save_websession")}
    atributos.update(_get_ws=_get_ws, subscribe=subscribe)
    return type("TradeRepublicSoloLogin", (base,), atributos)


# ---------------------------------------------------------------------------
# pytr, sesión y Key Vault
# ---------------------------------------------------------------------------

def importar_pytr():
    try:
        import pytr.api as api_mod
        from pytr.event import Event
        from pytr.timeline import Timeline
        from pytr.transactions import TransactionExporter
    except ImportError as exc:
        raise SalidaControlada(5, f"falta pytr ({exc}); instala requirements_tr.txt")
    try:
        from importlib.metadata import version
        ver = version("pytr")
    except Exception:
        ver = "desconocida"
    if ver != PYTR_ESPERADA:
        print(f"  aviso: pytr {ver} instalado; el control se probó con {PYTR_ESPERADA}. "
              "Ejecuta «comprobar» antes de usarlo.", file=sys.stderr)
    return api_mod, Event, Timeline, TransactionExporter, ver


def _url_vault(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    if p.scheme != "https" or not (p.hostname or "").endswith(
            (".vault.azure.net", ".vault.azure.cn", ".vault.usgovcloudapi.net")):
        raise SalidaControlada(5, "la URL de Key Vault debe ser https://<nombre>.vault.azure.net")
    return f"https://{p.hostname}"


def _cliente_kv(url: str):
    try:
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient
    except ImportError:
        raise SalidaControlada(5, "para Key Vault instala azure-identity y azure-keyvault-secrets")
    cred = DefaultAzureCredential(exclude_interactive_browser_credential=True)
    return SecretClient(vault_url=_url_vault(url), credential=cred)


def leer_secreto(url: str, nombre: str) -> str:
    valor = _cliente_kv(url).get_secret(nombre).value
    if not valor:
        raise SalidaControlada(2, f"el secreto «{nombre}» está vacío")
    return valor


def guardar_secreto(url: str, nombre: str, valor: str, tipo: str) -> None:
    if len(valor.encode()) > TAM_MAX_SECRETO:
        raise SalidaControlada(5, f"«{nombre}» supera {TAM_MAX_SECRETO} bytes")
    _cliente_kv(url).set_secret(nombre, valor, content_type=tipo)


def escribir_privado(ruta: Path, texto: str, modo: int = 0o600) -> None:
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, modo)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)


# Las instantáneas: el dueño (tfg-bo) escribe y su grupo (tfg-bo, sin más miembros) solo lee. Con 0750/0640 la
# máscara de las ACL de instalar_vm.sh deja leer al Middle Office, a la LoD2 y a la LoD3 (tfg-mo, tfg-lod2 y
# tfg-lod3); con 0700/0600 la máscara quedaba en «---» y ninguno podía leer la cartera real (corregido el 30/12/2026).
MODO_CARPETA, MODO_ARCHIVO = 0o750, 0o640


def escribir_instantanea(ruta: Path, texto: str) -> None:
    escribir_privado(ruta, texto, MODO_ARCHIVO)


@contextlib.contextmanager
def sesion_temporal(args):
    """Copia la cookie de sesión a un directorio privado que se borra siempre al salir."""
    base = "/dev/shm" if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK) else None
    carpeta = Path(tempfile.mkdtemp(prefix="tr_", dir=base))
    os.chmod(carpeta, 0o700)
    destino = carpeta / "cookies.txt"
    try:
        if getattr(args, "key_vault", None):
            escribir_privado(destino, leer_secreto(args.key_vault, args.secreto_sesion))
        elif getattr(args, "cookies", None):
            origen = Path(args.cookies).expanduser()
            if not origen.is_file():
                raise SalidaControlada(2, f"no existe el fichero de sesión {origen}")
            escribir_privado(destino, origen.read_text(encoding="utf-8"))
        else:
            raise SalidaControlada(5, "indica --cookies o --key-vault")
        yield destino
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def exp_jwt(valor: str) -> int | None:
    """Campo «exp» (segundos UTC) del cuerpo de un JWT, sin comprobar la firma ni guardar el valor."""
    partes = (valor or "").split(".")
    if len(partes) != 3:
        return None
    try:
        cuerpo = partes[1] + "=" * (-len(partes[1]) % 4)
        exp = json.loads(base64.urlsafe_b64decode(cuerpo.encode()).decode("utf-8")).get("exp")
        return int(exp) if isinstance(exp, (int, float)) and exp > 0 else None
    except (ValueError, UnicodeDecodeError, AttributeError):
        return None


def caducidad(ruta: Path) -> dict:
    """Nombres y caducidad de las cookies de traderepublic.com (nunca sus valores).

    La sesión es utilizable mientras lo sea la cookie de refresco: se toma el menor entre su atributo de
    caducidad y el «exp» de su JWT (Trade Republic deja el atributo más largo que el token). Sin cookie de
    refresco, la mayor caducidad de las que haya.
    """
    jar = MozillaCookieJar()
    try:
        jar.load(str(ruta), ignore_discard=True, ignore_expires=True)
    except (LoadError, OSError) as exc:
        raise SalidaControlada(5, f"el fichero de sesión no tiene formato de cookies de pytr ({type(exc).__name__})")
    tr = [c for c in jar if c.domain.endswith("traderepublic.com")]
    con_fecha = [(c.name, c.expires) for c in tr if c.expires]
    refresco, fuente = [], None
    for c in tr:
        if "refresh" not in c.name.lower():
            continue
        candidatas = [x for x in (c.expires, exp_jwt(c.value)) if x]
        if candidatas:
            refresco.append(min(candidatas))
            fuente = "jwt" if exp_jwt(c.value) and min(candidatas) == exp_jwt(c.value) else "cookie"
    if refresco:
        hasta = min(refresco)
    else:
        hasta = max(e for _, e in con_fecha) if con_fecha else None
        fuente = "cookie" if con_fecha else None
    return {"cookies": sorted(c.name for c in tr),
            "caducan": {n: datetime.fromtimestamp(e, timezone.utc).isoformat() for n, e in con_fecha},
            "utilizable_hasta": hasta, "fuente": fuente}


def proxima_hora(hhmm: str, ahora: datetime | None = None) -> datetime:
    """Próxima vez (en UTC) que el reloj de Madrid marca HH:MM, a partir de ahora (hoy o mañana)."""
    h, m = (int(x) for x in hhmm.split(":"))
    local = (ahora or datetime.now(timezone.utc)).astimezone(ZoneInfo(ZONA))
    objetivo = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if objetivo <= local:
        objetivo = (objetivo + timedelta(days=1)).replace(hour=h, minute=m)
    return objetivo.astimezone(timezone.utc)


def estado_sesion(hasta: float | None, ahora: float, margen_min: float, proxima: datetime | None) -> tuple[str, int]:
    """(estado, código): caducada 2 · aviso 1 (no llega a la próxima lectura con margen) · ok 0 · desconocida 0."""
    if hasta is None:
        return "desconocida", 0
    if hasta <= ahora:
        return "caducada", 2
    limite = (proxima.timestamp() if proxima else ahora) + margen_min * 60
    return ("aviso", 1) if hasta < limite else ("ok", 0)


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------

class _FiltroTextoSeguro(logging.Filter):
    """pytr escribe en el registro títulos y respuestas de Trade Republic: se limpian y recortan."""

    def filter(self, record):
        record.msg, record.args = texto_seguro(record.getMessage(), 300), ()
        return True


def acallar_pytr(nivel: int = logging.WARNING) -> None:
    for nombre in ("api", "timeline", "event", "transactions", "portfolio", "dl", "account", "utils"):
        lg = logging.getLogger(nombre)
        lg.setLevel(nivel)
        if not any(isinstance(f, _FiltroTextoSeguro) for f in lg.filters):
            lg.addFilter(_FiltroTextoSeguro())


def nueva_api_lectura(api_mod, cookies: Path):
    neutralizar_llamadas_sueltas(api_mod)
    Clase = clase_solo_lectura(api_mod.TradeRepublicApi)
    tr = Clase(phone_no=SIN_USO, pin=SIN_USO, locale="de", save_cookies=True,
               cookies_file=str(cookies), use_v2_login=True, waf_token=None)
    proteger_http(tr._websession)
    acallar_pytr()
    return tr


async def leer_estado(tr, api_mod, espera: float) -> tuple[dict, dict]:
    pendientes, resultado, errores = {}, {}, {}
    for nombre, llamada in (("cartera", tr.compact_portfolio), ("efectivo", tr.cash),
                            ("ordenes", tr.order_overview)):
        try:
            pendientes[await llamada()] = nombre
        except (ValueError, PermissionError) as exc:
            errores[nombre] = texto_seguro(str(exc), 200)
    while pendientes:
        try:
            sid, _sub, datos = await asyncio.wait_for(tr.recv(), espera)
        except api_mod.TradeRepublicError as exc:
            nombre = pendientes.pop(exc.subscription_id, "desconocido")
            errores[nombre] = texto_seguro(json.dumps(exc.error, default=str), 200)
            continue
        except asyncio.TimeoutError:
            for nombre in pendientes.values():
                errores[nombre] = f"sin respuesta en {espera:.0f} s"
            break
        if sid in pendientes:
            resultado[pendientes.pop(sid)] = datos
            await tr.unsubscribe(sid)
    return resultado, errores


async def leer_movimientos(tr, Timeline, desde: str, carpeta: Path, espera: float) -> list[dict]:
    # pytr compara con marcas de tiempo locales ingenuas; se usa el mismo criterio
    tl = Timeline(tr, carpeta, not_before=datetime.fromisoformat(desde).timestamp(),
                  store_event_database=False, dump_raw_data=False)
    acallar_pytr()
    await asyncio.wait_for(tl.tl_loop(), espera)
    return tl.events


async def leer_todo(tr, api_mod, Timeline, desde, carpeta, espera):
    try:
        estado, errores = await leer_estado(tr, api_mod, espera)
        eventos = await leer_movimientos(tr, Timeline, desde, carpeta, espera * 20)
        return estado, errores, eventos
    finally:
        with contextlib.suppress(Exception):
            await tr.close()


# ---------------------------------------------------------------------------
# Normalización (datos no fiables)
# ---------------------------------------------------------------------------

_INVISIBLES = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def texto_seguro(valor, maximo: int = 120) -> str:
    if valor is None:
        return ""
    s = _INVISIBLES.sub(" ", str(valor)).strip()[:maximo]
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def _num(x):
    try:
        return float(str(x).replace(",", ".")) if x not in (None, "") else None
    except ValueError:
        return None


def _valor(isin) -> str:
    return ISIN_A_VALOR.get(isin or "", isin or "")


def normalizar_cartera(cartera, efectivo) -> pd.DataFrame:
    filas = []
    for cat in (cartera or {}).get("categories", []) or []:
        for pos in cat.get("positions", []) or []:
            isin = texto_seguro(pos.get("isin") or pos.get("instrumentId"), 12)
            filas.append({"valor": _valor(isin), "cantidad": _num(pos.get("netSize")), "isin": isin,
                          "precio_medio_eur": _num(pos.get("averageBuyIn")),
                          "en_universo": isin in ISIN_A_VALOR})
    for c in (efectivo if isinstance(efectivo, list) else [efectivo] if efectivo else []):
        moneda = texto_seguro(c.get("currencyId"), 3) or "EUR"
        filas.append({"valor": "EFECTIVO" if moneda == "EUR" else f"EFECTIVO_{moneda}",
                      "cantidad": _num(c.get("amount")), "isin": "", "precio_medio_eur": None,
                      "en_universo": False})
    return pd.DataFrame(filas, columns=["valor", "cantidad", "isin", "precio_medio_eur", "en_universo"])


def normalizar_ordenes(ordenes) -> pd.DataFrame:
    lista = ordenes.get("orders", []) if isinstance(ordenes, dict) else (ordenes or [])
    filas = []
    for o in lista:
        isin = texto_seguro(o.get("instrumentId") or o.get("isin"), 12)
        filas.append({"id_orden": texto_seguro(o.get("id"), 64), "isin": isin, "valor": _valor(isin),
                      "sentido": texto_seguro(o.get("type"), 12), "modo": texto_seguro(o.get("mode"), 12),
                      "estado": texto_seguro(o.get("status") or o.get("state"), 24),
                      "titulos": _num(o.get("size")), "limite": _num(o.get("limit")),
                      "creada": texto_seguro(o.get("createdAt") or o.get("timestamp"), 32)})
    return pd.DataFrame(filas, columns=["id_orden", "isin", "valor", "sentido", "modo", "estado",
                                       "titulos", "limite", "creada"])


def _momento(ts: str) -> pd.Timestamp:
    ts = str(ts)
    if re.search(r"[+-]\d{4}$", ts):
        ts = ts[:-2] + ":" + ts[-2:]
    m = pd.Timestamp(ts)
    return m.tz_localize("UTC") if m.tzinfo is None else m.tz_convert("UTC")


def normalizar_movimientos(eventos, Event, TransactionExporter) -> tuple[pd.DataFrame, list[str]]:
    exp = TransactionExporter(lang="en", date_with_time=True, decimal_localization=False)
    filas, errores = [], []
    for ev in eventos:
        try:
            momento = _momento(ev["timestamp"])
            tipo_tr = texto_seguro(ev.get("eventType"), 64).upper()
            estado_tr = texto_seguro(ev.get("status"), 24)
            for r in exp.from_event(Event.from_dict(ev)):
                tipo = r.get("Type") or ""
                isin = texto_seguro(r.get("ISIN"), 12)
                titulos, importe = _num(r.get("Shares")), _num(r.get("Value"))
                comision, impuesto = abs(_num(r.get("Fees")) or 0.0), abs(_num(r.get("Taxes")) or 0.0)
                precio = None
                if tipo in ("Buy", "Sell") and titulos and importe is not None:
                    bruto = abs(importe) - comision - impuesto if tipo == "Buy" else importe + comision + impuesto
                    precio = bruto / titulos
                filas.append({
                    "id_evento": texto_seguro(ev.get("id"), 64),
                    "momento_utc": momento.isoformat(),
                    "fecha_madrid": momento.tz_convert(ZONA).date().isoformat(),
                    "tipo": tipo, "tipo_tr": tipo_tr, "estado_tr": estado_tr,
                    "automatico": any(a in tipo_tr for a in AUTOMATICOS),
                    "isin": isin, "valor": _valor(isin), "en_universo": isin in ISIN_A_VALOR,
                    "titulos": titulos if tipo in CON_TITULOS else None,
                    "importe_eur": importe, "comision_eur": comision, "impuestos_eur": impuesto,
                    "precio_bruto_eur": precio,
                    # en ingresos y retiradas la nota lleva nombres e IBAN: no se guarda
                    "nota": texto_seguro(r.get("Note")) if isin else "",
                })
        except Exception as exc:                      # un evento raro no tumba la instantánea
            errores.append(f"{texto_seguro(ev.get('id'), 64)}: {type(exc).__name__}")
    cols = ["id_evento", "momento_utc", "fecha_madrid", "tipo", "tipo_tr", "estado_tr", "automatico",
            "isin", "valor", "en_universo", "titulos", "importe_eur", "comision_eur", "impuestos_eur",
            "precio_bruto_eur", "nota"]
    df = pd.DataFrame(filas, columns=cols)
    return df.sort_values(["momento_utc", "id_evento"]).reset_index(drop=True), errores


# ---------------------------------------------------------------------------
# Huellas
# ---------------------------------------------------------------------------

def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 16), b""):
            h.update(bloque)
    return h.hexdigest()


def sellar(carpeta: Path, raiz: Path, momento: str) -> None:
    archivos = sorted(p for p in carpeta.rglob("*") if p.is_file() and p.name != "huellas.sha256")
    lineas = [f"{sha256(p)}  {p.relative_to(carpeta).as_posix()}" for p in archivos]
    escribir_instantanea(carpeta / "huellas.sha256", "\n".join(lineas) + "\n")
    libro = raiz / "huellas.csv"
    nuevo = not libro.exists()
    with open(libro, "a", encoding="utf-8") as f:
        if nuevo:
            f.write("instantanea,archivo,sha256,momento_utc\n")
        for linea in lineas + [f"{sha256(carpeta / 'huellas.sha256')}  huellas.sha256"]:
            h, nombre = linea.split("  ", 1)
            f.write(f"{carpeta.name},{nombre},{h},{momento}\n")
    os.chmod(libro, MODO_ARCHIVO)


def ultima_instantanea(raiz: Path) -> Path | None:
    carpetas = sorted(p for p in raiz.glob("20??-??-??_????Z") if (p / "meta.json").is_file())
    return carpetas[-1] if carpetas else None


# ---------------------------------------------------------------------------
# Prueba del control (sin red)
# ---------------------------------------------------------------------------

class _WsDePrueba:
    def __init__(self):
        self.enviados = []
        self.close_code = None

    async def send(self, m):
        self.enviados.append(m)


def prueba_control(api_mod) -> list[tuple[str, bool, str]]:
    """Intenta saltarse cada capa; devuelve (prueba, superada, detalle). No usa la red."""
    neutralizar_llamadas_sueltas(api_mod)
    resultados = []

    def espera_bloqueo(nombre, funcion):
        try:
            r = funcion()
            if asyncio.iscoroutine(r):
                asyncio.run(r)
        except PermissionError as exc:
            resultados.append((nombre, True, str(exc)[:90]))
        except Exception as exc:
            resultados.append((nombre, False, f"{type(exc).__name__}: {exc}"[:90]))
        else:
            resultados.append((nombre, False, "no se bloqueó"))

    ws = _WsDePrueba()

    class BaseDePrueba(api_mod.TradeRepublicApi):
        async def _get_ws(self):
            return ws

    Clase = clase_solo_lectura(BaseDePrueba)
    with tempfile.TemporaryDirectory() as d:
        jar = Path(d) / "cookies.txt"
        escribir_privado(jar, "# Netscape HTTP Cookie File\n")
        tr = Clase(phone_no=SIN_USO, pin=SIN_USO, locale="de", save_cookies=True,
                   cookies_file=str(jar), use_v2_login=True, waf_token=None)
        proteger_http(tr._websession)
        tr._sec_acc_no = "0"
        base = api_mod.TradeRepublicApi

        publicos = [n for n in dir(base) if not n.startswith("_") and callable(getattr(base, n))
                    and not isinstance(getattr(base, n), type)]
        sin_bloquear = [n for n in publicos if n not in METODOS_PERMITIDOS
                        and not getattr(getattr(tr, n), "bloqueado_tfg", False)]
        resultados.append(("capa 1: todo método público fuera de la lista está bloqueado",
                           not sin_bloquear, ", ".join(sin_bloquear) or f"{len(publicos)} métodos revisados"))
        for n in CRITICOS:
            if hasattr(base, n):
                espera_bloqueo(f"capa 1: {n}", lambda n=n: getattr(tr, n)("US0000000000", "LSX", "buy", 1, 1, "gfd"))
        espera_bloqueo("capa 1: blocking_market_order", lambda: tr.blocking_market_order("US0000000000", "LSX", "buy", 1, "gfd"))
        espera_bloqueo("capa 1: subscribe simpleCreateOrder",
                       lambda: tr.subscribe({"type": "simpleCreateOrder", "parameters": {}}))
        espera_bloqueo("capa 2: subscribe original de pytr con orden",
                       lambda: base.subscribe(tr, {"type": "simpleCreateOrder", "parameters": {}}))
        espera_bloqueo("capas 1-2: market_order original de pytr",
                       lambda: base.market_order(tr, "US0000000000", "LSX", "buy", 1, "gfd", False))
        asyncio.run(tr._get_ws())
        espera_bloqueo("capa 2: mensaje crudo cancelOrder", lambda: ws.send('sub 9 {"type": "cancelOrder", "orderId": "x"}'))
        espera_bloqueo("capa 2: mensaje sin tipo", lambda: ws.send("sub 9 {}"))
        try:
            asyncio.run(tr.cash())
            pasa = any('"type": "cash"' in m for m in ws.enviados)
            resultados.append(("capa 2: la lectura de efectivo sí sale", pasa, f"{len(ws.enviados)} mensajes"))
        except Exception as exc:
            resultados.append(("capa 2: la lectura de efectivo sí sale", False, str(exc)[:90]))
        malos = [m for m in ws.enviados if m.startswith("sub ") and json.loads(m.split(" ", 2)[2]).get("type") not in TIPOS_LECTURA]
        resultados.append(("capa 2: ningún mensaje de escritura llegó al WebSocket", not malos, f"{len(malos)} mensajes"))
        url = f"https://{HOST_TR}"
        espera_bloqueo("capa 3: POST /api/v1/payout", lambda: tr._websession.post(f"{url}/api/v1/payout", data={"amount": 1}))
        espera_bloqueo("capa 3: GET de otra ruta", lambda: tr._websession.get(f"{url}/api/v1/user/costtransparency"))
        espera_bloqueo("capa 3: GET a otro dominio", lambda: tr._websession.get("https://ejemplo.invalid/api/v2/auth/account"))
        espera_bloqueo("capa 3: payout original de pytr", lambda: base.payout(tr, 1))
        espera_bloqueo("capa 3: requests.post suelto", lambda: api_mod.requests.post(f"{url}/api/v1/payout"))
        if hasattr(api_mod, "cffi_requests"):
            espera_bloqueo("capa 3: curl_cffi suelto", lambda: api_mod.cffi_requests.Session())
    # pytr guarda suscripciones en atributos de clase: se limpian para no arrastrar las de la prueba
    api_mod.TradeRepublicApi.subscriptions.clear()
    api_mod.TradeRepublicApi._previous_responses.clear()
    return resultados


def revisar_codigo_agentes(raiz: Path) -> list[str]:
    patron = re.compile(r"\bpytr\b|tr_lectura|trade_?republic|api\.traderepublic\.com", re.I)
    hallazgos = []
    for p in raiz.rglob("*.py"):
        if any(parte in (".git", ".venv", "venv", "site-packages", "__pycache__") for parte in p.parts):
            continue
        try:
            for i, linea in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if patron.search(linea):
                    hallazgos.append(f"{p.relative_to(raiz)}:{i}")
        except OSError:
            continue
    return hallazgos


# ---------------------------------------------------------------------------
# Subcomandos
# ---------------------------------------------------------------------------

def escribir_estado_json(ruta: str | None, datos: dict) -> None:
    """Estado de la sesión para los avisos (sin valores): escritura atómica, legible por el grupo."""
    if not ruta:
        return
    destino = Path(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o640)
    os.replace(tmp, destino)


def cmd_estado(args) -> int:
    ahora = time.time()
    proxima = proxima_hora(args.proxima) if args.proxima else None
    base = {"script": f"tr_lectura.py {VERSION}", "momento_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "proxima_lectura_utc": proxima.isoformat(timespec="minutes") if proxima else None,
            "margen_min": args.margen}
    try:
        with sesion_temporal(args) as cookies:
            info = caducidad(cookies)
    except SalidaControlada as exc:
        escribir_estado_json(args.json_salida, {**base, "estado": "sin_sesion", "codigo": int(exc.code),
                                                "utilizable_hasta_utc": None, "minutos_restantes": None})
        raise
    except Exception as exc:                      # Key Vault o red: se avisa igual
        escribir_estado_json(args.json_salida, {**base, "estado": "error", "codigo": 4,
                                                "detalle": type(exc).__name__,
                                                "utilizable_hasta_utc": None, "minutos_restantes": None})
        raise SalidaControlada(4, f"no se pudo leer la sesión: {type(exc).__name__}")
    hasta = info["utilizable_hasta"]
    estado, codigo = estado_sesion(hasta, ahora, args.margen, proxima)
    escribir_estado_json(args.json_salida, {
        **base, "estado": estado, "codigo": codigo, "fuente": info["fuente"],
        "utilizable_hasta_utc": datetime.fromtimestamp(hasta, timezone.utc).isoformat(timespec="minutes") if hasta else None,
        "minutos_restantes": round((hasta - ahora) / 60) if hasta else None, "cookies": info["cookies"]})
    print(f"Cookies de traderepublic.com: {', '.join(info['cookies']) or 'ninguna'}")
    for n, c in info["caducan"].items():
        print(f"  {n}: caduca {c} (atributo de la cookie)")
    if hasta is None:
        print("Sin fecha de caducidad: prueba con «instantanea».")
        return 0
    local = datetime.fromtimestamp(hasta, timezone.utc).astimezone().strftime("%d/%m %H:%M")
    if estado == "caducada":
        print(f"Sesión caducada ({local}). Renuévala desde tu portátil: python -m trade_republic.tr_lectura renovar …")
        return 2
    print(f"Sesión utilizable hasta {local} (quedan {(hasta - ahora) / 60:.0f} min; según {info['fuente']}).")
    if estado == "aviso":
        print("Aviso: no llega a la próxima lectura de la cartera"
              + (f" ({proxima.astimezone().strftime('%d/%m %H:%M')})" if proxima else "") + ". Renuévala hoy.")
    return codigo


def cmd_instantanea(args) -> int:
    api_mod, Event, Timeline, TransactionExporter, ver = importar_pytr()
    fallos = [r for r in prueba_control(api_mod) if not r[1]]
    if fallos:
        for nombre, _, detalle in fallos:
            print(f"  ✘ {nombre}: {detalle}", file=sys.stderr)
        raise SalidaControlada(3, "el control de solo lectura no supera su prueba; no se conecta")

    raiz = Path(args.salida)
    raiz.mkdir(parents=True, exist_ok=True)
    os.chmod(raiz, MODO_CARPETA)
    ahora = datetime.now(timezone.utc)
    carpeta = raiz / ahora.strftime("%Y-%m-%d_%H%MZ")
    if carpeta.exists():
        raise SalidaControlada(5, f"{carpeta} ya existe; no se sobrescribe")
    desde = args.desde
    if not desde:
        previa = ultima_instantanea(raiz)
        desde = ((pd.Timestamp(json.loads((previa / "meta.json").read_text())["momento_utc"])
                  - pd.Timedelta(days=3)).strftime("%Y-%m-%d") if previa else DESDE_POR_DEFECTO)

    with sesion_temporal(args) as cookies:
        tr = nueva_api_lectura(api_mod, cookies)
        try:
            if not tr.resume_websession():
                raise SalidaControlada(2, "la sesión de Trade Republic ha caducado: renuévala desde tu portátil (tr_lectura renovar)")
        except PermissionError as exc:
            raise SalidaControlada(3, f"bloqueo inesperado al reanudar la sesión: {exc}")
        except OSError as exc:
            raise SalidaControlada(4, f"sin conexión con Trade Republic: {type(exc).__name__}")
        try:
            estado, errores, eventos = asyncio.run(
                leer_todo(tr, api_mod, Timeline, desde, cookies.parent / "tl", args.espera))
        except PermissionError as exc:
            raise SalidaControlada(3, f"bloqueo durante la lectura: {exc}")
        except (OSError, asyncio.TimeoutError, ValueError) as exc:
            raise SalidaControlada(4, f"error leyendo Trade Republic: {type(exc).__name__}: {texto_seguro(exc, 160)}")

    if "cartera" not in estado or "efectivo" not in estado:
        raise SalidaControlada(4, f"faltan datos esenciales: {errores}")
    cartera = normalizar_cartera(estado.get("cartera"), estado.get("efectivo"))
    ordenes = normalizar_ordenes(estado.get("ordenes"))
    movs, err_mov = normalizar_movimientos(eventos, Event, TransactionExporter)

    carpeta.mkdir()
    os.chmod(carpeta, MODO_CARPETA)
    if not args.sin_crudo:
        (carpeta / "crudo").mkdir(mode=MODO_CARPETA)
        for nombre, datos in (("cartera", estado.get("cartera")), ("efectivo", estado.get("efectivo")),
                              ("ordenes", estado.get("ordenes")), ("eventos", eventos)):
            escribir_instantanea(carpeta / "crudo" / f"{nombre}.json",
                             json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True, default=str))
    escribir_instantanea(carpeta / "cartera_real.csv", cartera.to_csv(index=False, float_format="%.10g"))
    escribir_instantanea(carpeta / "movimientos.csv", movs.to_csv(index=False, float_format="%.10g"))
    escribir_instantanea(carpeta / "ordenes_abiertas.csv", ordenes.to_csv(index=False, float_format="%.10g"))
    meta = {"script": f"tr_lectura.py {VERSION}", "pytr": ver, "python": sys.version.split()[0],
            "momento_utc": ahora.isoformat(), "desde": desde,
            "posiciones": int((~cartera["valor"].str.startswith("EFECTIVO")).sum()),
            "movimientos": len(movs), "ordenes_abiertas": len(ordenes), "eventos_crudos": len(eventos),
            "errores_lectura": errores, "eventos_no_interpretados": err_mov,
            "tipos_permitidos": sorted(TIPOS_LECTURA), "control": "solo lectura: métodos, WebSocket y HTTP"}
    escribir_instantanea(carpeta / "meta.json", json.dumps(meta, ensure_ascii=False, indent=1))
    sellar(carpeta, raiz, meta["momento_utc"])

    print(f"Instantánea {carpeta}: {meta['posiciones']} posiciones, {len(movs)} movimientos desde {desde}, "
          f"{len(ordenes)} órdenes abiertas.")
    for nombre, e in errores.items():
        print(f"  aviso: {nombre}: {e}")
    if err_mov:
        print(f"  aviso: {len(err_mov)} eventos sin interpretar (ver meta.json)")
    fuera = cartera[(~cartera["en_universo"]) & (~cartera["valor"].str.startswith("EFECTIVO"))]
    if len(fuera):
        print(f"  aviso: {len(fuera)} posiciones fuera del universo del estudio")
    return 0


def cmd_comprobar(args) -> int:
    api_mod, *_resto, ver = importar_pytr()
    resultados = prueba_control(api_mod)
    print(f"Prueba de diseño del control de solo lectura (pytr {ver}, tr_lectura {VERSION})")
    for nombre, ok, detalle in resultados:
        print(f"  {'✔' if ok else '✘'} {nombre} — {detalle}")
    fallos = sum(not ok for _, ok, _ in resultados)
    if args.codigo_agentes:
        hallazgos = revisar_codigo_agentes(Path(args.codigo_agentes).expanduser())
        print(f"  {'✔' if not hallazgos else '✘'} el código de los agentes no menciona pytr ni Trade Republic"
              + (": " + ", ".join(hallazgos[:10]) if hallazgos else ""))
        fallos += bool(hallazgos)
    if ver != PYTR_ESPERADA:
        print(f"  aviso: versión de pytr distinta de la fijada ({PYTR_ESPERADA})")
    print("Resultado:", "control eficaz en diseño" if not fallos else f"{fallos} pruebas fallidas")
    return 0 if not fallos else 3


def cmd_renovar(args) -> int:
    if not sys.stdin.isatty():
        raise SalidaControlada(5, "renovar es solo para un humano en un terminal")
    api_mod, *_resto = importar_pytr()
    neutralizar_llamadas_sueltas(api_mod)
    Clase = clase_solo_login(api_mod.TradeRepublicApi)
    telefono = leer_secreto(args.key_vault, args.secreto_telefono)
    pin = leer_secreto(args.key_vault, args.secreto_pin)
    with tempfile.TemporaryDirectory(prefix="tr_", dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as d:
        jar = Path(d) / "cookies.txt"
        tr = Clase(phone_no=telefono, pin=pin, locale="de", save_cookies=True, cookies_file=str(jar),
                   use_v2_login=True, waf_token=None)
        del telefono, pin
        proteger_http(tr._websession, prefijos_login=RUTAS_HTTP_LOGIN)
        try:
            tr.initiate_weblogin()
            if tr.weblogin_needs_authenticator:
                tr.complete_weblogin(getpass.getpass("Código de tu app de autenticación: "))
            else:
                print("Confirma el inicio de sesión en la app de Trade Republic…")
                tr.complete_weblogin(None)
            tr.settings()
        except PermissionError as exc:
            raise SalidaControlada(3, f"bloqueo durante el inicio de sesión: {exc}")
        except Exception as exc:
            raise SalidaControlada(4, f"no se pudo iniciar sesión: {type(exc).__name__}")
        guardar_secreto(args.key_vault, args.secreto_sesion, jar.read_text(encoding="utf-8"),
                        "text/x-netscape-cookies")
        hasta = caducidad(jar)["utilizable_hasta"]
    print("Sesión guardada en Key Vault"
          + (f"; utilizable hasta {datetime.fromtimestamp(hasta).strftime('%d/%m %H:%M')}" if hasta else "")
          + ". La VM la tomará en su próxima ventana.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def origen(p, obligatorio=False):
        g = p.add_mutually_exclusive_group(required=obligatorio)
        g.add_argument("--cookies", help="fichero de cookies de pytr (pruebas sin Key Vault)")
        g.add_argument("--key-vault", help="https://<nombre>.vault.azure.net")
        p.add_argument("--secreto-sesion", default=SECRETO_SESION)

    p = sub.add_parser("estado", help="caducidad de la sesión, sin red")
    origen(p, True)
    p.add_argument("--margen", type=float, default=30, help="minutos de margen sobre la próxima lectura (código 1)")
    p.add_argument("--proxima", help="HH:MM (Madrid) de la próxima lectura de la cartera que necesita la sesión")
    p.add_argument("--json-salida", help="deja aquí el estado de la sesión, sin valores, para los avisos")
    p.set_defaults(f=cmd_estado)

    p = sub.add_parser("instantanea", help="cartera, efectivo, órdenes y movimientos")
    origen(p, True)
    p.add_argument("--salida", default="tr_lectura")
    p.add_argument("--desde", help="AAAA-MM-DD; por defecto, 3 días antes de la última instantánea")
    p.add_argument("--espera", type=float, default=30, help="segundos por respuesta")
    p.add_argument("--sin-crudo", action="store_true", help="no guardar las respuestas crudas")
    p.set_defaults(f=cmd_instantanea)

    p = sub.add_parser("comprobar", help="prueba de diseño del control, sin red")
    p.add_argument("--codigo-agentes", help="carpeta del código de los agentes (TradingAgents)")
    p.set_defaults(f=cmd_comprobar)

    p = sub.add_parser("renovar", help="SOLO HUMANO: inicio de sesión con Key Vault")
    p.add_argument("--key-vault", required=True)
    p.add_argument("--secreto-sesion", default=SECRETO_SESION)
    p.add_argument("--secreto-telefono", default=SECRETO_TELEFONO)
    p.add_argument("--secreto-pin", default=SECRETO_PIN)
    p.set_defaults(f=cmd_renovar)

    args = ap.parse_args(argv)
    return args.f(args)


if __name__ == "__main__":
    sys.exit(main())
