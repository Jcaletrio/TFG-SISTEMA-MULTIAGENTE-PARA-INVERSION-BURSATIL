# Sistema 2 (TFG): infraestructura, conexiones y operación

24 dic 2026 · @Javier Caletrio

El Sistema 2 cumple ya los ocho principios de infraestructura: los scripts, las 28 unidades de systemd y la parte de Azure están en el repositorio y se han probado sin Azure el 24/12/2026. Queda lo que solo puedes hacer tú con tus cuentas: meter dinero, crear los recursos, rellenar los secretos y la prueba en vivo del 28 al 31/12.

Esta guía sigue los puntos 0 a 8 de la guía del Sistema 1. Cada punto dice qué hacía el Sistema 1, qué hace el Sistema 2 y los pasos para montarlo y comprobarlo. Todo debe quedar hecho antes de la congelación del 27/12/2026.

El Sistema 1 sirve solo de ejemplo. El Sistema 2 no depende de él para nada, tampoco de su sesión de Trade Republic. El tope de gasto es de 50 € al mes, sumando Azure y la API de Claude.

## 0. Cómo usar esta guía

### 0.1 Qué cubre y cómo está organizada

La guía cubre solo la infraestructura: la máquina virtual de Azure, la conexión de solo lectura con Trade Republic, la API de Claude y sus modelos, el gasto, el horario de la máquina y Telegram. Los agentes, los prompts, las hipótesis y los modelos matemáticos solo aparecen cuando una pieza de infraestructura los ejecuta, los guarda o los paga.

Cómo usarla:

1. Lee entero el punto 0: principios, diferencias con el Sistema 1, ficheros, arquitectura, resultado de la comprobación y decisiones tomadas.
2. Cada punto del 1 al 8 tiene tres partes: qué hacía el Sistema 1, qué hace el Sistema 2 (ya en el repositorio) y los pasos para montarlo y comprobarlo.
3. Después del sello, cualquier cambio en el repositorio, en TradingAgents o en las unidades de systemd es una desviación del plan (§11). La detectan la comprobación diaria de la LoD2 y la auditoría (LoD3). Por eso todo lo de esta guía tiene que estar hecho antes del 27/12/2026.

| Punto | Qué cubre | Estado (24/12/2026) |
| --- | --- | --- |
| 0 | Cómo usar la guía: principios, ficheros, arquitectura y decisiones | Actualizado con las ocho decisiones tomadas |
| 1 | Conexión de solo lectura con Trade Republic | Hecho: caducidad por el JWT, aviso al móvil y renovación desde el portátil |
| 2 | Montaje de la máquina virtual en Azure, paso a paso | Hecho: `crear_recursos.sh` (Azure) e `instalar_vm.sh` (dentro de la VM) |
| 3 | API de Claude y modelos | Hecho: Sonnet 5.5 y Haiku 5.5 sin temperatura; lanzador de los 10 valores |
| 4 | Gasto mensual por debajo de 50 € | Hecho: topes duros (al día, 4 $ la rutina y 10 $ las pruebas, que nunca se comen el dinero de la rutina; 35 $ al mes), presupuesto de Azure y avisos |
| 5 | Encendido, rutina y apagado en su horario | Hecho: dos ventanas con Logic Apps y un temporizador de systemd |
| 6 | Recomendaciones y avisos al móvil por Telegram | Hecho: PDF y avisos en Python, sin n8n |
| 7 | Trampas conocidas y cómo se evitan | Hecho |
| 8 | Lista de comprobación del montaje | Hecho: del 24/12/2026 al 24/02/2027 |

Los puntos llevan la misma numeración que en la guía del Sistema 1, así que se pueden leer en paralelo.

### 0.2 Principios que se conservan y cómo los cumple hoy el TFG

Los seis primeros son los de la guía del Sistema 1; los dos últimos son propios del TFG. Desde el 24/12/2026 el Sistema 2 cumple los ocho; «Dónde» es el punto de esta guía que explica cómo.

| Principio | Sistema 1 | Sistema 2 | Estado | Dónde |
| --- | --- | --- | --- | --- |
| 1. Solo lectura con el bróker | El conector solo llama a métodos de lectura de pytr; una prueba busca nombres de órdenes | Tres capas que deniegan por defecto (métodos, WebSocket y HTTP); pytr solo existe en venv-bo, que solo puede leer tfg-bo; ningún agente tiene una herramienta de órdenes | Cumple | 1 |
| 2. Ningún secreto en el código ni en el repositorio | Secretos en Key Vault; la VM los lee con su identidad y genera el .env (600) | Todo en Key Vault; en cada arranque `tfg-secretos` copia la clave de la API y el token de Telegram a memoria (`/run/tfg-secretos`, root, 0600) y systemd los pasa solo a su proceso; teléfono y PIN nunca en la VM | Cumple | 2 y 3 |
| 3. Mínimo privilegio impuesto por la plataforma | RBAC de Azure, rol a medida de tres acciones, rol de solo lectura en PostgreSQL, clave de despliegue de solo lectura | Azure: la identidad de la VM solo lee 4 secretos, escribe en 2 contenedores, lee el diario y el coste; las Logic Apps, un rol de tres acciones. VM: un usuario por oficina, ACL y unidades endurecidas; 87 casos de la matriz correctos (24/12, Ubuntu 24.04) | Cumple | 2 |
| 4. Gasto con techo garantizado | VM encendida 2 h al día con apagado a hora fija; tope duro diario en el código | VM encendida solo 22:30–23:30 y 07:45–08:30; topes duros de la API en el lanzador (al día, 4 $ la rutina y 10 $ las pruebas; 35 $ al mes) y el mensual también en el espacio de trabajo; presupuesto de Azure de 12 € | Cumple | 4 y 5 |
| 5. Aislamiento de fallos | Un fallo de un conector o de un valor se anota y el ciclo sigue | Un valor que falla no para a los demás; un paso de la rutina que falla no para a los siguientes; parada de la LoD2 con códigos 10 y 11 | Cumple | 3 y 5 |
| 6. Avisos solo de lo nuevo | Telegram avisa de la sesión de Trade Republic, el ciclo fallido, el saldo, el crédito y la auditoría | `avisos.py`: sesión, agentes, gasto y saldo de la API, pasos fallidos, gasto de Azure, respaldo, diario rechazado y parada; cada aviso una sola vez | Cumple | 6 |
| 7. Skills revisadas y credenciales fuera del contexto del modelo | — | Ninguna skill instalada en vivo: de las colecciones revisadas solo se copiaron fórmulas validadas. La clave va en el entorno del proceso y los agentes no tienen herramientas de archivos ni de órdenes | Cumple | 3 |
| 8. Lo evaluado no cambia durante el estudio | Modelos y prompts sin cambios durante los tres meses | Sello de la LoD2 sobre el repositorio (también las cuatro carpetas de infraestructura), TradingAgents y sus dependencias fijadas, con comprobación diaria y cadena de huellas de la LoD3 | Cumple | 2 |

El principio 7 viene del aviso de Snyk (inyección de instrucciones en el 36 % de las skills analizadas). Como el sistema lee una cuenta real, cada SKILL.md y cada script se revisan antes de instalarlos, y ninguna credencial llega al contexto del modelo.

### 0.3 Qué cambia respecto al Sistema 1 y por qué

La diferencia de fondo es la separación de funciones: en el TFG cada oficina y cada línea de defensa corre con su propio usuario de Linux. Así la separación la impone el sistema operativo y no solo el código. El resto de diferencias sale de ahí o de lo que todavía falta montar.

| Aspecto | Sistema 1 | Sistema 2 (TFG) | Por qué |
| --- | --- | --- | --- |
| Empaquetado | Docker Compose: un contenedor con la aplicación y otro con PostgreSQL | Tres entornos de Python (común, TradingAgents y Back Office con pytr) y unidades de systemd endurecidas | Cada unidad corre con el usuario de su oficina y solo ve su carpeta |
| Datos | PostgreSQL 16, con un rol de solo lectura | Ficheros CSV y JSONL por oficina, con ACL y una cadena de huellas SHA-256 de la LoD3 | Un registro que la auditoría sella y comprueba fichero a fichero |
| Orquestación | Temporizadores de systemd | Un temporizador de systemd (`tfg-rutina.timer`) lanza `rutina.sh`, que arranca en orden una unidad por paso, cada una con su usuario; n8n ya no lanza nada (opción B) | Menos piezas en el camino crítico y todo sellado con el repositorio |
| Sesión de Trade Republic | Cookies en un volumen de Docker; se renueva por SSH con la VM encendida | Secreto `tr-sesion` en Key Vault; se renueva una vez al día desde el portátil con la VM apagada; la caducidad sale del JWT de `tr_refresh` | La VM solo está encendida dos horas al día |
| pytr | Fijado a un commit de GitHub (172bdef8) | Versión 0.4.10 de PyPI, comprobada por su hash | La misma idea: una versión fija que no cambia sin avisar |
| Clave de Claude | En Key Vault; `generar_env.sh` la copia al .env | En Key Vault; `tfg-secretos` la copia a memoria (`/run`) en cada arranque, nunca al disco | Rotarla es cambiarla en Key Vault |
| Modelos | Haiku 4.5 (nivel rápido, temperatura 0,3) y Sonnet 5 (nivel profundo, sin temperatura) | Haiku 5.5 (rápido) y Sonnet 5.5 (profundo), sin temperatura, con esfuerzo `low` y la versión de la API 2026-10-21 | Coste (decisión del 24/12); el ruido de muestreo se mide con la repetibilidad |
| Capa entre el código y la API | Cliente propio que calcula el coste de cada llamada y respeta un tope diario | TradingAgents con el parche (registro de cada llamada, salida estructurada nativa, esfuerzo en Haiku) + `ejecutar_universo.py` con `api_key/coste.py`: tope diario y mensual antes de cada valor | Un valor empezado nunca se corta; el siguiente solo empieza si cabe |
| Ciclos | Matutino a las 07:45 y nocturno a las 23:00 | Noche (22:35, lunes a viernes): agentes y, a las 23:05, el cierre del día (Back Office, Trade Republic, riesgo en sombra, LoD2, LoD3 y copia). Mañana (08:00, lunes a viernes): el PDF con las recomendaciones del día (desde el 30/12/2026) | Las recomendaciones se dan una vez al día, después del cierre de Nueva York |
| Horario de la VM | Encendida de 07:30 a 08:30 y de 22:30 a 23:30, con dos Logic Apps | 22:30–23:30 (L–V) y 07:45–08:30 (L–V), con cinco Logic Apps (también la ventana mensual del día 1) | Decisión del 24/12; la mañana, cambiada el 30/12 |
| Telegram | Python con la librería estándar: PDF diario y avisos | Igual: `pdf_diario.py` (reportlab) y `avisos.py`, con el usuario `tfg-tg`, que no puede leer nada en sombra | H4: ninguna métrica en sombra llega al móvil |
| Lo que ve el humano | PDF y panel web por túnel SSH | Solo el PDF, las notas de Obsidian (copia en solo lectura en el portátil) y lo que anota; riesgo, límites y modelos de referencia, en sombra | Que nada de eso influya en sus decisiones (H4) |
| Diario del humano | — | En el portátil; se sube a Blob y la VM solo lo acepta si amplía el anterior | Decides durante el día, con la VM apagada |
| Tope de gasto | 25 $ al mes (unos 23 €) | 50 € al mes, sumando Azure y la API de Claude, con IVA | Decisión del 24/12/2026 |

