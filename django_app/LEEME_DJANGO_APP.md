# Aplicación Django del TFG (`django_app/`)

Aplicación de escritorio que corre en el portátil de Javier (`http://127.0.0.1:8000`) y **enseña** lo que calcula el
Sistema 2. No recalcula nada, no forma parte del sistema evaluado y no está sellada. El planteamiento completo está en
`docs/PROMPT_DJANGO_APP.md`; este archivo explica cómo se instala, cómo se arranca y de dónde sale cada dato.

**Estado: terminada (fase 7, cierre, 01/01/2027).** Dependencias auditadas con `pip-audit` (apartado 10.1), registros
revisados sin nada sensible (apartado 9.1), todas las pruebas pasan (apartado 9), capturas finales de todas las pantallas
a 1366×768 y 1920×1080 (apartado 8) y una revisión independiente contra `docs/PROMPT_DJANGO_APP.md`. Todo en español:
también las abreviaturas de las cinco clases en las matrices y tablas (VF venta fuerte, V venta, M mantener, C compra,
CF compra fuerte; los archivos de la VM siguen con SS … SB).

**Fase 6 (las pestañas de febrero).** Las 14 pestañas tienen contenido. Las de enero (apartado 5.2) se ven en
los dos modos; las de febrero y las partes de febrero de Recomendaciones, Cartera real, Validación y Auditoría
(apartado 5.2 bis) se ven enteras con los datos del estudio de prueba (apartado 5.1) y, con la copia de los datos reales
que trae la sincronización (apartado 5.3), salen con candado hasta el 01/02/2027.

**Fases 2 y 3 (usuarios y Trade Republic de verdad).** Funcionan el inicio de sesión con bloqueo por
intentos, el registro completo (código de alta, usuario, contraseña, teléfono y PIN, comprobados con Trade Republic
antes de guardarlos en Key Vault, que la aplicación busca sola), la conexión real con Trade Republic al entrar (con la
notificación en el móvil y la sesión renovada para la VM), «Cambiar el teléfono y el PIN», la recuperación con códigos
de un solo uso, Mi cuenta, la pantalla para elegir los datos, el panel con las 14 pestañas, la sombra en el
modo real, la galería de componentes (`--dev`) y las órdenes de la VM.

## 1. Reglas que la aplicación no rompe

- **Trade Republic solo en lectura.** La aplicación no importa `pytr`: la conexión real usa las funciones de
  `trade_republic/tr_lectura.py`, el único que lo importa, con sus mismos bloqueos (ninguna orden de compra ni de
  venta, solo las rutas de entrar y leer, y solo hacia Trade Republic). La aplicación solo inicia sesión: no lee la
  cartera, eso lo hace la VM.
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
argon2-cffi 25.1.0 y plotly 7.3.0.

**pytr 0.4.10**, para la conexión real con Trade Republic, se instala aparte y comprobando su huella, como explica
`trade_republic/requirements_tr.txt` (con `--demo` no hace falta):

```powershell
django_app\.venv\Scripts\python -m pip download --no-deps pytr==0.4.10 -d django_app\datos_locales\ruedas
(Get-FileHash django_app\datos_locales\ruedas\pytr-0.4.10-py3-none-any.whl -Algorithm SHA256).Hash
# tiene que salir CFDD2A8F5426B28F59B21405916B0C348D10006F22FF4AEFA715B34DFDAA5DD6
django_app\.venv\Scripts\python -m pip install --no-deps django_app\datos_locales\ruedas\pytr-0.4.10-py3-none-any.whl
```

`django_app/.venv/`, `django_app/datos_locales/` (base de datos, clave de Django, registros, copia de Azure) y
`django_app/capturas/reales/` están en `.gitignore`.

## 3. Usuarios

### 3.1 Crear un usuario (pantalla «Crear un nuevo usuario»)

Para que nadie más cree usuarios en el portátil, el alta pide un **código de alta** que solo sale en la consola:

```powershell
django_app\.venv\Scripts\python django_app\run_django_app.py --codigo-alta
```

Imprime un código `XXXX-XXXX-XXXX` que vale **15 minutos** y para **un solo usuario** (no arranca el servidor). Antes,
comprueba que hay una sesión de Azure con `az account show` (si no, `az login`). Con la aplicación arrancada, en «Crear
un nuevo usuario» se rellenan:

- **Código de alta.**
- **Tu usuario:** **Nombre** (el que se ve arriba a la derecha), **Usuario**, **Contraseña** y **Repite la
  contraseña** (al menos 12 caracteres, que no sea común ni solo números; se guarda con Argon2).
- **Cuenta de Trade Republic:** el **Teléfono** con el prefijo (`+34…`) y el **PIN** de 4 cifras.

El Key Vault no se escribe: la aplicación lo busca sola en tu Azure con tu `az login` (es el `kv-tfg2-…` del grupo
`rg-tfg-sistema2`) y lo enseña debajo del PIN («Se guardan en el Key Vault kv-tfg2-…»). Si no lo encuentra, lo dice
ahí mismo (apartado 3.4).

Al pulsar «Crear usuario»:
1. Pasa a la pantalla del anillo y **te llega una notificación de Trade Republic al móvil**. Confírmala. Si tu cuenta
   usa una app de autenticación, pide su código de 6 cifras.
2. **Solo cuando la confirmas**, la aplicación guarda en Key Vault el teléfono (`tr-telefono`), el PIN (`tr-pin`) y la
   sesión para la VM (`tr-sesion`), crea el usuario y te deja dentro: el anillo se pone en verde. Una sola
   notificación sirve para el alta y para la primera entrada.
3. Si Trade Republic no acepta el teléfono o el PIN, la rechazas o se acaba el tiempo, **no se guarda nada, no se crea
   el usuario ni se gasta el código**: «Volver al formulario» y se repite.
4. Salen **una sola vez** los **10 códigos de recuperación**, con «Descargar en .txt». Marca «Los he guardado» y
   «Continuar» lleva a elegir los datos. Guárdalos fuera del portátil (en papel o en tu gestor de contraseñas).

En la base de datos solo quedan el nombre, el usuario, el hash de la contraseña, el Key Vault, los nombres de los
secretos y el teléfono enmascarado (`+34 6** *** *12`). El teléfono y el PIN no se guardan en el portátil.

Con `--demo`, Trade Republic y Key Vault son dobles en memoria: no se toca Azure ni llega nada al móvil.

### 3.2 Iniciar sesión y bloqueo

