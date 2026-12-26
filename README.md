# TFG-SISTEMA-MULTIAGENTE-PARA-INVERSION-BURSATIL

Scripts del Sistema 2 (el del TFG; nuevo e independiente del Sistema 1) para el estudio en vivo del 1 al 31 de enero
de 2027, organizados como en una entidad financiera: cada carpeta de `tfg/` es una oficina en una línea de defensa
(modelo de las tres líneas del IIA, 2020), con su propio usuario en la VM, y la infraestructura va en cuatro carpetas
propias: **máquina virtual, Trade Republic, Telegram y API**. Los agentes (TradingAgents) nunca operan: emiten
recomendaciones, el humano decide y ejecuta en Trade Republic, y Trade Republic se lee en solo lectura.

## Mapa

| Carpeta | Oficina · línea | Usuario en la VM | Scripts |
|---|---|---|---|
| `tfg/comun/` | común (biblioteca, sellada) | — | `universo.py`, `etiquetado.py` (Trading-R1), `escala.py` (ratings y diario), `registro.py` (logs de TradingAgents), `precios.py`, `estadistica.py` (todos los contrastes), `rendimiento.py` (todas las métricas de rendimiento), `estrategias.py` (FINSABER), `libro.py` (nombres y lectura del libro de carteras), `gobierno.py` (configuración fijada de los agentes, registro de llamadas, parada y llamadas al modelo de la LoD2), `presentacion.py` |
| `tfg/lod1_front_office/` | Front Office · LoD1 | `tfg-fo` | `ejecutar_universo.py` (los 10 valores con tope de gasto y hora límite), `fuentes.py` (ratings de cada fuente en una escala), `carteras.py` (la regla única: 1/N y mínima varianza), `modelos_referencia.py` (calibrar, emitir y exportar), `limites.py` (cortacircuitos y riesgo por operación, en sombra), `memoria_a_obsidian.py`, `antes_de_ejecutar.py` (configuración fijada y parada antes de lanzar los agentes); `agentes/` (parche de TradingAgents, sus notas y `tesoreria_btc.csv`) |
| `tfg/lod1_back_office/` | Back Office · LoD1 | `tfg-bo` | `registro_tesis.py`, `libro_carteras.py`, `conciliacion_back_office.py`, `consenso_yahoo.py`, `calendario_macro.py`, `estr_bce.py` (€STR del BCE), `calidad_datos.py` (calidad diaria de los precios); `plantillas/` (diario de decisiones e Investing) |
| `tfg/lod2_middle_office/` | Middle Office (riesgo) · LoD2 | `tfg-mo` | `motor_riesgo.py`, `backtesting_var.py`, `alerta_cartera_real.py`, `costes_liquidez.py`, `atribucion_factores.py` |
| `tfg/lod2_validacion/riesgo_y_modelos/` | Validación independiente · LoD2 | `tfg-lod2` | `validacion_lod2.py` (dictamen y sello), `validar_skill_riesgo.py` |
| `tfg/lod2_validacion/hipotesis/` | Validación independiente · LoD2 | `tfg-lod2` | `potencia.py`, `contrastes_principales.py`, `referencias_finsaber.py`, `rendimiento_fuentes.py`, `escalera_referencias.py`, `replica_investing.py`, `robustez.py` |
| `tfg/lod2_validacion/gobierno/` | Validación independiente · LoD2 | `tfg-lod2` | `inventario_modelos.py` (inventario y fichas), `seguimiento_modelos.py` (semáforo nocturno), `parada.py` (parada de las recomendaciones), `sensibilidad_agentes.py` y `perturbaciones.py` (perturbaciones e inyección de instrucciones), `adecuacion_modelos.py` (dictamen de adecuación al uso) |
| `tfg/lod2_validacion/agentes/` | Validación independiente · LoD2 | `tfg-lod2` | `concurso_fuentes.py`, `desacuerdo_analistas.py`, `auditoria_cifras.py`, `auditoria_memoria.py`, `experimento_grafico.py`, `control_anticipacion.py`, `regimen.py`, `humano_en_el_bucle.py` |
| `tfg/lod3_auditoria/` | Auditoría interna · LoD3 | `tfg-lod3` | `auditoria_lod3.py` (cadena de huellas, verificación, accesos, cambios, informe) |
| `pruebas/` | validación de los controles | — | `prueba_estructura.py`, `pruebas_conciliacion.py`, `pruebas_estr.py`, `pruebas_auditoria_lod3.py`, `pruebas_limites.py`, `pruebas_gobierno.py`, `pruebas_lanzador.py` |
| **`maquina_virtual/`** | infraestructura | root | `azure/` (crear todo en Azure, cloud-init, Logic Apps del horario, rol, presupuesto), `instalar_vm.sh`, `systemd/` (rutina de las dos ventanas y una unidad por paso), `bin/` (`rutina.sh`, `ejecutar_agentes.sh`, `bloquear_imds.sh`), `secretos.py`, `diario_desde_blob.py`, `respaldo.py`, `gasto_azure.py`, `portatil/` (diario y Obsidian en tu portátil), `entorno/`, `LEEME_MAQUINA_VIRTUAL.md` |
| **`trade_republic/`** | Back Office · LoD1 | `tfg-bo` | `tr_lectura.py` (solo lectura, caducidad de la sesión por el JWT, renovación desde el portátil), `renovar_sesion.ps1` y `.sh`, `pruebas_tr_lectura.py`, `requirements_tr.txt`, `LEEME_TRADE_REPUBLIC.md` |
| **`n8n_telegram/`** | mensajería | `tfg-tg` | `telegram.py`, `pdf_diario.py` (recomendaciones, sin nada en sombra), `avisos.py` (solo lo nuevo), `chat_telegram.py`, `pruebas_telegram.py`, `LEEME_N8N_TELEGRAM.md` (n8n ya no lanza nada: opción B) |
| **`api_key/`** | Front Office · LoD1 | `tfg-fo` | `configuracion_agentes.env` (Sonnet 5.5 y Haiku 5.5, sin temperatura, esfuerzo bajo, precios y topes), `coste.py` (una sola forma de calcular el coste), `comprobar_clave.py`, `pruebas_api_key.py`, `LEEME_API_KEY.md` (cómo meter dinero y cuánto) |

