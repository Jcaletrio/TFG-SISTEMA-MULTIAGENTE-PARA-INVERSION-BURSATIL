# Máquina virtual del Sistema 2 (Azure, Ubuntu 24.04): instalación, horario, separación técnica y operación

El Sistema 2 es nuevo e independiente del Sistema 1: su propio grupo de recursos, su propia VM, su Key Vault, su cuenta
de almacenamiento, su bot de Telegram y su clave de la API. Del Sistema 1 solo se ha tomado el ejemplo (encendido y
apagado con Logic Apps, Key Vault con permisos RBAC, cloud-init, secretos al arrancar, copia de seguridad).

## 1. Qué hay en esta carpeta

| Ruta | Qué es |
|---|---|
| `azure/crear_recursos.sh` | crea todo en Azure desde Cloud Shell: grupo, Key Vault, almacenamiento, VM, roles, horario y presupuesto |
| `azure/cloud-init.yaml` | primer arranque de la VM (paquetes, zona horaria, sin reinicios automáticos); solo ASCII, sin secretos |
| `azure/logic_apps.json` | plantilla de las cinco Logic Apps del horario |
| `azure/rol.json`, `azure/presupuesto.json`, `azure/politica_versiones.json` | rol propio (leer, encender y desasignar la VM), presupuesto de 12 € y versiones de blobs 90 días |
| `instalar_vm.sh` | usuarios, carpetas, ACL, código sellado, entornos de Python, unidades y comprobación de la matriz de permisos (87 casos) |
| `systemd/` | 28 unidades: la rutina (`tfg-rutina.timer` y `.service`), los secretos de cada arranque, el bloqueo de IMDS y un paso por unidad (si un paso falla, los demás siguen) |
| `bin/rutina.sh` | orquestador de cada ventana (root): lanza las unidades en orden y deja el estado para los avisos |
| `bin/ejecutar_agentes.sh` | comprobación previa y lanzador de los agentes (tfg-fo) |
| `bin/bloquear_imds.sh` | solo root y tfg-bo pueden pedir tokens a la identidad de la VM |
| `secretos.py`, `azure_rest.py` | de Key Vault a memoria (`/run/tfg-secretos`) en cada arranque, solo con la librería estándar |
| `diario_desde_blob.py` | trae tu diario del portátil y solo lo acepta si amplía el anterior |
| `respaldo.py`, `gasto_azure.py` | copia incremental a Blob (con espejo de Obsidian) y gasto del mes en Azure |
| `portatil/diario.py`, `portatil/copiar_obsidian.ps1` (y `.sh`) | en tu portátil: anotar decisiones y subirlas; copiar Obsidian en solo lectura |
| `entorno/` | `fo.env`, `bo.env` y `vm.env` de ejemplo (sin secretos) y `restricciones_ta.txt` (versiones fijadas de TradingAgents) |
| `pruebas_maquina_virtual.py` | pruebas sin Azure de todo lo anterior |

## 2. Recursos y coste (máximo 50 € al mes entre la API y Azure)

| Recurso | Elección | Coste aproximado al mes |
|---|---|---|
| VM | Standard_B2ls_v2 (2 vCPU, 4 GiB), Spain Central, solo encendida en las ventanas (≈ 49 h en enero) | ≈ 2,2 $ |
| Disco | StandardSSD de 32 GiB (E4) | ≈ 2,4 $ |
| IP pública | Standard estática (se cobra también con la VM apagada; sin ella la VM no tendría salida a Internet) | ≈ 3,7 $ |
| Key Vault, Blob, Logic Apps, Cost Management | por uso; las Logic Apps con acciones integradas entran en las 4.000 gratis al mes | < 0,5 $ |
| **Total Azure** | | **≈ 8,5 $ ≈ 8 €; ≈ 9,6 € con IVA** |
| API de Claude | tope duro de 35 $ al mes (lanzador y espacio de trabajo) | ≤ 35 $ ≈ 39,6 € con IVA |

Precios orientativos de diciembre de 2026: compruébalos en la calculadora de Azure y en el presupuesto, que avisa por
correo al 80 % del gasto real y al 100 % del previsto, y por Telegram desde la VM (`gasto_azure.py`).