El error es siempre «Usuario o contraseña incorrectos». **5 fallos con el mismo usuario en 15 minutos lo bloquean 15
minutos** (contados desde el quinto), exista el usuario o no, y sin distinguir mayúsculas. Un acierto reinicia la
cuenta. Cada intento queda anotado en la base de datos local (fecha, usuario escrito y resultado), nunca la
contraseña.

### 3.3 ¿Has olvidado tu contraseña?

En «¿Has olvidado tu contraseña?»: usuario, un código de recuperación (`XXXX-XXXX`; da igual en minúsculas o con
espacios), la nueva contraseña y repetirla. Cada código sirve una vez; al usarlo, el inicio de sesión dice cuántos
quedan. Cuenta para el mismo bloqueo que el inicio de sesión. Si no quedan códigos, o estás bloqueado y no quieres
esperar, cámbiala desde la consola (también libera el bloqueo):

```powershell
django_app\.venv\Scripts\python django_app\run_django_app.py --cambiar-contrasena <usuario>
```

### 3.4 Si Key Vault o Trade Republic fallan

| Lo que dice la pantalla | Qué hacer |
| --- | --- |
| «No hay una sesión de Azure válida… ejecuta az login» | `az login` en un terminal, entra con tu cuenta y repite |
| «No encuentro el Key Vault del sistema en tu Azure…» | Comprueba con `az account show` que has entrado con la cuenta del TFG. Si tienes más de uno, pon el bueno en la variable `TFG_KEY_VAULT` antes de arrancar |
| «Tu usuario de Azure no tiene permiso…» | Da el rol con la orden que sale en la pantalla (rol *Key Vault Secrets Officer* sobre ese Key Vault) |
| «No se ha podido llegar a Azure / a Key Vault…» | Sin Internet o el antivirus intercepta la conexión: en Avast, excepción del Escudo web para `*.vault.azure.net` y `management.azure.com` |
| «Trade Republic no ha aceptado ese teléfono y ese PIN» (alta) o «…el teléfono o el PIN guardados» (al entrar) | Revísalos. Si los cambiaste en Trade Republic, «Cambiar el teléfono y el PIN» (apartado 3.5) |
| «Has rechazado el inicio de sesión» / «Se ha acabado el tiempo» / «La notificación ha caducado» | «Reintentar» y confirma la notificación en el móvil antes de que acabe la cuenta atrás |
| «Trade Republic pide esperar» | Demasiados intentos seguidos: espera unos minutos |
| «De 23:00 a 23:30 la VM está leyendo tu cartera…» | De 23:00 a 23:30, de lunes a viernes: espera a las 23:30 (apartado 3.6) |

### 3.5 Mi cuenta

En el menú del usuario (arriba a la derecha) → **Mi cuenta**: tu nombre, usuario, teléfono enmascarado, Key Vault y
cuántos códigos de recuperación te quedan; **cambiar la contraseña** (pide la actual) y **generar códigos nuevos**
(pide la contraseña actual, anula los anteriores y enseña los nuevos una sola vez). También se cierra sesión desde
ahí. En el mismo menú está el **Historial** de sincronizaciones (apartado 5.3).

**Cambiar el teléfono y el PIN** (en Mi cuenta, y también en el anillo rojo si Trade Republic ya no acepta los
guardados): pide la contraseña de la aplicación, el teléfono y el PIN nuevos. Trade Republic los comprueba con una
notificación al móvil y **solo si la confirmas** se sustituyen en Key Vault; si no, se quedan los de antes.

### 3.6 La conexión con Trade Republic al entrar

Después del usuario y la contraseña, la aplicación lee el teléfono y el PIN de Key Vault e inicia sesión en Trade
Republic (solo lectura): **te llega la notificación al móvil** y el anillo espera con la cuenta atrás (2 minutos). Se
pone en verde y entras **solo cuando la confirmas**; si la rechazas o se acaba el tiempo, se pone en rojo con
«Reintentar», «Cambiar el teléfono y el PIN» y «Cerrar sesión».

- **Cada entrada renueva la sesión que usa la VM** (`tr-sesion` en Key Vault, válida 24 horas). Sustituye a
  `trade_republic/renovar_sesion.ps1`, que queda de reserva. La barra superior dice hasta cuándo vale.
- **De 23:00 a 23:30, de lunes a viernes**, la VM está leyendo tu cartera con la sesión guardada (a las 23:05, justo
  después del cierre de Trade Republic), y una sesión nueva la cortaría. En esa franja la aplicación no pide otra: si la
  guardada sigue valiendo, entras con ella sin notificación («Sesión actual, no renovada»); si no, te pide esperar a las
  23:30. El alta y «Cambiar el teléfono y el PIN» también esperan. Antes de las 23:00 sí puedes entrar aunque la VM esté
  encendida (por ejemplo, tras el aviso de las 22:33): la VM vuelve a mirar la sesión a las 23:00. Por la mañana no hace
  falta esperar: la VM solo manda el PDF. Hasta el 30/12/2026 la lectura era por la mañana, de 07:30 a 08:30.
- Las cookies de la sesión solo pasan por una carpeta temporal que se borra al terminar, y la aplicación nunca enseña
  el texto de un error de Trade Republic: solo el motivo en claro.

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
| `--sin-sincronizar` | No sincroniza los datos reales al elegirlos (se sincronizan con «Actualizar datos») |
| `--suscripcion ID` | Con las órdenes de la VM: la suscripción de Azure (si no, la del grupo `rg-tfg-sistema2`) |
| `--generar-demo` | (Re)genera el estudio de prueba en `django_app/datos_demo/` (unos 25 minutos; apartado 5.1) y termina |
| `--generar-demo --validacion-completa` | Igual, y además pasa la validación entera de la LoD2 sobre el estudio de prueba (repetibilidad, sensibilidad, adecuación…) con su sello: unos 45 minutos más |
| `--codigo-alta` | Código de un solo uso, válido 15 minutos, para crear un usuario (apartado 3.1; no arranca el servidor) |
| `--cambiar-contrasena USUARIO` | Cambia la contraseña desde la consola (apartado 3.3; no arranca el servidor) |
| `--estado-vm`, `--encender-vm`, `--apagar-vm [--forzar]` | La VM, sin arrancar el servidor (apartado 6) |

**El recorrido al entrar:**
1. Iniciar sesión. Un error dice siempre «Usuario o contraseña incorrectos», sin decir cuál de los dos falla.
2. Conexión con Trade Republic (solo lectura): te llega la notificación al móvil y un anillo con la cuenta atrás
   espera a que la confirmes, con tu teléfono enmascarado debajo (apartado 3.6). Con `--demo` es simulada y lo dice
   en un aviso ámbar.
