# Diario de decisiones del humano (plantilla)

Lo rellena el humano cada día de enero de 2027, **antes de operar** en Trade Republic. Lo leen
`tfg.comun.escala.leer_humano` (H4, referencias, robustez, atribución) y la conciliación del Back Office
(`conciliacion_back_office.py`, controles C3, C3b y C3c). Copia `diario_decisiones.csv` fuera del repositorio
(el repositorio está sellado) y añade una fila por valor y día en que decidas algo.

| Columna | Obligatoria | Valores | Para qué |
|---|---|---|---|
| fecha | sí | AAAA-MM-DD (hora de Madrid) | día de la decisión |
| hora | no, pero recomendada | HH:MM (Madrid) | C3 comprueba que la decisión es anterior a la ejecución dentro del mismo día |
| valor | sí | ticker del universo (ANT, AMD, QBTS, INTC, IONQ, 3350.T, NFLX, NVDA, ORCL, QNC) | |
| decision | sí | Buy, Overweight, Hold, Underweight, Sell (la escala del PM) | tu decisión; cualquier otra palabra se rechaza |
| rating_pm | no | la misma escala | rating del Portfolio Manager que tenías delante (PDF de Telegram) |
| accion | sí, cuando hay propuesta del PM | aprueba, modifica, rechaza | qué hiciste con la propuesta del PM: la misma clase, otra clase, o no seguirla |
| motivo | sí, con cualquier acción | texto libre, sin comas o entre comillas | por qué decides así, también cuando apruebas: es la prueba de que revisaste la propuesta (C3c, gravedad media si falta) |

**El diario solo se amplía.** No borres ni cambies filas: para corregir una, añade otra con el mismo `fecha` y
`valor` y la corrección; cuenta la última. La auditoría (LoD3) encadena cada noche la huella del diario y comprueba que
las filas de ayer siguen igual; también avisa de los días con muchas aprobaciones a la misma hora y con el mismo motivo
(aprobación en bloque) y de las filas añadidas días después de su fecha (diario rellenado a posteriori).

Reglas que se comprueban:

- `accion = aprueba` exige `decision` igual a `rating_pm`; si no, el diario se rechaza.
- `accion = modifica` con la misma clase que el PM da un aviso.
- C3b (con `--casos` o `--logs`): el `rating_pm` anotado tiene que ser el que registró el PM para ese valor y ese día;
  si no, gravedad media (anotaste otro día u otro valor).
- Una decisión anotada después de ejecutar es gravedad alta en C3 (sesgo de anticipación).
- C3c: cada fila con `accion` lleva `motivo` (gravedad media si falta).

Ejemplos: `2027-01-07,18:40,NVDA,Overweight,Buy,modifica,prefiero menos peso hasta resultados` y
`2027-01-07,18:42,ORCL,Hold,Hold,aprueba,sin catalizador hasta resultados; la tesis no ha cambiado`

## Resumen técnico de Investing.com (`investing.csv`)

En la misma carpeta (`/srv/tfg/intercambio/diario/` en la VM) anotas cada día el resumen técnico de Investing.com, con
la plantilla `investing.csv`: `fecha,valor,horizonte,senal` (horizonte `diario`; señal Strong Buy, Buy, Neutral, Sell
o Strong Sell). Lo usan H3 y el libro de carteras del Back Office, que lleva con él las carteras «Investing · 1/N» e
«Investing · mín. var.» con la misma regla que las de los agentes.

## Tipo libre de riesgo (€STR): no se anota

El €STR, el tipo libre de riesgo del TFG, no lo rellenas tú: el Back Office lo descarga cada noche del portal de datos
del BCE (`tfg/lod1_back_office/estr_bce.py`, en `/srv/tfg/bo/estr/estr.csv`).
