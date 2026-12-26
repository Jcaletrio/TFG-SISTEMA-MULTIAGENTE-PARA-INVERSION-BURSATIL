# API de Claude del Sistema 2: clave, modelos, coste y topes

| Archivo | Qué hace |
|---|---|
| `configuracion_agentes.env` | ajustes fijados y sellados de los agentes: modelos, esfuerzo, sin temperatura, versión de la API, tokens, registro de llamadas, precios y topes de gasto |
| `coste.py` | una sola forma de calcular el coste para todo el sistema: precio de cada llamada, gasto del día y del mes, topes duros del lanzador, resumen para Telegram y regla de las repeticiones |
| `comprobar_clave.py` | comprueba la clave y los dos modelos sin enseñar la clave; con `--llamada`, una llamada mínima a cada uno y la prueba de que la temperatura se rechaza |
| `pruebas_api_key.py` | pruebas sin red de `coste.py` y de la configuración |

## 1. Modelos (decisión del 24/12/2026: manda el coste)

| Nivel | Modelo | Precio (entrada / salida, $ por millón de tokens) | Lo usan |
|---|---|---|---|
| rápido | `claude-haiku-5-5` | 0,10 / 0,50 (0,50 / 2,50 la petición entera si la entrada pasa de 100.000 tokens) | los cuatro analistas, los investigadores, el Trader y el debate de riesgo |
| profundo | `claude-sonnet-5-5` | 2 / 10 | el Research Manager y el Portfolio Manager |

- **Sin temperatura.** Los dos modelos rechazan `temperature`, `top_p` y `top_k` con un error 400. El ruido de muestreo que
  queda se mide con la prueba de repetibilidad (`robustez.py`) y es una limitación declarada del estudio.
- **Esfuerzo fijado en `low`.** Los dos razonan siempre (en Sonnet 5.5 no se puede apagar). Por defecto lo harían con
  esfuerzo medio (Haiku) y alto (Sonnet); bajo gasta menos tokens de salida, que es lo que más cuesta.
- **Versión de la API 2026-10-21**, la del SDK fijado (anthropic 2.25.0).
- **Salida estructurada nativa**: el parche de TradingAgents usa `output_config.format` para que el Portfolio Manager
  no pierda los campos de tesis con Sonnet 5.5 (que no acepta forzar una herramienta).
- **Corte de entrenamiento**: junio de 2026 en los dos, antes del periodo en vivo (enero de 2027): los modelos no pueden
  «recordar» lo que pasó en enero. Retirada: no antes del 07/10/2027 (Haiku 5.5) y del 28/09/2027 (Sonnet 5.5).

Cambiar de modelo, de esfuerzo o de precio es una desviación del plan (apartado 11) y obliga a revalidar.

## 2. Cuánto cuesta y los topes

- `coste.py` suma el coste de cada llamada con el modelo que devolvió la API y los tokens del registro de llamadas
  (la salida incluye el razonamiento). Un modelo sin precio se cobra al más caro, nunca a cero.
- **Tres topes duros** (dólares, sin IVA). Antes de empezar cada valor, el lanzador suma lo gastado y lo previsto para
  los valores en curso (media de las 20 últimas ejecuciones × 1,25 cada uno); si el siguiente no cabe, no se empieza y
  se avisa por Telegram. Un valor empezado nunca se corta a mitad.
  - **Diario de la rutina, 4 $** (`TFG_TOPE_DIARIO_USD`): los 10 valores cuestan entre 1 y 1,7 $; acota lo que un
    fallo puede gastar en una noche.
  - **Diario de las pruebas de la LoD2, 10 $** (`TFG_TOPE_DIARIO_PRUEBAS_USD`): repeticiones y perturbaciones, que
    escriben su registro de llamadas dentro de `TFG_RAIZ_PRUEBAS` (`/srv/tfg/fo/pruebas_modelo`). Además, **una
    prueba nunca empieza si dejaría sin dinero a la rutina que queda del mes** (los valores de hoy que la rutina no ha
    empezado y los días laborables que faltan, al coste medio).
  - **Mensual, 35 $** (`TFG_TOPE_MENSUAL_USD`): todo junto. El espacio de trabajo de la consola tiene el mismo límite.
- **Cuentas de los 50 € al mes** (euro a 1,07 $ el 24/12/2026): 35 $ × 1,21 de IVA / 1,07 ≈ 39,6 € de API más ≈ 9,6 € de
  Azure con IVA ≈ 49,2 €. Aguanta hasta un euro a 1,05 $.
