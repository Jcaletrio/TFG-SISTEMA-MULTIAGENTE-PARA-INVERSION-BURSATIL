#!/bin/bash
# Copia en tu portátil, en solo lectura, las notas de Obsidian del Sistema 2 (tesis y memoria de los agentes).
# Las descarga del contenedor «obsidian» de la cuenta de almacenamiento (la VM lo actualiza cada noche, en el cierre del día).
# Uso:  maquina_virtual/portatil/copiar_obsidian.sh sttfg2xxxx ["$HOME/Obsidian/TFG Sistema 2"]
set -euo pipefail
CUENTA="${1:?indica la cuenta de almacenamiento (sttfg2...)}"
DESTINO="${2:-$HOME/Obsidian/TFG Sistema 2}"
az account show --query user.name -o tsv >/dev/null || { echo "Inicia sesión en Azure primero: az login" >&2; exit 5; }
mkdir -p "$DESTINO"
chmod -R u+w "$DESTINO"
az storage blob download-batch --auth-mode login --account-name "$CUENTA" --source obsidian \
   --destination "$DESTINO" --overwrite --only-show-errors >/dev/null
find "$DESTINO" -type f -exec chmod a-w {} +
echo "Copiadas $(find "$DESTINO" -type f | wc -l) notas en $DESTINO (solo lectura)."
