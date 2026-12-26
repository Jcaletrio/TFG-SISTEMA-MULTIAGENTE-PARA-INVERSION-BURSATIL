# Revisión por pares del plan pre-registrado (enero de 2027)

21 dic 2026 · @Javier Caletrio

## 1. Resumen y valoración general

**Borrador de trabajo.** Revisión hecha por Claude, a petición del autor, del «Plan pre-registrado del estudio en vivo (enero de 2027)» en su versión del 21/12/2026. Se ha seguido el esquema de la skill peer-review de K-Dense: alcance, mapa del estudio, métodos y estadística por orden, multiplicidad e interpretación. No se ha ejecutado ninguno de sus scripts. **Conflicto de intereses:** el revisor redactó buena parte del plan y de los scripts, así que esta revisión no es independiente. La sección 7 propone una segunda revisión humana.

**Mapa del estudio.**

| Elemento | Plan |
| --- | --- |
| Pregunta | Si un sistema multiagente con decisión humana final aporta frente a reglas simples, modelos estadísticos, Investing.com y el criterio humano |
| Diseño | Estudio prospectivo en vivo, sin asignación aleatoria, con comparadores emparejados por valor y día |
| Unidad | Decisión valor-día (unas 210); inferencia sobre la media diaria entre valores (19 sesiones por mercado) |
| Comparadores | SMA 10/20, ARIMA(5,1,0), 1/N comprar y mantener, resumen técnico de Investing, diario humano |
| Resultados | Recompensa de Trading-R1 (etiqueta a 3, 7 y 15 sesiones), rentabilidad diaria en euros, kappa ponderada |
| Calendario | Decisiones del 1 al 31 de enero; etiquetas completas el 24 de febrero |
| Afirmaciones previstas | Estimaciones con intervalo; contraste con Holm; «no concluyente» si no se rechaza |

**Valoración.** Es un plan sólido para un TFG. Fija hipótesis, pruebas, corrección múltiple y reglas de datos antes de ver los datos. Congela sistema y código con huellas, controla el sesgo de anticipación en varias capas y reconoce de entrada que un mes no tiene potencia. Los puntos débiles no están en la ejecución, sino en la definición de algunas hipótesis:

- Dos hipótesis dicen algo distinto de lo que mide su estadístico.
- Las reglas de la cartera de los agentes no están escritas en el plan.
- No se fija a qué hora decide el PM frente a cuándo se captura Investing.
- La calibración de los contrastes depende de un supuesto sobre la persistencia del PM.
- El sello temporal todavía no es independiente.

Todo se puede corregir antes del 31 de diciembre.

## 2. Problemas importantes que conviene resolver antes del sellado

**I-1. H1 dice «dirección» y «mejor», pero mide recompensa con una prueba bilateral.** La nula de H1a y H1b habla de acertar la dirección mejor que la referencia. El estadístico, en cambio, es la diferencia de recompensa de Trading-R1, que premia también acertar la intensidad de la clase y castiga más un falso alcista. Además, la prueba es bilateral para una afirmación de un solo sentido. *Propuesta:* «la recompensa media del PM no difiere de la de la referencia», bilateral, con el acierto de dirección (Pesaran-Timmermann y McNemar) como complemento, como ya prevé el apartado 6.

**I-2. H2 no está ajustada por riesgo, aunque la pregunta lo diga.** El apartado 2 pregunta si la cartera supera a comprar y mantener «ajustada por riesgo y neta de costes», pero H2 contrasta la diferencia de rentabilidad diaria media, sin ajuste. Un contraste de Sharpe con 19 días no tendría potencia. *Propuesta:* reformular la pregunta («neta de costes») y dejar Sharpe, caída máxima y ES como complementos.

**I-3. Las reglas de la cartera «Agentes 1/N» no están en el plan.** Existen en cartera\_hibrida.py, pero el plan no las escribe:

- qué ratings cuentan como compra (Buy y Overweight);
- el reajuste semanal, el último día de la semana;
- una vigencia de 7 días naturales;
- solo se usan recomendaciones de días anteriores (se opera al cierre siguiente, como las etiquetas);
- un tope del 20 % por valor;
- efectivo si no hay ninguna compra.

