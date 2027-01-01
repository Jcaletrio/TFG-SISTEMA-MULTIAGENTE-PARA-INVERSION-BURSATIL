# Sello del plan y del código (31/12/2026)

El plan preregistrado y el código de evaluación se sellaron el 31/12/2026, antes de la primera decisión del estudio
en vivo (1/01/2027). Esta carpeta guarda lo necesario para que cualquiera lo compruebe sin depender del autor
(apartado 1 del plan, I-7).

## Qué se selló

| Archivo | SHA-256 |
| --- | --- |
| `plan_preregistrado_2026-12-31.pdf`: el plan, generado de `docs/PLAN_PREREGISTRADO.md` del commit del sello | `3bf25ed75f22ed0112af6c7b7d20f5b291fad146b424ecd91b478a7cd30ead95` |
| `codigo_sellado_2026-12-31.zip`: el código de evaluación | `2cd54ad4616c2c64d8664075b189d3afd5f318845d87d18234c6c2e2005d75c0` |

| Dato | Valor |
| --- | --- |
| Commit del sello (rama `main` de este repositorio) | `7e9c27ac34e91c96055865bbab1f0d684dbd8815` |
| TradingAgents: commit congelado | `c4544913a14ed3df5f1ed7b9e8483270ce20682a` |
| TradingAgents: SHA-256 del diff de la copia de trabajo sobre ese commit (el parche aplicado) | `d39ca2ad1c0cc96f3125e5896736638a21c76ec80d49926af68c56217335b583` |
| Modelos (run_settings) | `claude-sonnet-5-5` (nivel profundo) y `claude-haiku-5-5` (nivel rápido) |
| Sello de la LoD2 en la VM (`lod2/validacion_lod2/sello.json`, 31/12 a las 22:18), SHA-256 | `668feb54989be0e4ec814f4f0a4ebf2c4e2a0645b0853182da4fcc24503495bf` |

El zip tiene 177 archivos, con fecha fija y en orden, y `HUELLAS.sha256` con la huella de cada uno:

- `codigo/`: las carpetas selladas del commit del sello (155 archivos: `tfg/`, `pruebas/`,
  `maquina_virtual/`, `trade_republic/`, `n8n_telegram/`, `api_key/`, `pyproject.toml` y `requirements.txt`);
- `tradingagents/`: el commit congelado y el diff de la copia de trabajo de la VM;
- `modelos_referencia_congelado/`: el congelado de `modelos_referencia.py` (19 archivos).

Antes de hacer el zip se comprobó que los archivos sellados de la VM (`/srv/tfg/repo`) son idénticos, byte a byte,
a los del commit, y que el diff de TradingAgents tiene la misma huella que el sello de la LoD2.

## Sello de tiempo (OpenTimestamps)

`plan_preregistrado_2026-12-31.pdf.ots` y `codigo_sellado_2026-12-31.zip.ots` anclan las dos huellas en la cadena de
bloques de bitcoin. Se pidieron el 31/12/2026 a las 23:13 (hora de Madrid) a los cuatro calendarios públicos por defecto
(a.pool y b.pool de opentimestamps.org, eternitywall y catallaxy); respondieron los cuatro.

**Confirmados en bitcoin** (actualizados el 01/01/2027 a las 01:00): los dos archivos quedan anclados en los bloques
982525, 982526 y 982527. El primero se minó el 31/12/2026 a las 22:39 UTC (23:39 hora de Madrid), así que los dos
archivos existían antes de esa hora. La confirmación de eternitywall seguía pendiente; con tres basta.

Para comprobarlo, con el cliente oficial (`pip install opentimestamps-client`, necesita un nodo de bitcoin para
`verify`):

```bash
ots verify  plan_preregistrado_2026-12-31.pdf.ots      # dice en qué bloque y con qué fecha quedó anclado
ots verify  codigo_sellado_2026-12-31.zip.ots
```

o sin nodo propio, con `sellar_ots.py` (librería `opentimestamps` 0.5.0), que compara cada confirmación con la raíz
de Merkle de la cabecera del bloque en dos exploradores públicos (solo les manda la altura del bloque):

```bash
python sellar_ots.py --verificar plan_preregistrado_2026-12-31.pdf codigo_sellado_2026-12-31.zip
python sellar_ots.py --upgrade   plan_preregistrado_2026-12-31.pdf.ots codigo_sellado_2026-12-31.zip.ots   # añade confirmaciones nuevas
```

## Cómo rehacer el zip

El zip es reproducible: `git archive` del commit del sello para `codigo/`, y el diff y el congelado de la VM. El
guion que lo hizo está en `sello.py`, junto con `remoto.py` (lo que lee en la VM, sin escribir nada) y
`sellar_ots.py` (el sello de tiempo, con la librería oficial `opentimestamps` 0.5.0). `huellas_del_sello.json` resume las huellas que dio `sello.py`.

## Sin correo al tutor y sin segunda lectura

El sello no se envió por correo al tutor (decisión del autor, 31/12/2026): la fecha pública independiente es la de
OpenTimestamps, junto con el commit en GitHub. El plan se selló sin segunda lectura (I-8). Las dos cosas están
anotadas en los apartados 1, 11 y 13 del plan.
