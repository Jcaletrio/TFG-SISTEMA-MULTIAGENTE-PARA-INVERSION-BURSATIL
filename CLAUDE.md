# TFG «Sistema Multiagente en apoyo a la inversión bursátil» — instrucciones para Claude Code

Proyecto de Javier Caletrio Misas (Ingeniería Matemática, CEU San Pablo). Escribe siempre en español: código,
comentarios, mensajes y documentos.

## Lee antes de tocar nada

1. `docs/CONTEXTO_TFG.md` — el contexto completo del TFG (todo lo hecho y decidido del 16 al 25/12/2026). Es la fuente
   de verdad.
2. `docs/PLAN_PREREGISTRADO.md` — el plan del estudio en vivo de enero de 2027 (se sella el 31/12/2026).
3. `docs/GUIA_INFRAESTRUCTURA.md` — Azure, Trade Republic, API de Claude, gasto, horario, Telegram, trampas y lista de
   comprobación del 24/12 al 24/02.
4. `docs/EMPIEZA_AQUI.md` — qué hacer ahora y los prompts de cada fase, en orden.
5. `docs/PROMPT_DJANGO_APP.md` — solo cuando toque la aplicación Django (`django_app/`).
6. `docs/REVISION_POR_PARES.md` y `docs/Referencias_TFG.pdf` — revisión del plan y las 161 referencias.

## Reglas que no se rompen nunca

- Trade Republic solo en lectura. Ningún agente ni la aplicación tienen una herramienta de órdenes. pytr solo en
  `trade_republic/tr_lectura.py`; nadie más lo importa.
- Nunca expongas credenciales al contexto de un LLM. Teléfono y PIN de Trade Republic en Key Vault (`tr-telefono`,
  `tr-pin`), que solo lee el usuario de Javier; nunca en la VM. La sesión de Trade Republic, la clave de la API y el
  token de Telegram, en Key Vault (la VM los copia en memoria al arrancar). Nunca escribas el correo de Javier en un
  archivo.
- Revisa cada SKILL.md y cada script de terceros antes de instalarlo (Snyk: inyección de instrucciones en el 36 %).
- No quites los permisos de lectura de los agentes y de n8n sobre la carpeta del diario.
- El repositorio se sella entero el 31/12/2026 (`tfg/`, `pruebas/`, `maquina_virtual/`, `trade_republic/`,
  `n8n_telegram/`, `api_key/`, `pyproject.toml`, `requirements.txt`). Después, ningún cambio ahí sin anotarlo antes en
  el §11 del plan. `docs/`, `django_app/` y este archivo no están sellados.
- Del 1 al 31/01/2027 el sistema está congelado.
- Lo que está «en sombra» (riesgo, límites, alertas, modelos de referencia, rendimiento, aciertos, contrastes,
  resultados de validación) no se enseña al humano hasta el 01/02/2027 (H4).
- Una sola forma de medir: métricas en `tfg/comun/rendimiento.py`, contrastes en `tfg/comun/estadistica.py`, carteras
  en el libro del Back Office (`tfg/comun/libro.py`), coste en `api_key/coste.py`. Nada se reimplementa.
- Modelos `claude-sonnet-5-5` (profundo) y `claude-haiku-5-5` (rápido), sin temperatura (no la admiten), esfuerzo low,
  API 2026-10-21. Gasto máximo 50 € al mes: topes de la API 4 $/día la rutina, 10 $/día las pruebas, 35 $/mes.
- El Sistema 1 está apagado y obsoleto: no se mezcla con este.
- VM encendida solo de 22:30 a 23:30 (lunes a viernes: agentes y, a las 23:05, el cierre del día), de 07:45 a 08:30
  (lunes a viernes: solo el PDF con las recomendaciones del día, a las 08:00) y el día 1 de 09:00 a 13:30; todo lo
  lanza el temporizador `tfg-rutina` (sin n8n).
- Todo tiene que seguir funcionando después de enero: nada propio de enero salvo valores por defecto.

## Después de cada cambio

```bash
python pruebas/prueba_estructura.py
python pruebas/pruebas_gobierno.py
python -m api_key.pruebas_api_key
```

y el resto de pruebas de la sección 15 de `docs/CONTEXTO_TFG.md`. Si algo no pasa, primero se arregla eso.

## Cómo trabajar con Javier

- Respuestas directas y breves; cuando escribe en mayúsculas pide brevedad.
- Si una decisión no está en los documentos, pregunta antes; si es menor y reversible, elige lo más seguro, díselo y
  sigue.
- Lo que necesita su móvil, su tarjeta o sus contraseñas lo hace él: tú preparas la orden y esperas.
