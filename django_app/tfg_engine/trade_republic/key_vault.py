"""
Key Vault desde la aplicación (sin Django): encontrar el Key Vault del sistema y guardar o leer el teléfono, el PIN y la
sesión de Trade Republic con las credenciales de Azure de Javier (su `az login`). Lo usan el alta (5.3), la conexión
con Trade Republic (5.4) y «Cambiar el teléfono y el PIN».

buscar_key_vault() lo encuentra solo: es el único Key Vault «kv-tfg2-…» del grupo rg-tfg-sistema2 en las suscripciones
que ve el `az login` (los nombres que pone maquina_virtual/azure/crear_recursos.sh). Así nadie tiene que saberse su
nombre. TFG_KEY_VAULT, si está puesta, manda.

Hace lo mismo que _url_vault, _cliente_kv y guardar_secreto de trade_republic/tr_lectura.py, con dos diferencias:
  · no termina el proceso: tr_lectura lanza SalidaControlada (SystemExit), que pararía el servidor de la aplicación;
  · sus errores dicen en claro qué hacer (az login, qué permiso falta, sin Internet o el antivirus).
Los nombres de los secretos son los de tr_lectura (una prueba lo comprueba). Ningún error lleva el valor de un secreto
ni el texto de la excepción de Azure: solo su tipo, como hace tr_lectura.

KeyVaultFalso es el doble en memoria de las pruebas y del arranque con --demo: no toca Azure.
"""

from __future__ import annotations

import os
import re
import threading
import urllib.parse

SECRETO_SESION, SECRETO_TELEFONO, SECRETO_PIN = "tr-sesion", "tr-telefono", "tr-pin"     # los de tr_lectura
TAM_MAX_SECRETO = 24_000                                                                 # el de tr_lectura
TIPO_TEXTO = "text/plain"
RE_TELEFONO = re.compile(r"^\+\d{8,15}$")
RE_PIN = re.compile(r"^\d{4}$")
DOMINIOS = (".vault.azure.net", ".vault.azure.cn", ".vault.usgovcloudapi.net")
GRUPO, PREFIJO_KV = "rg-tfg-sistema2", "kv-tfg2-"                     # los de crear_recursos.sh
ARM = "https://management.azure.com"


class ErrorKeyVault(Exception):
    """Error con un mensaje en claro para la pantalla. Nunca lleva el valor de un secreto."""


def url_vault(texto: str) -> str:
    """https://<nombre>.vault.azure.net a partir de la URL o del nombre solo; si no, ErrorKeyVault."""
    texto = (texto or "").strip()
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{1,22}[A-Za-z0-9]", texto):
        texto = f"https://{texto}.vault.azure.net"
    p = urllib.parse.urlsplit(texto)
    nombre = (p.hostname or "")
    if p.scheme != "https" or not nombre.endswith(DOMINIOS) or p.path not in ("", "/") or p.query or p.username:
        raise ErrorKeyVault("El Key Vault tiene que ser https://<nombre>.vault.azure.net (o solo su nombre).")
    return f"https://{nombre}"


