"""
Llamadas mínimas a Azure con la identidad administrada de la VM: Key Vault, Blob Storage y Cost Management.

Oficina: Infraestructura (root) · Línea: fuera de las líneas
Propietario: root de la VM (solo root y tfg-bo pueden pedir tokens a la identidad: bin/bloquear_imds.sh)
Cuándo corre: lo importan secretos.py (al arrancar), diario_desde_blob.py, respaldo.py y gasto_azure.py
Lee: el servicio de metadatos de la VM (IMDS, 169.254.169.254) para el token; Key Vault, Blob y Cost Management
Escribe: nada por sí mismo

Solo librería estándar (corre con el Python del sistema, /usr/bin/python3, sin entornos virtuales ni la CLI de Azure),
así que no hay nada más que instalar ni que mantener. El token nunca se imprime ni se guarda.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import formatdate

IMDS = "http://169.254.169.254/metadata/identity/oauth2/token"
VERSION_IMDS = "2018-02-01"
VERSION_KV = "7.4"
VERSION_BLOB = "2023-11-03"
VERSION_COSTE = "2023-03-01"
RECURSO_KV = "https://vault.azure.net"
RECURSO_BLOB = "https://storage.azure.com/"
RECURSO_ARM = "https://management.azure.com/"

_SIN_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_tokens: dict[str, tuple[str, float]] = {}


class ErrorAzure(RuntimeError):
    pass


def _abrir(req: urllib.request.Request, timeout: float = 60, sin_proxy: bool = False):
    abridor = _SIN_PROXY if sin_proxy else urllib.request.build_opener()
    return abridor.open(req, timeout=timeout)


def token(recurso: str, intentos: int = 5) -> str:
    """Token de la identidad administrada para un recurso (se reutiliza mientras le queden más de 5 minutos)."""
    guardado = _tokens.get(recurso)
    if guardado and guardado[1] - time.time() > 300:
        return guardado[0]
    url = f"{IMDS}?api-version={VERSION_IMDS}&resource={urllib.parse.quote(recurso, safe='')}"
    ultimo = ""
    for i in range(intentos):
        try:
            with _abrir(urllib.request.Request(url, headers={"Metadata": "true"}), 20, sin_proxy=True) as r:
                d = json.loads(r.read().decode("utf-8"))
            _tokens[recurso] = (d["access_token"], float(d.get("expires_on", time.time() + 3000)))
            return d["access_token"]
        except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
            ultimo = f"{type(exc).__name__}"
            time.sleep(min(2 ** i, 20))
    raise ErrorAzure(f"no hay token de la identidad administrada para {recurso} ({ultimo})")


def _pedir(metodo: str, url: str, recurso: str, cuerpo: bytes | None = None, cabeceras: dict | None = None,
           intentos: int = 3) -> tuple[int, bytes]:
    ultimo = ""
    for i in range(intentos):
        h = {"Authorization": f"Bearer {token(recurso)}", **(cabeceras or {})}
        req = urllib.request.Request(url, data=cuerpo, method=metodo, headers=h)
        try:
            with _abrir(req, 120) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as exc:
            datos = exc.read()
            if exc.code == 404:
                return 404, datos
            ultimo = f"HTTP {exc.code}"
            if exc.code in (401, 403, 400, 409, 412):
                break
        except (urllib.error.URLError, OSError) as exc:
            ultimo = type(exc).__name__
        time.sleep(2 ** (i + 1))
    raise ErrorAzure(f"{metodo} {urllib.parse.urlsplit(url).netloc}{urllib.parse.urlsplit(url).path}: {ultimo}")


def secreto(vault: str, nombre: str) -> str:
    """Valor actual de un secreto de Key Vault (la identidad necesita «Key Vault Secrets User» sobre él)."""
    vault = vault.rstrip("/")
    if not urllib.parse.urlsplit(vault).hostname.endswith(".vault.azure.net"):
        raise ErrorAzure("la URL de Key Vault debe ser https://<nombre>.vault.azure.net")
    codigo, datos = _pedir("GET", f"{vault}/secrets/{urllib.parse.quote(nombre)}?api-version={VERSION_KV}", RECURSO_KV)
    if codigo == 404:
        raise ErrorAzure(f"no existe el secreto {nombre}")
    return json.loads(datos.decode("utf-8"))["value"]


def _url_blob(cuenta: str, contenedor: str, nombre: str) -> str:
    return f"https://{cuenta}.blob.core.windows.net/{contenedor}/{urllib.parse.quote(nombre)}"


def subir_blob(cuenta: str, contenedor: str, nombre: str, datos: bytes, tipo: str = "application/octet-stream") -> None:
    """Sube un archivo entero como blob en bloque (Put Blob admite hasta 5.000 MiB con esta versión)."""
    _pedir("PUT", _url_blob(cuenta, contenedor, nombre), RECURSO_BLOB, datos,
           {"x-ms-version": VERSION_BLOB, "x-ms-date": formatdate(usegmt=True), "x-ms-blob-type": "BlockBlob",
            "Content-Type": tipo, "Content-Length": str(len(datos))})


def bajar_blob(cuenta: str, contenedor: str, nombre: str) -> bytes | None:
    """Contenido de un blob, o None si no existe."""
    codigo, datos = _pedir("GET", _url_blob(cuenta, contenedor, nombre), RECURSO_BLOB, None,
                           {"x-ms-version": VERSION_BLOB, "x-ms-date": formatdate(usegmt=True)})
    return None if codigo == 404 else datos


def coste_mes(suscripcion: str, grupo: str) -> tuple[float, str]:
    """Coste real del mes en curso del grupo de recursos (Cost Management; la identidad necesita «Cost Management
    Reader» sobre el grupo). Azure lo actualiza con unas horas de retraso."""
    url = (f"https://management.azure.com/subscriptions/{suscripcion}/resourceGroups/{grupo}/providers/"
           f"Microsoft.CostManagement/query?api-version={VERSION_COSTE}")
    cuerpo = json.dumps({"type": "ActualCost", "timeframe": "MonthToDate",
                         "dataset": {"granularity": "None",
                                     "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}}}}).encode()
    _codigo, datos = _pedir("POST", url, RECURSO_ARM, cuerpo, {"Content-Type": "application/json"})
    d = json.loads(datos.decode("utf-8"))["properties"]
    columnas = [c["name"].lower() for c in d.get("columns", [])]
    filas = d.get("rows", [])
    if not filas:
        return 0.0, ""
    fila = filas[0]
    total = float(fila[columnas.index("cost")] if "cost" in columnas else fila[0])
    moneda = str(fila[columnas.index("currency")]) if "currency" in columnas else ""
    return total, moneda
