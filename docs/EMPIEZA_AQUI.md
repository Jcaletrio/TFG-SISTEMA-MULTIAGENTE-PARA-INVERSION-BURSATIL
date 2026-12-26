# Empieza aquí: el TFG en Claude Code (Visual Studio Code)

Paquete de traspaso del 25/12/2026. Con lo que hay en esta carpeta, Claude Code tiene todo el contexto del TFG y puede
seguir donde lo dejamos en el chat.

## Qué hay en el paquete

| Archivo | Qué es |
| --- | --- |
| `TFG_sistema_multiagente.zip` | El repositorio completo: código, pruebas, las cuatro carpetas de infraestructura y, dentro, `CLAUDE.md` y `docs/` con todos los documentos de abajo |
| `CLAUDE.md` | Instrucciones que Claude Code lee solo al abrir la carpeta: qué leer y las reglas que no se rompen |
| `docs/CONTEXTO_TFG.md` | Contexto completo del TFG (también en PDF, `TFG_contexto_completo.pdf`) |
| `docs/PLAN_PREREGISTRADO.md` | Plan pre-registrado del estudio en vivo (revisión 116); se sella el 31/12 |
| `docs/GUIA_INFRAESTRUCTURA.md` | Guía «Sistema 2 (TFG): infraestructura, conexiones y operación», puntos 0 a 8 |
| `docs/PROMPT_DJANGO_APP.md` | Prompt de la aplicación Django del TFG (`django_app`) |
| `docs/REVISION_POR_PARES.md` | Revisión por pares del plan (21/12) con los puntos que conviene decidir antes del sello |
| `docs/Referencias_TFG.pdf` | Las 161 referencias, en 15 grupos |
| `docs/EMPIEZA_AQUI.md` | Este archivo |
| `SHA256SUMS.txt` | Huellas SHA-256 de todo lo entregado, para comprobar que nada ha cambiado |

Los documentos de `docs/` son copias en Markdown de los Claude Docs del chat. Si cambias algo en un Claude Doc, vuelve
a exportarlo a `docs/` para que Claude Code lo vea.

## Pasos para empezar (10 minutos)

1. **Requisitos en el portátil:** Python 3.12, Git, la CLI de Azure y Visual Studio Code con Claude Code.
2. **Descomprime** `TFG_sistema_multiagente.zip` en una carpeta de trabajo, por ejemplo `C:\TFG\TFG_sistema_multiagente`.
3. **Git**, desde un terminal en esa carpeta:

   ```bash
   git init
   git add -A
   git commit -m "Estado del 25/12/2026 (entregado por Claude)"
   ```

   Así cada cambio queda en el historial que audita la LoD3.
4. **Comprueba** que el zip es el bueno: su SHA-256 tiene que coincidir con el de `SHA256SUMS.txt`
   (`certutil -hashfile TFG_sistema_multiagente.zip SHA256` en Windows, `sha256sum` en Linux o macOS).
5. **Abre la carpeta en Visual Studio Code** y abre Claude Code. Lee `CLAUDE.md` por su cuenta.
6. **Pega el prompt 1** de abajo. Después, los demás en su orden y en su fecha.

## Los prompts, en orden

Cada prompt se pega tal cual en Claude Code. Entre corchetes, lo que tienes que rellenar tú.

### Prompt 1 — Ponerse al día (hoy, sin cambiar nada)

```text
Lee CLAUDE.md y después, enteros, docs/CONTEXTO_TFG.md, docs/PLAN_PREREGISTRADO.md y docs/GUIA_INFRAESTRUCTURA.md.
No cambies ningún archivo. Crea un entorno virtual con Python 3.12, instala requirements.txt y el paquete
(pip install -e ".[validacion,llm]") y ejecuta todas las pruebas de la sección 15 de docs/CONTEXTO_TFG.md (la de
Trade Republic, en un entorno aparte con trade_republic/requirements_tr.txt). Después dame, en menos de 30 líneas:
qué es el TFG, en qué punto estamos (hoy es [fecha]), qué pruebas pasan y cuáles no, y la lista de lo que queda hasta
el 31/12 según el punto 8 de la guía. Si algo de los documentos no cuadra con el código, dímelo.
```

### Prompt 2 — Cuentas y dinero (24–26/12; esto lo haces tú, Claude Code te guía)

```text
Vamos con la primera parte del punto 8 de docs/GUIA_INFRAESTRUCTURA.md («Del 24 al 26/12: cuentas y dinero»).
Guíame paso a paso, uno cada vez, y espera a que te diga «hecho»: apagar el Sistema 1, la cuenta de Azure con pago por
uso, el crédito de Anthropic (40 $, recarga automática de 20 $ por debajo de 10 $, espacio de trabajo sistema2-tfg con
límite de 35 $ y clave vm-tfg2), el bot de Telegram y el entorno con pytr en el portátil. Las tarjetas, contraseñas,
PIN y códigos los escribo yo en el navegador o en el terminal: nunca me los pidas en el chat.
```

### Prompt 3 — Montaje de Azure y de la VM (27/12)

