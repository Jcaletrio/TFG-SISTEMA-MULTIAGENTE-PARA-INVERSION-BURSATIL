# Prompt de la aplicación Django del TFG (django\_app)

25 dic 2026 · @Javier Caletrio · actualizado el 28/12/2026 (modo de datos de prueba y reales, encendido de la VM desde la terminal, informes de los analistas y capturas)

## 0. Cómo usar este prompt

Este documento es el prompt completo para que Claude Code construya `django_app`, la aplicación de escritorio del TFG: inicio de sesión, conexión con Trade Republic y un programa principal con pestañas que enseña todo lo que calcula el Sistema 2. Se usa tal cual, de la sección 1 a la 9.

**Cómo dárselo a Claude Code**

1. Exporta este documento a Markdown y guárdalo como `docs/PROMPT_DJANGO_APP.md` en el repositorio. `docs/` no está sellada, así que no rompe el sello.
2. Pon también `docs/CONTEXTO_TFG.md` (el contexto completo del 24/12) y la guía de infraestructura exportada como `docs/GUIA_INFRAESTRUCTURA.md`.
3. Abre Claude Code en la carpeta del repositorio (`TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL`, antes `TFG_sistema_multiagente`) y escribe: «Lee docs/PROMPT\_DJANGO\_APP.md, docs/CONTEXTO\_TFG.md y docs/GUIA\_INFRAESTRUCTURA.md y sigue el prompt fase a fase. Para al final de las fases 1, 3 y 5 y enséñame capturas».

**Decisiones ya tomadas** (Claude Code no las vuelve a preguntar)

| Tema | Decisión |
| --- | --- |
| Dónde corre | En tu portátil, en `http://127.0.0.1:8000`, sin coste. La VM está apagada fuera de sus ventanas, así que no puede servir la aplicación |
| Encender y apagar la VM | Desde la terminal, cuando Javier quiera fuera de los horarios: `python django_app/run_django_app.py --estado-vm`, `--encender-vm` y `--apagar-vm` (con las credenciales del `az login` de Javier). `--apagar-vm` se niega a apagar en mitad de una ventana de la rutina (noche, mañana o día 1) y lo explica; solo con `--forzar` lo hace. El LEEME da también las órdenes equivalentes de `az` |
| Modo de datos | Después de iniciar sesión y confirmar Trade Republic, una pantalla con dos botones, **Datos de prueba** y **Datos reales**, decide qué enseña toda la aplicación (sección 5.5). Se puede cambiar en cualquier momento desde la barra superior |
| Para qué sirve el modo de prueba | Para trabajar y retocar todo (pestañas, gráficos, matrices, informes de los agentes) y preparar durante enero una **memoria de demostración** con resultados sintéticos, sin ver nada real ni tocar el análisis de enero. En febrero, la memoria real se hace con el modo de datos reales, que enseña lo mismo con el mismo aspecto |
| Informes completos de los analistas en enero | **No** con los datos reales (no hay cambio del plan: el humano solo ve el PDF, Obsidian e Investing). **Sí** en el modo de prueba, con informes sintéticos (decisión de Javier, 28/12/2026) |
| Capturas | Al repositorio (público) solo van las del modo de prueba. Las que lleven datos reales (cartera, diario, recomendaciones) se guardan en `django_app/capturas/reales/`, fuera de git |
| De dónde lee | De la copia de seguridad de Azure Blob (contenedores `respaldo`, `obsidian` y `diario`), descargada a una caché local de solo lectura |
| Trade Republic | Solo lectura. El inicio de sesión de la aplicación renueva cada día la sesión que usa la VM, con la confirmación en tu móvil |
| Recuperar la contraseña | Con códigos de recuperación que la aplicación te da al crear el usuario, porque una aplicación local no tiene servidor de correo |
| Gráficos | Plotly, servido desde la propia aplicación (funciona sin Internet) |
| Estructura | La del Model Monitoring y el Scorecard de Grant Thornton: motor de cálculo separado de la interfaz y `inst/django/myapp` con `global.py`, `server.py` y `ui.py` |
| Resultados en sombra | Con los datos reales, bloqueados hasta el 01/02/2027, como exige el plan (H4): antes de esa fecha se ven las pestañas de enero y el resto sale con candado. Con los datos de prueba no hay sombra, porque son sintéticos |

## 1. Tu papel y el contexto del TFG

Vas a construir la interfaz de un sistema que ya existe y está probado: no recalculas nada, enseñas lo que calculan sus scripts. Eres un ingeniero de software senior con experiencia en Django, en visualización de datos financieros y en riesgo cuantitativo, y trabajas para Javier Caletrio Misas (Ingeniería Matemática, especialidad en IA; equipo de Riesgo Cuantitativo de Grant Thornton Madrid). Escribe en español: código, comentarios, textos de la interfaz y mensajes.

**El TFG.** «Sistema Multiagente en apoyo a la inversión bursátil». El «Sistema 2» es TradingAgents v0.7.1 con un parche del TFG, organizado como un departamento de riesgos: Front Office, Middle Office y Back Office, y tres líneas de defensa (LoD1 desarrollo, LoD2 validación, LoD3 auditoría). Los agentes solo recomiendan; el humano decide y opera a mano en Trade Republic. Lee `docs/CONTEXTO_TFG.md` entero antes de escribir código: es la fuente de verdad.

**El estudio.** En vivo del 1 al 31 de enero de 2027, unas 210 decisiones (21 días × 10 valores), con un plan pre-registrado y sellado el 31/12/2026. Las etiquetas de EE. UU. se conocen el 23/02 y las de Japón el 24/02; el dictamen final es del 24/02/2027.

| Valor | Empresa | Bolsa | Divisa |
| --- | --- | --- | --- |
| ANT | Anthropic | Nasdaq | USD |
| AMD | AMD | Nasdaq | USD |
| QBTS | D-Wave Quantum | NYSE | USD |
| INTC | Intel | Nasdaq | USD |
| IONQ | IonQ | NYSE | USD |
| 3350.T | Metaplanet | Tokio | JPY |
| NFLX | Netflix | Nasdaq | USD |
| NVDA | NVIDIA | Nasdaq | USD |
| ORCL | Oracle | NYSE | USD |
| QNC | Quantum eMotion | NYSE American | USD |

La lista buena está en `tfg/comun/universo.py`: léela de ahí, no la copies.

**Lo que produce el sistema cada día**

- **Noche (22:30–23:30, lunes a viernes):** el Portfolio Manager emite un rating por valor en cinco niveles (Buy, Overweight, Hold, Underweight, Sell) con su tesis, pilares, lo que la invalidaría, catalizadores y el plan del trader (entrada, stop, objetivo). También emiten señal los modelos de referencia (SMA 10/20, ARIMA, regresión logística, boosting, momentum 12-1) y las reglas de FINSABER. A las 23:05, después del cierre de Trade Republic (23:00), el cierre del día: el Back Office lee la cartera y lleva el ledger, las fichas de tesis, el consenso de Yahoo, el €STR, el libro de carteras y la conciliación con Trade Republic; el Middle Office calcula el riesgo en sombra; la LoD2 comprueba sello, inventario, seguimiento y parada; la LoD3 añade un eslabón a su cadena de huellas.
- **Mañana (07:45–08:30, lunes a viernes):** solo el PDF con las recomendaciones de ese mismo día, a las 08:00 por Telegram (el lunes, las decididas el viernes por la noche). Desde el 30/12/2026; antes, el cierre del día se hacía por la mañana, de martes a sábado.
- **Día 1 de cada mes:** backtesting del VaR y del ES.
- **Febrero:** contrastes de hipótesis, rendimiento, humano en el bucle, dictamen final de la LoD2 e informe de la LoD3.

**Cómo se mide.** Cada rating se puntúa con la etiqueta de Trading-R1 (cinco clases SS, S, H, B, SB, ajustadas por volatilidad, a 15 sesiones) y su matriz de recompensa. Las métricas están en `tfg/comun/rendimiento.py` y los contrastes en `tfg/comun/estadistica.py`: una sola implementación para todo, y la aplicación las usa sin copiarlas.

| Hipótesis nula | Qué compara | Familia |
| --- | --- | --- |
| H1a | El PM frente a SMA 10/20 | Principal |
| H1b | El PM frente a ARIMA(5,1,0) | Principal |
| H2 | Cartera Agentes 1/N frente a 1/N comprar y mantener, neta, en EUR | Principal |
| H3 | Acuerdo del PM con Investing.com (kappa ponderada cuadrática) | Principal |
| H4 | Decisiones humanas frente al PM | Principal |
| H1c, H5, H6, H9, H10 | Regresión logística, gráfico anonimizado, cartera híbrida, retraso, selección de valor | Secundarias |