## 3. Horario: dos ventanas al día, la VM apagada el resto

| Logic App | Cuándo (Madrid) | Qué hace |
|---|---|---|
| `la-tfg2-encender-noche` | lunes a viernes 22:30 | enciende la VM |
| `la-tfg2-encender-manana` | lunes a viernes 07:45 | enciende la VM |
| `la-tfg2-encender-mensual` | día 1, 09:00 | enciende la VM (backtesting mensual) |
| `la-tfg2-apagar` | todos los días 08:30 y 23:30 | desasigna la VM (no cuesta cómputo) |
| `la-tfg2-apagar-mensual` | día 1, 13:30 | desasigna la VM |

Dentro de la VM, `tfg-rutina.timer` lanza `tfg-rutina.service` dos minutos después de cada arranque (y a las 22:36,
07:56 y el día 1 a las 09:06, por si la VM ya estaba encendida). `rutina.sh auto` decide la ventana por el reloj de
Madrid, así que un arranque que se retrase un minuto no se pierde; con `Persistent=false` y una marca por ventana y
fecha, nunca se repite ni se lanza una rutina fuera de su ventana. Si arrancas la VM a mano fuera de horario, no hace
nada (puedes entrar por SSH a trabajar).

Desde el 30/12/2026 (§11 del plan): la noche decide y cierra el día; la mañana solo entrega el PDF. Antes, la mañana
(martes a sábado, 07:30–08:30) hacía el cierre y el PDF salía a las 23:15.

### Ventana de noche (lunes a viernes, 22:30–23:30): los agentes y el cierre del día

La «fecha» es la de hoy.

| Hora aprox. | Unidad (usuario) | Qué hace |
|---|---|---|
| 22:32 | `tfg-vm-diario` (root) | trae tu diario y el resumen de Investing del portátil (solo si amplían el anterior) |
| 22:33 | `tfg-bo-tr-estado` (tfg-bo) | caducidad de la sesión de Trade Republic, sin conectarse |
| 22:33 | `tfg-tg-sesion@noche` (tfg-tg) | aviso si la sesión no llega a la lectura de las 23:05 (entra en la aplicación antes de las 23:00) |
| 22:34 | `tfg-fo-agentes` (tfg-fo) | comprobación previa (configuración fijada y parada de la LoD2) y TradingAgents para los 10 valores con el cierre del día, dos a la vez, con tope de gasto; no empieza ninguno después de las 23:05 |
| ≈ 22:50 | `tfg-fo-referencias`, `tfg-fo-memoria`, `tfg-fo-riesgo` (tfg-fo) | modelos de referencia (emitir y exportar), memoria en Obsidian y riesgo por operación (en sombra), cada uno en su unidad |
| ≈ 22:55 | `tfg-bo-ledger`, `tfg-bo-fichas`, `tfg-bo-consenso@<fecha>`, `tfg-bo-estr`, `tfg-bo-libro` (tfg-bo) | cierre del día: ledger (solo se amplía) y fichas de tesis, consenso de Yahoo, €STR, libro de carteras y calidad de los datos, cada uno en su unidad |
| 23:05 | `tfg-bo-tr` (tfg-bo) | instantánea de Trade Republic justo después de su cierre (23:00): todo lo que hiciste hoy. Si la sesión no estaba bien a las 22:33, a las 23:00 se vuelve a mirar por si la renovaste |
| | `tfg-bo-conciliacion` (tfg-bo) | conciliación con Trade Republic y con tu diario |
| | `tfg-fo-limites` (tfg-fo) | cortacircuitos en sombra |
| | `tfg-mo-motor`, `tfg-mo-cartera-real` (tfg-mo) | motor de riesgo y riesgo de la cartera real, en sombra |
| | `tfg-lod2-comprobar` (tfg-lod2) | sello, inventario, seguimiento de los modelos y parada (la lee la noche siguiente el Front Office) |
| | `tfg-lod3-cadena` (tfg-lod3) | eslabón de la cadena de huellas; su cabeza va al pie del PDF de la mañana siguiente |
| | `tfg-vm-gasto-azure`, `tfg-vm-respaldo` (root) | gasto de Azure y copia de seguridad (con el espejo de Obsidian) |
| ≈ 23:10 | `tfg-tg-avisos@noche` (tfg-tg) | avisos nuevos |

