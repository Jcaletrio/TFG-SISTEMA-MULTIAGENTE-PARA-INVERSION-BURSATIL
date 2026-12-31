# Refuerzo del agente fundamental y tesis del Portfolio Manager (TradingAgents v0.7.1)

Este parche se aplica sobre TradingAgents v0.7.1 y lo prepara para el estudio en vivo del 1 al 31 de enero de 2027. Con él, las 1.412 pruebas de TradingAgents siguen pasando y se añaden 36 nuevas (1.448 en total, que pasan; aparte, una se salta si no está instalado `langchain_aws`). Comprobado el 24/12/2026 sobre el commit `c4544913` (etiqueta v0.7.1) con langchain-anthropic 1.9.3 y anthropic 2.25.0, y de nuevo el 31/12/2026 en la VM tras añadir el precio objetivo obligatorio (1.448 pasan).

## Qué cambia

1. **Tres herramientas nuevas para el agente fundamental.** El código hace todas las cuentas y el modelo solo las interpreta. Todas trabajan a fecha de análisis.
   - `get_fundamental_metrics`: calcula estas métricas a partir de lo presentado a la SEC hasta la fecha de análisis (US GAAP y también NIIF de los 40-F, como Quantum eMotion):
     - crecimiento interanual del trimestre;
     - ingresos y caja libre de los últimos 12 meses (año fiscal + acumulado − acumulado del año anterior);
     - márgenes;
     - caja más inversiones a corto plazo;
     - meses de caja (*runway*);
     - dilución de acciones en un año;
     - obligaciones de ejecución pendientes (RPO, clave en Oracle);
     - valoración con el cierre de ese día, convirtiendo divisas si hace falta.

     Si una empresa no tiene datos en EDGAR (Metaplanet, o Anthropic antes de su primer 10-Q con XBRL), usa los estados de Yahoo, pero solo en las ejecuciones del mismo día. Para fechas pasadas los retiene, porque Yahoo no fecha cuándo se publicó cada estado.
   - `get_earnings_events`: para los resultados pasados da el BPA esperado, el publicado, la sorpresa y la reacción del precio en la sesión correcta (antes de la apertura o después del cierre). También dice cuánto se mueve el valor el día de resultados frente a un día normal. En vivo añade la próxima fecha de resultados y si cae dentro de 5 o de 15 sesiones.
   - `get_bitcoin_treasury`: para Metaplanet da los bitcoins por acción, su cambio a 30 y 90 días y el mNAV, a partir de un CSV con fechas que mantienes tú (más abajo).
2. **Nuevas instrucciones para el agente fundamental**:
   - empezar por esas herramientas y citar sus cifras sin recalcularlas;
   - en empresas con tesorería en bitcoin, usar bitcoins por acción y mNAV (el perfil de Yahoo puede seguir describiendo Metaplanet como empresa hotelera);
   - separar lo que puede mover el valor en unas 15 sesiones de su valor a largo plazo;
   - cerrar con una «Fundamental thesis»: pilares, qué los invalidaría y el próximo catalizador.
3. **Decisión del Portfolio Manager con campos de tesis**: `horizon_sessions`, `thesis_pillars`, `invalidation_conditions`, `catalysts` y `conviction`. Se guardan en el log. Si alguno sale mal escrito, se anula solo ese campo, no la decisión.
   - **Precio objetivo siempre** (desde el 31/12/2026, decisión de Javier, §11 del plan): el esquema JSON que se envía a la API exige `price_target` como un número, y el prompt lo pide «al final del horizonte, también para Hold, Underweight o Sell». Así cada decisión del PM lleva su precio objetivo. El modelo de Python lo sigue admitiendo vacío: un valor que no sea un número anula solo ese campo, como en TradingAgents.
   - **Idioma**: con `TRADINGAGENTS_OUTPUT_LANGUAGE="Spanish (Spain)"` (configuración fijada desde el 31/12/2026) los agentes escriben en español de España. TradingAgents deja en inglés las líneas que lee el programa (`**Rating**:` y `FINAL TRANSACTION PROPOSAL:`), y los títulos de los campos los escribe su código.
4. **Registro completo de cada llamada al modelo** (`tradingagents/registro_llamadas.py`). Si defines `TRADINGAGENTS_CALL_LOG_DIR`, cada ejecución deja un archivo JSONL en `<carpeta>/<fecha>/<valor>_<hora UTC>.jsonl` con:
   - una línea `run` con los ajustes de la ejecución (`run_settings`, ahora con temperatura, máximo de tokens, reintentos y esfuerzo);
   - por cada llamada, una línea `start` (nodo del grafo, mensajes completos que recibe el modelo y parámetros sin claves) y una línea `end` (modelo que dice la API, motivo de parada, tokens, texto, llamadas a herramientas y segundos), o una línea `error`;
   - una línea `summary` al final (llamadas, errores, tokens, modelos y rating).

   Los analistas corren en paralelo, así que el registro escribe con un candado. Nunca para una ejecución: si falla al escribir, la ejecución sigue. Un archivo sin línea `summary` es una ejecución cortada. Antes de este parche, el log de TradingAgents guardaba los informes, no lo que se mandó al modelo ni lo que respondió.