**Lo que ya hay escrito y vas a reutilizar:** `tfg/comun/libro.py` (`leer_libro`, `leer_catalogo`), `registro.py` (`leer_ejecuciones`, `cargar_decisiones`), `rendimiento.py`, `estadistica.py`, `escala.py`, `presentacion.py`, `universo.py`; `api_key/coste.py` (`resumen`, `presupuesto`); `n8n_telegram/pdf_diario.py` (`reunir`, `campos_pm`); `maquina_virtual/portatil/diario.py` (el diario); `trade_republic/tr_lectura.py` (sesión y lectura).

## 2. Reglas que no se pueden romper

Estas reglas vienen del plan pre-registrado y de Javier, y mandan sobre cualquier idea de diseño. Si una función que te pide el resto del prompt choca con ellas, para y pregunta.

1. **Trade Republic, solo lectura.** La aplicación nunca envía una orden, una transferencia ni un cambio de cuenta. No importa pytr directamente: usa las funciones de `trade_republic/tr_lectura.py` (`importar_pytr`, `clase_solo_login`, `proteger_http`, `neutralizar_llamadas_sueltas`, `leer_secreto`, `guardar_secreto`, `caducidad`), que ya bloquean todo lo que no sea iniciar sesión y leer. Ninguna vista ni botón puede parecer una orden de compra o venta.
2. **Credenciales fuera de todo.** El teléfono y el PIN de Trade Republic viven en Azure Key Vault (`tr-telefono`, `tr-pin`), que solo lee el usuario de Javier. Nunca en la base de datos, en un log, en la sesión de Django, en una plantilla ni en el contexto de un modelo de lenguaje. La cookie de la sesión de Trade Republic va a Key Vault (`tr-sesion`) y el archivo temporal se borra al momento.
3. **El repositorio sellado no se toca.** `tfg/`, `pruebas/`, `maquina_virtual/`, `trade_republic/`, `n8n_telegram/`, `api_key/`, `pyproject.toml` y `requirements.txt` se sellan el 31/12/2026. Todo lo tuyo va en `django_app/` (no sellada), con sus propias dependencias en `django_app/requirements_django.txt`. Si crees que hace falta cambiar algo sellado, para: antes del 31/12 sería una desviación que se anota en el §11 del plan; después, no se puede.
4. **Lo que está en sombra no se enseña antes del 01/02/2027 (H4).** El rendimiento de las carteras, los aciertos y las matrices de confusión, los contrastes, el riesgo de mercado, los límites, las alertas, los modelos de referencia, las fuentes externas para comparar (consenso de Yahoo), los informes completos de los analistas y los resultados de validación del modelo no se descargan ni se muestran hasta esa fecha. Si Javier los viera en enero, sus decisiones dejarían de ser independientes y H4 no valdría. Tampoco se enseñan los resultados de la prueba del 28 al 31/12/2026. La sección 6 dice qué se ve en cada momento. Esta regla es la del modo de **datos reales**; el modo de **datos de prueba** (sección 5.5) lo enseña todo porque sus datos son sintéticos, y nunca lee la copia de los datos reales.
5. **Una sola forma de calcular.** Ninguna métrica, contraste, etiqueta ni coste se reimplementa en la aplicación. Si un número no está en las salidas de los scripts, se calcula llamando a `tfg.comun.rendimiento`, `tfg.comun.estadistica` o `api_key.coste`, nunca con una fórmula nueva.
6. **La aplicación no forma parte del sistema evaluado.** No escribe nada en la VM, en `/srv/tfg` ni en el contenedor `respaldo`. Lo único que escribe fuera de su carpeta es tu diario (con las funciones de `maquina_virtual/portatil/diario.py`, que solo añaden filas) y la sesión renovada de Trade Republic en Key Vault.
7. **Sin coste.** Nada que cueste dinero: ni App Service, ni base de datos en la nube, ni servicios de pago. Leer de Blob cuesta céntimos al mes.
8. **Ni marcas ni código de terceros.** La pantalla de Trade Republic no imita su logotipo, sus colores ni su diseño: es una pantalla propia que dice «Conexión con Trade Republic (solo lectura)». De Grant Thornton se copia la estructura de carpetas, no su código, sus datos, su logotipo ni sus colores corporativos.
9. **Nada inventado.** Si un archivo todavía no existe (por ejemplo, el dictamen final antes del 24/02), la pestaña lo dice («Disponible el 24/02/2027») en vez de enseñar ceros o datos falsos. Los datos de prueba solo aparecen en el modo de datos de prueba y llevan, en cada pantalla, en cada gráfico y en cada archivo que se descargue, la marca «DATOS DE PRUEBA».
10. **Los datos de prueba no enseñan nada sobre el resultado.** Se generan sin ninguna ventaja metida a propósito: el PM, el humano, Investing, el consenso y los modelos aciertan como el azar con el reparto de las etiquetas, y ninguna cartera gana a otra por construcción. Así se ve el aspecto de todo sin formarse una idea de si los agentes aciertan, que influiría en las decisiones de enero. Tienen exactamente el esquema de las salidas reales y semilla fija.
11. **Los dos modos nunca se mezclan.** El modo de prueba lee solo `django_app/datos_demo/`; el modo real lee solo la copia local de Blob, pasando por la sombra. Una figura, tabla o archivo descargado dice siempre de qué modo sale.

## 3. Arquitectura: dónde corre y de dónde lee

La aplicación corre en el portátil de Javier y lee una copia local de lo que la VM sube cada mañana a Azure Blob. Nunca habla con la VM.

| Pieza | Dónde | Qué hace |
| --- | --- | --- |
| Servidor | Portátil (Windows, Python 3.12), `python django_app/run_django_app.py` | Django en `http://127.0.0.1:8000`, solo accesible desde el propio equipo (`ALLOWED_HOSTS = ["127.0.0.1", "localhost"]`) |
| Base de datos | `django_app/datos_locales/app.sqlite3` | Usuarios, perfil, códigos de recuperación (con hash), historial de sincronizaciones e inicios de sesión. Nada más: los datos del estudio se leen de los archivos |
| Credenciales de Azure | `DefaultAzureCredential` con el `az login` de Javier | Las mismas que ya usa `renovar_sesion.ps1`. Ninguna clave en archivos |
| Copia local | `django_app/datos_locales/respaldo/` | Espejo de solo lectura del contenedor `respaldo`, con las mismas rutas que `/srv/tfg` (`fo/`, `bo/`, `mo/`, `lod2/`, `lod3/`, `intercambio/`) |
| Sincronización | `tfg_engine/datos/sincronizar.py` | Descarga solo lo que ha cambiado (compara SHA-256), solo los prefijos permitidos en esa fecha (regla 4) y marca los archivos como de solo lectura |
| Historial | Tabla `Sincronizacion` | Cada sincronización queda guardada con su hora, los archivos y sus huellas; se puede volver a abrir la aplicación «tal como estaba» en una sincronización anterior (el equivalente al Run History del Model Monitoring) |
| Trade Republic | Hilo en segundo plano dentro del servidor | Inicia sesión, espera tu confirmación en el móvil y guarda la sesión en Key Vault; la vista consulta su estado cada 2 segundos |
| Diario | `maquina_virtual/portatil/diario.py` | La pestaña «Mi diario» añade filas con esas funciones y las sube al contenedor `diario`, que la VM recoge en su siguiente ventana |
| Modo de datos | Pantalla 5.5, guardado en la sesión de Django | **Datos de prueba:** `django_app/datos_demo/` (datos sintéticos con la forma exacta de las salidas reales, generados por `tfg_engine/datos/demo.py`), todas las pestañas abiertas, con la franja «DATOS DE PRUEBA». **Datos reales:** la copia local de Blob, con la sombra hasta el 01/02/2027. `tfg_engine/datos/rutas.py` da la raíz de cada modo y todos los lectores la reciben; ninguno elige la raíz por su cuenta |
| Arranque solo de prueba | `python django_app/run_django_app.py --demo` | Para desarrollar, para las pruebas y para un portátil sin Azure: entra directamente en el modo de prueba, sin Key Vault, sin Blob y con un Trade Republic falso. Nunca enseña datos reales |
| Encender y apagar la VM | `run_django_app.py --estado-vm`, `--encender-vm`, `--apagar-vm [--forzar]` | Con `azure-identity` y el `az login` de Javier, sobre `vm-tfg2`. `--apagar-vm` no apaga durante una ventana de la rutina (lunes a viernes de 22:25 a 23:30, martes a sábado de 07:25 a 08:30, día 1 de 09:00 a 13:30) salvo con `--forzar`. Recuerda que fuera de horario la rutina no corre aunque la VM esté encendida, y que `la-tfg2-apagar` la apagará a las 08:30 o a las 23:30 |

**Permisos de Azure que necesita el usuario de Javier:** leer y escribir los secretos `tr-telefono`, `tr-pin` y `tr-sesion` (ya los tiene para renovar la sesión), *Storage Blob Data Reader* sobre `respaldo` y `obsidian`, y *Storage Blob Data Contributor* sobre `diario`. Si falta uno, la aplicación dice cuál y con qué orden de `az` se da, sin fallar entera.

