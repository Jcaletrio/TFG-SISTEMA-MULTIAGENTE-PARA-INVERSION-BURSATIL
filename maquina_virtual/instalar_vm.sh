#!/bin/bash
# =====================================================================================================================
# instalar_vm.sh — Separación técnica de oficinas y líneas de defensa en la VM del Sistema 2 (Azure, Ubuntu 24.04).
#
# Oficina: todas (lo ejecuta root una vez, antes del 27/12/2026) · Línea: la revisa la LoD2 y la verifica la LoD3
# Lee: este repositorio, la copia de TradingAgents con el parche · Escribe: /srv/tfg, /etc/tfg, /etc/systemd/system
#
# Qué hace (es idempotente: se puede repetir):
#   1. Un usuario de sistema por oficina, sin shell: tfg-fo, tfg-bo, tfg-mo, tfg-lod2, tfg-lod3; y tfg-tg, que solo
#      envía el PDF y los avisos por Telegram. Se mantiene el usuario n8n con sus permisos de lectura (decisión de
#      Javier, 22/12/2026), aunque n8n ya no lanza la rutina (24/12/2026: la lanza un temporizador de systemd).
#   2. /srv/tfg con una carpeta por oficina y listas de control de acceso (ACL, también por defecto para lo que se
#      cree después): cada oficina escribe solo en la suya y lee solo lo que necesita. El Middle Office, la
#      validación y la auditoría no son legibles ni por los agentes, ni por Telegram (tfg-tg), ni por n8n, ni por el
#      humano sin sudo (en sombra).
#   3. Código y TradingAgents en /srv/tfg/repo y /srv/tfg/tradingagents, de root y de solo lectura para todos.
#   4. Tres entornos de Python: /srv/tfg/venv (común, sin pytr), /srv/tfg/venv-ta (TradingAgents con el parche y sus
#      dependencias fijadas en entorno/restricciones_ta.txt, sin pytr; lo usa tfg-fo) y /srv/tfg/venv-bo (con pytr
#      fijado por su hash y Key Vault), que solo puede leer tfg-bo.
#   5. Unidades systemd endurecidas (User=, ProtectSystem=strict, ReadWritePaths solo la carpeta de la oficina,
#      NoNewPrivileges, PrivateTmp, ProtectHome, sin capacidades), la rutina de las dos ventanas (tfg-rutina.timer) y
#      los secretos de cada arranque, de Key Vault a /run (tfg-secretos).
#   6. Solo root y tfg-bo pueden pedir tokens a la identidad administrada de la VM (Key Vault, Blob, coste).
#   7. --comprobar: matriz de permisos esperada, probada con cada usuario (sudo -u … test).
#
# Uso (como root, en la VM, con el repositorio en /home/<tu_usuario>/TFG_sistema_multiagente):
#   sudo maquina_virtual/instalar_vm.sh --tradingagents /ruta/TradingAgents --humano javier [--endurecer-ssh]
#   sudo maquina_virtual/instalar_vm.sh --comprobar --humano javier
# Opciones para probar sin VM: --sin-systemd (no instala unidades ni IMDS), --sin-red (no instala paquetes de Python).
# =====================================================================================================================
set -euo pipefail

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ORIGEN="$(dirname "$AQUI")"
RAIZ=/srv/tfg
TA_ORIGEN=""
HUMANO="${SUDO_USER:-}"
N8N=n8n
SIN_SYSTEMD=0
SIN_RED=0
ENDURECER_SSH=0
SOLO_COMPROBAR=0
OFICINAS=(tfg-fo tfg-bo tfg-mo tfg-lod2 tfg-lod3 tfg-tg)

while [ $# -gt 0 ]; do
    case "$1" in
        --tradingagents) TA_ORIGEN="$2"; shift 2 ;;
        --humano) HUMANO="$2"; shift 2 ;;
        --n8n) N8N="$2"; shift 2 ;;
        --repo) REPO_ORIGEN="$2"; shift 2 ;;
        --sin-systemd) SIN_SYSTEMD=1; shift ;;
        --sin-red) SIN_RED=1; shift ;;
        --endurecer-ssh) ENDURECER_SSH=1; shift ;;
        --comprobar) SOLO_COMPROBAR=1; shift ;;
        -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
        *) echo "Opción desconocida: $1" >&2; exit 2 ;;
    esac
done

[ "$(id -u)" -eq 0 ] || { echo "Ejecuta como root (sudo)." >&2; exit 1; }
paso() { printf '\n== %s\n' "$*"; }