Una corrección a la guía del Sistema 1: su código dice que Opus 4.6 ya rechaza la temperatura, pero Opus 4.6 la admite; la retiraron los modelos 4.7 y posteriores ([fuente](https://dev.to/jangwook_kim_e31e7291ad98/claude-opus-47-effort-controls-and-migration-guide-dkd)). Con la versión de la API 2026-10-21, ningún modelo admite temperatura ([fuente](https://smartscope.blog/en/blog/claude-api-2026-10-21-fixing-temperature-removal-2026/)). Como Haiku 5.5 y Sonnet 5.5 no la admiten con ninguna versión, el Sistema 2 no fija temperatura y usa la versión por defecto del SDK.

### 0.4 Mapa de ficheros

La infraestructura vive en las cuatro carpetas que pediste: `maquina_virtual/`, `trade_republic/`, `n8n_telegram/` y `api_key/` (sin acentos ni espacios, para que Python pueda importarlas y las rutas de Linux no fallen). Son 74 ficheros; todos existen, tienen pruebas sin red y entran en el sello de la LoD2. El repositorio completo tiene 164 (26/12/2026) y está en GitHub: `Jcaletrio/TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL` (rama `dev` para el trabajo, `main` para la versión buena).

**Las cuatro carpetas**

| Carpeta | Ficheros principales | Para qué | En el Sistema 1 |
| --- | --- | --- | --- |
| `maquina_virtual/azure/` | `crear_recursos.sh`, `cloud-init.yaml`, `logic_apps.json`, `rol.json`, `presupuesto.json`, `politica_versiones.json` | Crea en Azure el grupo, Key Vault, almacenamiento, la VM, los roles, el horario y el presupuesto, desde Cloud Shell | `cloud-init.yaml`, scripts de PowerShell y Logic Apps a mano |
| `maquina_virtual/` | `instalar_vm.sh`, `systemd/` (28 unidades), `bin/rutina.sh`, `bin/ejecutar_agentes.sh`, `bin/bloquear_imds.sh` | Usuarios, carpetas con ACL, entornos de Python, unidades y la rutina de cada ventana; `--comprobar` prueba 87 permisos | `docker-compose.yml`, `01-roles.sh`, servicios `proy-*` |
| `maquina_virtual/` | `secretos.py`, `azure_rest.py`, `diario_desde_blob.py`, `respaldo.py`, `gasto_azure.py` | Secretos a memoria en cada arranque, diario desde el portátil, copia a Blob y gasto de Azure, solo con la librería estándar | `generar_env.sh`, `respaldo.sh` |
| `maquina_virtual/portatil/` | `diario.py`, `copiar_obsidian.ps1` y `.sh` | En tu portátil: anotar decisiones y subirlas; copiar Obsidian en solo lectura | No existía |
| `maquina_virtual/entorno/` | `fo.env`, `bo.env` y `vm.env` de ejemplo; `restricciones_ta.txt` | Configuración sin secretos y versiones fijadas de las 90 dependencias de TradingAgents | `.env` y `Docker/restricciones.txt` |
| `trade_republic/` | `tr_lectura.py`, `renovar_sesion.ps1` y `.sh`, `pruebas_tr_lectura.py`, `requirements_tr.txt` | Lectura en tres capas, caducidad por el JWT, renovación desde el portátil | `ingesta/trade_republic.py`, `notificaciones/sesion_tr.py` |
| `n8n_telegram/` | `telegram.py`, `pdf_diario.py`, `avisos.py`, `chat_telegram.py`, `pruebas_telegram.py` | PDF de cada mañana laborable y avisos de lo nuevo, con el usuario `tfg-tg` | `notificaciones/` |
| `api_key/` | `configuracion_agentes.env`, `coste.py`, `comprobar_clave.py`, `pruebas_api_key.py` | Modelos, esfuerzo, precios y topes fijados; una sola forma de calcular el coste | `config/settings.py`, `agentes/presupuesto.py` |

Cada carpeta tiene su LEEME con el detalle. Fuera de ellas, la infraestructura toca el lanzador de los 10 valores (`tfg/lod1_front_office/ejecutar_universo.py`), la comprobación previa (`antes_de_ejecutar.py`), el parche de TradingAgents (`refuerzo_fundamental.patch`, ahora con esfuerzo en Haiku 5.5 y salida estructurada nativa), las reglas de configuración (`tfg/comun/gobierno.py`), la auditoría (`auditoria_lod3.py`) y las pruebas (`pruebas/prueba_estructura.py`, `pruebas_gobierno.py` y `pruebas_lanzador.py`).

**Dónde vive cada pieza del TFG**

Esta tabla sitúa en la infraestructura todo lo que hemos decidido usar: quién lo ejecuta, cuándo y si paga llamadas a Claude.

| Pieza | Ficheros | Usuario y momento | Llama a Claude |
| --- | --- | --- | --- |
| TradingAgents v0.7.1 | `tradingagents/` con el parche, `ejecutar_universo.py`, `ejecutar_agentes.sh` | tfg-fo, cada noche laborable a las 22:35 | Sí: unas 25 llamadas a Haiku 5.5 y 2 a Sonnet 5.5 por valor |
| Trading-R1 (etiquetado ajustado por volatilidad) | `tfg/comun/etiquetado.py` | Lo importan el libro (mañana) y la LoD2 | No |
| FinMem e InvestorBench (memoria) | `memoria_a_obsidian.py`, `auditoria_memoria.py` | tfg-fo cada noche; la LoD2 en febrero | Solo `auditoria_memoria --llm` |
| FinAgent y QuantAgent (gráfico como imagen, analista técnico) | `experimento_grafico.py` (H5), `auditoria_cifras.py mercado` | tfg-lod2, febrero | Sí: 240 llamadas con imagen |
| FinCon (riesgo fuera del bucle) | `motor_riesgo.py`, `alerta_cartera_real.py`, `backtesting_var.py` | tfg-mo, cada mañana y el día 1 de cada mes | No |
| AlphaAgents (desacuerdo entre analistas) | `desacuerdo_analistas.py` | tfg-lod2, febrero | Sí: clasifica las posturas |
| FinRobot (el código calcula, el modelo explica) | Herramientas del analista fundamental en el parche, `auditoria_cifras.py` | tfg-fo cada noche; la LoD2 en febrero | Sí, dentro de TradingAgents y en el extractor de cifras |
| ContestTrade y TradingGroup | `concurso_fuentes.py` | tfg-lod2, febrero | No |
| FinSABER, StockBench y LiveTradeBench | `libro_carteras.py`, `referencias_finsaber.py`, `robustez.py` | tfg-bo cada mañana; la LoD2 en febrero | No (las repeticiones de `robustez.py` sí, del 28 al 31/12) |
| Atribución a factores | `atribucion_factores.py` | tfg-mo, febrero | No |
| Sesgo de anticipación | `control_anticipacion.py` | tfg-lod2, del 28 al 31/12 y en febrero | Sí: K repeticiones |
| Claude for Financial Services (tesis falsable) | `registro_tesis.py` y los campos de tesis del parche | tfg-bo, cada mañana | No |
| claude-trading-skills, quantitative-trading y trading\_skills | `limites.py`, `regimen.py`, `motor_riesgo.py`, `validar_skill_riesgo.py` (solo fórmulas validadas; ninguna skill instalada) | tfg-fo (límites en sombra), tfg-mo, tfg-lod2 | No |
| Trade Republic | `trade_republic/tr_lectura.py`, `conciliacion_back_office.py` | tfg-bo: estado al empezar cada ventana; instantánea y conciliación cada mañana; tú renuevas la sesión desde el portátil | No |
| Modelos matemáticos (Markowitz, 1/N y los congelados) | `modelos_referencia.py` | tfg-fo, cada noche después de los agentes | No |
| Organización por oficinas y líneas | Usuarios tfg-fo, tfg-bo, tfg-mo, tfg-lod2, tfg-lod3 y tfg-tg; `instalar_vm.sh` | Siempre | No |
| Métricas de riesgo de mercado | `motor_riesgo.py`, `backtesting_var.py`, `costes_liquidez.py` | tfg-mo, cada mañana (en sombra) | No |
| Rendimiento y contraste de predicciones | `rendimiento.py`, `contrastes_principales.py`, `rendimiento_fuentes.py` | tfg-lod2, 24/02 y 03/03/2027 | No |
| Validación, gobierno y riesgo del modelo | `validacion_lod2.py` (sello), inventario, seguimiento, parada y adecuación | tfg-lod2, cada noche en el cierre del día; la parada la lee el Front Office la noche siguiente | No, salvo las herramientas de arriba |
| Auditoría | `auditoria_lod3.py` | tfg-lod3, cada noche en el cierre del día; su cabeza va en el PDF de la mañana siguiente | No |
| Telegram | `n8n_telegram/` | tfg-tg: PDF cada mañana laborable a las 08:00; avisos al empezar y al terminar cada ventana | No |

Lo que llama a Claude es lo que cuesta dinero: en enero, TradingAgents (210 análisis) y, si caben en el tope, las repeticiones; del 28 al 31/12, las pruebas de repetibilidad y de sensibilidad; en febrero, además, las cinco herramientas de la LoD2. El punto 4 lo presupuesta.

### 0.5 Arquitectura de despliegue

*Diagram: Solo tfg-bo llega a Trade Republic y solo tfg-fo a la API de Claude (arquitectura de despliegue · una VM, un usuario por oficina)*

Flecha: quién llama a quién. En color: las conexiones sensibles. Fuera de sus ventanas, la VM está apagada.\
Trade Republic · solo lectura (pytr) · sin teléfono ni PIN\
Azure Key Vault · la VM lee 4 secretos · PIN y teléfono: tú\
Portátil de Javier · renueva la sesión TR · anota y sube el diario · copia Obsidian · SSH desde tu IP\
Máquina virtual de Azure · solo 2 h al día\
tfg-bo · Back Office (LoD1) · Trade Republic, libro · tesis, conciliación\
tfg-fo · Front Office (LoD1) · TradingAgents (10) · modelos de referencia\
tfg-mo · Middle Office (LoD2) · riesgo en sombra\
tfg-lod2 · Validación (LoD2) · sello y parada\
tfg-lod3 · Auditoría (LoD3) · cadena de huellas\
tfg-tg · mensajería · PDF y avisos\
root · infraestructura · rutina, secretos, diario, respaldo, gasto\
API de Claude · solo desde tfg-fo · Sonnet y Haiku 5.5\
Datos públicos · Yahoo, BCE, SEC · precios y cuentas\
Telegram · PDF de cada mañana · avisos a tu móvil\
Azure Blob Storage · respaldo, obsidian y diario · versiones durante 90 días\
Logic Apps (horario) · encienden 22:30 y 07:45 · desasignan 08:30 y 23:30\
Presupuesto y coste · 12 € al mes, aviso por correo · la VM lee el gasto\
renovar\
diario y Obsidian

Todo corre en una sola VM, con un usuario de Linux por oficina, y la VM solo está encendida en sus ventanas. Solo `tfg-bo` llega a Trade Republic, solo `tfg-fo` llega a la API de Claude y solo `tfg-tg` habla con Telegram; root orquesta y mueve los secretos, el diario y la copia, pero no ejecuta nada de las oficinas.

**Quién puede hacer qué y quién lo impone**

| Componente | Privilegio | Quién lo impone |
| --- | --- | --- |
| tfg-fo (agentes) | Escribe solo en `fo/`, en sus recomendaciones y en su estado; lee el ledger de tesis, el libro y el diario; no ve la cartera real, el riesgo, la validación ni la auditoría; recibe la clave de la API en el entorno del proceso | ACL y unidad endurecida (`ProtectSystem=strict`, `InaccessiblePaths`) |
| tfg-bo | Es el único usuario de oficina que puede pedir tokens a la identidad de la VM; lee `tr-sesion`; pytr solo está en su entorno | iptables sobre 169.254.169.254 (`tfg-imds`) y permisos de `venv-bo` |
| tfg-tg (Telegram) | Lee las recomendaciones, el estado sin secretos, la parada y la cabeza de la LoD3; escribe solo en `intercambio/telegram/`; no puede leer nada en sombra | ACL (la matriz lo prueba) y la regla R2: no importa nada del paquete |
| root | Secretos de cada arranque, rutina, diario desde el portátil, copia de seguridad y gasto de Azure; cada unidad de root, endurecida y con las capacidades justas | Código sellado; cada uso de sudo humano queda en `auth.log` |
| Identidad de la VM en Azure | Leer 5 secretos (`anthropic-api-key`, `fred-api-key`, `telegram-token`, `telegram-chat`, `tr-sesion`), escribir en `respaldo` y `obsidian`, leer `diario` y el coste del grupo | RBAC de Azure con alcance de secreto, de contenedor y de grupo (`crear_recursos.sh`) |
| Conector de Trade Republic | Solo lectura | Las tres capas de `tr_lectura.py` y su prueba de diseño |
| n8n | Se conserva con sus permisos de lectura (diario, parada, recomendaciones, cabeza de la LoD3); no arranca nada ni tiene sudo | ACL; su antiguo permiso de sudo se borra al instalar |
| tfg-mo, tfg-lod2 y tfg-lod3 | Cada uno escribe solo en su carpeta; la auditoría lo lee todo | ACL |
| El humano (javier) | Escribe su diario en el portátil (la VM solo acepta ampliaciones), la tesorería en BTC y renueva la sesión; sin sudo no ve nada de lo que está en sombra; sin rol de lectura sobre el contenedor `respaldo` | ACL, RBAC; cada sudo queda en `auth.log` y lo lista la LoD3 |
| Usuarios de sistema | Sin shell, sin contraseña y sin SSH | `nologin`, `passwd -l` y `DenyUsers` en sshd |
| Logic Apps | Leer, encender y desasignar la VM, y nada más | Rol a medida de tres acciones con alcance sobre la VM |

### 0.6 Comprobación de los scripts contra la infraestructura

Los 15 huecos que encontró la comprobación del 24/12 están corregidos en el repositorio, también los 3 críticos. Lo que queda depende de tus cuentas y se hace con los pasos de los puntos 2 a 6.

| # | Hueco | Gravedad | Cómo se ha corregido | Punto |
| --- | --- | --- | --- | --- |
| 1 | El comando de los agentes no recorría los 10 valores: `main.py` analiza solo NVDA, con fecha fija y en modo depuración | Crítica | `ejecutar_universo.py`: los 10 valores con la fecha del día, dos a la vez, cada uno aislado; lo usan la rutina, la repetibilidad y las perturbaciones | 3 |
| 2 | Nada cortaba las llamadas al llegar al tope; precios vacíos y un único precio para dos modelos | Crítica | `api_key/coste.py`: precio por modelo (con la regla de contexto largo de Haiku); antes de cada valor, tope diario de la rutina (4 $) o de las pruebas (10 $, sin tocar el dinero de la rutina que queda del mes) y mensual de 35 $; espacio de trabajo con el mismo límite | 4 |
| 3 | La sesión de Trade Republic caduca a las 24 horas y se leía del atributo de la cookie; textos y opciones del Sistema 1 | Crítica | Caducidad del `exp` del JWT de `tr_refresh`; `--proxima 23:05` (desde el 30/12/2026; antes, 07:55) y aviso al móvil; renovación desde el portátil (al entrar en la aplicación) con la VM apagada; nada del Sistema 1 | 1 |
| 4 | La VM no tenía horario | Alta | Cinco Logic Apps: 22:30–23:30 (L–V), 07:45–08:30 (L–V) y el día 1 de 09:00 a 13:30 | 5 |
| 5 | Tres temporizadores con `Persistent=true` | Alta | Un solo temporizador, `Persistent=false`, y una marca por ventana y fecha: nada se lanza fuera de su ventana | 5 |
| 6 | La LoD2 y la LoD3 iban a hora fija | Alta | Corren en el cierre del día (desde el 30/12/2026; antes, en la rutina de la mañana), en orden, después de todo lo que comprueban; la parada la lee el Front Office la noche siguiente | 5 |
| 7 | No había copia de seguridad | Alta | `respaldo.py`: copia incremental a Blob cada mañana, con versiones durante 90 días y espejo de Obsidian | 2 |
| 8 | Dentro de una unidad, un fallo detenía las órdenes siguientes | Alta | Una unidad por paso (28 en total) y la rutina sigue aunque un paso falle; cada fallo llega como aviso | 5 |
| 9 | No había avisos al móvil | Alta | `avisos.py`: sesión, agentes, gasto y saldo de la API, pasos fallidos, gasto de Azure, respaldo, diario rechazado y parada, cada uno una sola vez | 6 |
| 10 | El flujo de n8n no estaba en el repositorio | Media | Ya no hay flujo de n8n: la rutina y Telegram son código del repositorio, sellado | 5 y 6 |
| 11 | Las versiones de TradingAgents no estaban fijadas | Media | `restricciones_ta.txt` con las 90 dependencias exactas (las de las 1.447 pruebas); anthropic y reportlab fijadas en el entorno común | 2 |
| 12 | Faltaba la parte de Azure | Media | `crear_recursos.sh`, `cloud-init.yaml`, `logic_apps.json`, `rol.json`, `presupuesto.json` y `politica_versiones.json` | 2 |
| 13 | La clave de Claude se escribía a mano en `/etc/tfg/fo.env` | Media | Sale de Key Vault en cada arranque, solo a memoria (`/run/tfg-secretos`); `instalar_vm.sh` avisa si encuentra una clave en el disco | 3 |
| 14 | No había alerta de presupuesto de Azure ni lectura del gasto | Media | Presupuesto de 12 € con aviso por correo (80 % real, 100 % previsto) y `gasto_azure.py` con aviso por Telegram | 4 |
| 15 | Las herramientas de la LoD2 usaban `claude-opus-4-6` | Media | Usan `claude-sonnet-5-5` con esfuerzo fijado (retirada no antes del 28/09/2027) | 3 |

Además, la comprobación de hoy encontró y corrigió dos cosas que no estaban en la lista: Sonnet 5.5 no acepta forzar una herramienta, así que el Portfolio Manager habría perdido los campos de tesis (el parche usa ahora la salida estructurada nativa), y TradingAgents no pasaba el esfuerzo a Haiku 5.5 (lo pasa ahora). Y una consecuencia de las dos ventanas: tu diario no se podía escribir en la VM durante el día, así que ahora vive en tu portátil (punto 5).

Lo probado el 24/12/2026, sin Azure ni red, en Ubuntu 24.04 (el sistema de la VM):

| Prueba | Resultado |
| --- | --- |
| `instalar_vm.sh --sin-systemd --sin-red` y `--comprobar` | 87 de 87 permisos como se esperaba (antes 61), también que `tfg-tg` no lee nada en sombra |
| `systemd-analyze verify` sobre las 28 unidades | Ninguna da error (el mismo comando detecta un fallo puesto a propósito); los calendarios se interpretan en hora de Madrid |
| TradingAgents v0.7.1 con el parche | 1.447 pruebas pasan (35 del TFG); el parche aplica limpio sobre `c4544913` |
| `pruebas_tr_lectura` (pytr 0.4.10) y `tr_lectura comprobar` | Todo correcto; caducidad por el JWT y estado en JSON sin valores; control eficaz en diseño |
| `pruebas_api_key`, `pruebas_lanzador` | Precios, topes diario y mensual, aislamiento por valor, paralelo y hora límite |
| `pruebas_telegram` (servidor falso) | Envío, reintento, PDF sin métricas en sombra y avisos de una sola vez |
| `pruebas_maquina_virtual` (Azure falso) | Secretos, diario solo ampliación (también desde Excel), respaldo incremental y rutina |
| `prueba_estructura`, `pruebas_gobierno`, `pruebas_auditoria_lod3`, `pruebas_conciliacion`, `pruebas_estr`, `pruebas_limites` | Todo correcto, con las reglas nuevas (modelos sin temperatura, carpetas de infraestructura) |
| pyflakes, `bash -n` y shellcheck | Sin avisos |
| Resolución de las dependencias fijadas en Python 3.12 | Sin conflictos |

Sin probar desde aquí, porque necesitan tus cuentas: la creación en Azure, las llamadas reales a la API, el inicio de sesión real en Trade Republic y el bot de Telegram. Se prueban el 27 y el 28/12 con la lista del punto 8. La validación completa de la LoD2 (`validacion_lod2.py`) necesita precios y se repite en la VM al sellar.

### 0.7 Decisiones tomadas el 24/12/2026

Las ocho decisiones están tomadas y aplicadas en el repositorio. El Sistema 1 queda como ejemplo y nada del Sistema 2 depende de él.

| # | Decisión | Lo que decidiste | Cómo queda |
| --- | --- | --- | --- |
| 1 | ¿Sigue el Sistema 1 en enero? | Sí sigue; apágalo | Desactiva sus Logic Apps, desasigna su VM y, cuando hayas guardado lo que quieras, borra su grupo (órdenes en el punto 2). Hasta entonces no hay conflicto de sesión: el Sistema 2 tiene la suya |
| 2 | ¿Qué cuenta y cuánto dinero? | Tu cuenta personal, sin saldo | Azure: cuenta personal con tarjeta, pago por uso (≈ 9,6 € al mes con IVA; si es tu primera cuenta, 200 $ de crédito 30 días). Anthropic: compra 40 $, recarga automática de 20 $ por debajo de 10 $ y espacio de trabajo con límite de 35 $ al mes (puntos 2 a 4) |
| 3 | ¿Quién lanza la rutina? | Opción B | Un temporizador de systemd lanza `rutina.sh`; `pdf_diario.py` y `avisos.py` envían el PDF y los avisos; n8n se conserva sin función, con sus permisos de lectura |
| 4 | Modelos y temperatura | Haiku 5.5 y Sonnet 5.5; sin temperatura; manda el coste | Haiku 5.5 en el nivel rápido y Sonnet 5.5 en el profundo, esfuerzo `low`; si el 28/12 la rutina no cabe en 35 $, el profundo pasa a Haiku 5.5 antes del sello (regla del §7) |
| 5 | Tamaño de la VM | Aceptada la propuesta | Standard\_B2ls\_v2 (2 vCPU, 4 GiB), Ubuntu 24.04, disco StandardSSD de 32 GiB, Spain Central |
| 6 | Horario | Dos encendidos, como el Sistema 1: 22:30–23:30 y 07:30–08:30, apagada el resto, automático | Logic Apps de lunes a viernes por la noche y por la mañana (desde el 30/12/2026; antes, de martes a sábado), más el día 1 para el backtesting |
| 7 | Obsidian en el portátil | Copia en solo lectura, o algo mejor gratis | La VM deja las notas en el contenedor `obsidian` cada mañana y `copiar_obsidian.ps1` las baja marcadas como de solo lectura (céntimos al mes) |
| 8 | Orden y plazo | Aceptado | Hecho todo el 24/12; el 27/12 se monta en Azure y del 28 al 31/12 la prueba en vivo (punto 8) |

## 1. Conexión de solo lectura con Trade Republic

La VM lee tu cartera en solo lectura cada noche laborable a las 23:05, justo después del cierre de Trade Republic, y tú renuevas la sesión una vez al día al entrar en la aplicación (o con `renovar_sesion.ps1`), con la VM apagada. Ningún agente tiene una herramienta que envíe órdenes.

**Sistema 1 frente a Sistema 2**

|  | Sistema 1 | Sistema 2 |
| --- | --- | --- |
| Bloqueo de órdenes | Lista de métodos de lectura y una prueba que busca nombres de órdenes | Tres capas que deniegan por defecto: métodos de pytr, mensajes del WebSocket y HTTP; pytr solo en `venv-bo`, que solo lee `tfg-bo` |
| Dónde está la sesión | Cookies en un volumen de Docker | Secreto `tr-sesion` en Key Vault; la VM la copia a un directorio temporal privado que borra al salir |
| Caducidad | 24 horas desde el inicio de sesión (medido el 26/11) | Se lee del `exp` del JWT de `tr_refresh` y del atributo de la cookie; manda el menor |
| Renovación | Por SSH, con la VM encendida | Desde el portátil (`renovar_sesion.ps1`), con la VM apagada; el teléfono y el PIN solo los lee tu usuario |
| Aviso | Telegram, sesión a punto de caducar | Telegram al empezar cada ventana si la sesión ya caducó o no llega a la lectura de las 23:05 |

**Cuándo corre**

| Unidad (usuario `tfg-bo`) | Cuándo | Qué hace |
| --- | --- | --- |
| `tfg-bo-tr-estado` | 22:33 y 07:47 | Caducidad de la sesión, sin conectarse a Trade Republic; deja `estado/bo/tr_sesion.json` sin ningún valor |
| `tfg-bo-tr` | A las 23:05, en el cierre del día | Instantánea: cartera, efectivo, órdenes abiertas y movimientos, con huellas SHA-256; nunca sobrescribe |
| `tfg-bo-conciliacion` | Justo después | Compara con tu diario y con lo que recomendó el Portfolio Manager; falla si hay una rotura alta |

Si a las 22:33 la sesión no está bien, te llega el aviso y la rutina vuelve a mirarla a las 23:00, antes de leer la cartera a las 23:05: tienes ese margen para entrar en la aplicación y renovarla.

**Pasos**

1. Crea en Key Vault los secretos `tr-telefono` y `tr-pin` con tus valores, desde el portátil (`crear_recursos.sh` los deja con «pendiente»): `az keyvault secret set --vault-name <kv> -n tr-telefono --value "+34…"`. No los escribas en ningún otro sitio.
2. Prepara el portátil una vez: Python 3.12, la CLI de Azure (`winget install Microsoft.AzureCLI`), `az login`, el entorno `.venv-tr` con pytr 0.4.10 comprobado por su hash (`trade_republic/LEEME_TRADE_REPUBLIC.md`, apartado 2).
3. Renueva la sesión: `.\trade_republic\renovar_sesion.ps1 -KeyVault https://<kv>.vault.azure.net`. Confirma en la app de Trade Republic. Verás «Sesión guardada en Key Vault; utilizable hasta dd/mm hh:mm». Si Windows contesta que el script «no está firmado digitalmente» (directiva de ejecución de PowerShell), lánzalo con permiso solo para esa vez, sin cambiar la configuración del equipo: `powershell -ExecutionPolicy Bypass -File .\trade_republic\renovar_sesion.ps1 -KeyVault https://<kv>.vault.azure.net`. Duración medida el 27/12/2026: 24 horas (renovada a las 20:25, utilizable hasta las 20:25 del día siguiente).
4. En la VM, comprueba el control y la lectura:

   ```bash
   sudo -u tfg-bo env PYTHONPATH=/srv/tfg/repo /srv/tfg/venv-bo/bin/python -m trade_republic.tr_lectura comprobar --codigo-agentes /srv/tfg/tradingagents
   sudo systemctl start tfg-bo-tr-estado tfg-bo-tr && sudo cat /srv/tfg/intercambio/estado/bo/tr_sesion.json
   ```
5. Anota en el plan la duración real de la sesión que veas el 27 o el 28/12.

**Comprobación**: `comprobar` termina en «control eficaz en diseño»; la instantánea deja `cartera_real.csv` con tus posiciones con los tickers del universo; con la sesión a menos de un día, te llega el aviso «Renueva hoy».

Renueva una vez al día entre las 08:30 y las 22:00: así la sesión llega a la comprobación de la noche y a la lectura de la mañana siguiente.

## 2. Montaje de la máquina virtual en Azure, paso a paso

Todo Azure se crea con un script en Cloud Shell (`crear_recursos.sh`) y la VM se prepara con `instalar_vm.sh`: unos 90 minutos, el 27/12. El Sistema 2 va en su propio grupo de recursos, `rg-tfg-sistema2`, con tu cuenta personal.

### 2.1 Apagar el Sistema 1

Entra en Cloud Shell con la cuenta donde vive el Sistema 1 y busca su grupo y su VM (`az group list -o table`, `az vm list -o table`). Después:

```bash
G1=<grupo del Sistema 1>; VM1=<VM del Sistema 1>
# 1) que nada la vuelva a encender: desactiva sus Logic Apps
for id in $(az resource list -g $G1 --resource-type Microsoft.Logic/workflows --query "[].id" -o tsv); do
  az resource update --ids $id --set properties.state=Disabled -o none; done
# 2) desasignarla (deja de costar cómputo; el disco y la IP siguen costando)
az vm deallocate -g $G1 -n $VM1
# 3) cuando hayas guardado lo que quieras conservar, borrar el grupo entero (deja de costar todo)
az group delete -n $G1 --yes --no-wait
```

Revoca también su clave de la API en la consola de Anthropic y, si quieres, su bot de Telegram (@BotFather → /deletebot). El Sistema 2 usa su propia clave, su bot y su sesión de Trade Republic.

### 2.2 La cuenta de Azure y el dinero

Azure no se recarga por adelantado: cobra a la tarjeta cada mes lo que gastas (≈ 8 €, ≈ 9,6 € con IVA; punto 4).

1. Entra en portal.azure.com con tu cuenta personal.
2. Si nunca has tenido Azure con ella: **Crear una cuenta gratuita**. Pide teléfono y tarjeta (una autorización de 1 $ que se devuelve) y da 200 $ de crédito durante 30 días.
3. **Actívala ya a pago por uso** (Suscripciones → tu suscripción → Actualizar). Si no, Azure la desactiva al día 30, que caería a mitad de enero; al actualizar conservas lo que quede del crédito.
4. Si la cuenta ya tuvo la prueba gratuita, elige directamente **Pago por uso** con tu tarjeta.
5. El presupuesto de 12 € al mes y sus avisos los crea el script (paso 2.3).

### 2.3 Crear los recursos

En tu portátil, saca tu IP pública y tu clave SSH (créala si no tienes):

```powershell
curl.exe ifconfig.me                      # tu IP pública
ssh-keygen -t ed25519                      # solo si no tienes ~/.ssh/id_ed25519
type $HOME\.ssh\id_ed25519.pub             # tu clave pública
```

**Antes, la cuota de la VM.** Una suscripción nueva de pago por uso tiene 10 vCPU por región, pero **0 para la familia «Standard Bsv2»**, la de `Standard_B2ls_v2`, y sin cuota `az vm create` falla. Pide que la suban a 2 en la región donde vayas a montar: portal.azure.com → **Cuotas** → **Proceso** → región → «Standard Bsv2 Family vCPUs» → **Nueva solicitud de cuota** → 2. También puede pedirse con `az rest` contra `Microsoft.Quota` (proveedor `Microsoft.Quota` registrado), que es como se hizo el 27/12/2026. Es gratis y una subida tan pequeña suele aprobarse sola en un minuto; si se rechaza, abre una petición al soporte (gratis con el soporte básico, pero revisada a mano). Lo que pasó el 27/12/2026 con la suscripción del TFG:

| Región | Resultado |
| --- | --- |
| Spain Central | Cuota aprobada sola en un minuto: **es donde está montado el Sistema 2** |
| Europa Occidental | Cuota aprobada, pero la región **no acepta clientes nuevos**: Azure rechaza crear el Key Vault (`RequestDisallowedByAzure`) |
| Europa del Norte | Subida automática **rechazada** (habría hecho falta el soporte) |

Para saber, sin crear nada, si una región acepta tu suscripción, valida una plantilla con un Key Vault, una cuenta de almacenamiento y una IP pública: `az deployment group validate -g <grupo> --template-file <plantilla> --parameters region=<región>`. Las restricciones de tipo «Zone» que muestra `az vm list-skus` no impiden nada: el script crea la VM sin zona.

En portal.azure.com abre **Cloud Shell (Bash)** y descarga el repositorio de GitHub (es público: no pide usuario ni contraseña). Usa la rama que tiene la versión que se va a sellar: `dev` hasta que la fusiones en `main`; después, `main`.

```bash
RAMA=dev
git clone -b $RAMA https://github.com/Jcaletrio/TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL.git
cd TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL/maquina_virtual/azure
bash crear_recursos.sh --mi-ip <tu IP> --clave-ssh "<tu clave pública>" --correo <tu correo>
```

| Recurso | Nombre | Para qué |
| --- | --- | --- |
| Grupo de recursos | `rg-tfg-sistema2` (Spain Central) | Todo el Sistema 2 junto; borrarlo lo borra todo |
| Key Vault | `kv-tfg2-xxxxxx` (RBAC) | Seis secretos; la VM solo puede leer cuatro |
| Cuenta de almacenamiento | `sttfg2xxxxxx` | Contenedores `respaldo`, `obsidian` y `diario`; registro de Key Vault |
| Máquina virtual | `vm-tfg2`, Standard\_B2ls\_v2, Ubuntu 24.04, 32 GiB StandardSSD | Con identidad administrada y arranque seguro; SSH solo desde tu IP |
| Logic Apps | `la-tfg2-encender-noche`, `-manana`, `-mensual`, `la-tfg2-apagar`, `-mensual` | El horario (punto 5), con un rol que solo enciende y desasigna esta VM |
| Presupuesto | `tfg-sistema2`, 12 € al mes | Correo al 80 % del gasto real y al 100 % del previsto |

Al terminar, el script imprime la IP de la VM y los valores de `/etc/tfg/vm.env`. Guárdalos. Si falla a mitad, corrige y vuelve a lanzarlo: es repetible y recuerda los nombres en `.nombres`. Cloud Shell se cierra a los 20 minutos sin tocarlo y pierde los archivos: si falla, copia antes la salida de `cat .nombres`, y en una sesión nueva vuelve a crear `.nombres` con esos dos valores antes de relanzarlo, para no duplicar el Key Vault y el almacenamiento.

El 27/12/2026 el script tenía dos fallos, ya corregidos (§11 del plan): se cortaba sin mensaje al generar el sufijo de los nombres, y se paraba en el paso 3 porque la CLI no encontraba la cuenta de almacenamiento al buscar su clave (ahora los contenedores se crean por el plano de administración, sin claves). Ese día se terminó de lanzar desde el portátil, en Git Bash, con la CLI de Windows. Si lo haces así, ten en cuenta tres cosas: `MSYS_NO_PATHCONV=1`, para que Git Bash no convierta los ámbitos `/subscriptions/…` en rutas de archivo; quitar el `\r` de cada respuesta de `az`; y pasar las rutas de archivo (`@/ruta`, `--custom-data`) en formato Windows (`cygpath -w`).

### 2.4 Rellenar los secretos desde el portátil

El script los crea con el valor «pendiente» para que ningún secreto pase por Cloud Shell. Réllenalos desde tu portátil (`az login` primero):

| Secreto | Valor | Punto |
| --- | --- | --- |
| `anthropic-api-key` | La clave del espacio de trabajo `sistema2-tfg` | 3 |
| `fred-api-key` | La clave gratuita de FRED (datos macro de los agentes; opcional: si falta, los agentes siguen sin datos macro). Añadido el 27/12 | 3 |
| `telegram-token`, `telegram-chat` | El token de tu bot y el identificador de tu chat | 6 |
| `tr-telefono`, `tr-pin` | Tu teléfono (+34…) y tu PIN de Trade Republic | 1 |
| `tr-sesion` | No se escribe a mano: lo guarda `renovar_sesion.ps1` | 1 |

`az keyvault secret set --vault-name kv-tfg2-xxxxxx -n <secreto> --value "<valor>"`. Nunca los pegues en un chat ni en un archivo. Escrito así, el valor queda en el historial de PowerShell (PSReadLine); para que no quede, pídelo sin mostrarlo:

```powershell
$s = Read-Host -AsSecureString "Valor"
az keyvault secret set --vault-name kv-tfg2-xxxxxx -n <secreto> --value ([Net.NetworkCredential]::new('', $s).Password) -o none
Remove-Variable s
```

El 27/12/2026 se guardaron los cinco con un ayudante de un solo uso que los pedía con `getpass` y los escribía con el SDK de Key Vault del entorno `.venv-tr` (`AzureCliCredential`). Para comprobar que ya no están en «pendiente» sin ver su valor, cuenta sus versiones: `az keyvault secret list-versions --vault-name kv-tfg2-xxxxxx -n <secreto>` (dos o más: rellenado).

### 2.5 Preparar la VM

1. Desactiva `la-tfg2-apagar` en el portal (Logic Apps → Desactivar) mientras instalas, y enciende la VM (`az vm start -g rg-tfg-sistema2 -n vm-tfg2`).
2. Entra en la VM: `ssh javier@<IP>`.
3. En la VM (git ya viene instalado por `cloud-init.yaml`; usa la misma rama que en el paso 2.3):

   ```bash
   RAMA=dev
   git clone -b $RAMA https://github.com/Jcaletrio/TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL.git ~/TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL
   git clone https://github.com/TauricResearch/TradingAgents ~/TradingAgents
   cd ~/TradingAgents && git checkout c4544913
   git apply --3way ~/TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL/tfg/lod1_front_office/agentes/refuerzo_fundamental.patch
   cd ~/TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL
   sudo bash maquina_virtual/instalar_vm.sh --tradingagents ~/TradingAgents --humano javier --endurecer-ssh
   sudo nano /etc/tfg/vm.env /etc/tfg/bo.env     # los valores que imprimió crear_recursos.sh
   sudo nano /etc/tfg/fo.env                      # SEC_EDGAR_USER_AGENT con tu nombre y tu correo
   sudo systemctl start tfg-secretos && sudo ls -l /run/tfg-secretos   # fo.env, lod2.env y tg.env
   sudo bash maquina_virtual/instalar_vm.sh --comprobar --humano javier     # 87 permisos
   ```

   El sello guarda el commit de TradingAgents y la huella del parche aplicado encima, así que no hace falta hacer commit del parche.

   Los scripts no tienen el bit de ejecución en el repositorio (se subieron desde Windows), así que `instalar_vm.sh` se lanza con `sudo bash`; él mismo da permiso de ejecución a los de `maquina_virtual/bin/` que usa systemd. Es repetible: si cambias algo del repositorio, vuelve a lanzarlo y conserva `/etc/tfg/*.env` y los secretos. Para pasar las 1.447 pruebas de TradingAgents sin tocar `venv-ta` (es el sistema evaluado), hazlo en un entorno aparte con las mismas versiones: `python3 -m venv ~/venv-pruebas-ta`, copia `/srv/tfg/tradingagents` a `~/ta-pruebas`, `pip install -c /srv/tfg/repo/maquina_virtual/entorno/restricciones_ta.txt ~/ta-pruebas pytest pytest-subtests` y `python -m pytest -q -p no:cacheprovider` dentro de la copia.
4. Comprueba la clave (punto 3), Telegram (punto 6) y Trade Republic (punto 1).
5. Lanza una rutina de prueba a mano: `sudo /srv/tfg/repo/maquina_virtual/bin/rutina.sh noche --forzar` y mira el PDF en tu móvil y `/srv/tfg/intercambio/estado/vm/`.
6. Sella con la validación (como `tfg-lod2`, la orden de `maquina_virtual/LEEME_MAQUINA_VIRTUAL.md`) y vuelve a activar `la-tfg2-apagar`.

### 2.6 Copia de seguridad

Cada mañana `respaldo.py` sube lo nuevo de `/srv/tfg` (oficinas e intercambio, sin cachés ni entornos) al contenedor `respaldo`, con la misma ruta, y las notas de Obsidian a `obsidian`. Las versiones anteriores de cada archivo se guardan 90 días. Tú no tienes rol de lectura sobre `respaldo` (tiene carpetas en sombra); para restaurar en febrero, asígnatelo a propósito y baja lo que necesites con `az storage blob download-batch --auth-mode login --account-name <st> --source respaldo --destination <carpeta>`.

## 3. API de Claude y modelos

Los agentes usan Claude Haiku 5.5 en el nivel rápido y Claude Sonnet 5.5 en el profundo, sin temperatura y con el esfuerzo de razonamiento en `low`, porque manda el coste. Todo está fijado y sellado en `api_key/configuracion_agentes.env`.

**Sistema 1 frente a Sistema 2**

|  | Sistema 1 | Sistema 2 |
| --- | --- | --- |
| Nivel rápido (analistas, investigadores, Trader, debate de riesgo) | Haiku 4.5, temperatura 0,3 | Haiku 5.5: 0,10 $ / 0,50 $ por millón de tokens (0,50 / 2,50 si la entrada pasa de 100.000) |
| Nivel profundo (Research Manager, Portfolio Manager) | Sonnet 5, sin temperatura | Sonnet 5.5: 2 $ / 10 $ por millón |
| Temperatura | Fijada donde se podía | No se fija: los dos la rechazan con un error 400; el ruido se mide con la repetibilidad |
| Esfuerzo | — | `low` en los dos (por defecto sería medio en Haiku y alto en Sonnet) |
| Corte de entrenamiento | — | Junio de 2026 en los dos, antes de enero de 2027 |
| Retirada | — | No antes del 07/10/2027 (Haiku 5.5) y del 28/09/2027 (Sonnet 5.5) |
| Clave | Key Vault → `.env` | Key Vault → memoria (`/run/tfg-secretos/fo.env`) en cada arranque |
| Tope | Diario, en el cliente propio | En el lanzador, diario de la rutina (4 $), diario de las pruebas (10 $) y mensual (35 $); el mismo mensual en el espacio de trabajo de Anthropic |

**Dos cambios en el parche de TradingAgents**, encontrados al comprobar estos modelos (con ellos pasan las 1.447 pruebas):

- **Salida estructurada nativa.** TradingAgents pedía la decisión del Portfolio Manager forzando una herramienta, y Sonnet 5.5 no acepta forzarla: habría contestado en texto libre y se perderían los campos de tesis. Ahora usa `output_config.format` (esquema JSON).
- **Esfuerzo en Haiku 5.5.** TradingAgents no le pasaba el esfuerzo, así que habría ido con el medio aunque la configuración fije el bajo.

Además, `antes_de_ejecutar.py` no lanza los agentes si la configuración no cumple las reglas (modelos sin temperatura, esfuerzo fijado, precio para cada modelo, topes positivos), y la LoD2 comprueba cada mañana, en el registro de llamadas, qué modelo contestó cada llamada.

**Pasos: meter dinero y crear la clave** (console.anthropic.com, tu cuenta personal):

1. **Settings → Billing → Buy credits: 40 $** (más el IVA si eres particular en España). Cubre las pruebas del 28 al 31/12 y el arranque de enero, y deja historial de pago, que ayuda a salir del nivel de evaluación con el que puede empezar una organización nueva.
2. **Auto reload**: cuando el saldo baje de 10 $, recargar 20 $. Así ninguna noche se queda sin analizar por falta de saldo; el gasto lo limitan los topes, no el saldo.
3. **Settings → Workspaces → Create** `sistema2-tfg`, con límite de gasto mensual de **35 $**.
4. **API keys → Create key**. Si la consola pregunta «Where does your code run?», elige **Somewhere else** (la única opción que da una clave). Rellena: **Name** `vm-tfg2`; **Expires** **1 year** (la opción por defecto, 30 días, la caducaría a mitad de enero y los agentes dejarían de funcionar); **Linked account** tú; **Scope** **`sistema2-tfg`** (por defecto sale «Default workspace», que no tiene el límite de 35 $). Cópiala una sola vez a Key Vault desde el portátil, sin que quede en el historial (punto 2.4).
5. En la VM, compruébala (cuesta menos de 2 céntimos):

   ```bash
   sudo systemctl restart tfg-secretos
   sudo systemd-run --pipe --wait -p User=tfg-fo -p EnvironmentFile=/run/tfg-secretos/fo.env \
        -p EnvironmentFile=/srv/tfg/repo/api_key/configuracion_agentes.env -E PYTHONPATH=/srv/tfg/repo \
        /srv/tfg/venv-ta/bin/python -m api_key.comprobar_clave --llamada
   ```

**Comprobación**: los dos modelos salen disponibles, cada llamada mínima contesta «OK» con su coste, y la llamada con temperatura se rechaza con un error 400, como prevé la configuración. Si sale «SIN SALDO» o un límite de velocidad, revisa Billing y Limits en la consola. El 27/12/2026: «Resultado: bien» (la prueba de la temperatura manda el parámetro en `extra_body`, porque el SDK fijado, anthropic 2.25.0, ya no lo admite como argumento; §11 del plan).

El lanzador de cada noche es `tfg/lod1_front_office/ejecutar_universo.py`: los 10 valores con la fecha del día, dos a la vez, cada uno aislado (un valor que falla no para a los demás), sin empezar ninguno después de las 23:05 ni si no cabe en los topes. Deja cada recomendación para el PDF y el gasto del día y del mes para los avisos.

## 4. Gasto mensual por debajo de 50 €

Un mes de enero cuesta como máximo ≈ 49 € con IVA: hasta 39,6 € de la API (tope duro de 35 $) y ≈ 9,6 € de Azure. Cuentas con el euro a 1,07 $ (24/12/2026) y el 21 % de IVA.

| Concepto | Detalle | Al mes, sin IVA | Con IVA |
| --- | --- | --- | --- |
| VM (cómputo) | Standard\_B2ls\_v2, ≈ 49 h en enero (44 ventanas de 1 h y la mensual) | ≈ 2,2 $ |  |
| Disco | StandardSSD de 32 GiB | ≈ 2,4 $ |  |
| IP pública | Standard estática (se cobra también con la VM apagada) | ≈ 3,7 $ |  |
| Key Vault, Blob, Logic Apps, coste | Por uso; las Logic Apps entran en las 4.000 acciones gratis | < 0,5 $ |  |
| **Azure** |  | **≈ 8,5 $ ≈ 8 €** | **≈ 9,6 €** |
| **API de Claude** | Tope duro mensual | **≤ 35 $ ≈ 32,7 €** | **≤ 39,6 €** |
| **Total** |  |  | **≤ 49,2 €** |

Con el euro a 1,05 $ el máximo sube a ≈ 49,9 €. Si el euro bajara más, baja el tope mensual en la configuración y en el espacio de trabajo antes del sello.

**Cuánto gastará de verdad la API.** Estimación por valor y día: unas 25 llamadas a Haiku 5.5 (≈ 0,06 $) y 2 a Sonnet 5.5 (≈ 0,12 $), entre 0,10 $ y 0,20 $. Para los 210 análisis de enero son entre 21 $ y 42 $. El punto de corte es ≈ 0,164 $ por análisis (35 $ entre los 210 análisis y el margen que el lanzador deja para los dos últimos). Diciembre es el mes caro: las pruebas de los cuatro días llenan casi todo el tope (≈ 32 $ con 0,10 $ por análisis).

**Regla del §7** (`python -m api_key.coste plan-pruebas --mes diciembre|enero`, con el coste medido). Primero la rutina del mes; lo que sobra del tope del mes va a las pruebas, sin pasar del tope diario de las pruebas y dejando el margen que el lanzador necesita, así que lo que dice la regla es lo que el lanzador dejará correr. Diciembre, el 28/12 por la mañana (coste del 27/12 y lo ya gastado en diciembre): cada uno de los cuatro días, K repeticiones (de 3 a 5) y las cuatro perturbaciones, o en cuántos valores caben (rotan cada día). Enero, el 31/12 (coste de los cuatro días de prueba): repetibilidad sin perturbaciones los miércoles 13, 20 y 27 si caben K ≥ 3 cada día; si no, el 13 y el 27; si no, el 20; si no, ninguno. Si ni la rutina de enero cabe, el nivel profundo pasa a Haiku 5.5 antes de las pruebas de diciembre, porque estas se hacen con la configuración que se sellará.

| Coste medido por análisis | Diciembre (cada uno de los 4 días) | Enero | API en diciembre |
| --- | --- | --- | --- |
| 0,06 $ | K = 5 y las 4 perturbaciones | K = 5 los días 13, 20 y 27 | ≈ 24 $ |
| 0,08 $ | K = 5 y las 4 perturbaciones | K = 5 los días 13, 20 y 27 | ≈ 32 $ |
| 0,10 $ | K = 3 y las 4 perturbaciones | K = 4 los días 13, 20 y 27 | ≈ 32 $ |
| 0,12 $ | K = 3; perturbaciones en 8 de los 10 valores | K = 3 los días 13 y 27 | ≈ 35 $ |
| 0,15 $ | K = 3; perturbaciones en 4 de los 10 valores | Sin repeticiones (quedan las de diciembre) | ≈ 34 $ |
| > 0,164 $ | Con la configuración nueva | La rutina no cabe: el nivel profundo pasa a Haiku 5.5 (≈ 0,07 $ por análisis, ≈ 15 $ al mes) |  |

**Las cuatro barreras**

| Barrera | Dónde | Qué hace |
| --- | --- | --- |
| Topes del lanzador | `api_key/configuracion_agentes.env` y `coste.py` | Antes de cada valor suma lo gastado y lo previsto: la rutina, con su tope diario de 4 $; las repeticiones y perturbaciones (registro dentro de `pruebas_modelo`), con el suyo de 10 $ y sin empezar nunca si dejarían sin dinero a la rutina que queda del mes; todo junto, 35 $ al mes. Si no cabe, no lo empieza y avisa |
| Límite del espacio de trabajo | Consola de Anthropic, `sistema2-tfg` | 35 $ al mes: la API rechaza las llamadas por encima, aunque el código fallara |
| Horario de la VM | Logic Apps | La VM solo cuesta cómputo en sus ventanas; si alguna no se apagara, salta el presupuesto |
| Presupuesto y avisos | Azure (12 € al mes) y Telegram | Correo al 80 % del gasto real y al 100 % del previsto; por Telegram, gasto de Azure al 80 % y al 100 %, gasto de la API al 80 % y al 100 %, previsión por encima del tope y «sin saldo» |

**Dinero que hay que meter**: en Anthropic, 40 $ ahora (más IVA) con recarga automática de 20 $ por debajo de 10 $ (punto 3); en Azure, nada por adelantado: la tarjeta paga cada mes lo gastado, y el crédito de 200 $ de una cuenta nueva cubre diciembre y la primera mitad de enero (punto 2).

## 5. Encendido, rutina y apagado en su horario

La VM se enciende dos veces al día: de 22:30 a 23:30 (lunes a viernes) para los agentes y, a las 23:05, el cierre del día (Back Office, Trade Republic, riesgo, validación y auditoría), y de 07:45 a 08:30 (lunes a viernes) para mandarte a las 08:00 el PDF con las recomendaciones del día. Hasta el 30/12/2026 el cierre iba por la mañana, de martes a sábado, y el PDF por la noche (§11 del plan). Fuera de esas horas está desasignada y no cuesta cómputo.

**Quién la enciende y la apaga** (Logic Apps, hora de Madrid)

| Logic App | Cuándo | Qué hace |
| --- | --- | --- |
| `la-tfg2-encender-noche` | Lunes a viernes, 22:30 | Enciende la VM |
| `la-tfg2-encender-manana` | Lunes a viernes, 07:45 | Enciende la VM |
| `la-tfg2-encender-mensual` | Día 1, 09:00 | Enciende la VM para el backtesting mensual |
| `la-tfg2-apagar` | Todos los días, 08:30 y 23:30 | Desasigna la VM |
| `la-tfg2-apagar-mensual` | Día 1, 13:30 | Desasigna la VM |

Dentro de la VM, `tfg-rutina.timer` lanza la rutina 2 minutos después de cada arranque (y a las 22:36, a las 07:56 de lunes a viernes y el día 1 a las 09:06, por si ya estaba encendida). `rutina.sh` decide la ventana por el reloj de Madrid, así que un arranque que se retrase no se pierde; una marca por ventana y fecha impide repetirla, y `Persistent=false` impide lanzar una rutina de ayer. Si la enciendes a mano fuera de horario, no hace nada.

**Ventana de noche (lunes a viernes)**

| Hora aprox. | Unidad (usuario) | Qué hace |
| --- | --- | --- |
| 22:32 | `tfg-vm-diario` (root) | Trae tu diario y el resumen de Investing del portátil, solo si amplían el anterior |
| 22:33 | `tfg-bo-tr-estado` (tfg-bo), `tfg-tg-sesion@noche` (tfg-tg) | Caducidad de la sesión de Trade Republic y su aviso |
| 22:34 | `tfg-fo-agentes` (tfg-fo) | Comprobación previa (configuración fijada, parada de la LoD2) y los 10 valores, dos a la vez, con topes; ninguno empieza después de las 23:05 |
| ≈ 22:50 | `tfg-fo-referencias`, `tfg-fo-memoria`, `tfg-fo-riesgo` (tfg-fo) | Modelos de referencia, memoria en Obsidian y riesgo por operación (en sombra) |
| ≈ 22:52 | `tfg-bo-ledger`, `tfg-bo-fichas`, `tfg-bo-consenso@<fecha>`, `tfg-bo-estr`, `tfg-bo-libro` (tfg-bo) | Ledger y fichas de tesis, consenso de Yahoo, €STR, libro de carteras y calidad de los datos |
| 23:05 | `tfg-bo-tr`, `tfg-bo-conciliacion` (tfg-bo) | **Cierre del día**: instantánea de Trade Republic (tras su cierre de las 23:00) y conciliación con tu diario |
|  | `tfg-fo-limites` (tfg-fo), `tfg-mo-motor`, `tfg-mo-cartera-real` (tfg-mo) | Cortacircuitos, motor de riesgo y riesgo de la cartera real, en sombra |
|  | `tfg-lod2-comprobar` (tfg-lod2), `tfg-lod3-cadena` (tfg-lod3) | Sello, inventario, seguimiento y parada; eslabón de la cadena de huellas |
| ≈ 23:15 | `tfg-vm-gasto-azure`, `tfg-vm-respaldo` (root), `tfg-tg-avisos@noche` (tfg-tg) | Gasto de Azure, copia de seguridad y avisos |

**Ventana de mañana (lunes a viernes; la fecha es la de los agentes de la noche laborable anterior)**

| Hora aprox. | Unidad (usuario) | Qué hace |
| --- | --- | --- |
| 07:47 | `tfg-bo-tr-estado` (tfg-bo) | Caducidad de la sesión de Trade Republic, sin conectarse, para que el PDF te diga si llega a la lectura de esa noche |
| 08:00 | `tfg-tg-pdf@<fecha>`, `tfg-tg-avisos@manana` (tfg-tg) | **PDF con las recomendaciones del día** (el del lunes, las del viernes por la noche) y avisos |

El día 1 de cada mes, de 09:00 a 13:30: `tfg-mo-backtesting` (backtesting del VaR y del ES, en sombra), copia y avisos.

Cada paso es una unidad con su usuario y su aislamiento: si uno falla, los demás siguen y te llega el aviso con la orden para ver su registro. Si un paso empezaría después de las 23:24 o de las 08:24, se omite y se avisa, para que el apagado no corte nada a mitad.

**Un día del estudio**

1. **22:30–23:00.** Los agentes analizan los 10 valores para la sesión siguiente.
2. **08:00.** Te llega el PDF con las recomendaciones del día.
3. **Durante el día.** Lees el PDF, decides y, antes de operar, anotas cada decisión en tu portátil y la subes: `python -m maquina_virtual.portatil.diario decision NVDA Overweight --pm Buy --accion modifica --motivo "…"` y después `… diario subir --cuenta <st>`. Renuevas la sesión de Trade Republic al entrar en la aplicación (punto 1). Operas a mano en Trade Republic.
4. **22:32 de ese día.** La VM trae tu diario; si cambiaste o borraste una fila, lo rechaza y te avisa.
5. **23:05.** Cierre del día: la VM lee tu cartera, el Back Office concilia tus operaciones con tu diario y la LoD2 y la LoD3 cierran el día.

**Fin del estudio.** La rutina de noche no lanza los agentes después del 29/01/2027 (`TFG_ULTIMO_DIA_AGENTES`), aunque las Logic Apps sigan encendiendo la VM. La noche del viernes 29/01 cierra el último día (a las 23:05) y el PDF con sus recomendaciones llega el lunes 01/02 a las 08:00. Después, desactiva `la-tfg2-encender-noche` y `la-tfg2-encender-manana` y deja la mensual (backtesting del 1/02).

## 6. Recomendaciones y avisos al móvil por Telegram

Cada mañana laborable (lunes a viernes), a las 08:00, te llega un PDF con las recomendaciones del día, decididas la noche anterior; y en cualquier ventana, un aviso cuando algo pide que actúes. Lo envía Python con el usuario `tfg-tg`, sin n8n.

**Qué te llega y qué no**

| Te llega | No te llega nunca (H4) |
| --- | --- |
| PDF: la recomendación del Portfolio Manager de cada valor, ordenadas de compra a venta, con la escala en español, la tesis, los pilares, lo que la invalidaría, los catalizadores y el plan del trader; el estado de los agentes, de la parada y de la sesión de Trade Republic; la cabeza de la LoD3 al pie | Riesgo de mercado, límites, alertas de la cartera real, modelos de referencia ni rendimiento: están en sombra hasta el final del estudio |
| Avisos: sesión de Trade Republic caducada o que no llega a la lectura de las 23:05; valores que fallaron o no empezaron; gasto de la API al 80 % y al 100 %, previsión por encima del tope y «sin saldo»; un paso de la rutina que falló; gasto de Azure; respaldo con fallos; diario rechazado; parada de la segunda línea | Lo garantiza el diseño: `tfg-tg` no puede leer las carpetas en sombra (lo prueba la matriz de permisos) y `n8n_telegram` no puede importar nada del resto del paquete (regla R2) |

Cada aviso sale una sola vez (los que piden actuar cada día, como la sesión caducada, una vez por ventana). El texto va siempre en texto plano, así que nada que escriba un modelo puede meter formato o enlaces.

**Pasos: crear el bot** (10 minutos)

1. En Telegram, abre @BotFather → `/newbot` → nombre `TFG Sistema 2`. Te da el token; no lo pegues en ningún chat ni archivo.
2. Escríbele «hola» a tu bot.
3. En el portátil, en la carpeta del repositorio: `python -m n8n_telegram.chat_telegram` (pide el token sin mostrarlo y te dice el identificador de tu chat) y `python -m n8n_telegram.chat_telegram --prueba <id>`.
4. Guárdalos en Key Vault: `az keyvault secret set --vault-name <kv> -n telegram-token --value "<token>"` y lo mismo con `telegram-chat`.
5. En la VM: `sudo systemctl restart tfg-secretos && sudo systemctl start tfg-tg-avisos@noche`; después, `journalctl -u tfg-tg-avisos@noche`.

**Comprobación**: la rutina de prueba del punto 2.5 te manda el PDF; el pie del mensaje lleva las recomendaciones en una línea cada una y la cabeza `LoD3 · eslabón n · …`.

**La cabeza de la LoD3.** Cada noche, en el cierre del día, la auditoría añade un eslabón a su cadena de huellas y deja su cabeza en `lod3/publico/cabeza.txt`. El PDF de la mañana siguiente la lleva al pie y en el texto del mensaje, así que queda guardada en Telegram, fuera de la VM. En febrero exportas el chat (Telegram Desktop → Exportar historial → JSON) y `auditoria_lod3 informe --telegram result.json` comprueba que cada cabeza coincide con la cadena.

**Obsidian en tu portátil (decisión 7).** Cada noche la VM copia las notas de tesis y de memoria al contenedor `obsidian`. Cuando quieras, con la VM apagada, `.\maquina_virtual\portatil\copiar_obsidian.ps1 -Cuenta <st>` las baja a `Obsidian\TFG Sistema 2` y marca cada archivo como de solo lectura. Ábrelo en Obsidian como bóveda. Cuesta céntimos al mes (unos pocos MB) y no necesita sincronización de pago ni la VM encendida.

## 7. Trampas conocidas y cómo se evitan

Veintiocho trampas, las del Sistema 1 que siguen valiendo y las que han salido al preparar y montar el Sistema 2 (de la 23 a la 28, el 26 y el 27/12/2026); todas están evitadas en el código o en los pasos.

| # | Trampa | Qué pasaría | Cómo se evita |
| --- | --- | --- | --- |
| 1 | cloud-init con caracteres que no son ASCII | Azure rechaza o corrompe el primer arranque | `cloud-init.yaml` solo en ASCII (lo comprueban las pruebas) |
| 2 | Temporizadores con `Persistent=true` y la VM apagada | Al encender, se lanzan los pasos perdidos fuera de su ventana | Un solo temporizador, `Persistent=false`, y una marca por ventana y fecha |
| 3 | Arranque que se retrasa unos minutos | Un temporizador a hora fija no llega a dispararse | También se lanza 2 minutos después de cada arranque y decide la ventana por el reloj |
| 4 | Apagado a hora fija con un paso a medias | Ficheros cortados | Los pasos que empezarían después de las 23:24 o 08:24 se omiten y se avisa; los agentes no empiezan valores después de las 23:05 |
| 5 | Zona horaria de las Logic Apps | Encendidos una hora antes o después con el cambio de hora | `Romance Standard Time` en las cinco, y `TZ=Europe/Madrid` en todas las unidades |
| 6 | Roles de Azure recién asignados | Fallan las primeras llamadas durante unos minutos | `crear_recursos.sh` reintenta durante 3 minutos |
| 7 | Rol con alcance de un secreto que todavía no existe | La asignación falla | El script crea antes los secretos con «pendiente» |
| 8 | Secretos escritos en Cloud Shell | Quedan en su historial | Se rellenan desde el portátil; el script nunca recibe un secreto |
| 9 | La IP pública cuesta con la VM apagada | Gasto que no se ve | Está contada en el presupuesto (≈ 3,7 $ al mes); sin ella la VM no tendría salida a Internet |
| 10 | Cuenta gratuita de Azure de 30 días | Se desactiva a mitad de enero | Actualizar a pago por uso el primer día (punto 2.2) |
| 11 | Temperatura con Haiku 5.5 o Sonnet 5.5 | Error 400 en cada llamada | No se fija; `antes_de_ejecutar.py` no lanza los agentes si alguien la pone |
| 12 | Sonnet 5.5 no acepta forzar una herramienta | El Portfolio Manager pierde los campos de tesis | El parche usa la salida estructurada nativa |
| 13 | TradingAgents no pasaba el esfuerzo a Haiku | Esfuerzo medio, más tokens y más coste | El parche se lo pasa |
| 14 | Organización nueva en la API | Límites de velocidad bajos el primer día | Comprar créditos ya y probar la clave el 27/12; 3 reintentos por llamada; dos valores a la vez |
| 15 | Sin saldo en la API | Valores sin analizar | Recarga automática y aviso «sin saldo» |
| 16 | Sesión de Trade Republic de 24 horas | La lectura de la noche falla | Caducidad por el JWT, aviso al empezar cada ventana, renovación diaria al entrar en la aplicación y nueva comprobación a las 23:00, antes de la lectura de las 23:05 |
| 17 | Una segunda sesión web de Trade Republic | Podría cerrar la otra | Solo hay una: la del Sistema 2 (el Sistema 1 se apaga) |
| 18 | Excel reescribe el diario (fechas, comillas, ANSI) | La VM ve filas cambiadas | Anotar con `portatil/diario.py`; la VM normaliza CRLF, BOM y ANSI antes de comparar |
| 19 | Repeticiones de diciembre después de medianoche | TradingAgents trata la fecha como pasada y retiene datos sin fecha | Entre las 22:00 y las 23:59, con `--hasta 23:45` |
| 20 | Una dependencia de TradingAgents cambia de versión | El sistema evaluado cambia sin tocar el repositorio | `restricciones_ta.txt` con las 90 versiones exactas |
| 21 | Una clave escrita en el disco de la VM | Copias sin control | Solo en memoria (`/run`); `instalar_vm.sh` avisa si encuentra una en `fo.env` |
| 22 | Un texto de un modelo o de Trade Republic con formato o instrucciones | Formato roto o inyección en el PDF o en los avisos | Texto plano en Telegram, escape en el PDF, limpieza en Trade Republic; nunca llega al contexto de otro modelo |
| 23 | Un antivirus del portátil que analiza HTTPS (Avast) | La CLI de Azure y Python fallan con `CERTIFICATE_VERIFY_FAILED` contra Key Vault, Graph y Blob | Excepciones para `https://*.vault.azure.net/*`, `https://graph.microsoft.com/*` y `https://*.blob.core.windows.net/*` (o desactivar su análisis de HTTPS) antes del montaje; el emisor del certificado tiene que ser Microsoft |
| 24 | Suscripción nueva sin cuota para la familia de la VM | `az vm create` falla a mitad del script | Pedir antes la cuota de «Standard Bsv2» a 2 vCPU en la región (punto 2.3) |
| 25 | Región que no acepta clientes nuevos (Europa Occidental, 27/12/2026) | Azure rechaza el Key Vault con `RequestDisallowedByAzure` | Validar la región sin crear nada antes de lanzar el script (punto 2.3); el Sistema 2 está en Spain Central |
| 26 | Clave de la API con la caducidad y el espacio por defecto de la consola | Caducaría a los 30 días (a mitad de enero) y sin el límite de 35 $ | Caducidad de 1 año y espacio `sistema2-tfg` al crearla (punto 3) |
| 27 | Scripts sin bit de ejecución (subidos desde Windows) y directiva de ejecución de PowerShell | «Permission denied» en la VM y «no está firmado digitalmente» en el portátil | `sudo bash maquina_virtual/instalar_vm.sh` (punto 2.5); `powershell -ExecutionPolicy Bypass -File …` solo para esa vez (punto 1) |
| 28 | ACL de usuario con nombre que pesa más que la del grupo | El Front Office y el Back Office no podían escribir en `intercambio/obsidian` (memoria de los agentes y fichas de tesis) | `instalar_vm.sh` les da rwx por nombre en esa carpeta (corregido el 27/12/2026, §11 del plan) |
| 29 | Sellar la validación con un día a medias | De lunes a viernes, entre la 01:00 y las 22:00 de Madrid, Tokio ya tiene el cierre del día y Nueva York no: el bloque C de `validacion_lod2.py` falla con «… no es una sesión con precios» (28/12/2026). Las unidades de la mañana no tienen el problema (comprobado el 28/12) | Sellar entre las 22:00 y la 01:00, o en fin de semana; el 31/12, después del cierre de Nueva York |
| 30 | Libro con menos de dos sesiones desde la primera recomendación | El 29/12, el 2/01 y el 5/01 el libro fallaba, avisaba de un paso fallido y no corría el control de calidad de los precios | Desde el 28/12/2026 dice «aún no hay dos sesiones» y termina sin error, y los cortacircuitos y el motor dicen que no hay nada que medir (§11 del plan). Para sellar la validación hace falta el libro corto: se rehace con `--inicio 2026-12-21 --inicio-largo 2017-01-01` |

## 8. Lista de comprobación del montaje

Márcala a medida que avances. Lo del 24 al 27/12 tiene que estar hecho antes de la congelación; lo del 28 al 31/12, antes del sello.

**Del 24 al 26/12: cuentas y dinero**

- [x] Apagar el Sistema 1: Logic Apps desactivadas y VM desasignada (punto 2.1). Hecho el 26/12: borrado entero (grupo, Key Vault purgado, rol, presupuesto, Docker y `~/.pytr`)
- [x] Azure: cuenta personal con tarjeta y actualizada a pago por uso (punto 2.2)
- [x] Anthropic: 40 $ de crédito, recarga automática, espacio `sistema2-tfg` con límite de 35 $ y clave `vm-tfg2` (punto 3; la clave, el 27/12, con caducidad de 1 año)
- [x] Bot de Telegram creado y probado con `chat_telegram --prueba` (punto 6)
- [x] Portátil: Python 3.12, CLI de Azure, entorno `.venv-tr` con pytr comprobado por su hash (punto 1)

**27/12: montaje**

- [x] `crear_recursos.sh` en Cloud Shell sin errores; guardados la IP y los valores de `vm.env` (punto 2.3). El 27/12, en Spain Central, terminado desde el portátil tras corregir dos fallos del script
- [x] Los seis secretos rellenados desde el portátil; `tr-sesion` con `renovar_sesion.ps1` (puntos 1 y 2.4)
- [x] `la-tfg2-apagar` desactivada mientras instalas
- [x] TradingAgents en `c4544913` con el parche aplicado limpio (16 archivos; 1.447 pruebas pasadas); `instalar_vm.sh` sin errores (punto 2.5)
- [x] `/etc/tfg/vm.env`, `bo.env` y `fo.env` rellenados; `/run/tfg-secretos` con `fo.env`, `lod2.env` y `tg.env`
- [x] `instalar_vm.sh --comprobar`: 87 de 87 permisos
- [x] `comprobar_clave --llamada`: dos modelos, «OK» y la temperatura rechazada (punto 3)
- [x] `tr_lectura comprobar`: «control eficaz en diseño»; `tfg-bo-tr` deja tu cartera (punto 1)
- [x] Rutina de prueba a mano: PDF en el móvil y todos los pasos «bien» en `estado/vm/` (punto 2.5). El 27/12: 10 de 10 valores, 0,080 $ por análisis y PDF enviado; `tfg-fo-memoria` falló por la ACL de Obsidian (corregida y repetida, «bien») y `tfg-fo-referencias` falla hasta que se calibren los modelos de referencia en la congelación
- [x] Copia de seguridad: blobs en `respaldo` y `obsidian`; `copiar_obsidian.ps1` baja las notas en solo lectura (punto 6)
- [x] Diario: una decisión de prueba con `portatil/diario.py`, subida y traída por la VM
- [x] `la-tfg2-apagar` activada otra vez

**27/12: congelación (prompt 4)**

- [x] `tesoreria_btc.csv` en `/srv/tfg/fo/datos/` con las compras de bitcoin de Metaplanet de 2026, sacadas de sus avisos oficiales (Javier lo revisa)
- [x] `limites.py cortacircuitos --historico 2023-01-01` y umbrales fijados en `tfg-fo-limites.service` (§9 del plan)
- [x] Instantánea de la amplitud de tradermonty con su SHA-256; `modelos_referencia.py calibrar`; `potencia.py` con tres persistencias y tabla del §6; `calendario_macro.py congelar`
- [x] Libro con libro largo, `backtesting_var.py`, `validacion_lod2.py` (dictamen y sello) e `inventario_modelos.py fichas` (30 modelos)
- [x] Entorno del Back Office con las mismas versiones fijadas que el común (`requirements.txt`)
- [x] Clave gratuita de FRED en Key Vault (`fred-api-key`) y comprobada en la VM (IPC, tipo de la Fed y bono a 10 años llegan a los agentes; la clave no aparece en la salida); StockTwits y Reddit, anotados como limitación (bloquean Azure)
- [ ] Horquillas con la bolsa abierta: Tokio la noche del 27 al 28/12 y Nueva York la tarde del 28/12, con temporizadores de un solo uso en la VM (`systemctl list-timers 'horquilla-*'`). La VM sigue encendida y `la-tfg2-apagar` desactivada hasta terminar las pruebas de la noche del 28/12
- [ ] 31/12: `costes_liquidez.py estimar --hasta 2026-12-31`, con los cierres del 30/12 (tabla de costes con su SHA-256)

**Del 28 al 31/12: prueba en vivo**

- [x] 28/12 por la mañana: `python -m api_key.coste plan-pruebas --mes diciembre` (y `--mes enero` para ver si cabe la rutina); si la rutina de enero no cabe, el nivel profundo pasa a Haiku 5.5 antes de las pruebas. K y N anotados en el plan (§7). Con 0,080 $ por análisis: K = 5 y las cuatro perturbaciones en los 10 valores; la rutina de enero cabe (≈ 17 $), así que el nivel profundo sigue en Sonnet 5.5
- [x] 28/12: `robustez.py repetibilidad --preparar K` y `sensibilidad_agentes preparar --n-valores N` (`maquina_virtual/LEEME_MAQUINA_VIRTUAL.md`). Las cuatro noches, a las 22:00, las lanza un temporizador de un solo uso por noche (`systemctl list-timers 'prueba-noche-*'`), que antes vuelve a copiar la memoria del sistema a las repeticiones
- [ ] Cada noche del 28 al 31: VM encendida a mano desde las 21:45 y `la-tfg2-apagar` desactivada; la rutina a su hora y, entre las 22:00 y las 23:59, las K repeticiones y las perturbaciones; al terminar, `la-tfg2-apagar` activada otra vez. Decisión de Javier (28/12): la VM sigue encendida sin parar desde el 27/12 hasta terminar las pruebas del 31/12 (≈ 3 $ más), así que no hace falta encenderla a las 21:45; las rutinas de noche y de mañana se lanzan igual a su hora (`tfg-rutina.timer`). Límites de la API de la cuenta, medidos el 28/12: 13.000 peticiones y 10 millones de tokens de entrada por minuto, de sobra para la rutina y las pruebas a la vez
- [ ] Cada mañana: la rutina sin pasos fallidos; la parada de la LoD2 en «no»
- [x] Anotar la duración real de la sesión de Trade Republic: 24 horas desde que se renueva (28/12: renovada a las 11:29, utilizable hasta las 11:29 del 29/12; anotado en el §10 del plan)
- [ ] 31/12: `plan-pruebas --mes enero` con el coste de los cuatro días: K y días de enero anotados en el plan; `robustez.py repetibilidad --preparar K --raiz …/repeticiones_enero`
- [ ] 31/12: dictamen inicial de adecuación y sello de la LoD2 con el repositorio de la VM

**Enero**

- [ ] 1/01: comprobación del sello y primera noche del estudio (es viernes y laborable en la rutina)
- [ ] Cada día: renovar la sesión de Trade Republic (entrar en la aplicación) entre las 08:30 y las 22:00
- [ ] Cada decisión: anotada y subida antes de operar
- [ ] Cada aviso: atendido; si algo cambia en el repositorio, anotarlo como desviación (§11)
- [ ] Los días de prueba que diga la regla (13, 20 y 27, o los que quepan): VM encendida a mano desde las 21:45, `la-tfg2-apagar` desactivada, repeticiones entre las 22:00 y las 23:59 y `la-tfg2-apagar` activada otra vez
- [ ] 01/02, después de las 08:30 (cuando haya llegado el último PDF, el de las decisiones del 29/01): desactivar `la-tfg2-encender-noche` y `la-tfg2-encender-manana`

**Febrero**

- [ ] 1/02: backtesting mensual (ventana de 09:00); informe de la LoD3 con la exportación de Telegram y el registro de Key Vault
- [ ] 24/02: contrastes, rendimiento y dictamen final de adecuación; después, decidir si se borra el grupo `rg-tfg-sistema2`

### Fuentes

- Guía «Sistema 1: infraestructura, conexiones y operación» (PDF de 81 páginas que adjuntaste el 24/12/2026), usada solo como ejemplo.
- Repositorio del TFG, versión del 24/12/2026 (148 ficheros, con las carpetas `maquina_virtual`, `trade_republic`, `n8n_telegram` y `api_key`).
- [Claude Opus 4.7: controles de esfuerzo y migración](https://dev.to/jangwook_kim_e31e7291ad98/claude-opus-47-effort-controls-and-migration-guide-dkd): Opus 4.6 admite temperatura y Opus 4.7 no.
- [La versión de la API 2026-10-21 y la temperatura](https://smartscope.blog/en/blog/claude-api-2026-10-21-fixing-temperature-removal-2026/): con esa versión, ningún modelo admite temperatura.
- [Precios de la API de Claude](https://platform.claude.com/docs/en/about-claude/pricing) y [modelos](https://platform.claude.com/docs/en/about-claude/models/overview): precios de Haiku 5.5 y Sonnet 5.5, fechas de corte y de retirada.
- [Límites de velocidad y de gasto de la API](https://platform.claude.com/docs/en/api/rate-limits): niveles, topes de gasto y el error al llegar al límite del espacio de trabajo.
- [Precios de las máquinas virtuales Linux de Azure](https://azure.microsoft.com/en-us/pricing/details/virtual-machines/linux/), de los discos administrados y de las IP públicas (Spain Central).
- [Tipo de cambio de referencia euro/dólar del BCE](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/eurofxref-graph-usd.en.html), para pasar los topes en dólares a euros.