**Frescura de los datos.** Arriba de cada pantalla, una línea dice de cuándo son los datos («Ventana de la mañana del 26/01, sincronizado a las 09:14») y un botón «Actualizar datos» lanza la sincronización. Al elegir «Datos reales» se sincroniza sola. En el modo de prueba, la línea dice «Datos de prueba · generados el …» y no hay sincronización.

## 4. Estructura de `django_app` al estilo Grant Thornton

La carpeta sigue el patrón del Model Monitoring y del Scorecard de Grant Thornton: un motor de Python sin Django que prepara los datos (como `gt_validation_engine`) y una aplicación Django en `inst/django/myapp` repartida en `global.py`, `server.py` y `ui.py`, con un `run_django_app.py` que la arranca. Si tienes delante el Scorecard (`gt_scorecard`) o el Model Monitoring, compara y ajusta los nombres; no copies nada de su código ni de sus datos.

```text
django_app/
├── run_django_app.py            # arranque: --demo, --dev, --puerto, --codigo-alta, --cambiar-contrasena,
│                                #   --sin-sincronizar, --estado-vm, --encender-vm, --apagar-vm [--forzar]
├── requirements_django.txt      # versiones fijadas; incluye -r ../trade_republic/requirements_tr.txt
├── LEEME_DJANGO_APP.md          # instalación, arranque, permisos de Azure, preguntas frecuentes
├── tfg_engine/                  # motor sin Django (≈ gt_validation_engine): lee y prepara, no calcula nada nuevo
│   ├── datos/                   # rutas.py (raíz de cada modo), sincronizar.py, sombra.py (qué se ve y desde cuándo),
│   │                            #   demo.py (datos de prueba neutros), modo.py (prueba o real)
│   ├── vm/                      # maquina.py: estado, encender y apagar vm-tfg2 con la regla de las ventanas
│   ├── front_office/            # recomendaciones.py (ratings, tesis, plan del trader, informes de analistas)
│   ├── back_office/             # diario.py, cartera.py, conciliacion.py, investing.py, consenso.py
│   ├── middle_office/           # riesgo.py, backtesting.py, limites.py, cartera_real.py
│   ├── resultados/              # rendimiento.py, aciertos.py (matrices de confusión), hipotesis.py, fuentes.py
│   ├── lod2/                    # validacion.py, gobierno.py (inventario, seguimiento, parada, dictámenes)
│   ├── lod3/                    # auditoria.py (cadena, accesos, hallazgos, supervisión)
│   ├── operacion/               # coste.py (api_key.coste), estado.py (ventanas, pasos, avisos)
│   ├── trade_republic/          # conexion.py: inicio de sesión con tr_lectura, sin importar pytr
│   └── graficos/                # tema.py (paleta y plantilla de Plotly), figuras.py (figuras reutilizables)
├── inst/
│   └── django/
│       ├── tfg_trader/          # proyecto Django (≈ gt_scorecard): settings.py, urls.py, wsgi.py, asgi.py
│       └── myapp/
│           ├── global.py        # usuarios: alta, inicio de sesión, recuperación, perfil de Trade Republic
│           ├── server.py        # vistas: la lógica de cada pestaña, que llama a tfg_engine
│           ├── ui.py            # navegación: pestañas, panel lateral, componentes (tarjetas, tablas, semáforos)
│           ├── urls.py  apps.py  models.py  forms.py  admin.py  middleware.py
│           ├── templates/myapp/ # base.html, acceso/, trade_republic/, pestanas/, componentes/
│           ├── static/myapp/    # css/tema.css, js/app.js, js/graficos.js, vendor/plotly.min.js, fuentes/
│           ├── migrations/
│           └── tests/           # una prueba por pantalla, por regla y por lector
├── notebooks/                   # 01_recomendaciones.ipynb, 02_resultados.ipynb: referencia, no código
├── datos_demo/                  # salidas sintéticas con la forma real (generadas por tfg_engine/datos/demo.py)
├── capturas/                    # capturas del modo de prueba; capturas/reales/ fuera de git
└── datos_locales/               # caché, base de datos y registros (fuera de git: .gitignore)
```

**Reparto de responsabilidades (como en el Model Monitoring)**

- `tfg_engine` no importa Django. Cada módulo devuelve datos limpios (DataFrames, diccionarios y figuras de Plotly como JSON) y se puede probar sin servidor.
- `global.py` tiene todo lo de usuarios y acceso. `server.py` tiene las vistas de las pestañas, cortas: piden a `tfg_engine` lo que necesitan y lo pasan a la plantilla. `ui.py` define la navegación (lista de pestañas, iconos, orden, qué está bloqueado) y los componentes que se repiten.
- `views.py` y `urls.py` solo reúnen lo de `global.py` y `server.py`, para que Django los encuentre. Como `global` es una palabra reservada de Python, `global.py` no se puede importar con `import`: se carga con `importlib.import_module("myapp.global")`.
- Ninguna vista lee archivos: pide los datos a `tfg_engine` pasando el modo de la sesión, y `tfg_engine` resuelve la raíz con `rutas.py`. Así, la misma vista, la misma plantilla y la misma figura sirven para los dos modos, y lo que se retoca con los datos de prueba se ve igual con los reales.
- Ningún archivo de `django_app` importa `pytr`, escribe en las carpetas selladas ni lee una carpeta en sombra sin pasar por `tfg_engine/datos/sombra.py`.

## 5. Inicio de sesión: las cuatro pantallas y la elección de los datos

Se entra en tres pasos: primero el usuario de la aplicación, después Trade Republic, confirmado en el móvil, y por último la elección de los datos (prueba o reales). Hasta que los tres están hechos, ninguna pestaña del programa se abre: un `middleware.py` redirige cualquier URL a la pantalla que falte.

*Diagram: Solo se entra al programa con las dos confirmaciones (flujo de acceso · 4 pantallas, 1 confirmación en el móvil)*

Iniciar sesión · usuario y contraseña\
Trade Republic · notificación al móvil\
¿Confirmada?\
Elegir los datos · Datos de prueba o Datos reales\
Programa principal · 14 pestañas\
Recuperar contraseña · con un código · de recuperación\
Nuevo usuario · código de alta, · teléfono y PIN · comprobados con Trade Republic · y a Key Vault\
Círculo en rojo · motivo en claro, · sin detalles técnicos\
Continuar\
sí\
no o tiempo agotado\
Reintentar

Recuperar la contraseña vuelve a «Iniciar sesión». Crear un usuario pasa por la misma notificación de Trade Republic que la entrada: con el círculo en verde se crea el usuario, se enseñan los códigos de recuperación y se pasa a «Elegir los datos» (una sola notificación para el alta y la primera entrada). Con el círculo en verde al entrar se pasa a «Elegir los datos», y de ahí al programa.

### 5.1 Pantalla «Iniciar sesión» (`/acceso/`)

- Tarjeta centrada sobre el fondo oscuro, con el nombre «Sistema multiagente en apoyo a la inversión bursátil».
- Campos **Usuario** y **Contraseña** (con el ojo para verla). Debajo, en este orden y a todo el ancho de la tarjeta:
  1. Botón principal **Continuar**.
  2. Botón de texto **¿Has olvidado tu contraseña?** → pantalla 5.2.
  3. Botón secundario **Crear un nuevo usuario** → pantalla 5.3.
- Al pulsar Continuar con todo bien, el mismo envío del formulario arranca en segundo plano el inicio de sesión de Trade Republic, de modo que la notificación ya está llegando al móvil cuando se abre la pantalla 5.4.
- Error siempre genérico («Usuario o contraseña incorrectos»), sin decir cuál de los dos falla. Tras 5 intentos fallidos, ese usuario queda bloqueado 15 minutos. Cada intento queda anotado (fecha, usuario, resultado), nunca la contraseña.

### 5.2 Pantalla «¿Has olvidado tu contraseña?» (`/acceso/recuperar/`)

- Campos: **Usuario**, **Código de recuperación** (formato `XXXX-XXXX`), **Nueva contraseña** y **Repite la contraseña**. Botón **Cambiar contraseña** y enlace **Volver a iniciar sesión**.
- Cada código sirve una sola vez y se guarda con hash (`make_password`). Tras usarlo: «Contraseña cambiada. Te quedan 7 códigos». Sin códigos, la pantalla explica que se cambia desde la consola: `python run_django_app.py --cambiar-contrasena <usuario>`.
- Contraseñas de al menos 12 caracteres con los validadores de Django; el mismo bloqueo por intentos que en 5.1; error genérico.

### 5.3 Pantalla «Crear un nuevo usuario» (`/acceso/alta/`)

Es un registro completo: lo que se escribe aquí es todo lo que hace falta, y nada se guarda hasta que Trade Republic lo ha comprobado (corrección de Javier del 29/12/2026: la primera versión, con una casilla para usar el teléfono y el PIN ya guardados y el Key Vault escrito a mano, era «medio registro»).

