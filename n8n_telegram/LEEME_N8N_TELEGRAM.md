# Telegram del Sistema 2: recomendaciones y avisos al móvil

Esta carpeta se llama `n8n_telegram` porque así la pediste, pero **n8n ya no está en el camino crítico** (tu decisión
del 24/12/2026, opción B): un temporizador de systemd lanza la rutina y estos scripts de Python envían el PDF y los
avisos. Menos piezas que mantener, nada expuesto a Internet (Telegram solo recibe peticiones salientes de la VM) y
ningún secreto dentro de un flujo de n8n. El usuario `n8n` de la VM y sus permisos de lectura sobre el diario, la parada
y la cabeza de la LoD3 se conservan, como pediste, por si algún día quieres usarlo para ver cosas; no arranca nada.

| Archivo | Qué hace | Cuándo |
|---|---|---|
| `telegram.py` | envía texto plano y documentos por la Bot API; reintenta; nunca muestra el token | lo usan los otros dos |
| `pdf_diario.py` | PDF con la recomendación del Portfolio Manager de cada valor (tesis, pilares, invalidación, catalizadores y plan del trader), el estado de los agentes, de la parada y de la sesión de Trade Republic, y la cabeza de la LoD3 al pie | cada mañana laborable a las 08:00, con la noche anterior (`tfg-tg-pdf@<fecha>`) |
| `avisos.py` | avisos nuevos (cada uno una sola vez) de lo que pide una acción tuya | al empezar cada ventana (sesión de Trade Republic) y al terminarla (todo) |
| `chat_telegram.py` | puesta en marcha: averigua el identificador de tu chat con el bot y manda un mensaje de prueba | una vez, en tu portátil |
| `pruebas_telegram.py` | pruebas sin red con un servidor falso de Telegram | antes de sellar |

## 1. Qué te llega y qué no

**Te llega:**
- **Cada mañana laborable a las 08:00**: el PDF con las recomendaciones para la sesión de ese día (las decidieron los
  agentes la noche laborable anterior con su cierre; el lunes, las del viernes), ordenadas de compra a venta, y un
  resumen en el pie del mensaje (valor y recomendación en español). Decides tú: el sistema no envía órdenes.
- **Avisos** (solo lo nuevo):
  - sesión de Trade Republic caducada, o que no llega a la lectura de las 23:05 (entra en la aplicación antes de las 23:00);
  - valores que fallaron o que no se empezaron (tope de gasto u hora límite);
  - gasto de la API al 80 % y al 100 % del tope del mes, previsión por encima del tope y «sin saldo»;
  - un paso de la rutina que falló (con la orden para ver su registro: `journalctl -u <unidad>`);
  - gasto de Azure al 80 % y al 100 % del presupuesto; copia de seguridad con fallos;
  - tu diario rechazado por cambiar o borrar filas;
  - parada de las recomendaciones por la segunda línea.

**No te llega nunca (H4, humano en el bucle)**: riesgo de mercado, límites, alertas de la cartera real, modelos de
referencia ni rendimiento. Están en sombra hasta el final del estudio. Lo garantiza el diseño, no solo el código:
el usuario `tfg-tg` no puede leer las carpetas en sombra (lo prueba `instalar_vm.sh --comprobar`) y este paquete no
puede importar nada del resto (regla R2 de `pruebas/prueba_estructura.py`).

## 2. Crear el bot (una vez, 10 minutos)

1. En Telegram, abre **@BotFather** → `/newbot` → nombre `TFG Sistema 2` y usuario `tfg_sistema2_<algo>_bot`. Te da el
   **token** (números:letras). No lo pegues en ningún chat ni archivo.
2. Escríbele «hola» a tu bot desde tu Telegram.
3. En tu portátil, en la carpeta del repositorio: `python -m n8n_telegram.chat_telegram`. Pega el token cuando lo pida
   (no se ve). Te dice el **identificador de tu chat**. Prueba: `python -m n8n_telegram.chat_telegram --prueba <id>`.
4. Guarda los dos en Key Vault desde el portátil:

   ```powershell
   az keyvault secret set --vault-name <kv-tfg2-xxxxxx> -n telegram-token --value "<token>"
   az keyvault secret set --vault-name <kv-tfg2-xxxxxx> -n telegram-chat --value "<id del chat>"
   ```

La VM los lee en cada arranque (`tfg-secretos`) y los deja solo en memoria (`/run/tfg-secretos/tg.env`). Si el bot del
Sistema 1 existe, no lo reutilices: el Sistema 2 tiene el suyo.

## 3. En la VM

Usuario `tfg-tg` (sin shell), entorno `/srv/tfg/venv`. Unidades:

| Unidad | Qué ejecuta |
|---|---|
| `tfg-tg-sesion@noche` | `python -m n8n_telegram.avisos --ventana noche --solo sesion` |
| `tfg-tg-pdf@<fecha>` | `python -m n8n_telegram.pdf_diario --fecha <fecha> --enviar` (a las 08:00, con la noche anterior) |
| `tfg-tg-avisos@noche` / `@manana` / `@mensual` | `python -m n8n_telegram.avisos --ventana <v>` |

Probar a mano: `sudo systemctl start tfg-tg-avisos@noche` y `journalctl -u tfg-tg-avisos@noche`. Reenviar el PDF de un
día: `sudo systemd-run --pipe --wait -p User=tfg-tg -p EnvironmentFile=/run/tfg-secretos/tg.env -E PYTHONPATH=/srv/tfg/repo
/srv/tfg/venv/bin/python -m n8n_telegram.pdf_diario --fecha 2027-01-12 --enviar --reenviar`.

## 4. La cabeza de la LoD3 al pie del PDF

Cada noche, en el cierre del día, la auditoría (LoD3) añade un eslabón a su cadena de huellas de los registros y deja una
línea `LoD3 · eslabón n · momento · 16 hexadecimales` en `/srv/tfg/lod3/publico/cabeza.txt`. El PDF de la mañana
siguiente la lleva al pie, así que queda guardada en Telegram, fuera de la VM, donde nadie de la VM puede cambiarla. En febrero, exporta el
chat (Telegram Desktop → Exportar historial → JSON) y `auditoria_lod3 informe --telegram result.json` comprueba que
cada cabeza publicada coincide con la cadena.
