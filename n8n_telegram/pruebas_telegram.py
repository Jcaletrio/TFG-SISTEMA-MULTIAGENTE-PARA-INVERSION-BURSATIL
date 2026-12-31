"""
Pruebas sin red del envío por Telegram, del PDF diario y de los avisos (con un servidor falso de la Bot API).

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de sellar (27/12/2026) y en cada cambio de la carpeta n8n_telegram
Lee: recomendaciones, estados y cabeza de la LoD3 fabricados
Escribe: carpeta temporal (sale con 1 si algo falla)

Comprueba:
  · envío: texto plano, mensajes largos partidos, reintento cuando Telegram pide esperar (429), documento en
    multipart, y que el token no aparece en ningún mensaje de error;
  · PDF: se genera con las recomendaciones ordenadas, la escala en español, el estado de la sesión y la cabeza de la
    LoD3 al pie; un texto del modelo con marcado de reportlab o caracteres de control no rompe nada ni se interpreta;
    no lleva ninguna métrica en sombra (H4); se envía una sola vez por fecha;
  · avisos: sesión caducada o a punto, agentes que fallaron, gasto al 80 % y sin saldo, pasos de la rutina que
    fallaron, diario rechazado y parada; cada aviso solo una vez; nada que avisar, ningún mensaje.

Uso: PYTHONPATH=. python -m n8n_telegram.pruebas_telegram
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from n8n_telegram import avisos as av
from n8n_telegram import pdf_diario as pdf
from n8n_telegram import telegram as tg

TOKEN = "123456789:AAH-esto_es_un_token_de_prueba_largo_0123456"


def a3_patron(texto: str) -> bool:
    """El mismo patrón que auditoria_lod3.PATRON_CABEZA (copiado: este paquete no importa nada de tfg)."""
    import re
    return bool(re.search(r"LoD3 · eslabón (\d+) · [^·]+ · ([0-9a-f]{16})", texto))
PEDIDAS: list[tuple[str, bytes, str]] = []
RESPUESTAS: list[tuple[int, dict]] = []


class Falso(BaseHTTPRequestHandler):
    def do_POST(self):                                            # noqa: N802
        n = int(self.headers.get("Content-Length", 0))
        cuerpo = self.rfile.read(n)
        PEDIDAS.append((self.path, cuerpo, self.headers.get("Content-Type", "")))
        codigo, datos = RESPUESTAS.pop(0) if RESPUESTAS else (200, {"ok": True, "result": {}})
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(datos).encode())

    def log_message(self, *a):
        pass


def rec(carpeta: Path, fecha: str, valor: str, rating: str, extra: str = "") -> None:
    d = carpeta / "recomendaciones" / fecha
    d.mkdir(parents=True, exist_ok=True)
    decision = (f"**Rating**: {rating}\n\n**Executive Summary**: Resumen de {valor}. {extra}\n\n"
                f"**Investment Thesis**: Tesis de {valor}.\n\n**Price Target**: 123.4\n\n**Time Horizon**: 3 semanas\n\n"
                f"**Horizon (sessions)**: 15\n\n**Conviction**: medium\n\n**Thesis Pillars**:\n- Pilar uno\n- Pilar dos\n\n"
                f"**Invalidation Conditions**:\n- Cierre bajo 100\n\n**Catalysts**:\n- Resultados")
    (d / f"{valor}.json").write_text(json.dumps({"fecha": fecha, "valor": valor, "rating": rating,
                                                 "decision_pm": decision, "plan_trader": "Plan del trader " * 50,
                                                 "segundos": 300}), encoding="utf-8")


def main() -> int:
    fallos: list[str] = []

    def ok(c: bool, t: str) -> None:
        print(("  ✔ " if c else "  ✘ ") + t)
        if not c:
            fallos.append(t)

    srv = HTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ.update(TFG_TELEGRAM_TOKEN=TOKEN, TFG_TELEGRAM_CHAT="555",
                      TFG_TELEGRAM_API=f"http://127.0.0.1:{srv.server_port}")
    tg.time.sleep = lambda s: None                                 # sin esperas en las pruebas

    # Envío
    n = tg.enviar_mensaje("línea\n" * 1200)
    cuerpos = [json.loads(c) for p, c, _ in PEDIDAS if p.endswith("/sendMessage")]
    ok(n == 2 and all(len(c["text"]) <= 4096 for c in cuerpos) and all("parse_mode" not in c for c in cuerpos),
       "mensaje largo partido en trozos de 4.096 como mucho, en texto plano")
    PEDIDAS.clear()
    RESPUESTAS.extend([(429, {"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 3}}),
                       (200, {"ok": True})])
    tg.enviar_mensaje("hola")
    ok(len(PEDIDAS) == 2, "si Telegram pide esperar (429), espera y repite")
    RESPUESTAS.extend([(401, {"ok": False, "description": "Unauthorized"})])
    try:
        tg.enviar_mensaje("hola")
        error = ""
    except tg.ErrorTelegram as exc:
        error = str(exc)
    ok("401" in error and TOKEN not in error, "un error se informa sin el token")

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        inter, cabeza = t / "intercambio", t / "lod3" / "publico" / "cabeza.txt"
        fecha = "2027-01-12"
        rec(inter, fecha, "NVDA", "Overweight", extra="<font color='red'>marcado</font> & \x07 \u202e")
        rec(inter, fecha, "INTC", "Sell")
        rec(inter, fecha, "ORCL", "Buy")
        (inter / "estado" / "fo").mkdir(parents=True)
        (inter / "estado" / "fo" / f"agentes_{fecha}.json").write_text(json.dumps(
            {"con_decision": ["NVDA", "INTC", "ORCL"], "fallidos": {"AMD": "APIError: x"}, "sin_empezar": ["QNC"],
             "motivo": "hora límite 23:05"}))
        (inter / "estado" / "bo").mkdir(parents=True)
        hasta = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat(timespec="minutes")
        (inter / "estado" / "bo" / "tr_sesion.json").write_text(json.dumps(
            {"estado": "aviso", "utilizable_hasta_utc": hasta, "proxima_lectura_utc": hasta}))
        cabeza.parent.mkdir(parents=True)
        cabeza.write_text("LoD3 · eslabón 7 · 2027-01-12T06:55:00Z · 0123456789abcdef\n")
        datos = pdf.reunir(fecha, inter, cabeza)
        ok([r["valor"] for r in datos["recomendaciones"]] == ["ORCL", "NVDA", "INTC"],
           "recomendaciones ordenadas de compra a venta")
        ok(datos["recomendaciones"][1]["campos"]["Thesis Pillars"] == ["Pilar uno", "Pilar dos"]
           and datos["recomendaciones"][1]["campos"]["Conviction"] == "medium", "campos de tesis del PM leídos")
        lineas = pdf.lineas_estado(datos)
        ok(any("3 de 5" in x and "AMD" in x and "QNC" in x for x in lineas) and any("renuévala hoy" in x for x in lineas),
           "estado: valores con recomendación, fallidos, sin empezar y sesión a punto de caducar")
        salida = t / "rec.pdf"
        pdf.construir_pdf(datos, salida)
        ok(salida.is_file() and salida.read_bytes()[:5] == b"%PDF-", "el PDF se genera aunque un texto traiga marcado")
        try:
            from pypdf import PdfReader
            texto = "\n".join(p.extract_text() for p in PdfReader(str(salida)).pages)
            ok("Sobreponderar" in texto and "(Overweight)" not in texto and "0123456789abcdef" in texto
               and "<font" in texto,
               "el PDF lleva la escala en español, la cabeza de la LoD3 al pie y el marcado como texto (no interpretado)")
            ok("123,40 USD" in texto and "media" in texto and "Horizonte: 15 sesiones" in texto
               and "not provided" not in texto and "medium" not in texto,
               "el PDF lleva el precio objetivo con su moneda, la convicción y el horizonte, en español")
            ok(not any(x in texto for x in ("VaR", "Expected Shortfall", "Sharpe", "drawdown", "cortacircuitos", "límites de riesgo", "alerta de la cartera")),
               "el PDF no lleva ninguna métrica en sombra (H4)")
        except ImportError:
            print("  (sin pypdf: no se revisa el texto del PDF)")
        PEDIDAS.clear()
        rc1 = pdf.main(["--fecha", fecha, "--intercambio", str(inter), "--cabeza", str(cabeza), "--enviar"])
        rc2 = pdf.main(["--fecha", fecha, "--intercambio", str(inter), "--cabeza", str(cabeza), "--enviar"])
        docs = [x for x in PEDIDAS if x[0].endswith("/sendDocument")]
        ok((inter / "telegram" / fecha / "recomendaciones_2027-01-13.pdf").is_file()
           and not (inter / "telegram" / fecha / f"recomendaciones_{fecha}.pdf").exists(),
           "el PDF de la noche del martes 12/01 se llama con el día de su sesión (miércoles 13/01)")
        ok(pdf.nombre_pdf("2027-01-08") == "recomendaciones_2027-01-11.pdf",
           "el PDF de la noche del viernes se llama con el lunes")
        ok(pdf.plan_trader_es("**Action**: Sell\n\n**Reasoning**: Porque sí.\n\n**Entry Price**: 1234.5\n\n"
                              "**Stop Loss**: 165.0\n\n**Position Sizing**: La mitad.\n\nFINAL TRANSACTION PROPOSAL: **SELL**")
           == [("Acción", "Vender"), ("Precio de entrada", "1.234,50"), ("Stop de pérdidas", "165,00"),
               ("Tamaño de la posición", "La mitad."), ("Razonamiento", "Porque sí.")]
           and pdf.plan_trader_es("Plan libre. FINAL TRANSACTION PROPOSAL: **HOLD**") == [("", "Plan libre.")],
           "el plan del trader va con títulos en español, números con coma y sin la propuesta final en inglés")
        ok(rc1 == rc2 == 0 and len(docs) == 1 and docs[0][2].startswith("multipart/form-data")
           and b"%PDF-" in docs[0][1], "el PDF sale una sola vez por fecha, como documento")
        pie = docs[0][1].split(b'name="caption"\r\n\r\n', 1)[1].split(b"\r\n--", 1)[0].decode()
        ok("ORCL: Comprar" in pie and "LoD3 · eslabón 7" in pie,
           "el texto del mensaje lleva las recomendaciones y la cabeza de la LoD3 (queda en la exportación del chat)")
        ok(a3_patron(pie), "la cabeza del mensaje tiene el formato que verifica auditoria_lod3")
        ok(pdf.main(["--fecha", "2027-01-13", "--intercambio", str(inter), "--cabeza", str(cabeza)]) == 2,
           "sin recomendaciones, ni parada, ni registro de los agentes: no hay PDF (código 2)")

        # Avisos
        (inter / "estado" / "fo" / "gasto_api.json").write_text(json.dumps(
            {"fecha": fecha, "gasto_mes_usd": 29.0, "tope_mes_usd": 35.0, "proyeccion_mes_usd": 30.0,
             "errores_hoy": ["sin_saldo"]}))
        (inter / "estado" / "vm").mkdir(parents=True)
        (inter / "estado" / "vm" / f"rutina_noche_{fecha}.json").write_text(json.dumps(
            {"pasos": [{"unidad": "tfg-fo-agentes", "codigo": 3, "resultado": "bien"},
                       {"unidad": "tfg-fo-referencias", "codigo": 1, "resultado": "fallo"}]}))
        (inter / "estado" / "vm" / "diario.json").write_text(json.dumps(
            {"rechazados": {"diario_decisiones.csv": "la línea 3 ha cambiado"},
             "huella_rechazada": {"diario_decisiones.csv": "abc"}}))
        (inter / "parada" / "lod2").mkdir(parents=True)
        (inter / "parada" / "lod2" / "estado.json").write_text(json.dumps({"parar": True, "motivos": ["sello roto"]}))
        lista = av.componer("noche", fecha, inter)
        claves = [c for c, _ in lista]
        ok(any(c.startswith("tr:aviso") for c in claves) and f"agentes:{fecha}" in claves and "api:80:2027-01" in claves
           and f"api:sinsaldo:{fecha}" in claves and f"rutina:noche:{fecha}:tfg-fo-referencias" in claves
           and not any("tfg-fo-agentes" in c for c in claves) and f"parada:{fecha}" in claves
           and any(c.startswith("diario:") for c in claves),
           "avisos: sesión, agentes, gasto al 80 % y sin saldo, paso fallido (no el que salió con 3), diario y parada")
        ok(not any("VaR" in x or "riesgo de la cartera" in x for _, x in lista), "los avisos no llevan nada en sombra")
        PEDIDAS.clear()
        rc1 = av.main(["--ventana", "noche", "--fecha", fecha, "--intercambio", str(inter)])
        rc2 = av.main(["--ventana", "noche", "--fecha", fecha, "--intercambio", str(inter)])
        msgs = [x for x in PEDIDAS if x[0].endswith("/sendMessage")]
        ok(rc1 == rc2 == 0 and len(msgs) == 1, "cada aviso se envía una sola vez (la segunda vez no hay nada nuevo)")
        (inter / "estado" / "bo" / "tr_sesion.json").write_text(json.dumps({"estado": "caducada"}))
        nuevos = av.filtrar_nuevos(av.componer("manana", "2027-01-12", inter, "sesion"),
                                   json.loads((inter / "telegram" / "avisos_enviados.json").read_text()))
        ok(len(nuevos) == 1 and "HA CADUCADO" in nuevos[0][1], "sesión caducada en la ventana siguiente: aviso nuevo")
        ok(av.fecha_de_la_ventana("manana", datetime(2027, 1, 12, 6, 40, tzinfo=timezone.utc)) == "2027-01-11"
           and av.fecha_de_la_ventana("noche", datetime(2027, 1, 12, 21, 40, tzinfo=timezone.utc)) == "2027-01-12",
           "la mañana mira la noche anterior; la noche, el mismo día")
    srv.shutdown()
    print("Resultado:", "todo correcto" if not fallos else f"{len(fallos)} fallos")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
