# Aplicación Django del TFG (`django_app/`)

Aplicación de escritorio que corre en el portátil de Javier (`http://127.0.0.1:8000`) y **enseña** lo que calcula el
Sistema 2. No recalcula nada, no forma parte del sistema evaluado y no está sellada. El planteamiento completo está en
`docs/PROMPT_DJANGO_APP.md`; este archivo explica cómo se instala, cómo se arranca y de dónde sale cada dato.

**Estado: fase 1 (esqueleto y aspecto).** Funcionan el acceso, la conexión con Trade Republic **simulada**, la pantalla
para elegir los datos, el panel con las 14 pestañas (vacías), la sombra en el modo real, la galería de componentes
(`--dev`) y las órdenes de la VM. Faltan: los usuarios y la recuperación (fase 2), Trade Republic de verdad (fase 3),
la sincronización con Azure y los datos de prueba (fase 4) y el contenido de las pestañas (fases 5 y 6).

## 1. Reglas que la aplicación no rompe

- **Trade Republic solo en lectura.** La aplicación no importa `pytr`: la conexión real (fase 3) pasará por
  `trade_republic/tr_lectura.py`, el único que lo importa. No hay ninguna orden de compra ni de venta.
- **Credenciales solo en Key Vault.** Teléfono, PIN y sesión de Trade Republic no se guardan en el portátil ni en
  ningún registro; el filtro de los registros tacha teléfonos, PIN, tokens, claves y cadenas largas.
- **No toca nada sellado.** Ni `tfg/`, ni `pruebas/`, ni `maquina_virtual/`, ni `trade_republic/`, ni `n8n_telegram/`,
  ni `api_key/`. Cuando importa sus funciones («una sola forma de medir»), la caché de Python va a
  `django_app/datos_locales/pycache/`, no a esas carpetas.
- **La sombra (H4).** Con los datos reales, hasta el 01/02/2027 las pestañas de resultados están bloqueadas y lo que
  está en sombra ni siquiera se descarga (lista de permitidos en `tfg_engine/datos/rutas.py`).
- **Dos modos que no se mezclan.** «Datos de prueba» lee solo `django_app/datos_demo/` (sintéticos y neutros: ninguna
  fuente acierta más que el azar y ninguna cartera gana a otra por construcción). «Datos reales» lee solo la copia
  local de Azure. Cada figura, tabla y descarga del modo de prueba lleva la marca «DATOS DE PRUEBA».

## 2. Instalación (Windows, Python 3.12)

Desde la carpeta del repositorio, en el terminal de VS Code:

```powershell
py -3.12 -m venv django_app\.venv
django_app\.venv\Scripts\python -m pip install -r django_app\requirements_django.txt
```

`requirements_django.txt` instala lo del repositorio (`requirements.txt`, para leer las salidas con sus mismas
funciones), lo de `trade_republic/requirements_tr.txt` **sin pytr**, y Django 6.1.4, waitress 3.0.2,
argon2-cffi 25.1.0 y plotly 7.3.0. pytr solo hará falta en la fase 3, y se instalará comprobando su hash como explica
`trade_republic/requirements_tr.txt`.

`django_app/.venv/`, `django_app/datos_locales/` (base de datos, clave de Django, registros, copia de Azure) y
`django_app/capturas/reales/` están en `.gitignore`.

## 3. Primer usuario (temporal, hasta la fase 2)

El alta con código de un solo uso, teléfono y PIN llega en la fase 2. Mientras tanto, para entrar:

```powershell
django_app\.venv\Scripts\python django_app\inst\django\manage.py migrate
django_app\.venv\Scripts\python django_app\inst\django\manage.py createsuperuser
```

Pide un nombre de usuario y una contraseña de al menos 12 caracteres (se guarda con Argon2). El correo se puede dejar
vacío.

## 4. Arranque

```powershell
django_app\.venv\Scripts\python django_app\run_django_app.py
```

y abre `http://127.0.0.1:8000`. Solo escucha en `127.0.0.1`: nadie más de la red puede entrar.

