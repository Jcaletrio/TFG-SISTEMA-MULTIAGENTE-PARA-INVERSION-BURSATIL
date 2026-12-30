"""
PDF diario de recomendaciones para el humano y su envío por Telegram.

Oficina: Mensajería (infraestructura) · Línea: fuera de las líneas; entrega al humano lo que el Front Office ya decidió
Propietario: usuario tfg-tg de la VM
Cuándo corre: cada mañana laborable a las 08:00 (tfg-tg-pdf@<fecha>, ventana de 07:45): las recomendaciones para la
  sesión de ese día, que decidieron los agentes la noche laborable anterior (<fecha>) con su cierre; el lunes, las del
  viernes
Lee: intercambio/recomendaciones/<fecha>/<valor>.json (rating, decisión del Portfolio Manager y plan del trader),
  intercambio/estado/fo/agentes_<fecha>.json (cuántos valores tienen decisión), intercambio/parada/lod2/estado.json
  y parada/fo/ultima.txt (si la segunda línea paró las recomendaciones), intercambio/estado/bo/tr_sesion.json
  (caducidad de la sesión de Trade Republic) y lod3/publico/cabeza.txt (cabeza de la cadena de la auditoría)
Escribe: intercambio/telegram/<fecha>/recomendaciones_<fecha>.pdf y intercambio/telegram/enviados.json

Qué lleva y qué no (H4, humano en el bucle): lleva solo lo que el sistema evaluado le da al humano: la recomendación
del Portfolio Manager de cada valor, con su tesis, y el plan del trader. No lleva ninguna métrica en sombra: ni riesgo,
ni límites, ni alertas de la cartera, ni modelos de referencia, ni rendimiento. Al pie, una línea con la cabeza de la
cadena de huellas de la LoD3: así queda anclada fuera de la VM (en Telegram) y nadie de la VM puede reescribirla.

Los textos de los agentes son salidas de un modelo: se escapan antes de maquetarlos (no pueden inyectar marcado de
reportlab) y se recortan si son desmesurados. La cabeza de la LoD3 va también en el texto del mensaje.

Uso (como tfg-tg):
  python -m n8n_telegram.pdf_diario --fecha 2027-01-12 --enviar
  python -m n8n_telegram.pdf_diario --fecha 2027-01-12 --salida /tmp/prueba.pdf      (sin enviar)
Códigos de salida: 0 hecho · 2 no hay recomendaciones ni parada que contar · 4 no se pudo enviar.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("Europe/Madrid")
INTERCAMBIO = Path("/srv/tfg/intercambio")
CABEZA = Path("/srv/tfg/lod3/publico/cabeza.txt")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
ESCALA_ES = {"Buy": "Comprar", "Overweight": "Sobreponderar", "Hold": "Mantener",
             "Underweight": "Infraponderar", "Sell": "Vender"}
ORDEN = ["Buy", "Overweight", "Hold", "Underweight", "Sell"]
MAX_CAMPO = 6000
MAX_PLAN = 2500
CAMPO = re.compile(r"^\*\*(?P<nombre>[^*]+)\*\*:\s*(?P<valor>.*)$")


def leer_json(ruta: Path) -> dict | None:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def campos_pm(texto: str) -> dict[str, object]:
    """Campos de la decisión del PM tal como la escribe render_pm_decision (**Campo**: valor y listas «- »)."""
    campos: dict[str, object] = {}
    actual = None
    for linea in (texto or "").splitlines():
        m = CAMPO.match(linea.strip())
        if m:
            actual = m.group("nombre").strip()
            valor = m.group("valor").strip()
            campos[actual] = valor if valor else []
        elif actual and linea.strip().startswith("- ") and isinstance(campos.get(actual), list):
            campos[actual].append(linea.strip()[2:])
        elif actual and linea.strip() and isinstance(campos.get(actual), str):
            campos[actual] = f"{campos[actual]} {linea.strip()}"
    return campos


def recortar(texto: str, maximo: int) -> str:
    texto = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069]", "", str(texto or ""))
    return texto if len(texto) <= maximo else texto[:maximo].rstrip() + " […] (texto completo en Obsidian)"


def p(texto: str) -> str:
    """Texto de un modelo, listo para un Paragraph de reportlab (escapado, con saltos de línea)."""
    return escape(texto).replace("\n", "<br/>")


def reunir(fecha: str, intercambio: Path, cabeza: Path) -> dict:
    carpeta = intercambio / "recomendaciones" / fecha
    recs = []
    for f in sorted(carpeta.glob("*.json")) if carpeta.is_dir() else []:
        r = leer_json(f)
        if r and r.get("fecha") == fecha and r.get("valor"):
            r["campos"] = campos_pm(r.get("decision_pm", ""))
            recs.append(r)
    recs.sort(key=lambda r: (ORDEN.index(r["rating"]) if r.get("rating") in ORDEN else 9, r["valor"]))
    parada = leer_json(intercambio / "parada" / "lod2" / "estado.json") or {}
    motivo_parada = ""
    if (intercambio / "parada" / "fo" / "ultima.txt").is_file():
        motivo_parada = (intercambio / "parada" / "fo" / "ultima.txt").read_text(encoding="utf-8", errors="replace")
    return {"fecha": fecha, "recomendaciones": recs,
            "agentes": leer_json(intercambio / "estado" / "fo" / f"agentes_{fecha}.json") or {},
            "parada": parada, "motivo_parada": motivo_parada.strip()[:1500],
            "tr": leer_json(intercambio / "estado" / "bo" / "tr_sesion.json") or {},
            "cabeza": cabeza.read_text(encoding="utf-8").strip()[:200] if cabeza.is_file() else ""}


def parada_activa(datos: dict) -> bool:
    """Si los agentes se suspendieron esa noche. Manda lo que decidió el Front Office esa noche (parada/fo/ultima.txt,
    que empieza por su fecha): el PDF sale a la mañana siguiente, cuando la LoD2 ya puede haber cambiado de estado. Sin
    decisión de esa fecha, el estado de la LoD2."""
    decision = datos.get("motivo_parada") or ""
    if decision[:10] == datos["fecha"]:
        return "SUSPENDIDAS" in decision.split("\n", 1)[0]
    return datos["parada"].get("parar") is True


def sesion_del_pdf(fecha: str) -> date:
    """La sesión para la que son las recomendaciones de la noche `fecha`: el siguiente día laborable."""
    d = date.fromisoformat(fecha) + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def dia_txt(d: date, anio: bool = True) -> str:
    return f"{DIAS[d.weekday()]} {d.strftime('%d/%m/%Y' if anio else '%d/%m')}"


def lineas_estado(datos: dict) -> list[str]:
    """Estado operativo (no métricas en sombra): agentes, parada de la LoD2 y sesión de Trade Republic."""
    a = datos["agentes"]
    out = []
    if a:
        n_ok, n_total = len(a.get("con_decision", [])), len(a.get("con_decision", [])) + len(a.get("fallidos", {})) + len(a.get("sin_empezar", []))
        txt = f"Agentes: {n_ok} de {n_total} valores con recomendación."
        if a.get("fallidos"):
            txt += f" Fallaron: {', '.join(sorted(a['fallidos']))}."
        if a.get("sin_empezar"):
            txt += f" Sin empezar ({a.get('motivo', '')}): {', '.join(a['sin_empezar'])}."
        out.append(txt)
    else:
        out.append("Agentes: no hay registro de su ejecución de anoche.")
    out.append("Parada de la segunda línea: ACTIVA; hoy no hay recomendaciones nuevas." if parada_activa(datos)
               else "Parada de la segunda línea: no.")
    tr = datos["tr"]
    if tr.get("estado") in ("ok", "aviso") and tr.get("utilizable_hasta_utc"):
        hasta = datetime.fromisoformat(tr["utilizable_hasta_utc"]).astimezone(ZONA).strftime("%d/%m %H:%M")
        out.append(f"Sesión de Trade Republic: utilizable hasta {hasta}"
                   + (" — renuévala hoy." if tr["estado"] == "aviso" else "."))
    elif tr.get("estado") == "caducada":
        out.append("Sesión de Trade Republic: CADUCADA — entra hoy en la aplicación antes de las 22:00.")
    elif tr:
        out.append(f"Sesión de Trade Republic: {tr.get('estado', 'desconocida')}.")
    return out


def construir_pdf(datos: dict, salida: Path) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    estilos = getSampleStyleSheet()
    base = ParagraphStyle("base", parent=estilos["BodyText"], fontName="Helvetica", fontSize=9.5, leading=12.5,
                          alignment=TA_LEFT)
    peque = ParagraphStyle("peque", parent=base, fontSize=8, leading=10, textColor=colors.HexColor("#555555"))
    titulo = ParagraphStyle("titulo", parent=estilos["Title"], fontName="Helvetica-Bold", fontSize=16, leading=20,
                            alignment=TA_LEFT, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=estilos["Heading2"], fontName="Helvetica-Bold", fontSize=12, leading=15,
                        spaceBefore=8, spaceAfter=4)
    h3 = ParagraphStyle("h3", parent=base, fontName="Helvetica-Bold", fontSize=9.5, spaceBefore=5, spaceAfter=1)

    fecha_txt = date.fromisoformat(datos["fecha"]).strftime("%d/%m/%Y")
    sesion = sesion_del_pdf(datos["fecha"])
    ahora = datetime.now(ZONA).strftime("%d/%m/%Y %H:%M")
    cuerpo = [Paragraph(f"Sistema 2 · Recomendaciones del día · {dia_txt(sesion)}", titulo),
              Paragraph(f"Para la sesión del {dia_txt(sesion)}: las decidieron los agentes la noche del "
                        f"{dia_txt(date.fromisoformat(datos['fecha']))}, con el cierre de ese día. Generado el {ahora} "
                        "(Madrid). Decides tú: el sistema no envía órdenes. Anota cada decisión en tu diario antes de "
                        "operar.", peque), Spacer(1, 4 * mm)]
    for linea in lineas_estado(datos):
        cuerpo.append(Paragraph(p(linea), base))
    if parada_activa(datos) and datos["motivo_parada"]:
        cuerpo.append(Paragraph("Motivo de la parada: " + p(recortar(datos["motivo_parada"], 1500)), peque))
    cuerpo.append(Spacer(1, 4 * mm))

    recs = datos["recomendaciones"]
    if recs:
        filas = [["Valor", "Recomendación", "Convicción", "Horizonte (sesiones)", "Precio objetivo"]]
        for r in recs:
            c = r["campos"]
            filas.append([r["valor"], f"{ESCALA_ES.get(r['rating'], r['rating'])} ({r['rating']})",
                          str(c.get("Conviction", "—"))[:20], str(c.get("Horizon (sessions)", "—"))[:20],
                          str(c.get("Price Target", "—"))[:24]])
        t = Table(filas, colWidths=[22 * mm, 48 * mm, 26 * mm, 36 * mm, 38 * mm], repeatRows=1)
        t.setStyle(TableStyle([
            ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9), ("FONT", (0, 1), (-1, -1), "Helvetica", 9),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF4")),
            ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#4A6378")),
            ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#CCCCCC")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        cuerpo.append(t)
        for r in recs:
            c = r["campos"]
            bloque = [Paragraph(f"{escape(r['valor'])} · {escape(ESCALA_ES.get(r['rating'], r['rating']))} "
                                f"({escape(r['rating'])})", h2)]
            for nombre, etiqueta in (("Executive Summary", "Resumen"), ("Investment Thesis", "Tesis"),
                                     ("Time Horizon", "Horizonte")):
                if c.get(nombre):
                    bloque += [Paragraph(etiqueta, h3), Paragraph(p(recortar(c[nombre], MAX_CAMPO)), base)]
            for nombre, etiqueta in (("Thesis Pillars", "Pilares de la tesis"),
                                     ("Invalidation Conditions", "Qué la invalidaría"), ("Catalysts", "Catalizadores")):
                v = c.get(nombre)
                if isinstance(v, list) and v:
                    bloque += [Paragraph(etiqueta, h3)] + [Paragraph("• " + p(recortar(x, 800)), base) for x in v[:12]]
            if not c:
                bloque += [Paragraph("Decisión del Portfolio Manager", h3),
                           Paragraph(p(recortar(r.get("decision_pm", ""), MAX_CAMPO)), base)]
            if r.get("plan_trader"):
                bloque += [Paragraph("Plan del trader", h3), Paragraph(p(recortar(r["plan_trader"], MAX_PLAN)), peque)]
            cuerpo.append(PageBreak())
            cuerpo.append(KeepTogether(bloque[:3]))
            cuerpo.extend(bloque[3:])
    else:
        cuerpo.append(Paragraph("No hay recomendaciones para hoy.", base))

    pie_texto = datos["cabeza"] or "LoD3 · sin cabeza de cadena publicada"

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(15 * mm, 9 * mm, pie_texto)
        canvas.drawRightString(195 * mm, 9 * mm, f"{doc.page}")
        canvas.restoreState()

    salida.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(salida), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=16 * mm, title=f"Recomendaciones del día {sesion:%d/%m/%Y} (noche del {fecha_txt})",
                            author="Sistema 2 (TFG)")
    doc.build(cuerpo, onFirstPage=pie, onLaterPages=pie)
    return salida


def resumen_texto(datos: dict) -> str:
    """Pie del mensaje: recomendaciones en una línea cada una y la cabeza de la LoD3, que así queda también en el texto
    del chat (la exportación JSON de Telegram guarda el texto, no el contenido del PDF) para auditoria_lod3 informe."""
    partes = [f"Recomendaciones del día · {dia_txt(sesion_del_pdf(datos['fecha']), anio=False)}"]
    for r in datos["recomendaciones"]:
        partes.append(f"{r['valor']}: {ESCALA_ES.get(r['rating'], r['rating'])}")
    cuerpo = "\n".join(partes)[:800]
    return cuerpo + (f"\n\n{datos['cabeza']}" if datos.get("cabeza") else "")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PDF diario de recomendaciones")
    ap.add_argument("--fecha", default=datetime.now(ZONA).date().isoformat())
    ap.add_argument("--intercambio", default=str(INTERCAMBIO))
    ap.add_argument("--cabeza", default=str(CABEZA))
    ap.add_argument("--salida", help="ruta del PDF; por defecto intercambio/telegram/<fecha>/recomendaciones_<fecha>.pdf")
    ap.add_argument("--enviar", action="store_true", help="enviar por Telegram (una sola vez por fecha)")
    ap.add_argument("--reenviar", action="store_true", help="enviar aunque ya se enviara (a mano)")
    args = ap.parse_args(argv)
    inter = Path(args.intercambio)
    datos = reunir(args.fecha, inter, Path(args.cabeza))
    if not datos["recomendaciones"] and not parada_activa(datos) and not datos["agentes"]:
        print(f"{args.fecha}: no hay recomendaciones, ni parada, ni registro de los agentes: no se genera el PDF.",
              file=sys.stderr)
        return 2
    salida = Path(args.salida) if args.salida else inter / "telegram" / args.fecha / f"recomendaciones_{args.fecha}.pdf"
    construir_pdf(datos, salida)
    print(f"PDF: {salida} ({len(datos['recomendaciones'])} recomendaciones)")
    if not args.enviar:
        return 0
    registro = inter / "telegram" / "enviados.json"
    enviados = leer_json(registro) or {}
    if args.fecha in enviados and not args.reenviar:
        print(f"El PDF del {args.fecha} ya se envió ({enviados[args.fecha]}); no se repite.")
        return 0
    from n8n_telegram import telegram
    try:
        telegram.enviar_documento(salida, resumen_texto(datos))
    except telegram.ErrorTelegram as exc:
        print(f"No se pudo enviar el PDF: {exc}", file=sys.stderr)
        return 4
    enviados[args.fecha] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    registro.parent.mkdir(parents=True, exist_ok=True)
    tmp = registro.with_suffix(".tmp")
    tmp.write_text(json.dumps(enviados, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(registro)
    print("Enviado por Telegram.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