Cada script empieza con la misma cabecera: **Oficina · Línea · Propietario · Cuándo corre · Lee · Escribe**.

## Una sola forma de construir y medir las carteras

El Back Office (`libro_carteras.py`) lleva una cartera por cada fuente de ratings y regla, con la misma construcción,
los mismos costes y la misma contabilidad: agentes (Agentes (1/N) e Híbrida), humano, Investing, consenso de Yahoo, los
cinco modelos de referencia, las siete reglas de FINSABER, Siempre Overweight y Siempre Hold, cada una con 1/N y con
mínima varianza, más 1/N comprar y mantener (la referencia de H2) y el índice. Escribe `catalogo.csv`, y todos los
demás leen el libro con `tfg.comun.libro`: el motor de riesgo mide los cuatro planos (cola, sensibilidades, estrés y
backtesting) de cada cartera, `backtesting_var.py` contrasta el P&L hipotético y el real, la atribución, los contrastes
de H2, los costes y FINSABER usan las mismas carteras, y la cartera real se mide con la misma función
(`motor_riesgo.medir_cartera`). Las carteras sin LLM ni calibración dentro de la muestra tienen además un libro largo
desde diez años antes del inicio. Nada es propio de enero: las ventanas son móviles, la sombra acaba en
`--sombra-hasta` y el backtesting con historia larga corre el día 1 de cada mes.

## Una sola forma de medir el rendimiento