3. Elegir los datos: «Datos de prueba» o «Datos reales». Se puede cambiar en cualquier momento con la pastilla de
   la barra superior.

Cerrar sesión vacía la sesión entera: al volver a entrar se piden otra vez Trade Republic y el modo.

## 5. Qué se ve en cada modo

| | Datos de prueba | Datos reales |
| --- | --- | --- |
| Origen | `django_app/datos_demo/` (apartado 5.1) | `django_app/datos_locales/`: copia de los contenedores `respaldo` y `obsidian` (apartado 5.3) |
| Franja superior | «DATOS DE PRUEBA · NO SON DEL ESTUDIO» | Ninguna |
| Pestañas de resultados | Abiertas | Bloqueadas hasta el 01/02/2027 |
| Informes completos de los analistas | Sí (sintéticos) | No en enero (en sombra; decisión de Javier del 28/12) |
| Descargas (PNG, SVG, CSV) | Llevan la marca y el sufijo `_DATOS_DE_PRUEBA` | Sin marca |
| Línea de frescura (barra superior) | «Datos de prueba · generados el …» | «Ventana de la mañana del 26/01, sincronizado a las 09:14» |
| «Actualizar datos» | No hay (no hay nada que sincronizar) | Sincroniza con Azure (apartado 5.3) |

Las pestañas **Recomendaciones, Cartera real, Validación y Auditoría** son parciales: en enero se ve lo que no está en
sombra (por ejemplo, el sello, la parada y el inventario en Validación) y el resto se abre el 01/02/2027.

### 5.1 El estudio de prueba (`django_app/datos_demo/`)

Un estudio entero **inventado**, con las mismas rutas y el mismo formato que el de verdad, de enero a finales de
febrero de 2027: las 21 noches de decisión de enero con los 10 valores, y en febrero las etiquetas, los contrastes, el
dictamen y el informe de la LoD3. Así, durante enero, todas las pestañas (también las de febrero) se ven llenas para
preparar la memoria de demostración, sin enseñar nada del estudio real.

- **Qué se inventa:** solo lo que en la VM viene de fuera: precios (paseos aleatorios), informes de los agentes
  (empiezan por «DATOS DE PRUEBA»), diario, Investing, consenso, cartera de Trade Republic y estado de la VM.
- **Qué se calcula:** todo lo demás, con los scripts de siempre del repositorio lanzados como en la VM y sin red
  (libro de carteras, fichas de tesis, límites, riesgo, backtesting, señales puntuadas, contrastes, rendimiento,
  humano en el bucle, cadena de la LoD3, PDF…). Una sola forma de medir: la aplicación no calcula ninguna cifra.
- **Neutro:** ninguna fuente sabe nada del futuro y ninguna cartera gana por construcción. Con la semilla fija
  (20270256) todos los contrastes salen «no concluyentes» y ninguna fuente se relaciona con la rentabilidad a 5
  sesiones. Dos pruebas lo vigilan: una comprueba en el generador que el PM, el humano e Investing no se relacionan con
  la rentabilidad y reparten los niveles igual; la otra, si existe `datos_demo/`, que los contrastes de H1–H4 del
  estudio generado salen «No concluyente». Verlos no enseña nada sobre el resultado de enero (H4).
- **Hora del estudio:** los scripts corren con el reloj fijado en la noche o la mañana que se simula
  (`tfg_engine/datos/reloj.py`), así que los PDF, las capturas y los sellos llevan fechas de 2027. El «hoy» del
  estudio de prueba es el 05/03/2027.
- **Cómo se genera:** la primera vez que arrancas la aplicación sin datos de prueba se generan solos en segundo plano
  (la línea de frescura dice «generándose»). Para rehacerlos:

  ```powershell
  django_app\.venv\Scripts\python django_app\run_django_app.py --generar-demo
  ```

  Tarda unos 25 minutos (4 son del backtesting de diez años) y ocupa unos 100 MB. Con `--validacion-completa` corre
  también la validación entera de la LoD2 (unos 45 minutos más), que rellena la parte de febrero de Validación.
  Lo que en la VM escribe un modelo de lenguaje (repetibilidad, sensibilidad, inyecciones) se genera con respuestas
  inventadas y marcadas, sin llamar a la API. Se genera en su sitio y el
  anterior se aparta en `datos_demo.anterior/` hasta terminar: si algo falla, vuelve el anterior. `_demo/demo.json`
  dice cuándo, con qué semilla y qué pasos fallaron, y `_demo/registros/` guarda la salida de cada script. Ninguna
  de las dos carpetas se sube a git: con la misma semilla salen los mismos datos.

### 5.2 Las pestañas de enero (fase 5)

Las siete pestañas que se pueden ver durante el estudio, en los dos modos. Las cifras salen de los lectores de
`tfg_engine` (que llaman a `tfg.comun`, `api_key/coste.py` y a los scripts de la VM): la aplicación no calcula nada.