- **Código de alta**: para que nadie más cree usuarios en el portátil, `python run_django_app.py --codigo-alta` imprime en la consola un código válido 15 minutos y de un solo uso. Sin él no se crea el usuario.
- Bloque **Tu usuario**: **Nombre** (el que se ve arriba a la derecha), **Usuario**, **Contraseña** y **Repite la contraseña**.
- Bloque **Cuenta de Trade Republic**: **Teléfono** (`+34…`) y **PIN** (4 dígitos), con el ojo para verlos. **No hay campo de Key Vault ni casilla de «usar los guardados»**: la aplicación busca sola el Key Vault del sistema en Azure con las credenciales de Javier (`az login`; Azure Resource Manager en solo lectura, los `kv-tfg2-…` del grupo `rg-tfg-sistema2`, una vez por arranque; la variable `TFG_KEY_VAULT` manda si existe) y lo enseña debajo: «Se guardan en el Key Vault kv-tfg2-…». Si no lo encuentra, lo dice ahí con el motivo y qué hacer.
- **Al pulsar «Crear usuario»** se comprueba el formulario y se pasa a la pantalla del anillo (5.4) con el título «Comprobar tu cuenta de Trade Republic»: llega la notificación al móvil. **Solo cuando Javier la confirma**: el teléfono, el PIN y la sesión para la VM van a Key Vault (`tr-telefono`, `tr-pin`, `tr-sesion`), se crea el usuario (con el código de alta gastado) y queda dentro con el anillo en verde. Si Trade Republic rechaza el teléfono o el PIN, Javier rechaza la notificación o se acaba el tiempo, **no se guarda nada, no se crea el usuario y el código sigue valiendo**: «Volver al formulario».
- Mientras tanto, la contraseña solo existe ya convertida en hash, y el teléfono y el PIN solo en la memoria del trabajo, que los borra al terminar. En la base de datos solo quedan el nombre, el usuario, el hash de la contraseña, el nombre del Key Vault, los nombres de los secretos y el teléfono enmascarado (`+34 6** *** *12`).
- Después se enseñan **una sola vez** 10 códigos de recuperación, con «Descargar en .txt» y la casilla «Los he guardado»; «Continuar» lleva a «Elegir los datos».
- En la franja de la lectura de la noche (5.4, de 23:00 a 23:30) el alta espera a las 23:30. Con `--demo`, Trade Republic y Key Vault son dobles en memoria.

**Cambiar el teléfono y el PIN** (`/trade-republic/credenciales/`): en «Mi cuenta» y en el anillo rojo de la entrada. Pide la contraseña de la aplicación, el teléfono y el PIN nuevos, y los comprueba igual, con la notificación: solo si se confirma se sustituyen en Key Vault y se actualiza el teléfono enmascarado; si no, se quedan los de antes.

### 5.4 Pantalla «Iniciar sesión en Trade Republic» (`/trade-republic/conectar/`)

- Texto: «Te hemos enviado una notificación a la app de Trade Republic. Confírmala en tu móvil», con la cuenta atrás que devuelve Trade Republic (unos 120 segundos) y debajo el teléfono enmascarado.
- En el centro, un **círculo de carga** (anillo SVG de 120 px) que cambia con el estado del trabajo:

| Estado | Círculo | Texto |
| --- | --- | --- |
| `enviando` | Anillo gris girando | Enviando la notificación… |
| `esperando` | Anillo del color de acento girando, con la cuenta atrás dentro | Esperando tu confirmación en el móvil |
| `comprobando` | Anillo que se va llenando | Comprobando la sesión (solo lectura)… |
| `bien` | El anillo se cierra y se vuelve **verde** con un ✓ | Sesión iniciada · válida hasta 26/01 09:12 · guardada para la VM |
| `codigo` | Anillo en pausa y un campo de 6 dígitos | Escribe el código de tu app de autenticación |
| `error` | Anillo **rojo** con una ✕ | El motivo y los botones **Reintentar**, **Cambiar el teléfono y el PIN** y **Cerrar sesión** (en el alta: «Volver al formulario») |

- Con `bien`, a los 1,2 segundos pasa sola a la pantalla 5.5 «Elegir los datos». Los motivos de `error`: rechazada en el móvil, tiempo agotado, teléfono o PIN incorrectos, bloqueo de seguridad de `tr_lectura` (su código 3) y error de red o de Trade Republic (código 4), siempre sin detalles técnicos que puedan llevar datos.
- **Franja de la lectura de la noche.** De 23:00 a 23:30 (lunes a viernes) la VM está usando la sesión para leer la cartera (a las 23:05); un inicio de sesión nuevo podría cortarla. En esa franja la pantalla no lo lanza: si la sesión de Key Vault está vigente, deja entrar con ella (anillo verde, «sesión actual, no renovada»); si no, pide esperar a las 23:30. El alta y «Cambiar el teléfono y el PIN» también esperan. Antes de las 23:00 no hace falta esperar: la VM vuelve a mirar la sesión a las 23:00 y usa la renovada. Por la mañana la VM solo manda el PDF y no toca Trade Republic.
- **Antes del 29/12/2026** esta pantalla era simulada también sin `--demo`: se ponía en verde sola, sin notificación. Javier lo corrigió: la conexión real (fase 3) se adelantó a la fase 2, y desde entonces el anillo solo se pone en verde al confirmar en el móvil. Con `--demo` sigue simulada y lo dice en un aviso ámbar.

**Cómo se hace por dentro** (`tfg_engine/trade_republic/conexion.py`, un hilo por sesión de Django, sin Celery):

1. `importar_pytr()`, `neutralizar_llamadas_sueltas()` y `clase_solo_login()` de `tr_lectura`, exactamente como hace `cmd_renovar`.
2. Leer `tr-telefono` y `tr-pin` de Key Vault (en el alta y en «Cambiar el teléfono y el PIN», los del formulario); crear el cliente con `use_v2_login=True` y un archivo de cookies en una carpeta temporal propia; borrar enseguida el teléfono y el PIN de la memoria (`del`); `proteger_http(..., prefijos_login=RUTAS_HTTP_LOGIN)`.
3. `initiate_weblogin()` → estado `esperando` con su cuenta atrás. Si `weblogin_needs_authenticator`, estado `codigo` y esperar el código que llega por `POST /trade-republic/codigo/`.
4. `complete_weblogin()` espera a que confirmes en el móvil; después, `settings()` (solo lectura) → estado `comprobando`.
5. `guardar_secreto(tr-sesion, ...)` en Key Vault (y, en el alta y el cambio, `tr-telefono` y `tr-pin`) y `caducidad()` para saber hasta cuándo vale → estado `bien`. La carpeta temporal se borra pase lo que pase.
6. La vista consulta `GET /trade-republic/estado/` cada 2 segundos y recibe `{"estado", "segundos", "mensaje", "hasta"}`. `POST /trade-republic/reintentar/` vuelve a empezar.

Este paso sustituye a `renovar_sesion.ps1`: entrar cada día en la aplicación entre las 08:30 y las 22:00 deja renovada la sesión de la VM, se elija después el modo que se elija. `renovar_sesion.ps1` sigue sirviendo si la aplicación no arranca.

### 5.5 Pantalla «Elegir los datos» (`/datos/elegir/`)

Una vez dentro (usuario y contraseña correctos y Trade Republic en verde), una tarjeta centrada pregunta «¿Con qué datos quieres trabajar?» y ofrece dos botones grandes, uno al lado del otro y del mismo tamaño:

| Botón | Qué enseña toda la aplicación | Texto bajo el botón |
| --- | --- | --- |
| **Datos de prueba** | Las 14 pestañas abiertas con los datos sintéticos de `datos_demo/`: recomendaciones, informes completos de los analistas, carteras, matrices de confusión, hipótesis, riesgo, límites, modelos, validación y auditoría. Franja ámbar «DATOS DE PRUEBA · no son del estudio» en todas las pantallas | «Para trabajar, retocar y preparar la memoria de demostración. No son resultados del estudio» |
| **Datos reales** | Lo que el sistema ha producido de verdad, con la sombra: en enero, las pestañas del «Día a día» y la parte de «siempre» de Validación y Auditoría; el resto, con candado hasta el 01/02/2027 | Antes del 01/02: «Los resultados del estudio se verán el 01/02/2027». Después: «Resultados del estudio (definitivos el 24/02/2027)» |