| Opción | Qué hace |
| --- | --- |
| *(ninguna)* | Arranca con waitress en el puerto 8000 |
| `--demo` | Solo datos de prueba: sin Key Vault, sin Blob y con Trade Republic simulado. Nunca enseña datos reales |
| `--dev` | Modo de desarrollo: DEBUG, panel de administración (`/admin/`) y galería de componentes (`/componentes/`) |
| `--puerto 8001` | Otro puerto (siempre en `127.0.0.1`) |
| `--sin-sincronizar` | No sincroniza los datos reales al elegirlos (fase 4) |
| `--codigo-alta` | Código de un solo uso, válido 15 minutos, para crear un usuario (fase 2) |
| `--cambiar-contrasena USUARIO` | Cambia la contraseña desde la consola (fase 2) |
| `--estado-vm`, `--encender-vm`, `--apagar-vm [--forzar]` | La VM, sin arrancar el servidor (apartado 6) |

**El recorrido al entrar:**
1. Iniciar sesión. Un error dice siempre «Usuario o contraseña incorrectos», sin decir cuál de los dos falla.
2. Conexión con Trade Republic (solo lectura): un anillo con la cuenta atrás mientras confirmas en el móvil. En la
   fase 1 es simulada y lo dice en un aviso ámbar.
3. Elegir los datos: «Datos de prueba» o «Datos reales». Se puede cambiar en cualquier momento con la pastilla de
   la barra superior.

Cerrar sesión vacía la sesión entera: al volver a entrar se piden otra vez Trade Republic y el modo.

## 5. Qué se ve en cada modo

| | Datos de prueba | Datos reales |
| --- | --- | --- |
| Origen | `django_app/datos_demo/` (fase 4) | Copia local de los contenedores `respaldo` y `obsidian` (fase 4) |
| Franja superior | «DATOS DE PRUEBA · NO SON DEL ESTUDIO» | Ninguna |
| Pestañas de resultados | Abiertas | Bloqueadas hasta el 01/02/2027 |
| Informes completos de los analistas | Sí (sintéticos) | No en enero (en sombra; decisión de Javier del 28/12) |
| Descargas (PNG, SVG, CSV) | Llevan la marca y el sufijo `_DATOS_DE_PRUEBA` | Sin marca |
| «Actualizar datos» | No hay (no hay nada que sincronizar) | Sincroniza con Azure (fase 4) |

Las pestañas **Recomendaciones, Cartera real, Validación y Auditoría** son parciales: en enero se ve lo que no está en
sombra (por ejemplo, el sello, la parada y el inventario en Validación) y el resto se abre el 01/02/2027.

## 6. Encender y apagar la VM

Con tu `az login` (la aplicación usa `azure-identity`, sin guardar nada):

```powershell
django_app\.venv\Scripts\python django_app\run_django_app.py --estado-vm
django_app\.venv\Scripts\python django_app\run_django_app.py --encender-vm
django_app\.venv\Scripts\python django_app\run_django_app.py --apagar-vm
```

`--apagar-vm` **no apaga en mitad de una ventana de la rutina** (lunes a viernes de 22:25 a 23:30, martes a sábado de
07:25 a 08:30 y el día 1 de 09:00 a 13:30): dice qué ventana es y termina sin tocar nada. Solo con `--forzar` lo hace.

Recuerda dos cosas:
- Fuera de sus horarios la rutina no corre aunque la VM esté encendida.
- `la-tfg2-apagar` la apaga sola a las 08:30 y a las 23:30 (salvo cuando está desactivada, como del 27 al 31/12).

Las órdenes equivalentes de `az`, por si la aplicación no está a mano:

```powershell
az vm get-instance-view -g rg-tfg-sistema2 -n vm-tfg2 --query "instanceView.statuses[1].displayStatus" -o tsv
az vm start -g rg-tfg-sistema2 -n vm-tfg2
az vm deallocate -g rg-tfg-sistema2 -n vm-tfg2
```

`az vm deallocate` no mira las ventanas de la rutina: compruébalas tú antes.

## 7. Permisos de Azure (fase 4)

Tu usuario necesita:
- leer y escribir los secretos `tr-telefono`, `tr-pin` y `tr-sesion` (ya los tiene, para renovar la sesión);
- *Storage Blob Data Reader* sobre los contenedores `respaldo` y `obsidian`;
- *Storage Blob Data Contributor* sobre `diario`.

