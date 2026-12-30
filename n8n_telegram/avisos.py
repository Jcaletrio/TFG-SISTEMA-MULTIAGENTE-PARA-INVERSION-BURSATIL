"""
Avisos al móvil por Telegram: solo lo nuevo y solo lo que pide una acción tuya.

Oficina: Mensajería (infraestructura) · Línea: fuera de las líneas; transporta estados operativos, nunca métricas en sombra
Propietario: usuario tfg-tg de la VM
Cuándo corre: al empezar la ventana de noche, después de comprobar la sesión de Trade Republic (tfg-tg-sesion, 22:34),
  y al final de cada ventana (tfg-tg-avisos, el último paso de la rutina). Por la mañana solo avisa si falló el PDF:
  lo demás de la noche ya se avisó al terminar su cierre.
Lee: todo sin secretos
  intercambio/estado/bo/tr_sesion.json          caducidad de la sesión de Trade Republic
  intercambio/estado/fo/agentes_<fecha>.json    valores que fallaron o no cupieron en el tope o en la hora
  intercambio/estado/fo/gasto_api.json          gasto de la API frente a los topes; «sin saldo»
  intercambio/estado/vm/rutina_<ventana>_<fecha>.json   pasos de la rutina que fallaron
  intercambio/estado/vm/gasto_azure.json        gasto del mes en Azure frente al presupuesto
  intercambio/estado/vm/respaldo.json           si la copia a Blob falló
  intercambio/estado/vm/diario.json             filas del diario rechazadas por no ser solo ampliación
  intercambio/parada/lod2/estado.json           parada de las recomendaciones por la segunda línea
Escribe: intercambio/telegram/avisos_enviados.json (qué se avisó y cuándo; así no se repite)

Qué nunca avisa (H4): riesgo, límites, alertas de la cartera real, modelos de referencia ni rendimiento. Esos
resultados están en sombra hasta el final del estudio.

Cada aviso tiene una clave. Si la clave ya se envió, no se repite. Las claves llevan la fecha y la ventana cuando el
problema pide actuar cada vez (sesión caducada), y el mes cuando basta una vez (gasto al 80 %).

Uso (como tfg-tg):
  python -m n8n_telegram.avisos --ventana noche [--fecha AAAA-MM-DD] [--solo sesion] [--simulado]
Códigos de salida: 0 enviado o nada que avisar · 4 no se pudo enviar.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("Europe/Madrid")
INTERCAMBIO = Path("/srv/tfg/intercambio")
VENTANAS = ("noche", "manana", "mensual")
UMBRALES_API = (0.8, 1.0)
CONSERVAR_DIAS = 60
NOMBRES_PASO = {
    "tfg-vm-diario": "copia del diario desde el portátil",
    "tfg-bo-tr-estado": "comprobación de la sesión de Trade Republic",
    "tfg-fo-agentes": "agentes (TradingAgents)",
    "tfg-fo-referencias": "modelos de referencia (emitir y exportar)",
    "tfg-fo-memoria": "memoria de los agentes en Obsidian",
    "tfg-fo-riesgo": "riesgo por operación (en sombra)",
    "tfg-tg-pdf": "PDF de recomendaciones",
    "tfg-bo-ledger": "ledger de tesis",
    "tfg-bo-fichas": "fichas y notas de tesis",
    "tfg-bo-consenso": "consenso de Yahoo",
    "tfg-bo-estr": "€STR del BCE",
    "tfg-bo-libro": "libro de carteras",
    "tfg-bo-tr": "lectura de la cartera de Trade Republic",
    "tfg-bo-conciliacion": "conciliación con Trade Republic y con tu diario",
    "tfg-fo-limites": "cortacircuitos (en sombra)",
    "tfg-mo-motor": "motor de riesgo (en sombra)",
    "tfg-mo-cartera-real": "riesgo de la cartera real (en sombra)",
    "tfg-lod2-comprobar": "comprobación de la validación (LoD2: sello, inventario, parada)",
    "tfg-lod3-cadena": "cadena de huellas de la auditoría (LoD3)",
    "tfg-vm-respaldo": "copia de seguridad a Azure Blob",
    "tfg-vm-gasto-azure": "lectura del gasto de Azure",
    "tfg-mo-backtesting": "backtesting mensual (en sombra)",
}


def leer_json(ruta: Path) -> dict | None:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _hora(iso: str | None) -> str:
    if not iso:
        return "?"
    return datetime.fromisoformat(iso).astimezone(ZONA).strftime("%d/%m %H:%M")


def avisos_sesion(inter: Path, fecha: str, ventana: str) -> list[tuple[str, str]]:
    tr = leer_json(inter / "estado" / "bo" / "tr_sesion.json")
    if not tr:
        return [(f"tr:sinestado:{fecha}:{ventana}",
                 "Trade Republic: no hay estado de la sesión (no corrió la comprobación). Revisa la VM.")]
    estado = tr.get("estado")
    if estado == "caducada":
        return [(f"tr:caducada:{fecha}:{ventana}",
                 "Trade Republic: la sesión HA CADUCADO. Entra en la aplicación antes de las 23:00 (o usa "
                 "trade_republic/renovar_sesion.ps1): la lectura de la cartera es a las 23:05.")]
    if estado == "aviso":
        return [(f"tr:aviso:{fecha}:{ventana}",
                 f"Trade Republic: la sesión caduca el {_hora(tr.get('utilizable_hasta_utc'))} y no llega a la próxima "
                 f"lectura de la cartera ({_hora(tr.get('proxima_lectura_utc'))}). Entra en la aplicación antes de las "
                 "23:00 para renovarla.")]
    if estado in ("sin_sesion", "error"):
        return [(f"tr:{estado}:{fecha}:{ventana}",
                 f"Trade Republic: no se pudo leer la sesión ({estado}"
                 + (f", {tr['detalle']}" if tr.get("detalle") else "") + "). Renuévala desde el portátil y, si sigue, "
                 "revisa el acceso de la VM a Key Vault.")]
    return []


def avisos_agentes(inter: Path, fecha: str) -> list[tuple[str, str]]:
    a = leer_json(inter / "estado" / "fo" / f"agentes_{fecha}.json")
    out = []
    if a and (a.get("fallidos") or a.get("sin_empezar")):
        partes = []
        if a.get("fallidos"):
            partes.append("fallaron " + ", ".join(sorted(a["fallidos"])))
        if a.get("sin_empezar"):
            partes.append(f"no empezaron {', '.join(a['sin_empezar'])} ({a.get('motivo', '')})")
        out.append((f"agentes:{fecha}", f"Agentes del {fecha}: {len(a.get('con_decision', []))} con recomendación; "
                    + "; ".join(partes) + "."))
    return out


def avisos_gasto_api(inter: Path, fecha: str) -> list[tuple[str, str]]:
    g = leer_json(inter / "estado" / "fo" / "gasto_api.json")
    if not g:
        return []
    out = []
    mes = str(g.get("fecha", fecha))[:7]
    tope, gastado = float(g.get("tope_mes_usd") or 0), float(g.get("gasto_mes_usd") or 0)
    for u in UMBRALES_API:
        if tope and gastado >= u * tope:
            out = [(f"api:{int(u * 100)}:{mes}",
                    f"API de Claude: llevas {gastado:.2f} $ de {tope:.2f} $ este mes ({gastado / tope:.0%}). "
                    + ("Al llegar al tope el lanzador no empieza más valores." if u < 1 else
                       "Tope alcanzado: no se analizarán más valores este mes salvo que lo subas (desviación del plan)."))]
    proy = float(g.get("proyeccion_mes_usd") or 0)
    if tope and proy > tope and gastado < UMBRALES_API[0] * tope:
        out.append((f"api:proyeccion:{mes}", f"API de Claude: a este ritmo el mes acabaría en {proy:.2f} $ "
                    f"(tope {tope:.2f} $). Algún día podría quedar sin analizar."))
    if any("sin_saldo" in str(t) for t in g.get("errores_hoy", [])):
        out.append((f"api:sinsaldo:{fecha}", "API de Claude: SIN SALDO. Recarga créditos en console.anthropic.com "
                    "(Billing) o activa la recarga automática."))
    return out


def avisos_rutina(inter: Path, fecha: str, ventana: str) -> list[tuple[str, str]]:
    r = leer_json(inter / "estado" / "vm" / f"rutina_{ventana}_{fecha}.json")
    out = []
    for paso in (r or {}).get("pasos", []):
        if paso.get("resultado") not in ("bien", "parada", "omitido"):
            u = paso.get("unidad", "?")
            base = u.split("@")[0]
            if paso.get("resultado") == "sin_tiempo":
                out.append((f"rutina:{ventana}:{fecha}:{u}",
                            f"Rutina de {('mañana' if ventana == 'manana' else ventana)}: no dio tiempo a «{NOMBRES_PASO.get(base, u)}» "
                            "antes del apagado. Lánzala a mano en la próxima ventana o con la VM encendida a mano."))
                continue
            out.append((f"rutina:{ventana}:{fecha}:{u}",
                        f"Rutina de {('mañana' if ventana == 'manana' else ventana)}: falló «{NOMBRES_PASO.get(base, u)}» "
                        f"(código {paso.get('codigo')}). Mira: journalctl -u {u}.service"))
    return out


def avisos_vm(inter: Path, fecha: str, ventana: str) -> list[tuple[str, str]]:
    out = []
    az = leer_json(inter / "estado" / "vm" / "gasto_azure.json")
    if az and az.get("presupuesto_eur"):
        mes, gastado, pres = str(az.get("mes", fecha[:7])), float(az.get("gasto_mes") or 0), float(az["presupuesto_eur"])
        if gastado >= pres:
            out.append((f"azure:100:{mes}", f"Azure: {gastado:.2f} {az.get('moneda', '€')} este mes, por encima del "
                        f"presupuesto ({pres:.2f}). Revisa que la VM se apaga (Logic Apps) y el disco."))
        elif gastado >= 0.8 * pres:
            out.append((f"azure:80:{mes}", f"Azure: {gastado:.2f} {az.get('moneda', '€')} este mes "
                        f"({gastado / pres:.0%} del presupuesto)."))
    res = leer_json(inter / "estado" / "vm" / "respaldo.json")
    if res and res.get("fallos"):
        out.append((f"respaldo:{fecha}:{ventana}", f"Copia de seguridad: {res['fallos']} archivos sin subir a Azure "
                    "Blob. Se reintentará en la próxima ventana."))
    dia = leer_json(inter / "estado" / "vm" / "diario.json")
    if dia and dia.get("rechazados"):
        for nombre, motivo in sorted(dia["rechazados"].items()):
            out.append((f"diario:{nombre}:{dia.get('huella_rechazada', {}).get(nombre, fecha)}",
                        f"Diario: no se ha copiado tu {nombre} porque {motivo}. El diario solo se amplía: añade una "
                        "fila con la corrección en vez de cambiar o borrar filas, y vuelve a subirlo."))
    return out


def avisos_parada(inter: Path, fecha: str) -> list[tuple[str, str]]:
    d = leer_json(inter / "parada" / "lod2" / "estado.json")
    if d and d.get("parar") is True:
        return [(f"parada:{fecha}", "Gestión del riesgo de modelo: la segunda línea ha PARADO las recomendaciones ("
                 + "; ".join(d.get("motivos", []))[:600]
                 + "). Mientras siga así, los agentes no darán recomendaciones nuevas.")]
    return []


def componer(ventana: str, fecha: str, inter: Path, solo: str | None = None) -> list[tuple[str, str]]:
    if solo == "sesion":
        return avisos_sesion(inter, fecha, ventana)
    if ventana == "manana":                     # por la mañana solo el PDF: lo demás se avisó la noche anterior
        return avisos_rutina(inter, fecha, ventana)
    avisos = avisos_sesion(inter, fecha, ventana) + avisos_rutina(inter, fecha, ventana) + avisos_vm(inter, fecha, ventana)
    if ventana == "noche":
        avisos += avisos_agentes(inter, fecha) + avisos_gasto_api(inter, fecha) + avisos_parada(inter, fecha)
    return avisos


def filtrar_nuevos(avisos: list[tuple[str, str]], registro: dict) -> list[tuple[str, str]]:
    vistos, out = set(registro), []
    for clave, texto in avisos:
        if clave not in vistos:
            vistos.add(clave)
            out.append((clave, texto))
    return out


def guardar_registro(ruta: Path, registro: dict, nuevos: list[tuple[str, str]]) -> None:
    ahora = datetime.now(timezone.utc)
    for clave, _ in nuevos:
        registro[clave] = ahora.isoformat(timespec="seconds")
    limite = ahora - timedelta(days=CONSERVAR_DIAS)
    registro = {k: v for k, v in registro.items() if datetime.fromisoformat(v) >= limite}
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(registro, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(ruta)


def fecha_de_la_ventana(ventana: str, ahora: datetime | None = None) -> str:
    """La noche se refiere al día de hoy; la mañana, a la noche laborable anterior (la de los agentes del PDF de esa
    mañana: el lunes, la del viernes), como rutina.sh."""
    ahora = (ahora or datetime.now(timezone.utc)).astimezone(ZONA)
    if ventana == "manana":
        d = ahora.date() - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        return d.isoformat()
    return ahora.date().isoformat()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Avisos al móvil por Telegram (solo lo nuevo)")
    ap.add_argument("--ventana", choices=VENTANAS, required=True)
    ap.add_argument("--fecha", help="por defecto, la de la ventana (la mañana mira el día de anoche)")
    ap.add_argument("--intercambio", default=str(INTERCAMBIO))
    ap.add_argument("--solo", choices=("sesion",), help="solo el aviso de la sesión de Trade Republic")
    ap.add_argument("--simulado", action="store_true", help="imprime los avisos y no envía ni registra nada")
    args = ap.parse_args(argv)
    inter = Path(args.intercambio)
    fecha = args.fecha or fecha_de_la_ventana(args.ventana)
    date.fromisoformat(fecha)
    ruta = inter / "telegram" / "avisos_enviados.json"
    registro = leer_json(ruta) or {}
    nuevos = filtrar_nuevos(componer(args.ventana, fecha, inter, args.solo), registro)
    if not nuevos:
        print("Nada nuevo que avisar.")
        return 0
    texto = "Sistema 2 · avisos\n\n" + "\n\n".join(f"• {t}" for _, t in nuevos)
    if args.simulado:
        print(texto)
        return 0
    from n8n_telegram import telegram
    try:
        telegram.enviar_mensaje(texto)
    except telegram.ErrorTelegram as exc:
        print(f"No se pudieron enviar los avisos: {exc}", file=sys.stderr)
        return 4
    guardar_registro(ruta, registro, nuevos)
    print(f"{len(nuevos)} avisos enviados.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