Cualquiera de esas reglas cambia H2. Lo mismo pasa con la cartera «Híbrida» de H6. *Propuesta:* añadir esas reglas al apartado 6 o a uno nuevo.

**I-4. No se fija la hora de decisión ni su alineación con Investing.** El plan no dice a qué hora corre la rutina del PM ni con qué cierre decide. Investing.com y el consenso de Yahoo se capturan antes del cierre europeo. Si el PM corre después del cierre de Nueva York (el registro de tesis se actualiza después de las 22:30), en H3 las dos fuentes no ven la misma información. *Propuesta:* fijar la hora de la rutina y capturar Investing y Yahoo justo antes, hacia las 22:15 (Madrid), cuando ya están cerrados el día de Tokio y el de Nueva York.

**I-5. La calibración depende de un supuesto sobre el PM.** El p calibrado de H1, H2 y H4 sale de un PM simulado que repite su clase con un 80 % de probabilidad. Si el PM real es más persistente, sus diferencias diarias están más autocorrelacionadas y el valor crítico calibrado se queda corto. *Propuesta:* calibrar también con persistencia del 60 % y del 95 % y fijar el valor crítico más alto de los tres.

**I-6. El diario humano no tiene escala ni regla de emparejamiento.** H4 compara la clase humana con la del PM, pero el plan no dice:

- cómo se convierten comprar, vender o mantener en cinco clases;
- si un día sin anotación cuenta como Hold;
- qué se hace con las operaciones sobre valores fuera del universo.

*Propuesta:* el diario anota, antes de operar, una clase de cinco niveles por valor y día. Un valor sin anotación ese día no entra en H4.

**I-7. El sello temporal aún no es independiente.** El apartado 1 dice que el correo va al tutor; el 12, «a uno mismo o al tutor». Un correo a uno mismo no prueba nada ante terceros. *Propuesta:* enviarlo al tutor y, además, registrar el PDF y su SHA-256 en un servicio con fecha pública, por ejemplo un pre-registro embargado en OSF Registries o un sello de OpenTimestamps.

**I-8. Esta revisión no basta como segunda línea.** El revisor participó en el diseño. *Propuesta:* que el tutor o un compañero lea el plan antes del sellado, con esta lista como guía, y que conste en el apartado 1.

## 3. Problemas menores y aclaraciones

- **m-1. Código de evaluación desactualizado (apartado 1).** Dice «los 16 scripts»; ahora son más. Mejor: «todos los scripts del zip de enero, con su lista y su SHA-256 en el sello».
- **m-2. Recuento de decisiones.** El apartado 4 dice «unas 200» y el 13, «190». Con decisiones todos los días laborables, incluidos los festivos de una sola bolsa, salen 21 × 10 = 210 decisiones y 19 sesiones con etiqueta por mercado. Conviene unificarlo.
- **m-3. Corrección de la familia secundaria.** «Con su propia corrección»: decir cuál (Holm al 5 %).
- **m-4. Holm con hipótesis descriptivas.** Aclarar que Holm se aplica solo a las hipótesis que llegan a contrastarse (si H4 queda descriptiva, Holm se hace sobre cuatro), que es lo que hace contrastes\_principales.py.
- **m-5. Clases de las referencias binarias.** SMA y ARIMA solo dicen «dentro» o «fuera», y los scripts las convierten en Buy y Sell, no en Strong Buy y Strong Sell. La elección cambia su recompensa media. Conviene fijarla en el plan, justificarla (es la conversión neutra) y añadir la otra como sensibilidad.
- **m-6. Ejecuciones fallidas.** Valen −1,5 en H1 y H4, lo que mezcla fiabilidad operativa con calidad de decisión. Se puede mantener como regla principal, pero conviene añadir como sensibilidad el resultado sin los días fallidos.
- **m-7. Repeticiones del 13, 20 y 27.** Dejar escrito que la decisión oficial es la de la rutina diaria y que una repetición nunca la sustituye.
- **m-8. Tabla de efectos mínimos y cifras de H3.** Los MDE están pendientes y las cifras del 14 al 33 % de H3 salen de precios de prueba. Hay que sustituirlas por las de precios reales antes de sellar.
- **m-9. Fila de umbrales del apartado 11.** No tiene fecha; se rellena al calibrar los cortacircuitos.
- **m-10. Sesgo de selección del universo.** Los diez valores se eligieron en diciembre de 2026, después de grandes movimientos (computación cuántica, salida a bolsa de Anthropic, bitcoin). Conviene decirlo en el apartado 13, junto a la generalización.