Si falta uno, la aplicación dirá cuál y con qué orden se da, sin fallar entera. La orden tiene esta forma
(`<cuenta>` es la cuenta de almacenamiento del sistema, la que empieza por `sttfg2`):

```powershell
$yo = az ad signed-in-user show --query id -o tsv
$cuenta = az storage account show -g rg-tfg-sistema2 -n <cuenta> --query id -o tsv
az role assignment create --assignee $yo --role "Storage Blob Data Reader" --scope "$cuenta/blobServices/default/containers/respaldo"
```

## 8. Capturas y repositorio público

- `django_app/capturas/` guarda las capturas del modo de prueba, y esas sí se suben a git.
- `django_app/capturas/reales/` guarda las del modo real. Está en `.gitignore`, porque enseñarían tu cartera y tus
  decisiones.

## 9. Pruebas

```powershell
$env:PYTHONUTF8 = "1"
django_app\.venv\Scripts\python django_app\inst\django\manage.py test myapp
```

Corren sin red ni Azure. Comprueban el acceso, el paso obligatorio, los modos, la sombra, la seguridad (cabeceras,
CSP, filtro de registros), las pantallas, la estructura (nadie importa pytr, el motor no depende de Django) y las
órdenes de la VM con un Azure falso. Después de cualquier cambio, pasa también las tres pruebas del repositorio que
pide `CLAUDE.md`.

## 10. Recursos de terceros, servidos sin Internet

Revisados y comprobados antes de meterlos (regla de `CLAUDE.md`):

| Archivo | Origen y licencia | SHA-256 |
| --- | --- | --- |
| `static/myapp/vendor/plotly.min.js` | plotly.js 4.4.0, copiado del paquete plotly 7.3.0 (MIT) | `4b29097454a18212a93c807946f475714bbc18c54cada8ae062589156330013f` |
| `static/myapp/fuentes/inter-latin-variable.woff2` | @fontsource-variable/inter 6.0.1 (OFL 1.1) | `547e20084dd8c790810ed9d511253308763e1843eaf701fcb2119e6f317074fc` |
| `static/myapp/fuentes/jetbrains-mono-latin-variable.woff2` | @fontsource-variable/jetbrains-mono 6.0.1 (OFL 1.1) | `71994b58182d2fc513ba3b7b540a23e4c9b27f75012c14c330229ee7ad0f228a` |

Las dos fuentes se comprobaron además con la huella sha512 que publica npm, y coinciden. Las licencias están junto a
cada archivo. Para comprobarlas: `Get-FileHash <archivo> -Algorithm SHA256`.

## 11. Inventario de salidas (fase 0)

De dónde sale cada dato. Es la misma lista que `tfg_engine/datos/rutas.py`, generada desde él; si cambia una, cambia
la otra. Las rutas son relativas a `/srv/tfg` en la VM; en el portátil, a la copia local del contenedor `respaldo`
(o `obsidian`), y en el modo de prueba, a `django_app/datos_demo/`. `<fecha>`, `<valor>`, `<ventana>` e `<instante>`
son marcadores.

«Visible con los datos reales» dice desde cuándo se descarga: **siempre** o **desde el 01/02/2027** (sombra, H4).
Lo que está en sombra no llega al portátil antes de esa fecha.