### Ventana de mañana (lunes a viernes, 07:45–08:30): el PDF del día

La «fecha» es la de la noche laborable anterior (el lunes, la del viernes): sus recomendaciones son para la sesión de hoy.

| Hora aprox. | Unidad (usuario) | Qué hace |
|---|---|---|
| 07:47 | `tfg-bo-tr-estado` (tfg-bo) | caducidad de la sesión de Trade Republic, sin conectarse: el PDF dice si llega a la lectura de esta noche |
| 08:00 | `tfg-tg-pdf@<fecha>` (tfg-tg) | PDF con las recomendaciones del día por Telegram, con la cabeza de la LoD3 al pie |
| 08:01 | `tfg-tg-avisos@manana` (tfg-tg) | aviso solo si falló el PDF |

Si un paso empezaría después de las 08:24 (o de las 23:24 por la noche), se omite y se avisa, para que el apagado no
corte nada a mitad. Un paso que falla no para a los demás.

### Ventana mensual (día 1, 09:00–13:30)

`tfg-mo-backtesting` (backtesting del VaR y del ES de todas las carteras del libro, en sombra), copia de seguridad y avisos.

### Fin del estudio

La rutina de noche no lanza los agentes después de `TFG_ULTIMO_DIA_AGENTES` (29/01/2027, en `/etc/tfg/vm.env`), aunque
las Logic Apps sigan encendiendo la VM: así no se gasta API por olvido. La noche del viernes 29/01 cierra el último día y
el PDF con sus recomendaciones llega el lunes 01/02 a las 08:00. Después, desactiva `la-tfg2-encender-noche` y
`la-tfg2-encender-manana` y deja la mensual (backtesting del 1/02).

## 4. Usuarios

| Usuario | Oficina y línea | Qué ejecuta |
|---|---|---|
| `tfg-fo` | Front Office · LoD1 | TradingAgents, modelos de referencia (emitir), memoria en Obsidian, límites en sombra |
| `tfg-bo` | Back Office · LoD1 | ledger y fichas de tesis, libro de carteras, consenso de Yahoo, Trade Republic (solo lectura), conciliación |
| `tfg-mo` | Middle Office · LoD2 | motor de riesgo y alerta de la cartera real, en sombra |
| `tfg-lod2` | Validación · LoD2 | sello y su comprobación diaria; en febrero, los contrastes |
| `tfg-lod3` | Auditoría · LoD3 | cadena de huellas diaria e informe de auditoría |
| `tfg-tg` | mensajería | solo envía el PDF y los avisos por Telegram; no lee nada en sombra |
| `n8n` | (sin función) | se conserva con sus permisos de lectura (decisión del 22/12/2026); ya no arranca nada ni tiene sudo |
| root | infraestructura | secretos de cada arranque, rutina, diario desde el portátil, copia de seguridad y gasto de Azure |
| el humano | decisión | anota su diario en el portátil; lee Obsidian (copia en solo lectura) y Telegram |

Los usuarios de sistema no tienen shell ni contraseña y no pueden entrar por SSH (`DenyUsers`).

## 5. Carpetas (`/srv/tfg`)