## 4. Estadística, potencia y reproducibilidad

Se sigue el orden de la guía: cantidad objetivo, diseño y unidad, tamaño, datos que faltan, ajuste entre análisis y diseño, multiplicidad, efectos con su incertidumbre e interpretación.

- **Cantidad objetivo.** Está clara en H1 y H4 (diferencia de recompensa por decisión, promediada por día), en H2 (diferencia de rentabilidad diaria) y en H3 (kappa). Con los cambios I-1 e I-2, las hipótesis dirán lo mismo que sus estadísticos.
- **Diseño y unidad.** La media diaria entre valores es una buena unidad. Pero las etiquetas miran hasta 15 sesiones hacia delante, así que 19 días contienen muy poca información independiente: poco más de un horizonte completo sin solapar. Calibrar el estadístico con ventanas históricas es la respuesta correcta.
- **Tamaño.** Los MDE están pendientes. Con precios de prueba, potencia.py da en H1 entre 0,6 y 0,9 puntos de recompensa por decisión, como acertar la clase exacta en un 40–70 % más de decisiones, y en H2 en torno al 1,4 % diario. Si los datos reales dan cifras parecidas, el estudio no tiene potencia para H1, H2 ni H4. Conviene decir en el apartado 2 que el valor del mes está en la estimación con su intervalo y en la validación operativa, no en el contraste.
- **Datos que faltan.** Bien cubiertos: ejecuciones fallidas, días sin captura y festivos.
- **Análisis y diseño.** Diebold-Mariano con HAC y corrección HLN, calibrado: adecuado. La permutación de H3 supone que los valores son intercambiables. Conserva la distribución de cada serie, pero si Investing apenas cubre un valor (Metaplanet), ese valor pesa poco: conviene informar la cobertura por valor.
- **Multiplicidad.** Holm sobre la familia principal y familia secundaria aparte: correcto, con m-3 y m-4.
- **Efectos e intervalos: el intervalo no casa con la prueba.** Los intervalos del 95 % salen de un bootstrap por bloques circulares de unas 3 sesiones. potencia.py ha mostrado que con 19 sesiones y etiquetas solapadas la varianza se infravalora (por eso se calibró la prueba), y el mismo problema hace los intervalos demasiado estrechos. Un intervalo podría no incluir el cero mientras la prueba calibrada no rechaza. *Propuesta:* intervalo = efecto ± valor crítico calibrado × error típico HAC, coherente con la prueba.
- **Interpretación.** «No concluyente» está bien. Conviene poner al lado de cada hipótesis no rechazada su MDE.
- **Reproducibilidad.** Semillas fijadas en los scripts, instantánea de precios con huella y sello del código con las versiones de Python, numpy, pandas y scipy. Faltan las versiones de yfinance, statsmodels y arch, y las del entorno de TradingAgents. *Propuesta:* un requirements.txt con versiones exactas dentro del sello.

## 5. Sesgos y validez

**Validez interna.** El control del sesgo de anticipación es el punto fuerte del plan:

- datos fundamentales con fecha de presentación;
- etiquetas que solo usan precios posteriores a la entrada;
- entrada al cierre siguiente a la decisión;
- carteras que solo usan recomendaciones de días anteriores;
- motor de riesgo comprobado con archivos cortados en cada fecha;
- periodo posterior al conocimiento del modelo, con control\_anticipacion.py.

Quedan cuatro riesgos:

- **Desfase de información entre fuentes (I-4).**
- **Grados de libertad del investigador.** El autor opera el sistema, es el humano de H4 y hace el análisis. El sellado lo mitiga. Conviene añadir que el análisis final se ejecuta con una sola orden (un script que encadena los demás) y que su salida se guarda tal cual, con su huella, antes de redactar.
- **El humano no decide a ciegas.** Ve el PDF del PM antes de decidir, así que H4 mide «humano con el PM delante» frente al PM. Es la pregunta correcta, pero conviene decirlo así.
- **Autopreferencia con Anthropic.** Está bien tratada con el análisis sin ANT.

