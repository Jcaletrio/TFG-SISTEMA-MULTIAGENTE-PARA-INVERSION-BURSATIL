"""Sello de tiempo de OpenTimestamps para uno o más archivos (los mismos pasos que `ots stamp` del cliente oficial).

Uso:  python sellar_ots.py <archivo> [<archivo> ...]          escribe <archivo>.ots
      python sellar_ots.py --info <archivo>.ots                 enseña el árbol del .ots (como `ots info`)

Con la librería oficial `opentimestamps` 0.5.0 (revisada): a cada archivo se le calcula el SHA-256, se le añade un
número aleatorio de 16 bytes (para que el .ots de un archivo no delate la huella de los demás), se hace un árbol de
Merkle con todos y solo la raíz se manda a los cuatro calendarios públicos por defecto. Hacen falta al menos dos
respuestas. Ningún archivo ni ninguna huella sin mezclar sale del ordenador.
"""
import os
import sys
import threading
from queue import Empty, Queue

from opentimestamps.calendar import RemoteCalendar
from opentimestamps.core.op import OpAppend, OpSHA256
from opentimestamps.core.serialize import StreamDeserializationContext, StreamSerializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile, Timestamp, make_merkle_tree

CALENDARIOS = ["https://a.pool.opentimestamps.org", "https://b.pool.opentimestamps.org",
               "https://a.pool.eternitywall.com", "https://ots.btc.catallaxy.com"]
MINIMO = 2
ESPERA = 20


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


def info(ruta_ots: str) -> None:
    with open(ruta_ots, "rb") as fd:
        sello = DetachedTimestampFile.deserialize(StreamDeserializationContext(fd))
    print(f"Archivo con SHA-256 {sello.file_digest.hex()}")
    print(sello.timestamp.str_tree())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--info"]:
        info(sys.argv[2])
    else:
        sellar(sys.argv[1:])