- **Cómo se guarda:** en la sesión de Django (`modo = "prueba"` o `"real"`), nunca en la base de datos como preferencia, para que cada entrada empiece eligiendo. Sin modo elegido, el `middleware` lleva a esta pantalla.
- **Cambiar de modo:** una pastilla en la barra superior dice siempre el modo activo («Datos de prueba» en ámbar o «Datos reales» en el color de acento); al pulsarla vuelve a esta pantalla. Al cambiar de modo se vacía cualquier dato del otro modo que estuviera en memoria.
- **Mismo aspecto en los dos modos:** las pestañas, los gráficos, las matrices, las tablas y los informes son los mismos, con las mismas plantillas y figuras; solo cambia de dónde salen los datos. Lo que Javier retoque en el modo de prueba durante enero es lo que verá en febrero con los datos reales.
- **Memoria de demostración:** en el modo de prueba, cada gráfico se descarga en PNG o SVG (botón de Plotly, sin Internet) y cada tabla en CSV, siempre con la marca «DATOS DE PRUEBA» dentro de la imagen o del archivo, para que nunca se confunda con un resultado real. En febrero, lo mismo con los datos reales y sin esa marca.
- **La sincronización** solo corre en el modo real; en el modo de prueba no se usa Azure (salvo el inicio de sesión de Trade Republic de la pantalla 5.4, que renueva la sesión de la VM).

## 6. Programa principal: pestañas y qué se ve en cada una

El programa tiene 14 pestañas en tres grupos del panel lateral: «Día a día» (lo que Javier puede ver en enero), «Resultados del estudio» (desde el 01/02/2027) y «Gobierno» (una parte siempre, el resto desde el 01/02). Una pestaña bloqueada sale en el panel con un candado y, al abrirla, explica por qué y desde cuándo se verá. La tabla de abajo es la del modo de **datos reales**; en el modo de **datos de prueba** las 14 pestañas están abiertas siempre, con todo lo de la columna «Desde el 01/02».

| Grupo | Pestaña | Pregunta que responde | En enero | Desde el 01/02 |
| --- | --- | --- | --- | --- |
| Día a día | Inicio | ¿Está todo bien hoy y qué recomiendan? | Sí | Sí |
| Día a día | Recomendaciones | ¿Qué dijo el PM de cada valor y por qué? | Lo mismo que el PDF y Obsidian | Todo, con informes y precios |
| Día a día | Mi diario | ¿Qué he decidido yo? | Sí (y se escribe aquí) | Sí |
| Día a día | Cartera real | ¿Qué tengo en Trade Republic? | Posiciones y excepciones de la conciliación | Y su riesgo |
| Día a día | Operación y costes | ¿Corre la rutina y cuánto gasto? | Sí | Sí |
| Resultados | Rendimiento de las carteras | ¿Qué cartera gana, ajustada por riesgo y neta de costes? | Bloqueada | Sí |
| Resultados | Aciertos y matrices de confusión | ¿Acierta cada fuente la clase de cada día? | Bloqueada | Sí |
| Resultados | Hipótesis | ¿Qué dice cada contraste del plan? | Bloqueada | Sí (definitivo el 24/02) |
| Resultados | Contraste de fuentes | ¿Agentes, humano, Investing, consenso o modelos? | Bloqueada | Sí |
| Resultados | Riesgo de mercado | ¿Cuánto se puede perder y aguanta el modelo de riesgo? | Bloqueada | Sí |
| Resultados | Límites y alertas | ¿Qué habrían cortado los límites? | Bloqueada | Sí |
| Resultados | Modelos de referencia | ¿Qué dicen los modelos matemáticos? | Bloqueada | Sí |
| Gobierno | Validación (LoD2) | ¿Es el modelo adecuado para su uso? | Sello, parada e inventario | Todo, con los dictámenes |
| Gobierno | Auditoría (LoD3) | ¿Se ha hecho todo como se dijo? | La cadena de huellas | Todo, con los informes |

**Antes de programar cada pestaña**, abre los scripts que la alimentan, lee en su docstring la línea «Escribe:» y su `argparse`, y anota en `tfg_engine/datos/rutas.py` las rutas y formatos exactos (rutas relativas a `/srv/tfg`, que son las mismas en la copia local). Si un script deja Markdown y JSON, lee el JSON. Lo que sigue dice qué enseñar; las rutas de aquí son las conocidas y las confirmas en el código.

### 6.1 Inicio

- **Barra de estado:** fecha de análisis, próxima ventana con cuenta atrás («hoy a las 22:30»), parada de la LoD2 (verde «Sin parada» o rojo con el motivo, sin cifras), sesión de Trade Republic («válida hasta 26/01 09:12») y hora de la última sincronización.
- **Cuatro tarjetas:** recomendaciones de anoche («10 de 10»), gasto de la API del mes frente a 35 $ (barra con marcas en el 80 y el 100 %), gasto de Azure del mes frente a 12 € y cadena de la LoD3 («eslabón 23 · verificada»).
- **Las 10 recomendaciones de hoy** como fichas (valor, rating con su color y su símbolo, cambio frente a ayer); un clic abre Recomendaciones en ese valor.
- **Rutina de las últimas 7 ventanas:** cuadrícula ventana × paso (verde bien, rojo falló, gris omitido), con el nombre legible de cada paso que ya usa `n8n_telegram/avisos.py`.
- **De dónde sale:** `intercambio/recomendaciones/<fecha>/<valor>.json`, `intercambio/estado/fo/agentes_<fecha>.json`, `intercambio/estado/bo/tr_sesion.json`, `intercambio/estado/vm/`, `intercambio/parada/lod2/estado.json`, `intercambio/parada/fo/ultima.txt`, `lod3/publico/cabeza.txt`, `intercambio/estado/vm/gasto_azure.json` y `api_key.coste.resumen` sobre los registros de llamadas de la copia local. Usa `n8n_telegram.pdf_diario.reunir` para no leer estos archivos dos veces de formas distintas.

### 6.2 Recomendaciones

- **Selector** de día y de valor. Se busca por el **día para el que valen** las recomendaciones (el del PDF de las 08:00), no por la noche en que las decidieron los agentes, que se dice al lado (decisión de Javier del 31/12/2026).
- **Mapa de calor valor × fecha** con el rating de cada día: color de la escala, símbolo y la palabra al pasar el ratón.
- **Tabla del día:** valor, empresa, rating, cambio frente al día anterior, entrada, stop, precio objetivo, divisa, horizonte en sesiones y convicción. Todo lo fijo en español de España, con las mismas palabras que el PDF (31/12/2026).
- **Ficha del valor:** tesis, pilares, lo que la invalidaría, catalizadores y plan del trader, sacados con `n8n_telegram.pdf_diario.campos_pm` (lo mismo que lleva el PDF); historial de ratings del valor como gráfico de escalones; la nota de tesis de Obsidian, en solo lectura; y «Descargar el PDF de ese día» si está en `intercambio/telegram/`.
- **Desde el 01/02:** los informes de los cuatro analistas, el debate alcista y bajista, el Research Manager, el Trader y el debate de riesgo (con `tfg.comun.registro.leer_ejecuciones` sobre `fo/.tradingagents/logs`), y el precio del valor con los ratings marcados y la etiqueta que salió. Con los datos reales, en enero no: el plan fija que el humano ve el PDF, Obsidian e Investing, y un gráfico de precios con los ratings pasados le diría si los agentes aciertan. Javier decidió el 28/12/2026 no verlos en enero (no hay cambio del plan). En el modo de prueba se ven siempre, con informes sintéticos que tienen la misma estructura que los reales (cuatro analistas, debate alcista y bajista, Research Manager, Trader, debate de riesgo y PM), para poder revisar cómo se presentan.

### 6.3 Mi diario

- **Nueva decisión:** fecha (hoy, fija), hora (automática), valor, decisión (escala del PM), rating del PM (el de anoche, de solo lectura), acción (`aprueba`, `modifica` o `rechaza`) y motivo (obligatorio, también al aprobar). Valida y escribe con las funciones de `maquina_virtual/portatil/diario.py`; antes de guardar, una ventana dice «Una vez añadida no se puede cambiar».
- **Resumen de Investing:** fecha, valor, horizonte y señal (`Strong Buy`, `Buy`, `Neutral`, `Sell`, `Strong Sell`), con el recordatorio «Anótalo siempre a la misma hora».
- **Botón «Subir a la VM»** (`diario subir`) y estado de cada versión: pendiente, subida, aceptada o rechazada por la VM, leído de `intercambio/estado/vm/diario.json` y de `intercambio/diario/rechazados/`.
- **Tabla completa** del diario y de Investing, de solo lectura, con filtros por valor y fecha.

### 6.4 Cartera real

- **Posiciones** de la última instantánea de la VM (`bo/tr_lectura/`): valor, títulos, precio, valor de mercado en EUR, peso y efectivo, con una barra horizontal de pesos.
- **Excepciones de la conciliación** (`bo/conciliacion/`): operaciones sin anotar en el diario o anotadas sin operación, sin rentabilidades, como fija el plan.
- **Desde el 01/02:** el riesgo de la cartera real (`mo/alerta_cartera_real/registro.csv`): VaR y ES previstos frente al P&L.

### 6.5 Operación y costes

- **Gasto de la API:** barras diarias de la rutina con la línea del tope de 4 $, barras de las pruebas con la de 10 $, línea acumulada del mes con la de 35 $ y la previsión, y el coste medio por análisis frente al de corte (0,164 $). Todo con `api_key.coste` (`resumen`, `ejecuciones`), apuntando las raíces de llamadas a la copia local.
- **Gasto de Azure** del mes frente a 12 € (`intercambio/estado/vm/gasto_azure.json`).
- **Rutina:** la cuadrícula completa ventana × paso del mes, con la hora de cada paso.
- **Sesión de Trade Republic:** caducidad de cada día y los inicios de sesión hechos desde la aplicación.

