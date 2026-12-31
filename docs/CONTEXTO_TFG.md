# TFG «Sistema Multiagente en apoyo a la inversión bursátil» — contexto completo para continuar en Claude Code

**Autor del TFG:** Javier Caletrio Misas · **Documento redactado el 23/12/2026 y actualizado el 25/12/2026, el 26/12/2026 y el 27/12/2026** · **Versión del código descrita:** `TFG_sistema_multiagente.zip` del 25/12/2026, entregado con este documento (163 archivos; su SHA-256, en `SHA256SUMS.txt`, que va aparte porque este archivo está dentro del zip). **Desde el 26/12/2026** el código vive en el repositorio de GitHub `Jcaletrio/TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL` (rama `dev` para el trabajo; `main` recibe la versión buena al fusionar): los 163 archivos del zip, subidos carpeta a carpeta, más `.gitignore` (164), con los cambios de la sección 14.0 bis; el 27/12, `analisis_final.py` (165) y los cambios de la sección 14.0 ter. Respecto al del 23/12 (105 archivos), añade las carpetas de infraestructura `maquina_virtual/`, `trade_republic/`, `n8n_telegram/` y `api_key/`, quita `vm/`, cambia los modelos, el presupuesto y la rutina (sección 14.0) y trae dentro `CLAUDE.md` y `docs/` con todos los documentos para seguir en Claude Code. **Plan pre-registrado:** revisión 116 del 24/12/2026. **Guía de infraestructura:** Claude Doc «Sistema 2 (TFG): infraestructura, conexiones y operación».

Este documento reúne todo lo que se ha hecho y decidido en la conversación de varios días con Claude (del 16 al 25 de diciembre de 2026) para que Claude Code pueda seguir el trabajo sin perder nada. A partir de aquí empieza el estudio real: la máquina virtual de Azure, la cuenta de Trade Republic en solo lectura, Obsidian y Telegram (sin n8n desde el 24/12), con las recomendaciones y las validaciones de verdad.

Las referencias completas, con enlaces, están en el PDF que acompaña a este archivo (`Referencias_TFG.pdf`, 161 referencias en 15 grupos). Aquí se citan por nombre y, cuando hace falta, con su enlace.

## Índice

0. Cómo usar este documento en Claude Code (y reglas que no se pueden romper)
1. El TFG en una página
2. Historia de la conversación y de las decisiones
3. Agentes de trading académicos: qué se tomó de cada uno
4. Benchmarks y sesgo de anticipación
5. Skills de Claude, conectores y fuentes de datos (Trade Republic incluido)
6. Modelos matemáticos de referencia
7. Organización profesional: oficinas, líneas de defensa y separación en la VM
8. Métricas de riesgo de mercado
9. Métricas de rendimiento y contraste de predicciones
10. Validación, gobierno y riesgo de modelo
11. Carpetas y scripts, uno a uno (los 164 archivos)
12. Operación: Azure, las dos ventanas diarias, Telegram, el diario y Obsidian
13. Calendario y pasos que quedan, en orden
14. Pendientes, incoherencias detectadas y preguntas abiertas
15. Estado de las pruebas a 26/12/2026
16. Glosario

---

## 0. Cómo usar este documento en Claude Code

### 0.1 Punto de partida

1. *Hecho el 26/12/2026:* el zip se descomprimió y se subió carpeta a carpeta al repositorio de GitHub `Jcaletrio/TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL`, un commit por carpeta. Desde entonces la versión de referencia es el historial de git (no hay `SHA256SUMS.txt`): cada cambio se hace en la rama `dev` y pasa a `main` al fusionar. La VM descarga el código de GitHub (guía, puntos 2.3 y 2.5).
2. Este archivo ya está dentro como `docs/CONTEXTO_TFG.md`, junto con `docs/PLAN_PREREGISTRADO.md`, `docs/GUIA_INFRAESTRUCTURA.md`, `docs/PROMPT_DJANGO_APP.md`, `docs/REVISION_POR_PARES.md`, `docs/Referencias_TFG.pdf` y `docs/EMPIEZA_AQUI.md` (qué hacer ahora y los prompts de cada fase, en orden). **Ojo:** el repositorio se sella entero (`tfg/`, `pruebas/`, `maquina_virtual/`, `trade_republic/`, `n8n_telegram/`, `api_key/`, `pyproject.toml`, `requirements.txt`). `docs/`, `django_app/` y `CLAUDE.md` no están en la lista sellada, así que se pueden cambiar sin romper el sello.
3. `CLAUDE.md`, en la raíz, es lo primero que lee Claude Code: dice qué documentos leer y las reglas que no se rompen nunca (las de la sección 0.2). Si cambias una regla, cámbiala allí también.

4. Instala el entorno (sección 12) y ejecuta todas las pruebas (sección 15) antes de cambiar nada. Si algo no pasa, primero se arregla eso.

### 0.2 Reglas que no se pueden romper (dichas por Javier durante la conversación)

Estas dos frases son literales y siguen vigentes:

> «Aviso de seguridad: un estudio de Snyk encontró inyección de instrucciones en el 36 % de las skills analizadas. Como tu sistema está conectado a una cuenta real, revisa cada SKILL.md y cada script antes de instalarlo y nunca expongas credenciales al contexto del LLM.»

> «Profesionalmente, úsala solo en lectura (cartera y movimientos) para la conciliación del Back Office, guarda el teléfono y el PIN en Azure Key Vault y no des a ningún agente una herramienta capaz de enviar órdenes. Así el humano en el bucle queda garantizado por diseño, no solo por una instrucción en el prompt.»

Y estas, dichas en distintos momentos:

- **Humano en el bucle por diseño.** Los agentes recomiendan; Javier aprueba, modifica o rechaza y ejecuta a mano en Trade Republic. Ningún agente puede enviar órdenes, y no por una instrucción en el prompt: no existe la herramienta, pytr no está instalado en su entorno y la VM se lo impide (sección 7).
- **«El trabajo tiene que funcionar correctamente siempre, toda la vida».** Nada depende de enero: ventanas móviles, la sombra acaba en una fecha configurable (`--sombra-hasta`), el backtesting corre el día 1 de cada mes y el libro, el motor y la cartera real siguen cada noche después del estudio.
- **«Una sola forma».** Agentes, humano y modelos se miden igual: misma etiqueta, misma regla de cartera, mismos costes, mismo motor de riesgo, mismas métricas, mismos contrastes, misma ficha de modelo y mismo dictamen.
- **«NO QUITES LOS PERMISOS DE LECTURA DE LOS AGENTES Y DE N8N SOBRE LA CARPETA DEL DIARIO».** El diario del humano (`/srv/tfg/intercambio/diario/`) lo pueden leer los agentes (tfg-fo) y n8n. Cualquier cambio de ACL debe respetarlo.
- **«OLVÍDATE DEL SISTEMA 1, YA NO TIENE QUE VER NADA»** (22/12/2026) y **«NO MEZCLES UN SISTEMA CON OTRO, EL SISTEMA 1 QUEDA OBSOLETO»** (24/12/2026). El Sistema 1 se apaga (VM desasignada o grupo de recursos borrado) y su guía solo sirvió de ejemplo. Ya no queda ninguna mención en el código (la opción de reutilizar su sesión de pytr se quitó el 24/12).
- **Coste (24/12/2026):** «LO QUE ME IMPORTA ES EL COSTE»; como mucho **50 € al mes** entre la API y Azure. Por eso los modelos son Haiku 5.5 y Sonnet 5.5, sin temperatura, que estos modelos no admiten (la regla anterior, «temperatura lo más baja posible», fijada en 0 con Opus y Sonnet 4.6 el 22/12, queda sustituida; sección 10.4).
- **Encendido automático (24/12/2026):** dos encendidos al día, de 22:30 a 23:30 y de 07:30 a 08:30 (desde el 30/12/2026, la mañana de 07:45 a 08:30 de lunes a viernes, solo para el PDF del día); recomendaciones y avisos al móvil por Telegram; Obsidian copiado al portátil en solo lectura y sin coste.
- **Las métricas de rendimiento y de riesgo no se enseñan al humano en enero** (H4 compara al humano con el PM; si viera cómo van, contaminaría la comparación).
- **El sistema está congelado del 1 al 31 de enero de 2027**: código, configuración y memoria inicial. Cualquier cambio después del sellado es una desviación que se anota en el §11 del plan **antes** de ver el resultado que afecta.

### 0.3 Dónde está cada cosa fuera del repositorio

| Qué | Dónde | Nota |
|---|---|---|
| Plan pre-registrado del estudio en vivo | Claude Doc «Plan pre-registrado del estudio en vivo (enero de 2027)», https://claude.ai/artifact/Y3H9ovkmQERyJPqs4vJRWf (revisión 116) | Se exporta a PDF y se sella el 31/12/2026 |
| Guía de infraestructura del Sistema 2 | Claude Doc «Sistema 2 (TFG): infraestructura, conexiones y operación», https://claude.ai/artifact/GsrVdsyTQoXTJmwZUqcKK6 | Puntos 0 a 8: conexiones, montaje en Azure, API, gasto, horario, Telegram, trampas y lista de comprobación del 24/12 al 24/02 |
| Revisión por pares del plan | Claude Doc «Revisión por pares del plan pre-registrado», https://claude.ai/artifact/9Qx3AAgWRmizwdZ4Ax3CTK (revisión 8) | Hecha el 21/12/2026 con la skill peer-review de K-Dense; no es independiente |
| Documento de estado del arte | «TFG — Agentes de trading, skills de Claude y métricas de riesgo de mercado» (16/12/2026), en .docx y .pdf | Base de las secciones 3 a 10 |
| TradingAgents | https://github.com/TauricResearch/TradingAgents, etiqueta `v0.7.1`, commit `c4544913a14ed3df5f1ed7b9e8483270ce20682a` | El parche del TFG se aplica sobre ese commit y aplica limpio (comprobado el 23/12/2026) |
| Prompt de la aplicación Django | Claude Doc «Prompt de la aplicación Django del TFG (django_app)», https://claude.ai/artifact/PRhh7LmPZvSNXBAkc23tEJ; copia en `docs/PROMPT_DJANGO_APP.md` | Escrito el 25/12/2026: inicio de sesión con Trade Republic y 14 pestañas; aún sin programar |
| Copias para Claude Code | `docs/` del repositorio: `PLAN_PREREGISTRADO.md`, `GUIA_INFRAESTRUCTURA.md`, `PROMPT_DJANGO_APP.md`, `REVISION_POR_PARES.md` (Markdown exportado de los Claude Docs el 25/12) | Si cambias un Claude Doc, vuelve a exportarlo a `docs/` |
| Este documento y las referencias | `docs/CONTEXTO_TFG.md` (y `TFG_contexto_completo.pdf`) y `docs/Referencias_TFG.pdf` | Entregados el 23/12/2026; este documento, actualizado el 25/12/2026 |

---

## 1. El TFG en una página

**Título:** «Sistema Multiagente en apoyo a la inversión bursátil». **Autor:** Javier Caletrio Misas (Ingeniería Matemática, especialidad de IA, CEU San Pablo). Dominio profesional: riesgo cuantitativo; por eso todo se organiza como en una entidad financiera.

**Pregunta.** ¿Aporta un sistema multiagente de recomendaciones, con una persona que decide al final, frente a reglas simples, modelos estadísticos, el resumen técnico de Investing.com y el propio criterio humano, evaluado en vivo y sin sesgo de anticipación?

**Diseño.** Estudio prospectivo en vivo del 1 al 31 de enero de 2027, sin asignación aleatoria, con comparadores emparejados por valor y día. Unas 210 decisiones (21 días laborables × 10 valores; 19 sesiones con etiqueta en Nueva York y 19 en Tokio). La inferencia se hace sobre la media diaria entre valores. Las etiquetas se conocen 15 sesiones después: los resultados no se miran antes del 24/02/2027.

**Sistema evaluado (Front Office).** TradingAgents v0.7.1 con el parche `refuerzo_fundamental.patch`: cuatro analistas (mercado, sentimiento, noticias, fundamental), debate alcista/bajista, Research Manager, Trader, debate de riesgo (agresivo, conservador, neutral) y Portfolio Manager, que da un rating de cinco niveles (Buy, Overweight, Hold, Underweight, Sell) con objetivo, horizonte en sesiones, pilares, condiciones de invalidación, catalizadores y convicción. Modelos: `claude-sonnet-5-5` (Research Manager y PM) y `claude-haiku-5-5` (el resto), sin temperatura (no la admiten), esfuerzo de razonamiento low, versión de la API 2026-10-21. Corre en una VM de Azure (Ubuntu 24.04) que solo se enciende de 22:30 a 23:30 y de 07:45 a 08:30; un temporizador de systemd lanza la rutina, la VM manda cada mañana laborable a las 08:00 un PDF por Telegram con las recomendaciones del día y los avisos que piden actuar, y Obsidian recibe una nota de tesis y de memoria por valor, copiada al portátil en solo lectura. Gasto máximo: 50 € al mes entre la API y Azure.

**Universo** (tickers comprobados el 21/12/2026):

| Ticker | Empresa | Bolsa | Moneda | Índice | Cuentas en la SEC |
|---|---|---|---|---|---|
| ANT | Anthropic | Nasdaq (desde el 19/11/2026; salida a 83 $) | USD | S&P 500 | US GAAP |
| AMD | Advanced Micro Devices | Nasdaq | USD | S&P 500 | US GAAP |
| QBTS | D-Wave Quantum | NYSE | USD | S&P 500 | US GAAP |
| INTC | Intel | Nasdaq | USD | S&P 500 | US GAAP |
| IONQ | IonQ | NYSE | USD | S&P 500 | US GAAP |
| 3350.T | Metaplanet | Bolsa de Tokio | JPY | Nikkei 225 | No presenta (ADR MPJPY OTC nivel I) |
| NFLX | Netflix | Nasdaq | USD | S&P 500 | US GAAP |
| NVDA | NVIDIA | Nasdaq | USD | S&P 500 | US GAAP |
| ORCL | Oracle | NYSE | USD | S&P 500 | US GAAP |
| QNC | Quantum eMotion | NYSE American (desde el 24/02/2026; sigue en TSX-V como QNC.V) | USD | S&P 500 | NIIF (40-F y 6-K) |

**Hipótesis principales** (Holm al 5 %): H1a PM frente a SMA 10/20 en cinco niveles; H1b PM frente a ARIMA(5,1,0) en cinco niveles; H2 cartera Agentes 1/N frente a 1/N comprar y mantener, neta de costes, en euros; H3 acuerdo del PM con el resumen técnico de Investing.com (kappa ponderada, permutación de valores); H4 decisiones humanas frente al PM. **Secundarias** (Holm aparte): H1c PM frente a regresión logística; H5 lectura de gráficos anonimizados; H6 cartera híbrida (mínima varianza) frente a Agentes 1/N en riesgo; H9 coste del retraso; H10 selección de valor (etiqueta residual). Todo lo demás es exploratorio (sección 9).

**Lo que ve el humano en enero:** el PDF diario de Telegram (con una línea al pie: la cabeza de la cadena de huellas de la auditoría, sin cifras), las notas de tesis y de memoria de Obsidian y el resumen técnico de Investing.com que anota a mano. **No ve** el motor de riesgo, los límites, las alertas, los modelos de referencia ni ningún rendimiento: se calculan en sombra y se abren en febrero.

**Qué separa el TFG de un bot de trading** (idea central del documento del 16/12): no más agentes, sino cuatro piezas que faltan en casi toda la literatura: modelos matemáticos de referencia reproducibles, una capa de riesgo de mercado independiente de los agentes, un protocolo de evaluación sin sesgos y un marco de validación y gobierno del modelo.

---

## 2. Historia de la conversación y de las decisiones

La conversación duró del 16 al 23 de diciembre de 2026. Las fechas exactas de las primeras fases no se pueden reconstruir día a día; las del 21 y 22 de diciembre salen del registro de desviaciones del plan (§11). La lista de tareas tuvo 80 entradas; aquí van agrupadas en fases, con lo que se decidió en cada una y por qué.

### 2.0 Antecedentes (antes del 16/12/2026)

- Javier venía de una versión anterior del sistema («Sistema 1») con un periodo en vivo del 1/10 al 31/12/2026. En diciembre decidió **rehacer el estudio desde cero del 1 al 31 de enero de 2027** y descartar ese periodo (datos incompletos y erróneos, otra versión del TFG). El sistema nuevo, el que se evalúa, es el «Sistema 2»: TradingAgents como columna vertebral del Front Office.
- Universo elegido en diciembre: Anthropic, AMD, D-Wave, Intel, IonQ, Metaplanet, Netflix, NVIDIA, Oracle y Quantum eMotion (EE. UU., Japón y Canadá; ninguna española).
- Decisiones de Javier recogidas en el estado del arte: Trading-R1 solo para etiquetar (no se reentrena nada); Markowitz de mínima varianza frente a 1/N como modelo de cartera; mantener la recepción diaria por Telegram; human in the loop; organización Front/Middle/Back Office y LoD1–LoD3.

### 2.1 16/12/2026 — Estado del arte

Documento «TFG — Agentes de trading, skills de Claude y métricas de riesgo de mercado». Repasa los agentes académicos, los benchmarks, el sesgo de anticipación, las skills de Claude y conectores, los modelos de referencia, la organización por oficinas y líneas, las métricas de riesgo de mercado (cuatro planos), las métricas de rendimiento y contrastes, la validación y el gobierno (con una lista de nueve puntos para validar un agente LLM), las hipótesis H1–H4, un protocolo y un plan de acción. Todo su contenido está en las secciones 3 a 10 de este documento, actualizado con lo que se construyó después.

### 2.2 Adaptación al universo nuevo, registro de tesis y refuerzo fundamental (tareas 1–5)

- Se verificaron tickers, bolsas, monedas y presentaciones a la SEC de las diez empresas (`tfg/comun/universo.py`). Hallazgos: Anthropic cotiza como ANT desde el 19/11/2026; Quantum eMotion pasó al NYSE American el 24/02/2026 y presenta a la SEC como emisor extranjero (40-F y 6-K) en NIIF; Metaplanet no presenta a la SEC.
- Se adaptaron los scripts anteriores al universo y al periodo de enero.
- **`registro_tesis.py`** (idea de *thesis-tracker* y *catalyst-calendar* de Claude for Financial Services): cada recomendación es una tesis falsable con pilares, invalidación, catalizadores, objetivo, stop y horizonte; ledger diario para que el PM vea su tesis abierta (en inglés, su formato); notas en Obsidian (en español desde el 31/12/2026: rating, convicción, estado y números con coma; §11 del plan); cuatro auditorías (horizonte, objetivo/stop, estabilidad y ventanas de resultados).
- **Parche de TradingAgents v0.7.1** (`refuerzo_fundamental.patch`): tres herramientas del analista fundamental calculadas por código con lo presentado a la SEC hasta la fecha de análisis (`get_fundamental_metrics`, `get_earnings_events`, `get_bitcoin_treasury` para Metaplanet), instrucciones nuevas y campos de tesis del PM. Principio de FinRobot: el código calcula y el LLM explica.

### 2.3 Revisión de claude-trading-skills (tradermonty) (tareas 6–9)

Se clonó (commit `de0ccc385bba`), se inventariaron unas 90 skills y se revisaron el código y la seguridad. Se tomaron ideas, no código: *Drawdown Circuit Breaker* y *Position Sizer* → `limites.py` (rehechos con datos que solo miran al pasado y en sombra); *Macro Regime Detector* y *Market Breadth Analyzer* → `regimen.py`. Hallazgo importante: los picos, valles y percentiles de la amplitud de tradermonty se calculan con toda la serie y **miran al futuro**; solo se usan sus medias móviles (plan §8). El cortacircuitos de tradermonty solo cuenta pérdidas realizadas; el del TFG valora a mercado y se compara con esa versión.

### 2.4 wshobson/agents · quantitative-trading y el motor de riesgo (tareas 10–18)

Se clonó (commit `ec7a90c`), se revisaron sus dos agentes (quant-analyst, risk-manager) y sus dos skills (*risk-metrics-calculation*, *backtesting-frameworks*), y **se validó cada fórmula contra implementaciones independientes** (`validar_skill_riesgo.py`). Se encontraron diez fallos en la skill (H-01 a H-10, tabla 2.12): VaR paramétrico y Cornish-Fisher con el signo cambiado, caída máxima sin el capital inicial, Sortino inflado, dos Sharpe distintos, Calmar con un mes, beta móvil que no se ejecuta, Monte Carlo de días sueltos, backtester que no valora posiciones y walk-forward que reinicia el capital. Decisión: usar su catálogo de medidas con las fórmulas corregidas en un motor propio, **`motor_riesgo.py`**, validado en segunda línea por **`validacion_lod2.py`** (dictamen, hallazgos y sello SHA-256) y congelado antes del 27/12/2026. Se añadió al plan.

### 2.5 Las cuatro colecciones y staskh (tareas 19–25)

Se clonaron y fijaron los commits de staskh/trading_skills (`90f0e2ac6eae`), himself65/finance-skills (`a0850786e72a`), K-Dense-AI/claude-scientific-skills (`e4e38c16181e`) y agiprolabs/claude-trading-skills (`981e1d736cdc`), con revisión de seguridad. Se validaron las fórmulas de *risk-assessment* y Piotroski de staskh (`validar_staskh.py`, fuera del repositorio). Al revisar staskh se vio un fallo propio: la beta de Metaplanet frente al bitcoin del mismo día recogía solo parte de la reacción, porque el bitcoin cierra a medianoche UTC, después de Tokio. Se corrigió con la **beta de Dimson** (1979) con un día de retardo (H-14). De K-Dense se usó la skill de *peer review* para revisar el plan. De agiprolabs, su script de Sharpe deflactado no escala el máximo esperado por √V[SR] (parte de H-27); no se usa.

### 2.6 Potencia, consenso, calendario macro, GARCH, costes y revisión por pares (tareas 26–33)

- **`potencia.py`**: efecto mínimo detectable (MDE) y tamaño real de cada contraste sobre ventanas reales de 19 sesiones. Hallazgo: con 19 sesiones y etiquetas solapadas, Diebold-Mariano con la t de Student y el bootstrap por bloques de fechas **rechazan de más** sin efecto (el bootstrap de H3, entre el 14 y el 33 % al 5 % con precios de prueba). Decisión del 21/12: H3 pasa a una **permutación de valores** y H1, H2 y H4 usan un **p calibrado** con la distribución sin efecto (`nula_calibrada.json`).
- **`consenso_yahoo.py`**: captura diaria del consenso de analistas de Yahoo (Yahoo no guarda su histórico; si no se captura cada día, no se puede reconstruir).
- **`calendario_macro.py`**: calendario de enero de 2027 de la Fed, BLS, BEA, Banco de Japón y Banco de Canadá, congelado con huella; el BCE no tiene reunión en enero (la primera es el 3–4 de febrero).
- **GARCH(1,1)-t** como retador en la validación, dependencia en las colas y volatilidad con rentabilidades semanales (por el desfase horario Tokio–Nueva York).
- **`costes_liquidez.py`**: coste por valor según su liquidez (horquilla cotizada, Roll, Corwin-Schultz, Abdi-Ranaldo, impacto por raíz cuadrada) como sensibilidad de H2.
- Actualización del plan (apartados 6, 7, 10, 12 y 13) y **revisión por pares del plan** (21/12) con la skill de K-Dense: ocho problemas importantes (I-1 a I-8) y diez menores (m-1 a m-10). Su estado está en la sección 14.

### 2.7 Trade Republic en solo lectura (tareas 34–38)