| Pestaña | Qué enseña |
| --- | --- |
| **Inicio** | Barra de estado (día para el que valen las recomendaciones y noche en que se decidieron, próxima ventana de la VM, parada de la LoD2 y sesión de Trade Republic que tiene la VM), cuatro tarjetas (recomendaciones del día, gasto de la API frente a 35 $, gasto de Azure frente a 12 € y cadena de la LoD3), las 10 fichas con el cambio frente al día anterior, la convicción y el horizonte en sesiones, y la cuadrícula de las últimas 7 ventanas |
| **Recomendaciones** | Día y valor en una fila de filtros: se busca por el **día para el que valen** las recomendaciones (el del PDF de las 08:00), no por la noche en que las decidieron los agentes, que se dice al lado (desde el 31/12/2026; `?fecha=<noche>` sigue valiendo); la tabla del día (rating, cambio, entrada, stop, precio objetivo, divisa, horizonte en sesiones y convicción); la ficha del PM (precio objetivo, horizonte, convicción y plazo) y el plan del trader, todo lo fijo en español con las palabras del PDF (`pdf_diario.conviccion_es`, `horizonte_sesiones`, `precio_objetivo` y `plan_trader_es`); el mapa de ratings valor × día y la escalera del valor; la nota de tesis de Obsidian (solo lectura, sin HTML); el PDF del día para descargar (`recomendaciones_<día>.pdf`); y el **informe completo de los agentes**: con los datos de prueba se ve entero; con los reales, candado hasta el 01/02/2027 |
| **Mi diario** | Anotar una decisión o la señal de Investing en **dos pasos**: «Revisar» comprueba la fila con las reglas de `maquina_virtual/portatil/diario.py` sobre una copia temporal y la enseña; «Confirmar» la añade al final (nunca cambia una fila). «Subir a la VM» copia los dos archivos al contenedor `diario` con tu `az login`, y la tabla de estado dice si cada archivo está pendiente, subido, aceptado o rechazado por la VM (y por qué). **Con los datos de prueba los formularios están desactivados** y no se escribe ni se sube nada |
| **Cartera real** | Posiciones de la última lectura (o la elegida) valoradas al último cierre de Yahoo en euros (`bo/libro_carteras/precios/`), pesos con el efectivo y las excepciones de la conciliación. El riesgo de la cartera real, desde el 01/02/2027 |
| **Operación y costes** | Por mes: gasto diario de la rutina y de las pruebas frente a sus topes, acumulado del mes con su proyección frente a 35 $, coste medio por análisis frente al de corte de la regla del §7 (≈ 0,165 $), Azure frente a 12 €, las cuadrículas de las rutinas de noche, mañana y día 1 con la hora de cada paso, la sesión de Trade Republic que vio la VM cada día, tus conexiones desde la aplicación, la última copia a Blob y los avisos al móvil. Con los datos reales en enero, el gasto sale de los resúmenes diarios de la VM (los registros de llamadas están en sombra) |
| **Validación** (parte de enero) | Parada de la LoD2, comprobaciones de que lo que corre es lo validado, seguimiento visible, inventario de los 30 modelos e historial de la parada. Los resultados de la validación, desde el 01/02/2027 |
| **Auditoría** (parte de enero) | La cadena de huellas de la LoD3, con cada eslabón comprobado con la misma función que usa la VM |

- **El diario del portátil** está en la carpeta `diario` junto al repositorio (la misma que usa
  `python -m maquina_virtual.portatil.diario`). Si lo tienes en otro sitio, pon su ruta en la variable `TFG_DIARIO`
  antes de arrancar. La aplicación solo lo abre con los datos reales.
- **Conexiones con Trade Republic:** cada entrada correcta en la aplicación (y el alta y el cambio del teléfono y el
  PIN) se anota en la base de datos local con la hora y hasta cuándo vale la sesión guardada para la VM. Nunca el
  teléfono ni la sesión.
- **Gráficos:** pasa el ratón para ver cada valor, «Ver tabla» enseña los datos y la barra de cada gráfico descarga
  PNG o SVG; las tablas se filtran, se ordenan y se descargan en CSV (con el nombre original de cada columna, aunque
  la pantalla enseñe una cabecera en español).
- **Fechas de las ventanas:** las cuadrículas y la línea de frescura enseñan el día en que corrió cada ventana. En los
  archivos de la VM, la rutina de la mañana lleva la fecha de los agentes de la noche anterior (`rutina.sh`), así que
  `rutina_manana_2026-12-28.json` es la mañana del 29/12.
- **Informes de los agentes:** las tablas de markdown se ven como tablas y los ratings del Research Manager, el Trader
  y el PM con su nombre y su color; todo el texto se escapa (nunca se interpreta HTML que venga en los archivos).
- **Todo en español (desde el 31/12/2026):** los archivos de la VM guardan en inglés lo que leen los agentes y los
  scripts (las escalas Buy… Sell y Strong Buy… Strong Sell, la convicción low/medium/high, los nombres de los agentes,
  «Siempre Hold», True/False). La aplicación no los cambia: `tfg_engine/idioma.py` los traduce solo al enseñarlos
  (celdas, cabeceras, selectores, gráficos e informes de la LoD2, la LoD3 y el Middle Office; filtros `es` y
  `frase_es`). El texto de los agentes no pasa por ahí: desde la noche del 31/12/2026 lo escriben en español; el de
  las noches anteriores sigue en inglés. Del texto de los agentes solo se traduce el nombre del que habla en los
  debates («Bull Analyst:» → «Investigador alcista:»), que lo pone TradingAgents. Se quedan como están los nombres
  propios y de métodos (Sharpe, VaR, Kupiec, Model Confidence Set, backtesting, Front/Middle/Back Office, Trader).
  Los textos inventados del estudio de prueba (`tfg_engine/datos/demo_textos.py`) siguen la misma forma: el texto en
  español y las líneas que lee el programa («**Rating**: Hold») en inglés.

### 5.2 bis Las pestañas de febrero (fase 6)

Lo que está en sombra durante enero (H4). **Con los datos de prueba se ve entero desde el primer día**, para escribir la
memoria de demostración; **con los datos reales sale con candado hasta el 01/02/2027** y la aplicación ni siquiera abre
esos archivos. Las cifras salen de los archivos que escriben los scripts de la VM y de las funciones de `tfg.comun`
(rendimiento, estadística, libro): la aplicación no recalcula ninguna métrica.

| Pestaña | Qué enseña |
| --- | --- |
| **Rendimiento** | Curvas de las carteras del libro frente a comprar y mantener, métricas de `tfg.comun.rendimiento` y caídas |
| **Aciertos y matrices** | Aciertos por fuente con las etiquetas a 15 sesiones, matrices de confusión de cinco niveles y su comparación |
| **Hipótesis** | Contrastes principales y secundarios con su p calibrado, intervalo y dictamen, sensibilidad sin las decisiones fallidas, efecto mínimo detectable y potencia. Con los datos reales, «provisional» hasta el análisis final del 24/02 |
| **Contraste de fuentes** | El concurso de fuentes (agentes, humano, Investing y modelos de referencia) con sus contrastes |
| **Riesgo de mercado** | VaR y ES de cada cartera por método y nivel, P&L frente al VaR, Kupiec, Christoffersen, semáforo de Basilea y Acerbi |
| **Límites y alertas** | Línea de tiempo de los cortacircuitos por valor (con sus dos variantes), riesgo por operación y alertas del Middle Office |
| **Modelos de referencia** | Mapa de señales modelo × fecha, coincidencia de cada modelo con el PM y la calibración congelada |
| **Recomendaciones** (febrero) | Precio del valor con el rating del PM sobre el cierre de la noche en que se decidió (la tabla, por día) y si acertó con su etiqueta (se conoce 15 sesiones después) |
| **Cartera real** (febrero) | VaR y ES de tu cartera por método y nivel frente a su P&L real o hipotético, excepciones y backtesting |
| **Validación** (febrero) | Dictamen A–F, seguimiento indicador × fecha, adecuación inicial y final modelo × punto, repetibilidad, sensibilidad, fidelidad de las cifras y anticipación |
| **Auditoría** (febrero) | El informe de la LoD3: dictamen, hallazgos por apartado y gravedad (con filtro) y el informe entero |