| Salida | Pestañas | Ruta (relativa a /srv/tfg) | Formato | Script | Cuándo | Visible con los datos reales |
| --- | --- | --- | --- | --- | --- | --- |
| `recomendaciones` | inicio, recomendaciones | `intercambio/recomendaciones/<fecha>/<valor>.json` | JSON | `tfg/lod1_front_office/ejecutar_universo.py` | cada noche laborable, 22:35–23:15 | siempre |
| `agentes_estado` | inicio, operacion | `intercambio/estado/fo/agentes_<fecha>.json` | JSON | `tfg/lod1_front_office/ejecutar_universo.py` | cada noche laborable | siempre |
| `gasto_api` | inicio, operacion | `intercambio/estado/fo/gasto_api.json` | JSON (api_key.coste) | `tfg/lod1_front_office/ejecutar_universo.py` | cada noche laborable | siempre |
| `parada_fo` | inicio | `intercambio/parada/fo/ultima.txt` | texto | `tfg/lod1_front_office/antes_de_ejecutar.py` | cada noche laborable, 22:35 | siempre |
| `informes_analistas` | recomendaciones | `fo/.tradingagents/logs/` | JSON (full_states_log_*.json) | `TradingAgents (tfg-fo-agentes)` | cada noche laborable | desde el 01/02/2027 |
| `llamadas_api` | operacion | `fo/.tradingagents/llamadas/` | JSONL (mensajes y respuestas completos) | `TradingAgents (registro de llamadas del parche)` | cada noche laborable | desde el 01/02/2027 |
| `limites` | limites | `fo/limites/` | CSV y Markdown | `tfg/lod1_front_office/limites.py` | riesgo: cada noche; cortacircuitos: cada mañana | desde el 01/02/2027 |
| `modelos_referencia` | modelos | `fo/modelos_referencia/` | CSV y JSON (congelado/ y vivo/<instante>/) | `tfg/lod1_front_office/modelos_referencia.py` | cada noche laborable de enero | desde el 01/02/2027 |
| `tr_sesion` | inicio, operacion | `intercambio/estado/bo/tr_sesion.json` | JSON | `trade_republic/tr_lectura.py estado` | al empezar cada ventana (22:33 y 07:33) | siempre |
| `cartera_real` | cartera-real | `bo/tr_lectura/<instante>/cartera_real.csv` | CSV (y movimientos.csv, ordenes_abiertas.csv) | `trade_republic/tr_lectura.py instantanea` | cada mañana de martes a sábado | siempre |
| `conciliacion` | cartera-real | `bo/conciliacion/` | informe de excepciones C0–C6, sin rentabilidades | `tfg/lod1_back_office/conciliacion_back_office.py` | cada mañana de martes a sábado | siempre |
| `registro_tesis` | recomendaciones | `bo/registro_tesis/` | CSV y JSONL (fichas, ledger y auditoría) | `tfg/lod1_back_office/registro_tesis.py` | cada mañana de martes a sábado | desde el 01/02/2027 |
| `libro_carteras` | rendimiento, riesgo | `bo/libro_carteras/resultados/` | CSV (catalogo.csv, diario_*.csv) | `tfg/lod1_back_office/libro_carteras.py` | cada mañana de martes a sábado | desde el 01/02/2027 |
| `consenso_yahoo` | fuentes | `bo/consenso_yahoo/` | CSV | `tfg/lod1_back_office/consenso_yahoo.py` | cada mañana de enero; evaluación en febrero | desde el 01/02/2027 |
| `estr` | rendimiento | `bo/estr/estr.csv` | CSV (fecha, tipo en %) | `tfg/lod1_back_office/estr_bce.py` | cada mañana de martes a sábado | desde el 01/02/2027 |
| `riesgo_cartera_real` | cartera-real, limites | `mo/alerta_cartera_real/` | JSON y CSV (registro.csv) | `tfg/lod2_middle_office/alerta_cartera_real.py` | cada mañana de martes a sábado | desde el 01/02/2027 |
| `motor_riesgo` | riesgo | `mo/motor_riesgo/` | JSON y Markdown (sombra/<fecha>.json) | `tfg/lod2_middle_office/motor_riesgo.py` | cada mañana de martes a sábado | desde el 01/02/2027 |
| `backtesting_var` | riesgo | `mo/backtesting_var/resultados/` | CSV y Markdown | `tfg/lod2_middle_office/backtesting_var.py` | el día 1 de cada mes | desde el 01/02/2027 |
| `costes_liquidez` | rendimiento | `mo/costes_liquidez/` | CSV | `tfg/lod2_middle_office/costes_liquidez.py` | congelado el 31/12/2026; sensibilidad en febrero | desde el 01/02/2027 |
| `parada_lod2` | inicio, validacion | `intercambio/parada/lod2/estado.json` | JSON | `tfg/lod2_validacion/gobierno/parada.py` | cada mañana de martes a sábado | siempre |
| `historial_paradas` | validacion | `lod2/gobierno/parada/historial.csv` | CSV | `tfg/lod2_validacion/gobierno/parada.py` | cada mañana de martes a sábado | siempre |
| `inventario` | validacion | `lod2/gobierno/inventario/inventario.json` | JSON (y inventario.csv) | `tfg/lod2_validacion/gobierno/inventario_modelos.py` | al sellar y el 24/02/2027 | siempre |
| `comprobaciones` | validacion | `lod2/gobierno/inventario/comprobaciones/` | JSON | `tfg/lod2_validacion/gobierno/inventario_modelos.py comprobar` | cada mañana de martes a sábado | siempre |
| `seguimiento_visible` | validacion | `lod2/gobierno/seguimiento/visible/<fecha>.json` | JSON (y historial.csv) | `tfg/lod2_validacion/gobierno/seguimiento_modelos.py` | cada mañana de martes a sábado | siempre |
| `seguimiento_sombra` | validacion | `lod2/gobierno/seguimiento/sombra/` | JSON | `tfg/lod2_validacion/gobierno/seguimiento_modelos.py` | cada mañana de martes a sábado | desde el 01/02/2027 |
| `fichas_modelos` | validacion | `lod2/gobierno/inventario/fichas/` | Markdown | `tfg/lod2_validacion/gobierno/inventario_modelos.py fichas` | al sellar y el 24/02/2027 | desde el 01/02/2027 |
| `adecuacion` | validacion | `lod2/gobierno/adecuacion/` | JSON y CSV (dictamen) | `tfg/lod2_validacion/gobierno/adecuacion_modelos.py` | inicial el 31/12/2026; final el 24/02/2027 | desde el 01/02/2027 |
| `sello_lod2` | validacion | `lod2/validacion_lod2/` | JSON y Markdown (sello.json lleva el dictamen) | `tfg/lod2_validacion/riesgo_y_modelos/validacion_lod2.py` | al sellar; --comprobar cada mañana | desde el 01/02/2027 |
| `robustez` | validacion | `lod2/robustez/` | CSV y Markdown | `tfg/lod2_validacion/hipotesis/robustez.py` | febrero de 2027 | desde el 01/02/2027 |
| `sensibilidad` | validacion | `lod2/sensibilidad/` | CSV y JSON | `tfg/lod2_validacion/gobierno/sensibilidad_agentes.py` | febrero de 2027 | desde el 01/02/2027 |
| `auditoria_cifras` | validacion | `lod2/auditoria_cifras/` | CSV y JSON | `tfg/lod2_validacion/agentes/auditoria_cifras.py` | febrero de 2027 | desde el 01/02/2027 |
| `control_anticipacion` | validacion | `lod2/control_anticipacion/` | CSV y JSON | `tfg/lod2_validacion/agentes/control_anticipacion.py` | febrero de 2027 | desde el 01/02/2027 |
| `senales_puntuadas` | aciertos, fuentes | `lod2/referencias_finsaber/` | CSV (vivo/senales_puntuadas.csv) | `tfg/lod2_validacion/hipotesis/referencias_finsaber.py` | 24/02/2027 | desde el 01/02/2027 |
| `rendimiento_fuentes` | rendimiento, aciertos | `lod2/rendimiento_fuentes/` | CSV | `tfg/lod2_validacion/hipotesis/rendimiento_fuentes.py` | 24/02/2027 (y 3/03/2027) | desde el 01/02/2027 |
| `contrastes` | hipotesis | `lod2/contrastes_principales/` | CSV y JSON | `tfg/lod2_validacion/hipotesis/contrastes_principales.py` | 24/02/2027 | desde el 01/02/2027 |
| `potencia` | hipotesis | `lod2/potencia/` | CSV (efecto mínimo detectable del §6) | `tfg/lod2_validacion/hipotesis/potencia.py` | calibrado antes del 27/12/2026 | desde el 01/02/2027 |
| `humano_en_el_bucle` | fuentes | `lod2/humano_en_el_bucle/` | CSV | `tfg/lod2_validacion/agentes/humano_en_el_bucle.py` | 24/02/2027 | desde el 01/02/2027 |
| `concurso_fuentes` | fuentes | `lod2/concurso_fuentes/` | CSV | `tfg/lod2_validacion/agentes/concurso_fuentes.py` | febrero de 2027 | desde el 01/02/2027 |
| `replica_investing` | fuentes | `lod2/replica_investing/` | CSV | `tfg/lod2_validacion/hipotesis/replica_investing.py` | febrero de 2027 | desde el 01/02/2027 |
| `cadena` | inicio, auditoria | `lod3/auditoria_lod3/cadena.csv` | CSV | `tfg/lod3_auditoria/auditoria_lod3.py cadena` | cada mañana de martes a sábado | siempre |
| `cabeza` | inicio, auditoria | `lod3/publico/cabeza.txt` | texto | `tfg/lod3_auditoria/auditoria_lod3.py cadena` | cada mañana de martes a sábado | siempre |
| `informe_lod3` | auditoria | `lod3/auditoria_lod3/informe_lod3.md` | Markdown | `tfg/lod3_auditoria/auditoria_lod3.py informe` | 01/02/2027 y 24/02/2027 | desde el 01/02/2027 |
| `rutina` | inicio, operacion | `intercambio/estado/vm/rutina_<ventana>_<fecha>.json` | JSON | `maquina_virtual/bin/rutina.sh` | en cada ventana | siempre |
| `diario_estado` | diario | `intercambio/estado/vm/diario.json` | JSON | `maquina_virtual/diario_desde_blob.py` | al empezar cada ventana (22:31 y 07:31) | siempre |
| `diario` | diario | `intercambio/diario/` | CSV (diario_decisiones.csv, investing.csv y rechazados/) | `maquina_virtual/diario_desde_blob.py` | al empezar cada ventana | siempre |
| `gasto_azure` | inicio, operacion | `intercambio/estado/vm/gasto_azure.json` | JSON | `maquina_virtual/gasto_azure.py` | cada mañana, al final de la rutina | siempre |
| `respaldo_estado` | operacion | `intercambio/estado/vm/respaldo.json` | JSON | `maquina_virtual/respaldo.py` | al final de la ventana de mañana (08:15) | siempre |
| `pdf_diario` | recomendaciones | `intercambio/telegram/<fecha>/recomendaciones_<fecha>.pdf` | PDF | `n8n_telegram/pdf_diario.py` | cada noche laborable, hacia las 23:15 | siempre |
| `avisos` | operacion | `intercambio/telegram/avisos_enviados.json` | JSON | `n8n_telegram/avisos.py` | en cada ventana | siempre |
| `obsidian` | recomendaciones | `intercambio/obsidian/ (contenedor obsidian)` | Markdown (notas de tesis y de memoria) | `registro_tesis.py y memoria_a_obsidian.py` | cada noche y cada mañana | siempre |

