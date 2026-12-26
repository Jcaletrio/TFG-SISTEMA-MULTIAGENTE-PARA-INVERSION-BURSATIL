#!/bin/bash
# Renueva la sesión de Trade Republic desde tu portátil y la guarda en Azure Key Vault (Sistema 2 del TFG).
# Solo humano: pide confirmar el inicio de sesión en la app de Trade Republic. La VM puede estar apagada.
# Uso, en la carpeta del repositorio:  trade_republic/renovar_sesion.sh https://kv-tfg2.vault.azure.net
set -euo pipefail
KV="${1:?indica la URL de Key Vault, p. ej. https://kv-tfg2.vault.azure.net}"
PY="${PYTHON:-.venv-tr/bin/python}"
[ -x "$PY" ] || { echo "No encuentro $PY. Prepara el entorno: ver trade_republic/LEEME_TRADE_REPUBLIC.md" >&2; exit 5; }
az account show --query user.name -o tsv >/dev/null || { echo "Inicia sesión en Azure primero: az login" >&2; exit 5; }
export PYTHONPATH="$PWD"
"$PY" -m trade_republic.tr_lectura renovar --key-vault "$KV"
"$PY" -m trade_republic.tr_lectura estado --key-vault "$KV" --proxima 07:55 || true