def nombre_vault(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").split(".")[0]


def enmascarar(telefono: str) -> str:
    """+34600111222 → «+34 6** *** *22»: el prefijo, la primera cifra y las dos últimas."""
    t = re.sub(r"[^\d+]", "", telefono or "")
    if not RE_TELEFONO.match(t):
        return ""
    prefijo, numero = t[:3], t[3:]
    tapado = numero[0] + "*" * (len(numero) - 3) + numero[-2:]
    grupos = [tapado[i:i + 3] for i in range(0, len(tapado), 3)]
    return f"{prefijo} {' '.join(grupos)}"


def _traducir(e: Exception, url: str) -> ErrorKeyVault:
    """Pasa una excepción de Azure a un mensaje en claro (sin su texto, que puede llevar datos)."""
    try:
        from azure.core import exceptions as az
        from azure.identity import CredentialUnavailableError
    except ImportError:                                            # pragma: no cover - las dependencias están fijadas
        return ErrorKeyVault(f"Key Vault ha fallado ({type(e).__name__}).")
    nombre = nombre_vault(url)
    if isinstance(e, (CredentialUnavailableError, az.ClientAuthenticationError)):
        return ErrorKeyVault("No hay una sesión de Azure válida en este portátil: abre un terminal, ejecuta «az login», "
                             "entra con tu cuenta y vuelve a intentarlo.")
    if isinstance(e, az.ResourceNotFoundError):
        return ErrorKeyVault(f"En el Key Vault {nombre} falta un secreto. Si es el teléfono o el PIN, guárdalos con "
                             "«Cambiar el teléfono y el PIN».")
    if isinstance(e, az.HttpResponseError) and getattr(e, "status_code", None) == 403:
        return ErrorKeyVault(
            "Tu usuario de Azure no tiene permiso para los secretos de ese Key Vault. Hace falta el rol «Key Vault "
            "Secrets Officer». Se da con: az role assignment create --assignee $(az ad signed-in-user show --query id "
            f"-o tsv) --role \"Key Vault Secrets Officer\" --scope $(az keyvault show -n {nombre} --query id -o tsv)")
    if isinstance(e, az.ServiceRequestError):
        return ErrorKeyVault("No se ha podido llegar a Key Vault: comprueba la conexión a Internet y que el antivirus no "
                             "intercepta las conexiones con *.vault.azure.net (en Avast, una excepción del Escudo web).")
    return ErrorKeyVault(f"Key Vault ha fallado ({type(e).__name__}).")


class KeyVault:
    """Cliente de Key Vault con las credenciales de Azure de Javier (az login), sin el navegador interactivo."""

    def __init__(self, url: str):
        self.url = url_vault(url)
        self._cliente = None

    def _sdk(self):
        if self._cliente is None:
            from azure.identity import DefaultAzureCredential
            from azure.keyvault.secrets import SecretClient

            credencial = DefaultAzureCredential(exclude_interactive_browser_credential=True)
            self._cliente = SecretClient(vault_url=self.url, credential=credencial)
        return self._cliente

    def leer(self, nombre: str) -> str:
        try:
            valor = self._sdk().get_secret(nombre).value
        except Exception as e:
            raise _traducir(e, self.url) from None
        if not valor:
            raise ErrorKeyVault(f"El secreto «{nombre}» está vacío en Key Vault.")
        return valor

    def existe(self, nombre: str) -> bool:
        """Si el secreto existe, sin leer su valor (lista solo las propiedades)."""
        try:
            return any(p.name == nombre for p in self._sdk().list_properties_of_secrets())
        except Exception as e:
            raise _traducir(e, self.url) from None

    def guardar(self, nombre: str, valor: str, tipo: str = TIPO_TEXTO) -> None:
        if len(valor.encode()) > TAM_MAX_SECRETO:
            raise ErrorKeyVault(f"«{nombre}» supera {TAM_MAX_SECRETO} bytes.")
        try:
            self._sdk().set_secret(nombre, valor, content_type=tipo)
        except Exception as e:
            raise _traducir(e, self.url) from None


class KeyVaultFalso:
    """Doble en memoria (pruebas y --demo). `error` hace que cada llamada falle con ese mensaje."""

    def __init__(self, secretos: dict[str, str] | None = None, error: str | None = None):
        self.url = None
        self.secretos = dict(secretos or {})
        self.error = error
        self.escrituras: list[tuple[str, str]] = []           # (nombre, tipo): nunca el valor
        self.lecturas: list[str] = []                         # nombres de los secretos leídos

    def para(self, url: str) -> "KeyVaultFalso":
        self.url = url_vault(url)
        return self

    def _quizas_fallar(self):
        if self.error:
            raise ErrorKeyVault(self.error)

    def leer(self, nombre: str) -> str:
        self._quizas_fallar()
        self.lecturas.append(nombre)
        if nombre not in self.secretos:
            raise ErrorKeyVault(f"En el Key Vault {nombre_vault(self.url or '')} falta un secreto. Si es el teléfono o el "
                                "PIN, guárdalos con «Cambiar el teléfono y el PIN».")
        return self.secretos[nombre]

    def existe(self, nombre: str) -> bool:
        self._quizas_fallar()
        return nombre in self.secretos

    def guardar(self, nombre: str, valor: str, tipo: str = TIPO_TEXTO) -> None:
        self._quizas_fallar()
        if len(valor.encode()) > TAM_MAX_SECRETO:
            raise ErrorKeyVault(f"«{nombre}» supera {TAM_MAX_SECRETO} bytes.")
        self.secretos[nombre] = valor
        self.escrituras.append((nombre, tipo))


# Con un doble puesto (lo ponen las pruebas), abrir() lo devuelve en lugar de conectar con Azure, y buscar_key_vault()
# llama a BUSCADOR en lugar de preguntar a Azure.
FALSO: KeyVaultFalso | None = None
BUSCADOR = None
_DEMO: KeyVaultFalso | None = None
_ENCONTRADO: str | None = None
_CERROJO = threading.Lock()


def buscar_key_vault() -> str:
    """La URL del Key Vault del sistema, sin que nadie la escriba. Se busca una vez por arranque."""
    global _ENCONTRADO
    if BUSCADOR is not None:
        return url_vault(BUSCADOR())
    if os.environ.get("TFG_KEY_VAULT", "").strip():
        return url_vault(os.environ["TFG_KEY_VAULT"])
    with _CERROJO:
        if _ENCONTRADO is None:
            _ENCONTRADO = _buscar_en_azure()
        return _ENCONTRADO


def olvidar_key_vault() -> None:
    """Vuelve a buscar el Key Vault la próxima vez (después de un az login, por ejemplo)."""
    global _ENCONTRADO
    with _CERROJO:
        _ENCONTRADO = None


def _buscar_en_azure() -> str:
    """Pregunta a Azure Resource Manager (solo lectura) por los Key Vault kv-tfg2-… del grupo rg-tfg-sistema2."""
    try:
        import requests
        from azure.identity import DefaultAzureCredential

        credencial = DefaultAzureCredential(exclude_interactive_browser_credential=True)
        sesion = requests.Session()
        sesion.headers["Authorization"] = "Bearer " + credencial.get_token(f"{ARM}/.default").token
        r = sesion.get(f"{ARM}/subscriptions?api-version=2022-12-01", timeout=30)
        r.raise_for_status()
        suscripciones = [s["subscriptionId"] for s in r.json().get("value", []) if s.get("state") == "Enabled"]
        encontrados = []
        for s in suscripciones:
            r = sesion.get(f"{ARM}/subscriptions/{s}/resourceGroups/{GRUPO}/providers/Microsoft.KeyVault/vaults"
                           "?api-version=2023-07-01", timeout=30)
            if r.status_code == 404:                       # esa suscripción no tiene el grupo
                continue
            r.raise_for_status()
            encontrados += [v["name"] for v in r.json().get("value", []) if v.get("name", "").startswith(PREFIJO_KV)]
    except ErrorKeyVault:
        raise
    except Exception as e:
        respuesta = getattr(e, "response", None)
        if getattr(respuesta, "status_code", None) == 403:
            raise ErrorKeyVault(f"Tu usuario de Azure no puede ver los recursos del grupo {GRUPO}: hace falta al menos "
                                "el rol «Lector» sobre la suscripción.") from None
        if type(e).__name__ in ("ConnectionError", "Timeout", "ConnectTimeout", "ReadTimeout", "SSLError"):
            raise ErrorKeyVault("No se ha podido llegar a Azure: comprueba la conexión a Internet y que el antivirus no "
                                "intercepta las conexiones con management.azure.com (en Avast, una excepción del Escudo "
                                "web).") from None
        raise _traducir(e, "") from None
    if len(encontrados) == 1:
        return url_vault(encontrados[0])
    if not encontrados:
        raise ErrorKeyVault(f"No encuentro el Key Vault del sistema en tu Azure: se llama {PREFIJO_KV}… y está en el grupo "
                            f"{GRUPO}. Comprueba con «az account show» que has entrado con la cuenta del TFG.")
    raise ErrorKeyVault(f"Hay más de un Key Vault del sistema en tu Azure ({', '.join(sorted(encontrados))}). Pon el "
                        "bueno en la variable TFG_KEY_VAULT antes de arrancar la aplicación.")


def abrir(url: str):
    """Cliente de Key Vault para url (comprobada); con un doble puesto, el doble."""
    url = url_vault(url)
    return FALSO.para(url) if FALSO is not None else KeyVault(url)


def demo() -> KeyVaultFalso:
    """El doble del arranque con --demo: un teléfono y un PIN inventados, nunca Azure."""
    global _DEMO
    if _DEMO is None:
        _DEMO = KeyVaultFalso({SECRETO_TELEFONO: "+34600000000", SECRETO_PIN: "0000"})
    return _DEMO