```text
Hoy montamos todo (punto 8 de docs/GUIA_INFRAESTRUCTURA.md, «27/12: montaje», y puntos 1 a 6). Sigue la lista en
orden y, en cada paso, dime la orden, ejecútala cuando se pueda desde aquí y comprueba el resultado antes de seguir:
crear_recursos.sh en Cloud Shell, secretos desde el portátil, TradingAgents en c4544913 con el parche (1.447
pruebas), instalar_vm.sh y --comprobar (87/87), comprobar_clave --llamada, tr_lectura comprobar, una rutina de prueba
a mano con el PDF en mi móvil, la copia de seguridad y el diario de prueba. Al final, mide el coste por análisis con
python -m api_key.coste resumen y dime qué dice la regla del §7 (plan-pruebas --mes enero y --mes diciembre). Si
algo falla, para, explica la causa y propón el arreglo; no cambies código sellado sin decírmelo antes.
```

### Prompt 4 — Congelación de datos y modelos (27/12)

```text
Haz los pasos de congelación del 27/12 de la sección 13 de docs/CONTEXTO_TFG.md, uno a uno y comprobando cada
resultado: tesoreria_btc.csv, limites.py cortacircuitos --historico 2023-01-01, instantánea de la amplitud de
tradermonty, modelos_referencia.py calibrar, potencia.py (copia su tabla al §6 del plan), costes_liquidez.py estimar
--hasta 2026-12-31, calendario_macro.py congelar, libro con libro largo, backtesting_var.py, validacion_lod2.py
(dictamen y sello) e inventario_modelos.py fichas. Después repasa conmigo los puntos abiertos de docs/REVISION_POR_PARES.md
(sección 14.2 del contexto) para que yo decida cada uno.
```

### Prompt 5 — Prueba en vivo (28–31/12)

```text
Empieza la prueba en vivo (sección 12.6 de docs/CONTEXTO_TFG.md y docs/GUIA_INFRAESTRUCTURA.md, puntos 4, 5 y 8).
Hoy es [fecha]. Por la mañana: plan-pruebas --mes diciembre con el coste medido y lo ya gastado; si la rutina de enero
no cabe, propón el cambio del nivel profundo a claude-haiku-5-5 antes de nada. Prepara las repeticiones
(robustez.py repetibilidad --preparar K) y la sensibilidad (sensibilidad_agentes preparar --n-valores N) y anota K y N
en el plan. Recuérdame desactivar la-tfg2-apagar y encender la VM a las 21:45. Cada mañana, revisa la rutina (estado
de los pasos, parada en «no», PDF de anoche) y dime en cinco líneas cómo va.
```

### Prompt 6 — Sello (31/12)

```text
Hoy es 31/12: cierre de la prueba y sello. Con lo del 28 al 31/12: plan-pruebas --mes enero (K y días de enero al
§7), robustez repetibilidad --raiz, sensibilidad_agentes evaluar, auditoria_cifras, control_anticipacion,
inventario_modelos fichas y adecuacion_modelos --momento inicial. Borra la memoria de la prueba. Después, el sello:
exportar el plan a PDF (lo exporto yo desde el Claude Doc y lo dejo en docs/), zip del código, SHA-256 de todo y del
commit de TradingAgents, y el texto para enviar al tutor. Dime qué tengo que rellenar a mano en el §1 del plan.
```

### Prompt 7 — Aplicación Django (cuando el montaje esté hecho; no retrasa el estudio)

```text
Lee docs/PROMPT_DJANGO_APP.md y síguelo fase a fase, con docs/CONTEXTO_TFG.md y docs/GUIA_INFRAESTRUCTURA.md como
contexto. Para al final de las fases 1, 3 y 5 y enséñame capturas. Todo va en django_app/; no toques nada sellado.
```

### Prompt 8 — Cada día de enero

```text
Hoy es [fecha] de enero. Sincroniza o revisa el estado de la última ventana (pasos, parada, PDF, sesión de Trade
Republic, gasto del mes frente a 35 $) y dime en cinco líneas si hay algo que hacer. No me enseñes nada en sombra
(H4). Si hay una incidencia, anótala para el §10 del plan sin cambiar código.
```

### Prompt 9 — Cierre del estudio (febrero)

```text
Hoy es [fecha] de febrero. Sigue la sección 12.7 de docs/CONTEXTO_TFG.md y el calendario de la sección 13: backtesting
del 1/02, informe de la LoD3 con la exportación de Telegram (te la dejo en docs/), contrastes, rendimiento, humano en
el bucle, exploratorios y dictamen final el 24/02. Encadena el análisis final en una sola orden y guarda su salida
con su huella antes de redactar nada.
```

## Lo que queda por decidir (lo pregunta Claude Code en su momento)

- Los puntos de la revisión por pares que quedan abiertos (sección 14.2 del contexto).
- La hora fija a la que anotas Investing (I-4).
- K y N de diciembre (28/12) y K y días de enero (31/12), según la regla del §7.
- Si quieres ver en enero los informes completos de los analistas: sería un cambio del plan que se anota en el §11
  antes del sello.