Todas las métricas de rendimiento están en `tfg.comun.rendimiento` y todos los contrastes en `tfg.comun.estadistica`;
ningún script tiene las suyas. Las mismas reglas para todo: tipo libre de riesgo, el €STR medio del periodo (`estr.csv`, que el
Back Office descarga cada día del BCE con `estr_bce.py`, o `--rf`); rentabilidad anualizada solo con 63 sesiones o más y Calmar con 756; un solo remuestreo, el bootstrap
estacionario con la longitud de bloque de Politis y White; Holm en las familias del plan y Benjamini-Hochberg en las
exploratorias. `referencias_finsaber.py vivo` escribe la tabla única de señales puntuadas (PM, humano, Investing,
consenso, modelos, reglas de FINSABER y constantes), y de ella y del libro salen `contrastes_principales.py` (familia
principal y secundaria, con H6 y los complementos de H1 y H2), `rendimiento_fuentes.py` (clasificación en cinco niveles
y en tres clases a 1, 5 y 21 sesiones, probabilidades, predicción numérica, IC, carteras, operaciones, Model Confidence
Set, SPA, Sharpe deflactado y PBO) y `humano_en_el_bucle.py` (seguimiento, valor añadido y sesgo de automatización). La
réplica histórica de FINSABER conserva la convención del artículo (3 % y anualizar siempre). El bloque F de
`validacion_lod2.py` contrasta cada métrica y cada contraste con scikit-learn, statsmodels, arch y casos publicados.

Gobierno y riesgo de modelo (plan, apartado 14): cada modelo, agentes incluidos, tiene una ficha en el inventario y un
dictamen de adecuación al uso con la misma plantilla y la misma lista de nueve puntos. Los agentes corren con una
configuración fijada y sellada (`api_key/configuracion_agentes.env`: Claude Sonnet 5.5 en el nivel profundo y Haiku 5.5
en el rápido, por coste; sin temperatura, que no admiten, y con el esfuerzo de razonamiento fijado en bajo) y cada
llamada al modelo queda registrada entera, con el modelo que contestó. Cada mañana la LoD2 compara lo que corrió con la
ficha, sigue los indicadores con semáforo y, si el modelo deja de ser el validado, para las recomendaciones de esa
noche; los fallos operativos no paran. El gasto tiene topes duros (4 $ al día la rutina, 10 $ al día las pruebas de
la LoD2, que nunca se comen el dinero de la rutina, y 35 $ al mes todo junto) y una sola forma de calcularlo
(`api_key/coste.py`), que también dice qué pruebas caben (`plan-pruebas --mes diciembre|enero`).

## Reglas de dependencia (las comprueba `pruebas/prueba_estructura.py`)

- `comun` no usa nada del resto.
- La primera línea (Front Office y Back Office) nunca importa código de la segunda ni de la tercera.
- El Middle Office usa la primera línea y `comun`; la validación puede leer todo menos la auditoría.
- La auditoría no importa nada del paquete: sus comprobaciones no dependen del código que audita.
- pytr solo existe en `trade_republic/tr_lectura.py`, en un entorno aparte, y ningún módulo usa sus métodos de órdenes.
- `n8n_telegram` no importa nada del resto (nada en sombra puede llegar al móvil); `api_key` tampoco (solo la librería
  estándar); `maquina_virtual` solo se usa a sí mismo; `trade_republic` solo usa `tfg.comun`.

## Flujo de cada día (la VM solo está encendida en dos ventanas; el sistema sigue igual después de enero)

```
Noche (L–V, 22:30–23:30)   diario del portátil → sesión de Trade Republic → TradingAgents, 10 valores (FO)
                           → modelos de referencia, memoria en Obsidian, riesgo por operación (FO, en sombra)
                           → PDF de Telegram con la cabeza de la LoD3 al pie → avisos
Durante el día             el humano lee el PDF, decide, anota su diario en el portátil y lo sube; opera a mano
Mañana (M–S, 07:30–08:30)  diario → ledger y fichas de tesis, consenso, €STR, libro de todas las carteras (BO)
                           → Trade Republic y conciliación (BO) → cortacircuitos (FO) y motor de riesgo (MO), en sombra
                           → sello, inventario, seguimiento y parada (LoD2) → cadena de huellas (LoD3)
                           → gasto de Azure, copia de seguridad y espejo de Obsidian → avisos
Día 1 (09:00–13:30)        backtesting del VaR y del ES con historia larga (MO, en sombra)
```

