"""
Secretos de cada arranque: lee de Key Vault la clave de la API de Claude, la de FRED y el token de Telegram y los deja
en memoria.

Oficina: Infraestructura (root) · Línea: fuera de las líneas
Propietario: root de la VM (tfg-secretos.service, en cada arranque, antes de la rutina)
Cuándo corre: al arrancar la VM (dos veces al día: 22:30 y 07:45)
Lee: /etc/tfg/vm.env (TFG_KEY_VAULT); Key Vault: anthropic-api-key, fred-api-key, telegram-token, telegram-chat
Escribe: /run/tfg-secretos/fo.env (ANTHROPIC_API_KEY y, si está, FRED_API_KEY, para tfg-fo-agentes), lod2.env (la misma clave, para las
  herramientas de la LoD2 que llaman al modelo, que se lanzan a mano) y tg.env (TFG_TELEGRAM_TOKEN y
  TFG_TELEGRAM_CHAT, para las unidades de Telegram). /run es memoria: los secretos nunca se escriben en el disco y
  desaparecen al apagar.

Los archivos son de root y 0600: los lee systemd (que corre como root) al arrancar cada unidad y los pasa al entorno
de ese proceso; los usuarios de las oficinas no pueden leerlos, y cada unidad solo carga el suyo. Rotar una clave =
cambiarla en Key Vault; la VM la toma en su próximo arranque.

La clave de FRED (datos macro del analista de noticias de TradingAgents; gratuita) es opcional: si falta o no tiene su
forma, se avisa y fo.env se escribe sin ella. TradingAgents trata FRED como fuente opcional y sigue sin datos macro;
la clave de Claude nunca depende de ella (27/12/2026).

Uso (root): PYTHONPATH=/srv/tfg/repo /usr/bin/python3 -m maquina_virtual.secretos [--destino /run/tfg-secretos]
Códigos de salida: 0 todos los obligatorios · 3 alguno obligatorio faltó (los que se pudieron se escriben igual) ·
5 configuración.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from maquina_virtual import azure_rest as az

FORMATOS = {
    "anthropic-api-key": re.compile(r"^sk-ant-[A-Za-z0-9_\-]{20,300}$"),
    "telegram-token": re.compile(r"^\d{5,15}:[A-Za-z0-9_\-]{30,60}$"),
    "telegram-chat": re.compile(r"^-?\d{3,20}$"),
    "fred-api-key": re.compile(r"^[a-z0-9]{32}$"),
}
OPCIONALES = {"fred-api-key"}          # si falta, se avisa y el archivo se escribe sin ella
ARCHIVOS = {
    "fo.env": [("ANTHROPIC_API_KEY", "anthropic-api-key"), ("FRED_API_KEY", "fred-api-key")],
    "lod2.env": [("ANTHROPIC_API_KEY", "anthropic-api-key")],
    "tg.env": [("TFG_TELEGRAM_TOKEN", "telegram-token"), ("TFG_TELEGRAM_CHAT", "telegram-chat")],
}


def escribir(ruta: Path, lineas: list[str]) -> None:
    tmp = ruta.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    os.replace(tmp, ruta)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Secretos de Key Vault a /run en cada arranque")
    ap.add_argument("--destino", default="/run/tfg-secretos")
    ap.add_argument("--key-vault", default=os.environ.get("TFG_KEY_VAULT", ""))
    args = ap.parse_args(argv)
    if not args.key_vault.startswith("https://"):
        print("Falta TFG_KEY_VAULT en /etc/tfg/vm.env", file=sys.stderr)
        return 5
    destino = Path(args.destino)
    destino.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(destino, 0o700)
    valores, faltan, avisos = {}, [], []
    for nombre, formato in FORMATOS.items():
        lista = avisos if nombre in OPCIONALES else faltan
        try:
            v = az.secreto(args.key_vault, nombre).strip()
        except az.ErrorAzure as exc:
            lista.append(f"{nombre} ({exc})")
            continue
        if not formato.match(v):
            lista.append(f"{nombre} (formato inesperado; no se usa)")
            continue
        valores[nombre] = v
    for archivo, pares in ARCHIVOS.items():
        if all(s in valores for _, s in pares if s not in OPCIONALES):
            escribir(destino / archivo, [f"{var}={valores[s]}" for var, s in pares if s in valores])
            print(f"{destino / archivo}: listo")
        else:
            (destino / archivo).unlink(missing_ok=True)
    for f in faltan:
        print(f"Falta: {f}", file=sys.stderr)
    for a in avisos:
        print(f"Aviso: falta {a}; se sigue sin ella", file=sys.stderr)
    return 3 if faltan else 0


if __name__ == "__main__":
    sys.exit(main())