# ---------------------------------------------------------------------------------------------------------------------
comprobar() {
    paso "Matriz de permisos (cada fila se prueba con el usuario que corresponde)"
    local fallos=0
    probar() {  # usuario operacion(r|w) ruta esperado(si|no) motivo
        local u="$1" op="$2" ruta="$3" esp="$4" motivo="$5" res
        if [ "$op" = r ]; then
            if sudo -u "$u" test -r "$ruta" -a \( ! -d "$ruta" -o -x "$ruta" \); then res=si; else res=no; fi
        else
            if sudo -u "$u" test -w "$ruta"; then res=si; else res=no; fi
        fi
        if [ "$res" = "$esp" ]; then printf '  OK     %-9s %s %-45s %s\n' "$u" "$op" "$ruta" "$motivo"
        else printf '  FALLA  %-9s %s %-45s %s (es «%s», se esperaba «%s»)\n' "$u" "$op" "$ruta" "$motivo" "$res" "$esp"
             fallos=$((fallos + 1)); fi
    }
    # archivos de prueba creados por cada dueño, para comprobar que las ACL por defecto se heredan
    sudo -u tfg-fo sh -c "mkdir -p $RAIZ/fo/.tradingagents/logs && echo '{}' > $RAIZ/fo/.tradingagents/logs/_prueba.json"
    sudo -u tfg-bo sh -c "echo '{}' > $RAIZ/bo/ledger/_prueba.jsonl && mkdir -p $RAIZ/bo/tr_lectura/_prueba && echo x > $RAIZ/bo/tr_lectura/_prueba/cartera_real.csv && mkdir -p $RAIZ/bo/estr && echo x > $RAIZ/bo/estr/_prueba.csv"
    sudo -u tfg-mo sh -c "mkdir -p $RAIZ/mo/motor_riesgo && echo x > $RAIZ/mo/motor_riesgo/_prueba.md"
    sudo -u tfg-lod2 sh -c "echo '{}' > $RAIZ/lod2/validacion_lod2/_prueba.json"
    sudo -u tfg-lod3 sh -c "echo x > $RAIZ/lod3/publico/_prueba.txt && echo x > $RAIZ/lod3/auditoria_lod3/_prueba.csv"
    sudo -u tfg-lod2 sh -c "echo '{}' > $RAIZ/intercambio/parada/lod2/_prueba.json"
    sudo -u tfg-fo sh -c "echo x > $RAIZ/intercambio/parada/fo/_prueba.txt && echo '{}' > $RAIZ/fo/.tradingagents/llamadas/_prueba.jsonl"
    sudo -u tfg-fo sh -c "mkdir -p $RAIZ/intercambio/recomendaciones/_prueba && echo '{}' > $RAIZ/intercambio/recomendaciones/_prueba/NVDA.json && echo '{}' > $RAIZ/intercambio/estado/fo/_prueba.json && mkdir -p $RAIZ/fo/limites && echo x > $RAIZ/fo/limites/_prueba.csv"
    sudo -u tfg-bo sh -c "echo '{}' > $RAIZ/intercambio/estado/bo/_prueba.json"
    sudo -u tfg-tg sh -c "echo x > $RAIZ/intercambio/telegram/_prueba.pdf"
    probar tfg-fo r "$RAIZ/fo/.tradingagents/logs/_prueba.json" si "los agentes escriben y leen lo suyo"
    probar tfg-fo w "$RAIZ/fo" si "Front Office escribe en su carpeta"
    probar tfg-fo r "$RAIZ/bo/ledger/_prueba.jsonl" si "el PM lee el ledger de tesis"
    probar tfg-fo w "$RAIZ/bo/ledger" no "pero no lo escribe"
    probar tfg-fo r "$RAIZ/bo/tr_lectura/_prueba/cartera_real.csv" no "los agentes no ven la cartera real"
    probar tfg-fo r "$RAIZ/mo/motor_riesgo/_prueba.md" no "ni el riesgo en sombra (H4)"
    probar tfg-fo r "$RAIZ/lod2/validacion_lod2/_prueba.json" no "ni la validación"
    probar tfg-fo r "$RAIZ/lod3/auditoria_lod3/_prueba.csv" no "ni la auditoría"
    probar tfg-fo r "$RAIZ/venv-bo" no "ni el entorno con pytr"
    probar tfg-fo r "$RAIZ/venv-ta/bin/python" si "los agentes usan el entorno de TradingAgents"
    probar tfg-fo w "$RAIZ/repo" no "ni puede cambiar el código"
    probar tfg-fo r /etc/tfg/bo.env no "ni el entorno del Back Office"
    probar tfg-bo r "$RAIZ/fo/.tradingagents/logs/_prueba.json" si "el Back Office lee los logs (ledger, libro)"
    probar tfg-bo w "$RAIZ/fo" no "pero no los cambia"
    probar tfg-bo w "$RAIZ/bo" si "escribe en su carpeta"
    probar tfg-bo r "$RAIZ/venv-bo" si "usa el entorno con pytr"
    probar tfg-bo r "$RAIZ/mo/motor_riesgo/_prueba.md" no "no ve el riesgo en sombra"
    probar tfg-mo r "$RAIZ/bo/tr_lectura/_prueba/cartera_real.csv" si "el Middle Office lee la cartera real"
    probar tfg-mo w "$RAIZ/bo" no "pero no toca el Back Office"
    probar tfg-mo r "$RAIZ/bo/estr/_prueba.csv" si "lee el €STR que descarga el Back Office (tipo libre de riesgo)"
    probar tfg-lod2 r "$RAIZ/bo/estr/_prueba.csv" si "la validación también"
    probar tfg-fo w "$RAIZ/bo/estr" no "los agentes no pueden cambiar el €STR"
    probar tfg-mo w "$RAIZ/mo" si "escribe en su carpeta"
    probar tfg-mo r "$RAIZ/lod2/validacion_lod2/_prueba.json" si "lee el sello de la validación"
    probar tfg-mo w "$RAIZ/lod2/validacion_lod2" no "pero no lo escribe"
    probar tfg-mo r "$RAIZ/lod3/auditoria_lod3/_prueba.csv" no "no ve la auditoría"
    probar tfg-lod2 r "$RAIZ/mo/motor_riesgo/_prueba.md" si "la validación lee todo lo de la primera línea y del MO"
    probar tfg-lod2 w "$RAIZ/mo" no "sin poder cambiarlo"
    probar tfg-lod2 w "$RAIZ/fo" no "sin poder cambiarlo"
    probar tfg-lod2 w "$RAIZ/lod2" si "escribe su sello e informes"
    probar tfg-lod2 r "$RAIZ/lod3/auditoria_lod3/_prueba.csv" no "no ve la auditoría"
    probar tfg-lod3 r "$RAIZ/lod2/validacion_lod2/_prueba.json" si "la auditoría lo lee todo"
    probar tfg-lod3 r "$RAIZ/bo/tr_lectura/_prueba/cartera_real.csv" si "la auditoría lo lee todo"
    probar tfg-lod3 w "$RAIZ/lod2" no "sin poder cambiar nada"
    probar tfg-lod3 w "$RAIZ/bo" no "sin poder cambiar nada"
    probar tfg-lod3 w "$RAIZ/lod3" si "escribe solo su cadena e informe"
    probar "$N8N" r "$RAIZ/lod3/publico/_prueba.txt" si "n8n lee la cabeza de la cadena para el PDF"
    probar "$N8N" r "$RAIZ/lod3/auditoria_lod3/_prueba.csv" no "y nada más de la auditoría"
    probar "$N8N" r "$RAIZ/mo/motor_riesgo/_prueba.md" no "n8n no puede llevar el riesgo en sombra a Telegram"
    probar "$N8N" r "$RAIZ/bo/tr_lectura/_prueba/cartera_real.csv" no "ni la cartera real"
    probar "$N8N" w "$RAIZ/repo" no "ni cambiar el código"
    probar tfg-fo r "$RAIZ/intercambio/parada/lod2/_prueba.json" si "el Front Office lee la parada de la LoD2"
    probar tfg-fo w "$RAIZ/intercambio/parada/lod2" no "pero no puede levantarla"
    probar tfg-lod2 w "$RAIZ/intercambio/parada/lod2" si "la LoD2 escribe la parada"
    probar tfg-lod2 r "$RAIZ/intercambio/parada/fo/_prueba.txt" si "y lee lo que decidió el Front Office"
    probar "$N8N" r "$RAIZ/intercambio/parada/fo/_prueba.txt" si "n8n lee el motivo de una parada para el PDF"
    probar "$N8N" w "$RAIZ/intercambio/parada/lod2" no "sin poder cambiar la parada"
    probar tfg-lod2 r "$RAIZ/fo/.tradingagents/llamadas/_prueba.jsonl" si "la validación lee el registro de llamadas"
    probar "$N8N" r "$RAIZ/fo/.tradingagents/llamadas/_prueba.jsonl" no "n8n no lee los mensajes enviados al modelo"
    probar tfg-bo w "$RAIZ/bo/calidad_datos" si "el Back Office escribe la calidad de los datos"
    probar tfg-fo w "$RAIZ/intercambio/recomendaciones" si "el lanzador deja cada recomendación para el PDF"
    probar tfg-fo w "$RAIZ/intercambio/estado/fo" si "y el gasto de la API y el resultado de la noche"
    probar tfg-bo w "$RAIZ/intercambio/estado/bo" si "el Back Office deja el estado de la sesión de Trade Republic"
    probar tfg-tg r "$RAIZ/intercambio/recomendaciones/_prueba/NVDA.json" si "Telegram lee las recomendaciones para el PDF"
    probar tfg-tg r "$RAIZ/intercambio/estado/fo/_prueba.json" si "y el estado de los agentes y del gasto"
    probar tfg-tg r "$RAIZ/intercambio/estado/bo/_prueba.json" si "y el de la sesión de Trade Republic"
    probar tfg-tg r "$RAIZ/intercambio/parada/lod2/_prueba.json" si "y la parada de la LoD2"
    probar tfg-tg r "$RAIZ/lod3/publico/_prueba.txt" si "y la cabeza de la cadena para el pie del PDF"
    probar tfg-tg w "$RAIZ/intercambio/telegram" si "escribe el PDF y su registro de envíos"
    probar tfg-tg w "$RAIZ/intercambio/recomendaciones" no "pero no puede cambiar una recomendación"
    probar tfg-tg w "$RAIZ/intercambio/estado/fo" no "ni el estado del Front Office"
    probar tfg-tg w "$RAIZ/intercambio/parada/lod2" no "ni la parada"
    probar tfg-tg r "$RAIZ/mo/motor_riesgo/_prueba.md" no "Telegram no puede llevar el riesgo en sombra al móvil (H4)"
    probar tfg-tg r "$RAIZ/fo/limites/_prueba.csv" no "ni los límites"
    probar tfg-tg r "$RAIZ/lod2/validacion_lod2/_prueba.json" no "ni la validación"
    probar tfg-tg r "$RAIZ/lod3/auditoria_lod3/_prueba.csv" no "ni la auditoría"
    probar tfg-tg r "$RAIZ/bo/tr_lectura/_prueba/cartera_real.csv" no "ni la cartera real"
    probar tfg-tg r "$RAIZ/fo/.tradingagents/llamadas/_prueba.jsonl" no "ni los mensajes enviados al modelo"
    probar tfg-tg r "$RAIZ/venv-bo" no "ni el entorno con pytr"
    probar tfg-tg w "$RAIZ/repo" no "ni cambiar el código"
    probar tfg-fo r "$RAIZ/intercambio/telegram/_prueba.pdf" si "los agentes pueden leer lo que se envió (no les da nada nuevo)"
    probar "$N8N" r "$RAIZ/intercambio/recomendaciones/_prueba/NVDA.json" si "n8n conserva la lectura de lo que va al humano"
    probar "$N8N" w "$RAIZ/intercambio/telegram" no "pero ya no escribe nada"
    probar tfg-lod3 r "$RAIZ/intercambio/telegram/_prueba.pdf" si "la auditoría lee lo que se envió al humano"
    if [ -n "$HUMANO" ]; then
        probar "$HUMANO" w "$RAIZ/intercambio/diario" si "el humano escribe su diario"
        probar "$HUMANO" w "$RAIZ/intercambio/diario/investing.csv" si "y el resumen de Investing"
        probar tfg-bo r "$RAIZ/intercambio/diario/investing.csv" si "el libro lee el resumen de Investing"
        probar tfg-lod2 r "$RAIZ/intercambio/diario/investing.csv" si "la validación también (H3)"
        probar tfg-fo r "$RAIZ/intercambio/diario/diario_decisiones.csv" si "los agentes (tfg-fo) leen el diario"
        probar "$N8N" r "$RAIZ/intercambio/diario/diario_decisiones.csv" si "n8n lee el diario"
        probar tfg-fo w "$RAIZ/intercambio/diario/diario_decisiones.csv" no "pero solo lo escribe el humano"
        probar "$N8N" w "$RAIZ/intercambio/diario/diario_decisiones.csv" no "tampoco n8n"
        probar tfg-tg w "$RAIZ/intercambio/diario/diario_decisiones.csv" no "ni Telegram"
        probar "$HUMANO" r "$RAIZ/intercambio/recomendaciones/_prueba/NVDA.json" si "el humano lee las recomendaciones"
        probar "$HUMANO" w "$RAIZ/fo/datos/tesoreria_btc.csv" si "y los anuncios de tesorería en bitcoin"
        probar "$HUMANO" r "$RAIZ/mo/motor_riesgo/_prueba.md" no "sin sudo no ve el riesgo en sombra (con sudo queda en auth.log)"
        probar "$HUMANO" r "$RAIZ/lod2/validacion_lod2/_prueba.json" no "ni la validación"
    fi
    rm -rf "$RAIZ/fo/.tradingagents/logs/_prueba.json" "$RAIZ/bo/ledger/_prueba.jsonl" "$RAIZ/bo/tr_lectura/_prueba" \
           "$RAIZ/bo/estr/_prueba.csv" \
           "$RAIZ/mo/motor_riesgo/_prueba.md" "$RAIZ/lod2/validacion_lod2/_prueba.json" "$RAIZ/lod3/publico/_prueba.txt" \
           "$RAIZ/lod3/auditoria_lod3/_prueba.csv" "$RAIZ/intercambio/parada/lod2/_prueba.json" \
           "$RAIZ/intercambio/parada/fo/_prueba.txt" "$RAIZ/fo/.tradingagents/llamadas/_prueba.jsonl" \
           "$RAIZ/intercambio/recomendaciones/_prueba" "$RAIZ/intercambio/estado/fo/_prueba.json" \
           "$RAIZ/intercambio/estado/bo/_prueba.json" "$RAIZ/intercambio/telegram/_prueba.pdf" "$RAIZ/fo/limites/_prueba.csv"
    if [ "$fallos" -gt 0 ]; then echo "$fallos permisos distintos de lo esperado"; return 1; fi
    echo "Todos los permisos son los esperados."
}