## 12. Dudas abiertas y decisiones de la fase 0

1. **El sello de la LoD2 lleva el dictamen.** `lod2/validacion_lod2/sello.json` incluye el dictamen y el recuento de
   pruebas superadas y fallidas, así que está en sombra. En enero, el estado del sello que se enseña sale de la parada
   (`intercambio/parada/lod2/estado.json`) y de las comprobaciones del inventario, que no dicen si el modelo supera la
   validación.
2. **Los registros de llamadas de la API llevan los informes completos.** `fo/.tradingagents/llamadas/*.jsonl`
   guardan los mensajes y las respuestas enteras de los analistas, así que están en sombra. En enero, el gasto de la
   API sale de `intercambio/estado/fo/gasto_api.json`, que ya calcula `api_key.coste` en la VM.
3. **Usuarios.** Hasta la fase 2 no hay alta propia; para las capturas se usó un usuario local de prueba,
   `prueba`, solo en la base de datos local (fuera de git).
4. **Trade Republic simulado.** Hasta la fase 3 la conexión es simulada: no se conecta a la cuenta, no llega nada al
   móvil y el teléfono sale enmascarado entero (`+34 *** *** ***`).

## 13. Preguntas frecuentes

**¿Por qué no veo los resultados con los datos reales?** Porque el estudio está en marcha: verlos cambiaría tus
decisiones (H4). Se abren el 01/02/2027 a las 00:00 (hora de Madrid). Con los datos de prueba sí se ven todos.

**¿Puedo usar los datos de prueba para la memoria?** Sí, para la memoria de demostración: son sintéticos y neutros, y
cada figura lleva la marca. Los resultados reales van en la memoria definitiva, desde febrero.

**La aplicación dice que falta un permiso de Azure.** Usa la orden que da (apartado 7).

**He cambiado de idea sobre el modo.** Pulsa la pastilla «Datos de prueba» o «Datos reales» de la barra superior.
Al cambiar, se vacían de la memoria los datos del otro modo.