| Carpeta | Dueño | Lo leen además | Contenido |
|---|---|---|---|
| `repo/` | root (solo lectura) | todos | este repositorio, sellado por la LoD2 |
| `tradingagents/` | root (solo lectura) | todos | TradingAgents v0.7.1 con el parche de `tfg/lod1_front_office/agentes` |
| `venv/` | root | todos | entorno común, **sin pytr** (lo usan también Telegram y las oficinas) |
| `venv-ta/` | root (solo lectura) | todos (lo usa tfg-fo) | TradingAgents con el parche y sus dependencias fijadas, **sin pytr** |
| `venv-bo/` | root:tfg-bo, 0750 | solo tfg-bo | entorno con pytr 0.4.10 (comprobado por su hash) y Key Vault |
| `fo/` | tfg-fo | bo, mo, lod2, lod3 | `.tradingagents/` (logs, memoria y `llamadas/`), `modelos_referencia/`, `limites/`, `pruebas_modelo/`, `datos/tesoreria_btc.csv` |
| `bo/` | tfg-bo | mo, lod2, lod3; fo solo `ledger/` y `libro_carteras/` | `ledger/`, `libro_carteras/`, `registro_tesis/`, `tr_lectura/`, `conciliacion/`, `consenso_yahoo/`, `estr/`, `calidad_datos/` |
| `mo/` | tfg-mo | lod2, lod3 | `motor_riesgo/sombra/`, `alerta_cartera_real/`, `backtesting_var/` (en sombra) |
| `lod2/` | tfg-lod2 | lod3; mo solo `validacion_lod2/` | sello, comprobaciones, gobierno |
| `lod3/` | tfg-lod3 | tfg-tg y n8n solo `publico/` | `auditoria_lod3/`, `publico/cabeza.txt` |
| `tg/` | tfg-tg | — | carpeta de trabajo de Telegram |
| `intercambio/` | root:tfg-intercambio | según subcarpeta | `recomendaciones/<fecha>/` (tfg-fo; lo leen Telegram, n8n, lod2, lod3 y tú), `estado/fo`, `estado/bo`, `estado/vm` (estado sin secretos para los avisos), `telegram/` (PDF enviados; tfg-tg), `obsidian/`, `diario/` (tu diario; lo escribe root desde el portátil, solo ampliando, y lo leen los agentes, n8n, bo, lod2 y lod3), `parada/lod2` y `parada/fo` |

Las ACL se ponen también **por defecto**, así que lo que cada oficina cree después hereda los mismos permisos.
`instalar_vm.sh --comprobar` prueba la matriz completa (87 casos) con cada usuario.

## 6. Secretos

| Secreto (Key Vault) | Lo lee | Cómo llega |
|---|---|---|
| `anthropic-api-key` | la VM (root) | `tfg-secretos` lo deja en `/run/tfg-secretos/fo.env` y `lod2.env` (memoria, root, 0600); systemd lo pasa solo al proceso de los agentes |
| `fred-api-key` (opcional) | la VM (root) | `/run/tfg-secretos/fo.env`, solo para los agentes (`FRED_API_KEY`: datos macro del analista de noticias). Si falta o vale «pendiente», se avisa y los agentes siguen sin datos macro; la clave de Claude no depende de ella |
| `telegram-token`, `telegram-chat` | la VM (root) | `/run/tfg-secretos/tg.env`, solo para las unidades de Telegram |
| `tr-sesion` | la VM (tfg-bo) | `tr_lectura` lo copia a un directorio temporal privado que borra al salir |
| `tr-telefono`, `tr-pin` | solo tú, desde el portátil | al renovar la sesión |

La identidad de la VM solo tiene «Key Vault Secrets User» sobre esos cinco secretos, «Storage Blob Data Contributor»
sobre los contenedores `respaldo` y `obsidian`, «Storage Blob Data Reader» sobre `diario` y «Cost Management Reader»
sobre el grupo. `tfg-imds` impide que nadie salvo root y tfg-bo pida tokens a esa identidad. Riesgo residual
declarado: tfg-bo, que sí puede pedir tokens, podría técnicamente leer también la clave de la API y el token de
Telegram; ejecuta solo código sellado (lectura de Trade Republic y conciliación) y la auditoría revisa el registro de
Key Vault.

## 7. Instalación (resumen; paso a paso en la guía de infraestructura)

```bash
# 1) En Azure Cloud Shell (Bash), en maquina_virtual/azure:
bash crear_recursos.sh --mi-ip <tu IP> --clave-ssh "<tu clave pública>" --correo <tu correo>
# 2) Rellena los secretos desde tu portátil (az keyvault secret set …) y desactiva «la-tfg2-apagar» mientras instalas
# 3) En la VM:
git clone <tu repositorio privado> ~/TFG_sistema_multiagente     # o súbelo con scp
git clone https://github.com/TauricResearch/TradingAgents ~/TradingAgents && cd ~/TradingAgents && git checkout c4544913
git apply --3way ~/TFG_sistema_multiagente/tfg/lod1_front_office/agentes/refuerzo_fundamental.patch
cd ~/TFG_sistema_multiagente
sudo maquina_virtual/instalar_vm.sh --tradingagents ~/TradingAgents --humano javier --endurecer-ssh
sudo nano /etc/tfg/vm.env /etc/tfg/bo.env /etc/tfg/fo.env      # valores que imprimió crear_recursos.sh
sudo systemctl start tfg-secretos && sudo ls -l /run/tfg-secretos
sudo maquina_virtual/instalar_vm.sh --comprobar --humano javier
```