if [ "$SOLO_COMPROBAR" -eq 1 ]; then comprobar; exit $?; fi

# ---------------------------------------------------------------------------------------------------------------------
paso "1. Usuarios de oficina (sin shell ni contraseña)"
command -v setfacl >/dev/null || { apt-get update -qq && apt-get install -y -qq acl; }
for u in "${OFICINAS[@]}"; do
    id -u "$u" >/dev/null 2>&1 || useradd --system --user-group --home-dir "$RAIZ/${u#tfg-}" --no-create-home \
                                         --shell /usr/sbin/nologin "$u"
    passwd -l "$u" >/dev/null 2>&1 || true
done
# n8n ya no arranca nada: si quedaba la regla de sudo de la versión anterior, se quita
rm -f /etc/sudoers.d/tfg-n8n
getent group tfg-intercambio >/dev/null || groupadd --system tfg-intercambio
usermod -aG tfg-intercambio tfg-fo
usermod -aG tfg-intercambio tfg-bo
id -u "$N8N" >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/lib/n8n --shell /usr/sbin/nologin "$N8N"
if [ -n "$HUMANO" ]; then id -u "$HUMANO" >/dev/null || { echo "No existe el usuario $HUMANO" >&2; exit 1; }; fi

# ---------------------------------------------------------------------------------------------------------------------
paso "2. Carpetas y permisos en $RAIZ"
carpeta() {  # ruta dueño grupo modo
    mkdir -p "$1"; chown "$2:$3" "$1"; chmod "$4" "$1"
}
acl() {  # ruta entradas… (a lo que ya hay dentro y, por defecto, a lo que se cree después)
    local r="$1"; shift
    for e in "$@"; do
        setfacl -R -m "$e" "$r"
        if [ -d "$r" ]; then find "$r" -type d -exec setfacl -d -m "$e" {} +; fi
    done
}
carpeta "$RAIZ" root root 0755
for o in fo bo mo lod2 lod3 tg; do carpeta "$RAIZ/$o" "tfg-$o" "tfg-$o" 0750; setfacl -b "$RAIZ/$o"; done
carpeta "$RAIZ/fo/datos" tfg-fo tfg-fo 0750
carpeta "$RAIZ/fo/.tradingagents" tfg-fo tfg-fo 0750
carpeta "$RAIZ/fo/.tradingagents/llamadas" tfg-fo tfg-fo 0750
carpeta "$RAIZ/fo/pruebas_modelo" tfg-fo tfg-fo 0750
carpeta "$RAIZ/fo/pruebas_modelo/repeticiones" tfg-fo tfg-fo 0750
carpeta "$RAIZ/fo/pruebas_modelo/sensibilidad" tfg-fo tfg-fo 0750
carpeta "$RAIZ/bo/calidad_datos" tfg-bo tfg-bo 0750
carpeta "$RAIZ/lod2/gobierno" tfg-lod2 tfg-lod2 0750
carpeta "$RAIZ/bo/ledger" tfg-bo tfg-bo 0750
carpeta "$RAIZ/bo/libro_carteras" tfg-bo tfg-bo 0750
carpeta "$RAIZ/bo/tr_lectura" tfg-bo tfg-bo 0750
carpeta "$RAIZ/lod2/validacion_lod2" tfg-lod2 tfg-lod2 0750
carpeta "$RAIZ/lod2/comprobaciones" tfg-lod2 tfg-lod2 0750
carpeta "$RAIZ/lod3/auditoria_lod3" tfg-lod3 tfg-lod3 0750
carpeta "$RAIZ/lod3/publico" tfg-lod3 tfg-lod3 0750
carpeta "$RAIZ/intercambio" root tfg-intercambio 0750
carpeta "$RAIZ/intercambio/obsidian" root tfg-intercambio 2770
carpeta "$RAIZ/intercambio/telegram" tfg-tg tfg-tg 0750
carpeta "$RAIZ/intercambio/diario" "${HUMANO:-root}" tfg-bo 0750
# Lo que el Front Office deja para el PDF y el estado sin secretos de cada oficina (lo leen Telegram y los avisos)
carpeta "$RAIZ/intercambio/recomendaciones" tfg-fo tfg-fo 0750
carpeta "$RAIZ/intercambio/estado" root tfg-intercambio 0750
carpeta "$RAIZ/intercambio/estado/fo" tfg-fo tfg-fo 0750
carpeta "$RAIZ/intercambio/estado/bo" tfg-bo tfg-bo 0750
carpeta "$RAIZ/intercambio/estado/vm" root root 0755
carpeta /var/lib/tfg-rutina root root 0700
# Parada de las recomendaciones: la escribe la LoD2 (parada/lod2) y la cumple el Front Office (parada/fo); n8n lee las dos
carpeta "$RAIZ/intercambio/parada" root tfg-intercambio 0750
carpeta "$RAIZ/intercambio/parada/lod2" tfg-lod2 tfg-lod2 0750
carpeta "$RAIZ/intercambio/parada/fo" tfg-fo tfg-fo 0750

