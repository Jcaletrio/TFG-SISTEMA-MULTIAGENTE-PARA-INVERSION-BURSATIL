"""
Comprueba la clave de la API de Claude y los dos modelos fijados, sin enseñar nunca la clave.

Oficina: Front Office (consume la API) · Línea: primera línea (LoD1); la evidencia la guarda la LoD2
Propietario: Front Office (tfg-fo), lanzado por root con systemd-run el día de la instalación y tras rotar la clave
Cuándo corre: a mano: al instalar (27/12/2026), después de cambiar la clave en Key Vault y si un aviso dice «sin saldo»
Lee: ANTHROPIC_API_KEY del entorno del proceso (de /run/tfg-secretos/fo.env) y api_key/configuracion_agentes.env
Escribe: nada; imprime el resultado (con --json, también un JSON sin secretos para el expediente de la LoD2)

Qué comprueba:
  1. que la clave existe y tiene la forma de una clave de Anthropic (se muestran solo sus 4 últimos caracteres);
  2. que los dos modelos fijados (claude-sonnet-5-5 y claude-haiku-5-5) están disponibles para la clave (lista de
     modelos: gratis);
  3. con --llamada: una llamada mínima a cada modelo con el esfuerzo fijado y sin temperatura (cuesta menos de 2
     céntimos en total), con su coste calculado con api_key/coste.py; y que una llamada con temperatura se rechaza con
     un error 400 (no cuesta nada): es la prueba de la regla «sin temperatura» de la configuración.

Uso en la VM (como tfg-fo, con la clave en el entorno):
  sudo systemd-run --pipe --wait -p User=tfg-fo -p EnvironmentFile=/run/tfg-secretos/fo.env \\
       -p EnvironmentFile=/srv/tfg/repo/api_key/configuracion_agentes.env -E PYTHONPATH=/srv/tfg/repo \\
       /srv/tfg/venv-ta/bin/python -m api_key.comprobar_clave --llamada
Códigos de salida: 0 bien · 2 falta la clave o no tiene forma de clave · 3 un modelo fijado no está disponible ·
4 la API no respondió como se esperaba (red, saldo o permisos).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

import api_key.coste as ct


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Comprueba la clave de la API y los modelos fijados")
    ap.add_argument("--config", default=os.environ.get("TFG_CONFIG_AGENTES", str(ct.CONFIG)))
    ap.add_argument("--llamada", action="store_true", help="una llamada mínima a cada modelo (menos de 2 céntimos)")
    ap.add_argument("--json", help="escribe aquí el resultado, sin secretos")
    args = ap.parse_args(argv)
    clave = os.environ.get("ANTHROPIC_API_KEY", "")
    if not re.fullmatch(r"sk-ant-[A-Za-z0-9_\-]{20,300}", clave):
        print("Falta ANTHROPIC_API_KEY en el entorno, o no tiene forma de clave de Anthropic.", file=sys.stderr)
        return 2
    fijada = ct.leer_config(args.config)
    modelos = [fijada["TRADINGAGENTS_DEEP_THINK_LLM"], fijada["TRADINGAGENTS_QUICK_THINK_LLM"]]
    esfuerzo = fijada.get("TRADINGAGENTS_ANTHROPIC_EFFORT") or "low"
    precios = ct.leer_precios(fijada["TFG_PRECIOS_USD_MTOK"])
    resultado = {"clave": f"…{clave[-4:]}", "modelos_fijados": modelos, "disponibles": {}, "llamadas": {}}
    try:
        import anthropic
    except ImportError:
        print("Falta el SDK de Anthropic en este entorno (usa /srv/tfg/venv-ta).", file=sys.stderr)
        return 4
    cliente = anthropic.Anthropic(max_retries=2)
    print(f"Clave …{clave[-4:]} · SDK anthropic {anthropic.__version__}")
    try:
        ids = {m.id for m in cliente.models.list(limit=100)}
    except anthropic.APIError as exc:
        print(f"La API no respondió a la lista de modelos: {type(exc).__name__}: {getattr(exc, 'message', exc)}",
              file=sys.stderr)
        return 4
    codigo = 0
    for m in modelos:
        ok = m in ids or any(i.startswith(m) for i in ids)
        resultado["disponibles"][m] = ok
        print(f"  {'✔' if ok else '✘'} {m} {'disponible' if ok else 'NO disponible para esta clave'}")
        codigo = codigo or (0 if ok else 3)
    if args.llamada and codigo == 0:
        for m in modelos:
            try:
                r = cliente.messages.create(model=m, max_tokens=1024, messages=[{"role": "user", "content": "Responde solo: OK"}],
                                            extra_body={"output_config": {"effort": esfuerzo}})
                coste = ct.precio_de(r.model, precios).coste(r.usage.input_tokens, r.usage.output_tokens)
                texto = "".join(getattr(b, "text", "") for b in r.content).strip()[:20]
                resultado["llamadas"][m] = {"modelo_api": r.model, "entrada": r.usage.input_tokens,
                                            "salida": r.usage.output_tokens, "coste_usd": round(coste, 6), "texto": texto}
                print(f"  ✔ {m}: «{texto}» · modelo {r.model} · {r.usage.input_tokens}+{r.usage.output_tokens} tokens · "
                      f"{coste:.5f} $")
            except anthropic.APIError as exc:
                resultado["llamadas"][m] = {"error": type(exc).__name__}
                print(f"  ✘ {m}: {type(exc).__name__}: {getattr(exc, 'message', exc)}", file=sys.stderr)
                codigo = 4
        try:
            # La temperatura va en extra_body: el SDK fijado (anthropic 2.25.0) ya no admite el argumento
            # temperature y fallaría en el cliente (TypeError) sin llegar a la API, que es lo que se quiere probar.
            cliente.messages.create(model=modelos[0], max_tokens=16, extra_body={"temperature": 0.0},
                                    messages=[{"role": "user", "content": "OK"}])
            resultado["temperatura_rechazada"] = False
            print("  ✘ la API aceptó una temperatura: revisa la configuración (se esperaba un error 400)")
            codigo = codigo or 4
        except anthropic.BadRequestError:
            resultado["temperatura_rechazada"] = True
            print(f"  ✔ {modelos[0]} rechaza la temperatura con un error 400, como prevé la configuración")
        except anthropic.APIError as exc:
            print(f"  ? prueba de la temperatura sin respuesta clara: {type(exc).__name__}", file=sys.stderr)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(resultado, f, ensure_ascii=False, indent=1)
    print("Resultado:", "bien" if codigo == 0 else f"código {codigo}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