Después: comprobar la clave (`api_key/comprobar_clave.py --llamada`), una rutina de prueba a mano
(`sudo /srv/tfg/repo/maquina_virtual/bin/rutina.sh noche --forzar`), sellar con la validación y volver a activar
`la-tfg2-apagar`. Cualquier cambio posterior en `repo/`, `tradingagents/` o las unidades es una desviación del plan
(apartado 11) y la detectan la comprobación diaria del sello y la auditoría.

## 8. Operación diaria

- **Renovar la sesión de Trade Republic** una vez al día entre las 08:30 y las 22:00 (`trade_republic/renovar_sesion.ps1`).
- **Anotar cada decisión antes de operar** con `python -m maquina_virtual.portatil.diario decision …` y subirla
  (`… diario subir --cuenta <st>`). La VM la trae en su siguiente ventana.
- **Obsidian**: `maquina_virtual/portatil/copiar_obsidian.ps1 -Cuenta <st>` cuando quieras (la VM puede estar apagada).
- **Ver qué pasó**: los avisos de Telegram; en la VM, `cat /srv/tfg/intercambio/estado/vm/rutina_<ventana>_<fecha>.json`
  y `journalctl -u <unidad>`.
- **Repetir una rutina a mano** (por ejemplo, tras arreglar algo): `sudo /srv/tfg/repo/maquina_virtual/bin/rutina.sh
  manana --forzar` dentro de su ventana, o con la VM encendida a mano y `la-tfg2-apagar` desactivada.

## 9. Endurecimiento de las unidades

Todas las de oficina: `User=` de su oficina, `ProtectSystem=strict` con `ReadWritePaths` limitado a su carpeta,
`InaccessiblePaths` para lo que no deben ver (también `/run/tfg-secretos`), `ProtectHome`, `PrivateTmp`,
`PrivateDevices`, `NoNewPrivileges`, sin capacidades, `RestrictSUIDSGID`, `RestrictNamespaces`, `UMask=0027`. Las de
root (secretos, diario, respaldo, gasto) tienen el mismo aislamiento y solo las capacidades que necesitan (`CAP_CHOWN`
para el diario, `CAP_DAC_READ_SEARCH` para leer lo que copia el respaldo).

## Prueba en vivo del 28 al 31 de diciembre: repetibilidad, sensibilidad y dictamen inicial

La prepara la LoD2 y la ejecuta el Front Office, que es quien tiene la clave del modelo. **Esos cuatro días no caben en la ventana de una hora**: la rutina de noche corre a su hora (22:30) y las K repeticiones y las cuatro perturbaciones se lanzan a mano en una sesión aparte, con la VM encendida a mano desde la tarde y `la-tfg2-apagar` desactivada hasta terminar (≈ 3 h al día × 4 días ≈ 0,6 $ de VM). Todas con la fecha del día, **entre las 22:00 (cierre de Nueva York: mismos datos que la rutina) y las 23:59 de Madrid** (después, TradingAgents trataría la fecha como pasada y retendría datos sin fecha de publicación), con `--paralelo 4` si los límites de velocidad de la API lo permiten; las repeticiones que no quepan pasan al día de prueba siguiente. Cada día de prueba, en vivo y
con la misma fecha para todas las tiradas (las carpetas son aparte: no tocan el registro evaluado):