- **Descargas:** cada gráfico en PNG o SVG y cada tabla en CSV; con los datos de prueba llevan la marca «DATOS DE PRUEBA».
- **Lo que no se enseña:** la matriz de correlaciones del motor de riesgo, porque el script sellado no la guarda.
- **Informe de la LoD3:** el estudio de prueba trae el del 01/02 (en la VM se vuelve a escribir el 24/02). En el de
  prueba no se comprueba el sello contra el repositorio sellado, porque no hay copia de ese repositorio: sale como
  hallazgo de gravedad media.

### 5.3 Los datos reales: sincronización e historial (`django_app/datos_locales/`)

- **Cuándo:** al elegir «Datos reales» (salvo con `--sin-sincronizar`) y cada vez que pulsas **«Actualizar datos»**.
  Corre en segundo plano: la línea de frescura dice «Sincronizando con Azure…» y la página se recarga sola al acabar.
- **Qué trae:** solo lo que ha cambiado (compara la huella MD5 de cada archivo con la que guarda Azure), de los
  contenedores `respaldo` y `obsidian`. **Antes del 01/02/2027 no pide a Azure nada de lo que está en sombra:** ni
  siquiera lista esas carpetas. Ese día, la siguiente sincronización trae el resto.
- **Copia intocable:** cada archivo queda de solo lectura; el que se sustituye se guarda antes en
  `datos_locales/versiones/` con su SHA-256 por nombre.
- **Historial** (menú del usuario → Historial): cada sincronización con su hora, su resultado, cuántos archivos ha
  bajado y la huella SHA-256 de su manifiesto (`datos_locales/sincronizaciones/`). Con **«Ver así»** la aplicación
  enseña los datos tal como estaban en esa sincronización (se rehacen en `datos_locales/historial/`; la sombra se sigue
  aplicando) hasta que pulsas «Volver a los datos actuales».
- **Si falla:** la línea de frescura dice por qué (sin `az login`, falta un permiso, Avast intercepta la conexión…) y
  la copia anterior sigue valiendo. Los archivos que fallan se reintentan la vez siguiente.
- La cuenta de almacenamiento la busca sola en el grupo `rg-tfg-sistema2` con tu `az login` (o la variable
  `TFG_STORAGE`); no hay que escribir su nombre en ningún sitio.

## 6. Encender y apagar la VM

Con tu `az login` (la aplicación usa `azure-identity`, sin guardar nada):

```powershell
django_app\.venv\Scripts\python django_app\run_django_app.py --estado-vm
django_app\.venv\Scripts\python django_app\run_django_app.py --encender-vm
django_app\.venv\Scripts\python django_app\run_django_app.py --apagar-vm
```

`--apagar-vm` **no apaga en mitad de una ventana de la rutina** (lunes a viernes de 22:25 a 23:30 y de 07:40 a 08:30, y el
día 1 de 09:00 a 13:30): dice qué ventana es y termina sin tocar nada. Solo con `--forzar` lo hace.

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

## 7. Permisos de Azure

Tu usuario necesita:
- ver los recursos del grupo `rg-tfg-sistema2` (rol *Lector* o más sobre la suscripción; como propietario ya lo
  tienes), para encontrar el Key Vault;
- leer y escribir los secretos `tr-telefono`, `tr-pin` y `tr-sesion` (ya los tiene con el rol *Key Vault Secrets
  Officer*: el alta, la entrada y «Cambiar el teléfono y el PIN» los usan);
- *Storage Blob Data Reader* sobre los contenedores `respaldo` y `obsidian`;
- *Storage Blob Data Contributor* sobre `diario`.

Desde el 29/12/2026 tu usuario ya los tiene todos. **Ojo:** el permiso de lectura sobre `respaldo` deja a tu usuario
de Azure leer el contenedor entero, también lo que está en sombra. La aplicación no lo descarga hasta el 01/02, pero
en enero **no abras ese contenedor por tu cuenta** (portal de Azure, Storage Explorer o `az storage blob`).

Si falta uno, la aplicación dirá cuál y con qué orden se da, sin fallar entera. La orden tiene esta forma
(`<cuenta>` es la cuenta de almacenamiento del sistema, la que empieza por `sttfg2`):

```powershell
$yo = az ad signed-in-user show --query id -o tsv
$cuenta = az storage account show -g rg-tfg-sistema2 -n <cuenta> --query id -o tsv
az role assignment create --assignee $yo --role "Storage Blob Data Reader" --scope "$cuenta/blobServices/default/containers/respaldo"
```

## 8. Capturas y repositorio público

- `django_app/capturas/` guarda las capturas del modo de prueba, y esas sí se suben a git. Las finales (fase 7) son de
  todas las pantallas a 1366×768 y 1920×1080: acceso (01), Trade Republic (02), elegir los datos (03), alta (10),
  recuperación (12), Mi cuenta (13), Historial (17) y las 14 pestañas (04, 06 y 20–31). Las de los estados que piden
  pasos a mano (errores del alta, códigos, cambio de teléfono y PIN, error de Trade Republic, 10–16 sueltas) son de la
  fase 2. Se hicieron con `--demo` en otro puerto y un usuario temporal sin contraseña con una sesión hecha a mano, que
  se borró al terminar: nunca con tu usuario ni con Trade Republic de verdad.
- `django_app/capturas/reales/` guarda las del modo real. Está en `.gitignore`, porque enseñarían tu cartera y tus
  decisiones.

## 9. Pruebas

```powershell
$env:PYTHONUTF8 = "1"
django_app\.venv\Scripts\python django_app\inst\django\manage.py test myapp
```

