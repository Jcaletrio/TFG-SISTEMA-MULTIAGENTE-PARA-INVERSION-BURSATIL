# Trade Republic en el Sistema 2 (solo lectura)

Esta carpeta reúne todo lo que toca Trade Republic:

| Archivo | Qué hace | Quién lo ejecuta |
|---|---|---|
| `tr_lectura.py` | lee la cartera, el efectivo, las órdenes abiertas y los movimientos, en solo lectura; dice cuándo caduca la sesión; renueva la sesión | la VM con el usuario `tfg-bo` (lectura y estado); tú desde el portátil (renovar) |
| `renovar_sesion.ps1` / `renovar_sesion.sh` | atajo para renovar la sesión desde el portátil (Windows / macOS o Linux) | tú, una vez al día |
| `pruebas_tr_lectura.py` | prueba de extremo a extremo sin red ni cuenta: que nada de escritura sale, que ninguna cookie aparece en las salidas y que la caducidad se lee bien | la validación (LoD2), antes de cada versión |
| `requirements_tr.txt` | dependencias del entorno aparte del Back Office (`/srv/tfg/venv-bo`), con pytr comprobado por su hash | `instalar_vm.sh` |

La conciliación (`tfg/lod1_back_office/conciliacion_back_office.py`) sigue en el Back Office: compara la cartera que
sale de aquí con tu diario y con lo que recomendó el Portfolio Manager.

## 1. Por qué es seguro conectar una cuenta real

- **Ningún agente tiene una herramienta que envíe órdenes.** TradingAgents no importa pytr ni este módulo (lo comprueba
  `tr_lectura comprobar --codigo-agentes` y la regla R3 de `pruebas/prueba_estructura.py`).
- **Tres capas de bloqueo, todas por defecto denegar**: métodos de pytr (todo lo que no sea lectura lanza
  `PermissionError`, también lo que añada una versión futura), mensajes del WebSocket (solo suscripciones de
  lectura) y HTTP (solo GET a dos rutas de lectura).
- **Credenciales**: el teléfono y el PIN están en Azure Key Vault (`tr-telefono`, `tr-pin`) y solo los lee tu usuario,
  desde tu portátil, al renovar. La VM solo puede leer `tr-sesion` (la cookie de sesión) y solo los usuarios `root` y
  `tfg-bo` pueden pedir tokens a su identidad (`maquina_virtual/bin/bloquear_imds.sh`). Ningún valor secreto llega
  al contexto del modelo, se imprime o se registra.
- **Los textos de Trade Republic son datos no fiables**: se limpian, se recortan y nunca llegan al LLM.

Así el humano en el bucle queda garantizado por diseño, no por una instrucción en el prompt.

## 2. La sesión: cuánto dura y cómo se renueva

La sesión web de Trade Republic se sostiene con la cookie `tr_refresh`, un JWT. `tr_lectura estado` lee su caducidad
del campo `exp` del token y del atributo de la cookie, y se queda con la menor (el atributo puede durar más que el
token). Dura del orden de un día, así que **hay que renovarla una vez al día**. Como la VM solo está encendida de
22:30 a 23:30 y de 07:45 a 08:30, la renovación se hace desde tu portátil (al entrar en la aplicación Django) y queda guardada en Key Vault; la VM la toma
en su próxima ventana aunque estuviera apagada al renovar.

**Cuándo renovar**: una vez al día, entre las 08:30 y las 22:00 (lo hace la aplicación al entrar). Una sesión renovada a
esas horas llega a la comprobación de la noche (22:33) y a la lectura de la cartera de esa noche (23:05, justo después
del cierre de Trade Republic a las 23:00). Desde el 30/12/2026 la lectura es por la noche; antes era a las 07:55.

**Cómo** (Windows, PowerShell, en la carpeta del repositorio):

```powershell
.\trade_republic\renovar_sesion.ps1 -KeyVault https://kv-tfg2.vault.azure.net
```

Confirmas el inicio de sesión en la app de Trade Republic (o escribes el código de tu app de autenticación) y verás
«Sesión guardada en Key Vault; utilizable hasta dd/mm hh:mm».

**Avisos al móvil**: al empezar la ventana de noche la VM lanza `tfg-bo-tr-estado` (`tr_lectura estado --proxima 23:05`), que
deja el estado en `/srv/tfg/intercambio/estado/bo/tr_sesion.json`, y `tfg-tg-avisos` te manda un Telegram si:

- la sesión **ya ha caducado** («Renueva la sesión de Trade Republic ya»);
- **no llega a la lectura de las 23:05** con 30 minutos de margen («Entra en la aplicación antes de las 23:00»);
- no se pudo leer (Key Vault o red).

La instantánea se hace a las 23:05, después de los agentes y del primer bloque del cierre, para dejarte tiempo: si a las
22:34 te llega el aviso, entra en la aplicación antes de las 23:00; a las 23:00 la VM vuelve a mirar la sesión y la
lectura de las 23:05 ya usa la nueva. Si caduca igualmente, la instantánea sale con código 2, la conciliación de ese día queda pendiente y
la del día siguiente cubre los movimientos que falten (`--desde` mira tres días atrás).