Las ventanas las abre y cierra Azure (Logic Apps) y dentro de la VM las lanza un temporizador de systemd
(`maquina_virtual/bin/rutina.sh`); n8n ya no forma parte del camino crítico.

En enero el humano solo ve el PDF de Telegram, las notas de Obsidian y lo que anota de Investing. El riesgo, los
límites, las alertas y los modelos de referencia se calculan en sombra y no se abren hasta febrero (H4).

## Instalación y uso

```bash
pip install -r requirements.txt && pip install -e .       # entorno común
python -m tfg.lod1_back_office.libro_carteras --registro ~/.tradingagents/memory/trading_memory.md --humano diario_decisiones.csv \
       --investing investing.csv --consenso consenso_yahoo/consenso.csv --referencias referencias_5niveles_vivo.csv --indice ^GSPC --moneda-base EUR
python -m tfg.lod2_middle_office.motor_riesgo diario --carteras libro_carteras/resultados
python -m tfg.lod2_middle_office.backtesting_var --carteras libro_carteras/resultados
python -m tfg.lod2_validacion.riesgo_y_modelos.validacion_lod2 --csv precios --carteras libro_carteras/resultados
python -m tfg.lod3_auditoria.auditoria_lod3 --help
```

En Azure, todo se crea con `maquina_virtual/azure/crear_recursos.sh` (Cloud Shell) y en la VM con
`sudo maquina_virtual/instalar_vm.sh`; está explicado en `maquina_virtual/LEEME_MAQUINA_VIRTUAL.md` y, paso a paso, en
la guía de infraestructura del Sistema 2.

## Pruebas

```bash
export PYTHONPATH=$PWD
python pruebas/prueba_estructura.py           # reglas de oficinas, líneas y carpetas de infraestructura en el código
python pruebas/pruebas_conciliacion.py        # conciliación con roturas sembradas (C0–C6, C3b y C3c)
python pruebas/pruebas_auditoria_lod3.py      # auditoría con manipulaciones sembradas
python pruebas/pruebas_estr.py                # descarga del €STR sin red (respuestas buenas, truncadas y fallos)
python pruebas/pruebas_limites.py             # límites con incumplimientos sembrados
python pruebas/pruebas_gobierno.py            # modelos sin temperatura, parada, inventario, seguimiento, sensibilidad, diario y LoD3
python pruebas/pruebas_lanzador.py            # lanzador de los 10 valores: aislamiento, topes, hora límite, paralelo
python -m api_key.pruebas_api_key             # coste de la API y topes
python -m n8n_telegram.pruebas_telegram       # Telegram, PDF y avisos con un servidor falso
python -m maquina_virtual.pruebas_maquina_virtual   # secretos, diario, respaldo y rutina sin Azure
/srv/tfg/venv-bo/bin/python -m trade_republic.pruebas_tr_lectura --eventos <pytr>/tests/all_events_test.json
python -m tfg.lod2_validacion.riesgo_y_modelos.validacion_lod2 --csv precios       # validación del motor y sello
sudo maquina_virtual/instalar_vm.sh --comprobar --humano javier                    # matriz de permisos (87 casos)
```

## Sello

La validación (LoD2) sella con SHA-256 todo `tfg/`, `pruebas/`, `maquina_virtual/`, `trade_republic/`,
`n8n_telegram/`, `api_key/`, `pyproject.toml` y `requirements.txt`, el congelado de los modelos de referencia y el commit
y el diff de TradingAgents. Cualquier cambio después del sello es una desviación del plan (apartado 11): lo detectan la
comprobación diaria del sello y la auditoría (LoD3).
