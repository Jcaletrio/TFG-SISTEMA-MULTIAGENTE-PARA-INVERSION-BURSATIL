"""
Ayuda para la puesta en marcha: averigua el identificador de tu chat con el bot y manda un mensaje de prueba.

Oficina: Mensajería (infraestructura) · Línea: fuera de las líneas
Propietario: el humano, en su portátil, una sola vez (antes de guardar el token y el chat en Key Vault)
Cuándo corre: al crear el bot (punto 6 de la guía de infraestructura)
Lee: el token del bot, que pide sin mostrarlo (getpass); nunca lo guarda
Escribe: nada; imprime los chats que han escrito al bot (identificador, tipo y nombre)

Pasos: crea el bot con @BotFather (/newbot), escríbele «hola» desde tu Telegram y ejecuta:
  python -m n8n_telegram.chat_telegram            (lista los chats)
  python -m n8n_telegram.chat_telegram --prueba 123456789   (manda «Sistema 2: prueba» a ese chat)
Después guarda los dos valores en Key Vault (telegram-token y telegram-chat), como dice la guía.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import urllib.request


def _get(token: str, metodo: str) -> dict:
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/{metodo}", timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Identificador del chat con tu bot de Telegram")
    ap.add_argument("--prueba", help="identificador del chat al que mandar un mensaje de prueba")
    args = ap.parse_args(argv)
    token = getpass.getpass("Token del bot (no se muestra): ").strip()
    if not token or ":" not in token:
        print("Eso no parece un token de BotFather (número:letras).", file=sys.stderr)
        return 2
    try:
        if args.prueba:
            os.environ["TFG_TELEGRAM_TOKEN"], os.environ["TFG_TELEGRAM_CHAT"] = token, args.prueba
            from n8n_telegram import telegram
            telegram.enviar_mensaje("Sistema 2: prueba. Si lees esto, el bot y el chat están bien.")
            print("Mensaje de prueba enviado.")
            return 0
        datos = _get(token, "getUpdates")
    except Exception as exc:                                    # noqa: BLE001 — se informa sin el token
        print(f"Telegram no respondió bien: {type(exc).__name__}: {str(exc).replace(token, '<token>')}",
              file=sys.stderr)
        return 4
    chats = {}
    for u in datos.get("result", []):
        msg = u.get("message") or u.get("channel_post") or {}
        c = msg.get("chat") or {}
        if c.get("id") is not None:
            chats[c["id"]] = (c.get("type", ""), c.get("username") or c.get("title") or c.get("first_name") or "")
    if not chats:
        print("Nadie ha escrito todavía al bot. Escríbele «hola» desde tu Telegram y vuelve a ejecutarlo.")
        return 0
    for i, (tipo, nombre) in chats.items():
        print(f"chat {i}  ({tipo}, {nombre})")
    print("Usa el identificador de tu chat privado como telegram-chat.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