Corren sin red ni Azure. Comprueban el acceso, el paso obligatorio, los modos, la sombra, la seguridad (cabeceras,
CSP, filtro de registros), las pantallas, la estructura (nadie importa pytr, el motor no depende de Django), las
órdenes de la VM con un Azure falso y los usuarios y Trade Republic con un Key Vault y un Trade Republic falsos:
bloqueo tras 5 intentos, alta sin código imposible, código de alta de un solo uso y caducado a los 15 minutos, alta
que solo guarda y crea el usuario si Trade Republic acepta y confirmas, teléfono y PIN solo en Key Vault (un volcado
de la base de datos y de los registros no los encuentra), entrada que solo se pone en verde al confirmar y renueva la
sesión, cada motivo de error sin enseñar detalles, la franja de la mañana, el código de la app de autenticación,
«Cambiar el teléfono y el PIN», que el cliente de pytr lleva los bloqueos de `tr_lectura.py` (ninguna orden), que las
cookies temporales se borran, la búsqueda del Key Vault, la recuperación con un código que no sirve dos veces, Mi
cuenta, la consola y que los nombres de los secretos son los de `tr_lectura.py`. Y los datos (fase 4): el estudio de
prueba se genera con su marca y sin salir de su carpeta, el generador nunca mira la copia real, los agentes, el humano
e Investing no aciertan más que el azar, los lectores de cada oficina leen el estudio de prueba, con la copia real lo
que está en sombra no se abre en enero, el reloj fijado, y la sincronización con un Blob falso (solo baja lo visible,
solo lo que cambia, de solo lectura, con versiones, manifiesto, «Ver así» y errores explicados). Y las pestañas
de enero (fase 5): las siete tienen contenido con los datos de prueba, con los reales en enero no hay errores de
sombra y el informe completo y las partes de febrero salen con candado, el gasto cuadra con `api_key/coste.py`, el
diario solo añade filas al final (y nunca con los datos de prueba), el PDF se descarga, el modo de prueba no abre
ningún archivo de `datos_locales` ni del diario del portátil, la cadena de la LoD3 detecta un eslabón cambiado y
cada conexión con Trade Republic se anota. Y las pestañas de febrero (fase 6): todas se ven con los datos de prueba sin
textos de fase, las excepciones del P&L frente al VaR, las tarjetas, la auditoría, el precio con los ratings, las
alertas de las propuestas, y con los datos reales en enero salen con candado sin abrir ningún archivo en sombra y se
ven enteras desde el 01/02. Y el cierre (fase 7, `test_cierre.py`): las clases salen en español en las matrices, las
barras y las tablas de los informes; las pruebas no escriben en el registro real de la aplicación; una conexión simulada
(`--demo`) no vale al arrancar sin `--demo`; el Historial solo enseña sincronizaciones con los datos reales y un id raro
no da un error; al cambiar de modo se vacía la vista previa del diario; CSRF de verdad; waitress solo en `127.0.0.1`;
el aviso si cambia `FIN_SOMBRA`; las órdenes de la VM sin red dan un mensaje claro; y, si existe `datos_demo/`, las 14
pestañas del estudio de prueba completo se ven sin ningún lector que falle, las de resultados tienen gráficos y los
contrastes principales salen «No concluyente» (sin `datos_demo/` esas tres se saltan). Son 211. Después de cualquier
cambio, pasa también las tres pruebas del repositorio que pide `CLAUDE.md`.

### 9.1 Registros

La aplicación escribe en `django_app/datos_locales/registros/app.log` (hasta 2 MB, con 5 copias al rotar; fuera de
git). Antes de escribir, el filtro `TachaSensible` tacha lo que parezca un teléfono, un PIN, una cookie o un token, y
de una excepción solo deja su tipo. La revisión de la fase 7 (01/01/2027) barrió el registro y la base de datos local
buscando teléfonos, PIN, cookies, tokens, contraseñas y correos: nada en el registro. En la base solo está tu nombre de
usuario (que es tu correo, porque así lo elegiste) en la tabla de usuarios y en la de intentos de acceso; el teléfono y
el PIN no están (solo el teléfono enmascarado), y las contraseñas y los códigos van con hash. Las pruebas ya no
escriben en ese registro (`manage.py test` lo cambia por uno nulo).

## 10. Recursos de terceros, servidos sin Internet

Revisados y comprobados antes de meterlos (regla de `CLAUDE.md`):

| Archivo | Origen y licencia | SHA-256 |
| --- | --- | --- |
| `static/myapp/vendor/plotly.min.js` | plotly.js 4.4.0, copiado del paquete plotly 7.3.0 (MIT) | `4b29097454a18212a93c807946f475714bbc18c54cada8ae062589156330013f` |
| `static/myapp/fuentes/inter-latin-variable.woff2` | @fontsource-variable/inter 6.0.1 (OFL 1.1) | `547e20084dd8c790810ed9d511253308763e1843eaf701fcb2119e6f317074fc` |
| `static/myapp/fuentes/jetbrains-mono-latin-variable.woff2` | @fontsource-variable/jetbrains-mono 6.0.1 (OFL 1.1) | `71994b58182d2fc513ba3b7b540a23e4c9b27f75012c14c330229ee7ad0f228a` |

Las dos fuentes se comprobaron además con la huella sha512 que publica npm, y coinciden. Las licencias están junto a
cada archivo. Para comprobarlas: `Get-FileHash <archivo> -Algorithm SHA256`.

### 10.1 Auditoría de dependencias (`pip-audit`)

El 01/01/2027 se pasó `pip-audit` 2.10.1 sobre las 83 librerías del entorno de la aplicación, con sus versiones
exactas (solo se mandan a internet los nombres y las versiones). Resultado: **una vulnerabilidad conocida, que no
afecta a la aplicación**.

- **Pillow 13.0.0, CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9), sin versión corregida todavía.** `ImageMath` se cuelga al
  dividir el entero más pequeño entre −1, con una imagen TIFF preparada. Pillow llega como dependencia de matplotlib
  y reportlab; ni la aplicación ni el repositorio usan `ImageMath` ni abren imágenes de fuera. Cuando salga la versión
  corregida, se sube en el entorno y se vuelven a pasar las pruebas.

Para repetirla (en un entorno aparte, para no mezclar pip-audit con la aplicación):

```powershell
py -3.12 -m venv $env:TEMP\audit; & $env:TEMP\audit\Scripts\python -m pip install pip-audit
django_app\.venv\Scripts\python -m pip freeze --all > $env:TEMP\congelado.txt   # cambia la línea de pytr por pytr==0.4.10
& $env:TEMP\audit\Scripts\pip-audit -r $env:TEMP\congelado.txt --no-deps --disable-pip
```

## 11. Inventario de salidas (fase 0)

De dónde sale cada dato. Es la misma lista que `tfg_engine/datos/rutas.py`, generada desde él; si cambia una, cambia
la otra. Las rutas son relativas a `/srv/tfg` en la VM; en el portátil, a la copia local del contenedor `respaldo`
(o `obsidian`), y en el modo de prueba, a `django_app/datos_demo/`. `<fecha>`, `<valor>`, `<ventana>` e `<instante>`
son marcadores.