### 6.6 Rendimiento de las carteras (desde el 01/02)

- **Curvas de rentabilidad acumulada** en EUR, netas de costes, con un selector de carteras del catálogo (por defecto: Agentes 1/N, Híbrida, Humano, Investing, 1/N comprar y mantener e índice) y un interruptor 1/N o mínima varianza.
- **Caídas desde máximos** de las mismas carteras, debajo y con el mismo eje de fechas.
- **Tabla de métricas**, por este orden: rentabilidad acumulada, anualizada (solo con 63 sesiones o más), volatilidad, Sharpe, Sortino, Omega, caída máxima y su duración, días ganadores, tracking error, information ratio, alfa y beta frente a 1/N comprar y mantener, rotación y costes. Calmar solo con 756 sesiones (aquí, «no aplica»).
- **De dónde sale:** `bo/libro_carteras/resultados/` y `catalogo.csv` con `tfg.comun.libro.leer_libro`; las métricas, de `lod2/rendimiento_fuentes/` o con `tfg.comun.rendimiento`.

### 6.7 Aciertos y matrices de confusión (desde el 01/02)

Sigue el orden que Javier usa para evaluar modelos: exactitud → matriz de confusión → curva de pérdida → precisión por clase → recall y F1 por clase → conclusión. Un selector elige la fuente (PM, humano, Investing, consenso, SMA 10/20, ARIMA, regresión logística, boosting, momentum, reglas de FINSABER) y el valor (todos o uno).

1. **Exactitud:** tarjetas con exactitud, exactitud equilibrada, kappa de Cohen, kappa ponderada cuadrática, acierto direccional y recompensa media de Trading-R1.
2. **Matriz de confusión 5 × 5** (predicción en filas, realidad en columnas: SS, S, H, B, SB), con recuentos y porcentaje por fila, la diagonal resaltada y un interruptor a la matriz de recompensa; y la de dirección 3 × 3. Dos fuentes lado a lado para compararlas.
3. **Curva de pérdida:** como los ratings no traen probabilidades, la pérdida es la recompensa de Trading-R1 cambiada de signo, acumulada por fecha, una línea por fuente.
4. **Precisión por clase:** barras por clase y fuente.
5. **Recall y F1 por clase:** barras agrupadas, con el F1 macro.
6. **Conclusión:** dos o tres frases fijas que salen de los números (por ejemplo, qué fuente tiene la mayor recompensa media y si su diferencia es significativa en la pestaña Hipótesis), sin texto libre inventado.

**De dónde sale:** `lod2/referencias_finsaber/vivo/senales_puntuadas.csv` (todas las fuentes ya puntuadas con la misma etiqueta) y las métricas de `tfg.comun.rendimiento`. **Acuerdo:** matriz PM × Investing (la de H3) y PM × humano.

### 6.8 Hipótesis (desde el 01/02; definitivo el 24/02)

- **Tabla:** hipótesis, qué compara, estadístico, valor, p, p ajustado por Holm, efecto mínimo detectable del §6, decisión («se rechaza» o «no se rechaza») y una frase en español llano de qué significa.
- **Gráfico de efectos:** la estimación de cada hipótesis con su intervalo del 95 % y la línea en cero, principales arriba y secundarias abajo.
- **De dónde sale:** `lod2/contrastes_principales/`. Hasta el 24/02, una franja dice «Provisional: faltan etiquetas».

### 6.9 Contraste de fuentes (desde el 01/02)

- **Humano en el bucle** (`lod2/humano_en_el_bucle/`): cuántas veces aprueba, modifica o rechaza, y si sus cambios mejoraron o empeoraron la recompensa, por valor.
- **Concurso de fuentes** (H7, `concurso_fuentes.py`), **sesgo de régimen de FINSABER** (H8, `lod2/referencias_finsaber/`), **consenso de Yahoo** (`bo/consenso_yahoo/`) y **réplica de Investing**.

### 6.10 Riesgo de mercado (desde el 01/02)

- Selector de cartera del libro.
- **Pérdida en la cola:** tabla VaR 95, 97,5 y 99 % y ES 97,5 % por los ocho métodos, con el histórico destacado; P&L diario frente al VaR previsto, con las excepciones en rojo; contribución de cada valor al ES en barras.
- **Sensibilidades:** betas, mapa de calor de correlaciones 10 × 10, volatilidades (muestral, EWMA, GARCH), exposición bruta y neta, divisas, Herfindahl y días para liquidar.
- **Estrés:** barras de pérdida de los 8 escenarios hipotéticos y los 5 históricos, y el estrés inverso.
- **Backtesting:** Kupiec, Christoffersen y cobertura condicional con su p, semáforo de Basilea, Z2 de Acerbi y Székely y atribución de P&L.
- **De dónde sale:** `mo/motor_riesgo/sombra/<fecha>.json` y `mo/backtesting_var/`.

### 6.11 Límites y alertas (desde el 01/02)

- Línea de tiempo de los cortacircuitos por valor (cuándo habrían saltado) y sus dos variantes (pasar a liquidez o no añadir peso), riesgo por operación y alertas del Middle Office. **De dónde sale:** `fo/limites/` y `mo/`.

### 6.12 Modelos de referencia (desde el 01/02)

- Mapa de calor de señales modelo × fecha por valor, coincidencia de cada modelo con el PM y la calibración congelada (fecha, huella). **De dónde sale:** `fo/modelos_referencia/` (incluido `congelado/`).

### 6.13 Validación (LoD2)

- **Siempre:** sello («coincide» o qué archivo cambió), última comprobación, historial de paradas e inventario de los 30 modelos (uso, materialidad, propietario), de `lod2/validacion_lod2/sello.json`, `lod2/gobierno/` e `intercambio/parada/lod2/estado.json`.
- **Desde el 01/02:** dictamen de `validacion_lod2.py` con las pruebas A a F (supera o no, tolerancia); seguimiento como mapa de calor indicador × fecha en verde, ámbar y rojo; dictámenes inicial y final como matriz modelo × punto de la lista (Cumple, Cumple con limitaciones, No cumple, Sin evidencia); repetibilidad, sensibilidad por perturbación, fidelidad de las cifras y anticipación.

### 6.14 Auditoría (LoD3)

- **Siempre:** la cadena de huellas (eslabón, momento, los 16 primeros hexadecimales y si verifica), de `lod3/auditoria_lod3/cadena.csv` y `lod3/publico/cabeza.txt`.
- **Desde el 01/02:** accesos (SSH, sudo y Key Vault) por día, hallazgos por gravedad (Crítica, Alta, Media), supervisión humana (decisiones sin motivo, aprobaciones en bloque, filas añadidas tarde) y el `informe_lod3.md` del 01/02 y del 24/02, mostrado como documento.

### 6.15 Menú de usuario

- **Mi cuenta:** cambiar la contraseña, generar códigos de recuperación nuevos (anulan los anteriores), ver el teléfono enmascarado, **cambiar el teléfono y el PIN** (5.3) y cerrar sesión.
- **Historial:** las sincronizaciones anteriores, con la opción de ver la aplicación tal como estaba en una de ellas.

## 7. Diseño visual: un terminal de trading sobrio

El aspecto es el de un terminal profesional de mercados: fondo oscuro azul noche, números en tipografía monoespaciada, un único color de acento dorado para lo activo y colores de datos que se distinguen también con daltonismo. Nada de degradados llamativos, sombras grandes ni animaciones de adorno.

**Paleta de la interfaz** (en `static/myapp/css/tema.css` como variables CSS, y en `tfg_engine/graficos/tema.py` para Plotly):

| Variable | Color | Uso |
| --- | --- | --- |
| `--fondo` | `#0B0F17` | Fondo de la aplicación |
| `--superficie` | `#111827` | Tarjetas, tablas y gráficos |
| `--superficie-2` | `#172033` | Panel lateral, cabeceras de tabla, campos |
| `--borde` | `#243047` | Bordes de 1 px y separadores |
| `--rejilla` | `#1E2838` | Rejilla de los gráficos |
| `--texto` | `#E6EAF2` | Texto principal |
| `--texto-2` | `#8B95A7` | Texto secundario, etiquetas de ejes |
| `--acento` | `#D4A83A` | Pestaña activa, botón principal, foco del teclado (dorado sobrio) |
| `--interactivo` | `#338CED` | Enlaces, selección, controles |

**Escala de ratings** (divergente, con gris en el centro; separación comprobada con el validador de paletas: diferencia mínima entre vecinos 14,3 con deuteranopía sobre `#111827`). Siempre va con su símbolo y su palabra, nunca solo el color:

