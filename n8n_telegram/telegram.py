"""
Envío por Telegram (Bot API) de mensajes y documentos, sin dependencias y sin dejar el token en ninguna salida.

Oficina: Mensajería (infraestructura) · Línea: fuera de las líneas; solo transporta lo que ya es visible para el humano
Propietario: usuario tfg-tg de la VM
Cuándo corre: lo importan pdf_diario.py (ventana de noche) y avisos.py (las dos ventanas)
Lee: TFG_TELEGRAM_TOKEN y TFG_TELEGRAM_CHAT del entorno del proceso (los pone systemd desde
  /run/tfg-secretos/tg.env, que genera root en cada arranque a partir de Key Vault)
Escribe: nada en disco; los errores se imprimen con el token tapado

Por qué así y no con n8n (decisión de Javier del 24/12/2026, opción B): un temporizador de systemd lanza la rutina y
este módulo envía el PDF y los avisos. Menos piezas, nada expuesto a Internet (Telegram solo recibe peticiones
salientes) y ningún secreto en un flujo de n8n.

Reglas:
  · Texto plano (sin parse_mode): un texto que viniera de un modelo no puede inyectar formato ni enlaces.
  · Mensajes de más de 4.096 caracteres se parten por líneas.
  · Tres intentos con espera creciente; respeta «retry_after» si Telegram lo pide (código 429).
  · El token nunca se imprime: los mensajes de error lo sustituyen por «<token>».
  · TFG_TELEGRAM_API permite apuntar a un servidor falso en las pruebas (por defecto, https://api.telegram.org).

Uso (con el entorno cargado):
  python -m n8n_telegram.telegram mensaje "texto"
  python -m n8n_telegram.telegram documento /ruta/al.pdf --titulo "Recomendaciones del 12/01"
Códigos de salida: 0 enviado · 2 falta configuración · 4 Telegram no lo aceptó o no hubo red.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

LIMITE_TEXTO = 4096
INTENTOS = 3
TIEMPO = 60


class ErrorTelegram(RuntimeError):
    pass


def configuracion() -> tuple[str, str, str]:
    token = os.environ.get("TFG_TELEGRAM_TOKEN", "").strip()
    chat = os.environ.get("TFG_TELEGRAM_CHAT", "").strip()
    base = os.environ.get("TFG_TELEGRAM_API", "https://api.telegram.org").rstrip("/")
    if not token or not chat:
        raise ErrorTelegram("faltan TFG_TELEGRAM_TOKEN o TFG_TELEGRAM_CHAT en el entorno")
    if not base.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        raise ErrorTelegram("TFG_TELEGRAM_API debe ser https (o local en las pruebas)")
    return token, chat, base


def _tapar(texto: str, token: str) -> str:
    return texto.replace(token, "<token>") if token else texto


def partir(texto: str, limite: int = LIMITE_TEXTO) -> list[str]:
    """Parte un texto en trozos de como mucho «limite» caracteres, por líneas cuando se puede."""
    trozos, actual = [], ""
    for linea in texto.splitlines(keepends=True):
        while len(linea) > limite:
            if actual:
                trozos.append(actual)
                actual = ""
            trozos.append(linea[:limite])
            linea = linea[limite:]
        if len(actual) + len(linea) > limite:
            trozos.append(actual)
            actual = ""
        actual += linea
    if actual.strip():
        trozos.append(actual)
    return [t.rstrip("\n") for t in trozos] or [""]


def _peticion(metodo: str, cuerpo: bytes, tipo: str) -> dict:
    token, _chat, base = configuracion()
    url = f"{base}/bot{token}/{metodo}"
    ultimo = ""
    for intento in range(1, INTENTOS + 1):
        req = urllib.request.Request(url, data=cuerpo, method="POST", headers={"Content-Type": tipo})
        try:
            with urllib.request.urlopen(req, timeout=TIEMPO) as r:
                datos = json.loads(r.read().decode("utf-8"))
            if datos.get("ok"):
                return datos
            ultimo = f"Telegram respondió ok=false: {datos.get('description', '')}"
        except urllib.error.HTTPError as exc:
            try:
                datos = json.loads(exc.read().decode("utf-8"))
            except (ValueError, OSError):
                datos = {}
            espera = (datos.get("parameters") or {}).get("retry_after")
            ultimo = f"HTTP {exc.code}: {datos.get('description', exc.reason)}"
            if exc.code == 429 and espera and intento < INTENTOS:
                time.sleep(min(float(espera), 60))
                continue
            if 400 <= exc.code < 500 and exc.code != 429:
                break                                   # no tiene arreglo repitiendo (chat o token mal)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            ultimo = f"{type(exc).__name__}: {getattr(exc, 'reason', exc)}"
        if intento < INTENTOS:
            time.sleep(2 ** intento)
    raise ErrorTelegram(_tapar(f"{metodo}: {ultimo}", token))


def enviar_mensaje(texto: str) -> int:
    """Envía un texto (partido si hace falta). Devuelve cuántos mensajes salieron."""
    _token, chat, _base = configuracion()
    n = 0
    for trozo in partir(texto):
        cuerpo = json.dumps({"chat_id": chat, "text": trozo, "disable_web_page_preview": True}).encode("utf-8")
        _peticion("sendMessage", cuerpo, "application/json")
        n += 1
    return n


def enviar_documento(ruta: Path, titulo: str = "") -> None:
    """Envía un archivo (el PDF del día) como documento, con un pie de texto plano."""
    _token, chat, _base = configuracion()
    ruta = Path(ruta)
    limite = uuid.uuid4().hex
    partes = []
    for nombre, valor in (("chat_id", chat), ("caption", titulo[:1024])):
        partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{nombre}"\r\n\r\n{valor}\r\n'.encode())
    nombre_archivo = ruta.name.replace('"', "")
    partes.append((f'--{limite}\r\nContent-Disposition: form-data; name="document"; filename="{nombre_archivo}"\r\n'
                   "Content-Type: application/pdf\r\n\r\n").encode() + ruta.read_bytes() + b"\r\n")
    partes.append(f"--{limite}--\r\n".encode())
    _peticion("sendDocument", b"".join(partes), f"multipart/form-data; boundary={limite}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Envío por Telegram (texto plano o documento)")
    sub = ap.add_subparsers(dest="orden", required=True)
    m = sub.add_parser("mensaje")
    m.add_argument("texto")
    d = sub.add_parser("documento")
    d.add_argument("ruta")
    d.add_argument("--titulo", default="")
    args = ap.parse_args(argv)
    try:
        if args.orden == "mensaje":
            enviar_mensaje(args.texto)
        else:
            enviar_documento(Path(args.ruta), args.titulo)
    except ErrorTelegram as exc:
        print(f"No se pudo enviar: {exc}", file=sys.stderr)
        return 2 if "faltan" in str(exc) else 4
    print("Enviado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