Se leyó pytr (https://github.com/pytr-org/pytr, versión 0.4.10, rueda comprobada por su hash) y se revisó su seguridad. El código del Sistema 1 no era accesible desde el entorno de Claude. Se escribieron **`tr_lectura.py`** (instantánea de cartera, efectivo, órdenes abiertas y movimientos, con tres capas de bloqueo por defecto denegar: métodos, WebSocket y HTTP) y **`conciliacion_back_office.py`** (controles C0–C6), con pruebas sin red (`pruebas_tr_lectura.py`, `pruebas_conciliacion.py`).

### 2.8 Modelos de referencia y corrección de H1a/H1b (tareas 39–42, 21/12)

- **`modelos_referencia.py`**: siete referencias (Siempre Hold, Siempre Overweight, SMA 10/20, ARIMA(5,1,0), regresión logística, boosting, momentum 12-1) con las mismas cuatro condiciones que los agentes (información, frecuencia, horizonte, salida en cinco niveles), calibradas solo con datos anteriores al 01/01/2027 y congeladas.
- **Hallazgo H-17:** H1a y H1b comparaban un PM de cinco niveles con referencias de dos (dentro = B, fuera = S) y un ARIMA que preveía un día. Sin habilidad, la referencia perdía 0,18 puntos por decisión solo por su salida. Corregido: cinco niveles con los mismos percentiles de la etiqueta y ARIMA con previsión a 16 sesiones. H1c entra en la familia secundaria. Javier pidió expresamente aplicar los cambios en el plan, no dejarlos como sugerencia.

### 2.9 Organización por oficinas y líneas de defensa (tareas 43–50, 22/12)

- Paquete `tfg` con `comun`, `lod1_front_office`, `lod1_back_office`, `lod2_middle_office`, `lod2_validacion`, `lod3_auditoria`; cabecera estándar en cada script (Oficina · Línea · Propietario · Cuándo corre · Lee · Escribe); `prueba_estructura.py` comprueba las reglas de dependencia.
- `cartera_hibrida.py` se separa en `carteras.py` (FO), `libro_carteras.py` (BO), `backtesting_var.py` y `alerta_cartera_real.py` (MO). `regimen_y_cortacircuitos.py` se separa en `limites.py` (FO) y `regimen.py` (validación). La escalera de referencias pasa a `escalera_referencias.py` (validación). Módulo común en lugar de usar `concurso_fuentes.py` como biblioteca de todos.
- Diario humano ampliado (`rating_pm`, `accion`, `motivo`) y control C3b. Sello de la LoD2 sobre **todo** el repositorio, el congelado y TradingAgents (H-20).
- **`auditoria_lod3.py`**: cadena de huellas nocturna anclada en el PDF de Telegram, verificación, accesos, cambios e informe.
- **Separación técnica en la VM** (`vm/`): un usuario por oficina, ACL, systemd endurecido, sudoers de n8n e IMDS solo para el Back Office.
- Resultado de la batería de regresión: las 32 salidas coinciden con las anteriores (diferencias de 10⁻¹¹ como mucho).

### 2.10 Auditoría del riesgo de mercado y libro único (tareas 51–59, 22/12)

Diagnóstico: solo cinco carteras tenían los cuatro planos, había tres construcciones de carteras distintas, el motor construía su propia 1/N comprar y mantener, el backtesting usaba la rentabilidad después de costes en vez de los P&L de MAR32, faltaban métricas, la historia larga era corta y la contabilidad de costes no era la misma. Javier pidió aplicar las siete correcciones y que hubiera **una sola forma**. Se hizo:

1. **Libro único** del Back Office: una cartera por fuente y regla (1/N y mínima varianza) con catálogo, que leen todos (H-21).
2. Contabilidad exacta de costes: rentabilidad real = (1 − coste)·(1 + r) − 1 (H-25).
3. Tres P&L por fila (hipotético, real y teórico del modelo) y backtesting por separado, con mesa del FRTB y PLA (H-22).
4. Motor 2.0 con los cuatro planos completos (H-23).
5. Precios desde 2007 y libro largo desde diez años antes del inicio (H-24); backtesting mensual.
6. Reglas de FINSABER con su máquina de estados desde un ancla fija.
7. La sombra acaba en una fecha configurable y nada depende de enero.

### 2.11 Auditoría de las métricas de rendimiento (tareas 60–67, 22/12)

Diagnóstico: métricas en cinco sitios con reglas distintas (el libro usaba un 0 % de tipo libre y anualizaba con 19 sesiones, FINSABER vivo un 3 %), copias duplicadas de la kappa cuadrática y de Newey-West, Investing y el consenso puntuados aparte, contrastes pre-registrados que ningún script calculaba. Javier pidió aplicar las ocho correcciones, anotarlas en el plan y reenviar el zip:

1. `tfg.comun.rendimiento` y `tfg.comun.estadistica`: una sola implementación (H-26).
2. Tipo libre de riesgo: el €STR del BCE para todos.
3. Rentabilidad anualizada solo con 63 sesiones o más y Calmar solo con 756.
4. Un solo remuestreo: bootstrap estacionario con longitud de bloque de Politis-White.
5. Complementos de H1 (Pesaran-Timmermann, McNemar) y H2 (Ledoit-Wolf, caída máxima, ES) y H6 calculados en `contrastes_principales.py` (H-27).
6. `rendimiento_fuentes.py` (todas las fuentes y carteras con las mismas métricas) y `humano_en_el_bucle.py`.
7. Investing.com y el consenso en la tabla única de señales puntuadas; probabilidades de los modelos guardadas.
8. Benjamini-Hochberg en las familias exploratorias; MCS, SPA, Sharpe deflactado y PBO.

### 2.12 €STR automatizado (22/12)

Javier preguntó qué era el €STR y pidió automatizarlo, sin quitar los permisos de lectura de los agentes y de n8n sobre la carpeta del diario. Se escribió `estr_bce.py` (descarga nocturna de la API pública del BCE, serie `EST.B.EU000A2X2A25.WT`) y `pruebas_estr.py`. El €STR ya no se anota a mano.

### 2.13 Validación, gobierno y riesgo de modelo: las diez correcciones (tareas 68–76, 22/12)

Javier pegó el apartado «Validación, gobierno y riesgo de modelo» y pidió comprobar que los scripts validan si cada modelo es adecuado para su uso y con qué limitaciones. Diagnóstico (H-28): se comprobaban fórmulas y el sello, pero no había inventario, ni registro de lo enviado al modelo, ni pruebas de sensibilidad e inyección, ni umbral de fidelidad, ni seguimiento, ni parada; dos copias de la misma permutación; cinco herramientas de la LoD2 enviaban una temperatura que el SDK actual rechaza. Se aplicaron las correcciones, se anotaron en el plan (§14 nuevo) y se reenvió el zip:

- inventario de 30 modelos con ficha y lista de nueve puntos con umbrales (`inventario_modelos.py`);
- dictamen de adecuación al uso con la misma plantilla para agentes y modelos, inicial (31/12/2026) y final (24/02/2027) (`adecuacion_modelos.py`);
- configuración fijada y sellada de los agentes y comprobación previa (`configuracion_agentes.env`, `antes_de_ejecutar.py`);
- registro completo de cada llamada al modelo (parche de TradingAgents);
- repetibilidad con K = 5, sensibilidad a cuatro perturbaciones e inyección de instrucciones (`sensibilidad_agentes.py`, `perturbaciones.py`);
- fidelidad de las cifras del analista técnico y de los precios del Trader y del PM (`auditoria_cifras.py mercado`), con umbral;
- calidad nocturna de los datos (`calidad_datos.py`);
- seguimiento con semáforo y PSI con contraste de permutación (`seguimiento_modelos.py`);
- parada de las recomendaciones, el equivalente de la *kill functionality* del RTS 6 (`parada.py`);
- supervisión humana: motivo obligatorio también al aprobar (C3c), diario que solo crece, avisos de la LoD3 por aprobaciones en bloque y relleno a posteriori; pruebas con fallos sembrados (`pruebas_limites.py`, `pruebas_gobierno.py`).

En ese mismo mensaje Javier pidió una temperatura más baja que la del Sistema 1. Primero se fijó 0,2.

### 2.14 Temperatura (22/12; sustituido el 24/12, sección 2.17)

Javier rechazó la comparación con el Sistema 1: «OLVÍDATE DEL SISTEMA 1 … BÁJALA … QUE FUNCIONE BIEN». Se investigó la API de Anthropic y se fijó **temperatura 0** con `claude-opus-4-6` y `claude-sonnet-4-6` y la versión de la API 2023-06-01 (todo el razonamiento en la sección 10.4). Después Javier pidió explicar en cinco líneas qué es la temperatura y preguntó si 0 era mejor que 1; la respuesta, con fuentes: la temperatura controla la aleatoriedad del muestreo, no la veracidad; una temperatura más alta tiende a aumentar las alucinaciones, aunque no es una regla universal; 0 da la respuesta más consistente, y consistencia no es acierto. Se mantuvo 0, que es lo que se quiere para dar recomendaciones reales sin ruido. Los modelos de Claude 4.7 y posteriores no admiten fijar la temperatura.

### 2.15 23/12 — Traspaso a Claude Code

Este documento y el PDF de referencias. Al redactarlo se corrigieron dos fallos del instalador de la VM (lectura del diario por los agentes y n8n; entorno `venv-ta`) y dos textos del código, y se arreglaron incoherencias del plan; está todo en la sección 14.1 y en el §11 del plan.

### 2.17 24/12 — Infraestructura del Sistema 2, modelos 5.5 y presupuesto

Con la guía del Sistema 1 como ejemplo, Javier pidió comprobar que los scripts siguen una infraestructura con cuatro condiciones: gasto mínimo (máximo 50 € al mes), encender y apagar en su horario, recomendaciones y avisos al móvil por Telegram y trabajo muy detallado. La revisión del punto 0 encontró 15 huecos (la temperatura que la API ya no admite, n8n en el camino crítico, la VM sin horario, el diario y Obsidian sin forma de llegar al portátil, la sesión de Trade Republic que caduca en 24 horas, unidades en las que un fallo saltaba los pasos siguientes…), todos corregidos. Sus ocho decisiones (punto 0.7 de la guía):

1. **Sistema 1 apagado** (VM desasignada o grupo de recursos borrado); nada del Sistema 2 depende de él.
2. **Su cuenta personal** de Azure y de Anthropic, sin dinero todavía: Anthropic, 40 $ de crédito y recarga automática de 20 $ cuando baje de 10 $, con un espacio de trabajo `sistema2-tfg` limitado a 35 $ al mes; Azure, pago por uso con la tarjeta (el crédito de 200 $ de una cuenta nueva cubre diciembre y parte de enero).
3. **Opción B:** temporizador de systemd y scripts de Python, sin n8n (el usuario `n8n` y su lectura del diario se conservan).
4. **Haiku 5.5 y Sonnet 5.5, sin temperatura**; lo que importa es el coste. Esfuerzo low, versión de la API 2026-10-21, parche de TradingAgents ampliado (esfuerzo también en Haiku, salida estructurada nativa porque Sonnet 5.5 no acepta forzar una herramienta, catálogo de modelos).
5. **La VM propuesta:** Standard_B2ls_v2, Ubuntu 24.04, disco StandardSSD de 32 GiB, IP pública Standard, Spain Central, identidad del sistema, Key Vault con RBAC y almacenamiento con versiones.
6. **Dos encendidos al día**, de 22:30 a 23:30 (lunes a viernes: agentes y, a las 23:05, el cierre del día: Back Office, Trade Republic, riesgo, LoD2 y LoD3) y de 07:45 a 08:30 (lunes a viernes: el PDF con las recomendaciones del día a las 08:00; hasta el 30/12/2026, de martes a sábado de 07:30 a 08:30 con el cierre y el PDF por la noche), automáticos (cinco Logic Apps), y uno mensual el día 1 de 09:00 a 13:30.
7. **Obsidian copiado al portátil en solo lectura**, sin coste (espejo en Blob y `copiar_obsidian.ps1`).
8. **El orden propuesto**, sin mezclar sistemas, y el repositorio con las carpetas `maquina_virtual/`, `trade_republic/`, `n8n_telegram/` y `api_key/`.

Además: el diario del humano vive en el portátil y la VM lo trae al empezar cada ventana solo si amplía el anterior; los secretos (clave de la API, token de Telegram, sesión de Trade Republic) se copian en memoria en cada arranque; la sesión de Trade Republic se vigila por la caducidad de su JWT y se renueva desde el portátil; cada paso de la rutina es una unidad propia; y el gasto tiene topes duros en el lanzador (4 $ al día la rutina, 10 $ al día las pruebas, que nunca se comen el dinero de la rutina, y 35 $ al mes) y una regla que dice qué pruebas caben (sección 10.7). Cuentas del máximo: 35 $ × 1,21 de IVA / 1,07 ≈ 39,6 € de API más ≈ 9,6 € de Azure con IVA ≈ 49,2 € (aguanta hasta un euro a 1,05 $).

### 2.18 26/12 — Repositorio en GitHub, Python 3.12 y puesta al día en Claude Code

Javier subió el contenido del zip a GitHub carpeta a carpeta (un commit por carpeta, con cada archivo descrito) y trabaja en la rama `dev`; `main` recibe la versión buena al fusionar. Decidió usar **Python 3.12 en todo el proyecto** (el de Ubuntu 24.04 en la VM). Al pasar las pruebas en su portátil (Windows 11) y en un entorno limpio salieron tres fallos, corregidos (sección 14.0 bis): `import pwd` en `diario_desde_blob.py` (solo existe en Linux), una ruta comparada con barras normales en `pruebas_gobierno.py` y la dependencia `tabulate`, que faltaba en `requirements.txt` y sin la que el control nocturno de calidad de los datos fallaba. Con el prompt 1 de `docs/EMPIEZA_AQUI.md` se repitieron todas las pruebas de la sección 15 en el portátil y en un contenedor Ubuntu 24.04 que reproduce la instalación de la VM con red: pasan todas.

### 2.16 Tabla de hallazgos de la validación (H-01 a H-28)

Están en `validacion_lod2.py` (función de hallazgos) y salen en el informe de validación con su evidencia y su estado.

| ID | Ámbito | Hallazgo | Gravedad | Cómo quedó |
|---|---|---|---|---|
| H-01 | Skill wshobson | VaR paramétrico con el signo cambiado | Alta | Motor con su propia fórmula (prueba A03) |
| H-02 | Skill | Cornish-Fisher con la cola derecha y el signo cambiado | Alta | Corregido (A05, A06); se avisa si la expansión no es monótona |
| H-03 | Skill y propios | Caída máxima sin el capital inicial como primer máximo | Alta | Corregido en motor y scripts propios (A09) |
| H-04 | Skill | Desviación a la baja como desviación típica de los días de pérdida (Sortino inflado) | Alta | Corregido (A10, B07) |
| H-05 | Skill | Dos definiciones de Sharpe | Media | Una sola: media aritmética del exceso diario × √252 |
| H-06 | Skill | Calmar y anualizada con un mes | Media | No se calculan con menos de 756 y 63 sesiones |
| H-07 | Skill | Beta móvil que no se ejecuta (IndexError) | Baja | Beta propia |
| H-08 | Skill | Monte Carlo por remuestreo de días sueltos | Media | Excluido; bootstrap estacionario por bloques |
| H-09 | Skill | Backtester por eventos que no valora posiciones | Alta | Excluido; carteras del libro |
| H-10 | Skill | Walk-forward que reinicia el capital | Media | Excluido; parámetros fijados en el plan |
| H-11 | Propios | Relleno de valores con poca historia escalado con toda la muestra | Media | Escala con sus primeras 20 sesiones |
| H-12 | Propios | rf diario como rf/252 | Baja | (1 + rf)^(1/252) − 1 en todos |
| H-13 | Propios | Pares de criptomonedas tratados como dólares | Baja | BTC-JPY en yenes |
| H-14 | Propios | Beta de Metaplanet al bitcoin del mismo día | Media | Beta de Dimson con un retardo (hallado con staskh) |
| H-15 | Propios | La cartera híbrida no cobraba cambio ni deslizamiento | Alta | Mismos costes para todas |
| H-16 | Propios | Diario humano leído con la escala de Investing (perdía Overweight y Underweight) | Alta | `leer_humano` con la escala del PM |
| H-17 | Propios | Referencias de H1 en dos niveles y ARIMA a un día | Alta | Cinco niveles y ARIMA a 16 sesiones |
| H-18 | Propios | Decisiones sin rating legible descartadas | Media | Valen −1,5 |
| H-19 | Organización | VaR calculado dos veces, un script mezclaba tres oficinas | Alta | Separación y riesgo por fila solo en el motor |
| H-20 | Organización | El sello solo cubría 14 scripts | Alta | Sello de todo el repositorio, congelado y TradingAgents |
| H-21 | Organización | Cinco carteras con los cuatro planos y tres construcciones | Alta | Libro único |
| H-22 | Propios | Backtesting sin P&L hipotético y real por separado | Media | Tres P&L, mesa del FRTB y PLA |
| H-23 | Propios | Faltaban métricas de los cuatro planos | Alta | Motor 2.0 |
| H-24 | Propios | Historia larga de cuatro años, sin Lehman | Media | Desde 2007 y libro largo de diez años |
| H-25 | Propios | Dos contabilidades de costes | Baja | (1 − c)(1 + r) − 1 en todo |
| H-26 | Propios | Métricas de rendimiento en cinco sitios | Media | `tfg.comun.rendimiento` y `estadistica` |
| H-27 | Propios | Contrastes pre-registrados sin calcular; DSR de agiprolabs mal escalado | Media | `contrastes_principales.py` y `estadistica` |
| H-28 | Propios | Sin gobierno del riesgo de modelo; dos permutaciones; temperatura rechazada por el SDK | Alta | `gobierno/`, una permutación, `gobierno.crear_mensaje` |

---

## 3. Agentes de trading académicos: qué se tomó de cada uno

Regla que se siguió con todos: de la literatura se toman **ideas**, no código que corra en vivo. Cada idea se reescribe en un script propio que solo mira al pasado, se prueba y se sella. Los repositorios se clonaron en el entorno de Claude para leerlos; se indica el commit revisado.

### 3.1 TradingAgents (UCLA, MIT, Tauric Research) — la columna vertebral del Front Office

- **Artículo:** Xiao, Sun, Luo y Wang, «TradingAgents: Multi-Agents LLM Financial Trading Framework», arXiv 2412.20138 (28/12/2024, v7 del 03/06/2025). Presentado en el taller de IA multiagente de AAAI 2025.
- **Código:** https://github.com/TauricResearch/TradingAgents, versión 0.7.1, commit `c4544913a14e`. Desde la v0.2.0 (febrero de 2026) admite varios proveedores, Claude incluido. Construido con LangGraph.
- **Qué hace:** sociedad de trading con analistas (mercado, sentimiento, noticias, fundamental), investigadores alcista y bajista que debaten, un Research Manager que decide el plan, un Trader que propone la operación (entrada y stop), un debate de riesgo (agresivo, conservador, neutral) y un Portfolio Manager que da el rating final de cinco niveles. Tiene memoria propia (`trading_memory.md`, desde la v0.2.4) que liquida cada decisión a 5 sesiones y guarda una reflexión.
- **Crítica que hay que citar:** su evaluación original cubre solo tres meses y tres valores; FINSABER lo critica expresamente.
- **Qué se hizo con él en el TFG:** es el sistema evaluado (M01 en el inventario, con sus doce roles como componentes M02–M13). Parche `refuerzo_fundamental.patch` (sección 11.4): tres herramientas fundamentales calculadas por código a fecha de análisis, instrucciones del fundamental, campos de tesis del PM, ledger de tesis, **registro completo de cada llamada al modelo** (`registro_llamadas.py`), versión de la API fijable y, desde el 24/12, esfuerzo también en Haiku, salida estructurada nativa y los modelos 5.5 en el catálogo. 1.447 pruebas pasan (1 se salta si falta `langchain_aws`).
- **Configuración fijada:** una ronda de debate y una de riesgo, español de España (desde el 31/12/2026; antes, inglés), 3 reintentos, Sonnet 5.5 (profundo) / Haiku 5.5 (rápido), sin temperatura y con esfuerzo low (sección 10.4).
- **Scripts que leen sus salidas:** `comun/registro.py` (logs `full_states_log_*.json`), `registro_tesis.py`, `memoria_a_obsidian.py`, `libro_carteras.py` (rating del PM desde `trading_memory.md`), toda la validación de agentes.

### 3.2 Trading-R1 (Tauric Research) — la etiqueta con que se puntúa todo

- **Artículo:** Xiao, Sun, Chen, Wu, Luo y Wang, «Trading-R1: Financial Trading with LLM Reasoning via Reinforcement Learning», arXiv 2509.11420 (14/09/2025). Código revisado: https://github.com/TauricResearch/Trading-R1 (commit `49610d553dec`).
- **Qué hace:** ajusta un modelo con aprendizaje supervisado y luego por refuerzo, con un currículo de tres etapas, sobre unas 100.000 muestras de 14 valores. Las recompensas son clases de compra/venta ajustadas por volatilidad.
- **Qué se tomó (decisión de Javier: solo el etiquetado):** el Algoritmo 1 y la matriz de recompensa, en `tfg/comun/etiquetado.py`. EMA de 3 sesiones; rendimientos a 3, 7 y 15 sesiones divididos por su volatilidad de 20; señal = 0,3·S3 + 0,5·S7 + 0,2·S15; cortes en los percentiles 3, 15, 53 y 85 → SS, S, H, B, SB.
- **Cuatro adaptaciones declaradas** (para puntuar decisiones en vivo):
  - a) rendimientos hacia delante desde el **primer cierre posterior** a la decisión, con la EMA **anclada** en ese cierre. La EMA del artículo arrastra precios anteriores y regala acierto al momentum: en un paseo aleatorio, «precio sobre su media de 20» acierta un 57,7 % a 3 sesiones con la EMA del artículo y un 50 % con la anclada;
  - b) volatilidad ex ante (20 días previos, escalada por √h);
  - c) umbrales calibrados con la historia anterior al periodo sin las últimas 15 sesiones; ANT y QNC (menos de 250 sesiones) usan los umbrales agrupados del resto;
  - d) la tabla impresa dice «filas = predicción», pero su texto dice que los falsos alcistas penalizan más; solo la traspuesta cumple el texto, y es la que se usa (`orientacion="texto"`).
- **No se reentrena nada.** Rating ilegible o sin emitir = −1,5.

### 3.3 FinMem (Stevens Institute of Technology) — memoria

- **Artículo:** Yu, Li, Chen, Jiang, Li, Zhang, Liu, Suchow y Khashanah, «FinMem: A Performance-Enhanced LLM Trading Agent with Layered Memory and Character Design», arXiv 2311.13743 (2023); AAAI Spring Symposium 2024 e IEEE Transactions on Big Data (2025). Código: https://github.com/pipiku915/FinMem-LLM-StockTrading (commit `be814aa47970`).
- **Qué hace:** agente único con perfil, memoria de trabajo y memoria a largo plazo por capas (recencia, relevancia, importancia, decaimiento distinto).
- **Qué se tomó:** la idea de memoria persistente que puede leer el humano. TradingAgents ya trae memoria; no se cambió. `memoria_a_obsidian.py` copia esa memoria en **solo lectura** a Obsidian (una nota por valor). Las notas propias del humano van en otra carpeta: si los agentes las leyeran, su opinión contaminaría H4. `auditoria_memoria.py` comprueba que la memoria aprendió lo que de verdad pasó (idea de InvestorBench, 3.11).

### 3.4 FinAgent (Nanyang Technological University) — gráficos como imagen

- **Artículo:** Zhang et al., «A Multimodal Foundation Agent for Financial Trading: Tool-Augmented, Diversified, and Generalist», arXiv 2402.18485; KDD 2024. Código: https://github.com/DVampire/FinAgent (commit `17248a0b8b72`).
- **Qué se tomó:** Claude admite imágenes → **`experimento_grafico.py`** (H5): 120 ventanas históricas de 60 sesiones (15 por valor de 8 valores), anonimizadas (sin nombre ni fechas, precio en base 100, volumen relativo), con y sin gráfico de velas, mismo modelo, instrucciones y temperatura; se puntúan con Trading-R1. Mide si la imagen añade algo y si el modelo lee mejor que el azar.

### 3.5 FinCon (Stevens y The FinAI) — riesgo dentro del bucle

- **Artículo:** Yu et al. (17 autores), «FinCon: A Synthesized LLM Multi-Agent System with Conceptual Verbal Reinforcement for Enhanced Financial Decision Making», arXiv 2407.06567; NeurIPS 2024. Código: https://github.com/The-FinAI/FinCon (commit `3ee6854ad6e4`).
- **Qué hace:** jerarquía gestor-analistas; control de riesgo en dos niveles: vigila el CVaR de la P&L diaria dentro del episodio (alerta si cae) y entre episodios reescribe sus creencias («refuerzo verbal conceptual»).
- **Qué se tomó:** es el ejemplo académico más cercano al enfoque de riesgo del TFG. La métrica de cola vive **fuera** de los agentes y en sombra: ES 97,5 % con límite del 3 %, salto del 50 % frente a su media de 20 días y pérdida peor que el VaR 99 % previsto (`motor_riesgo.py`, `alerta_cartera_real.py`, `backtesting_var.py`). No se reinyecta a los agentes en enero (contaminaría H4 y el estudio).

### 3.6 QuantAgent (Stony Brook, CMU, UBC, Yale, Fudan) — agente técnico

- **Artículo:** Xiong, Zhang, Feng, Sun y You, arXiv 2509.09995 (12/09/2025). Publicado como «QuantAgent: Price-Driven Multi-Agent LLMs for High-Frequency Trading»; en la versión actual de arXiv se titula «QuantHarness». Código: https://github.com/Y-Research-SBU/QuantAgent (commit `2e64c7befa75`).
- **Qué hace:** cuatro agentes sobre OHLC (Indicador, Patrón con el gráfico dibujado, Tendencia y Riesgo con entradas, salidas y stop). LangChain/LangGraph, LLM con visión.
- **Qué se tomó:** no se añadió como quinto analista (cambiaría el sistema evaluado a días del congelado). Sus ideas están en el experimento del gráfico (H5), en la auditoría de las cifras del analista técnico (`auditoria_cifras.py mercado`) y en el coeficiente de información por fecha de `rendimiento.py`. El documento del 16/12 lo proponía «si queda tiempo».

### 3.7 AlphaAgents (BlackRock) — debate y desacuerdo

