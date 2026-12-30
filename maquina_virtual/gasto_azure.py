"""
Gasto del mes en Azure del grupo de recursos del Sistema 2, para el aviso de presupuesto por Telegram.

Oficina: Infraestructura (root) · Línea: fuera de las líneas
Propietario: root de la VM (tfg-vm-gasto-azure.service)
Cuándo corre: cada noche laborable, en el cierre del día (hacia las 23:05), al final
Lee: Cost Management (coste real del mes en curso del grupo de recursos) con la identidad administrada;
  /etc/tfg/vm.env (TFG_SUSCRIPCION, TFG_GRUPO, TFG_PRESUPUESTO_EUR)
Escribe: /srv/tfg/intercambio/estado/vm/gasto_azure.json (sin secretos)

Es una segunda red, además del presupuesto de Azure con sus alertas por correo (crear_recursos.sh): este aviso llega
al móvil junto con los demás. Azure actualiza el coste con unas horas de retraso, así que es el de ayer, más o menos.

Uso (root): PYTHONPATH=/srv/tfg/repo /usr/bin/python3 -m maquina_virtual.gasto_azure
Códigos de salida: 0 bien · 4 Azure no respondió · 5 configuración.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from maquina_virtual import azure_rest as az


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Gasto del mes en Azure")
    ap.add_argument("--suscripcion", default=os.environ.get("TFG_SUSCRIPCION", ""))
    ap.add_argument("--grupo", default=os.environ.get("TFG_GRUPO", ""))
    ap.add_argument("--presupuesto", type=float, default=float(os.environ.get("TFG_PRESUPUESTO_EUR") or 12))
    ap.add_argument("--salida", default="/srv/tfg/intercambio/estado/vm/gasto_azure.json")
    args = ap.parse_args(argv)
    if not args.suscripcion or not args.grupo:
        print("Faltan TFG_SUSCRIPCION o TFG_GRUPO en /etc/tfg/vm.env", file=sys.stderr)
        return 5
    try:
        total, moneda = az.coste_mes(args.suscripcion, args.grupo)
    except (az.ErrorAzure, KeyError, ValueError) as exc:
        print(f"Cost Management no respondió: {exc}", file=sys.stderr)
        return 4
    ahora = datetime.now(timezone.utc)
    datos = {"momento_utc": ahora.isoformat(timespec="seconds"), "mes": ahora.strftime("%Y-%m"),
             "gasto_mes": round(total, 2), "moneda": moneda or "EUR", "presupuesto_eur": args.presupuesto}
    salida = Path(args.salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    tmp = salida.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o644)
    tmp.replace(salida)
    print(f"Azure, {datos['mes']}: {datos['gasto_mes']:.2f} {datos['moneda']} (presupuesto {args.presupuesto:.2f} €)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
