#!/bin/bash
# Rutina de cada ventana del Sistema 2 · root · la lanza tfg-rutina.service (temporizador tfg-rutina.timer: 2 minutos
# después de cada arranque y, por si la VM ya estaba encendida, a las 22:36, 07:56 y el día 1 a las 09:06).
#
# root solo orquesta: cada paso es una unidad de systemd con su propio usuario y su aislamiento (sellados por la LoD2),
# y este script no puede cambiar lo que hacen. Un paso que falla no para a los demás: se anota y se avisa.
#
# Ventanas (las enciende y apaga Azure con Logic Apps; fuera de ellas la VM está desasignada y no cuesta cómputo):
#   noche    lunes a viernes, 22:30–23:30: los agentes analizan los 10 valores con el cierre del día y, a las 23:05,
#            justo después del cierre de Trade Republic (23:00), el cierre del día: Back Office, instantánea de Trade
#            Republic (todo lo que hiciste hoy), conciliación, riesgo en sombra, LoD2, LoD3 y copia de seguridad.
#            La «fecha» es la de hoy.
#   manana   lunes a viernes, 07:45–08:30: a las 08:00, solo el PDF con las recomendaciones para la sesión de hoy, las que
#            decidieron los agentes la noche laborable anterior con su cierre. La «fecha» es la de esa noche (el lunes,
#            la del viernes).
# (Hasta el 30/12/2026 la mañana, de martes a sábado, hacía el cierre y el PDF salía a las 23:15: §11 del plan.)
#   mensual  día 1 de cada mes, 09:00–13:30: backtesting del VaR y del ES (en sombra).
#
# Uso: rutina.sh auto | noche | manana | mensual   [--forzar]   (auto: decide la ventana por el reloj de Madrid)
# Estado: /srv/tfg/intercambio/estado/vm/rutina_<ventana>_<fecha>.json (lo lee el aviso de Telegram) y el journal.
set -uo pipefail
export TZ=Europe/Madrid
VENTANA="${1:-auto}"
FORZAR="${2:-}"
ESTADO_DIR=/srv/tfg/intercambio/estado/vm
MARCAS=/var/lib/tfg-rutina
ULTIMO_DIA_AGENTES="${TFG_ULTIMO_DIA_AGENTES:-2027-01-29}"
mkdir -p "$ESTADO_DIR" "$MARCAS"

hhmm=$((10#$(date +%H) * 60 + 10#$(date +%M)))
dow=$(date +%u)          # 1 = lunes … 7 = domingo
dia=$(date +%d)
if [ "$VENTANA" = auto ]; then
    if [ "$dia" = 01 ] && [ "$hhmm" -ge $((9 * 60)) ] && [ "$hhmm" -lt $((13 * 60 + 30)) ]; then VENTANA=mensual
    elif [ "$dow" -le 5 ] && [ "$hhmm" -ge $((22 * 60 + 25)) ] && [ "$hhmm" -lt $((23 * 60 + 30)) ]; then VENTANA=noche
    elif [ "$dow" -le 5 ] && [ "$hhmm" -ge $((7 * 60 + 40)) ] && [ "$hhmm" -lt $((8 * 60 + 30)) ]; then VENTANA=manana
    else
        echo "Fuera de ventana ($(date '+%a %H:%M')): no se lanza ninguna rutina (arranque manual)."
        exit 0
    fi
fi
case "$VENTANA" in
    noche|mensual) FECHA=$(date +%F); LIMITE=$((23 * 60 + 24)) ;;
    manana)        FECHA=$(date -d yesterday +%F)          # la noche laborable anterior: el lunes, el viernes
                   while [ "$(date -d "$FECHA" +%u)" -gt 5 ]; do FECHA=$(date -d "$FECHA -1 day" +%F); done
                   LIMITE=$((8 * 60 + 24)) ;;
    *) echo "Ventana desconocida: $VENTANA" >&2; exit 2 ;;
esac
[ "$VENTANA" = mensual ] && LIMITE=$((13 * 60 + 20))

exec 9>"$MARCAS/rutina.lock"
flock -n 9 || { echo "Ya hay una rutina en marcha."; exit 0; }
MARCA="$MARCAS/${VENTANA}_${FECHA}.hecha"
if [ -e "$MARCA" ] && [ "$FORZAR" != --forzar ]; then
    echo "La rutina de $VENTANA del $FECHA ya se hizo ($(cat "$MARCA")). Usa --forzar para repetirla a mano."
    exit 0
fi

ESTADO="$ESTADO_DIR/rutina_${VENTANA}_${FECHA}.json"
INICIO=$(date -u +%FT%TZ)
PASOS=()

