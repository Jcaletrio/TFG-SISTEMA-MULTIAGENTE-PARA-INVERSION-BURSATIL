#!/bin/bash
# =====================================================================================================================
# crear_recursos.sh — Crea en Azure todo lo del Sistema 2 del TFG, en un grupo de recursos propio (nada del Sistema 1).
#
# Dónde se ejecuta: en Azure Cloud Shell (Bash) de portal.azure.com, con tu cuenta personal de Azure, dentro de la
# carpeta maquina_virtual/azure del repositorio (súbelo a Cloud Shell o clónalo allí). Cloud Shell ya trae la CLI de
# Azure y no cuesta nada más que unos céntimos de su almacenamiento.
#
# Qué crea (todo en el grupo GRUPO, región REGION):
#   1. Key Vault con permisos RBAC: secretos anthropic-api-key, fred-api-key (opcional: datos macro de FRED),
#      telegram-token, telegram-chat y tr-sesion (la VM solo puede leer estos cinco) y tr-telefono y tr-pin (solo tú). Se crean con el valor «pendiente»: los rellenas tú
#      después (punto 3 de la guía), así ningún secreto pasa por este script ni por el historial de Cloud Shell.
#   2. Cuenta de almacenamiento (LRS, sin acceso público, TLS 1.2, versiones de blobs 90 días) con tres contenedores:
#      respaldo (copia de la VM; tú no tienes rol de lectura: en sombra durante enero), obsidian (tus notas, que
#      descargas en solo lectura) y diario (tu diario, que subes tú y la VM solo lee). El registro de Key Vault
#      (AuditEvent) también va aquí, para la auditoría (LoD3).
#   3. Máquina virtual Standard_B2ls_v2 (2 vCPU, 4 GiB) con Ubuntu 24.04, disco StandardSSD de 32 GiB, IP pública
#      estática Standard, SSH solo desde tu IP, arranque seguro (Trusted Launch) e identidad administrada.
#   4. Roles mínimos de la identidad de la VM: leer esos cinco secretos, escribir en respaldo y obsidian, leer diario y
#      leer el coste del grupo (Cost Management Reader).
#   5. Cinco Logic Apps (horario: 22:30–23:30 de lunes a viernes, 07:30–08:30 de martes a sábado y el día 1 de 09:00 a
#      13:30) con un rol propio que solo puede leer, encender y desasignar esta VM.
#   6. Presupuesto del grupo (12 € al mes) con aviso por correo al 80 % del gasto real y al 100 % del previsto.
#
# Uso:
#   bash crear_recursos.sh --mi-ip 203.0.113.5 --clave-ssh "ssh-ed25519 AAAA... javier@portatil" --correo tu@correo
# Opciones: --region (spaincentral) --grupo (rg-tfg-sistema2) --vm (vm-tfg2) --usuario (javier) --suscripcion (la activa)
# Es idempotente: si algo falla a mitad, corrige y vuelve a lanzarlo (los nombres aleatorios se guardan en .nombres).
# =====================================================================================================================
set -euo pipefail

REGION=spaincentral
GRUPO=rg-tfg-sistema2
VM=vm-tfg2
USUARIO=javier
SUSCRIPCION=""
MI_IP=""
CLAVE_SSH=""
CORREO=""
TAMANO=Standard_B2ls_v2
while [ $# -gt 0 ]; do
    case "$1" in
        --region) REGION="$2"; shift 2 ;;
        --grupo) GRUPO="$2"; shift 2 ;;
        --vm) VM="$2"; shift 2 ;;
        --usuario) USUARIO="$2"; shift 2 ;;
        --suscripcion) SUSCRIPCION="$2"; shift 2 ;;
        --mi-ip) MI_IP="$2"; shift 2 ;;
        --clave-ssh) CLAVE_SSH="$2"; shift 2 ;;
        --correo) CORREO="$2"; shift 2 ;;
        --tamano) TAMANO="$2"; shift 2 ;;
        -h|--help) sed -n '2,32p' "$0"; exit 0 ;;
        *) echo "Opción desconocida: $1" >&2; exit 2 ;;
    esac