# Front Office: lo leen el Back Office (logs, memoria), el Middle Office (recomendaciones), la LoD2 y la LoD3
acl "$RAIZ/fo" u:tfg-bo:rx u:tfg-mo:rx u:tfg-lod2:rx u:tfg-lod3:rx
# Back Office: lo leen el Middle Office, la LoD2 y la LoD3; el Front Office solo el ledger de tesis y el libro
acl "$RAIZ/bo" u:tfg-mo:rx u:tfg-lod2:rx u:tfg-lod3:rx
setfacl -m u:tfg-fo:x "$RAIZ/bo"
acl "$RAIZ/bo/ledger" u:tfg-fo:rx
acl "$RAIZ/bo/libro_carteras" u:tfg-fo:rx
# Middle Office (en sombra): solo la LoD2 y la LoD3
acl "$RAIZ/mo" u:tfg-lod2:rx u:tfg-lod3:rx
# Validación: la LoD3; el Middle Office solo el sello
acl "$RAIZ/lod2" u:tfg-lod3:rx
setfacl -m u:tfg-mo:x "$RAIZ/lod2"
acl "$RAIZ/lod2/validacion_lod2" u:tfg-mo:rx
# Auditoría: nadie más, salvo la cabeza de la cadena para el pie del PDF (Telegram; y n8n, que la conserva)
setfacl -m "u:$N8N:x" -m u:tfg-tg:x "$RAIZ/lod3"
acl "$RAIZ/lod3/publico" "u:$N8N:rx" u:tfg-tg:rx
# Intercambio: lo que llega al humano (Obsidian, Telegram), su diario y el estado de cada oficina
acl "$RAIZ/intercambio" u:tfg-lod2:rx u:tfg-lod3:rx "u:$N8N:rx" u:tfg-fo:rx u:tfg-bo:rx u:tfg-tg:rx
# Escriben aquí el Front Office (tfg-fo-memoria) y el Back Office (tfg-bo-fichas). La línea anterior les deja «rx» como
# usuarios con nombre, que en las ACL pesa más que el rwx del grupo: hay que darles rwx también por nombre (27/12/2026).
acl "$RAIZ/intercambio/obsidian" g:tfg-intercambio:rwx u:tfg-fo:rwx u:tfg-bo:rwx u:tfg-lod2:rx u:tfg-lod3:rx
acl "$RAIZ/intercambio/telegram" u:tfg-lod3:rx u:tfg-lod2:rx "u:$N8N:rx" u:tfg-fo:rx
acl "$RAIZ/intercambio/recomendaciones" u:tfg-tg:rx "u:$N8N:rx" u:tfg-lod2:rx u:tfg-lod3:rx u:tfg-bo:rx
acl "$RAIZ/intercambio/estado/fo" u:tfg-tg:rx "u:$N8N:rx" u:tfg-lod2:rx u:tfg-lod3:rx
acl "$RAIZ/intercambio/estado/bo" u:tfg-tg:rx "u:$N8N:rx" u:tfg-lod2:rx u:tfg-lod3:rx
# El diario lo leen también los agentes (tfg-fo) y n8n (decisión de Javier, 22/12/2026: no se les quita); solo lo
# escribe el humano. Ningún agente tiene una herramienta que lea archivos, así que leerlo no lo lleva a su contexto.
acl "$RAIZ/intercambio/diario" u:tfg-bo:rx u:tfg-fo:rx "u:$N8N:rx" u:tfg-lod2:rx u:tfg-lod3:rx
acl "$RAIZ/intercambio/parada/lod2" u:tfg-fo:rx "u:$N8N:rx" u:tfg-lod3:rx u:tfg-tg:rx
acl "$RAIZ/intercambio/parada/fo" u:tfg-lod2:rx "u:$N8N:rx" u:tfg-lod3:rx u:tfg-tg:rx
if [ -n "$HUMANO" ]; then
    acl "$RAIZ/intercambio" "u:$HUMANO:rx"
    acl "$RAIZ/intercambio/obsidian" "u:$HUMANO:rx"
    acl "$RAIZ/intercambio/diario" "u:$HUMANO:rwx"
    [ -f "$RAIZ/intercambio/diario/investing.csv" ] || \
        install -o "$HUMANO" -g tfg-bo -m 0640 "$REPO_ORIGEN/tfg/lod1_back_office/plantillas/investing.csv" \
                "$RAIZ/intercambio/diario/investing.csv"
    [ -f "$RAIZ/intercambio/diario/diario_decisiones.csv" ] || \
        install -o "$HUMANO" -g tfg-bo -m 0640 "$REPO_ORIGEN/tfg/lod1_back_office/plantillas/diario_decisiones.csv" \
                "$RAIZ/intercambio/diario/diario_decisiones.csv"
    # install fija el modo y no hereda las ACL por defecto: se vuelven a poner sobre las plantillas
    acl "$RAIZ/intercambio/diario" u:tfg-bo:rx u:tfg-fo:rx "u:$N8N:rx" u:tfg-lod2:rx u:tfg-lod3:rx "u:$HUMANO:rwx"
    acl "$RAIZ/intercambio/recomendaciones" "u:$HUMANO:rx"
    acl "$RAIZ/intercambio/estado/fo" "u:$HUMANO:rx"
    acl "$RAIZ/intercambio/estado/bo" "u:$HUMANO:rx"
    acl "$RAIZ/intercambio/telegram" "u:$HUMANO:rx"
    setfacl -m "u:$HUMANO:x" "$RAIZ" "$RAIZ/fo" "$RAIZ/fo/datos"
    [ -f "$RAIZ/fo/datos/tesoreria_btc.csv" ] || \
        install -o tfg-fo -g tfg-fo -m 0640 "$REPO_ORIGEN/tfg/lod1_front_office/agentes/tesoreria_btc.csv" \
                "$RAIZ/fo/datos/tesoreria_btc.csv"
    setfacl -m "u:$HUMANO:rw" "$RAIZ/fo/datos/tesoreria_btc.csv"