- **Regla de las pruebas (plan, §7)**, `python -m api_key.coste plan-pruebas --mes diciembre|enero`, con el coste
  medio medido. Primero la rutina del mes; lo que sobra del tope del mes, para las pruebas, sin pasar del tope diario
  de las pruebas y dejando el margen que el lanzador necesita: lo que dice es lo que el lanzador dejará correr.
  - **Diciembre** (el 28/12 por la mañana, con el coste del 27/12 y lo ya gastado en diciembre): rutina del 28 al 31 y,
    esos cuatro días, K repeticiones (de 3 a 5) y las cuatro perturbaciones; si no caben en todos los valores, en
    cuántos (rotan cada día, para que pasen todos).
  - **Enero** (el 31/12, con el coste de los cuatro días de prueba): rutina de 21 días; repetibilidad, sin
    perturbaciones, los miércoles 13, 20 y 27 si caben K ≥ 3 cada día; si no, el 13 y el 27; si no, el 20; si no,
    ninguno (la repetibilidad queda en la de diciembre).
  - Si ni la rutina de enero cabe (más de ≈ 0,164 $ por análisis), el nivel profundo pasa a `claude-haiku-5-5` antes
    de las pruebas de diciembre, que tienen que hacerse con la configuración que se sellará.

  | Coste por análisis | Diciembre (cada uno de los 4 días) | Enero | API en diciembre |
  | --- | --- | --- | --- |
  | 0,06 $ | K = 5 y las 4 perturbaciones | K = 5 los días 13, 20 y 27 | ≈ 24 $ |
  | 0,08 $ | K = 5 y las 4 perturbaciones | K = 5 los días 13, 20 y 27 | ≈ 32 $ |
  | 0,10 $ | K = 3 y las 4 perturbaciones | K = 4 los días 13, 20 y 27 | ≈ 32 $ |
  | 0,12 $ | K = 3; perturbaciones en 8 de 10 valores | K = 3 los días 13 y 27 | ≈ 35 $ |
  | 0,15 $ | K = 3; perturbaciones en 4 de 10 valores | sin repeticiones | ≈ 34 $ |
  | > 0,164 $ | — | la rutina no cabe: el nivel profundo pasa a Haiku 5.5 | — |

## 3. Meter dinero en la cuenta de Anthropic (tu cuenta personal)

La API es de prepago: sin saldo, cada llamada falla. Pasos, en console.anthropic.com con tu cuenta personal:

1. **Settings → Billing**: añade una tarjeta y pulsa **Buy credits**. **Compra 40 $** (si tu cuenta es de particular en
   España, se te cobrará además el IVA). Cubre las pruebas del 28 al 31 de diciembre y el arranque de enero, y deja la
   cuenta con historial de pago, lo que ayuda a salir del nivel de evaluación (límites de velocidad más bajos) en el
   que puede empezar una organización nueva.
2. **Recarga automática** (Billing → Auto reload): **cuando el saldo baje de 10 $, recarga 20 $**. Así ninguna noche de
   enero se queda sin analizar por falta de saldo. La recarga no puede hacerte gastar más de la cuenta: el gasto lo
   limitan los topes del punto siguiente.
3. **Espacio de trabajo propio** (Settings → Workspaces → Create): `sistema2-tfg`, con **límite de gasto mensual de
   35 $** (el mismo tope que el lanzador: es la última barrera si algo fallara en el código).
4. **Clave nueva** dentro de ese espacio (Settings → API keys → Create key, espacio `sistema2-tfg`, nombre
   `vm-tfg2`). Cópiala una sola vez y guárdala en Key Vault desde tu portátil (no la pegues en ningún chat ni archivo):

   ```powershell
   az keyvault secret set --vault-name <kv-tfg2-xxxxxx> -n anthropic-api-key --value "<pega aquí la clave>"
   ```

   La VM la leerá en su próximo arranque (`tfg-secretos`), solo en memoria. Las claves del Sistema 1, si las hay, no
   se reutilizan: el Sistema 2 tiene la suya.
5. Comprueba la clave en la VM con `comprobar_clave.py --llamada` (orden en su cabecera; cuesta menos de 2 céntimos).

**Cuánto gastarás** (estimación; el coste real se mide el 28/12): unas 25 llamadas a Haiku por valor y día (unos
15.000 tokens de entrada y 1.500 de salida cada una, ≈ 0,06 $) y 2 a Sonnet (unos 20.000 y 2.000, ≈ 0,12 $): entre
0,10 $ y 0,20 $ por valor y día, es decir, entre 21 $ y 42 $ para los 210 análisis de enero. El punto de corte es
≈ 0,164 $ por ejecución (35 $ entre los 210 análisis y el margen de los dos últimos): si la medición del 27/12 sale por
encima, la rutina no cabe en el tope y, por la regla del §7, el nivel profundo pasa a `claude-haiku-5-5` antes de las
pruebas de diciembre (con Haiku en los dos niveles, ≈ 0,07 $ por valor y día, ≈ 15 $ al mes). Diciembre es el mes caro:
las pruebas de los cuatro días llenan casi todo el tope (≈ 32 $ con 0,10 $ por análisis); enero, entre 21 $ y 34 $.
Con 40 $ de compra y la recarga automática de 20 $, el saldo no se acaba ninguna noche.

## 4. Seguridad

- La clave nunca está en el repositorio, ni en un archivo del disco de la VM, ni en el contexto de ningún agente: está
  en Key Vault, la VM la copia en memoria al arrancar (`/run/tfg-secretos/fo.env`, de root, 0600) y systemd la pasa
  solo al proceso de los agentes. `instalar_vm.sh` avisa si encuentra una clave escrita en `/etc/tfg/fo.env`.
- Rotar la clave: crea una nueva en la consola, cámbiala en Key Vault y borra la vieja; la VM usa la nueva en su
  próxima ventana.
- Si recibes el aviso «SIN SALDO»: recarga en Billing; esa noche se perdieron los valores que no se analizaron (queda
  anotado y es una desviación).