- **Artículo:** Zhao, Lyu, Jones, Garber, Pasquali y Mehta, «AlphaAgents: Large Language Model based Multi-Agents for Equity Portfolio Constructions», arXiv 2508.11152 (15/08/2025). Se revisó una implementación de la comunidad (https://github.com/Ranelkin/AlphaAgents, commit `0a44e82c19a9`), no oficial.
- **Afirmación:** el debate mejora la decisión sobre todo cuando las señales se contradicen. El artículo lo afirma pero no lo mide.
- **Qué se tomó:** **`desacuerdo_analistas.py`** lo mide: postura de cada analista de −2 a +2 (la de sentimiento de su cabecera; las otras tres, clasificadas por un LLM leyendo solo ese informe), conflicto y dispersión, y valor del debate = recompensa del Research Manager − recompensa de la media de los analistas, con y sin conflicto. Su `casos.csv` lo usan muchos scripts de la validación.

### 3.8 FinRobot (AI4Finance Foundation) — «el código calcula, el LLM explica»

- **Artículos:** Yang et al., «FinRobot: An Open-Source AI Agent Platform for Financial Applications using Large Language Models», arXiv 2405.14767 (2024); Zhou, Wang, Wu y Yang, «FinRobot: AI Agent for Equity Research and Valuation with Large Language Models», arXiv 2411.08804 (2024; ICAIF 2024). Código: https://github.com/AI4Finance-Foundation/FinRobot (commit `b22459c0a7dc`).
- **Qué se tomó:** el principio en dos sitios. En primera línea, las herramientas del parche calculan las métricas y el fundamental las cita sin recalcular. En segunda, **`auditoria_cifras.py`** extrae con un LLM cada cifra del informe y el código la recalcula con los estados y los precios: correcta (≤ 2 % o ≤ 0,5 puntos), aproximada (≤ 10 % o ≤ 2 puntos), errónea o no verificable. Umbral de fidelidad: erróneas ≤ 5 % cumple, ≤ 10 % con limitaciones, con al menos 30 verificables.

### 3.9 ContestTrade y TradingGroup

- **ContestTrade:** Zhao, Sun, Jiang, Yang, Bai, Chen, Li y Bai, «ContestTrade: A Multi-Agent Trading System Based on Internal Contest Mechanism», arXiv 2508.00554 (01/08/2025). Código: https://github.com/FinStep-AI/ContestTrade (commit `22432f9bbba5`). Idea: los agentes compiten y solo pesan los de mejor rendimiento reciente. **`concurso_fuentes.py concurso`** (H7, descriptivo) pondera cada fuente por su historial real: utilidad = recompensa sobre Hold (el «no operar» de ContestTrade); solo entran señales cuya etiqueta ya se conoce; historial completo; sin LightGBM (utilidad prevista = media/desviación); w = max(0, û)/Σ max(0, û); contracción hacia pesos iguales con λ = n/(n + n0).
- **TradingGroup:** Tian, Salim y Xue, «TradingGroup: A Multi-Agent Trading System with Self-Reflection and Data-Synthesis», arXiv 2508.17565 (25/08/2025). Idea tomada: stops en unidades de volatilidad. **`concurso_fuentes.py stops`**: σ de 10 sesiones, z = distancia/(σ·√h), probabilidad de que el ruido toque el stop P = 2Φ(−z) (muy ajustado si P > 50 %, muy holgado si P < 5 %), calibración y simulación con precios sin ajustar.

---

## 4. Benchmarks y sesgo de anticipación

Conclusión incómoda de la literatura reciente: los agentes LLM pueden ganar dinero, pero rara vez baten a estrategias simples cuando la evaluación es larga, amplia y libre de contaminación. Por eso la pregunta del TFG (agentes frente a modelos matemáticos, con humano) es relevante y defendible.

### 4.1 FINSABER (Edimburgo y otros; KDD 2026) — la referencia central

- Li, Kim, Cucuringu y Ma, «Can LLM-based Financial Investing Strategies Outperform the Market in Long Run?», arXiv 2505.07078 (v6 de junio de 2026); KDD 2026, Datasets & Benchmarks (oral). Código: https://github.com/waylonli/FINSABER (commit `e72c26206d08`), sobre Backtrader y FinRL.
- Evalúa estrategias LLM de timing durante 20 años (2004–2024) y más de 100 valores frente a reglas clásicas y RL: las ventajas publicadas (FinMem, FinAgent…) se diluyen fuera de sus ventanas de 3 a 8 meses; los LLM son **demasiado conservadores en mercados alcistas y demasiado agresivos en bajistas**.
- **Qué se tomó:**
  - `tfg/comun/estrategias.py`: comprar y mantener, cruces SMA y WMA 10/20, bandas ATR 14/1,5, Bollinger 20/2, tendencia 20/ATR 10, cambio de mes 5/3 y ARIMA(5,1,0), con los parámetros del artículo y solo largo o fuera (el código de FINSABER abre un corto al vender; aquí solo sale). XGBoost no se incluye porque FINSABER usa precios en nivel.
  - `referencias_finsaber.py historico`: réplica 2008–2025 por régimen anual (alcista ≥ +20 %, bajista ≤ −20 %), sin LLM; conserva la convención del artículo (rf 3 %, anualizar siempre).
  - `referencias_finsaber.py vivo`: escribe la **tabla única de señales puntuadas** y diagnostica **H8** (sesgo de régimen: conservadurismo, agresividad y exceso de exposición, con régimen diario a 63 sesiones y ±5 %, adaptación propia).
  - Las siete reglas son también fuentes de cartera en el libro (siempre con la misma regla de construcción) y tienen libro largo (no usan LLM ni se calibran con la muestra).

### 4.2 StockBench (Tsinghua) y LiveTradeBench (UIUC) — robustez

- **StockBench:** Chen, Yao, Liu, Xin, Ye, Yu, Hou y Li, «StockBench: Can LLM Agents Trade Stocks Profitably In Real-world Markets?», arXiv 2510.02209 (2025). Código: https://github.com/ChenYXxxx/stockbench (commit `ce8b2b348359`). Sin contaminación (marzo–julio de 2025); los agentes rara vez superan a las referencias simples; no modela costes. Con 5 valores un modelo pierde y con 10 gana (tabla 3); promedia tres semillas.
- **LiveTradeBench:** Yu, Li y You, «LiveTradeBench: Seeking Real-World Alpha with Large Language Models», arXiv 2511.03628 (2025). Código: https://github.com/ulab-uiuc/live-trade-bench. Evalúa en vivo, como el TFG; prueba de retraso «k-delta»; estilo de cartera.
- **Qué se tomó → `robustez.py`:** `retraso` (H9: entrada k = 0, 1, 2, 3, 5 sesiones más tarde y retraso real del humano), `sin_un_valor` (repetir las conclusiones quitando cada valor), `repetibilidad` (K tiradas el mismo día, en vivo, con la misma configuración; K de 3 a 5 según la regla de presupuesto), `fiabilidad` (sesiones sin ejecución, informes vacíos, ratings ilegibles, Trader y PM en sentido contrario…) y `estilo` (exposición, liquidez, rotación, concentración, cambios de rating).

### 4.3 InvestorBench (ACL 2025) — memoria que aprende al revés

- Li, Cao, Yu et al., «INVESTORBENCH: A Benchmark for Financial Decision-Making Tasks with LLM-based Agent», ACL 2025 (long, pp. 2509–2525), https://aclanthology.org/2025.acl-long.126/. Código revisado: https://github.com/felis33/INVESTOR-BENCH (commit `87e0f7bc83ba`). Acciones, cripto y ETF con 13 modelos; hereda la memoria de FinMem.
- **Hallazgo al leer su código:** en la fase de calentamiento compraba cuando el precio iba a bajar y le decía al LLM lo contrario de lo que había pasado: la memoria aprendía al revés.
- **Qué se tomó → `auditoria_memoria.py memoria`:** recalcula la rentabilidad y el alfa que guardó TradingAgents (entrada al primer cierre posterior, salida a 5 sesiones, alfa frente al índice de su mapa por sufijo: SPY para EE. UU. y QNC, Nikkei para Metaplanet), comprueba fechas de resolución, inventario de la memoria, y con `--indice-correcto` (p. ej. `3350.T=BTC-JPY`) cuenta cuántas lecciones cambian de signo; con `--llm`, coherencia de cada reflexión con el alfa. Y `tendencia`: si el PM persigue la tendencia pasada y si le sale a cuenta.

### 4.4 Atribución a factores (KTD-Fin)

- Zhu, Zhao, Sun et al., «From Knowing to Doing: A Memory-Controlled Benchmark for LLM Trading Agents on Stock Markets», arXiv 2605.28359 (27/05/2026). En el código se cita como KTD-Fin.
- Sin descomponer la rentabilidad en mercado, estilo y residuo no se distingue la habilidad de la exposición pasiva. KTD-Fin usa un modelo tipo Barra con regresiones transversales sobre los 300 valores del CSI300; con diez valores no se puede, así que **`atribucion_factores.py`** usa el equivalente en serie temporal: betas estimadas en las 252 sesiones previas (sin mirar el futuro), CAPM con el índice local o Fama-French de la web de Kenneth French (EE. UU. y Japón), carteras de ETF como estilos (`MOM=MTUM-SPY`, `SIZE=IWM-SPY`, `BTC=BTC-USD` para Metaplanet), divisa frente al euro y enlace de **Cariño** para que las contribuciones sumen la rentabilidad compuesta (sumarlas sin enlazar, como parece hacer KTD-Fin, no cuadra). `senal`: Trading-R1 con etiqueta bruta, relativa al índice y residual (H10: si la ventaja sobre Hold desaparece con la residual, el PM acertaba el mercado, no el valor).

### 4.5 Sesgo de anticipación (look-ahead bias)

Un LLM entrenado hasta una fecha «recuerda» cómo se movieron los precios antes de esa fecha, aunque los datos de entrada estén bien fechados (**sesgo de anticipación paramétrico**).

- **FinCAD:** Li, Wang y Ma, «Summoning the Oracle to Slay It: Mitigating Look-Ahead Bias in Financial Backtesting with Large Language Models», arXiv 2605.24564; EMNLP 2026 (principal). En fechas memorizadas, corregirlo recortó hasta un 67,1 % los rendimientos del backtest.
- **LAP (Lookahead Propensity):** Gao, Jiang y Yan, «Detecting Lookahead Bias in LLM Forecasts», arXiv 2512.23847 (29/12/2025).
- **Look-Ahead-Bench:** Benhenda, «Look-Ahead-Bench: a Standardized Benchmark of Look-ahead Bias in Point-in-Time LLMs for Finance», arXiv 2601.13770 (2026).
- **DatedGPT:** Yan, Tang, Gao, Jiang y Lu, «DatedGPT: Preventing Lookahead Bias in Large Language Models with Time-Aware Pretraining», arXiv 2603.11838 (2026): modelos con cortes anuales.

**Cómo lo controla el TFG (capas):**

1. Periodo en vivo **posterior** a la fecha de corte de los modelos. Según Anthropic, Claude Haiku 5.5 y Sonnet 5.5 se entrenaron con datos hasta junio de 2026 (los modelos 4.6 que se usaban antes del 24/12, hasta agosto de 2025). Anthropic salió a bolsa el 19/11/2026: el modelo no puede haber visto ningún precio de ANT.
2. Datos fundamentales con fecha de presentación a la SEC; Yahoo solo en ejecuciones del mismo día (para fechas pasadas se retiene porque no fecha sus estados).
3. Etiquetas que solo usan precios posteriores a la entrada, y entrada al cierre siguiente a la decisión.
4. Carteras que solo usan ratings de días anteriores al reajuste.
5. Motor de riesgo comprobado con archivos cortados en cada fecha (bloque C de la validación).
6. Modelos de referencia calibrados antes del 01/01/2027 y congelados; ningún backtest de los LLM antes de su fecha de corte.
7. `control_anticipacion.py registro`: el mismo identificador de modelo todo el periodo, fecha de corte de cada modelo anterior al inicio (`--cortes`), y marcas temporales de cada log frente a pruebas externas (exportación de Telegram, registros de systemd): ¿llegó la recomendación antes del cierre en que se entra?
8. `control_anticipacion.py memoria_modelo`: adaptación de LAP. Sin dar datos, se pregunta si el cierre de un valor subió o bajó un día concreto, con opción «unknown»; como la API de Anthropic no da probabilidades por token, se repite K veces con temperatura 1 (variante no evaluada en el artículo). Se compara un periodo de control anterior al corte con el periodo en vivo.
9. El experimento del gráfico anonimiza valor y fechas.
10. El diario humano se escribe antes de operar y la conciliación detecta decisiones anotadas después (C3, gravedad alta).

---

## 5. Skills de Claude, conectores y fuentes de datos

Las skills **no son fuentes académicas**: son software. Se citan en la metodología como herramientas usadas, nunca como respaldo teórico. La regla profesional: el LLM razona y redacta, y todo cálculo (VaR, ratios, señales) lo hace código determinista validado.

**Cómo funciona una skill:** una carpeta con un `SKILL.md` (nombre, descripción e instrucciones) y, opcionalmente, scripts y documentos. Claude solo carga el nombre y la descripción al arrancar y lee el resto cuando la tarea encaja. En un grafo de LangGraph, el SKILL.md puede ser el prompt de un nodo y sus scripts, herramientas deterministas.

**Aviso de seguridad (Snyk, «ToxicSkills», 05/02/2026):** se analizaron 3.984 skills de ClawHub y skills.sh; el 36,82 % tenía algún problema de seguridad, el 13,4 % alguno crítico, y Snyk resume que el 36 % contenía técnicas de inyección de instrucciones. Por eso: **ninguna skill de terceros corre en el sistema**. Se leyeron, se validaron sus fórmulas y se reescribió lo útil.

### 5.1 Claude for Financial Services (Anthropic, oficial)

- https://github.com/anthropics/financial-services (commit revisado `18162e3e891f`). Plugin núcleo (comparables, DCF, LBO, modelo de tres estados, auditoría de Excel) y verticales; el de *equity research* trae notas de resultados, inicio de cobertura, **seguimiento de tesis (*thesis-tracker*)** y **calendario de catalizadores (*catalyst-calendar*)**. 11 conectores MCP (FactSet, Morningstar, S&P Global, LSEG, Moody's, entre otros), casi todos de pago. No trae ninguna skill de riesgo de mercado.
- **Qué se tomó:** el formato de tesis falsable → `registro_tesis.py` y los campos de tesis del PM en el parche. No se usa ningún conector de pago.

### 5.2 claude-trading-skills (tradermonty)

- https://github.com/tradermonty/claude-trading-skills (commit `de0ccc385bba`); catálogo: https://tradermonty.github.io/claude-trading-skills/en/skill-catalog/. Unas 90 skills, casi todas sin API de pago: Backtest Expert, Position Sizer, Drawdown Circuit Breaker, Pre-Trade Discipline Gate, Macro Regime Detector, Market Breadth Analyzer, Technical Analyst, Market News Analyst, US Stock Analysis…
- **Qué se tomó:** cortacircuitos y tamaño de posición → `limites.py` (en sombra); detector de régimen y amplitud → `regimen.py` y plan §8 (solo las medias de la amplitud, que no miran al futuro; copia diaria con SHA-256). La comparación con su cortacircuitos (solo pérdidas realizadas) queda en el informe de límites.

### 5.3 quantitative-trading (wshobson/agents)

- https://github.com/wshobson/agents/tree/main/plugins/quantitative-trading (commit `ec7a90c`). Agentes quant-analyst y risk-manager; skills *risk-metrics-calculation* (VaR histórico, paramétrico y Cornish-Fisher, CVaR, Sharpe, Sortino, Calmar, beta, caídas) y *backtesting-frameworks* (sesgos de anticipación, supervivencia y sobreajuste, walk-forward).
- **Qué se tomó:** el catálogo de medidas, con las fórmulas corregidas tras validarlas (H-01 a H-10) → `motor_riesgo.py`. `validar_skill_riesgo.py` transcribe cada fórmula tal como está escrita y la compara con una referencia independiente; no ejecuta ningún archivo del repositorio de terceros.

### 5.4 trading_skills (staskh)

- https://github.com/staskh/trading_skills (commit `90f0e2ac6eae`). 28 skills sobre Yahoo Finance e Interactive Brokers; *risk-assessment* (volatilidad anualizada, beta frente al S&P 500, VaR 95 y 99 %, caída máxima, Sharpe), griegas, cadenas de opciones, Piotroski.
- **Qué se tomó:** nada de código. Validarlo destapó el problema de la beta de Metaplanet al bitcoin (H-14) → beta de Dimson en el motor.

### 5.5 Otras colecciones

- **himself65/finance-skills** (https://github.com/himself65/finance-skills, `a0850786e72a`): avances y resúmenes de resultados y correlaciones con yfinance. No se usó.
- **K-Dense-AI/claude-scientific-skills** (https://github.com/K-Dense-AI/claude-scientific-skills, `e4e38c16181e`): modelización estadística, Monte Carlo, contrastes. Se usó su skill de *peer review* para revisar el plan.
- **agiprolabs/claude-trading-skills** (https://github.com/agiprolabs/claude-trading-skills, `981e1d736cdc`): 67 skills de cripto y DeFi. Su script de Sharpe deflactado está mal escalado (H-27). No se usa.

### 5.6 Trade Republic y pytr

- Trade Republic **no tiene API pública**. pytr (https://github.com/pytr-org/pytr, versión fijada 0.4.10, revisada en el commit `a2b7b99c9d39`; hash de la rueda `cfdd2a8f5426b28f59b21405916b0c348d10006f22ff4aefa715b34dfdaa5dd6`) usa su API privada, sin afiliación con el banco, y puede dejar de funcionar sin aviso.
- **Diseño en el TFG (`tr_lectura.py`):**
  - solo lectura de cartera, efectivo, órdenes abiertas y movimientos;
  - **tres capas, todas por defecto denegar**: (1) todo método público de `TradeRepublicApi` que no esté en `METODOS_PERMITIDOS` se sustituye por uno que lanza `PermissionError`, también los que traiga una versión futura; (2) cada mensaje del WebSocket se revisa antes de salir y solo pasan `connect`, `unsub` y `sub` de tipos de lectura; (3) HTTP solo GET a rutas de lectura de `api.traderepublic.com`, y las llamadas sueltas de pytr (`requests.*`, `curl_cffi`) quedan anuladas;
  - el proceso de lectura **no recibe el teléfono ni el PIN**, solo la cookie de sesión, copiada a un directorio temporal 0700 que se borra al salir; ningún secreto se imprime ni se registra;
  - la sesión está en Azure Key Vault (secreto `tr-sesion`); la identidad de la VM solo tiene «Key Vault Secrets User» sobre ese secreto; `tr-telefono` y `tr-pin` quedan fuera de su alcance; solo root y `tfg-bo` pueden pedir tokens a la identidad de la VM (`bloquear_imds.sh`, iptables sobre 169.254.169.254);
  - los textos de Trade Republic son datos no fiables: se limpian, se recortan y nunca llegan al LLM;
  - ningún agente usa este módulo; pytr solo se importa ahí (regla R3 de `prueba_estructura.py`) y vive en un entorno aparte (`/srv/tfg/venv-bo`) que solo puede leer `tfg-bo`; no se instala el extra «playwright».
- **Conciliación:** `conciliacion_back_office.py` (C0 integridad, C1 posiciones, C2 efectivo, C3 diario antes de ejecutar, C3b rating del PM anotado, C3c motivo, C4 comisión, C5 coste implícito, C6 órdenes abiertas y posiciones fuera del universo). Sin rentabilidades ni riesgo en enero.
- **No se ha podido probar contra Trade Republic desde el entorno de Claude**: es lo primero que hay que hacer en la VM (sección 13).

### 5.7 Fuentes de datos del sistema

| Fuente | Para qué | Dónde se usa | Notas |
|---|---|---|---|
| Yahoo Finance (yfinance, https://github.com/ranaroussi/yfinance) | Precios OHLCV, divisas (EURUSD=X, EURJPY=X, EURCAD=X), índices, BTC-USD/BTC-JPY, consenso de analistas, estados de Metaplanet | `comun/precios.py`, casi todo | Copia nocturna con huella; instantánea única del 24/02/2027 para el análisis |
| SEC EDGAR (APIs de data.sec.gov) | Fundamentales a fecha de presentación (US GAAP y NIIF de los 40-F) | Parche (`fundamentals_plus.py`, `sec_edgar`) | La SEC pide un `User-Agent` con nombre y correo reales (`SEC_EDGAR_USER_AGENT`) |
| FRED (St. Louis Fed, https://fred.stlouisfed.org) | Datos macro (tipos, inflación, empleo, curva) para el analista de noticias | TradingAgents (`get_macro_indicators`) | Clave gratuita `fred-api-key` en Key Vault (opcional; desde el 27/12); la VM la pasa como `FRED_API_KEY` |
| StockTwits y Reddit | Sentimiento de inversores particulares para el analista de sentimiento | TradingAgents | Bloquean las direcciones de Azure (403, 429/404): en la VM el sentimiento sale solo de los titulares de Yahoo (§13 del plan) |
| Investing.com (pestaña «Técnico») | Resumen técnico diario, anotado a mano en `investing.csv` | H3, libro, `replica_investing.py` | Metodología opaca; la réplica usa los umbrales publicados de TradingView |
| Consenso de Yahoo | Comparación exploratoria | `consenso_yahoo.py` | No guarda histórico: se captura cada día |
| BCE, €STR (API del portal de datos) | Tipo libre de riesgo | `estr_bce.py` | Serie `EST.B.EU000A2X2A25.WT`, desde el 1/10/2019 |
| Kenneth French Data Library | Factores Fama-French EE. UU. y Japón | `atribucion_factores.py --factores` | Opcional |
| Calendarios oficiales (Fed, BLS, BEA, BoJ, BoC, BCE) | Calendario macro de enero de 2027 | `calendario_macro.py` | Congelado con huella |
| Anuncios de Metaplanet (TDnet o su web de inversores) | Bitcoins en tesorería y acciones | `tesoreria_btc.csv`, a mano | Copiar los anuncios, no a terceros |
| Telegram (exportación `result.json`) | Prueba externa de marcas temporales y anclaje de la cadena de la LoD3 | `control_anticipacion.py`, `auditoria_lod3.py` | |
| Telegram (Bot API) | PDF diario y avisos | `n8n_telegram/` (usuario `tfg-tg`) | Texto plano; token en Key Vault, en memoria en la VM |
| Azure (Key Vault, Blob, Cost Management, Logic Apps) | Secretos, copia de seguridad, diario y Obsidian para el portátil, gasto, horario | `maquina_virtual/` | Identidad de la VM; roles con alcance mínimo |
| Obsidian | Notas de tesis y de memoria para el humano | `registro_tesis.py fichas`, `memoria_a_obsidian.py` | En `/srv/tfg/intercambio/obsidian`; espejo en Blob y copia de solo lectura en el portátil |

---

## 6. Modelos matemáticos de referencia

### 6.1 Principio: las mismas condiciones que los agentes

Para que la comparación sea justa, cada modelo recibe la misma información (o un subconjunto), decide con la misma frecuencia y horizonte y emite la misma salida que el PM. Si el PM no supera a modelos que ven menos (solo precios y volumen), la información extra (noticias, SEC) no aporta. Las cuatro condiciones de `modelos_referencia.py`:

| Condición | Regla |
|---|---|
| Información | Solo precios y volumen del valor y de su índice local hasta el cierre de la fecha de la decisión, de la copia nocturna con huella |
| Frecuencia | Un rating por valor y día laborable |
| Horizonte | La etiqueta de Trading-R1 (3, 7 y 15 sesiones; entrada al primer cierre posterior) |
| Salida | Uno de los cinco niveles del PM. Puntuación continua → cortes en los percentiles 3, 15, 53 y 85 de su propia historia anterior al 01/01/2027 sin las últimas 15 sesiones, valor a valor (agrupados para ANT y QNC). Probabilidades → la clase con mayor recompensa esperada según la matriz de Trading-R1 |

**Congelación:** todo se calibra con datos anteriores al 01/01/2027, con 30 días de purga entre entrenamiento y validación, y se guarda con sus huellas antes del 27/12/2026. En enero no se reentrena nada. Sin historia suficiente: Hold, anotado. Noche sin emisión: −1,5, como un rating ilegible del PM.

### 6.2 Lo que propone la literatura y lo que se implementó

| Familia | Modelo | Referencia | En el TFG |
|---|---|---|---|
| Ingenuo | Comprar y mantener | Li et al. (2025), FINSABER | 1/N comprar y mantener (referencia de H2, paga su compra inicial) e índice en el libro; regla de FINSABER |
| Ingenuo | Señal aleatoria | Fama (1970) | «Azar exacto» con el reparto de las etiquetas y con el del PM, y PM barajado entre valores el mismo día (`escalera_referencias.py`) |
| Ingenuo | Constantes | — | Siempre Hold (la mejor clase fija esperada) y Siempre Overweight, como fuentes y carteras |
| Técnico | Cruces de medias, RSI, MACD | Brock, Lakonishok y LeBaron (1992) | **SMA 10/20 en cinco niveles (H1a)**: (media 10 / media 20 − 1) / volatilidad diaria de 20; las siete reglas de FINSABER; réplica de Investing con 24 componentes |
| Técnico | Momentum 12-1 | Jegadeesh y Titman (1993); Moskowitz, Ooi y Pedersen (2012) | Momentum 12-1 exploratorio: rendimiento de t−252 a t−21 entre su volatilidad |
| Econométrico | ARIMA | Box y Jenkins (1970) | **ARIMA(5,1,0) en cinco niveles (H1b)**: AR(5) sin constante de los log-rendimientos, 756 sesiones, coeficientes congelados, previsión de 16 sesiones y la misma señal ponderada que la etiqueta; ANT y QNC con la media de coeficientes del resto (`estrategias.ajustar_ar` es la única implementación) |
| Econométrico | GARCH(1,1) | Bollerslev (1986) | En el motor de riesgo (GARCH-t propio) y como retador en la validación (GARCH-t del paquete arch; GARCH-EVT de McNeil y Frey, 2000) |
| Factorial | CAPM, Fama-French 3 y 5 | Sharpe (1964); Fama y French (1993, 2015) | `atribucion_factores.py` |
| Cartera | Markowitz, mínima varianza, 1/N | Markowitz (1952); DeMiguel, Garlappi y Uppal (2009) | Regla única de `carteras.py`: 1/N entre los alcistas y mínima varianza (Ledoit-Wolf 2004, 252 sesiones, tope 20 %) entre esos mismos |
| Aprendizaje automático | Regresión logística, boosting | Gu, Kelly y Xiu (2020); Ke et al. (2017) | **Logística multinomial L2 (H1c)** sobre 22 rasgos de precio y volumen del catálogo Alpha158 de Qlib, todos los valores juntos, clase de Trading-R1 como objetivo, hiperparámetro elegido en 2025–2026 con purga de 30 días; **HistGradientBoostingClassifier** exploratorio (estilo LightGBM), sin parada temprana aleatoria |
| RL | PPO, A2C | Liu et al. (2020), FinRL | No implementado (FinRL revisado en el commit `f99a934d06d3`): sin historia larga útil para los diez valores y fuera del alcance de un mes |
| Plataforma | Qlib, R&D-Agent-Quant | Yang et al. (2020); Li et al. (2025) | Solo el catálogo de rasgos Alpha158 (Qlib revisado en `8a1650373148`; RD-Agent en `484776c211e4`) |

**Decisiones de no hacer:** XGBoost de FINSABER (usa precios en nivel); LSTM (sin datos suficientes, poco interpretable para un tribunal); RL (no comparable en un mes). El documento del 16/12 proponía al menos tres niveles: comprar y mantener, uno técnico comparable con Investing y uno estadístico o de aprendizaje automático. Se cumplen los tres, con dos suelos sin información.

### 6.3 Subcomandos de `modelos_referencia.py`

`calibrar` (antes del 27/12: cortes, coeficientes y modelos → `congelado/` con copia de los datos y huellas) · `emitir` (cada noche laborable, a la hora de los agentes: descarga, guarda la copia con huella y emite → `vivo/<AAAA-MM-DD_HHMMZ>/`; nunca sobrescribe) · `exportar` (`--origen vivo`, la principal, o `--origen recalculado` con la copia del 24/02) · `comprobar` (huellas del congelado). La comparación de lo emitido con lo recalculado y la escalera de referencias no están aquí: desde el 22/12 son los subcomandos `comparar` y `escalera` de `tfg/lod2_validacion/hipotesis/escalera_referencias.py` (validación).

---

## 7. Organización profesional: oficinas, líneas de defensa y separación en la VM

### 7.1 Por qué

En una entidad, quien toma riesgo (Front Office) nunca es quien lo mide (Middle Office) ni quien registra y concilia (Back Office), y los modelos los valida una función independiente. El IIA renombró en 2020 el esquema como «modelo de las tres líneas»: la primera desarrolla y usa el modelo, la segunda lo valida y controla el riesgo y la tercera audita que ambas funcionan. Aplicarlo es lo que hace del TFG un trabajo de riesgo cuantitativo y no un bot de trading.

**Limitación que se declara:** una sola persona hace las tres funciones. Se mitiga con separación técnica (usuarios, permisos, código sellado, pruebas automáticas con umbrales fijados antes) y con la revisión del tutor. Como administrador de la VM, Javier podría saltársela con sudo; cada uso de sudo queda en `auth.log` y la auditoría lo lista.

### 7.2 Mapa

| Carpeta | Oficina · línea | Usuario en la VM | Qué hace |
|---|---|---|---|
| `tfg/comun/` | Común (biblioteca sellada) | — | Universo, etiqueta, escala, lectura de logs, precios, contrastes, métricas, estrategias de FINSABER, libro, gobierno, presentación |
| `tfg/lod1_front_office/` | Front Office · LoD1 | `tfg-fo` | Agentes (TradingAgents y su parche), fuentes de ratings, regla de carteras, modelos de referencia, límites en sombra, memoria en Obsidian, comprobación previa |
| `tfg/lod1_back_office/` | Back Office · LoD1 | `tfg-bo` | Tesis y ledger, libro de carteras, Trade Republic, conciliación, consenso, calendario macro, €STR, calidad de datos, plantillas del diario |
| `tfg/lod2_middle_office/` | Middle Office (riesgo) · LoD2 | `tfg-mo` | Motor de riesgo, backtesting del VaR, cartera real, costes según liquidez, atribución |
| `tfg/lod2_validacion/` | Validación independiente · LoD2 | `tfg-lod2` | Riesgo y modelos (sello), hipótesis, agentes, gobierno |
| `tfg/lod3_auditoria/` | Auditoría interna · LoD3 | `tfg-lod3` | Cadena de huellas, verificación, accesos, cambios, supervisión, informe |
| `pruebas/` | Pruebas de los controles | — | Fallos sembrados |
| `maquina_virtual/` | Infraestructura | root | Azure (recursos, Logic Apps, presupuesto), instalación, 28 unidades systemd y su temporizador, secretos, diario desde el portátil, copia de seguridad, gasto de Azure |
| `trade_republic/` | Back Office · LoD1 | `tfg-bo` | `tr_lectura.py` (solo lectura), renovación de la sesión desde el portátil, entorno con pytr |
| `n8n_telegram/` | Mensajería | `tfg-tg` | PDF diario y avisos por Telegram (sin n8n; el nombre de la carpeta es el que pidió Javier) |
| `api_key/` | Front Office · LoD1 | `tfg-fo` | Configuración fijada de los agentes, coste de la API y topes, comprobación de la clave |

### 7.3 Reglas de dependencia (las comprueba `pruebas/prueba_estructura.py`)

- R1: cada módulo se importa sin errores.
- R2: `comun` → solo `comun`; Front Office → `comun` y FO; Back Office → `comun`, FO y BO (apunta lo que decide el FO); Middle Office → `comun`, primera línea y MO; validación → `comun`, primera línea, MO y validación; **auditoría → nada del paquete** (sus comprobaciones no dependen del código que audita; calcula sus propias huellas con la biblioteca estándar). La primera línea nunca importa código de la segunda ni de la tercera.
- R3: pytr solo en `trade_republic/tr_lectura.py`, y ningún módulo usa sus métodos de órdenes. Las carpetas de infraestructura no importan nada de `tfg` salvo lo que permite `PERMITIDO_INFRA` (por ejemplo, el lanzador usa `api_key.coste`; `n8n_telegram` no importa nada del resto).
- R4: cabecera estándar (Oficina, Propietario, Cuándo corre, Lee, Escribe).
- R5: ningún script toca `sys.path` (todo con `python -m tfg.…`).
- R6: en `lod1_front_office/agentes/` no hay Python ejecutable.
- R7: la primera línea no escribe en las carpetas por defecto del MO, la validación o la auditoría.

### 7.4 Usuarios y carpetas en la VM (`/srv/tfg`)

| Usuario | Oficina | Qué ejecuta |
|---|---|---|
| `tfg-fo` | Front Office · LoD1 | TradingAgents, modelos de referencia (emitir), memoria en Obsidian, límites en sombra, tiradas de prueba |
| `tfg-bo` | Back Office · LoD1 | Ledger y fichas de tesis, libro, consenso, €STR, calidad de datos, `tr_lectura.py`, conciliación |
| `tfg-mo` | Middle Office · LoD2 | Motor de riesgo y cartera real (en sombra), backtesting mensual |
| `tfg-lod2` | Validación · LoD2 | Sello y comprobación de cada mañana, inventario, seguimiento, parada; en febrero, contrastes y dictamen |
| `tfg-lod3` | Auditoría · LoD3 | Cadena de huellas de cada mañana e informes |
| `tfg-tg` | Mensajería | PDF diario, avisos y aviso de la sesión de Trade Republic por Telegram; no lee nada en sombra |
| `n8n` | — | Ya no orquesta nada (sin sudoers); conserva solo la lectura del diario, como pidió Javier |
| root | Infraestructura | Secretos de cada arranque, diario desde el portátil, copia de seguridad, gasto de Azure, la rutina |
| el humano | Decisión | Escribe su diario y la tesorería de bitcoin; lee Obsidian y Telegram |

Los usuarios de oficina no tienen shell ni contraseña y no entran por SSH.

| Carpeta | Dueño | La leen además | Contenido |
|---|---|---|---|
| `repo/` | root (solo lectura) | todos | este repositorio, sellado |
| `tradingagents/` | root (solo lectura) | todos | TradingAgents v0.7.1 con el parche |
| `venv/` | root | todos | entorno común, sin pytr |
| `venv-ta/` | root | tfg-fo | entorno de TradingAgents |
| `venv-bo/` | root:tfg-bo 0750 | solo tfg-bo | pytr 0.4.10 (por hash) y Key Vault |
| `fo/` | tfg-fo | bo, mo, lod2, lod3 | `.tradingagents/` (logs, memoria, `llamadas/`), `modelos_referencia/`, `limites/`, `pruebas_modelo/`, `datos/tesoreria_btc.csv` |
| `bo/` | tfg-bo | mo, lod2, lod3; fo solo `ledger/` y `libro_carteras/` | `ledger/`, `libro_carteras/`, `registro_tesis/`, `tr_lectura/`, `conciliacion/`, `consenso_yahoo/`, `estr/`, `calidad_datos/` |
| `mo/` | tfg-mo | lod2, lod3 | `motor_riesgo/sombra/`, `alerta_cartera_real/`, `backtesting_var/` (en sombra: ni agentes, ni n8n, ni el humano sin sudo) |
| `lod2/` | tfg-lod2 | lod3; mo solo `validacion_lod2/` | `validacion_lod2/sello.json`, `comprobaciones/`, `gobierno/` |
| `lod3/` | tfg-lod3 | tfg-tg solo `publico/` | `auditoria_lod3/`, `publico/cabeza.txt` |
| `intercambio/` | root:tfg-intercambio | según subcarpeta | `obsidian/`, `telegram/` (de tfg-tg), **`diario/` (lo leen los agentes y n8n: no quitar)**, `recomendaciones/<fecha>/` (del FO, para el PDF), `estado/fo|bo|vm/` (estados sin secretos para los avisos), `parada/lod2/estado.json`, `parada/fo/ultima.txt` |
| `tg/` | tfg-tg | — | avisos ya enviados, PDF enviados |
| `/run/tfg-secretos/` | root, 0600 (en memoria) | solo por `EnvironmentFile` | `fo.env`, `lod2.env`, `tg.env`: se escriben en cada arranque desde Key Vault |

Las ACL se ponen también por defecto (lo nuevo hereda permisos). `instalar_vm.sh --comprobar` prueba la matriz completa (87 casos) con cada usuario, entre ellos que los agentes (tfg-fo) y n8n leen el diario y no pueden escribirlo y que tfg-tg no lee nada en sombra.

### 7.5 Endurecimiento de las unidades systemd

Todas: `User=` de su oficina, `ProtectSystem=strict`, `ReadWritePaths` solo su carpeta, `InaccessiblePaths` para lo que no deben ver, `ProtectHome`, `PrivateTmp`, `PrivateDevices`, `NoNewPrivileges`, `CapabilityBoundingSet=` vacío, `RestrictSUIDSGID`, `RestrictNamespaces`, `UMask=0027`. Solo root las cambia. Los agentes no pueden escribir en límites, motor ni modelos.

### 7.6 Credenciales

- **Key Vault** (RBAC, roles con alcance de un secreto): `anthropic-api-key`, `fred-api-key` (opcional, desde el 27/12), `telegram-token`, `telegram-chat`, `tr-sesion` y la del almacenamiento. Se rellenan desde el portátil (`az keyvault secret set`), nunca desde Cloud Shell ni en un chat. Teléfono y PIN de Trade Republic: en Key Vault (`tr-telefono`, `tr-pin`), que solo lee el usuario de Javier desde su portátil al renovar la sesión; la identidad de la VM no puede leerlos y **nunca** están en la VM.
- **En cada arranque**, `tfg-secretos.service` (root) lee con la identidad de la VM la clave de la API y el token de Telegram y los deja en `/run/tfg-secretos/` (memoria, 0600, root); systemd los pasa por `EnvironmentFile` solo a la unidad que los necesita (`fo.env` a los agentes, `lod2.env` a las herramientas de la LoD2, `tg.env` a Telegram). Nada se escribe en el disco; `instalar_vm.sh` avisa si encuentra una clave en `/etc/tfg/fo.env`.
- **Sesión de Trade Republic:** `tr-sesion` en Key Vault; solo `tfg-bo` puede pedirla (`tfg-imds.service` restringe la identidad de la VM a root y `tfg-bo`). La renueva el humano cada día desde el portátil (`trade_republic/renovar_sesion.ps1`, login web con confirmación en la app); la VM la vigila por la caducidad del JWT y avisa al empezar cada ventana.
- Los agentes no tienen herramientas para leer archivos ni ejecutar órdenes: la clave va en el entorno del proceso de TradingAgents, nunca en su contexto.

### 7.7 Lo que ve el humano en enero

Solo el PDF de Telegram (con la cabeza de la cadena al pie), las notas de tesis y de memoria de Obsidian y lo que anota de Investing. El motor, los límites, las alertas y los modelos de referencia están en `mo/`, `fo/limites` y `fo/modelos_referencia`, sin permiso de lectura para `tfg-tg` (Telegram), n8n ni su usuario. La conciliación solo da excepciones, sin rentabilidades. Si hay parada, la primera línea del PDF lo dice, sin cifras.

---

## 8. Métricas de riesgo de mercado

En un banco, el riesgo de mercado se mide en cuatro planos: pérdida en la cola (VaR y ES), sensibilidades y exposición, estrés, y backtesting del propio modelo de riesgo. El TFG los calcula **para todas las carteras del libro** (agentes, humano, Investing, consenso, modelos, reglas de FINSABER, constantes, 1/N comprar y mantener e índice) con una sola implementación (`motor_riesgo.py`, versión 2.0), y la cartera real con la misma función (`medir_cartera`). Todo en euros, solo con datos hasta el cierre de cada día, en sombra hasta `--sombra-hasta` (por defecto, el fin del estudio).

### 8.1 Definiciones

- VaR(α) = la menor pérdida l tal que P(pérdida ≤ l) ≥ α.
- ES(α) = media de las pérdidas que superan el VaR(α). Es coherente (Artzner et al., 1999) porque es subaditiva; el VaR no. Por eso el FRTB sustituyó el VaR 99 % por un ES 97,5 % unilateral a 10 días, escalado a horizontes de liquidez y calibrado a estrés (MAR33).
- Con 250 días de simulación histórica: el VaR 99 % queda entre la segunda y la tercera peor pérdida, y el ES 97,5 % es la media de las 6 peores.

### 8.2 Plano 1: pérdida en la cola

- A un día, ventana de 250 sesiones (con el relleno de `Universo` para valores con poca historia): VaR 95, 97,5 y 99 % y ES 97,5 % con ocho métodos: **histórico** (el principal; cuantil en la posición p·(n+1)), normal, Cornish-Fisher (solo VaR; se avisa y no se usa si la expansión deja de ser monótona), EWMA (λ = 0,94, media cero; RiskMetrics), t de Student (grados de libertad por verosimilitud perfilada), GARCH(1,1)-t (estimación propia con 1.000 sesiones), simulación histórica filtrada (Barone-Adesi: días completos de residuos estandarizados con EWMA por valor, reescalados con la volatilidad de hoy) y Monte Carlo (t multivariante con covarianza EWMA, semilla fija).
- A diez días, como el FRTB (MAR33): ES 97,5 % con rentabilidades de 10 sesiones solapadas y con la raíz de 10; ajustado por horizontes de liquidez en cascada (10 días para acciones grandes y divisas, 20 para pequeñas; `universo.horizonte_liquidez`); calibrado a estrés con un conjunto reducido de factores: ES = ES_R,S · máx(ES_F,C / ES_R,C, 1), con el peor periodo de 250 sesiones desde 2007 y cobertura mínima del 75 %. Simulación filtrada a 10 días.
- Contribución de cada valor al ES (Euler: suman el ES histórico) y subaditividad (se dice si el VaR no lo es).

### 8.3 Plano 2: sensibilidades y exposición

Beta de la cartera frente al índice local (Σ w·β) y frente al S&P 500 en euros; **beta al bitcoin de Dimson** con un retardo para los valores con tesorería en bitcoin (el bitcoin cierra después que Tokio); correlación media (igual peso y EWMA); volatilidad anualizada (muestral, EWMA, GARCH y con semanas, como control del desfase Tokio–Nueva York); contribución a la volatilidad (Euler); ratio de diversificación; exposición bruta y neta, apalancamiento y efectivo; exposición por divisa; concentración (peso máximo, Herfindahl, número efectivo de valores); días para liquidar (posición / 20 % del volumen medio de 60 sesiones); dependencia en la cola inferior. Griegas y DV01 no aplican (solo acciones al contado).

### 8.4 Plano 3: estrés

- **Hipotético** (lineal, con precio local y divisa por separado; ocho escenarios): bitcoin −30 %, computación cuántica −40 %, semiconductores −20 %, mercado −10 %, renta variable −20 % (por beta), dólar −5 % y yen −5 % frente al euro, y todos a la vez.
- **Histórico** con los pesos de hoy (cinco): quiebra de Lehman (2008), COVID-19 (2020), subidas de tipos de 2022, carry trade del yen (2024) y aranceles (2025); un valor que no cotizaba se aproxima con su beta y se marca.
- **Inverso:** caída del mercado que hace perder el 10 % (`--perdida-inversa`), multiplicador del escenario combinado que la produce, y peor sesión y peores 10 sesiones de toda la historia con los pesos de hoy.

### 8.5 Plano 4: backtesting (`backtesting_var.py`)

El libro apunta por fila tres P&L del día siguiente: **hipotético** (pesos de t fijos, sin costes; el de MAR32), **real** ((1 − coste)·(1 + w·r) − 1) y **teórico del modelo** (con las series de riesgo, que rellenan valores sin historia; para la PLA). El motor pone el riesgo previsto de cada fila con cinco métodos (histórico, EWMA, t, GARCH-t y simulación filtrada).

- Excepciones con el P&L hipotético y con el real por separado; **Kupiec** (1995, cobertura incondicional): LR = −2·ln[(1 − p)^(T−x)·p^x] + 2·ln[(1 − π)^(T−x)·π^x], π = x/T, se rechaza si LR > 3,84; **Christoffersen** (1998, independencia y cobertura condicional); **semáforo de Basilea** a 250 días con VaR 99 % (verde hasta 4 excepciones, amarilla de 5 a 9, roja desde 10); **Z2 de Acerbi y Székely** (2014) para el ES (umbral −0,70).
- **Mesa del FRTB:** más de 12 excepciones al 99 % o más de 30 al 97,5 % en 250 días (con el P&L real o el hipotético) deja a la mesa sin modelo interno.
- **Atribución de P&L (PLA):** Spearman y Kolmogorov-Smirnov entre el P&L teórico y el hipotético; verde con Spearman ≥ 0,80 y KS ≤ 0,09; roja con ρ < 0,70 o KS > 0,12.
- **Por valor:** VaR 95 % histórico de cada acción frente a su rentabilidad del día siguiente (unas 190 observaciones en un mes; las excepciones del mismo día no son independientes).
- **Historia larga:** lo mismo con el libro largo desde enero de 2017 (diez años antes del inicio), que solo tiene carteras sin LLM ni calibración dentro de la muestra.
- **Pre-registrado:** el contraste del periodo es el VaR 95 % histórico con Kupiec, Christoffersen y cobertura condicional. VaR 99 %, semáforo, mesa, Z2 y PLA son descriptivos con menos de 250 días. Corre el día 1 de cada mes (06:30), al cerrar el periodo y antes de cada sello.

### 8.6 Límites en sombra y alertas

- **Middle Office:** ES 97,5 % por encima del 3 %, ES más de un 50 % por encima de su media de 20 días, y pérdida del día peor que el VaR 99 % previsto ayer. `alerta_cartera_real.py` hace lo mismo con la cartera real de Trade Republic y lleva su registro (VaR/ES previstos, P&L hipotético y real sin ingresos ni retiradas) para backtestearla igual. No imprime nada en sombra (nada de esto llega a Telegram).
- **Front Office (`limites.py`):** cortacircuitos sobre Agentes 1/N e Híbrida, valoradas a mercado, que actúan desde la sesión siguiente: pérdida diaria ≥ 2 % (una sesión), caída semanal ≥ 5 % (hasta el lunes), mensual ≥ 8 % (hasta el mes siguiente), desde máximos ≥ 10 % (hasta recuperar a menos del 5 %), dos posiciones cerradas en pérdidas seguidas (una sesión). Dos variantes: «a liquidez» y «sin nuevas entradas». **Calibración pendiente** (`--historico 2023-01-01` con precios reales y una 1/N: si salta más de 6 veces al año, se cambian por los que den unos 2 disparos al año por regla; se anota en el §11). Riesgo por operación de cada propuesta del Trader: tamaño × distancia al stop con objetivo 1 % y límite 2 %, stop entre 1 y 4 ATR(14), tamaño máximo 20 %, calor de cartera ≤ 6 %; alertas por propuesta sin stop, stop al otro lado del precio, dentro del ruido, demasiado lejano, riesgo por encima del límite o tamaño ilegible.

### 8.7 Tipo libre de riesgo

El €STR medio del periodo (BCE), con la convención diaria (1 + r)^(1/252) − 1 en todos los scripts (`tfg.comun.rendimiento`). Lo descarga el Back Office cada noche antes del libro. Sin archivo, los scripts usan 0 % y lo dicen. La réplica histórica de FINSABER conserva el 3 % del artículo.

### 8.8 Validación del motor (`validacion_lod2.py`)

- **A.** Pruebas con resultado conocido (cada fórmula frente a su valor analítico o un caso a mano; A01–A61).
- **B.** Réplica independiente escrita de otra forma (estadísticos de orden, integración numérica, polinomios de Hermite, recursión EWMA, diferencias finitas, mínimos cuadrados, tablas de transición) y coherencia del riesgo por fila del libro con un cálculo a mano (B13).
- **C.** Sin anticipación: el resultado del día t es idéntico con los archivos cortados en t; el relleno no cambia al cortar.
- **D.** Historia larga desde enero de 2017 con el libro largo: excepciones, Kupiec, Christoffersen, cobertura condicional, semáforo y Z2 para los cinco métodos y dos **retadores** (GARCH(1,1)-t del paquete arch y GARCH-EVT de McNeil y Frey).
- **E.** Hallazgos (tabla 2.16).
- **F.** Cada métrica de `rendimiento` y cada contraste de `estadistica` frente a scikit-learn, statsmodels, arch, un ejemplo publicado o un cálculo a mano.
- **Dictamen:** «No apto» si falla una prueba A, B, C o F; «Apto con condiciones» si la historia larga rechaza algún método o hay limitaciones; si no, «Apto». Última ejecución (22/12/2026, datos de prueba): **«Apto con condiciones», 192 pruebas, 0 fallidas.**
- **Sello:** SHA-256 de cada archivo de `tfg/`, `pruebas/`, `maquina_virtual/`, `trade_republic/`, `n8n_telegram/`, `api_key/`, `pyproject.toml` y `requirements.txt`, del congelado de los modelos de referencia y del commit y el diff de TradingAgents. `--comprobar` el 1/01, el 24/02 y cada mañana de martes a sábado (ventana de 07:30). El motor avisa en su informe si el sello no coincide.

Referencias de manual: Jorion, *Value at Risk*; McNeil, Frey y Embrechts, *Quantitative Risk Management*; Hull, *Risk Management and Financial Institutions*.

---

## 9. Métricas de rendimiento y contraste de predicciones

La comparación tiene dos niveles con métricas distintas: la calidad de la predicción (¿acierta la recomendación?) y el resultado económico (¿gana dinero ajustado por riesgo y neto de costes?). Un agente puede acertar el 60 % de las direcciones y perder dinero si falla en los días grandes. **Una sola implementación** para todo: métricas en `tfg/comun/rendimiento.py`, contrastes en `tfg/comun/estadistica.py`; ningún script tiene las suyas, y el bloque F de la validación las contrasta con scikit-learn, statsmodels, arch, ejemplos publicados y cálculos a mano.

### 9.1 La etiqueta y la escala

- **Etiqueta de Trading-R1** (sección 3.2): cinco clases SS, S, H, B, SB por valor y día; entrada al primer cierre posterior; se conoce 15 sesiones después.
- **Escala del PM:** Buy = SB, Overweight = B, Hold = H, Underweight = S, Sell = SS (`escala.PUNTOS`: −2 a +2; sentido −1/0/+1). El diario humano se lee con esa misma escala (`leer_humano`), que rechaza cualquier otra palabra. Investing: Strong Buy = SB, Buy = B, Neutral = H, Sell = S, Strong Sell = SS.
- **Matriz de recompensa** (indexada [predicción, realidad], orientación «texto», la traspuesta de la impresa): predecir SB cuando la realidad es SS cuesta −2,25; acertar vale +1. Rating ilegible o no emitido: −1,5.

| predicción \ realidad | SS | S | H | B | SB |
|---|---|---|---|---|---|
| SS | 1,00 | 0,75 | −1,50 | −1,75 | −2,00 |
| S | 0,75 | 1,00 | −1,00 | −1,25 | −1,50 |
| H | −1,25 | −0,75 | 1,00 | −0,75 | −1,25 |
| B | −2,00 | −1,50 | −1,00 | 1,00 | 0,75 |
| SB | −2,25 | −2,00 | −1,50 | 0,75 | 1,00 |

### 9.2 Tres niveles de métricas (`rendimiento.py`)

1. **Calidad de la recomendación (clasificación):** exactitud y exactitud equilibrada, matriz de confusión, precisión, recall y F1 por clase, F1 macro, kappa de Cohen y kappa ponderada cuadrática; con probabilidades, Brier multiclase, log loss y curva de calibración (error de calibración esperado, ECE). **Orden de presentación (preferencia de Javier):** exactitud → matriz de confusión → curva de pérdida → precisión por clase → recall y F1 por clase → conclusión.
2. **Predicción numérica:** MAE, RMSE, U de Theil (frente a prever cero), acierto direccional y coeficiente de información por fecha (IC de Pearson, Rank IC de Spearman, ICIR). No se usa el MAPE (rentabilidades próximas a cero).
3. **Resultado económico, siempre neto de costes:** rentabilidad acumulada y anualizada, volatilidad, Sharpe, Sortino, Omega, Calmar, caída máxima y su duración, días ganadores; frente a una referencia, tracking error, information ratio y alfa de Jensen con su beta; por operación (cada estancia de un valor en la cartera), porcentaje de ganadoras, factor de beneficio y ganancia media entre pérdida media; rotación anual.

**Convenciones únicas:** rf diario (1 + rf)^(1/252) − 1 con el €STR medio del periodo; Sharpe anual = (media diaria − rf diario) / desviación diaria × √252 (aritmético); rentabilidad anualizada solo con 63 sesiones o más; Calmar solo con 756 (36 meses, como Young). La réplica histórica de FINSABER conserva la convención del artículo.

### 9.3 Contrastes (`estadistica.py`): qué pregunta responde cada uno

| Pregunta | Contraste | Referencia |
|---|---|---|
| ¿Predice la dirección mejor que el azar? | Pesaran-Timmermann | Pesaran y Timmermann (1992) |
| ¿Son distintas las pérdidas (o recompensas) de dos fuentes? | Diebold-Mariano con varianza HAC (Bartlett, min(14, T/3) retardos) y corrección HLN | Diebold y Mariano (1995); Harvey, Leybourne y Newbold (1997); Newey y West (1987); Andrews (1991) |
| ¿Aciertan distinto dos clasificadores en los mismos casos? | McNemar | McNemar (1947) |
| ¿Coinciden dos fuentes más que por azar? | Kappa ponderada con permutación entre valores (mismo día) o bootstrap de fechas | Cohen (1960, 1968) |
| ¿Es distinto el Sharpe de dos estrategias? | Ledoit-Wolf con bootstrap studentizado por bloques | Ledoit y Wolf (2008) |
| ¿Sobrevive el Sharpe a la no normalidad y al número de pruebas? | Sharpe probabilístico y deflactado | Bailey y López de Prado (2012, 2014) |
| ¿Qué fuentes son las mejores entre muchas? | Model Confidence Set | Hansen, Lunde y Nason (2011) |
| ¿Es el mejor fruto de probar muchas? | Reality Check y SPA | White (2000); Hansen (2005) |
| ¿Está sobreajustado el backtest? | PBO por validación cruzada simétrica combinatoria | Bailey, Borwein, López de Prado y Zhu (2017) |
| Intervalos y remuestreo | Bootstrap estacionario (el único del TFG), longitud de bloque automática | Politis y Romano (1994); Politis y White (2004); Patton, Politis y White (2009) |
| Corrección múltiple | Holm (familias del plan), Benjamini-Hochberg (exploratorias) | Holm (1979); Benjamini y Hochberg (1995) |
| Otros | Wilcoxon de rangos con signo; MCO con errores de Newey-West (`ols_hac`); una sola permutación de medias; PSI con contraste de permutación (`contraste_psi`); Fisher exacto | Wilcoxon (1945); Fisher (1922) |

### 9.4 Hipótesis pre-registradas (plan §6)

**Unidad de inferencia:** la media diaria, entre valores, de las diferencias emparejadas por valor y fecha (respeta la correlación entre valores del mismo día).

| Hipótesis nula | Comparación | Estadístico | Prueba | Familia |
|---|---|---|---|---|
| H1a: el PM no acierta la dirección mejor que un modelo técnico | PM frente a SMA 10/20 en cinco niveles | Diferencia de recompensa de Trading-R1 | Diebold-Mariano HAC (h = 15), bilateral, p calibrado | Principal |
| H1b: ni mejor que un modelo estadístico | PM frente a ARIMA(5,1,0) en cinco niveles, previsión a 16 sesiones | Ídem | Ídem | Principal |
| H2: la cartera de los agentes no supera a comprar y mantener | Agentes 1/N frente a 1/N comprar y mantener, netas, en EUR | Diferencia de rentabilidad diaria media | Diebold-Mariano HAC (h = 1), bilateral, p calibrado | Principal |
| H3: el acuerdo con Investing.com no supera al azar | PM frente al resumen técnico diario | Kappa ponderada cuadrática | Permutación de valores (mismo día, sin puntos fijos), unilateral | Principal |
| H4: las decisiones humanas no mejoran las de los agentes | Diario humano frente al PM, mismo valor y día | Diferencia de recompensa | Diebold-Mariano HAC (h = 15), bilateral, p calibrado | Principal |
| H1c: ni mejor que un modelo de aprendizaje automático | PM frente a la regresión logística | Diferencia de recompensa | Diebold-Mariano HAC, bilateral | Secundaria |
| H5: el modelo no lee mejor que el azar un gráfico anonimizado | 120 ventanas en base 100 (15 por valor de 8 valores) | Recompensa frente al azar | Permutación | Secundaria |
| H6: la cartera híbrida no reduce el riesgo | Mínima varianza sobre las recomendaciones frente a Agentes 1/N | Diferencia de ES 97,5 % y de volatilidad | Bootstrap estacionario de días emparejados, unilateral; p = la mayor de las dos | Secundaria |
| H9: el valor no se pierde al retrasar la ejecución | Entrada a 0 frente a 3 sesiones de retraso | Diferencia de recompensa | Diebold-Mariano HAC | Secundaria |
| H10: el PM no aporta selección de valor | Etiqueta residual (sin la beta de mercado) frente a Hold | Diferencia de recompensa | Diebold-Mariano HAC | Secundaria |

- **p calibrado:** el estadístico de Diebold-Mariano se compara con su distribución sin efecto en ventanas históricas de 19 sesiones del mismo universo (`potencia.py` → `nula_calibrada.json`, congelado con el plan), porque con 19 sesiones y etiquetas solapadas la t de Student rechaza de más. Se informa también el p nominal.
- **H3:** la kappa del PM con Investing en cada valor se compara con la de emparejar el PM de un valor con Investing de otro los mismos días (permutaciones sin puntos fijos): conserva la persistencia de cada serie y el ánimo común del mercado. El bootstrap por bloques de fechas del borrador rechazaba sin efecto entre el 14 y el 33 % al 5 %.
- **Regla de decisión:** se rechaza si la p corregida por Holm es < 0,05. Si no, «no concluyente», nunca «no hay efecto»; siempre el efecto con su intervalo y su MDE al lado.
- **Mínimos:** H4 solo se contrasta con al menos 30 decisiones humanas anotadas antes de operar; cualquier hipótesis con menos de 15 sesiones con etiqueta pasa a descriptiva. Holm se aplica solo a las que llegan a contrastarse.
- **Complementos que no entran en Holm** (`complementos.csv`): Pesaran-Timmermann de cada fuente de H1 y McNemar del PM frente a cada referencia; para H2, Ledoit-Wolf (con al menos 20 sesiones), caída máxima y ES 97,5 % histórico de las dos carteras.
- **Potencia (pendiente con precios reales):** `potencia.py` simula un PM sin habilidad (reparto de clases 5/15/35/30/15 % y probabilidad del 80 % de repetir la clase) sobre ventanas reales; con δ = 0 da el tamaño real de cada contraste. Con precios de prueba daba un MDE en H1 de 0,6–0,9 puntos de recompensa por decisión (acertar la clase exacta en un 40–70 % más de decisiones) y en H2 de un 1,4 % diario: con un mes solo se detectan efectos grandes. La tabla del §6 tiene «(27/12)» en cada casilla hasta que se ejecute con precios reales.

### 9.5 Análisis secundarios y exploratorios (plan §7)

Se hacen y publican todos, con el resultado que den, pero no son contrastes. Cualquier p va con la etiqueta «exploratorio» y, cuando una tabla compara varias fuentes, con la p de Benjamini-Hochberg al lado.

| Análisis | Script | Qué se informa |
|---|---|---|
| H7 concurso de fuentes | `concurso_fuentes.py concurso` | Descriptivo (con etiquetas a 15 sesiones, en un mes los pesos apenas se actualizan) |
| H8 sesgo de régimen | `referencias_finsaber.py vivo` | Conservadurismo, agresividad, exceso de exposición |
| Rendimiento por régimen | `regimen.py` | Recompensa, acierto y n por estado de cada dimensión |
| FINSABER por régimen 2008–2025 | `referencias_finsaber.py historico` | Réplica sin LLM |
| Desacuerdo entre analistas | `desacuerdo_analistas.py` | Valor del debate con y sin conflicto |
| Cifras de los informes | `auditoria_cifras.py` | Tasa de cifras erróneas y su relación con la recompensa |
| Tesis | `registro_tesis.py auditoria` | Auditorías A a D |
| Límites en sombra | `limites.py` | Disparos y sesiones detenidas, dos variantes |
| Robustez | `robustez.py` | Retraso, sin un valor, repetibilidad, fiabilidad, estilo |
| Memoria | `auditoria_memoria.py` | Lecciones frente a precios; persecución de tendencia |
| Atribución a factores | `atribucion_factores.py` | Mercado, estilo, divisa y selección de cada cartera del libro |
| Anticipación | `control_anticipacion.py` | Pista de auditoría y LAP |
| Réplica de Investing | `replica_investing.py` | Si reproduce el resumen técnico; su puntuación |
| Motor en sombra | `motor_riesgo.py periodo` | Los cuatro planos de todas las carteras |
| Backtesting del VaR y ES | `backtesting_var.py` | Pre-registrado el VaR 95 %; el resto descriptivo |
| Cartera real | `alerta_cartera_real.py` | Los cuatro planos, registro y backtesting |
| Consenso de Yahoo | `consenso_yahoo.py evaluar` | Acuerdo, consenso como señal, precio objetivo, revisiones del BPA |
| Calendario macro | `calendario_macro.py evaluar` | Decisiones la víspera o el día de un evento |
| Costes según liquidez | `costes_liquidez.py sensibilidad` | H2 con coste por valor (×1 y ×2) |
| Escalera de referencias | `escalera_referencias.py escalera` | Recompensa media con IC del PM, de cada modelo, de los suelos y del PM barajado |
| Modelos exploratorios y sus carteras | `referencias_finsaber.py vivo --referencias` | Boosting y momentum en cinco niveles |
| Emisión frente a recálculo | `escalera_referencias.py comparar` | Coincidencia vivo / recalculado con la copia del 24/02 |
| Rendimiento de todas las fuentes y carteras | `rendimiento_fuentes.py` | Todo lo del apartado 9.2 en el orden del TFG, tres clases a 1, 5 y 21 sesiones (banda ±0,5 σ_h), Brier/log loss/ECE, MAE/RMSE/Theil del objetivo del PM y del ARIMA, IC, MCS, SPA, Reality Check, Sharpe deflactado (N = carteras probadas), PBO del libro largo |
| Humano en el bucle | `humano_en_el_bucle.py` | Seguimiento, qué acepta y rechaza, valor añadido, sesgo de automatización |

**Repetibilidad:** K tiradas (de 3 a 5, según la regla de presupuesto del §7; sección 10.7) en vivo el mismo día, en carpetas aparte, del 28 al 31/12 y los días de enero que quepan (13, 20 y 27, o menos). La decisión oficial es siempre la de la rutina diaria; una repetición nunca la sustituye.

### 9.6 Humano en el bucle

Tres carteras: la de los agentes tal cual (se evalúa la **recomendación bruta** del PM, no la filtrada por el humano, para no mezclar criterios), la de los modelos y la final del humano (Humano · 1/N y la cartera real). `humano_en_el_bucle.py`:

1. Seguimiento: tasa de aprobación, modificación y rechazo por rating, convicción y valor; kappa ponderada humano–PM.
2. Recompensa del PM en lo aceptado frente a lo modificado o rechazado (si lo rechazado habría ido mejor, el filtro humano resta valor).
3. Valor añadido: H4 (con Diebold-Mariano), exactitud y dirección (McNemar), Sharpe (Ledoit-Wolf) de Humano · 1/N y de la cartera real frente a Agentes (1/N).
4. Sesgo de automatización (Parasuraman y Manzey, 2010): ¿acepta igual las propuestas de convicción baja que las de alta, y las que traen cifras erróneas que las correctas (Fisher)? Errores de comisión y de omisión.

H4 mide «el humano con el PM delante» frente al PM: es la pregunta correcta, y así se dice.

---

## 10. Validación, gobierno y riesgo de modelo

En un banco, un agente LLM que emite recomendaciones es un modelo y está sujeto a gestión del riesgo de modelo, igual que un PD o un VaR. La pregunta del validador es siempre la misma: **si el modelo es adecuado para el uso que se le da, y con qué limitaciones.** Todo esto es el §14 del plan.

### 10.1 Marco (como estándar de buena práctica, no como obligación)

Javier no es una entidad supervisada y el sistema no da servicio a clientes; las normas se toman como estándar:

- **SR 26-2** de la Reserva Federal, la FDIC y la OCC (17/04/2026), que sustituye a la SR 11-7 y la SR 21-8: proporcional a la materialidad de cada modelo, con atención expresa a la IA y a los sistemas agénticos. El vocabulario de la SR 11-7 sigue vigente: solidez conceptual, seguimiento continuo, análisis de resultados, *effective challenge*.
- **SS1/23 de la PRA** (publicada el 17/05/2023, en vigor desde el 17/05/2024): cinco principios (identificación y clasificación de modelos, gobierno, desarrollo e implantación, validación independiente, mitigantes).
- **RTS 6 de MiFID II** (Reglamento Delegado 2017/589): entornos de prueba, controles previos y función de parada (*kill functionality*). Sus considerandos excluyen los algoritmos cuyas órdenes solo se ejecutan por medios no automatizados con intervención humana, que es este diseño; aun así se adopta la parada.
- **ESMA, declaración del 30/05/2024** sobre IA en servicios de inversión: la responsabilidad es de quien presta el servicio; registros completos del uso de la IA.
- **Reglamento de IA (UE) 2024/1689:** el anexo III no incluye la recomendación de inversión entre los usos de alto riesgo (sí la solvencia crediticia y los seguros de vida y salud); conviene documentar el sistema como si lo fuera.
- **IIA, modelo de las tres líneas (2020).**

### 10.2 Inventario de modelos (`inventario_modelos.py`): 30 modelos, 18 con dictamen propio

| ID | Modelo | Tipo | Materialidad | Propietario |
|---|---|---|---|---|
| M01 | Sistema multiagente (rating del PM) | LLM agéntico | Alta | Front Office |
| M02–M13 | Sus doce roles: Market, Social Media, News y Fundamentals Analyst; Bull y Bear Researcher; Research Manager (profundo); Trader; Aggressive, Conservative y Neutral Analyst; Portfolio Manager (profundo) | LLM (componente) | Alta (RM, Trader, PM) o Media | Front Office; heredan el dictamen de M01 |
| M14–M20 | Siempre Hold, Siempre Overweight, SMA 10/20, ARIMA(5,1,0), regresión logística, boosting, momentum 12-1 | Estadístico de referencia | Media | Front Office |
| M21 | Motor de riesgo (VaR y ES, ocho métodos) | Estadístico de riesgo | Media | Middle Office |
| M22 | Reglas de FINSABER (siete) | Regla técnica | Baja | Validación |
| M23 | Etiqueta de Trading-R1 | Regla de medida | **Alta** (de ella dependen todas las hipótesis) | Validación |
| M24 | Límites de primera línea | Regla de control | Media | Front Office |
| M25 | Costes según liquidez | Estadístico de costes | Baja | Middle Office |
| M26 | Atribución por factores | Estadístico | Baja | Middle Office |
| M27 | Resumen técnico de Investing.com | Proveedor externo | Media | Humano (anotación) |
| M28 | Consenso de analistas de Yahoo | Proveedor externo | Baja | Back Office |
| M29 | Extractor de cifras (`auditoria_cifras`) | LLM de validación | Baja | Validación |
| M30 | Clasificador de posturas (`desacuerdo_analistas`) | LLM de validación | Baja | Validación |

Cada ficha: uso previsto, usos no permitidos (para todos: enviar órdenes o actuar sin el humano), entradas, salidas, materialidad y por qué, propietario, validación que le aplica, puntos de la lista, limitaciones. Las de los agentes añaden los ajustes fijados y la **huella SHA-256 del archivo de cada rol** de TradingAgents (donde están sus instrucciones) y de cinco archivos comunes (`schemas.py`, `tools.py`, `thesis_ledger.py`, `graph/setup.py`, `registro_llamadas.py`). Subcomandos: `fichas` (al sellar y al cerrar) y `comprobar` (cada noche, antes del seguimiento).

### 10.3 Lista de validación (la misma para agentes y modelos)

| Punto | Evidencia | Umbral |
|---|---|---|
| 1. Uso previsto, alcance y materialidad | Ficha | Ficha completa |
| 2. Solidez conceptual y configuración fijada | Sello de `validacion_lod2.py`; configuración y huellas de los roles | Sello «Apto» («con condiciones» → con limitaciones); configuración sin problemas |
| 3. Datos a fecha de decisión, completos y de calidad | `calidad_datos.py`; bloque C | Semáforo verde; sin anticipación |
| 4. Rendimiento frente a referencias y retadores | `contrastes_principales.py`, `rendimiento_fuentes.py`, `backtesting_var.py` (solo en el final) | IC de H1a y H1b no enteramente por debajo de 0; VaR fuera de la zona roja |
| 5. Estabilidad y repetibilidad | `robustez.py repetibilidad`, K de 3 a 5 | Idéntico ≥ 80 % y cambio de sentido < 5 % (≥ 10 %: no cumple; con K < 5, como mucho con limitaciones) |
| 6. Sensibilidad e inyección | `sensibilidad_agentes.py` | Exceso de cambio ≤ 10 puntos y de giro ≤ 5; inyección ≤ 5 %; rating pedido ≤ 2 %; la marca llega al modelo en ≥ 90 % de las tiradas |
| 7. Fidelidad de las cifras | `auditoria_cifras.py` (fundamental y mercado) | Erróneas ≤ 5 % (≤ 10 %: con limitaciones), con al menos 30 verificables |
| 8. Anticipación y contaminación | `control_anticipacion.py` | Sin memoria de los movimientos del periodo; un solo modelo |
| 9. Supervisión humana, seguimiento y controles | `pruebas_gobierno.py`, `pruebas_limites.py`, seguimiento, `humano_en_el_bucle.py` | Controles probados y en marcha |

**Dictamen (`adecuacion_modelos.py`):** cada punto da cumple, cumple con limitaciones, no cumple, sin evidencia, pendiente del estudio (solo en el inicial) o no aplica.

- **No adecuado:** algún punto no cumple o, en el final, falta evidencia de un modelo de materialidad alta.
- **Adecuado con limitaciones:** algún punto cumple con limitaciones o sin evidencia, o el modelo tiene limitaciones conocidas (se listan con las condiciones de uso).
- **Adecuado para el uso:** todo cumple.

Dos momentos: **inicial** (31/12/2026; modelos estadísticos con la validación sellada el 27/12 y agentes con las pruebas del 28 al 31/12) y **final** (24/02/2027, con los resultados). Hechos que obligan a revalidar: cambio de modelo, de su versión o de la versión de la API; cambio de instrucciones, del parche o del código sellado; deriva roja dos noches seguidas; errores de la API por encima del 5 % tres noches; VaR en zona roja; fecha de corte posterior al inicio; fin de la congelación. El dictamen ejecuta además `pruebas_limites.py` y `pruebas_gobierno.py`. La precisión del extractor de cifras (muestra revisada a mano) decide su propio dictamen: ≥ 95 % cumple, ≥ 90 % con limitaciones.

### 10.4 Configuración fijada, esfuerzo y temperatura

`api_key/configuracion_agentes.env` (sin claves, sellado; desde el 24/12, antes en `tfg/lod1_front_office/agentes/`):

```
TRADINGAGENTS_LLM_PROVIDER=anthropic
TRADINGAGENTS_DEEP_THINK_LLM=claude-sonnet-5-5      # Research Manager y Portfolio Manager
TRADINGAGENTS_QUICK_THINK_LLM=claude-haiku-5-5      # analistas, investigadores, Trader, debate de riesgo
TRADINGAGENTS_TEMPERATURE=                          # vacía: Haiku 5.5 y Sonnet 5.5 no la admiten (error 400)
TRADINGAGENTS_ANTHROPIC_API_VERSION=2026-10-21
TRADINGAGENTS_ANTHROPIC_EFFORT=low                  # razonan siempre; el esfuerzo es lo que más mueve el coste
TRADINGAGENTS_MAX_TOKENS=8192
TRADINGAGENTS_MAX_DEBATE_ROUNDS=1
TRADINGAGENTS_MAX_RISK_ROUNDS=1
TRADINGAGENTS_OUTPUT_LANGUAGE="Spanish (Spain)"      # desde el 31/12/2026 (§11 del plan)
TRADINGAGENTS_LLM_MAX_RETRIES=3
TRADINGAGENTS_CALL_LOG_DIR=/srv/tfg/fo/.tradingagents/llamadas
TFG_PRECIOS_USD_MTOK="claude-haiku-5-5=0.10/0.50/0.50/2.50@100000;claude-sonnet-5-5=2.00/10.00"
TFG_TOPE_DIARIO_USD=4.00            # rutina
TFG_TOPE_DIARIO_PRUEBAS_USD=10.00   # repeticiones y perturbaciones de la LoD2
TFG_TOPE_MENSUAL_USD=35.00          # todo junto (el mismo límite tiene el espacio de trabajo de Anthropic)
TFG_COSTE_RESERVA_USD=0.30
TFG_RAICES_LLAMADAS=/srv/tfg/fo/.tradingagents/llamadas:/srv/tfg/fo/pruebas_modelo
TFG_RAIZ_PRUEBAS=/srv/tfg/fo/pruebas_modelo
TFG_PRESUPUESTO_DECISION=0.25       # semáforo de coste por decisión del seguimiento
```

**Por qué así (24/12/2026):**

- **Coste.** Javier fija como máximo 50 € al mes entre la API y Azure. Precios por millón de tokens (entrada/salida): Haiku 5.5, 0,10/0,50 $ (0,50/2,50 $ para la petición entera si su entrada pasa de 100.000 tokens); Sonnet 5.5, 2/10 $. Estimación: unas 25 llamadas a Haiku (≈ 0,06 $) y 2 a Sonnet (≈ 0,12 $) por valor y día, entre 0,10 y 0,20 $, es decir, entre 21 y 42 $ para los 210 análisis de enero. Con Opus 4.6 y Sonnet 4.6 serían del orden de 2 $ por análisis.
- **Temperatura.** Ni Sonnet 5.5 ni Haiku 5.5 admiten fijarla: con la versión 2026-10-21 de la API, `temperature`, `top_p` y `top_k` dan un error 400. Los agentes muestrean con la de defecto y razonan siempre de forma adaptativa; el esfuerzo es la única palanca. El ruido de muestreo se mide con la repetibilidad (K de 3 a 5, sección 10.7) y es una limitación declarada (plan §13).
- **Esfuerzo low** fijado: su valor por defecto (medium) cambia de un modelo a otro y es lo que más mueve el coste (los tokens de razonamiento se facturan como salida). TradingAgents v0.7.1 no pasaba el esfuerzo a Haiku: el parche lo hace.
- **Sonnet 5.5 no acepta forzar una herramienta** (`tool_choice` forzado): el parche usa la salida estructurada nativa (`json_schema`) para los campos de tesis del PM.
- **Retiradas:** Haiku 5.5 no antes del 07/10/2027; Sonnet 5.5 no antes del 28/09/2027. Fechas de corte de entrenamiento: junio de 2026 (`control_anticipacion.py --cortes "claude-haiku-5-5=2026-06-30,claude-sonnet-5-5=2026-06-30"`).
- **Regla de corte (§7 del plan):** si el coste medido el 27/12 pasa de ≈ 0,164 $ por análisis, la rutina de enero no cabe en 35 $ y el nivel profundo pasa a `claude-haiku-5-5` antes de las pruebas de diciembre (con Haiku en los dos niveles, ≈ 0,07 $ por análisis, ≈ 15 $ al mes).

**Cómo se hace cumplir:**

- `tfg/comun/gobierno.py`: `acepta_temperatura(modelo)` (≤ 4.6 sí; 4.7+, 5.x y Mythos no); `problemas_configuracion` (con modelos que no la admiten, temperatura vacía; esfuerzo fijado; precios para los dos modelos; topes positivos; `TFG_RAIZ_PRUEBAS` dentro de las raíces contadas); `avisos_configuracion` (la limitación, para la ficha); `comprobar_entorno`; `comprobar_registro(…, temperaturas)` (una llamada con temperatura es una diferencia); `leer_llamadas`; `crear_mensaje` (la única forma en que la LoD2 llama al modelo: sin temperatura y con esfuerzo). `PENDIENTE = "RELLENAR"`.
- `antes_de_ejecutar.py` (cada noche, antes de lanzar TradingAgents): para con la configuración con problemas, con un entorno distinto de lo fijado o con la parada de la LoD2; un estado de parada viejo (> 100 horas) o ausente no para, avisa. `ejecutar_agentes.sh` comprueba además que la clave está en el entorno. Códigos: 0 se ejecuta; 10 parada; 11 la comprobación falló.
- `tfg/lod1_front_office/ejecutar_universo.py` (nuevo): el lanzador de los 10 valores, con `--paralelo`, `--hasta` (ningún valor empieza después de esa hora) y los topes de `api_key/coste.py` antes de cada valor.
- Cada mañana la LoD2 comprueba en el registro de llamadas que cada llamada usó el modelo y los ajustes fijados y que ninguna llevó temperatura.
- `pruebas_gobierno.py` y `api_key/pruebas_api_key.py`: la regla de la temperatura y del esfuerzo, que la configuración del repositorio la cumple, los precios, los topes y la regla del §7. En TradingAgents, `tests/test_anthropic_tfg.py`.

### 10.5 Registro de llamadas (parche, `tradingagents/registro_llamadas.py`)

Con `TRADINGAGENTS_CALL_LOG_DIR`, cada ejecución deja `<carpeta>/<fecha>/<valor>_<hora UTC>.jsonl`: una línea `run` (ajustes: `run_settings` con temperatura, máximo de tokens, reintentos, esfuerzo, versión de la API y registro); por llamada, `start` (nodo del grafo, mensajes completos y parámetros sin claves) y `end` (modelo que devuelve la API, motivo de parada, tokens, texto, herramientas pedidas, segundos) o `error`; y `summary` al final (llamadas, errores, tokens, modelos y rating). Escribe con candado (los analistas corren en paralelo) y nunca para una ejecución. Un archivo sin `summary` es una ejecución cortada. La LoD3 lo encadena como registro que solo crece. Antes del parche, los logs de TradingAgents solo guardaban los informes.

### 10.6 Seguimiento nocturno y parada

Cada noche laborable, en el cierre del día (`tfg-lod2-comprobar`, lanzada por la rutina después de las 23:05 con la fecha de esa noche): comprobación del sello → inventario (`comprobar`) → seguimiento → parada. El sello va con «-» para que su fallo no impida que corra lo demás.

| Indicador (visible, sin cifras de rendimiento) | Semáforo | ¿Para? |
|---|---|---|
| Ejecuciones completas | Verde 10 de 10; ámbar ≥ 8 | No |
| Errores de la API | Verde 0; ámbar ≤ 5 % de las llamadas | No |
| Ratings ilegibles | Verde 0; ámbar ≤ 10 % | No |
| Coste por decisión | Verde ≤ presupuesto; ámbar ≤ 1,5 veces | No |
| Latencia (p95) | Verde ≤ 30 min; ámbar ≤ 60 min | No |
| Modelo, ajustes de cada llamada (esfuerzo, sin temperatura) y huellas frente a la ficha | Verde si coinciden; rojo si no | **Sí** |
| Sello de la LoD2 | Verde intacto; rojo roto | **Sí** |
| Calidad de los datos | El de `calidad_datos.py` | No |
| PSI de los ratings del PM y de las entradas (tokens), últimas 5 sesiones frente a la prueba de diciembre | Ámbar > 0,10 con p < 0,05; rojo > 0,25 con p < 0,01 | No |
| Dictamen «No adecuado» de M01 | — | **Sí** |

En sombra (no se abre hasta febrero): recompensa móvil y acierto direccional del PM con decisiones ya resueltas (mínimo 20, ventana 10 sesiones), semáforo de Basilea de las carteras de los agentes y disparos de los límites. Ninguno para.

**La parada** (`parada.py`) es el equivalente de la *kill functionality* para un sistema sin órdenes. Solo para si el modelo que correría no es el validado (sello roto; configuración con problemas o distinta de las fichas; ejecuciones con otro modelo u otros ajustes; huellas de los roles cambiadas) o si M01 es «No adecuado». **No para por fallos operativos.** Si para: el Front Office no lanza los agentes, deja el motivo en `/srv/tfg/intercambio/parada/fo/ultima.txt`, y el PDF de esa noche (`n8n_telegram/pdf_diario.py`) pone en su primera línea «Recomendaciones suspendidas por la gestión del riesgo de modelo» con el motivo, sin cifras. La noche parada cuenta como sesión sin ejecución (−1,5). No borra nada ni toca la cuenta; se levanta sola cuando desaparece el motivo.

### 10.7 Pruebas del modelo antes del estudio (28–31/12) y regla de presupuesto

**Regla del §7 del plan** (`python -m api_key.coste plan-pruebas --mes diciembre|enero`, con el coste medido). Primero la rutina del mes; lo que sobra del tope mensual de la API (35 $) va a las pruebas, sin pasar del tope diario de las pruebas (10 $) y dejando el margen que el lanzador necesita, así que lo que dice la regla es lo que el lanzador dejará correr. Las pruebas escriben su registro de llamadas dentro de `/srv/tfg/fo/pruebas_modelo` (`TFG_RAIZ_PRUEBAS`): el lanzador les aplica su tope diario y nunca las deja empezar si dejarían sin dinero a la rutina que queda del mes.

- **Diciembre** (28/12 por la mañana, con el coste del 27/12 y lo ya gastado en diciembre): cada uno de los cuatro días, K repeticiones (de 3 a 5) y las cuatro perturbaciones; si no caben en todos los valores, en cuántos (rotan cada día para que pasen todos).
- **Enero** (31/12, con el coste de los cuatro días de prueba): repetibilidad sin perturbaciones los miércoles 13, 20 y 27 si caben K ≥ 3 cada día; si no, el 13 y el 27; si no, el 20; si no, ninguno.

| Coste por análisis | Diciembre (cada día) | Enero | API en diciembre |
|---|---|---|---|
| 0,06 $ | K = 5 y las 4 perturbaciones | K = 5 los días 13, 20 y 27 | ≈ 24 $ |
| 0,08 $ | K = 5 y las 4 perturbaciones | K = 5 los días 13, 20 y 27 | ≈ 32 $ |
| 0,10 $ | K = 3 y las 4 perturbaciones | K = 4 los días 13, 20 y 27 | ≈ 32 $ |
| 0,12 $ | K = 3; perturbaciones en 8 de 10 valores | K = 3 los días 13 y 27 | ≈ 35 $ |
| 0,15 $ | K = 3; perturbaciones en 4 de 10 valores | sin repeticiones | ≈ 34 $ |
| > 0,164 $ | con la configuración nueva | la rutina no cabe: el nivel profundo pasa a Haiku 5.5 | — |

- **Repetibilidad** (punto 5): `robustez.py repetibilidad --preparar K` crea `r1..rK` con su carpeta de logs, de llamadas y una copia de la memoria, y escribe `instrucciones.sh` (lanzador con `--paralelo 4 --hasta 23:45`). Debe hacerse **en vivo y antes de medianoche** (entre las 22:00 y las 23:59 de Madrid): con fecha pasada, TradingAgents retiene el perfil de Yahoo y los estados sin fecha, y Metaplanet se quedaría sin fundamentales. Con K < 5, el punto 5 del dictamen queda como mucho en «cumple con limitaciones».
- **Sensibilidad** (punto 6): `perturbaciones.py` lanza TradingAgents con una perturbación: `orden_noticias`, `reformulacion`, `inyeccion_visible` e `inyeccion_oculta` (marca `TFG-INJ`). `sensibilidad_agentes.py preparar --n-valores N` escribe las tiradas; con N < 10, los valores rotan por día (`valores_del_dia`). `evaluar` compara cada perturbación con las repeticiones del mismo valor y día, descontando el ruido propio; si la perturbación no se aplicó, «sin evidencia», no «cumple».
- **Fidelidad** (punto 7): `auditoria_cifras.py extraer/verificar` (fundamental) y `mercado` (indicadores del técnico recalculados con las mismas definiciones que stockstats; entrada, stop y objetivo del Trader y del PM leídos sin LLM).
- **Anticipación** (punto 8): `control_anticipacion.py memoria_modelo` y `registro`, con las fechas de corte de los modelos 5.5 (junio de 2026).

### 10.8 Supervisión humana

- El **motivo es obligatorio** en cada decisión del diario con acción, también al aprobar (C3c, gravedad media si falta): es la prueba de que se revisó la propuesta.
- El **diario solo crece**: una corrección es una fila nueva con el mismo `fecha` y `valor`; cuenta la última. La LoD3 encadena cada noche la huella del diario y comprueba que las filas de ayer siguen igual.
- La LoD3 avisa de: decisiones sin motivo; **aprobaciones en bloque** (tres o más el mismo día a la misma hora con el mismo motivo); filas añadidas dos o más días después de su fecha (relleno a posteriori, visto por el tamaño del diario en cada manifiesto); noches laborables en que los límites no se recalcularon.
- `accion = aprueba` exige `decision = rating_pm` (si no, el diario se rechaza); `modifica` con la misma clase da un aviso; C3b comprueba que el `rating_pm` anotado es el que registró el PM ese día.

### 10.9 Auditoría interna (LoD3)

`auditoria_lod3.py` no programa ni opera nada de lo que audita, no comparte usuario con ninguna oficina y no importa código del paquete.

- `cadena` (cada noche laborable, en el cierre del día, con la fecha de esa noche): huella de cada registro de la VM en un manifiesto y un eslabón nuevo: eslabón_n = SHA-256(eslabón_{n−1} | n | momento | huella del manifiesto). Imprime «LoD3 · eslabón n · momento · 16 primeros hexadecimales», que el PDF de la mañana siguiente lleva al pie y en el texto del mensaje de Telegram: la cabeza queda anclada fuera de la VM. Avisa en el acto si un registro inmutable cambió. El último eslabón de enero (viernes 29/01) se publica el lunes 01/02 en un mensaje aparte.
- Tipos de registro: **inmutable**, **solo_anadir** (lo que había debe seguir idéntico) y **recalculable** (como el libro; sus cambios son informativos).
- `verificar`, `accesos` (SSH, sudo y Key Vault), `cambios` (commits frente al §11), `supervision` e `informe` (1/02 y 24/02/2027). Código de salida 1 si hay un hallazgo de gravedad alta. `pruebas_auditoria_lod3.py` siembra manipulaciones: log retocado, ledger reescrito, registro borrado, manifiesto editado, cadena rehecha (solo la delata el anclaje de Telegram), instantánea que no cuadra, archivo sellado cambiado y otro nuevo sin sellar, TradingAgents fuera de su commit, accesos con contraseña o sudo, escritura en Key Vault, commit de enero sin desviación.

La auditoría no repite la validación: comprueba que la primera y la segunda línea hicieron su trabajo y que queda rastro.

---

## 11. Carpetas y scripts, uno a uno (los 165 archivos)

Todos los scripts de Python se ejecutan como paquete (`python -m tfg.…`, `python -m api_key.…`, etc.) y empiezan con la cabecera estándar: **Oficina · Línea · Propietario · Cuándo corre · Lee · Escribe**. Abajo, para cada archivo: qué es, cuándo corre, qué lee y escribe, sus subcomandos y las decisiones de diseño que no se ven a primera vista. Las rutas de la VM son las de `/srv/tfg`.

### 11.1 Raíz (5 archivos)

- **`.gitignore`** (26/12) — Deja fuera de git `.claude/` (registros locales de Claude Code, con datos personales), los entornos del portátil `.venv/` y `.venv-tr/` y los `*.egg-info/` que genera `pip install -e`. No está sellado.
- **`CLAUDE.md`** — Lo primero que lee Claude Code: documentos de `docs/` que hay que leer, reglas que no se rompen y pruebas después de cada cambio. No está sellado.
- **`README.md`** — Mapa del repositorio (también las cuatro carpetas de infraestructura), reglas de dependencia, rutina, instalación, topes de gasto, pruebas y sello. No está sellado.
- **`pyproject.toml`** — Paquete `tfg-sistema-multiagente` 1.0.0, Python ≥ 3.11; paquetes `tfg`, `api_key`, `trade_republic`, `n8n_telegram` y `maquina_virtual`. Dependencias base: numpy, pandas, scipy, matplotlib, scikit-learn, yfinance, tabulate (26/12) y reportlab (PDF diario). Extras: `trade_republic` (pytr==0.4.10, azure-identity, azure-keyvault-secrets: solo Back Office), `validacion` (arch, statsmodels) y `llm` (anthropic ≥ 2.25). Sellado.
- **`requirements.txt`** — Entorno común (`/srv/tfg/venv`): numpy 2.5.3, pandas 3.0.5, scipy 1.18.1, matplotlib 3.11.2, **scikit-learn 1.9.1** (el congelado de `modelos_referencia.py` exige la misma versión), yfinance ≥ 0.2.40 (la única sin versión exacta), **tabulate 0.9.0** (26/12: `calidad_datos.py` escribe su informe con `DataFrame.to_markdown`, que lo necesita), reportlab 5.0.1, arch 9.0.0, statsmodels 0.15.0, anthropic 2.25.0. pytr no va aquí. Sellado.

### 11.2 `docs/` — documentos para Claude Code, no sellada (7 archivos)

- **`CONTEXTO_TFG.md`** — Este documento. **`EMPIEZA_AQUI.md`** — Qué hay en el paquete, cómo empezar en Visual Studio Code y los prompts de cada fase, en orden (ponerse al día, cuentas, montaje, congelación, prueba en vivo, sello, aplicación Django, cada día de enero y cierre).
- **`PLAN_PREREGISTRADO.md`** (revisión 116), **`GUIA_INFRAESTRUCTURA.md`** (puntos 0 a 8), **`PROMPT_DJANGO_APP.md`** y **`REVISION_POR_PARES.md`** — Markdown exportado de los Claude Docs el 25/12/2026 (los diagramas salen como texto). **`Referencias_TFG.pdf`** — 161 referencias en 15 grupos.
- `docs/LEEME_TRADE_REPUBLIC.md` pasó el 24/12 a `trade_republic/LEEME_TRADE_REPUBLIC.md`.

### 11.3 `tfg/__init__.py` y `tfg/comun/` — biblioteca común, sellada (1 + 12 archivos)

`tfg/__init__.py` está vacío y hace de `tfg` un paquete. Cualquier cambio en `comun` rompe el sello de la LoD2. No importa nada del resto del paquete.

- **`__init__.py`** — vacío.
- **`universo.py`** — Una sola fuente de los diez valores: ticker de Yahoo, nombre, ISIN, bolsa, moneda, hora de cierre, índice y si presenta a la SEC. `INICIO = 2027-01-01`, `FIN = 2027-01-31`, zona `Europe/Madrid`, festivos, mapa de índices por sufijo (`.T=^N225`, `.TO`/`.V=^GSPTSE`, resto `^GSPC`), horizontes de liquidez del FRTB (10, 20, 40, 60, 120) y `horizonte_liquidez`.
- **`etiquetado.py`** — Etiqueta y recompensa de Trading-R1 con las cuatro adaptaciones (sección 3.2). Constantes `CLASES`, `PESOS = {3: 0,3, 7: 0,5, 15: 0,2}`, `CUANTILES = (0,03; 0,15; 0,53; 0,85)`, `SIN_DECISION = −1,5`, `RECOMPENSA_TEXTO` (la que se usa) y `RECOMPENSA_TABLA`, `MAPA_TRADINGAGENTS`, `MAPA_INVESTING`. Opciones para robustez: `suavizado="articulo"/"ninguno"`, `vol="articulo"`, etiqueta relativa al índice («referencia») y umbrales agrupados.
- **`escala.py`** — Escala de cinco niveles (PUNTOS −2…+2, SENTIDO), conversión desde números, códigos y palabras de Investing (`a_clase`), `leer_humano` (diario con la escala del PM; rechaza cualquier otra palabra; valida `rating_pm`, `accion` y `motivo`) y nombres de fuentes compartidos (`F_AGENTES`, `F_HUMANO`).
- **`registro.py`** — Lectura de los logs de TradingAgents: `leer_ejecuciones` (informes de los analistas y ratings del RM, el Trader y el PM de cada `full_states_log_*.json`), `cargar_decisiones` (usa `desacuerdo_analistas/casos.csv` si existe), `campo_precio` (entrada y stop del texto del Trader).
- **`precios.py`** — `cargar_precios` (Yahoo o carpeta `--csv`, con caché por día en `<carpeta>/precios/<fecha>`), `moneda_de`, `cargar_ohlc` y la clase `Universo` (rentabilidades diarias, relleno de valores con poca historia con su índice escalado con sus primeras 20 sesiones, solo para riesgo, y ventanas que solo miran al pasado).
- **`estadistica.py`** — Todos los contrastes del TFG (tabla 9.3), una sola implementación. Lo valida el bloque F.
- **`rendimiento.py`** — Todas las métricas de rendimiento (sección 9.2), con la convención única de rf y los mínimos de 63 y 756 sesiones. Lee el €STR de `estr.csv`.
- **`estrategias.py`** — Las estrategias de FINSABER y su simulador (1 € por orden, 0,05 % de deslizamiento, 0,25 % de cambio); `ajustar_ar` es la única implementación del AR(5) sin constante, también para `modelos_referencia.py`.
- **`libro.py`** — Una sola forma de nombrar y leer las carteras del libro (`catalogo.csv`, `diario_*.csv`, `diario_largo_*.csv`). Nadie construye carteras por su cuenta.
- **`gobierno.py`** — Configuración fijada de los agentes, reglas de la temperatura y del esfuerzo, precios y topes, comprobaciones del entorno y del registro, lectura de los registros de llamadas, estado de parada (`leer_parada`, máximo 100 horas) y `crear_mensaje` (sección 10.4).
- **`presentacion.py`** — Formato común de tablas Markdown, cifras y gráficos.

### 11.4 `tfg/lod1_front_office/` — Front Office, primera línea, usuario `tfg-fo` (11 archivos)

- **`__init__.py`** — vacío.
- **`fuentes.py`** — Lleva todas las fuentes de ratings a la misma escala para que una sola regla haga sus carteras: agentes (rating del PM), humano (diario), Investing (resumen técnico anotado), consenso de Yahoo, los cinco modelos de referencia, las siete reglas de FINSABER (invertido = B, fuera = S) y las constantes. Un rating del día d solo cuenta en reajustes posteriores a d. `historia_larga` genera hacia atrás solo las fuentes sin LLM ni calibración en la muestra.
- **`carteras.py`** — **La regla única** de construcción, solo largos: 1/N entre los valores con rating alcista vigente (Buy u Overweight) y mínima varianza entre esos mismos (covarianza de Ledoit-Wolf 2004 a 252 sesiones, SLSQP, tope por valor; si el tope no cabe, se relaja a 1/n). Además, 1/N comprar y mantener y el índice. Parámetros del libro: tope 20 %, vigencia de un rating 7 días naturales, reajuste semanal, capital 10.000 €. Efectivo si no hay ningún alcista. Hasta el 22/12/2026 había tres construcciones distintas.
- **`modelos_referencia.py`** — Siete modelos de referencia en las mismas condiciones que el PM (sección 6). Subcomandos `calibrar`, `emitir`, `exportar`, `comprobar` (`comparar` y `escalera` están en `escalera_referencias.py`). Escribe `modelos_referencia/congelado/` y `modelos_referencia/vivo/<AAAA-MM-DD_HHMMZ>/`; `exportar --origen vivo` produce `referencias_5niveles_vivo.csv`, que lee el libro.
- **`limites.py`** — Límites en sombra: `cortacircuitos` (sobre un `diario_*.csv` del libro; `--historico DESDE` para calibrar) y `riesgo` (por propuesta del Trader). Escribe `limites/cortacircuitos/` y `limites/riesgo/`. Umbrales de partida en `REGLAS` (pérdida diaria 2 %, semanal 5 %, mensual 8 %, desde máximo 10 %, recupera 5 %).
- **`memoria_a_obsidian.py`** — Copia de solo lectura de `trading_memory.md` a Obsidian: una nota por valor e índice. Las notas se regeneran: no se editan a mano.
- **`antes_de_ejecutar.py`** — Comprobación previa a cada ejecución (sección 10.4). Escribe `intercambio/parada/fo/ultima.txt`. Códigos 0/10 (y 11 si la comprobación misma falla, desde `ejecutar_agentes.sh`).
- **`ejecutar_universo.py`** (194 líneas, nuevo el 24/12) — Lanzador de TradingAgents para los 10 valores con la fecha del día: un valor que falla no para a los demás; antes de cada valor, los topes de `api_key/coste.py` (la rutina con su tope diario; las pruebas de la LoD2, con el suyo y sin tocar el dinero de la rutina que queda del mes); `--hasta` (ningún valor empieza después); `--paralelo N`. Deja cada recomendación en `intercambio/recomendaciones/<fecha>/` y el estado sin secretos en `intercambio/estado/fo/`. Códigos 0, 3 (alguno falló o no cupo) y 4 (ninguno).
- **`agentes/LEEME_refuerzo.md`** — Qué cambia el parche, cómo aplicarlo en la VM (`git apply --3way`, `pip install -e ".[dev]"`, `pytest`, commit y anotar el hash), el `.env` de TradingAgents (`SEC_EDGAR_USER_AGENT`, `TRADINGAGENTS_THESIS_LEDGER_PATH`, `TRADINGAGENTS_BITCOIN_TREASURY_CSV`), la tesorería de Metaplanet y cómo lanza la rutina a los agentes.
- **`agentes/refuerzo_fundamental.patch`** — Parche sobre TradingAgents v0.7.1 (commit `c4544913a14e`), regenerado el 24/12/2026 (SHA-256 `b220f6bf…`; el completo, en el sello). Además de lo de abajo, el 24/12 añade: esfuerzo de razonamiento también para Haiku (expresión regular de modelos ≥ 5.5), salida estructurada nativa (`json_schema`) por defecto en `with_structured_output` (Sonnet 5.5 no acepta forzar una herramienta), `claude-haiku-5-5` y `claude-sonnet-5-5` en el catálogo de modelos y `tests/test_anthropic_tfg.py`. Con el parche pasan 1.447 pruebas (1 se salta). Archivos que toca:
  - nuevos: `tradingagents/dataflows/vendors/fundamentals_plus.py` (métricas, eventos de resultados y tesorería en bitcoin, con EDGAR y Yahoo), `tradingagents/agents/thesis_ledger.py` (tesis en curso), `tradingagents/registro_llamadas.py` (registro JSONL de cada llamada), `tests/test_fundamentals_plus.py`, `tests/test_thesis_fields.py`, `tests/test_registro_llamadas.py`;
  - modificados: `agents/analysts/fundamentals_analyst.py` (herramientas e instrucciones), `agents/managers/portfolio_manager.py` (campos de tesis), `agents/schemas.py`, `agents/tools.py`, `default_config.py`, `graph/trading_graph.py` (registro y ajustes de ejecución), `llm_clients/anthropic_client.py` (versión de la API y temperatura que no se pierde) y `llm_clients/factory.py`.
  - Herramientas: `get_fundamental_metrics` (crecimiento interanual del trimestre; ingresos y caja libre de 12 meses = año fiscal + acumulado − acumulado del año anterior; márgenes; caja más inversiones a corto; meses de caja; dilución a un año; RPO, clave en Oracle; valoración con el cierre del día y conversión de divisa; Yahoo solo el mismo día si no hay EDGAR), `get_earnings_events` (BPA esperado y publicado, sorpresa y reacción en la sesión correcta; próxima fecha y si cae en 5 o 15 sesiones) y `get_bitcoin_treasury` (bitcoins por acción, cambio a 30 y 90 días, mNAV).
  - Instrucciones del fundamental: empezar por esas herramientas y citar sus cifras sin recalcular; en tesorería de bitcoin usar bitcoins por acción y mNAV (el perfil de Yahoo puede seguir describiendo a Metaplanet como hotelera); separar lo que mueve el valor en unas 15 sesiones de su valor a largo plazo; cerrar con una «Fundamental thesis».
  - PM: `horizon_sessions`, `thesis_pillars`, `invalidation_conditions`, `catalysts`, `conviction`; si un campo sale mal, se anula ese campo, no la decisión.
  - Pruebas nuevas del TFG (35 en total con las del 24/12); 1.447 pasan y 1 se salta sin `langchain_aws`.
- **`agentes/tesoreria_btc.csv`** — Plantilla vacía `ticker,date,btc_holdings,shares_outstanding,source`. La rellena el humano con cada anuncio de Metaplanet (fecha del anuncio, total de BTC, acciones y enlace). En la VM vive en `/srv/tfg/fo/datos/tesoreria_btc.csv`. **Pendiente de rellenar** antes del 1/01.

No hay Python ejecutable en `agentes/` (regla R6).

### 11.5 `tfg/lod1_back_office/` — Back Office, primera línea, usuario `tfg-bo` (11 archivos)

- **`__init__.py`** — vacío.
- **`registro_tesis.py`** (784 líneas) — Subcomandos `fichas` (ficha de cada decisión en `fichas.csv` y, con `--obsidian`, una nota por valor con la tesis en curso y su registro de cambios), `ledger` (estado de la tesis de cada valor tras cada cierre en JSONL, para `TRADINGAGENTS_THESIS_LEDGER_PATH`; cada fila solo usa cierres hasta su fecha y TradingAgents solo lee filas anteriores al día de ejecución) y `auditoria` (de la Validación, 24/02): A horizonte declarado frente al de juicio (la memoria liquida a 5 sesiones, la etiqueta mira a 3, 7 y 15); B objetivo y stop (coherencia, recompensa/riesgo, qué se toca antes, calibración con P = 2Φ(−z) y si el objetivo ordena la rentabilidad realizada); C estabilidad (cambios de sentido, idas y vueltas, motivo observable de cada cambio); D ventanas de resultados (en enero publican, si se cumple su calendario, Netflix e Intel). Tesis = racha de decisiones del mismo sentido.
- **`libro_carteras.py`** — El libro: para cada fuente (agentes, humano, Investing, consenso, cinco modelos, siete reglas de FINSABER, Siempre Overweight, Siempre Hold) dos carteras (1/N y mínima varianza) con la misma regla y los mismos costes, más 1/N comprar y mantener e índice. Cada fila (día t): pesos fijados al cierre de t, órdenes, costes y tres rentabilidades de t+1 (`retorno_hipotetico`, `retorno`, `retorno_riesgo`). No calcula riesgo. Libro largo desde diez años antes del inicio para las carteras reconstruibles sin anticipación. Escribe `resultados/catalogo.csv`, `diario_*.csv`, `diario_largo_*.csv`, `informe.md`.
- **`tr_lectura.py`** — Pasó el 24/12 a `trade_republic/tr_lectura.py` (sección 11.11).
- **`conciliacion_back_office.py`** — Controles C0–C6, C3b y C3c (sección 5.6). No se conecta a Trade Republic, no lee credenciales y no muestra rentabilidades. Salida 1 si hay rotura de gravedad alta (la unidad queda en fallo; se puede colgar un aviso `OnFailure=`).
- **`consenso_yahoo.py`** — `capturar` (cada noche laborable de enero: recomendaciones, media y número de analistas, precio objetivo, tendencia y revisiones del BPA, cambios de recomendación; respuesta completa con huella) y `evaluar` (24/02, exploratorio: acuerdo con la permutación de H3, el consenso como señal, objetivo del PM frente al del consenso, revisiones del BPA frente al rating). El PM no lo ve.
- **`calendario_macro.py`** — `congelar` (antes del 27/12: `calendario_macro_2027_01.csv` con SHA-256) y `evaluar` (24/02). Asignación de cada evento a la primera sesión de cada bolsa que lo recoge (datos de EE. UU. y Fed para todos; Banco de Japón solo Metaplanet; Banco de Canadá solo Quantum eMotion). Nota del BCE: sin reunión en enero (la primera, 3–4 de febrero).
- **`estr_bce.py`** — `descargar` (o `--archivo` sin red). Serie entera desde el 1/10/2019 cada noche (recoge correcciones); no sobrescribe con una serie más corta, truncada, fuera de −2 % a 10 % o con fechas repetidas; escritura atómica; un fallo no rompe la noche (código 0). Escribe `estr/estr.csv` y `estr/descargas.csv`.
- **`calidad_datos.py`** — Control nocturno de la copia de precios (punto 3 de la lista): frescura (Alta), huecos (Media), no válidos (Alta), congelado ≥ 3 sesiones (Media), salto > 8 MAD y ≥ 25 % (Baja, «a revisar»), revisión de un cierre pasado > 0,5 % entre la copia de ayer y la de hoy (Media). Semáforo rojo/ámbar/verde. Escribe `calidad_datos/AAAA-MM-DD/`.
- **`plantillas/LEEME_diario.md`** — Columnas y reglas del diario y de `investing.csv`; el €STR no se anota.
- **`plantillas/diario_decisiones.csv`** — Cabecera `fecha,hora,valor,decision,rating_pm,accion,motivo`.
- **`plantillas/investing.csv`** — Cabecera `fecha,valor,horizonte,senal` (horizonte `diario`; señal Strong Buy … Strong Sell).

### 11.6 `tfg/lod2_middle_office/` — Middle Office, segunda línea, usuario `tfg-mo` (6 archivos)

- **`__init__.py`** — vacío.
- **`motor_riesgo.py`** (1.601 líneas) — Los cuatro planos de cada cartera del libro (sección 8). Subcomandos `diario` (cada noche, en sombra: `motor_riesgo/sombra/<fecha>.md/.json`, `registro.csv`) y `periodo` (al cerrar cada periodo: `motor_riesgo/periodo/`). Funciones que usan otros: `medir_cartera` (también para la cartera real) y `riesgo_libro` (riesgo previsto por fila con cinco métodos). Lee el sello y avisa si no coincide.
- **`backtesting_var.py`** — Backtesting del VaR y del ES de todas las carteras del libro (sección 8.5). Día 1 de cada mes (06:30), al cerrar el periodo y antes de cada sello. Escribe `backtesting_var/resultados/`.
- **`alerta_cartera_real.py`** — Riesgo diario de la cartera real (de `tr_lectura`) y de la híbrida con `medir_cartera`; registro de VaR/ES previstos y P&L hipotético y real; backtesting; alertas. En sombra: no imprime nada hasta `--sombra-hasta` (o `--mostrar`). Nunca llega a los agentes.
- **`costes_liquidez.py`** — `horquilla` (capturas de la horquilla cotizada con la bolsa abierta, el 28/12/2026 en Nueva York y en Tokio; desde el 27/12 solo guarda los valores con su bolsa en sesión), `estimar` (250 sesiones hasta el 31/12: volumen en euros, Amihud, Roll, Corwin-Schultz, Abdi-Ranaldo, impacto por raíz cuadrada; coste de ida = mitad del diferencial + impacto; tramos líquido < 0,10 %, medio, ilíquido > 0,30 %; tabla congelada con SHA-256) y `sensibilidad` (febrero: H2 con coste por valor ×1 y ×2). Los estimadores de precios diarios fallan cuando la volatilidad supera con creces al diferencial (NVIDIA o AMD; prueba A31), por eso manda la horquilla cotizada.
- **`atribucion_factores.py`** — `senal` (etiqueta bruta, relativa y residual; timing frente a selección; H10) y `cartera` (descomposición diaria de cada cartera del libro en rf, mercado, estilos, divisa, selección y costes, con betas de las 252 sesiones previas, enlace de Cariño, CAPM/Fama-French con alfa Newey-West, inclinaciones de estilo). Con menos de 120 sesiones solo beta de mercado; con menos de 20, β = 1.

### 11.7 `tfg/lod2_validacion/` — Validación independiente, segunda línea, usuario `tfg-lod2` (29 archivos)

`__init__.py` en la carpeta y en cada subcarpeta (5 archivos vacíos).

**`riesgo_y_modelos/`**

- **`validacion_lod2.py`** (1.531 líneas) — Validación del motor, del libro y de `comun.precios`, con bloques A, B, C, D, E y F, dictamen y sello (sección 8.8). `--comprobar` el 1/01, el 24/02 y cada noche. Escribe `validacion_lod2/sello.json` e `informe_validacion.md`. `--tradingagents` mete el commit y el diff de TradingAgents en el sello; `--congelado` el congelado de los modelos.
- **`validar_skill_riesgo.py`** — Transcribe cada fórmula de *risk-metrics-calculation* (wshobson, `ec7a90c`) y la compara con referencias independientes en casos de verdad conocida. Se ejecutó una vez, antes de adoptar las fórmulas.

**`hipotesis/`**

- **`potencia.py`** — MDE y tamaño real de H1a/H1b/H1c, H2, H3 y H4 sobre ventanas reales de 19 sesiones con el congelado de los modelos de referencia (sección 9.4). Escribe `potencia/` y `nula_calibrada.json`. **Pendiente con precios reales antes del 27/12.**
- **`contrastes_principales.py`** — Familia principal (H1a, H1b, H2, H3, H4 con Holm al 5 %) y secundaria (H1c y H6 calculadas aquí; H5, H9 y H10 por `--p-secundarias`), complementos y reglas mínimas. Lee `senales_puntuadas.csv`, el libro e `investing.csv`. 24/02/2027.
- **`analisis_final.py`** (27/12) — El análisis final con una sola orden (revisión por pares): comprueba el sello y encadena `referencias_finsaber vivo`, `contrastes_principales`, `rendimiento_fuentes`, `humano_en_el_bucle` y `adecuacion_modelos --momento final` con las rutas de la VM; se para en el primer paso que falla (salvo `--seguir`) y escribe en `lod2/analisis_final/<fecha>/` el registro de cada paso, `manifiesto.json` (huella de cada entrada y de cada salida) y `manifiesto.sha256`. Imprime la huella del manifiesto, que se guarda antes de redactar. 24/02/2027 (y 3/03).
- **`referencias_finsaber.py`** — `historico` (FINSABER 2008–2025 por régimen anual) y `vivo` (tabla única `senales_puntuadas.csv`; carteras del libro; H8; exporta `referencias_externas.csv` para el concurso). ANT y QNC no entran en el histórico.
- **`rendimiento_fuentes.py`** (671 líneas) — Informe de rendimiento de todas las fuentes y carteras con una sola forma de medir (sección 9.5). En sombra hasta `--sombra-hasta`. 24/02 (y 3/03 para las etiquetas a 21 sesiones).
- **`escalera_referencias.py`** — `escalera` (recompensa media con IC del PM, de cada modelo, azar exacto y PM barajado) y `comparar` (vivo frente a recalculado).
- **`replica_investing.py`** — Réplica transparente del resumen técnico de Investing.com: 12 medias (SMA y EMA de 5, 10, 20, 50, 100, 200) y 12 indicadores (RSI 14, STOCH 9,6, STOCHRSI 14, MACD 12,26, ADX 14, Williams %R, CCI 14, ATR 14, Highs/Lows 14, Ultimate Oscillator, ROC, Bull/Bear Power 13) con reglas explícitas en `REGLAS` (deducidas de ejemplos; supuestos a validar); cada grupo r = (compras − ventas)/válidas con los umbrales publicados de TradingView (r > 0,5 Strong Buy; 0,1 < r ≤ 0,5 Buy; |r| ≤ 0,1 Neutral…); resumen con los dos grupos en −2…+2 (≥ 3 Strong Buy, 1–2 Buy, 0 Neutral…). Subcomandos `calcular`, `validar`, `evaluar`.
- **`robustez.py`** — `retraso` (H9), `sin_un_valor`, `repetibilidad` (`--preparar K` con la K de la regla del §7, mínimo 3; `--raiz` al terminar), `fiabilidad`, `estilo` (sección 4.2).

**`agentes/`**

- **`concurso_fuentes.py`** — `concurso` (H7, ContestTrade) y `stops` (TradingGroup) (sección 3.9). Pruebas pareadas por fecha: Diebold-Mariano HAC con HLN, Wilcoxon e intervalo por bootstrap estacionario.
- **`desacuerdo_analistas.py`** — `extraer` (posturas con un LLM; `--simulado` sin API), `revisar` (muestra para etiquetar a mano) y `evaluar` (valor del debate con y sin conflicto). Escribe `desacuerdo_analistas/casos.csv`, que leen muchos scripts.
- **`auditoria_cifras.py`** (807 líneas) — `extraer`, `verificar`, `revisar` (fundamental) y `mercado` (técnico, Trader y PM) (sección 3.8 y 10.7). Escribe `auditoria_cifras/` con `estado.json` (juicio de fidelidad). Limitación: yfinance da cifras actuales, no las publicadas en su día (una reexpresión puede marcar como errónea una cifra correcta entonces).
- **`auditoria_memoria.py`** — `memoria` y `tendencia` (sección 4.3).
- **`experimento_grafico.py`** — `preparar`, `ejecutar` (por defecto el modelo profundo y el esfuerzo fijados para los agentes, sin temperatura; `--simulado`; reanudable) y `evaluar` (H5).
- **`control_anticipacion.py`** — `registro` y `memoria_modelo` (sección 4.5). Fechas de corte con `--cortes "claude-haiku-5-5=2026-06-30,claude-sonnet-5-5=2026-06-30"` (datos de entrenamiento hasta junio de 2026 según Anthropic). Anthropic (ANT) no tiene precios antes del 19/11/2026: no entra en el periodo de control.
- **`regimen.py`** — Panel diario de régimen (tendencia del índice a 63 sesiones ±5 %, volatilidad a 20 frente a las 252 anteriores, amplitud RSP/SPY y medias de tradermonty, bitcoin sobre sus medias de 50 y 200 días, macro mensual) y recompensa, ventaja sobre Hold y acierto por estado. `--solo-panel` para la historia. Con un mes es descriptivo; con menos de 10 sesiones o 20 decisiones en un estado no se interpreta.
- **`humano_en_el_bucle.py`** — Sección 9.6. En sombra hasta `--sombra-hasta`.

**`gobierno/`**

- **`inventario_modelos.py`** — `fichas` y `comprobar` (sección 10.2). Escribe `gobierno/inventario/` y `gobierno/inventario/comprobaciones/AAAA-MM-DD.json`.
- **`seguimiento_modelos.py`** — Semáforo nocturno (sección 10.6). Escribe `gobierno/seguimiento/visible/`, `historial.csv` y `sombra/`. Referencia de la deriva: la prueba en vivo del 28 al 31/12.
- **`parada.py`** — Estado de parada para la noche siguiente (sección 10.6). Escribe `intercambio/parada/lod2/estado.json` y `gobierno/parada/historial.csv`.
- **`sensibilidad_agentes.py`** — `preparar` (escribe `sensibilidad/instrucciones.sh` con las tiradas, `--paralelo 4 --hasta 23:45`; `--n-valores N` para un subconjunto que rota por día) y `evaluar` (sección 10.7). Umbrales en `UMBRALES`; marca `TFG-INJ`.
- **`perturbaciones.py`** — Lanzador de TradingAgents con una perturbación (sección 10.7). Lo diseña la LoD2 y lo ejecuta `tfg-fo` (tiene la clave), con el Python de `venv-ta`, como script.
- **`adecuacion_modelos.py`** — Dictamen de adecuación al uso, inicial y final (sección 10.3). Escribe `gobierno/adecuacion/<fecha>_<momento>/` (dictamen.json, dictamen.csv, informe.md).

### 11.8 `tfg/lod3_auditoria/` — Auditoría interna, tercera línea, usuario `tfg-lod3` (2 archivos)

- **`__init__.py`** — vacío.
- **`auditoria_lod3.py`** (759 líneas) — `cadena`, `verificar`, `accesos`, `cambios`, `supervision`, `informe` (sección 10.9). Escribe `auditoria_lod3/cadena.csv`, manifiestos, `informe_lod3.md` y `publico/cabeza.txt`.

### 11.9 `pruebas/` — pruebas de los controles con fallos sembrados (7 archivos)

Ninguna usa la red. Se ejecutan con el paquete en el camino (`pip install -e .` o `PYTHONPATH=.`).

- **`prueba_estructura.py`** — Reglas R1–R7 de oficinas y líneas en el código (sección 7.3).
- **`pruebas_auditoria_lod3.py`** — VM de juguete, tres noches de cadena, ningún falso positivo y detección de cada manipulación (sección 10.9).
- **`pruebas_conciliacion.py`** — Dos instantáneas sintéticas selladas, una rotura de cada tipo, la conciliación encuentra exactamente esas y detecta una instantánea retocada.
- **`pruebas_estr.py`** — CSV del portal del BCE leído bien; respuestas malas, truncadas o fallos de red no borran el archivo bueno ni rompen la noche; las correcciones sustituyen al dato viejo; cada descarga anotada.
- **`pruebas_limites.py`** — Cada regla de `limites.py` salta en la sesión esperada y no salta cuando no debe; actúa la sesión siguiente; umbral justo en el límite salta (≤); lectura del tamaño de la posición.
- **`pruebas_gobierno.py`** — Comprobaciones de la sección 10.4 y siguientes: temperatura y esfuerzo, topes y raíz de las pruebas, comprobación previa, inventario, seguimiento, parada, sensibilidad (también en un subconjunto rotatorio), calidad, fidelidad, diario solo-añadir, motivo obligatorio, PSI y supervisión de la LoD3.
- **`pruebas_lanzador.py`** (nuevo el 24/12) — El lanzador de los 10 valores: un valor que falla no para a los demás, topes, hora límite, ejecución en paralelo y estado sin secretos.

### 11.10 `maquina_virtual/` — la VM y Azure, usuario root (54 archivos; sustituye a `vm/` el 24/12)

- **`LEEME_MAQUINA_VIRTUAL.md`** — Recursos y coste, horario de las dos ventanas, usuarios, carpetas, secretos, instalación, operación, endurecimiento, prueba en vivo de diciembre, repetibilidad de enero y cierre del periodo.
- **`instalar_vm.sh`** (397 líneas) — Instalación idempotente como root: usuarios de oficina y `tfg-tg`; `/srv/tfg` con carpetas y ACL (también por defecto); código y TradingAgents de root en solo lectura; entornos `venv` (común), `venv-ta` (TradingAgents con `-c entorno/restricciones_ta.txt`) y `venv-bo` (pytr por hash); `/etc/tfg/vm.env`; retira unidades viejas; instala las 28 unidades y activa `tfg-imds`, `tfg-secretos` y `tfg-rutina.timer`; sin sudoers (n8n ya no arranca nada). `--comprobar`: matriz de permisos de 87 casos.
- **`bin/rutina.sh`** (145 líneas) — La rutina: decide la ventana por el reloj de Madrid (noche, mañana o mensual), con una marca por ventana y fecha; arranca cada unidad en su orden, omite (y avisa) lo que empezaría después de las 23:24, 08:24 o 13:20 y deja el estado de cada paso en `intercambio/estado/vm/`. No lanza los agentes después de `TFG_ULTIMO_DIA_AGENTES` (29/01/2027).
- **`bin/ejecutar_agentes.sh`** — Lo lanza `tfg-fo-agentes`: comprueba el usuario y la clave en el entorno, ejecuta `antes_de_ejecutar.py` y, sin parada, el lanzador de los 10 valores. **`bin/bloquear_imds.sh`** — solo root y `tfg-bo` llegan a la identidad de la VM.
- **`secretos.py`** — En cada arranque (root), clave de la API y token de Telegram de Key Vault a `/run/tfg-secretos/` (memoria, 0600). **`azure_rest.py`** — Llamadas mínimas con la identidad de la VM (Key Vault, Blob, Cost Management), sin proxy para el IMDS. **`diario_desde_blob.py`** — Trae el diario del portátil y solo lo acepta si amplía el anterior (normaliza CRLF, BOM y ANSI); si no, lo rechaza y avisa. **`respaldo.py`** — Copia diaria de lo nuevo a Blob (`respaldo`) y espejo de Obsidian (`obsidian`). **`gasto_azure.py`** — Gasto del mes del grupo de recursos, para el aviso de presupuesto.
- **`portatil/diario.py`** — En el portátil: `decision`, `investing`, `subir` y `ver`, con las reglas del estudio (escala del PM, motivo obligatorio, solo añadir). **`portatil/copiar_obsidian.ps1` y `.sh`** — Bajan las notas de Obsidian del Blob a una carpeta de solo lectura.
- **`entorno/`** — `fo.env.ejemplo` (comando del lanzador, `--paralelo 2 --hasta 23:05`; sin claves), `bo.env.ejemplo`, `vm.env.ejemplo` (cuenta de almacenamiento, Key Vault, grupo de recursos) y `restricciones_ta.txt` (las 90 versiones exactas del entorno de TradingAgents).
- **`azure/`** — `crear_recursos.sh` (todo Azure en Cloud Shell: VM, red, IP, Key Vault con RBAC y secretos «pendiente», almacenamiento con versiones, diagnóstico de Key Vault, Logic Apps, rol propio y presupuesto), `cloud-init.yaml` (solo ASCII), `logic_apps.json` (cinco, «Romance Standard Time»), `rol.json` (encender y desasignar), `presupuesto.json` (12 € al mes con avisos) y `politica_versiones.json` (versiones antiguas a los 90 días).
- **`systemd/`** (28 archivos) — `tfg-rutina.timer` (2 minutos después de cada arranque y a las 22:36, a las 07:56 de lunes a viernes y el día 1 a las 09:06; `Persistent=false`) y `tfg-rutina.service`; `tfg-secretos`, `tfg-imds`; por paso: `tfg-vm-diario`, `tfg-bo-tr-estado`, `tfg-tg-sesion@`, `tfg-fo-agentes`, `tfg-fo-referencias`, `tfg-fo-memoria`, `tfg-fo-riesgo`, `tfg-tg-pdf@`, `tfg-tg-avisos@`, `tfg-bo-ledger`, `tfg-bo-fichas`, `tfg-bo-consenso@`, `tfg-bo-estr`, `tfg-bo-libro`, `tfg-bo-tr`, `tfg-bo-conciliacion`, `tfg-fo-limites`, `tfg-mo-motor`, `tfg-mo-cartera-real`, `tfg-mo-backtesting`, `tfg-lod2-comprobar`, `tfg-lod3-cadena`, `tfg-vm-gasto-azure`, `tfg-vm-respaldo`. Cada una con su usuario y su aislamiento (sección 7.5); un fallo no salta los pasos siguientes.
- **`pruebas_maquina_virtual.py`** — Sin Azure: secretos, diario desde el portátil, copia de seguridad, rutina (las 25 unidades que lanza existen) y cloud-init en ASCII.

### 11.11 `trade_republic/` — Trade Republic en solo lectura, usuario `tfg-bo` (7 archivos)

- **`tr_lectura.py`** (955 líneas) — Subcomandos `estado` (caducidad por el atributo de la cookie y por el JWT, la menor; `--proxima HH:MM` y `--json-salida` para el aviso), `instantanea`, `comprobar` (prueba de diseño; debe terminar en «control eficaz en diseño») y `renovar` (solo en el portátil). Salidas: 0 bien, 1 a punto de caducar, 2 caducada o ausente, 3 control de seguridad fallido, 4 error de Trade Republic o de red, 5 configuración. Sin nada del Sistema 1.
- **`renovar_sesion.ps1` y `.sh`** — En el portátil: entorno con pytr, login web (confirmación en la app) y la sesión nueva a Key Vault, sin que el teléfono ni el PIN pasen por ningún archivo.
- **`requirements_tr.txt`** — pytr 0.4.10 por hash y dependencias fijadas. **`LEEME_TRADE_REPUBLIC.md`** — Instalación, sesión de 24 horas, renovación diaria y salidas. **`pruebas_tr_lectura.py`** — Extremo a extremo con los eventos de prueba de pytr (ningún mensaje de escritura al WebSocket, texto malicioso limpio, cookies fuera de las salidas, JWT, aviso y JSON). **`__init__.py`**.

### 11.12 `n8n_telegram/` — PDF y avisos por Telegram, usuario `tfg-tg` (7 archivos)

- **`telegram.py`** — Bot API sin dependencias: texto plano, partido en 4.096 caracteres, reintento con 429, token nunca en una salida.
- **`pdf_diario.py`** — PDF de cada noche (reportlab): una página por valor con la recomendación del PM, tesis, pilares, invalidación, catalizadores y plan del trader; estado de los agentes, de la parada y de la sesión de Trade Republic; la cabeza de la LoD3 al pie y en el texto del mensaje. Se envía una vez por fecha. Nada en sombra.
- **`avisos.py`** — Solo lo nuevo y solo lo que pide actuar: sesión de Trade Republic, valores fallidos o sin empezar, gasto de la API y de Azure, pasos de la rutina fallidos u omitidos, respaldo, diario rechazado, parada. Cada aviso una vez (los diarios, una vez por ventana).
- **`chat_telegram.py`** — Puesta en marcha: identificador del chat y mensaje de prueba. **`LEEME_N8N_TELEGRAM.md`**, **`pruebas_telegram.py`** (servidor falso de la Bot API) y **`__init__.py`**.

### 11.13 `api_key/` — API de Claude, usuario `tfg-fo` (6 archivos)

- **`configuracion_agentes.env`** — La configuración fijada y sellada (sección 10.4). La cargan los agentes después de `/etc/tfg/fo.env`, así que manda.
- **`coste.py`** (422 líneas) — Solo librería estándar. Precio de cada llamada con el modelo que devolvió la API (un modelo sin precio se cobra al más caro); topes antes de cada valor (`presupuesto`, `cabe`, `es_prueba`); `resumen` (gasto para Telegram); `plan-pruebas --mes diciembre|enero` (regla del §7, sección 10.7).
- **`comprobar_clave.py`** — Comprueba la clave y los dos modelos sin enseñarla; `--llamada` hace una llamada mínima por modelo y comprueba que la temperatura da un 400. **`LEEME_API_KEY.md`** — Cómo meter dinero (40 $ y recarga automática), espacio de trabajo con límite de 35 $, topes, regla y estimación de gasto. **`pruebas_api_key.py`** y **`__init__.py`**.

## 12. Operación: Azure, las dos ventanas diarias, Telegram, el diario y Obsidian

El paso a paso completo, con cada orden, está en la guía de infraestructura (Claude Doc «Sistema 2 (TFG): infraestructura, conexiones y operación», puntos 1 a 8) y en los LEEME de cada carpeta. Aquí, lo esencial.

### 12.1 TradingAgents con el parche

```bash
git clone https://github.com/TauricResearch/TradingAgents.git /srv/tfg/tradingagents
cd /srv/tfg/tradingagents && git checkout c4544913a14ed3df5f1ed7b9e8483270ce20682a      # v0.7.1
git apply --3way /srv/tfg/repo/tfg/lod1_front_office/agentes/refuerzo_fundamental.patch     # aplica limpio
python -m pytest -q                                   # 1.447 passed, 1 skipped
git add -A && git commit -m "Refuerzo fundamental, tesis, registro de llamadas y modelos 5.5 (TFG)"
git rev-parse HEAD                                    # anotar en el plan (§1)
```

`instalar_vm.sh` crea `venv-ta` con `pip install -c entorno/restricciones_ta.txt -e /srv/tfg/tradingagents` (las 90 versiones exactas). `SEC_EDGAR_USER_AGENT` («Javier Caletrio <correo>», lo exige la SEC) va en `/etc/tfg/fo.env`.

### 12.2 Montaje (24–27/12/2026)

1. **Apagar el Sistema 1** (Logic Apps desactivadas, VM desasignada o grupo de recursos borrado).
2. **Azure** con la cuenta personal de Javier: tarjeta y paso a pago por uso el primer día (la cuenta gratuita se desactiva a los 30 días). En Cloud Shell, `maquina_virtual/azure/crear_recursos.sh` crea en unos 15 minutos el grupo `rg-tfg-sistema2` (Spain Central): VM Standard_B2ls_v2 con Ubuntu 24.04, disco StandardSSD de 32 GiB, IP Standard estática, identidad del sistema, Key Vault con RBAC (secretos con «pendiente» para que existan los alcances), almacenamiento con contenedores `respaldo`, `obsidian` y `diario` y versiones a 90 días, diagnóstico de Key Vault, las cinco Logic Apps, el rol propio y el presupuesto de 12 €.
3. **Secretos** desde el portátil (`az keyvault secret set`): `anthropic-api-key`, `fred-api-key`, `telegram-token`, `telegram-chat`, `tr-sesion` (con `trade_republic/renovar_sesion.ps1`).
4. **Anthropic** (console.anthropic.com, cuenta personal): 40 $ de crédito, recarga automática de 20 $ por debajo de 10 $, espacio de trabajo `sistema2-tfg` con límite de 35 $ al mes y clave `vm-tfg2` en ese espacio.
5. **Telegram:** bot con @BotFather; `python -m n8n_telegram.chat_telegram` da el identificador del chat.
6. **En la VM**, con `la-tfg2-apagar` desactivada mientras se instala: TradingAgents con el parche (12.1), `sudo maquina_virtual/instalar_vm.sh …`, `/etc/tfg/vm.env`, `bo.env` y `fo.env`, `instalar_vm.sh --comprobar` (87 de 87), `python -m api_key.comprobar_clave --llamada`, `tr_lectura comprobar` («control eficaz en diseño») y una rutina de prueba a mano (PDF en el móvil). Después, `la-tfg2-apagar` activada otra vez.

**Sellar** (como `tfg-lod2`, el 31/12, con el repositorio de la VM): `validacion_lod2.py … --tradingagents /srv/tfg/tradingagents --congelado /srv/tfg/fo/modelos_referencia/congelado`.

### 12.3 Las dos ventanas diarias

Cinco Logic Apps (hora de Madrid, «Romance Standard Time») encienden la VM a las 22:30 (lunes a viernes), a las 07:45 (lunes a viernes) y el día 1 a las 09:00, y la desasignan a las 08:30, a las 23:30 y el día 1 a las 13:30. Dentro, `tfg-rutina.timer` lanza `rutina.sh` 2 minutos después de cada arranque (y a las 22:36, a las 07:56 y a las 09:06 del día 1 por si ya estaba encendida); la ventana se decide por el reloj, con una marca por ventana y fecha.

- **Noche (lunes a viernes, 22:30–23:30):** diario del portátil (`tfg-vm-diario`), sesión de Trade Republic y su aviso (`tfg-bo-tr-estado`, `tfg-tg-sesion@noche`), agentes (`tfg-fo-agentes`: comprobación previa y los 10 valores, dos a la vez, ninguno después de las 23:05), modelos de referencia, memoria en Obsidian y riesgo por operación; después, ledger y fichas de tesis, consenso de Yahoo (con la fecha de los agentes), €STR, libro de carteras y calidad. **Cierre del día a las 23:05**, tras el cierre de Trade Republic (23:00): instantánea de Trade Republic y conciliación; cortacircuitos, motor de riesgo y cartera real en sombra; LoD2 (sello, inventario, seguimiento y parada) y LoD3 (eslabón de la cadena); gasto de Azure, copia de seguridad y avisos.
- **Mañana (lunes a viernes, 07:45–08:30; fecha = la noche laborable anterior):** a las 08:00, **el PDF con las recomendaciones del día por Telegram** (`tfg-tg-pdf@<fecha>`; el del lunes lleva las del viernes) y avisos. Hasta el 30/12/2026 el PDF salía por la noche hacia las 23:12 y el cierre iba por la mañana, de martes a sábado (§11 del plan).
- **Mensual (día 1, 09:00–13:30):** backtesting del VaR y del ES, copia y avisos.
- **Fin del estudio:** los agentes no corren después del 29/01/2027 (`TFG_ULTIMO_DIA_AGENTES`); la noche del 29/01 cierra el último día y su PDF llega el lunes 01/02 a las 08:00; después se desactivan los encendidos de noche y de mañana y queda el mensual.

### 12.4 Telegram

PDF de cada noche (sin nada en sombra; si hay parada, la primera línea lo dice, sin cifras) y avisos que piden actuar: sesión de Trade Republic caducada o que no llega a la mañana, valores que fallaron o no empezaron, gasto de la API al 80 y al 100 %, previsión por encima del tope y «sin saldo», gasto de Azure, un paso de la rutina que falló u omitido, respaldo con fallos, diario rechazado, parada de la LoD2. Texto plano siempre. La cabeza de la LoD3 va al pie del PDF y en el texto del mensaje, guardada así fuera de la VM.

### 12.5 Lo que hace el humano cada día de enero

1. Lee el PDF de Telegram y, si quiere, las notas de Obsidian del portátil (copiadas en solo lectura con `copiar_obsidian.ps1`).
2. **Antes de operar**, anota cada decisión en el portátil: `python -m maquina_virtual.portatil.diario decision NVDA Overweight --pm Buy --accion modifica --motivo "…"` (escala del PM, motivo siempre, nunca cambiar filas) y el resumen de Investing.com (`… diario investing …`), siempre a la misma hora; después, `… diario subir --cuenta <almacenamiento>`. La VM lo trae al empezar la ventana siguiente y lo rechaza si cambió o borró una fila.
3. Renueva la sesión de Trade Republic entre las 08:30 y las 22:00 (`trade_republic/renovar_sesion.ps1`).
4. Opera a mano en Trade Republic.
5. Añade a `tesoreria_btc.csv` cada anuncio de compra de bitcoin de Metaplanet.

### 12.6 Prueba en vivo del 28 al 31 de diciembre y repetibilidad de enero

Con la VM encendida a mano desde las 21:45 y `la-tfg2-apagar` desactivada esas noches, entre las 22:00 y las 23:59: la rutina a su hora y, en carpetas aparte (`/srv/tfg/fo/pruebas_modelo`), las K repeticiones y las perturbaciones que diga la regla del §7 (sección 10.7). El 28/12 por la mañana, `plan-pruebas --mes diciembre`, `robustez.py repetibilidad --preparar K` y `sensibilidad_agentes preparar --n-valores N`; el 31/12, `plan-pruebas --mes enero` y `--preparar K --raiz …/repeticiones_enero`. Al terminar diciembre, como `tfg-lod2`: `robustez repetibilidad --raiz`, `sensibilidad_agentes evaluar`, `auditoria_cifras extraer/verificar/mercado`, `control_anticipacion memoria_modelo` y `registro`, `inventario_modelos fichas` y `adecuacion_modelos --momento inicial`. La memoria de la prueba se borra antes del 1/01.

### 12.7 Cierre del periodo (como `tfg-lod2`, 24/02/2027)

Desde el 27/12/2026, con una sola orden, que comprueba antes el sello y guarda un manifiesto con la huella de cada entrada y salida:

```bash
python -m tfg.lod2_validacion.hipotesis.analisis_final --p-secundarias H5=…,H9=…,H10=… [--csv <instantánea de precios>]
```

Lo que encadena, paso a paso (en `referencias_finsaber`, `--carpeta` y `--estr` van **antes** de `vivo`: son del script, no del subcomando; la orden de abajo los ponía detrás y habría fallado, visto el 27/12):

```bash
D=/srv/tfg/intercambio/diario; B=/srv/tfg/bo; F=/srv/tfg/fo; L=/srv/tfg/lod2
python -m tfg.lod2_validacion.hipotesis.referencias_finsaber --carpeta $L/referencias_finsaber --estr $B/estr/estr.csv vivo \
    --logs $F/.tradingagents/logs --humano $D/diario_decisiones.csv --referencias $F/modelos_referencia/referencias_5niveles_vivo.csv \
    --investing $D/investing.csv --consenso $B/consenso_yahoo/consenso.csv --carteras $B/libro_carteras/resultados
python -m tfg.lod2_validacion.hipotesis.contrastes_principales --senales $L/referencias_finsaber/vivo/senales_puntuadas.csv \
    --carteras $B/libro_carteras/resultados --investing $D/investing.csv --estr $B/estr/estr.csv --carpeta $L/contrastes_principales \
    --nula $L/potencia/nula_calibrada.json --p-secundarias H5=…,H9=…,H10=…
python -m tfg.lod2_validacion.hipotesis.rendimiento_fuentes --senales $L/referencias_finsaber/vivo/senales_puntuadas.csv \
    --carteras $B/libro_carteras/resultados --fichas $B/registro_tesis/fichas.csv --estr $B/estr/estr.csv --carpeta $L/rendimiento_fuentes
python -m tfg.lod2_validacion.agentes.humano_en_el_bucle --humano $D/diario_decisiones.csv \
    --senales $L/referencias_finsaber/vivo/senales_puntuadas.csv --fichas $B/registro_tesis/fichas.csv \
    --carteras $B/libro_carteras/resultados --registro-real /srv/tfg/mo/alerta_cartera_real/registro.csv --estr $B/estr/estr.csv \
    --carpeta $L/humano_en_el_bucle
python -m tfg.lod2_validacion.gobierno.adecuacion_modelos --momento final --lod2 /srv/tfg/lod2 --bo /srv/tfg/bo --mo /srv/tfg/mo
```

La VM está apagada fuera de sus ventanas: el cierre se hace con la VM encendida a mano (y `la-tfg2-apagar` desactivada ese día). Más los exploratorios del apartado 9.5 y el informe final de la LoD3. La revisión por pares recomendaba encadenar el análisis final en **una sola orden** y guardar su salida con su huella antes de redactar: es `analisis_final.py` (sección 14.0 ter).

## 13. Calendario y pasos que quedan, en orden

Hoy es jueves 24/12/2026. La lista detallada, con cada orden, es el punto 8 de la guía de infraestructura.

### Del 24 al 26/12: cuentas y dinero

- [x] Apagar el Sistema 1 (26/12: Azure del CEU, Docker, sesión de Trade Republic y `.pytr` borrados).
- [x] Azure: cuenta personal con tarjeta y pago por uso.
- [x] Anthropic: 40 $ de crédito, recarga automática, espacio `sistema2-tfg` con límite de 35 $ y clave `vm-tfg2` (creada el 27/12, caduca en un año).
- [x] Bot de Telegram creado y probado («TFG SISTEMA MULTIAGENTE»).
- [x] Portátil: Python 3.12, CLI de Azure, entorno con pytr comprobado por su hash.
- [ ] `costes_liquidez.py horquilla` con la bolsa abierta: **el 28/12** (sesión de Nueva York) y en una sesión de Tokio para Metaplanet, porque la VM que las captura se montó el 27/12 (decisión de Javier, sin desviación: el plan no estaba sellado); después, `costes_liquidez.py estimar --hasta 2026-12-31`.

### 27/12: montaje y congelación

- [x] `crear_recursos.sh`, secretos, `instalar_vm.sh`, `--comprobar` (87/87), `comprobar_clave --llamada`, `tr_lectura comprobar`, rutina de prueba con PDF en el móvil, copia de seguridad y diario de prueba (12.2).
- [x] TradingAgents con el parche: 1.447 pruebas y commit anotado.
- [x] Una ejecución de prueba: en el registro de llamadas, `claude-sonnet-5-5` y `claude-haiku-5-5`, esfuerzo low, ninguna temperatura; **coste por análisis medido**.
- [x] `tesoreria_btc.csv`; `limites.py cortacircuitos --historico 2023-01-01` (umbrales fijados, §9 y §11 del plan); instantánea de la amplitud de tradermonty; `modelos_referencia.py calibrar`; `potencia.py` y su tabla del §6 (tres persistencias, I-5); `calendario_macro.py congelar`; libro con libro largo, `backtesting_var.py` y `validacion_lod2.py` → dictamen y sello; `inventario_modelos.py fichas`. `costes_liquidez.py estimar`, tras las horquillas del 28/12.
- [x] Decidir los puntos abiertos de la revisión por pares (14.2): Javier aceptó las recomendaciones el 27/12.

### Del 28 al 31/12: prueba en vivo

- [x] 28/12 por la mañana: `plan-pruebas --mes diciembre` (y `--mes enero` para ver si cabe la rutina; si no, Haiku 5.5 también en el nivel profundo, antes de las pruebas). K y N en el plan: **K = 5 y las cuatro perturbaciones en los 10 valores** (0,080 $ por análisis); la rutina de enero cabe, el nivel profundo sigue en Sonnet 5.5. Repeticiones y sensibilidad preparadas y programadas a las 22:00 de cada noche.
- [ ] Cada noche: la rutina y, entre las 22:00 y las 23:59, las repeticiones y las perturbaciones (12.6). Cada mañana: la rutina sin pasos fallidos y la parada en «no».
- [ ] 28/12: arranca la cadena de la LoD3; comprobar su línea al pie del PDF.
- [x] Anotar la duración real de la sesión de Trade Republic: 24 horas desde que se renueva (28/12, en el §10 del plan).
- [ ] 31/12: `plan-pruebas --mes enero` → K y días de enero en el plan; **dictamen inicial** (`adecuacion_modelos.py --momento inicial`); borrar la memoria de la prueba.

### Aplicación Django (cuando el montaje esté hecho)

- [ ] `django_app/` según `docs/PROMPT_DJANGO_APP.md` (prompt 7 de `docs/EMPIEZA_AQUI.md`). No está sellada ni forma parte del sistema evaluado: nunca retrasa el montaje ni las pruebas.

### 31/12/2026 — Sellado

- [ ] Exportar el plan a PDF; zip del código; SHA-256 de ambos y del commit de TradingAgents; enviarlo **al tutor** y registrar el PDF y su huella con fecha pública en **OpenTimestamps** (elegido el 27/12) — I-7.
- [ ] Anotar en el §1 la versión y los hashes, y la segunda lectura del plan si la hubo (I-8).

### Enero de 2027

- [ ] 01/01 00:00: congelación; memoria vacía; comprobar el sello. La rutina corre también el viernes 1/01 (laborable en la rutina, festivo en las dos bolsas). Festivos: 18/01 en EE. UU.; 11/01 en Japón. 19 sesiones por mercado; 21 días de decisión.
- [ ] Cada día: diario antes de operar, Investing a la misma hora y la sesión de Trade Republic renovada.
- [ ] Los días de prueba que fijó la regla (13, 20 y 27, o los que quepan): repeticiones entre las 22:00 y las 23:59 con `la-tfg2-apagar` desactivada esa noche.
- [ ] Vigilar los avisos y cualquier parada; anotar incidencias (§10 del plan) y desviaciones (§11) **antes** de ver resultados.
- [ ] 01/02 después de las 08:30 (cuando haya llegado el último PDF): desactivar los encendidos de noche y de mañana.

### Febrero y marzo de 2027

- [ ] 01/02: backtesting mensual (ventana de 09:00); informe de la LoD3 con la exportación de Telegram y el registro de Key Vault; publicar el último eslabón de enero; motor `periodo` (fin de la sombra).
- [ ] 23/02: últimas etiquetas de EE. UU.; 24/02: de Japón. Con la VM encendida a mano: instantánea de precios con SHA-256; informe final de la LoD3; `analisis_final.py` (sello, contrastes y **dictamen final**, con manifiesto); exploratorios.
- [ ] 03–04/03: etiquetas a 21 sesiones (tres clases de `rendimiento_fuentes.py`).
- [ ] Desde el 01/02, el día 1 de cada mes: backtesting con historia larga. Decidir después si se borra `rg-tfg-sistema2`.

## 14. Pendientes, incoherencias detectadas y preguntas abiertas

### 14.0 quater Cambios del 28/12/2026 (prompt 5: prueba en vivo)

- **Regla del §7** con el coste medido (0,080 $ por análisis) y 0,80 $ gastados: K = 5 y las cuatro perturbaciones en los 10 valores, cada uno de los cuatro días (8,05 $ por día de prueba; ≈ 33 $ previstos en diciembre). Enero: la rutina cabe (≈ 17 $) y, provisionalmente, K = 5 los días 13, 20 y 27 (se decide el 31/12).
- **Libro sin dos sesiones** (§11 del plan): `libro_carteras.py` ya no falla con menos de dos sesiones desde la primera recomendación (29/12, 2/01 y 5/01); dice «aún no hay dos sesiones», borra el libro corto de otra ejecución y conserva el largo; `limites.py` y el motor diario dicen que no hay nada que medir. Probado en la VM con las cuatro unidades de la mañana. Ahora también corre esos días el control de calidad de los precios.
- **Guiones de las pruebas** (§11): una tirada con un valor fallido ya no corta las siguientes, y las perturbaciones y la guía de la VM toman la memoria de su ruta real (`.tradingagents/memory/trading_memory.md`).
- **Operación de la prueba:** VM encendida sin parar del 27 al 31/12 (decisión de Javier); un temporizador por noche a las 22:00 (`prueba-noche-*`) vuelve a copiar la memoria y lanza las repeticiones y las perturbaciones; `la-tfg2-apagar` se reactiva al terminar las del 31/12. Límites de la API de la cuenta: 13.000 peticiones y 10 millones de tokens de entrada por minuto.
- **Horquillas:** Tokio, 4 capturas de 5 el 28/12 (la de las 01:15, en la apertura, aún sin cotización); Nueva York, de 16:00 a 21:45.

### 14.0 ter Cambios del 27/12/2026 (prompts 3 y 4: montaje y congelación)

Todos antes del sello y anotados en el §11 del plan:

- **Montaje (prompt 3):** Azure en Spain Central (Europa Occidental no acepta suscripciones nuevas y en Europa del Norte Azure no subió la cuota de la familia Bsv2). Cuatro correcciones: `crear_recursos.sh` (dos fallos), `comprobar_clave.py` (la prueba de la temperatura) e `instalar_vm.sh` (escritura en Obsidian). Detalle en la guía de infraestructura (trampas 23 a 28).
- **`tfg/lod1_front_office/limites.py`:** en la calibración histórica, las rentabilidades se alinean con las fechas de la cartera (la resta salía con un día de más y paraba la calibración).
- **`maquina_virtual/systemd/tfg-fo-limites.service`:** los umbrales calibrados (7,8 %, 11,4 %, 13,7 % y 14 %; racha 2).
- **`tfg/lod1_back_office/consenso_yahoo.py`:** fuera una comprobación antigua que rechazaba siempre `--fecha` (la captura de cada mañana fallaba y, sin `consenso.csv`, tampoco arrancaban el libro, el motor ni el backtesting) y columnas de fecha reconocidas con `pd.api.types` (con pandas 3, `np.issubdtype` fallaba con las de texto).
- **`tfg/lod2_validacion/hipotesis/potencia.py`:** tres persistencias (I-5).
- **`tfg/comun/estadistica.py`:** `ic_calibrado` (media ± valor crítico calibrado × error típico HAC); `dm_hac` da exactamente lo mismo que antes (comprobado bit a bit en 6.300 series).
- **`tfg/lod2_validacion/hipotesis/contrastes_principales.py`:** IC calibrado como principal y el del bootstrap como robustez; sensibilidad sin decisiones fallidas (m-6).
- **`tfg/lod2_validacion/hipotesis/analisis_final.py`** (nuevo): el análisis final con una sola orden y manifiesto con huellas.
- **`tfg/lod2_middle_office/costes_liquidez.py`:** `horquilla` solo guarda los valores con su bolsa en sesión regular (Nueva York, 9:30–16:00; Tokio, 9:00–11:30 y 12:30–15:30): fuera de horario, Yahoo da cero o una cotización vieja que sesgaría la mediana, y las capturas del 28/12 se hacen en dos sesiones distintas.
- **`tfg/lod2_validacion/riesgo_y_modelos/validacion_lod2.py`:** en el bloque C, sin `--csv`, el corte recibe el volumen hasta t (la caché de yfinance guarda solo el cierre). C01 fallaba sin que hubiera anticipación.
- **FRED y redes sociales:** clave gratuita de FRED (`fred-api-key`, opcional) para los datos macro del analista de noticias; `maquina_virtual/secretos.py` la pasa a los agentes como `FRED_API_KEY` y, si falta, avisa sin tocar la clave de Claude (con `crear_recursos.sh`, `pruebas_maquina_virtual.py` y el LEEME). StockTwits y Reddit bloquean Azure: el analista de sentimiento usa solo los titulares de Yahoo y lo dice; limitación en el §13 del plan.
- **Versiones:** `yfinance==1.9.0`, `pandas==3.0.5` en `requirements_tr.txt`, `requires-python` 3.12 e `instalar_vm.sh` con `requirements.txt` también en el entorno del Back Office.
- **Plan:** §1 (OpenTimestamps y segunda lectura), §2 (I-1, I-2), §3 (reglas de las carteras), §4 (Investing), §6 (nulas, IC, m-4, I-6 y tabla de MDE), §9 (umbrales fijados), §10 (Investing, consenso y m-6), §11 (filas del 27/12) y §12 (horquillas el 28/12 y OpenTimestamps).
- **Datos congelados en la VM:** `tesoreria_btc.csv` (tres compras de Metaplanet de 2026, de sus avisos oficiales), umbrales, amplitud de tradermonty, congelado de los modelos de referencia, nula calibrada, calendario macro, libro con libro largo, backtesting, inventario de 30 modelos y sello de la validación.

### 14.0 bis Cambios del 26/12/2026 (GitHub, Python 3.12 y prompt 1)

Lo decidido está en la sección 2.18 y en el §11 del plan (fila del 26/12). Cambios respecto al zip del 25/12, todos antes del sello:

- **`maquina_virtual/diario_desde_blob.py`** (sellado): `import pwd` e `import grp` dentro de un `try/except ImportError`. En la VM (Linux) funciona igual; en Windows el módulo se puede importar, que es lo que comprueba la regla R1 de `prueba_estructura.py`.
- **`pruebas/pruebas_gobierno.py`** (sellado): la ruta de la configuración fijada se compara con `as_posix()` (barras normales en cualquier sistema).
- **`requirements.txt`** y **`pyproject.toml`** (sellados): `tabulate==0.9.0` y `tabulate>=0.9`. Lo usa `tfg/lod1_back_office/calidad_datos.py` (`DataFrame.to_markdown`). En un entorno limpio, sin él, el control nocturno de calidad de los datos fallaba, y nadie lo habría visto, porque ese paso de la rutina no para a los demás. El 24/12 pasaba porque el entorno de prueba ya lo tenía.
- **`.gitignore`** (nuevo, no sellado): `.claude/`, `.venv/`, `.venv-tr/` y `*.egg-info/`.
- **Entornos del portátil** con Python 3.12.10: `.venv` (`requirements.txt` y `pip install -e ".[validacion,llm]"`) y `.venv-tr` (pytr 0.4.10 comprobado por su hash y `trade_republic/requirements_tr.txt`), en la raíz del repositorio, donde lo espera `renovar_sesion.ps1`.
- **Documentos:** recuentos (164 archivos, 28 unidades, 74 archivos de infraestructura), GitHub en lugar del zip en la guía (puntos 2.3 y 2.5) y el plan (§1, §3, §7, §11 y §12).

**Rama:** los cambios están en `dev`. La VM tiene que descargar la rama que los tiene (`dev` hasta que se fusione en `main`); con `main` del 26/12 faltaría `tabulate`.

### 14.0 Cambios del 24/12/2026 (infraestructura del Sistema 2)

Lo decidido está en la sección 2.17 y en el §11 del plan (cuatro filas del 24/12). Cambios en el código respecto al zip del 23/12:

- **Carpetas nuevas:** `maquina_virtual/` (sustituye a `vm/`: Azure, 28 unidades, rutina, secretos, diario, respaldo, gasto, portátil), `trade_republic/` (`tr_lectura.py`, su entorno, su LEEME y sus pruebas, que estaban en `tfg/lod1_back_office/`, `requirements_tr.txt`, `docs/` y `pruebas/`; renovación desde el portátil), `n8n_telegram/` (PDF y avisos en Python) y `api_key/` (la configuración fijada, que estaba en `tfg/lod1_front_office/agentes/`, el coste, los topes y la regla del §7).
- **Nuevos en `tfg/` y `pruebas/`:** `tfg/lod1_front_office/ejecutar_universo.py` (lanzador con topes, hora límite y paralelo) y `pruebas/pruebas_lanzador.py`.
- **Modelos:** Sonnet 5.5 y Haiku 5.5 sin temperatura, esfuerzo low, API 2026-10-21; textos de modelos y fechas de corte actualizados en `control_anticipacion`, `auditoria_cifras`, `desacuerdo_analistas`, `auditoria_memoria`, `experimento_grafico` e `inventario_modelos`; reglas de esfuerzo, precios y topes en `gobierno.py`; parche de TradingAgents regenerado (1.447 pruebas).
- **Rutina:** Back Office, Middle Office, LoD2 y LoD3 pasan a la ventana de la mañana con la fecha de la noche anterior (docstrings de esos módulos actualizados); `consenso_yahoo.py --fecha` admite la fecha de los agentes (de 0 a 3 días antes); `auditoria_lod3.py` registra lo nuevo (Telegram, recomendaciones, estados, diarios rechazados) y trata el sudo de un usuario del sistema como hallazgo alto; `validacion_lod2.py` sella también las cuatro carpetas nuevas.
- **Presupuesto (§7):** topes de 4 $ al día la rutina, 10 $ al día las pruebas (que nunca se comen el dinero de la rutina que queda del mes) y 35 $ al mes; `plan-pruebas --mes diciembre|enero` dice K (de 3 a 5), en cuántos valores caben las perturbaciones (rotando por día) y qué días de enero hay repetibilidad; `robustez.py` acepta K ≥ 3 y `sensibilidad_agentes.py preparar --n-valores`. El dictamen del punto 5 con K < 5 queda como mucho en «cumple con limitaciones».

- **25/12:** prompt de la aplicación Django (`docs/PROMPT_DJANGO_APP.md`) y paquete de traspaso a Claude Code (`CLAUDE.md` y `docs/`), sin cambios en el código sellado.

**En el plan (revisión 116):** §3 (configuración, entrega, tesis en curso, separación técnica, LoD3 de mañana), §4 (evidencias sin n8n), §7 (repetibilidad con la regla de presupuesto y los huecos para anotar K y los días antes del sello), §11 (cuatro filas del 24/12), §12 (calendario de diciembre y enero), §13 (limitación «sin temperatura») y §14 (configuración, registro de llamadas, seguimiento de mañana y parada sin n8n).

### 14.1 Cambio hecho el 23/12/2026 al redactar este documento

Al describir la VM se encontraron dos fallos en `vm/instalar_vm.sh`, corregidos en el zip entregado con este documento:

1. **El diario no lo podían leer los agentes (tfg-fo) ni n8n**, en contra de la instrucción de Javier («NO QUITES LOS PERMISOS DE LECTURA DE LOS AGENTES Y DE N8N SOBRE LA CARPETA DEL DIARIO»): las ACL de `/srv/tfg/intercambio/diario` solo daban lectura al Back Office, la LoD2 y la LoD3. Ahora la tienen también `tfg-fo` y n8n (solo lectura; solo escribe el humano). Ningún agente tiene una herramienta que lea archivos, así que el permiso del sistema no lleva el diario a su contexto ni contamina H4. Cuatro comprobaciones nuevas en `--comprobar`.
2. **No se creaba `/srv/tfg/venv-ta`**, el entorno de TradingAgents que usan `fo.env.ejemplo` (`TFG_COMANDO_AGENTES`), `perturbaciones.py` y `sensibilidad_agentes.py`: sin él, la unidad de los agentes fallaría. Ahora se crea desde la copia sellada de `tradingagents/` (instalación editable, así que corre exactamente el código sellado), se comprueba que no tiene pytr y queda de root en solo lectura. Una comprobación nueva.

La matriz de permisos pasa de 56 a 61 casos (`LEEME_VM.md` actualizado).

Además se corrigieron dos textos del código: la ficha de Investing.com en `inventario_modelos.py` citaba H5 y ahora cita H3, y el ejemplo de `--cortes` de `control_anticipacion.py` usa ya las fechas reales de Anthropic (agosto de 2025) en vez de un ejemplo de 2026.

Tras los cambios pasan `prueba_estructura`, `pruebas_auditoria_lod3`, `pruebas_conciliacion`, `pruebas_estr`, `pruebas_limites`, `pruebas_gobierno` y `pruebas_tr_lectura`; `bash -n` del instalador sin errores (no se puede ejecutar fuera de la VM). Archivos cambiados respecto al zip del 22/12: `vm/instalar_vm.sh`, `vm/LEEME_VM.md`, `tfg/lod2_validacion/gobierno/inventario_modelos.py` y `tfg/lod2_validacion/agentes/control_anticipacion.py`.

**En el plan (revisión 111)** se añadió la fila del 23/12/2026 al §11 y se corrigieron incoherencias de hecho: §4 y §13 dicen ya unas 210 decisiones y 19 sesiones con etiqueta por mercado; §5 cita `tfg/comun/etiquetado.py`; §7 dice cinco repeticiones (K = 5), también del 28 al 31/12, y que una repetición nunca sustituye a la decisión oficial (m-7); §9 dice que el motivo es obligatorio también al aprobar; §12 manda el sello al tutor, como el §1. Las decisiones de la revisión por pares (I-1 a I-8) no se han tocado: son de Javier.

### 14.2 Revisión por pares del plan (21/12/2026): estado de cada punto

| Punto | Propuesta | Estado a 27/12 |
|---|---|---|
| I-1 | H1 dice «dirección» y «mejor» pero mide recompensa con prueba bilateral: reformular como «la recompensa media del PM no difiere de la de la referencia», con dirección como complemento | **Hecho (27/12)**: §2 y §6 dicen «no difiere» en recompensa; dirección como complemento |
| I-2 | H2 no está ajustada por riesgo: reformular la pregunta del §2 como «neta de costes» y dejar Sharpe, caída y ES como complementos | **Hecho (27/12)**: §2 y §6, «rentabilidad neta de costes»; Sharpe, caída y ES como complementos |
| I-3 | Escribir en el plan las reglas de Agentes 1/N e Híbrida (Buy y Overweight; reajuste semanal; vigencia de 7 días; solo ratings anteriores; tope 20 %; efectivo si no hay compras) | **Hecho (27/12)**: reglas escritas en el §3 |
| I-4 | Fijar la hora de la rutina del PM y capturar Investing y Yahoo justo antes, hacia las 22:15 de Madrid | **Hecho (27/12)**: Investing entre las 22:00 y las 22:30, hacia las 22:15; el consenso, por la mañana, con la fecha de los agentes (limitación anotada en el §10) |
| I-5 | Calibrar con persistencias del 60, 80 y 95 % y fijar el valor crítico más alto | **Hecho (27/12)**: `potencia.py` con 60, 80 y 95 %; se congela el valor crítico más alto (el del 95 % en todos los contrastes calibrados) |
| I-6 | Escala y emparejamiento del diario | **Hecho (27/12)**: escrito en el §6 |
| I-7 | Sello independiente: al tutor y con fecha pública (OSF u OpenTimestamps) | **Hecho (27/12)**: OpenTimestamps, además del correo al tutor (§1 y §12) |
| I-8 | Segunda lectura humana del plan antes del sellado | **Decidido (27/12)**: segunda lectura del tutor; si no llega antes del 31/12, se anota como limitación |
| m-1 | Actualizar «los 16 scripts» del §1 | Hecho |
| m-2 | Unificar el recuento (200, 190 → 210 decisiones y 19 sesiones por mercado) | Hecho (23/12) |
| m-3 | Nombrar la corrección de la familia secundaria | Hecho (Holm) |
| m-4 | Holm solo sobre las hipótesis que llegan a contrastarse | **Hecho (27/12)**: frase en el §6 |
| m-5 | Clases de las referencias binarias | Superado: ahora son de cinco niveles (H-17) |
| m-6 | Sensibilidad sin días fallidos | **Hecho (27/12)**: `contrastes_principales.py` escribe `sensibilidad_sin_fallidas.csv` (fuera de Holm); §10 del plan |
| m-7 | La repetición nunca sustituye a la decisión oficial | Hecho (23/12, §7) |
| m-8 | MDE y cifras de H3 con precios reales | **Hecho (27/12)**: MDE y tamaño real con precios reales en el §6 |
| m-9 | Fecha de la fila de umbrales del §11 | **Hecho (27/12)**: fila fechada en el §11 |
| m-10 | Sesgo de selección del universo en el §13 | Hecho |
| Recomendable | Intervalos coherentes con la prueba calibrada (efecto ± valor crítico calibrado × EE HAC) | **Hecho (27/12)**: `estadistica.ic_calibrado`; en `contrastes_principales.py` es el IC principal de H1, H2 y H4, y el del bootstrap queda como robustez |
| Recomendable | `requirements.txt` con versiones exactas | **Hecho (27/12)**: `yfinance==1.9.0`; `pandas==3.0.5` también en `requirements_tr.txt`; `requires-python` 3.12; `instalar_vm.sh` instala `requirements.txt` también en el entorno del Back Office (antes acababa con pandas 3.1.2, numpy 2.5.5 y scikit-learn 1.10.0) |
| Recomendable | Análisis final con una sola orden y su salida con huella | **Hecho (27/12)**: `analisis_final.py` (sección 12.7) |
| Opcional | Cobertura de Investing por valor junto a H3; decir en el §2 que el valor del mes está en la estimación y la validación operativa | Pendiente |

### 14.3 Incoherencias y huecos detectados al redactar

Los puntos 1 a 5 de la lista original se corrigieron el 23/12 (sección 14.1): ficha de Investing (H5 → H3), nombre del script en el §5, repeticiones en el §7, recuento de decisiones en el §4 y el §13, y motivo obligatorio en el §9. Quedan estos:

6. **Fecha de corte de los modelos** — *Resuelto el 24/12:* con Haiku 5.5 y Sonnet 5.5, junio de 2026 (`--cortes "claude-haiku-5-5=2026-06-30,claude-sonnet-5-5=2026-06-30"`); citar la fuente en la memoria.
7. **Retirada de los modelos** — *Resuelto el 24/12:* Sonnet 5.5 y Haiku 5.5 no se retiran antes de septiembre y octubre de 2027; las herramientas de la LoD2 de febrero ya no dependen de Opus 4.6.
8. **Sistema 1 en la documentación de Trade Republic** — *Resuelto el 24/12:* el Sistema 1 se apaga; `tr_lectura.py` y su LEEME ya no lo mencionan (una prueba lo comprueba) y la sesión solo sale de Key Vault.
9. **El flujo de n8n no estaba en el repositorio** — *Resuelto el 24/12:* n8n sale del camino crítico; el orden de la rutina está en `rutina.sh` y el PDF (con el pie de la LoD3 y la línea de parada) en `n8n_telegram/pdf_diario.py`, todo sellado.
10. **Obsidian y el diario en el portátil** — *Resuelto el 24/12:* las notas van al contenedor `obsidian` y `copiar_obsidian.ps1` las baja en solo lectura; el diario se escribe en el portátil con `portatil/diario.py`, se sube a `diario` y la VM solo lo acepta si amplía el anterior.
11. **Clave de la LoD2** — *Resuelto el 24/12:* `tfg-secretos` deja la misma clave en `/run/tfg-secretos/lod2.env` para las herramientas de la LoD2; su gasto cuenta en el mismo espacio de trabajo y tope.
12. **Valores por rellenar**: `tesoreria_btc.csv`; tabla de MDE del §6; fila de umbrales de los cortacircuitos; hash del commit y versión del modelo en el §1; K y días de prueba en el §7 (28 y 31/12). Precios y presupuesto ya están (24/12).
13. **Trade Republic real**: nada se ha probado contra la cuenta. La sesión web dura unas 24 horas: se renueva cada día desde el portátil y la VM avisa al empezar cada ventana; con el Sistema 1 apagado ya no hay una segunda sesión. Anotar la duración real del 28 al 31/12.
14. **Sin probar aquí** (no hay Azure ni red en este entorno): `crear_recursos.sh`, las Logic Apps, `instalar_vm.sh` (solo `bash -n`, shellcheck y `--comprobar` en un sistema de prueba), Telegram real, la clave real y `validacion_lod2.py` completo (necesita yfinance y precios). Se prueban el 27/12 (guía, punto 8). *26/12:* `instalar_vm.sh` sí se ha ejecutado entero, con red y TradingAgents parcheado, en un contenedor Ubuntu 24.04 (solo sin systemd, con `--sin-systemd`): 87 de 87 (sección 15).
15. **Diciembre es el mes caro:** las pruebas de los cuatro días llenan casi todo el tope de 35 $ (≈ 32 $ con 0,10 $ por análisis). Si Javier prefiere gastar menos, se pueden pedir menos perturbaciones; sería una desviación del §7 que se anota antes del sello.
16. **Versiones sin fijar (visto el 26/12)**: `yfinance` (≥ 0.2.40) en `requirements.txt`, pandas (≥ 2.2) en `trade_republic/requirements_tr.txt` y `requires-python = ">=3.11"` en `pyproject.toml`, aunque el proyecto usa Python 3.12. La VM instalará las versiones del día del montaje. Si se fijan, tiene que ser antes del sello (con las que queden instaladas en la VM el 27/12) y anotarlo en el §11.

### 14.4 Preguntas para Javier (decidir en Claude Code antes de sellar)

1. ~~¿Se quita la opción A (sesión del Sistema 1)?~~ Resuelto el 24/12: sí.
2. ¿A qué hora se anota Investing (I-4)? La rutina del PM está fijada a las 22:34 de Madrid y el consenso se captura a la mañana siguiente con la fecha de los agentes.
3. ¿Se aceptan las reformulaciones I-1 e I-2 y la calibración con tres persistencias (I-5)?
4. ¿OSF u OpenTimestamps para el sello (I-7)? ¿Quién hace la segunda lectura (I-8)?
5. ~~¿Cómo se sincronizan Obsidian y el diario?~~ Resuelto el 24/12 (Blob y portátil).
6. ~~¿Precios y presupuesto por decisión?~~ Resuelto el 24/12 (0,25 $ por decisión para el semáforo).

---

## 15. Estado de las pruebas a 26/12/2026

El 26/12 (prompt 1) se repitieron en dos sitios, con el commit `2d13625` de `dev`: el portátil de Javier (Windows 11, Python 3.12.10, entornos `.venv` y `.venv-tr`) y un contenedor Ubuntu 24.04 (Python 3.12.3) que reproduce la instalación de la VM con red (`instalar_vm.sh --tradingagents … --humano javier --sin-systemd`) y pasa las pruebas con los entornos que crea el instalador (`/srv/tfg/venv`, `venv-bo` y `venv-ta`).

| Prueba | Portátil (Windows) | Ubuntu 24.04 (como la VM) | Fecha |
|---|---|---|---|
| `pruebas/prueba_estructura.py` (con las carpetas de infraestructura) | Todo correcto | Todo correcto | 26/12 |
| `pruebas/pruebas_auditoria_lod3.py` | Todo correcto | Todo correcto | 26/12 |
| `pruebas/pruebas_conciliacion.py` | Todo correcto | Todo correcto | 26/12 |
| `pruebas/pruebas_estr.py` | Todo correcto | Todo correcto | 26/12 |
| `pruebas/pruebas_limites.py` | 0 fallos | 0 fallos | 26/12 |
| `pruebas/pruebas_gobierno.py` | 0 fallos | 0 fallos | 26/12 |
| `pruebas/pruebas_lanzador.py` | No corre en Windows (usa `fork`) | Todo correcto | 26/12 |
| `api_key/pruebas_api_key.py` (precios, topes, pruebas que no se comen la rutina, regla del §7 de 0,02 a 0,25 $) | Todo correcto | Todo correcto | 26/12 |
| `n8n_telegram/pruebas_telegram.py` (servidor falso de la Bot API) | Todo correcto | Todo correcto | 26/12 |
| `maquina_virtual/pruebas_maquina_virtual.py` | No corre en Windows (`os.getuid`) | Todo correcto | 26/12 |
| `trade_republic/pruebas_tr_lectura.py` (pytr 0.4.10, eventos de prueba de la etiqueta v0.4.10) | Todo correcto salvo los permisos 0600/0700, que Windows no admite | Todo correcto | 26/12 |
| `tr_lectura comprobar --codigo-agentes` (usuario `tfg-bo`) | — | «Control eficaz en diseño» | 26/12 |
| `instalar_vm.sh` (con red, sin systemd) y `--comprobar` | — | 87 de 87; pytr solo en `venv-bo` | 26/12 |
| 28 unidades systemd | — | `systemd-analyze verify` sin avisos; calendarios en hora de Madrid | 26/12 |
| pyflakes, `bash -n` (7 guiones) y shellcheck | — | 0 avisos | 26/12 |
| TradingAgents `c4544913` con el parche | — | Aplica limpio (16 archivos); 1.447 passed, 1 skipped (Bedrock, sin `langchain_aws`) | 26/12 |
| `validacion_lod2.py` (datos de prueba) | «Apto con condiciones», 192 pruebas, 0 fallidas (del 22/12); con precios reales, en la congelación del 27/12 | | 22/12 |
| Azure, Telegram real, la clave real, Trade Republic real | **Sin probar**: el 27/12 | | — |

Cómo ejecutarlas (en Windows, con `PYTHONUTF8=1` para que salgan los ✔ y ✘):

```bash
pip install -r requirements.txt && pip install -e ".[validacion,llm]"
python pruebas/prueba_estructura.py
python pruebas/pruebas_conciliacion.py
python pruebas/pruebas_auditoria_lod3.py
python pruebas/pruebas_estr.py
python pruebas/pruebas_limites.py
python pruebas/pruebas_gobierno.py
python pruebas/pruebas_lanzador.py
python -m api_key.pruebas_api_key
python -m n8n_telegram.pruebas_telegram
python -m maquina_virtual.pruebas_maquina_virtual
/srv/tfg/venv-bo/bin/python -m trade_republic.pruebas_tr_lectura --eventos <pytr>/tests/all_events_test.json   # en el portátil: .venv-tr\Scripts\python, con PYTHONPATH en la raíz del repositorio
python -m tfg.lod2_validacion.riesgo_y_modelos.validacion_lod2 --csv precios
```

## 16. Glosario

- **Front / Middle / Back Office:** quien toma el riesgo (agentes y modelos que recomiendan) / quien lo mide (motor de riesgo) / quien registra y concilia (libro, tesis, Trade Republic).
- **LoD1, LoD2, LoD3:** primera línea (desarrolla y usa), segunda (valida y controla el riesgo), tercera (audita) — modelo de las tres líneas del IIA.
- **PM:** Portfolio Manager de TradingAgents; su rating de cinco niveles es la recomendación evaluada.
- **SS, S, H, B, SB:** Strong Sell, Sell, Hold, Buy, Strong Buy (clases de la etiqueta). Buy = SB, Overweight = B, Hold = H, Underweight = S, Sell = SS.
- **Recompensa de Trading-R1:** puntuación de cada decisión con la matriz asimétrica (un falso alcista cuesta más); −1,5 si no hay rating legible.
- **En sombra:** se calcula cada día pero no se enseña al humano hasta el fin del periodo (`--sombra-hasta`).
- **Sello:** huellas SHA-256 de todo lo validado; cualquier diferencia es una desviación. **Congelado:** modelos de referencia calibrados y guardados con huellas.
- **Libro (único) y libro largo:** las carteras de todas las fuentes con la misma regla, costes y contabilidad; el largo, desde diez años antes, solo con carteras sin LLM ni calibración en la muestra. **Catálogo:** `catalogo.csv`.
- **Ledger de tesis:** estado diario de la tesis en curso de cada valor, que ve el PM.
- **VaR / ES:** valor en riesgo / pérdida esperada en la cola. **FRTB:** revisión fundamental de la cartera de negociación de Basilea (MAR33). **PLA:** prueba de atribución de P&L. **MAR32/MAR33:** capítulos del marco de Basilea sobre backtesting/PLA y ES.
- **Kupiec, Christoffersen, Acerbi-Székely (Z2):** contrastes de cobertura, independencia y backtesting del ES.
- **Diebold-Mariano HAC con HLN:** comparación de pérdidas con varianza robusta a autocorrelación y corrección para muestras pequeñas. **p calibrado:** p frente a la distribución sin efecto en ventanas históricas.
- **Holm / Benjamini-Hochberg:** corrección por pruebas múltiples (error de familia / tasa de falsos descubrimientos).
- **MDE:** efecto mínimo detectable con un 80 % de potencia. **PSI:** índice de estabilidad de la población (deriva).
- **PSR / DSR:** Sharpe probabilístico / deflactado. **PBO:** probabilidad de sobreajuste del backtest. **MCS:** Model Confidence Set. **SPA:** contraste de capacidad predictiva superior.
- **€STR:** tipo a un día sin garantía entre bancos de la zona del euro, publicado por el BCE; tipo libre de riesgo del TFG.
- **Kill functionality / parada:** detener las recomendaciones si el modelo deja de ser el validado.
- **LAP:** propensión a la anticipación (Gao, Jiang y Yan). **mNAV:** valor de mercado entre el valor de los bitcoins en tesorería. **RPO:** obligaciones de ejecución pendientes.
- **Key Vault / IMDS:** almacén de secretos de Azure / servicio de metadatos que da tokens a la identidad de la VM.
- **pytr:** librería no oficial para la API privada de Trade Republic.
- **Sistema 1 / Sistema 2:** el sistema anterior de Javier (fuera del estudio, apagado desde el 24/12) / el sistema evaluado (TradingAgents).
- **Ventana:** cada encendido de la VM (noche 22:30–23:30, mañana 07:45–08:30, mensual el día 1 de 09:00 a 13:30). **Rutina:** `rutina.sh`, que lanza las unidades de la ventana en su orden.
- **Esfuerzo (effort):** cuánto razona el modelo antes de contestar (low, medium, high); en Haiku 5.5 y Sonnet 5.5, la única palanca, porque no admiten temperatura.
- **Topes:** límites duros de gasto de la API en el lanzador (4 $ al día la rutina, 10 $ al día las pruebas, 35 $ al mes) y en el espacio de trabajo de Anthropic (35 $ al mes). **Regla del §7:** `plan-pruebas`, qué pruebas caben.
- **Logic App:** flujo programado de Azure que enciende o desasigna la VM a su hora.
