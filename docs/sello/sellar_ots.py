"""Sello de tiempo de OpenTimestamps para uno o más archivos (los mismos pasos que `ots stamp` del cliente oficial).

Uso:  python sellar_ots.py <archivo> [<archivo> ...]          escribe <archivo>.ots
      python sellar_ots.py --info <archivo>.ots                 enseña el árbol del .ots (como `ots info`)
      python sellar_ots.py --upgrade <archivo>.ots [...]        añade la confirmación en bitcoin (como `ots upgrade`)
      python sellar_ots.py --verificar <archivo> [...]          comprueba el .ots contra el archivo y la cadena de
                                                                bloques (como `ots verify`, sin nodo propio)

Con la librería oficial `opentimestamps` 0.5.0 (revisada): a cada archivo se le calcula el SHA-256, se le añade un
número aleatorio de 16 bytes (para que el .ots de un archivo no delate la huella de los demás), se hace un árbol de
Merkle con todos y solo la raíz se manda a los cuatro calendarios públicos por defecto. Hacen falta al menos dos
respuestas. Ningún archivo ni ninguna huella sin mezclar sale del ordenador.

--upgrade pide a cada calendario (solo a los de la lista blanca del cliente oficial) el camino desde su compromiso
hasta el bloque de bitcoin y lo une al .ots. --verificar recalcula el SHA-256 del archivo, sigue el árbol hasta cada
confirmación en bitcoin y compara el resultado con la raíz de Merkle de la cabecera de ese bloque, que pide a dos
exploradores públicos (solo se les manda la altura del bloque).
"""
import fnmatch
import json
import os
import sys
import threading
import urllib.request
from datetime import datetime, timezone
from queue import Empty, Queue
from urllib.parse import urlparse

from opentimestamps.calendar import CommitmentNotFoundError, RemoteCalendar
from opentimestamps.core.notary import BitcoinBlockHeaderAttestation, PendingAttestation
from opentimestamps.core.op import OpAppend, OpSHA256
from opentimestamps.core.serialize import StreamDeserializationContext, StreamSerializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile, Timestamp, make_merkle_tree

CALENDARIOS = ["https://a.pool.opentimestamps.org", "https://b.pool.opentimestamps.org",
               "https://a.pool.eternitywall.com", "https://ots.btc.catallaxy.com"]
MINIMO = 2
ESPERA = 20
# La misma lista blanca que el cliente oficial: solo se consulta a calendarios conocidos.
LISTA_BLANCA = ["*.calendar.opentimestamps.org", "*.calendar.eternitywall.com", "*.calendar.catallaxy.com"]
EXPLORADORES = ["https://blockstream.info/api", "https://mempool.space/api"]


def sellar(rutas: list[str]) -> None:
    sellos, raices = [], []
    for ruta in rutas:
        if os.path.exists(ruta + ".ots"):
            raise SystemExit(f"ya existe {ruta}.ots")
        with open(ruta, "rb") as fd:
            sello = DetachedTimestampFile.from_fd(OpSHA256(), fd)
        con_nonce = sello.timestamp.ops.add(OpAppend(os.urandom(16)))
        raices.append(con_nonce.ops.add(OpSHA256()))
        sellos.append((ruta, sello))
    punta = make_merkle_tree(raices)

    q: Queue = Queue()

    def enviar(url):
        try:
            q.put((url, RemoteCalendar(url).submit(punta.msg, timeout=ESPERA)))
        except Exception as exc:     # noqa: BLE001 — se informa y se sigue con los demás calendarios
            q.put((url, exc))

    for url in CALENDARIOS:
        threading.Thread(target=enviar, args=(url,), daemon=True).start()
    unidos = 0
    for _ in CALENDARIOS:
        try:
            url, r = q.get(timeout=ESPERA + 5)
        except Empty:
            break
        if isinstance(r, Timestamp):
            punta.merge(r)
            unidos += 1
            print(f"  {url}: respuesta recibida")
        else:
            print(f"  {url}: sin respuesta ({type(r).__name__})")
    if unidos < MINIMO:
        raise SystemExit(f"solo {unidos} calendarios respondieron (hacen falta {MINIMO}): no se escribe ningún .ots")

    for ruta, sello in sellos:
        with open(ruta + ".ots", "xb") as fd:
            sello.serialize(StreamSerializationContext(fd))
        print(f"{ruta}.ots escrito (SHA-256 del archivo: {sello.file_digest.hex()})")


def leer_ots(ruta_ots: str) -> DetachedTimestampFile:
    with open(ruta_ots, "rb") as fd:
        return DetachedTimestampFile.deserialize(StreamDeserializationContext(fd))


def info(ruta_ots: str) -> None:
    sello = leer_ots(ruta_ots)
    print(f"Archivo con SHA-256 {sello.file_digest.hex()}")
    print(sello.timestamp.str_tree())