«Visible con los datos reales» dice desde cuándo se descarga: **siempre** o **desde el 01/02/2027** (sombra, H4).
Lo que está en sombra no llega al portátil antes de esa fecha.

| Salida | Pestañas | Ruta (relativa a /srv/tfg) | Formato | Script | Cuándo | Visible con los datos reales |
| --- | --- | --- | --- | --- | --- | --- |
| `recomendaciones` | inicio, recomendaciones | `intercambio/recomendaciones/<fecha>/<valor>.json` | JSON | `tfg/lod1_front_office/ejecutar_universo.py` | cada noche laborable, 22:35–23:00 | siempre |
| `agentes_estado` | inicio, operacion | `intercambio/estado/fo/agentes_<fecha>.json` | JSON | `tfg/lod1_front_office/ejecutar_universo.py` | cada noche laborable | siempre |
| `gasto_api` | inicio, operacion | `intercambio/estado/fo/gasto_api.json` | JSON (api_key.coste) | `tfg/lod1_front_office/ejecutar_universo.py` | cada noche laborable | siempre |
| `parada_fo` | inicio | `intercambio/parada/fo/ultima.txt` | texto | `tfg/lod1_front_office/antes_de_ejecutar.py` | cada noche laborable, 22:35 | siempre |
| `informes_analistas` | recomendaciones | `fo/.tradingagents/logs/` | JSON (full_states_log_*.json) | `TradingAgents (tfg-fo-agentes)` | cada noche laborable | desde el 01/02/2027 |
| `llamadas_api` | operacion | `fo/.tradingagents/llamadas/` | JSONL (mensajes y respuestas completos) | `TradingAgents (registro de llamadas del parche)` | cada noche laborable | desde el 01/02/2027 |
| `limites` | limites | `fo/limites/` | CSV y Markdown | `tfg/lod1_front_office/limites.py` | riesgo y cortacircuitos: cada noche | desde el 01/02/2027 |
| `modelos_referencia` | modelos | `fo/modelos_referencia/` | CSV y JSON (congelado/ y vivo/<instante>/) | `tfg/lod1_front_office/modelos_referencia.py` | cada noche laborable de enero | desde el 01/02/2027 |
| `tr_sesion` | inicio, operacion | `intercambio/estado/bo/tr_sesion.json` | JSON | `trade_republic/tr_lectura.py estado` | al empezar cada ventana (22:33, otra vez a las 23:00 si hace falta, y 07:47) | siempre |
| `cartera_real` | cartera-real | `bo/tr_lectura/<instante>/cartera_real.csv` | CSV (y movimientos.csv, ordenes_abiertas.csv) | `trade_republic/tr_lectura.py instantanea` | cada noche laborable, en el cierre del día | siempre |
| `conciliacion` | cartera-real | `bo/conciliacion/` | informe de excepciones C0–C6, sin rentabilidades | `tfg/lod1_back_office/conciliacion_back_office.py` | cada noche laborable, en el cierre del día | siempre |
| `registro_tesis` | recomendaciones | `bo/registro_tesis/` | CSV y JSONL (fichas, ledger y auditoría) | `tfg/lod1_back_office/registro_tesis.py` | cada noche laborable, en el cierre del día | desde el 01/02/2027 |
| `libro_carteras` | rendimiento, riesgo | `bo/libro_carteras/resultados/` | CSV (catalogo.csv, diario_*.csv) | `tfg/lod1_back_office/libro_carteras.py` | cada noche laborable, en el cierre del día | desde el 01/02/2027 |
| `precios` | cartera-real | `bo/libro_carteras/precios/<fecha>/<ticker>.csv` | CSV (Date, Close) | `tfg/lod1_back_office/libro_carteras.py` (`tfg.comun.precios`) | cada noche laborable, en el cierre del día | siempre (decisión de Javier del 29/12: solo para valorar la cartera real, sin gráficos de precios) |
| `consenso_yahoo` | fuentes | `bo/consenso_yahoo/` | CSV | `tfg/lod1_back_office/consenso_yahoo.py` | cada noche de enero, en el cierre del día; evaluación en febrero | desde el 01/02/2027 |
| `estr` | rendimiento | `bo/estr/estr.csv` | CSV (fecha, tipo en %) | `tfg/lod1_back_office/estr_bce.py` | cada noche laborable, en el cierre del día | desde el 01/02/2027 |
| `riesgo_cartera_real` | cartera-real, limites | `mo/alerta_cartera_real/` | JSON y CSV (registro.csv) | `tfg/lod2_middle_office/alerta_cartera_real.py` | cada noche laborable, en el cierre del día | desde el 01/02/2027 |
| `motor_riesgo` | riesgo | `mo/motor_riesgo/` | JSON y Markdown (sombra/<fecha>.json) | `tfg/lod2_middle_office/motor_riesgo.py` | cada noche laborable, en el cierre del día | desde el 01/02/2027 |
| `backtesting_var` | riesgo | `mo/backtesting_var/resultados/` | CSV y Markdown | `tfg/lod2_middle_office/backtesting_var.py` | el día 1 de cada mes | desde el 01/02/2027 |
| `costes_liquidez` | rendimiento | `mo/costes_liquidez/` | CSV | `tfg/lod2_middle_office/costes_liquidez.py` | congelado el 31/12/2026; sensibilidad en febrero | desde el 01/02/2027 |
| `parada_lod2` | inicio, validacion | `intercambio/parada/lod2/estado.json` | JSON | `tfg/lod2_validacion/gobierno/parada.py` | cada noche laborable, en el cierre del día | siempre |
| `historial_paradas` | validacion | `lod2/gobierno/parada/historial.csv` | CSV | `tfg/lod2_validacion/gobierno/parada.py` | cada noche laborable, en el cierre del día | siempre |
| `inventario` | validacion | `lod2/gobierno/inventario/inventario.json` | JSON (y inventario.csv) | `tfg/lod2_validacion/gobierno/inventario_modelos.py` | al sellar y el 24/02/2027 | siempre |
| `comprobaciones` | validacion | `lod2/gobierno/inventario/comprobaciones/` | JSON | `tfg/lod2_validacion/gobierno/inventario_modelos.py comprobar` | cada noche laborable, en el cierre del día | siempre |
| `seguimiento_visible` | validacion | `lod2/gobierno/seguimiento/visible/<fecha>.json` | JSON (y historial.csv) | `tfg/lod2_validacion/gobierno/seguimiento_modelos.py` | cada noche laborable, en el cierre del día | siempre |
| `seguimiento_sombra` | validacion | `lod2/gobierno/seguimiento/sombra/` | JSON | `tfg/lod2_validacion/gobierno/seguimiento_modelos.py` | cada noche laborable, en el cierre del día | desde el 01/02/2027 |
| `fichas_modelos` | validacion | `lod2/gobierno/inventario/fichas/` | Markdown | `tfg/lod2_validacion/gobierno/inventario_modelos.py fichas` | al sellar y el 24/02/2027 | desde el 01/02/2027 |
| `adecuacion` | validacion | `lod2/gobierno/adecuacion/` | JSON y CSV (dictamen) | `tfg/lod2_validacion/gobierno/adecuacion_modelos.py` | inicial el 31/12/2026; final el 24/02/2027 | desde el 01/02/2027 |
| `sello_lod2` | validacion | `lod2/validacion_lod2/` | JSON y Markdown (sello.json lleva el dictamen) | `tfg/lod2_validacion/riesgo_y_modelos/validacion_lod2.py` | al sellar; --comprobar cada noche, en el cierre del día | desde el 01/02/2027 |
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
| `cadena` | inicio, auditoria | `lod3/auditoria_lod3/cadena.csv` | CSV | `tfg/lod3_auditoria/auditoria_lod3.py cadena` | cada noche laborable, en el cierre del día | siempre |
| `cabeza` | inicio, auditoria | `lod3/publico/cabeza.txt` | texto | `tfg/lod3_auditoria/auditoria_lod3.py cadena` | cada noche laborable, en el cierre del día | siempre |
| `informe_lod3` | auditoria | `lod3/auditoria_lod3/informe_lod3.md` | Markdown | `tfg/lod3_auditoria/auditoria_lod3.py informe` | 01/02/2027 y 24/02/2027 | desde el 01/02/2027 |
| `rutina` | inicio, operacion | `intercambio/estado/vm/rutina_<ventana>_<fecha>.json` | JSON | `maquina_virtual/bin/rutina.sh` | en cada ventana | siempre |
| `diario_estado` | diario | `intercambio/estado/vm/diario.json` | JSON | `maquina_virtual/diario_desde_blob.py` | al empezar la ventana de la noche (22:31) | siempre |
| `diario` | diario | `intercambio/diario/` | CSV (diario_decisiones.csv, investing.csv y rechazados/) | `maquina_virtual/diario_desde_blob.py` | al empezar cada ventana | siempre |
| `gasto_azure` | inicio, operacion | `intercambio/estado/vm/gasto_azure.json` | JSON | `maquina_virtual/gasto_azure.py` | cada noche, al final de la rutina | siempre |
| `respaldo_estado` | operacion | `intercambio/estado/vm/respaldo.json` | JSON | `maquina_virtual/respaldo.py` | al final de la ventana de la noche (23:15) | siempre |
| `pdf_diario` | recomendaciones | `intercambio/telegram/<fecha>/recomendaciones_<sesion>.pdf` (los de antes del 31/12/2026, con la noche) | PDF | `n8n_telegram/pdf_diario.py` | cada mañana laborable, a las 08:00 | siempre |
| `avisos` | operacion | `intercambio/telegram/avisos_enviados.json` | JSON | `n8n_telegram/avisos.py` | en cada ventana | siempre |
| `obsidian` | recomendaciones | `intercambio/obsidian/ (contenedor obsidian)` | Markdown (notas de tesis y de memoria) | `registro_tesis.py y memoria_a_obsidian.py` | cada noche | siempre |