| Rating | Clase | Color | Símbolo |
| --- | --- | --- | --- |
| Buy | SB | `#2370CD` | ▲▲ |
| Overweight | B | `#6AABF1` | ▲ |
| Hold | H | `#6B7486` | ● |
| Underweight | S | `#F0A070` | ▼ |
| Sell | SS | `#E0523F` | ▼▼ |

Se usa azul y naranja en lugar del verde y rojo de siempre porque el verde y el rojo se confunden con la forma más común de daltonismo. En «Mi cuenta» puede haber un interruptor «colores clásicos» (verde `#0AAC23` y rojo `#DC3C3D`), que mantiene los símbolos.

**Series de los gráficos** (carteras, fuentes, modelos), en este orden fijo y sin repetir: `#338CED`, `#E76624`, `#00A888`, `#D28E05`, `#E24D8B`, `#0AAC23`, `#9887EF`, `#EB6263`. Pasan todas las comprobaciones sobre `#111827` (diferencia mínima entre vecinos 10,1 con deuteranopía). Cada fuente tiene siempre el mismo color en todas las pestañas (Agentes 1/N, el primero; Humano, el segundo…), aunque un filtro quite otras. Más de 8 series: «Otras» o gráficos pequeños separados. Estados: bien `#0AAC23`, aviso `#FBB315`, grave `#F18A59`, crítico `#DC3C3D`, siempre con icono y palabra. Mapas de calor de magnitud (matrices de confusión): una sola gama de azules, de `#172033` a `#84B9F3`; correlaciones: azul y rojo con gris en el cero. Si cambias un color, vuelve a pasar el validador de paletas antes de darlo por bueno.

**Tipografía:** Inter para la interfaz (14 px el texto, 12 px las etiquetas, 20 px los títulos de pestaña) y JetBrains Mono con cifras tabulares para todos los números, alineados a la derecha. Las dos fuentes van dentro de `static/` (licencia OFL), sin pedirlas a Internet. Formato español: coma decimal, punto de miles, `26/01/2027`, `€` y `$` detrás del número.

**Distribución de la pantalla**

- **Panel lateral** fijo de 248 px: arriba «TFG · Sistema 2»; debajo los tres grupos con sus pestañas, icono de línea fina y candado en las bloqueadas; abajo, el usuario y «Cerrar sesión». Se pliega a iconos en pantallas estrechas.
- **Barra superior** de 56 px: título de la pestaña, la pastilla del modo («Datos de prueba» en ámbar o «Datos reales» en el color de acento; al pulsarla se vuelve a «Elegir los datos»), frescura de los datos y «Actualizar datos» (solo en el modo real), una pastilla con la sesión de Trade Republic (verde con la hora de caducidad, ámbar si caduca hoy antes de la ventana de la mañana, roja si ha caducado) y el menú del usuario.
- **Cinta** bajo la barra con los 10 valores y su rating de anoche, como la de un terminal (sin precios en enero).
- **Contenido** en una rejilla de 12 columnas, ancho máximo de 1.440 px, separaciones de 16 y 24 px.

**Componentes** (en `ui.py` y `templates/myapp/componentes/`):

- **Tarjeta de indicador:** etiqueta, número grande en monoespaciada, variación y, si toca, barra de progreso frente al tope.
- **Ficha de rating** y **chip de estado:** color, símbolo y palabra.
- **Tabla:** cabecera fija, números a la derecha, filas alternas muy sutiles, orden por columna, filtro y «Descargar CSV».
- **Tarjeta de gráfico:** el título dice la conclusión («La cartera de los agentes cae un 4 % menos que comprar y mantener»), un subtítulo dice qué se mide y una línea al pie dice de qué archivo sale; botón «Ver tabla» con los mismos datos.
- **Panel bloqueado:** candado, «Se verá el 01/02/2027» y una línea de por qué («Mientras dura el estudio, ver resultados cambiaría tus decisiones (H4)»).
- **Estado vacío:** qué falta y cuándo llegará («El dictamen final se emite el 24/02/2027»).
- **Franja de demostración:** banda ámbar a rayas arriba del todo, «DATOS DE PRUEBA · no son del estudio», en todas las pantallas del modo de prueba; y la misma marca, en pequeño, dentro de cada gráfico y de cada archivo descargado de ese modo.
- **Pantalla de elección de datos:** dos botones grandes del mismo tamaño, con su icono, su nombre y una línea debajo (sección 5.5); ninguno sale marcado por defecto.

**Gráficos con Plotly** (`vendor/plotly.min.js` local; las figuras se construyen en Python y se envían como JSON): plantilla propia oscura con fondos transparentes, rejilla `--rejilla`, ejes `#3A465C`, líneas de 2 px, marcadores de 8 px, barras con esquinas superiores de 4 px y una separación de 2 px entre ellas, etiquetas directas en lugar de leyenda cuando hay 4 series o menos, y una ventana flotante al pasar el ratón (con cruz en las series temporales). Sin gráficos de tarta, sin 3D y nunca dos ejes verticales: dos magnitudes distintas van en dos gráficos. Las fechas de todas las series temporales comparten eje.

**Tema claro** opcional (para imprimir o presentar), con sus propios colores comprobados sobre fondo blanco, no la inversión del oscuro.

## 8. Seguridad, pruebas y criterios de aceptación

La aplicación maneja el acceso a una cuenta real y los datos de un estudio pre-registrado, así que la seguridad y las pruebas se hacen desde la primera fase, no al final.

**Seguridad**

- **Servidor:** `run_django_app.py` arranca con `waitress` solo en `127.0.0.1` (no con `runserver`, que es para desarrollo). `DEBUG = False` salvo con `--dev`. `ALLOWED_HOSTS` solo `127.0.0.1` y `localhost`. El panel de administración de Django, solo con `--dev`.
- **Secretos de Django:** la `SECRET_KEY` se genera en el primer arranque y se guarda en `datos_locales/` con permisos solo del usuario; nunca en el repositorio.
- **Sesión y cabeceras:** CSRF activado, cookies `HttpOnly` y `SameSite=Strict`, sesión que caduca al cerrar el navegador y a las 8 horas, `X-Frame-Options: DENY` y una política de contenido que solo permite recursos propios (todo va dentro de `static/`).
- **Contraseñas:** Argon2 (`argon2-cffi`), validadores de Django con mínimo de 12 caracteres, bloqueo de 15 minutos tras 5 intentos y códigos de recuperación con hash y de un solo uso.
- **Registros:** un filtro de `logging` tacha cualquier cosa con forma de teléfono, PIN, cookie o token antes de escribir; las excepciones de Trade Republic se anotan solo con su tipo, como hace `tr_lectura`.
- **Sombra:** se aplica dos veces y en el servidor: `sombra.py` no descarga los prefijos bloqueados y un decorador `@visible_desde(FIN_SOMBRA)` en cada vista bloqueada devuelve el panel bloqueado cuando el modo es «real». `FIN_SOMBRA = 2027-02-01 00:00 Europe/Madrid` está en `settings.py`; si alguien lo cambia, el arranque lo avisa en la consola y lo anota. El modo de prueba no tiene sombra porque sus datos son sintéticos, y no puede abrir ningún archivo de `datos_locales/respaldo/`: `rutas.py` solo le da `datos_demo/`.
- **Modo en el servidor:** el modo vive en la sesión de Django y lo comprueba cada vista; no se puede forzar con un parámetro de la URL ni desde el navegador.
- **Encender y apagar la VM:** solo desde la terminal (no hay botón en la aplicación), con la regla de las ventanas de la sección 3.
- **Dependencias:** versiones fijadas en `requirements_django.txt` y `pip-audit` sin vulnerabilidades conocidas antes de cada entrega.

**Pruebas** (sin red ni Azure: Key Vault, Blob y Trade Republic se sustituyen por dobles en memoria)