5. **Versión de la API de Anthropic** (`TRADINGAGENTS_ANTHROPIC_API_VERSION`, `run_settings` la registra). El SDK actual envía por defecto la versión 2026-10-21, que rechaza cualquier temperatura. El TFG fija esa misma versión (2026-10-21) y no fija temperatura, porque Claude Haiku 5.5 y Claude Sonnet 5.5 no la admiten con ninguna versión.
7. **Esfuerzo de razonamiento en Claude Haiku 5.5** (`anthropic_client.py`). TradingAgents 0.7.1 solo pasaba `effort` a Opus 4.5+, Sonnet 4.6+ y Fable; Haiku 5.5 también lo admite (por defecto, medio), así que sin este cambio el nivel rápido iría con esfuerzo medio aunque la configuración fije bajo. Haiku 4.5 y anteriores siguen sin recibirlo.
8. **Salida estructurada nativa** (`anthropic_client.py`). Por defecto, langchain-anthropic pide la salida estructurada como una herramienta y la fuerza con `tool_choice`, pero solo en los modelos que aceptan forzarla; Claude Sonnet 5.5 no la acepta. Entonces el modelo puede contestar en texto, el analizador falla y `structured.py` pasa a texto libre: el Portfolio Manager perdería los campos de tesis. El parche usa por defecto `output_config.format` (esquema JSON), que funciona en Haiku 5.5 y en Sonnet 5.5, con razonamiento o sin él. Si una llamada pide otro método, se respeta.
9. **Catálogo de modelos**: añade `claude-haiku-5-5` y `claude-sonnet-5-5`, para que TradingAgents no avise de «modelo desconocido» en cada ejecución.
6. **Tesis en curso** (opcional): si defines `TRADINGAGENTS_THESIS_LEDGER_PATH`, el Portfolio Manager ve el estado de su tesis abierta a cierre de la sesión anterior: rentabilidad, stop u objetivo tocados y condiciones cumplidas. Si no lo defines, nada cambia.

## Cómo aplicarlo en la máquina virtual de Azure

```bash
cd ~/TradingAgents                      # tu copia, en v0.7.1
git status                              # guarda antes tus cambios propios
git apply --3way /srv/tfg/repo/tfg/lod1_front_office/agentes/refuerzo_fundamental.patch
pip install -e ".[dev]"
python -m pytest -q                     # deben pasar todas
git add -A && git commit -m "Refuerzo fundamental y tesis (TFG, enero 2027)"
git rev-parse HEAD                      # anota este hash en el TFG: es la versión congelada
```

En el `.env`:

```bash
SEC_EDGAR_USER_AGENT="Javier Caletrio tu_correo@dominio.com"   # la SEC pide nombre y correo reales
TRADINGAGENTS_THESIS_LEDGER_PATH=/home/<usuario>/.tradingagents/thesis_ledger.jsonl
TRADINGAGENTS_BITCOIN_TREASURY_CSV=/home/<usuario>/.tradingagents/tesoreria_btc.csv
```

El modelo, el esfuerzo y el resto de ajustes que se validan no van en el `.env`: están en `api_key/configuracion_agentes.env`, sellados por la LoD2. La unidad `tfg-fo-agentes` lo carga después de `fo.env`, así que lo que fija gana. Los agentes usan `claude-sonnet-5-5` en el nivel profundo (Research Manager, Portfolio Manager) y `claude-haiku-5-5` en el rápido (analistas, investigadores, trader, debate de riesgo), por coste: con el tope de 50 € al mes entre la API y la máquina virtual, Opus no cabe. Ninguno de los dos admite temperatura, así que no se fija; el ruido de muestreo se controla fijando el esfuerzo (`low`) y se mide con la prueba de repetibilidad (`robustez.py`). `antes_de_ejecutar.py` no lanza los agentes si la configuración no cumple estas reglas, y la LoD2 comprueba cada mañana, en el registro de llamadas, qué modelo contestó cada llamada.

## Tesorería de Metaplanet (`tesoreria_btc.csv`)

Lleva las columnas `ticker,date,btc_holdings,shares_outstanding,source`. Añade una fila por cada anuncio de compra de bitcoin de Metaplanet (en TDnet o en su web de relación con inversores). Usa la fecha del anuncio, el total de bitcoins que indica y, si lo da, el número de acciones ordinarias:

```
ticker,date,btc_holdings,shares_outstanding,source
3350.T,AAAA-MM-DD,<total BTC>,<acciones>,<enlace al anuncio>
```

La herramienta solo usa anuncios con fecha igual o anterior a la del análisis. Te dejo la plantilla vacía a propósito: copia las cifras de los anuncios, no de terceros.

## Rutina diaria (del 1 al 31 de enero, solo días laborables)

La rutina completa, con el usuario de la VM que ejecuta cada paso, está en `maquina_virtual/LEEME_MAQUINA_VIRTUAL.md`. La lanza un temporizador de systemd (no n8n). Lo que toca a los agentes:

1. Ventana de noche (22:30–23:30, lunes a viernes): `tfg.lod1_front_office.ejecutar_universo` analiza los 10 valores con la fecha del día, dos a la vez (usuario `tfg-fo`), y deja la recomendación de cada uno en `intercambio/recomendaciones/<fecha>/`. A las 23:10 deja de empezar valores nuevos para terminar antes del apagado.
2. Cierre del día, esa misma noche después de los agentes: el Back Office (usuario `tfg-bo`, unidad `tfg-bo-ledger`) amplía el ledger
   `python -m tfg.lod1_back_office.registro_tesis ledger --logs /srv/tfg/fo/.tradingagents/logs --salida /srv/tfg/bo/ledger/thesis_ledger.jsonl`,
   así que el estado de las tesis queda listo para la noche siguiente, y las notas de tesis en Obsidian
   (`registro_tesis fichas`).
3. El PDF de Telegram de la noche lleva una sola línea al pie: la cabeza de la cadena de huellas de la auditoría (LoD3),
   que ancla fuera de la VM los registros hasta esa mañana. No lleva ninguna cifra de rendimiento ni de riesgo.

Que el Portfolio Manager y tú veáis la tesis en curso forma parte del sistema evaluado. Por eso tiene que estar activo desde el 1 de enero y sin cambios durante todo el mes.