```bash
F=/srv/tfg/fo; L=/srv/tfg/lod2; P=/srv/tfg/fo/pruebas_modelo
# 28/12 por la mañana: la regla del plan con el coste medido el 27/12 y lo ya gastado en diciembre
sudo -u tfg-fo env PYTHONPATH=/srv/tfg/repo /srv/tfg/venv/bin/python -m api_key.coste plan-pruebas --mes diciembre
#   → "repeticiones_que_caben" (K) y "perturbaciones_valores" (N); anótalos en el plan (§7) y úsalos aquí, una vez:
sudo -u tfg-fo /srv/tfg/venv/bin/python -m tfg.lod2_validacion.hipotesis.robustez repetibilidad --preparar K \
    --raiz $P/repeticiones --memoria $F/.tradingagents/memory/trading_memory.md
sudo -u tfg-fo /srv/tfg/venv/bin/python -m tfg.lod2_validacion.gobierno.sensibilidad_agentes preparar --raiz $P \
    --n-valores N          # con N < 10, los valores rotan cada día para que pasen todos
# cada día de prueba, entre las 22:00 y las 23:59, las K repeticiones y después las perturbaciones, con la clave en el
# entorno (systemd-run, como en api_key/comprobar_clave.py)
sudo systemd-run --pipe --wait -p User=tfg-fo -p EnvironmentFile=/etc/tfg/fo.env \
    -p EnvironmentFile=/run/tfg-secretos/fo.env -p EnvironmentFile=/srv/tfg/repo/api_key/configuracion_agentes.env \
    bash $P/repeticiones/instrucciones.sh 2026-12-28
sudo systemd-run --pipe --wait -p User=tfg-fo -p EnvironmentFile=/etc/tfg/fo.env \
    -p EnvironmentFile=/run/tfg-secretos/fo.env -p EnvironmentFile=/srv/tfg/repo/api_key/configuracion_agentes.env \
    bash $P/sensibilidad/instrucciones.sh 2026-12-28
```

Las pruebas escriben su registro de llamadas dentro de `/srv/tfg/fo/pruebas_modelo` (`TFG_RAIZ_PRUEBAS`), así que el
lanzador les aplica el tope diario de las pruebas (10 $) y nunca las deja empezar si dejarían sin dinero a la rutina
que queda del mes. Si la regla dice que la rutina de enero no cabe (más de ≈ 0,164 $ por análisis), cambia antes el
nivel profundo a `claude-haiku-5-5` en `api_key/configuracion_agentes.env`: el 28/12 la rutina mide el coste nuevo y
las pruebas de ese día empiezan cuando termine (con `--coste` medido de esa noche).

Al terminar, como `tfg-lod2`, la evidencia del dictamen inicial y el dictamen (antes del 1/01/2027):

```bash
python -m tfg.lod2_validacion.hipotesis.robustez --carpeta $L/robustez repetibilidad --raiz $P/repeticiones
python -m tfg.lod2_validacion.gobierno.sensibilidad_agentes evaluar --raiz $P --carpeta $L/gobierno/sensibilidad
python -m tfg.lod2_validacion.agentes.auditoria_cifras --carpeta $L/auditoria_cifras extraer --logs $P/repeticiones/r1/logs
python -m tfg.lod2_validacion.agentes.auditoria_cifras --carpeta $L/auditoria_cifras verificar
python -m tfg.lod2_validacion.agentes.auditoria_cifras --carpeta $L/auditoria_cifras mercado --logs $P/repeticiones/r1/logs
python -m tfg.lod2_validacion.agentes.control_anticipacion --carpeta $L/control_anticipacion memoria_modelo …
python -m tfg.lod2_validacion.gobierno.inventario_modelos --carpeta $L/gobierno --tradingagents /srv/tfg/tradingagents fichas
python -m tfg.lod2_validacion.gobierno.adecuacion_modelos --momento inicial --validador "<nombre>"
```

## Repetibilidad en enero (13, 20 y 27, si caben)

El 31/12, antes del sello, `python -m api_key.coste plan-pruebas --mes enero` (con el coste de los cuatro días de
prueba) dice K y los días: los tres miércoles 13, 20 y 27 si caben K ≥ 3 cada día; si no, el 13 y el 27; si no, el
20; si no, ninguno. Anótalo en el plan (§7). Esos días, como en diciembre: VM encendida a mano desde las 21:45,
`la-tfg2-apagar` desactivada esa noche y, entre las 22:00 y las 23:59, en una raíz aparte:

