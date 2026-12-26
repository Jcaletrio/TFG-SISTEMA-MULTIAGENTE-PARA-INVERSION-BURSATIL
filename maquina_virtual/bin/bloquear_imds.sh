#!/bin/bash
# Solo tfg-bo (trade_republic/tr_lectura.py) y root (secretos de cada arranque, diario, copia de seguridad y gasto de
# Azure) pueden pedir tokens a la identidad administrada de la VM, que es la que abre Key Vault y Blob. Ningún proceso
# de los agentes (tfg-fo), del Middle Office, de la validación, de Telegram (tfg-tg) ni de n8n puede leer la sesión de
# Trade Republic ni la clave de la API, aunque lo intentara. Lo aplica tfg-imds.service en cada arranque.
set -euo pipefail
IMDS=169.254.169.254
for regla in "-m owner --uid-owner 0 -j ACCEPT" "-m owner --uid-owner tfg-bo -j ACCEPT" "-j REJECT"; do
    # shellcheck disable=SC2086
    iptables -C OUTPUT -d "$IMDS" $regla 2>/dev/null || iptables -A OUTPUT -d "$IMDS" $regla
done
echo "IMDS ($IMDS) restringido a root y tfg-bo"