def _con_atestaciones(stamp: Timestamp):
    if stamp.attestations:
        yield stamp
    for hijo in stamp.ops.values():
        yield from _con_atestaciones(hijo)


def _en_lista_blanca(url: str) -> bool:
    host = urlparse(url).hostname or ""
    return url.startswith("https://") and any(fnmatch.fnmatch(host, patron) for patron in LISTA_BLANCA)


def _bloques(stamp: Timestamp) -> set[int]:
    return {a.height for _, a in stamp.all_attestations() if isinstance(a, BitcoinBlockHeaderAttestation)}


def upgrade(ruta_ots: str) -> bool:
    """Une al .ots lo que den los calendarios; devuelve True si ya tiene al menos una confirmación en bitcoin."""
    sello = leer_ots(ruta_ots)
    cambiado = False
    for sub in list(_con_atestaciones(sello.timestamp)):
        for at in list(sub.attestations):
            if not isinstance(at, PendingAttestation):
                continue
            if not _en_lista_blanca(at.uri):
                print(f"  {at.uri}: fuera de la lista blanca, no se consulta")
                continue
            try:
                nuevo = RemoteCalendar(at.uri).get_timestamp(sub.msg, timeout=ESPERA)
            except CommitmentNotFoundError:
                print(f"  {at.uri}: todavía sin confirmar en bitcoin")
                continue
            except Exception as exc:  # noqa: BLE001 — se informa y se sigue con los demás calendarios
                print(f"  {at.uri}: sin respuesta ({type(exc).__name__})")
                continue
            antes = _bloques(sub)
            sub.merge(nuevo)
            if _bloques(sub) - antes:
                cambiado = True
                print(f"  {at.uri}: confirmado en el bloque {', '.join(map(str, sorted(_bloques(sub) - antes)))}")
    bloques = _bloques(sello.timestamp)
    if cambiado:
        temporal = ruta_ots + ".nuevo"
        with open(temporal, "wb") as fd:
            sello.serialize(StreamSerializationContext(fd))
        os.replace(temporal, ruta_ots)
        print(f"{ruta_ots} actualizado")
    else:
        print(f"{ruta_ots} sin cambios")
    return bool(bloques)


def _get_json(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ots-verificar"}), timeout=ESPERA) as r:
        texto = r.read().decode()
    return json.loads(texto) if texto.lstrip().startswith(("{", "[")) else texto.strip()


def _cabecera(altura: int) -> dict | None:
    """Raíz de Merkle (en el orden de bytes de la cabecera) y hora del bloque; dos exploradores deben coincidir."""
    vistas = []
    for base in EXPLORADORES:
        try:
            h = _get_json(f"{base}/block-height/{altura}")
            b = _get_json(f"{base}/block/{h}")
            vistas.append({"raiz": bytes.fromhex(b["merkle_root"])[::-1], "hora": b["timestamp"], "hash": h})
        except Exception as exc:  # noqa: BLE001
            print(f"  {base}: sin respuesta para el bloque {altura} ({type(exc).__name__})")
    if not vistas:
        return None
    if any(v["raiz"] != vistas[0]["raiz"] for v in vistas):
        raise SystemExit(f"los exploradores no coinciden en la cabecera del bloque {altura}")
    return vistas[0]


def verificar(ruta: str) -> bool:
    sello = leer_ots(ruta + ".ots")
    with open(ruta, "rb") as fd:
        propio = DetachedTimestampFile.from_fd(OpSHA256(), fd).file_digest
    if propio != sello.file_digest:
        print(f"{ruta}: NO coincide con su .ots (el archivo ha cambiado)")
        return False
    ok = False
    for msg, at in sello.timestamp.all_attestations():
        if not isinstance(at, BitcoinBlockHeaderAttestation):
            continue
        cab = _cabecera(at.height)
        if cab is None:
            print(f"{ruta}: no se pudo leer la cabecera del bloque {at.height}")
        elif msg == cab["raiz"]:
            hora = datetime.fromtimestamp(cab["hora"], timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
            print(f"{ruta}: correcto; existía antes del bloque {at.height} ({hora})")
            ok = True
        else:
            print(f"{ruta}: la confirmación del bloque {at.height} NO cuadra con su cabecera")
            return False
    if not ok:
        print(f"{ruta}: aún sin confirmación en bitcoin (usa --upgrade más tarde)")
    return ok


if __name__ == "__main__":
    orden, resto = sys.argv[1:2], sys.argv[2:]
    if orden == ["--info"]:
        info(resto[0])
    elif orden == ["--upgrade"]:
        completos = [upgrade(r) for r in resto]
        sys.exit(0 if all(completos) else 1)
    elif orden == ["--verificar"]:
        sys.exit(0 if all([verificar(r) for r in resto]) else 1)
    else:
        sellar(sys.argv[1:])