| Qué se prueba | Comprobación |
| --- | --- |
| Inicio de sesión | Entra con lo correcto; error genérico con lo incorrecto; bloqueo tras 5 intentos |
| Alta | Sin código de alta no se crea; el teléfono y el PIN van al doble de Key Vault; un barrido de la base de datos no encuentra ni el teléfono ni el PIN |
| Recuperación | Funciona con un código válido; el mismo código no sirve dos veces |
| Paso obligatorio | Sin Trade Republic confirmado, cualquier URL del programa lleva a la pantalla 5.4; sin modo elegido, a la 5.5 |
| Modo de datos | Con «prueba», ningún lector abre un archivo fuera de `datos_demo/` (se comprueba vigilando las aperturas de archivos) y todas las pestañas responden con la franja; con «real» y el reloj en el 15/01/2027, las bloqueadas devuelven el panel bloqueado; cambiar de modo vacía lo del otro; un parámetro en la URL no cambia el modo |
| Datos de prueba neutros | En `datos_demo/`, la recompensa media de cada fuente y la rentabilidad de cada cartera no se separan de lo que da el azar (dentro de su intervalo del 95 %) |
| Descargas | En el modo de prueba, cada PNG, SVG y CSV lleva la marca «DATOS DE PRUEBA» |
| VM | Con un doble de Azure: `--apagar-vm` se niega dentro de cada ventana y apaga fuera; `--forzar` la apaga siempre; `--estado-vm` no cambia nada |
| Trade Republic | Con un cliente falso: `enviando` → `esperando` → `comprobando` → `bien`; código de autenticación; tiempo agotado y rechazo → `error` sin detalles; la carpeta temporal desaparece siempre; de 23:00 a 23:30 (lunes a viernes) no se lanza el inicio de sesión |
| Sombra | Con el reloj fijado en el 15/01/2027, las pestañas bloqueadas devuelven el panel bloqueado y la sincronización no pide sus prefijos; el 01/02/2027 se ven |
| Lectores | Cada módulo de `tfg_engine` lee `datos_demo/`; los datos de prueba tienen exactamente el esquema real, comprobado leyéndolos con las funciones de `tfg.comun` |
| Una sola forma | Las cifras de Operación y costes coinciden con `api_key.coste.resumen`; las métricas, con `tfg.comun.rendimiento` sobre los mismos datos |
| Diario | Se añade una fila con las reglas de `diario.py` (motivo obligatorio, escala del PM) y no se puede cambiar una anterior |
| Estructura | Ningún archivo de `django_app` importa `pytr`; `git diff` solo muestra cambios en `django_app/` y `docs/` |
| Pantallas | Cada vista responde 200 en el modo de prueba; capturas de todas las pantallas a 1366 × 768 y 1920 × 1080 en `django_app/capturas/`, revisadas a ojo (textos cortados, solapes, desbordes). Las capturas con datos reales van a `django_app/capturas/reales/`, que está en `.gitignore` porque el repositorio es público |

Además, siguen pasando todas las pruebas del repositorio (sección 15 de `docs/CONTEXTO_TFG.md`).

**Criterios de aceptación**

- [ ] `python django_app/run_django_app.py --demo` arranca en un portátil limpio siguiendo solo `LEEME_DJANGO_APP.md`.
- [ ] Las cuatro pantallas de acceso funcionan como en la sección 5, con el círculo que acaba en verde o en rojo, y después sale «Elegir los datos» con los dos botones.
- [ ] Con «Datos de prueba» se ven las 14 pestañas, los informes completos de los analistas y todos los gráficos con la marca «DATOS DE PRUEBA»; con «Datos reales», antes del 01/02/2027, solo lo de enero y el resto con candado.
- [ ] `--estado-vm`, `--encender-vm` y `--apagar-vm` funcionan, y `--apagar-vm` no apaga durante una ventana sin `--forzar`.
- [ ] Con la cuenta real, al pulsar Continuar llega la notificación al móvil y, tras confirmarla, `tr-sesion` queda renovada en Key Vault y la VM la usa en su siguiente ventana.
- [ ] Las 14 pestañas existen; las de enero enseñan datos reales y las bloqueadas, su panel con la fecha.
- [ ] Ninguna cifra se calcula fuera de las funciones del repositorio.
- [ ] El teléfono, el PIN y la cookie de Trade Republic no aparecen en la base de datos, los registros, las plantillas ni los mensajes de error.
- [ ] Todas las pruebas pasan, `pip-audit` está limpio y el repositorio sellado no ha cambiado.

## 9. Plan paso a paso

Se construye en ocho fases, cada una con pruebas que pasan antes de seguir. Para al final de las fases 1, 3 y 5, enseña capturas y espera el visto bueno de Javier. La aplicación no es parte del estudio: si alguna fase choca con el montaje del 27/12 o con las pruebas del 28 al 31/12, el montaje va primero.

1. **Fase 0 — Preparación (sin código de la aplicación).** Lee los tres documentos de `docs/`. Recorre los scripts de cada oficina y escribe el inventario de salidas: pestaña, archivo, formato, script que lo escribe, cuándo se actualiza y desde cuándo se puede ver. Guárdalo en `tfg_engine/datos/rutas.py` y como tabla en `LEEME_DJANGO_APP.md`. Si Javier tiene a mano el Scorecard o el Model Monitoring, compara la estructura y ajusta los nombres de la sección 4. **Entrega:** el inventario y una lista de dudas.
2. **Fase 1 — Esqueleto y aspecto.** Proyecto `tfg_trader` y aplicación `myapp` en `inst/django/`; `run_django_app.py` con `--demo`, `--dev`, `--puerto`, `--codigo-alta`, `--cambiar-contrasena`, `--sin-sincronizar`, `--estado-vm`, `--encender-vm` y `--apagar-vm [--forzar]`, servido con `waitress`; ajustes de seguridad; `tema.css`, fuentes locales, plantilla de Plotly; `base.html` con panel lateral, barra superior (con la pastilla del modo) y cinta; los componentes de la sección 7; la pantalla 5.5 «Elegir los datos»; las 14 pestañas vacías con sus estados «vacío» y «bloqueado» y la franja del modo de prueba. **Entrega:** capturas de todas. **Para y espera el visto bueno.**
3. **Fase 2 — Usuarios (`global.py`).** Modelos `Perfil`, `CodigoRecuperacion`, `CodigoAlta`, `IntentoAcceso` y `Sincronizacion`; pantallas 5.1, 5.2 y 5.3; cliente de Key Vault con `azure-identity` y `azure-keyvault-secrets` (las versiones que ya fija `trade_republic/requirements_tr.txt`); códigos de recuperación y bloqueo por intentos. **Entrega:** pruebas de acceso, alta y recuperación.
4. **Fase 3 — Trade Republic (pantalla 5.4; adelantada a la fase 2 el 29/12/2026, junto con el registro completo de 5.3).** `tfg_engine/trade_republic/conexion.py` con las funciones de `tr_lectura`, el hilo y sus estados, las tres URL (`estado`, `reintentar`, `codigo`), el `middleware` del paso obligatorio, el anillo SVG con su JavaScript de consulta cada 2 segundos y la regla de la ventana de la mañana. Primero con el cliente falso; la prueba con la cuenta real, solo cuando Javier diga y con él delante del móvil. **Entrega:** grabación o capturas de los estados y la prueba real. **Para y espera el visto bueno.**
5. **Fase 4 — Datos.** `modo.py` y `rutas.py` (la raíz de cada modo), `sincronizar.py` (descarga desde Blob por diferencias de SHA-256, solo prefijos permitidos, archivos de solo lectura, historial), `sombra.py`, `demo.py` (datos sintéticos neutros con el esquema real, incluidos los informes completos de los analistas; reutiliza los generadores de datos de prueba del repositorio si los hay) y los lectores de cada oficina en `tfg_engine`, que reciben siempre la raíz. Comprobar los permisos de Blob del usuario de Javier y, si falta uno, dar la orden de `az`. **Entrega:** pruebas de lectores, de modo y de sombra.
6. **Fase 5 — Pestañas de enero.** Inicio, Recomendaciones (lo de enero), Mi diario, Cartera real, Operación y costes, y la parte de «siempre» de Validación y Auditoría, en los dos modos: con los datos de prueba y con los datos reales que haya (de las pestañas de enero, que no están en sombra; nunca resultados de la prueba del 28 al 31/12 que lo estén). **Entrega:** capturas en los dos modos (las reales, fuera de git). **Para y espera el visto bueno.**
7. **Fase 6 — Pestañas de febrero.** Rendimiento, Aciertos y matrices de confusión, Hipótesis, Contraste de fuentes, Riesgo de mercado, Límites y alertas, Modelos de referencia, el resto de Validación y Auditoría y la parte de febrero de Recomendaciones (informes completos de los analistas), construidas y probadas con los datos de prueba, con las descargas para la memoria de demostración (PNG, SVG y CSV con la marca). Con los datos reales salen con candado hasta el 01/02/2027. **Entrega:** capturas en el modo de prueba.
8. **Fase 7 — Cierre.** `pip-audit`, revisión de los registros (nada sensible), todas las pruebas, capturas finales a las dos resoluciones, `LEEME_DJANGO_APP.md` completo y una revisión independiente: un subagente que no ha visto el código lo compara con este prompt y con los criterios de la sección 8. **Entrega:** informe corto con lo hecho, las pruebas, lo que falta y las desviaciones.

**Cómo trabajar**

- Commits pequeños por fase, con un mensaje que diga qué pestaña o pieza toca, y solo cuando Javier lo pida.
- Después de cada cambio, las pruebas de `django_app` y `python pruebas/prueba_estructura.py`.
- Si una decisión no está en este prompt ni en `docs/CONTEXTO_TFG.md`, pregunta antes de decidir; si es menor y se cambia en un momento, elige lo más seguro, díselo a Javier y sigue.
- Si para enseñar algo hiciera falta tocar una carpeta sellada, para y explica por qué: no lo cambies.
- Al final de cada fase, un resumen de cinco líneas: qué se ha hecho, qué pruebas pasan, dónde están las capturas, qué falta y qué necesitas de Javier.