## 12. Dudas abiertas y decisiones de la fase 0

1. **El sello de la LoD2 lleva el dictamen.** `lod2/validacion_lod2/sello.json` incluye el dictamen y el recuento de
   pruebas superadas y fallidas, así que está en sombra. En enero, el estado del sello que se enseña sale de la parada
   (`intercambio/parada/lod2/estado.json`) y de las comprobaciones del inventario, que no dicen si el modelo supera la
   validación.
2. **Los registros de llamadas de la API llevan los informes completos.** `fo/.tradingagents/llamadas/*.jsonl`
   guardan los mensajes y las respuestas enteras de los analistas, así que están en sombra. En enero, el gasto de la
   API sale de `intercambio/estado/fo/gasto_api.json`, que ya calcula `api_key.coste` en la VM.
3. **Usuarios.** Desde la fase 2 hay alta propia (apartado 3). Las capturas se hacen con `--demo` y un usuario local
   de prueba, solo en la base de datos local (fuera de git), que se borra después.
4. **Trade Republic de verdad (fase 3, adelantada el 29/12).** Al entrar y en el alta la conexión es real (apartados
   3.1 y 3.6); con `--demo` sigue simulada. La aplicación solo inicia sesión y guarda la sesión para la VM: no lee la
   cartera.
5. **Key Vault desde la aplicación (fase 2).** `tfg_engine/trade_republic/key_vault.py` hace lo mismo que las funciones
   de Key Vault de `tr_lectura.py` (mismos nombres de secretos, mismo tope de tamaño y las mismas credenciales sin
   navegador), pero sin terminar el proceso (`tr_lectura` lanza `SystemExit`, que pararía el servidor) y con los
   errores explicados. Una prueba comprueba que los nombres siguen siendo los de `tr_lectura`. El Key Vault se busca
   solo, en modo lectura, con Azure Resource Manager (los `kv-tfg2-…` del grupo `rg-tfg-sistema2`), una vez por
   arranque.

## 13. Preguntas frecuentes

**¿Por qué no veo los resultados con los datos reales?** Porque el estudio está en marcha: verlos cambiaría tus
decisiones (H4). Se abren el 01/02/2027 a las 00:00 (hora de Madrid). Con los datos de prueba sí se ven todos.

**¿Puedo usar los datos de prueba para la memoria?** Sí, para la memoria de demostración: son sintéticos y neutros, y
cada figura lleva la marca. Los resultados reales van en la memoria definitiva, desde febrero.

**La aplicación dice que falta un permiso de Azure.** Usa la orden que da (apartado 7).

**¿Qué son VF, V, M, C y CF en las matrices?** Las cinco clases de la etiqueta de cada día: venta fuerte, venta,
mantener, compra y compra fuerte (en los archivos de la VM, SS, S, H, B y SB). En la réplica de Investing, N es
neutral.

**He cambiado de idea sobre el modo.** Pulsa la pastilla «Datos de prueba» o «Datos reales» de la barra superior.
Al cambiar, se vacían de la memoria los datos del otro modo.