fi

# ---------------------------------------------------------------------------------------------------------------------
paso "3. Código sellado y TradingAgents, de root y de solo lectura"
copiar() {  # origen destino
    mkdir -p "$2"
    if command -v rsync >/dev/null; then
        rsync -a --delete --exclude '__pycache__' --exclude '*.egg-info' --exclude '.venv' "$1/" "$2/"
    else
        cp -a "$1/." "$2/"
    fi
    chown -R root:root "$2"; chmod -R u=rwX,go=rX "$2"
}
copiar "$REPO_ORIGEN" "$RAIZ/repo"
chmod 0755 "$RAIZ"/repo/maquina_virtual/bin/*.sh
if [ -n "$TA_ORIGEN" ]; then copiar "$TA_ORIGEN" "$RAIZ/tradingagents"; fi
git config --system --get-all safe.directory 2>/dev/null | grep -qx "$RAIZ/repo" || git config --system --add safe.directory "$RAIZ/repo"
git config --system --get-all safe.directory 2>/dev/null | grep -qx "$RAIZ/tradingagents" || \
    git config --system --add safe.directory "$RAIZ/tradingagents"

# ---------------------------------------------------------------------------------------------------------------------
paso "4. Entornos de Python"
if [ "$SIN_RED" -eq 0 ]; then
    [ -x "$RAIZ/venv/bin/python" ] || python3 -m venv "$RAIZ/venv"
    "$RAIZ/venv/bin/pip" install -q -r "$RAIZ/repo/requirements.txt"
    "$RAIZ/venv/bin/pip" install -q -e "$RAIZ/repo[validacion,llm]"
    [ -x "$RAIZ/venv-bo/bin/python" ] || python3 -m venv "$RAIZ/venv-bo"
    # Las mismas versiones fijadas que el entorno común: sin esto, «pip install -e» traía las últimas (27/12/2026).
    "$RAIZ/venv-bo/bin/pip" install -q -r "$RAIZ/repo/requirements.txt"
    "$RAIZ/venv-bo/bin/pip" install -q -e "$RAIZ/repo"
    "$RAIZ/venv-bo/bin/pip" download -q --no-deps pytr==0.4.10 -d /tmp/tfg_ruedas
    echo "cfdd2a8f5426b28f59b21405916b0c348d10006f22ff4aefa715b34dfdaa5dd6  /tmp/tfg_ruedas/pytr-0.4.10-py3-none-any.whl" | sha256sum -c -
    "$RAIZ/venv-bo/bin/pip" install -q --no-deps /tmp/tfg_ruedas/pytr-0.4.10-py3-none-any.whl
    "$RAIZ/venv-bo/bin/pip" install -q -r "$RAIZ/repo/trade_republic/requirements_tr.txt"
    rm -rf /tmp/tfg_ruedas
    if "$RAIZ/venv/bin/python" -c "import pytr" 2>/dev/null; then echo "pytr no debe estar en el entorno común" >&2; exit 1; fi
    # Entorno de TradingAgents (lo usa tfg-fo: TFG_COMANDO_AGENTES y perturbaciones.py): la copia sellada con el parche
    if [ -d "$RAIZ/tradingagents" ]; then
        [ -x "$RAIZ/venv-ta/bin/python" ] || python3 -m venv "$RAIZ/venv-ta"
        "$RAIZ/venv-ta/bin/pip" install -q -c "$RAIZ/repo/maquina_virtual/entorno/restricciones_ta.txt" -e "$RAIZ/tradingagents"
        if "$RAIZ/venv-ta/bin/python" -c "import pytr" 2>/dev/null; then echo "pytr no debe estar en el entorno de los agentes" >&2; exit 1; fi
    else
        echo "Aviso: sin --tradingagents no se crea $RAIZ/venv-ta (los agentes no podrían correr)" >&2
    fi
fi
mkdir -p "$RAIZ/venv" "$RAIZ/venv-bo" "$RAIZ/venv-ta"
chown -R root:root "$RAIZ/venv"; chmod 0755 "$RAIZ/venv"
chown -R root:root "$RAIZ/venv-ta"; chmod 0755 "$RAIZ/venv-ta"
chown -R root:tfg-bo "$RAIZ/venv-bo"; chmod 0750 "$RAIZ/venv-bo"

# ---------------------------------------------------------------------------------------------------------------------
paso "5. Entornos de las oficinas en /etc/tfg (fuera del repositorio)"
mkdir -p /etc/tfg; chmod 0755 /etc/tfg
[ -f /etc/tfg/fo.env ] || install -o root -g tfg-fo -m 0640 "$RAIZ/repo/maquina_virtual/entorno/fo.env.ejemplo" /etc/tfg/fo.env
[ -f /etc/tfg/bo.env ] || install -o root -g tfg-bo -m 0640 "$RAIZ/repo/maquina_virtual/entorno/bo.env.ejemplo" /etc/tfg/bo.env
[ -f /etc/tfg/vm.env ] || install -o root -g root -m 0600 "$RAIZ/repo/maquina_virtual/entorno/vm.env.ejemplo" /etc/tfg/vm.env
chown root:tfg-fo /etc/tfg/fo.env; chmod 0640 /etc/tfg/fo.env
chown root:tfg-bo /etc/tfg/bo.env; chmod 0640 /etc/tfg/bo.env
chown root:root /etc/tfg/vm.env; chmod 0600 /etc/tfg/vm.env
if grep -q "^ANTHROPIC_API_KEY=." /etc/tfg/fo.env; then
    echo "Aviso: /etc/tfg/fo.env tiene una clave de la API escrita en el disco; bórrala: la clave va en Key Vault" >&2
fi

# ---------------------------------------------------------------------------------------------------------------------
if [ "$SIN_SYSTEMD" -eq 0 ]; then
    paso "6. Unidades systemd: rutina de las dos ventanas, secretos de cada arranque y bloqueo de IMDS"
    # Las unidades de versiones anteriores (temporizadores propios de la LoD2 y la LoD3, *-noche) se retiran
    for viejo in /etc/systemd/system/tfg-*; do
        [ -e "$RAIZ/repo/maquina_virtual/systemd/$(basename "$viejo")" ] && continue
        systemctl disable --now "$(basename "$viejo")" 2>/dev/null || true
        rm -f "$viejo"
    done
    install -o root -g root -m 0644 "$RAIZ"/repo/maquina_virtual/systemd/tfg-* /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable tfg-imds.service tfg-secretos.service tfg-rutina.timer
    systemctl start tfg-imds.service
    systemctl start tfg-rutina.timer
    for u in /etc/systemd/system/tfg-*.service /etc/systemd/system/tfg-*.timer; do
        systemd-analyze verify "$u" 2>&1 | grep -v "^$" || true
    done
fi

# ---------------------------------------------------------------------------------------------------------------------
if [ "$ENDURECER_SSH" -eq 1 ]; then
    paso "8. SSH solo con clave y nunca con los usuarios de oficina"
    cat > /etc/ssh/sshd_config.d/90-tfg.conf <<EOF
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
DenyUsers ${OFICINAS[*]} $N8N
EOF
    sshd -t && systemctl reload ssh
fi

comprobar
paso "Hecho"
echo "Falta, a mano (punto 4 de la guía): revisar /etc/tfg/fo.env (SEC_EDGAR_USER_AGENT con tu nombre y correo),"
echo "/etc/tfg/bo.env y /etc/tfg/vm.env (Key Vault, cuenta de almacenamiento, suscripción, grupo y tu usuario), y"
echo "probar los secretos: sudo systemctl start tfg-secretos && sudo ls -l /run/tfg-secretos"