### Preparar el portátil (una vez)

1. Instala Python 3.12 y la CLI de Azure (`winget install Microsoft.AzureCLI`), y ejecuta `az login` con
   tu cuenta personal de Azure (la del Sistema 2).
2. En la carpeta del repositorio:

   ```powershell
   py -3.12 -m venv .venv-tr
   .\.venv-tr\Scripts\pip download --no-deps pytr==0.4.10 -d ruedas
   # comprueba el hash: debe dar cfdd2a8f5426b28f59b21405916b0c348d10006f22ff4aefa715b34dfdaa5dd6
   Get-FileHash ruedas\pytr-0.4.10-py3-none-any.whl -Algorithm SHA256
   .\.venv-tr\Scripts\pip install --no-deps ruedas\pytr-0.4.10-py3-none-any.whl
   .\.venv-tr\Scripts\pip install -r trade_republic\requirements_tr.txt pandas
   ```

3. Tu usuario necesita en Key Vault el rol **Key Vault Secrets Officer** (lo asigna `crear_recursos.sh`): leer el
   teléfono y el PIN y escribir `tr-sesion`.

No instales el extra «playwright» de pytr: el inicio de sesión v2 no lo necesita y descarga un Chromium entero.

## 3. En la VM

`maquina_virtual/instalar_vm.sh` crea `/srv/tfg/venv-bo` con pytr comprobado por su hash y el resto de
`requirements_tr.txt`. Compruébalo después de instalar y cada vez que cambie pytr:

```sh
sudo -u tfg-bo env PYTHONPATH=/srv/tfg/repo /srv/tfg/venv-bo/bin/python -m trade_republic.tr_lectura \
     comprobar --codigo-agentes /srv/tfg/tradingagents
```

Tiene que terminar en «control eficaz en diseño». Las unidades de systemd (todas con el usuario `tfg-bo`):

| Unidad | Cuándo | Qué hace |
|---|---|---|
| `tfg-bo-tr-estado` | 22:33 (y 23:00 si no estaba bien) | caducidad de la sesión, sin conectarse a Trade Republic |
| `tfg-bo-tr` | 23:05 | instantánea de la cartera y los movimientos del día |
| `tfg-bo-conciliacion` | justo después | conciliación con tu diario y con el Portfolio Manager |

La conciliación sale con 1 si hay una rotura alta; el aviso llega por Telegram.

## 4. Qué sale

- `/srv/tfg/bo/tr_lectura/<AAAA-MM-DD_HHMMZ>/`: `cartera_real.csv` (valor, cantidad; vale tal cual para
  `alerta_cartera_real --cartera-real`), `movimientos.csv`, `ordenes_abiertas.csv`, `crudo/*.json`, `meta.json` y
  `huellas.sha256`. El libro `tr_lectura/huellas.csv` acumula las huellas de todas. Nunca se sobrescribe una.
- `/srv/tfg/bo/conciliacion/<instantánea>/`: `roturas.csv`, `ejecuciones_vs_diario.csv`, `costes.csv`, `informe.md`.
  Sin rentabilidades ni riesgo durante enero (en sombra).
- `/srv/tfg/intercambio/estado/bo/tr_sesion.json`: estado, minutos restantes y si la fecha sale del JWT o de la cookie.
  Nunca un valor de la sesión.

Códigos de salida: 0 bien · 1 sesión a punto de caducar · 2 sesión caducada o ausente · 3 control de seguridad
fallido · 4 error de Trade Republic, de Key Vault o de red · 5 configuración.

## 5. El diario

Plantilla y reglas: `tfg/lod1_back_office/plantillas/diario_decisiones.csv` y `LEEME_diario.md`. Escala del
Portfolio Manager: Buy, Overweight, Hold, Underweight, Sell (en español: Comprar, Sobreponderar, Mantener,
Infraponderar, Vender). Cualquier otra palabra se rechaza. Con la columna `hora` (HH:MM, hora de Madrid) la
conciliación comprueba también que anotaste la decisión antes de ejecutar el mismo día. Las columnas opcionales
`rating_pm`, `accion` (aprueba, modifica, rechaza) y `motivo` miden cuánto sigues a los agentes, y con `--logs` la
conciliación comprueba (C3b) que el `rating_pm` anotado es el que registró el PM ese día.

```
fecha,hora,valor,decision,rating_pm,accion,motivo
2027-01-05,21:40,NVDA,Overweight,Buy,modifica,menos peso hasta resultados
```

## 6. Lo que no se ha podido probar desde aquí

La lectura y la caducidad se han probado sin red con los eventos de prueba de pytr 0.4.10. El inicio de sesión real,
la duración exacta del token y la lectura contra la cuenta real solo se pueden probar con tu cuenta: hazlo el 27 o el
28 de diciembre (`renovar`, después `estado` y una `instantanea` en la VM) y anota en el plan la duración que veas.
