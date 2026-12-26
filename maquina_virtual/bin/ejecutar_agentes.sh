#!/bin/bash
# Front Office (LoD1) · usuario tfg-fo · lo lanza tfg-fo-agentes.service (rutina de noche, 22:35, lunes a viernes).
# Ejecuta TradingAgents para los 10 valores con el comando diario de los agentes (tfg.lod1_front_office.ejecutar_universo).
# El comando no está aquí (este archivo está sellado): está en /etc/tfg/fo.env (root:tfg-fo, 0640), variable
# TFG_COMANDO_AGENTES. La clave de la API llega en el entorno del proceso desde /run/tfg-secretos/fo.env (Key Vault,
# en memoria) y nunca entra en el contexto de los agentes.
set -euo pipefail
if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
    echo "Falta la clave de la API (tfg-secretos no la dejó en /run/tfg-secretos/fo.env: ¿Key Vault?)" >&2
    exit 11
fi
if [ -z "${TFG_COMANDO_AGENTES:-}" ]; then
    echo "Falta TFG_COMANDO_AGENTES en /etc/tfg/fo.env" >&2
    exit 2
fi
if [ "$(id -un)" != "tfg-fo" ]; then
    echo "Solo lo ejecuta tfg-fo" >&2
    exit 3
fi
cd /srv/tfg/fo
# Gestión del riesgo de modelo: configuración fijada y parada de la segunda línea (equivalente a la «kill
# functionality» del RTS 6 para un sistema sin órdenes). Código 10: no se emiten recomendaciones esta noche.
# Si la comprobación misma falla (otro código), tampoco se lanzan: sin comprobar no hay recomendación (código 11,
# que sí es un fallo de la unidad y llega como aviso por Telegram).
rc=0
/srv/tfg/venv/bin/python -m tfg.lod1_front_office.antes_de_ejecutar \
    --config /srv/tfg/repo/api_key/configuracion_agentes.env \
    --parada /srv/tfg/intercambio/parada/lod2/estado.json \
    --salida /srv/tfg/intercambio/parada/fo/ultima.txt || rc=$?
if [ "$rc" -eq 10 ]; then
    echo "Agentes parados por la gestión del riesgo de modelo (motivo en /srv/tfg/intercambio/parada/fo/ultima.txt)" >&2
    exit 10
elif [ "$rc" -ne 0 ]; then
    echo "La comprobación previa falló (código $rc): no se lanzan los agentes" >&2
    exit 11
fi
exec /bin/bash -c "$TFG_COMANDO_AGENTES"