```bash
sudo -u tfg-fo /srv/tfg/venv/bin/python -m tfg.lod2_validacion.hipotesis.robustez repetibilidad --preparar K \
    --raiz $P/repeticiones_enero --memoria $F/.tradingagents/memory/trading_memory.md      # una vez, el 31/12
sudo systemd-run --pipe --wait -p User=tfg-fo -p EnvironmentFile=/etc/tfg/fo.env \
    -p EnvironmentFile=/run/tfg-secretos/fo.env -p EnvironmentFile=/srv/tfg/repo/api_key/configuracion_agentes.env \
    bash $P/repeticiones_enero/instrucciones.sh 2027-01-13
```

La rutina de esa noche corre a su hora, como siempre; las repeticiones no tocan el registro evaluado. Al terminar,
vuelve a activar `la-tfg2-apagar`.

Las herramientas de la LoD2 que llaman al modelo (extractor de cifras, clasificador, control de anticipación) usan
`/run/tfg-secretos/lod2.env` (la misma clave, que `tfg-secretos` deja también para la LoD2):
`sudo systemd-run --pipe --wait -p User=tfg-lod2 -p EnvironmentFile=/run/tfg-secretos/lod2.env -E PYTHONPATH=/srv/tfg/repo
/srv/tfg/venv/bin/python -m …`. Su gasto cuenta en el mismo espacio de trabajo y tope de la API.

El dictamen final se repite el 24/02/2027 con `--momento final`, después de los contrastes de abajo.

## Al cierre de cada periodo: rendimiento y contrastes (segunda línea, como `tfg-lod2`)

Para enero, el 24/02/2027 (etiquetas a 15 sesiones) y el 3/03/2027 (las de 21 sesiones); para cualquier periodo
posterior, con su `--inicio` y `--fin`. Todos leen en solo lectura y escriben en `/srv/tfg/lod2/`; los informes de
rendimiento quedan en sombra hasta el fin del periodo (`--sombra-hasta`), para que el humano no vea cómo van las
fuentes mientras decide (H4).

```bash
D=/srv/tfg/intercambio/diario; B=/srv/tfg/bo; F=/srv/tfg/fo; L=/srv/tfg/lod2
python -m tfg.lod2_validacion.hipotesis.referencias_finsaber vivo --carpeta $L/referencias_finsaber \
    --logs $F/.tradingagents/logs --humano $D/diario_decisiones.csv --referencias $F/modelos_referencia/referencias_5niveles_vivo.csv \
    --investing $D/investing.csv --consenso $B/consenso_yahoo/consenso.csv --carteras $B/libro_carteras/resultados --estr $B/estr/estr.csv
python -m tfg.lod2_validacion.hipotesis.contrastes_principales --senales $L/referencias_finsaber/vivo/senales_puntuadas.csv \
    --carteras $B/libro_carteras/resultados --investing $D/investing.csv --estr $B/estr/estr.csv --carpeta $L/contrastes_principales \
    --p-secundarias H5=…,H9=…,H10=…
python -m tfg.lod2_validacion.hipotesis.rendimiento_fuentes --senales $L/referencias_finsaber/vivo/senales_puntuadas.csv \
    --carteras $B/libro_carteras/resultados --fichas $B/registro_tesis/fichas.csv --estr $B/estr/estr.csv --carpeta $L/rendimiento_fuentes
python -m tfg.lod2_validacion.agentes.humano_en_el_bucle --humano $D/diario_decisiones.csv \
    --senales $L/referencias_finsaber/vivo/senales_puntuadas.csv --fichas $B/registro_tesis/fichas.csv \
    --carteras $B/libro_carteras/resultados --registro-real /srv/tfg/mo/alerta_cartera_real/registro.csv --estr $B/estr/estr.csv \
    --carpeta $L/humano_en_el_bucle
```

## Limitación

La separación es técnica entre procesos, no entre personas: el humano es administrador de la VM y podría saltársela
con sudo. No se puede evitar con una sola persona; se compensa haciendo que cada uso de sudo quede registrado y que
la auditoría lo liste en su informe (plan, apartado 13).