done
[[ "$MI_IP" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || { echo "Falta --mi-ip (tu IP pública; búscala en tu portátil: curl ifconfig.me)" >&2; exit 2; }
[[ "$CLAVE_SSH" == ssh-ed25519\ * || "$CLAVE_SSH" == ssh-rsa\ * ]] || { echo "Falta --clave-ssh (contenido de tu ~/.ssh/id_ed25519.pub)" >&2; exit 2; }
[[ "$CORREO" == *@* ]] || { echo "Falta --correo (para los avisos del presupuesto)" >&2; exit 2; }
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
paso() { printf '\n== %s\n' "$*"; }
reintentar() {   # los roles recién asignados tardan en propagarse
    local n=0; until "$@"; do n=$((n + 1)); [ $n -ge 12 ] && return 1; echo "  (esperando a que se propaguen los permisos…)"; sleep 15; done
}

[ -n "$SUSCRIPCION" ] && az account set --subscription "$SUSCRIPCION"
SUSCRIPCION=$(az account show --query id -o tsv)
YO=$(az ad signed-in-user show --query id -o tsv)
echo "Suscripción $SUSCRIPCION · usuario $(az account show --query user.name -o tsv)"
NOMBRES="$AQUI/.nombres"
# shellcheck disable=SC1090
if [ -f "$NOMBRES" ]; then . "$NOMBRES"; else
    # 3 bytes aleatorios en hexadecimal (6 caracteres a-f0-9). No usar «tr </dev/urandom | head»: con pipefail, tr
    # muere por SIGPIPE (código 141) y set -e corta el script sin mensaje (pasó el 27/12/2026 en Cloud Shell).
    SUFIJO=$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')
    KV="kv-tfg2-$SUFIJO"; ST="sttfg2$SUFIJO"
    printf 'KV=%s\nST=%s\n' "$KV" "$ST" > "$NOMBRES"
fi

paso "0. Proveedores de recursos"
for p in Microsoft.Compute Microsoft.Network Microsoft.Storage Microsoft.KeyVault Microsoft.Logic Microsoft.CostManagement Microsoft.Consumption Microsoft.Insights; do
    az provider register --namespace "$p" --only-show-errors >/dev/null
done

paso "1. Grupo de recursos $GRUPO en $REGION"
az group create -n "$GRUPO" -l "$REGION" --tags sistema=tfg-sistema2 -o none
RG_ID="/subscriptions/$SUSCRIPCION/resourceGroups/$GRUPO"

paso "2. Key Vault $KV (RBAC) y secretos con valor «pendiente»"
az keyvault show -n "$KV" -o none 2>/dev/null || \
    az keyvault create -n "$KV" -g "$GRUPO" -l "$REGION" --enable-rbac-authorization true --retention-days 7 -o none
KV_ID=$(az keyvault show -n "$KV" --query id -o tsv)
az role assignment create --assignee-object-id "$YO" --assignee-principal-type User \
    --role "Key Vault Secrets Officer" --scope "$KV_ID" -o none 2>/dev/null || true
for s in anthropic-api-key fred-api-key telegram-token telegram-chat tr-sesion tr-telefono tr-pin; do
    reintentar bash -c "az keyvault secret show --vault-name '$KV' -n '$s' -o none 2>/dev/null || \
                         az keyvault secret set --vault-name '$KV' -n '$s' --value pendiente -o none"
done

paso "3. Cuenta de almacenamiento $ST y contenedores"
az storage account show -n "$ST" -g "$GRUPO" -o none 2>/dev/null || \
    az storage account create -n "$ST" -g "$GRUPO" -l "$REGION" --sku Standard_LRS --kind StorageV2 \
        --min-tls-version TLS1_2 --allow-blob-public-access false --https-only true -o none
ST_ID=$(az storage account show -n "$ST" -g "$GRUPO" --query id -o tsv)
az storage account blob-service-properties update --account-name "$ST" -g "$GRUPO" --enable-versioning true -o none
az storage account management-policy create --account-name "$ST" -g "$GRUPO" \
    --policy "@$AQUI/politica_versiones.json" -o none
for c in respaldo obsidian diario; do
    # Por el plano de administración (ARM): no usa las claves de la cuenta y es repetible. Con «storage container
    # create --auth-mode key» la CLI no encontraba la cuenta al buscar su clave (27/12/2026, Cloud Shell y portátil).
    az storage container-rm create --storage-account "$ST" -g "$GRUPO" -n "$c" -o none
done
az role assignment create --assignee-object-id "$YO" --assignee-principal-type User \
    --role "Storage Blob Data Contributor" --scope "$ST_ID/blobServices/default/containers/diario" -o none 2>/dev/null || true
az role assignment create --assignee-object-id "$YO" --assignee-principal-type User \
    --role "Storage Blob Data Reader" --scope "$ST_ID/blobServices/default/containers/obsidian" -o none 2>/dev/null || true
az monitor diagnostic-settings create --name kv-auditoria --resource "$KV_ID" --storage-account "$ST_ID" \
    --logs '[{"category":"AuditEvent","enabled":true}]' -o none 2>/dev/null || echo "  (el registro de Key Vault ya estaba configurado)"

paso "4. Red, SSH solo desde $MI_IP y máquina virtual $VM ($TAMANO)"
az network nsg show -g "$GRUPO" -n "nsg-$VM" -o none 2>/dev/null || az network nsg create -g "$GRUPO" -n "nsg-$VM" -o none
az network nsg rule create -g "$GRUPO" --nsg-name "nsg-$VM" -n ssh-desde-mi-ip --priority 100 --access Allow \
    --protocol Tcp --direction Inbound --source-address-prefixes "$MI_IP/32" --destination-port-ranges 22 -o none
if ! az vm show -g "$GRUPO" -n "$VM" -o none 2>/dev/null; then
    az vm create -g "$GRUPO" -n "$VM" -l "$REGION" --image Ubuntu2404 --size "$TAMANO" \
        --admin-username "$USUARIO" --ssh-key-values "$CLAVE_SSH" --authentication-type ssh \
        --assign-identity "[system]" --public-ip-sku Standard --public-ip-address-allocation static \
        --nsg "nsg-$VM" --os-disk-size-gb 32 --storage-sku StandardSSD_LRS \
        --os-disk-delete-option Delete --nic-delete-option Delete \
        --security-type TrustedLaunch --enable-secure-boot true --enable-vtpm true \
        --custom-data "$AQUI/cloud-init.yaml" -o none
fi
VM_ID=$(az vm show -g "$GRUPO" -n "$VM" --query id -o tsv)
VM_MI=$(az vm show -g "$GRUPO" -n "$VM" --query identity.principalId -o tsv)
IP=$(az vm show -d -g "$GRUPO" -n "$VM" --query publicIps -o tsv)

paso "5. Roles mínimos de la identidad de la VM"
asignar() { az role assignment create --assignee-object-id "$VM_MI" --assignee-principal-type ServicePrincipal \
                --role "$1" --scope "$2" -o none 2>/dev/null || true; }
for s in anthropic-api-key fred-api-key telegram-token telegram-chat tr-sesion; do
    asignar "Key Vault Secrets User" "$KV_ID/secrets/$s"          # tr-telefono y tr-pin, no
done
asignar "Storage Blob Data Contributor" "$ST_ID/blobServices/default/containers/respaldo"
asignar "Storage Blob Data Contributor" "$ST_ID/blobServices/default/containers/obsidian"
asignar "Storage Blob Data Reader" "$ST_ID/blobServices/default/containers/diario"
asignar "Cost Management Reader" "$RG_ID"

paso "6. Horario: rol propio y cinco Logic Apps"
sed "s#SUSCRIPCION#$SUSCRIPCION#; s#GRUPO#$GRUPO#" "$AQUI/rol.json" > /tmp/rol_tfg2.json
ROL="TFG Sistema 2 - encender y apagar la VM"
az role definition list --custom-role-only true --name "$ROL" --query "[0].id" -o tsv | grep -q . || \
    az role definition create --role-definition @/tmp/rol_tfg2.json -o none
salida=$(az deployment group create -g "$GRUPO" -n horario-tfg2 --template-file "$AQUI/logic_apps.json" \
         --parameters vm="$VM" --query properties.outputs -o json)
for principal in $(echo "$salida" | python3 -c 'import json,sys; print(" ".join(v["value"] for v in json.load(sys.stdin).values()))'); do
    reintentar az role assignment create --assignee-object-id "$principal" --assignee-principal-type ServicePrincipal \
        --role "$ROL" --scope "$VM_ID" -o none
done

paso "7. Presupuesto del grupo: 12 € al mes, avisos al 80 % real y al 100 % previsto"
sed "s#CORREO#$CORREO#g; s#INICIO#$(date -u +%Y-%m-01)T00:00:00Z#" "$AQUI/presupuesto.json" > /tmp/presupuesto_tfg2.json
az rest --method put --uri "https://management.azure.com$RG_ID/providers/Microsoft.Consumption/budgets/tfg-sistema2?api-version=2023-05-01" \
    --body @/tmp/presupuesto_tfg2.json -o none

paso "Hecho"
cat <<EOF
IP pública de la VM: $IP           (SSH: ssh $USUARIO@$IP)
Key Vault:            https://$KV.vault.azure.net
Almacenamiento:       $ST

Copia esto en /etc/tfg/vm.env de la VM (punto 4 de la guía):
TFG_KEY_VAULT=https://$KV.vault.azure.net
TFG_STORAGE=$ST
TFG_SUSCRIPCION=$SUSCRIPCION
TFG_GRUPO=$GRUPO
TFG_PRESUPUESTO_EUR=12
TFG_HUMANO=$USUARIO
TFG_ULTIMO_DIA_AGENTES=2027-01-29
y en /etc/tfg/bo.env:  TFG_KEY_VAULT=https://$KV.vault.azure.net

Siguiente: rellena los secretos desde tu portátil (no aquí), como dice el punto 3 de la guía.
Las Logic Apps ya están activas: la VM se apagará a las 08:30 y a las 23:30. Mientras instalas, desactiva
«la-tfg2-apagar» (portal > Logic Apps > Desactivar) y vuelve a activarla al terminar.
EOF