**Validez de constructo.** La recompensa de Trading-R1 mide calidad de decisión con dos rasgos que conviene explicar al presentar los resultados:

- las clases son relativas a la historia de cada valor (Strong Buy es el 15 % superior de su propia señal);
- la matriz es asimétrica (un falso alcista cuesta más).

H3 y el consenso miden acuerdo, no acierto, como ya dice el plan.

**Validez externa.** Un mes, diez valores de tecnología, computación cuántica y bitcoin, y una sola versión del modelo: el plan lo declara. Hay que añadir el sesgo de selección del universo (m-10).

**Validez ecológica.** Ejecución en LS Exchange frente a los cierres de la bolsa principal, horquillas no publicadas y horarios distintos entre Tokio y Nueva York: los tres están en el apartado 13 y tienen su análisis de sensibilidad.

## 6. Lista de comprobación de un pre-registro

Elementos habituales de una plantilla de pre-registro (como la de OSF), comprobados contra el plan. Es una lista de cobertura, no una nota de calidad.

| Elemento | Estado | Dónde o qué falta |
| --- | --- | --- |
| Hipótesis | Parcial | Apartado 6; H1 y H2 deben decir lo mismo que su estadístico (I-1, I-2) |
| Diseño y comparadores | Sí | Apartados 2 a 4 |
| Tamaño y justificación | Pendiente | Tabla de MDE del apartado 6, a completar con precios reales (m-8) |
| Variables y su construcción | Parcial | Etiquetas en el apartado 5; faltan las reglas de las carteras (I-3) y la escala del diario humano (I-6) |
| Momento de la medida | Parcial | Falta la hora de decisión y de las capturas (I-4) |
| Modelo estadístico | Sí | Apartado 6, con prueba calibrada; falta la sensibilidad a la persistencia (I-5) |
| Criterio de inferencia | Sí | Holm al 5 %; aclarar m-3 y m-4 |
| Exclusiones y datos que faltan | Sí | Apartado 10 |
| Intervalos | Parcial | Deben ser coherentes con la prueba calibrada (apartado 4 de esta revisión) |
| Análisis exploratorios separados | Sí | Apartado 7, con p sin corregir y etiquetados |
| Desviaciones | Sí | Apartado 11 |
| Sello independiente | No | I-7 |
| Código y datos con huella | Sí | Sello de validacion\_lod2.py e instantánea de precios |
| Entorno reproducible | Parcial | Faltan versiones de algunas librerías (apartado 4 de esta revisión) |
| Revisión independiente | No | I-8 |

## 7. Cambios recomendados, por prioridad

**Antes del sellado (31/12/2026)**

1. Reformular H1 y H2 para que digan lo que miden sus estadísticos (I-1, I-2).
2. Escribir en el plan las reglas de las carteras «Agentes 1/N» e «Híbrida» (I-3).
3. Fijar la hora de la rutina del PM y capturar Investing y Yahoo justo antes, hacia las 22:15 (I-4).
4. Calibrar con persistencias del 60, 80 y 95 % y fijar el valor crítico más alto (I-5).
5. Definir la escala y el emparejamiento del diario humano (I-6).
6. Enviar el sello al tutor y registrarlo con fecha pública, en OSF o OpenTimestamps (I-7).
7. Completar los MDE y las cifras de H3 con precios reales (m-8).
8. Pedir al tutor o a un compañero una segunda lectura, que conste en el apartado 1 (I-8).

**Recomendables**

- Intervalos coherentes con la prueba calibrada (apartado 4).
- requirements.txt con versiones exactas dentro del sello.
- Análisis final con una sola orden y su salida guardada con huella.
- Sensibilidad sin días fallidos (m-6) y con las referencias en Strong Buy y Strong Sell (m-5).
- Unificar el recuento de decisiones, nombrar la corrección de la familia secundaria y aclarar Holm con hipótesis descriptivas (m-2, m-3, m-4).
- Actualizar el apartado 1 (m-1) y añadir el sesgo de selección del universo al apartado 13 (m-10).

**Opcionales**

- Escribir en el apartado 2 que el valor del mes está en la estimación y en la validación operativa más que en el contraste.
- Informar la cobertura de Investing por valor junto a H3.

*Este borrador no decide nada. El autor y su tutor deciden qué cambios aceptar.*
