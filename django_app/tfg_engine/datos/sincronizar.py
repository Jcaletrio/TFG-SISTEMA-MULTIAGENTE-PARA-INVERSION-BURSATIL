"""
Sincronización de los datos reales (regla 4 de docs/PROMPT_DJANGO_APP.md): copia en el portátil, en solo lectura, lo que
la VM sube cada mañana a la cuenta de almacenamiento (maquina_virtual/respaldo.py). Sin Django: la vista la lanza y
guarda el resultado en la tabla Sincronizacion.

Qué baja
  · Del contenedor «respaldo», solo los prefijos que deja sombra.prefijos_permitidos() en ese momento: antes del
    01/02/2027, ninguno de los que están en sombra. Además, cada nombre se vuelve a comprobar con sombra.permitido()
    antes de bajarlo. Se guarda en datos_locales/respaldo/ con la misma ruta que en la VM (/srv/tfg/…).
  · El contenedor «obsidian» entero (las notas de tesis y de memoria, que Javier ya ve en enero), en
    datos_locales/obsidian/.

Cómo
  · Lista los blobs con la API REST de Blob y baja solo los que han cambiado. respaldo.py sube cada archivo de una vez
    (Put Blob), así que Azure calcula y guarda su MD5 (Content-MD5): se compara con el MD5 del archivo local. Si un blob
    no lo tuviera, se compara su ETag con el de la última sincronización.
  · Comprueba el MD5 de lo bajado, lo escribe en un temporal y lo pone en su sitio. El archivo queda de solo lectura.
  · Si un archivo cambia, su versión anterior se guarda en datos_locales/versiones/ con su SHA-256 por nombre: con el
    manifiesto de una sincronización anterior se puede volver a ver la aplicación «tal como estaba».
  · Deja un manifiesto (cada ruta con su SHA-256) en datos_locales/sincronizaciones/ y devuelve su huella.

Credenciales: las de Azure de Javier (su az login), solo para leer (rol Storage Blob Data Reader en los contenedores).
La cuenta se encuentra sola, como el Key Vault: la única «sttfg2…» del grupo rg-tfg-sistema2. TFG_STORAGE, si está
puesta, manda. Los errores dicen en claro qué hacer (az login, el permiso que falta, el antivirus) y nunca llevan el
texto de la respuesta de Azure.

ClienteFalso es el doble en memoria de las pruebas: no toca la red.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import stat
import threading
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from . import rutas, sombra

GRUPO, PREFIJO_CUENTA = "rg-tfg-sistema2", "sttfg2"          # los de maquina_virtual/azure/crear_recursos.sh
RESPALDO, OBSIDIAN = "respaldo", "obsidian"                    # contenedores
ARM = "https://management.azure.com"
STORAGE = "https://storage.azure.com/.default"
VERSION_BLOB = "2023-11-03"
# Dentro de rutas.DATOS_LOCALES (se resuelve en cada llamada: las pruebas lo cambian por una carpeta temporal)
VERSIONES, MANIFIESTOS, HISTORIAL = "versiones", "sincronizaciones", "historial"
ESTADO = "sincronizacion.json"                                   # ETag de cada blob en la última sincronización
RE_CUENTA = re.compile(r"^[a-z0-9]{3,24}$")
NO_VALIDOS = set('<>:"\\|?*')                                     # caracteres que Windows no admite en un nombre


class ErrorSincronizacion(Exception):
    """Error con un mensaje en claro para la pantalla."""


@dataclass
class Blob:
    nombre: str
    tamano: int
    md5: str            # base64, como lo da Azure; vacío si el blob no lo tiene
    etag: str


@dataclass
class Resultado:
    inicio: str
    fin: str = ""
    resultado: str = "bien"            # bien · con_fallos · error
    descargados: int = 0
    sin_cambios: int = 0
    bytes: int = 0
    omitidos: int = 0                  # nombres en sombra o no válidos, que no se bajan
    fallos: list[str] = field(default_factory=list)
    mensaje: str = ""
    manifiesto: str = ""
    manifiesto_sha256: str = ""

    def detalle(self) -> str:
        """Resumen en JSON para la tabla Sincronizacion (sin rutas de la cuenta ni secretos)."""
        d = asdict(self)
        d["manifiesto"] = Path(self.manifiesto).name if self.manifiesto else ""
        d["fallos"] = d["fallos"][:20]
        return json.dumps(d, ensure_ascii=False)


# ── cuenta de almacenamiento ────────────────────────────────────────────────────────────────────────────────────
FALSO = None                 # cliente doble de las pruebas: si está puesto, sincronizar() lo usa
BUSCADOR = None              # función que devuelve el nombre de la cuenta (pruebas)
_ENCONTRADA: str | None = None
_CERROJO = threading.Lock()


def _credencial():
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential(exclude_interactive_browser_credential=True)


def _traducir(e: Exception, que: str) -> ErrorSincronizacion:
    """Pasa una excepción a un mensaje en claro (sin su texto, que puede llevar datos)."""
    if isinstance(e, ErrorSincronizacion):
        return e
    nombre = type(e).__name__
    if nombre in ("CredentialUnavailableError", "ClientAuthenticationError"):
        return ErrorSincronizacion("No hay una sesión de Azure válida en este portátil: abre un terminal, ejecuta "
                                   "«az login», entra con tu cuenta y vuelve a pulsar «Actualizar datos».")
    codigo = getattr(getattr(e, "response", None), "status_code", None)
    if codigo in (401, 403):
        return ErrorSincronizacion(
            f"Tu usuario de Azure no tiene permiso para leer {que}. Hace falta el rol «Storage Blob Data Reader» sobre "
            "ese contenedor; el LEEME de la aplicación (apartado de permisos) tiene la orden de az que lo da.")
    if nombre in ("ConnectionError", "Timeout", "ConnectTimeout", "ReadTimeout", "SSLError", "ProxyError"):
        return ErrorSincronizacion("No se ha podido llegar a Azure: comprueba la conexión a Internet y que el antivirus "
                                   "no intercepta las conexiones con *.blob.core.windows.net (en Avast, una excepción "
                                   "del Escudo web).")
    if codigo == 404:
        return ErrorSincronizacion(f"No existe {que} en la cuenta de almacenamiento del sistema.")
    return ErrorSincronizacion(f"La sincronización ha fallado al leer {que} ({nombre}).")


def buscar_cuenta() -> str:
    """El nombre de la cuenta de almacenamiento del sistema, sin que nadie lo escriba. Se busca una vez por arranque."""
    global _ENCONTRADA
    if BUSCADOR is not None:
        return _validar_cuenta(BUSCADOR())
    if os.environ.get("TFG_STORAGE", "").strip():
        return _validar_cuenta(os.environ["TFG_STORAGE"])
    with _CERROJO:
        if _ENCONTRADA is None:
            _ENCONTRADA = _buscar_en_azure()
        return _ENCONTRADA


def olvidar_cuenta() -> None:
    global _ENCONTRADA
    with _CERROJO:
        _ENCONTRADA = None


def _validar_cuenta(nombre: str) -> str:
    nombre = (nombre or "").strip().lower()
    if not RE_CUENTA.match(nombre):
        raise ErrorSincronizacion("El nombre de la cuenta de almacenamiento no es válido (3 a 24 letras minúsculas y "
                                  "cifras).")
    return nombre


def _buscar_en_azure() -> str:
    """Pregunta a Azure Resource Manager (solo lectura) por las cuentas sttfg2… del grupo rg-tfg-sistema2."""
    try:
        import requests

        sesion = requests.Session()
        sesion.headers["Authorization"] = "Bearer " + _credencial().get_token(f"{ARM}/.default").token
        r = sesion.get(f"{ARM}/subscriptions?api-version=2022-12-01", timeout=30)
        r.raise_for_status()
        encontradas = []
        for s in [s["subscriptionId"] for s in r.json().get("value", []) if s.get("state") == "Enabled"]:
            r = sesion.get(f"{ARM}/subscriptions/{s}/resourceGroups/{GRUPO}/providers/Microsoft.Storage/"
                           "storageAccounts?api-version=2023-05-01", timeout=30)
            if r.status_code == 404:
                continue
            r.raise_for_status()
            encontradas += [c["name"] for c in r.json().get("value", []) if c.get("name", "").startswith(PREFIJO_CUENTA)]
    except Exception as e:
        if getattr(getattr(e, "response", None), "status_code", None) == 403:
            raise ErrorSincronizacion(f"Tu usuario de Azure no puede ver los recursos del grupo {GRUPO}: hace falta al "
                                      "menos el rol «Lector» sobre la suscripción.") from None
        raise _traducir(e, "la lista de cuentas de almacenamiento") from None
    if len(encontradas) == 1:
        return _validar_cuenta(encontradas[0])
    if not encontradas:
        raise ErrorSincronizacion(f"No encuentro la cuenta de almacenamiento del sistema en tu Azure: se llama "
                                  f"{PREFIJO_CUENTA}… y está en el grupo {GRUPO}. Comprueba con «az account show» que "
                                  "has entrado con la cuenta del TFG.")
    raise ErrorSincronizacion("Hay más de una cuenta de almacenamiento del sistema en tu Azure. Pon la buena en la "
                              "variable TFG_STORAGE antes de arrancar la aplicación.")


# ── clientes de Blob ────────────────────────────────────────────────────────────────────────────────────────────
class ClienteBlob:
    """Lectura de Blob con la API REST y las credenciales de Javier. Solo lista y descarga."""

    def __init__(self, cuenta: str):
        import requests

        self.cuenta = _validar_cuenta(cuenta)
        self._sesion = requests.Session()
        self._credencial = _credencial()
        self._token = None

    def _cabeceras(self) -> dict:
        ahora = datetime.now(timezone.utc).timestamp()
        if self._token is None or self._token.expires_on - 120 < ahora:
            self._token = self._credencial.get_token(STORAGE)
        return {"Authorization": f"Bearer {self._token.token}", "x-ms-version": VERSION_BLOB,
                "x-ms-date": datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")}

    def _url(self, contenedor: str, nombre: str = "") -> str:
        base = f"https://{self.cuenta}.blob.core.windows.net/{contenedor}"
        return f"{base}/{urllib.parse.quote(nombre)}" if nombre else base

    def listar(self, contenedor: str, prefijo: str = "") -> list[Blob]:
        blobs, marcador = [], ""
        try:
            while True:
                params = {"restype": "container", "comp": "list", "maxresults": "5000"}
                if prefijo:
                    params["prefix"] = prefijo
                if marcador:
                    params["marker"] = marcador
                r = self._sesion.get(self._url(contenedor), params=params, headers=self._cabeceras(), timeout=60)
                r.raise_for_status()
                raiz = ET.fromstring(r.content)
                for b in raiz.iter("Blob"):
                    prop = b.find("Properties")
                    blobs.append(Blob(nombre=b.findtext("Name", ""),
                                      tamano=int(prop.findtext("Content-Length", "0") or 0),
                                      md5=prop.findtext("Content-MD5", "") or "",
                                      etag=prop.findtext("Etag", "") or ""))
                marcador = raiz.findtext("NextMarker", "") or ""
                if not marcador:
                    return blobs
        except Exception as e:
            raise _traducir(e, f"el contenedor «{contenedor}»") from None

    def bajar(self, contenedor: str, nombre: str) -> bytes:
        try:
            r = self._sesion.get(self._url(contenedor, nombre), headers=self._cabeceras(), timeout=120)
            r.raise_for_status()
            return r.content
        except Exception as e:
            raise _traducir(e, f"el contenedor «{contenedor}»") from None


class ClienteFalso:
    """Doble en memoria: {contenedor: {nombre: bytes}}. Anota qué prefijos lista y qué baja."""

    def __init__(self, contenedores: dict[str, dict[str, bytes]] | None = None, error: str | None = None):
        self.contenedores = {k: dict(v) for k, v in (contenedores or {}).items()}
        self.error = error
        self.listados: list[tuple[str, str]] = []
        self.bajados: list[tuple[str, str]] = []

    def listar(self, contenedor: str, prefijo: str = "") -> list[Blob]:
        if self.error:
            raise ErrorSincronizacion(self.error)
        self.listados.append((contenedor, prefijo))
        return [Blob(n, len(d), base64.b64encode(hashlib.md5(d).digest()).decode(), f'"{hashlib.sha1(d).hexdigest()}"')
                for n, d in sorted(self.contenedores.get(contenedor, {}).items()) if n.startswith(prefijo)]

    def bajar(self, contenedor: str, nombre: str) -> bytes:
        self.bajados.append((contenedor, nombre))
        return self.contenedores[contenedor][nombre]


# ── archivos locales ────────────────────────────────────────────────────────────────────────────────────────────
def _huellas(ruta: Path) -> tuple[str, str]:
    """(MD5 en base64, SHA-256 en hexadecimal) de un archivo, en una sola lectura."""
    md5, sha = hashlib.md5(), hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            md5.update(bloque)
            sha.update(bloque)
    return base64.b64encode(md5.digest()).decode(), sha.hexdigest()


def ruta_local(base: Path, nombre: str) -> Path | None:
    """Ruta dentro de `base` para el blob `nombre`, o None si el nombre no es seguro o no vale en Windows."""
    if not nombre or nombre.startswith("/") or "\\" in nombre or any(c in NO_VALIDOS for c in nombre):
        return None
    partes = PurePosixPath(nombre).parts
    if any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in partes):
        return None
    destino = base.joinpath(*partes)
    try:
        destino.resolve().relative_to(base.resolve())
    except ValueError:
        return None
    return destino


def _solo_lectura(ruta: Path) -> None:
    os.chmod(ruta, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)


def _escribible(ruta: Path) -> None:
    if ruta.exists():
        os.chmod(ruta, stat.S_IREAD | stat.S_IWRITE)


def _guardar_version(ruta: Path, sha: str, versiones: Path) -> None:
    """Guarda la versión que se va a sustituir con su SHA-256 por nombre (una sola vez por contenido)."""
    destino = versiones / sha[:2] / sha
    if destino.exists():
        return
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ruta, destino)
    _solo_lectura(destino)


def _escribir(ruta: Path, datos: bytes) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(ruta.name + ".bajando")
    _escribible(tmp)
    tmp.write_bytes(datos)
    _escribible(ruta)
    os.replace(tmp, ruta)
    _solo_lectura(ruta)


def _leer_estado(ruta: Path) -> dict:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ── sincronización ──────────────────────────────────────────────────────────────────────────────────────────────
def sincronizar(ahora: datetime | None = None, cliente=None, respaldo: Path | None = None,
                obsidian: Path | None = None, locales: Path | None = None,
                fin_sombra: datetime = sombra.FIN_SOMBRA_PLAN, progreso=None) -> Resultado:
    """Trae lo que ha cambiado. Nunca lanza: los errores quedan en el Resultado («error» y su mensaje)."""
    ahora = ahora or datetime.now(sombra.ZONA)
    respaldo = respaldo or rutas.RESPALDO_LOCAL
    obsidian = obsidian or rutas.OBSIDIAN_LOCAL
    locales = locales or rutas.DATOS_LOCALES
    res = Resultado(inicio=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    versiones, manifiestos, ruta_estado = locales / VERSIONES, locales / MANIFIESTOS, locales / ESTADO
    estado_previo, estado_nuevo, manifiesto = _leer_estado(ruta_estado), {}, {}
    try:
        cliente = cliente or FALSO or ClienteBlob(buscar_cuenta())
        prefijos = sombra.prefijos_permitidos(ahora, fin_sombra)
        tareas: list[tuple[str, Path, Blob]] = []
        vistos: set[str] = set()
        for prefijo in _sin_solapes(prefijos):
            for b in cliente.listar(RESPALDO, prefijo):
                if b.nombre in vistos:
                    continue
                vistos.add(b.nombre)
                if not sombra.permitido(b.nombre, ahora, fin_sombra):
                    res.omitidos += 1
                    continue
                tareas.append((RESPALDO, respaldo, b))
        for b in cliente.listar(OBSIDIAN, ""):
            tareas.append((OBSIDIAN, obsidian, b))
    except Exception as e:
        res.resultado, res.mensaje = "error", str(_traducir(e, "la copia de la VM"))
        res.fin = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return res

    for i, (contenedor, base, b) in enumerate(tareas, 1):
        clave = f"{contenedor}/{b.nombre}"
        destino = ruta_local(base, b.nombre)
        if destino is None:
            res.omitidos += 1
            continue
        try:
            md5_local = sha_local = ""
            if destino.is_file():
                md5_local, sha_local = _huellas(destino)
                igual = (md5_local == b.md5) if b.md5 else (estado_previo.get(clave) == b.etag)
                if igual:
                    res.sin_cambios += 1
                    estado_nuevo[clave], manifiesto[clave] = b.etag, sha_local
                    continue
            datos = cliente.bajar(contenedor, b.nombre)
            if b.md5 and base64.b64encode(hashlib.md5(datos).digest()).decode() != b.md5:
                raise ErrorSincronizacion("el archivo ha llegado incompleto (su MD5 no coincide)")
            if sha_local:
                _guardar_version(destino, sha_local, versiones)
            _escribir(destino, datos)
            res.descargados += 1
            res.bytes += len(datos)
            estado_nuevo[clave], manifiesto[clave] = b.etag, hashlib.sha256(datos).hexdigest()
        except Exception as e:
            motivo = str(e) if isinstance(e, ErrorSincronizacion) else type(e).__name__
            res.fallos.append(f"{clave}: {motivo}")
            if clave in estado_previo:
                estado_nuevo[clave] = estado_previo[clave]
        if progreso and i % 200 == 0:
            progreso(i, len(tareas))

    # manifiesto de esta sincronización y estado para la próxima
    momento = datetime.now(timezone.utc)
    cuerpo = {"momento_utc": momento.isoformat(timespec="seconds"), "fin_sombra": fin_sombra.isoformat(),
              "prefijos": sombra.prefijos_permitidos(ahora, fin_sombra), "archivos": dict(sorted(manifiesto.items()))}
    texto = json.dumps(cuerpo, ensure_ascii=False, indent=1, sort_keys=True)
    try:
        manifiestos.mkdir(parents=True, exist_ok=True)
        ruta_man = manifiestos / f"{momento:%Y%m%dT%H%M%S}_{momento.microsecond:06d}Z.json"
        ruta_man.write_text(texto, encoding="utf-8")
        _solo_lectura(ruta_man)
        res.manifiesto, res.manifiesto_sha256 = str(ruta_man), hashlib.sha256(texto.encode("utf-8")).hexdigest()
        ruta_estado.parent.mkdir(parents=True, exist_ok=True)
        ruta_estado.write_text(json.dumps(estado_nuevo, sort_keys=True), encoding="utf-8")
    except OSError as e:
        res.fallos.append(f"manifiesto: {type(e).__name__}")
    res.resultado = "con_fallos" if res.fallos else "bien"
    res.mensaje = (f"{res.descargados} archivos nuevos o cambiados, {res.sin_cambios} sin cambios"
                   + (f", {len(res.fallos)} con fallos (se reintentan la próxima vez)" if res.fallos else ""))
    res.fin = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return res


def carpeta(nombre: str) -> Path:
    """datos_locales/<nombre>: versiones, sincronizaciones (manifiestos) o historial."""
    return rutas.DATOS_LOCALES / nombre


def _sin_solapes(prefijos: list[str]) -> list[str]:
    """Quita los prefijos que ya cubre otro más corto (lista por carpetas, sin pedir dos veces lo mismo)."""
    fuera: list[str] = []
    for p in sorted(set(prefijos), key=len):
        if not any(q.endswith("/") and p.startswith(q) for q in fuera):
            fuera.append(p)
    return fuera


def restaurar(manifiesto: Path, destino: Path, respaldo: Path | None = None, obsidian: Path | None = None,
              versiones: Path | None = None) -> int:
    """Rehace en `destino` los archivos de una sincronización anterior (para verla «tal como estaba»). Devuelve cuántos
    archivos ha podido rehacer; los que ya no están en ningún sitio se saltan."""
    respaldo = respaldo or rutas.RESPALDO_LOCAL
    obsidian = obsidian or rutas.OBSIDIAN_LOCAL
    versiones = versiones or carpeta(VERSIONES)
    cuerpo = json.loads(Path(manifiesto).read_text(encoding="utf-8"))
    hechos = 0
    for clave, sha in cuerpo.get("archivos", {}).items():
        contenedor, _, nombre = clave.partition("/")
        base = respaldo if contenedor == RESPALDO else obsidian
        actual, salida = ruta_local(base, nombre), ruta_local(Path(destino) / contenedor, nombre)
        if actual is None or salida is None:
            continue
        origen = None
        if actual.is_file() and _huellas(actual)[1] == sha:
            origen = actual
        elif (versiones / sha[:2] / sha).is_file():
            origen = versiones / sha[:2] / sha
        if origen is None:
            continue
        salida.parent.mkdir(parents=True, exist_ok=True)
        _escribible(salida)
        shutil.copyfile(origen, salida)
        _solo_lectura(salida)
        hechos += 1
    return hechos


def versiones_de(nombre: str, respaldo: Path | None = None, locales: Path | None = None) -> list[bytes]:
    """Las versiones distintas de un archivo del contenedor «respaldo» (ruta relativa a /srv/tfg) que han pasado por
    las sincronizaciones, de la más antigua a la más reciente. Sirve para lo que la VM reescribe cada día (el resumen
    del gasto de la API, la sesión de Trade Republic): cada sincronización guarda la que había ese día. Solo las que
    siguen en datos_locales/versiones/ o en la copia actual; las que no se bajaron (días sin sincronizar) no están."""
    respaldo = respaldo or rutas.RESPALDO_LOCAL
    locales = locales or rutas.DATOS_LOCALES
    clave, actual = f"{RESPALDO}/{nombre}", ruta_local(respaldo, nombre)
    sha_actual = _huellas(actual)[1] if actual is not None and actual.is_file() else ""
    vistos: list[str] = []
    for man in sorted((locales / MANIFIESTOS).glob("*.json")):
        try:
            sha = json.loads(man.read_text(encoding="utf-8")).get("archivos", {}).get(clave)
        except (OSError, ValueError):
            continue
        if sha and sha not in vistos:
            vistos.append(sha)
    if sha_actual and sha_actual not in vistos:
        vistos.append(sha_actual)
    out = []
    for sha in vistos:
        origen = actual if sha == sha_actual else locales / VERSIONES / sha[:2] / sha
        try:
            out.append(origen.read_bytes())
        except OSError:
            continue
    return out