guardar() {   # escribe el estado con los pasos hechos hasta ahora (sin secretos)
    /usr/bin/python3 -I -c 'import json,sys,os
v,f,i,dest=sys.argv[1:5]; pasos=[dict(zip(("unidad","codigo","resultado","segundos"),p.split("|"))) for p in sys.argv[5:]]
for p in pasos: p["codigo"]=int(p["codigo"]); p["segundos"]=int(p["segundos"])
tmp=dest+".tmp"; open(tmp,"w").write(json.dumps({"ventana":v,"fecha":f,"inicio_utc":i,"pasos":pasos},ensure_ascii=False,indent=1)); os.chmod(tmp,0o644); os.replace(tmp,dest)' \
        "$VENTANA" "$FECHA" "$INICIO" "$ESTADO" "${PASOS[@]}"
}

paso() {      # paso <unidad> [obligatorio]: lanza la unidad y espera a que termine
    local unidad="$1" siempre="${2:-}" t0 rc codigo resultado
    local ahora=$((10#$(date +%H) * 60 + 10#$(date +%M)))
    if [ "$ahora" -ge "$LIMITE" ] && [ "$siempre" != siempre ]; then
        echo "Sin tiempo antes del apagado: se omite $unidad"
        PASOS+=("${unidad%.service}|0|sin_tiempo|0"); guardar; return 0
    fi
    t0=$(date +%s)
    systemctl start "$unidad"; rc=$?
    codigo=$(systemctl show -p ExecMainStatus --value "$unidad" 2>/dev/null || echo "$rc")
    case "$rc:$codigo" in
        0:10) resultado=parada ;;
        0:*)  resultado=bien ;;
        *)    resultado=fallo ;;
    esac
    echo "$(date +%H:%M:%S) ${unidad} → ${resultado} (código ${codigo:-?})"
    PASOS+=("${unidad%.service}|${codigo:-$rc}|${resultado}|$(( $(date +%s) - t0 ))"); guardar
}

omitir() {
    echo "Se omite $1 ($2)"
    PASOS+=("${1%.service}|0|omitido|0"); guardar
}

esperar_hasta() {   # espera hasta HH:MM (el cierre de Trade Republic, la hora del PDF)
    local objetivo=$((10#${1%:*} * 60 + 10#${1#*:}))
    while [ $((10#$(date +%H) * 60 + 10#$(date +%M))) -lt "$objetivo" ]; do sleep 20; done
}

echo "Rutina de $VENTANA · fecha $FECHA · inicio $(date '+%H:%M:%S')"
guardar
case "$VENTANA" in
noche)
    paso tfg-vm-diario.service
    paso tfg-bo-tr-estado.service
    paso tfg-tg-sesion@noche.service
    if [[ "$FECHA" > "$ULTIMO_DIA_AGENTES" ]]; then
        omitir tfg-fo-agentes.service "el estudio terminó el $ULTIMO_DIA_AGENTES"
    else
        paso tfg-fo-agentes.service
        paso tfg-fo-referencias.service
        paso tfg-fo-memoria.service
        paso tfg-fo-riesgo.service
    fi
    # Cierre del día. Lo que no necesita a Trade Republic va primero; su instantánea, después de su cierre (23:00).
    paso tfg-bo-ledger.service
    paso tfg-bo-fichas.service
    paso "tfg-bo-consenso@${FECHA}.service"
    paso tfg-bo-estr.service
    paso tfg-bo-libro.service
    if ! grep -q '"estado": "ok"' /srv/tfg/intercambio/estado/bo/tr_sesion.json 2>/dev/null; then
        esperar_hasta 23:00          # por si renovaste la sesión tras el aviso de las 22:34
        paso tfg-bo-tr-estado.service
    fi
    esperar_hasta 23:05
    paso tfg-bo-tr.service
    paso tfg-bo-conciliacion.service
    paso tfg-fo-limites.service
    paso tfg-mo-motor.service
    paso tfg-mo-cartera-real.service
    paso tfg-lod2-comprobar.service
    paso tfg-lod3-cadena.service
    paso tfg-vm-gasto-azure.service
    paso tfg-vm-respaldo.service
    paso tfg-tg-avisos@noche.service siempre
    ;;
manana)
    paso tfg-bo-tr-estado.service    # sin conectarse: para que el PDF diga si la sesión llega a la lectura de esta noche
    esperar_hasta 08:00
    if [[ "$FECHA" > "$ULTIMO_DIA_AGENTES" ]]; then
        omitir "tfg-tg-pdf@${FECHA}.service" "el estudio terminó el $ULTIMO_DIA_AGENTES"
    else
        paso "tfg-tg-pdf@${FECHA}.service" siempre
    fi
    paso tfg-tg-avisos@manana.service siempre
    ;;
mensual)
    paso tfg-mo-backtesting.service
    paso tfg-vm-respaldo.service
    paso tfg-tg-avisos@mensual.service siempre
    ;;
esac
date -u +%FT%TZ > "$MARCA"
sync
echo "Rutina de $VENTANA del $FECHA terminada a las $(date '+%H:%M:%S')."
exit 0
