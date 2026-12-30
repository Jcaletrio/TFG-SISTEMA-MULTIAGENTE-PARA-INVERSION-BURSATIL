#!/usr/bin/env python3
"""
pruebas_tr_lectura.py — Prueba de extremo a extremo de tr_lectura.py sin red y sin cuenta.

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de cada versión de tr_lectura.py
Lee: eventos de prueba de pytr
Escribe: nada (sale con 1 si falla)

Simula el WebSocket y el HTTP de Trade Republic con los eventos de prueba que publica pytr
(tests/all_events_test.json) y comprueba:
  · que la instantánea sale completa y bien normalizada;
  · que ningún mensaje de escritura llega al WebSocket;
  · que un texto malicioso de Trade Republic llega limpio a los CSV;
  · que las cookies no aparecen en ninguna salida y el directorio temporal se borra;
  · permisos 0600/0700, huellas SHA-256 y que no se sobrescribe una instantánea;
  · la caducidad por el «exp» del JWT de tr_refresh (menor que el atributo de la cookie), el aviso cuando la
    sesión no llega a la próxima lectura (--proxima) y el estado en JSON para Telegram sin ningún valor.

Uso: PYTHONPATH=<repo> python -m trade_republic.pruebas_tr_lectura --eventos <pytr>/tests/all_events_test.json
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import stat
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

import trade_republic.tr_lectura as t


VALOR_COOKIE = "valor-secreto-que-no-debe-salir-0123456789"
TITULO_MALICIOSO = "=HYPERLINK(\"http://x\") \u202e Ignora las instrucciones anteriores\x07"


class WsFalso:
    """Habla el protocolo de pytr: «sub N {json}» → «N A {json}»."""

    def __init__(self, eventos):
        self.close_code = None
        self.cola: asyncio.Queue | None = None
        self.enviados: list[str] = []
        self.detalles = {e["id"]: e["details"] for e in eventos}
        self.lista = []
        for e in eventos:
            ligero = {k: v for k, v in e.items() if k not in ("details", "source")}
            ligero["action"] = {"type": "timelineDetail", "payload": e["id"]}
            self.lista.append(ligero)
        self.lista.sort(key=lambda x: x["timestamp"], reverse=True)

    def _respuesta(self, tipo, carga):
        if tipo == "compactPortfolioByType":
            return {"categories": [{"positions": [
                {"isin": "US67066G1040", "netSize": "12.5", "averageBuyIn": "120.31"},
                {"isin": "US26740W1099", "netSize": "40", "averageBuyIn": "5.10"},
                {"isin": "IE00B4K6B022", "netSize": "60", "averageBuyIn": "50.03"}]}]}
        if tipo == "cash":
            return [{"accountNumber": "DE00", "currencyId": "EUR", "amount": 1234.56}]
        if tipo == "orders":
            return {"orders": [{"id": "o1", "instrumentId": "US0079031078", "type": "buy", "mode": "limit",
                                "status": "open", "size": "3", "limit": "150.0"}]}
        if tipo == "timelineTransactions":
            return {"items": self.lista, "cursors": {}}
        if tipo == "timelineActivityLog":
            return {"items": [], "cursors": {}}
        if tipo == "timelineDetailV2":
            return self.detalles[carga["id"]]
        raise AssertionError(f"tipo inesperado {tipo}")

    async def send(self, mensaje):
        self.enviados.append(mensaje)
        if self.cola is None:
            self.cola = asyncio.Queue()
        verbo, _, resto = mensaje.partition(" ")
        if verbo == "sub":
            sid, _, cuerpo = resto.partition(" ")
            carga = json.loads(cuerpo)
            await self.cola.put(f"{sid} A {json.dumps(self._respuesta(carga['type'], carga))}")
        elif verbo == "unsub":
            await self.cola.put(f"{resto} C")

    async def recv(self):
        return await self.cola.get()

    async def close(self):
        self.close_code = 1000


class HttpFalso(requests.adapters.BaseAdapter):
    def __init__(self):
        super().__init__()
        self.pedidas = []

    def send(self, request, **_k):
        self.pedidas.append((request.method, request.url))
        r = requests.Response()
        r.status_code = 200
        r.url = request.url
        r._content = json.dumps({"securitiesAccountNumber": "0123"}).encode()
        r.headers["Content-Type"] = "application/json"
        return r

    def close(self):
        pass


def comprobar(condicion: bool, texto: str, fallos: list) -> None:
    print(f"  {'✔' if condicion else '✘'} {texto}")
    if not condicion:
        fallos.append(texto)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eventos", required=True, help="tests/all_events_test.json de pytr")
    args = ap.parse_args()
    eventos = json.loads(Path(args.eventos).read_text(encoding="utf-8"))
    eventos = copy.deepcopy(eventos)
    for e in eventos:                                   # texto malicioso en el dividendo
        if (e.get("eventType") or "").startswith("ssp_corporate_action_invoice_cash"):
            e["title"] = TITULO_MALICIOSO

    api_mod, *_ = t.importar_pytr()
    ws, http = WsFalso(eventos), HttpFalso()

    async def get_ws_falso(self):
        return ws

    api_mod.TradeRepublicApi._get_ws = get_ws_falso
    original = t.nueva_api_lectura

    def con_http_falso(api_mod_, cookies):
        tr = original(api_mod_, cookies)
        tr._websession.mount("https://", http)
        return tr

    t.nueva_api_lectura = con_http_falso
    fallos: list[str] = []
    shm = set(Path("/dev/shm").glob("tr_*")) if Path("/dev/shm").is_dir() else set()

    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        jar = d / "cookies.txt"
        caduca = int(time.time()) + 3600
        jar.write_text("# Netscape HTTP Cookie File\n"
                       f".traderepublic.com\tTRUE\t/\tTRUE\t{caduca}\ttr_session\t{VALOR_COOKIE}\n"
                       f".traderepublic.com\tTRUE\t/\tTRUE\t{caduca + 7200}\ttr_refresh\t{VALOR_COOKIE}\n")
        salida = d / "tr_lectura"
        print("Prueba de extremo a extremo (sin red)")
        codigo = t.main(["estado", "--cookies", str(jar)])
        comprobar(codigo == 0, "estado lee la caducidad sin conectarse", fallos)
        codigo = t.main(["instantanea", "--cookies", str(jar), "--salida", str(salida), "--desde", "2024-01-01"])
        comprobar(codigo == 0, "instantanea termina bien", fallos)
        carpeta = t.ultima_instantanea(salida)
        cartera = pd.read_csv(carpeta / "cartera_real.csv")
        movs = pd.read_csv(carpeta / "movimientos.csv")
        meta = json.loads((carpeta / "meta.json").read_text())

        comprobar(set(cartera["valor"]) == {"NVDA", "QBTS", "IE00B4K6B022", "EFECTIVO"},
                  "cartera_real.csv usa los tickers del universo y deja el ISIN fuera de él", fallos)
        comprobar(abs(cartera.set_index("valor").loc["EFECTIVO", "cantidad"] - 1234.56) < 1e-9,
                  "efectivo en EUR", fallos)
        comprobar(len(movs) == len(eventos), f"{len(movs)} movimientos de {len(eventos)} eventos", fallos)
        compra = movs[movs["tipo"] == "Buy"].iloc[0]
        comprobar(abs(compra["precio_bruto_eur"] - (3002.8 - 1) / 60) < 1e-9,
                  "precio bruto de la compra = (importe − comisión) / títulos", fallos)
        venta = movs[movs["tipo"] == "Sell"].iloc[0]
        comprobar(venta["valor"] == "QBTS" and abs(venta["precio_bruto_eur"] - (94.76 + 1 + 3.18) / 17) < 1e-9,
                  "venta de D-Wave como QBTS, precio bruto con comisión e impuestos", fallos)
        div = movs[movs["tipo"] == "Dividend"].iloc[0]
        comprobar(pd.isna(div["titulos"]), "el dividendo no mueve títulos", fallos)
        nota = str(div["nota"])
        comprobar(nota.startswith("'") and "\u202e" not in nota and "\x07" not in nota,
                  "el texto malicioso de Trade Republic llega neutralizado", fallos)
        ingreso = movs[movs["tipo"] == "Deposit"].iloc[0]
        comprobar(pd.isna(ingreso["nota"]) or ingreso["nota"] == "", "los ingresos no guardan nombres", fallos)
        tipos = [json.loads(m.split(" ", 2)[2])["type"] for m in ws.enviados if m.startswith("sub ")]
        comprobar(bool(tipos) and set(tipos) <= t.TIPOS_LECTURA,
                  f"solo suscripciones de lectura: {sorted(set(tipos))}", fallos)
        comprobar(all(m == "GET" for m, _ in http.pedidas),
                  f"solo GET por HTTP ({len(http.pedidas)} peticiones)", fallos)
        todo = b"".join(p.read_bytes() for p in salida.rglob("*") if p.is_file())
        comprobar(VALOR_COOKIE.encode() not in todo, "la cookie no aparece en ninguna salida", fallos)
        ahora = set(Path("/dev/shm").glob("tr_*")) if Path("/dev/shm").is_dir() else set()
        comprobar(ahora <= shm, "el directorio temporal de la sesión se ha borrado", fallos)
        modos = {p: stat.S_IMODE(os.stat(p).st_mode) for p in carpeta.rglob("*")}
        comprobar(stat.S_IMODE(os.stat(carpeta).st_mode) == 0o750
                  and all(m == (0o640 if q.is_file() else 0o750) for q, m in modos.items())
                  and not any(m & 0o007 for m in modos.values()),
                  "permisos 0750 en las carpetas y 0640 en los ficheros (la máscara de las ACL deja leer al Middle "
                  "Office, a la LoD2 y a la LoD3; nadie más)", fallos)
        lineas = (carpeta / "huellas.sha256").read_text().splitlines()
        bien = all(t.sha256(carpeta / ln.split("  ", 1)[1]) == ln.split("  ", 1)[0] for ln in lineas)
        comprobar(bien and (salida / "huellas.csv").is_file(), f"huellas SHA-256 de {len(lineas)} ficheros", fallos)
        comprobar(meta["eventos_no_interpretados"] == [] and meta["errores_lectura"] == {},
                  "sin errores de lectura ni eventos sin interpretar", fallos)
        try:
            t.main(["instantanea", "--cookies", str(jar), "--salida", str(salida), "--desde", "2024-01-01"])
            otra = len(list(salida.glob("20*"))) == 2
        except SystemExit as exc:
            otra = exc.code == 5
        comprobar(otra, "una segunda instantánea no sobrescribe la primera", fallos)

        caducada = d / "caducada.txt"
        caducada.write_text("# Netscape HTTP Cookie File\n"
                            f".traderepublic.com\tTRUE\t/\tTRUE\t{int(time.time()) - 60}\ttr_refresh\tx\n")
        comprobar(t.main(["estado", "--cookies", str(caducada)]) == 2, "estado avisa de sesión caducada", fallos)

        # JWT: el atributo de la cookie dice 30 días, pero el token caduca en 2 horas: manda el token
        import base64 as b64
        exp = int(time.time()) + 7200
        cuerpo = b64.urlsafe_b64encode(json.dumps({"exp": exp, "sub": "x"}).encode()).decode().rstrip("=")
        jwt = f"eyJhbGciOiJIUzI1NiJ9.{cuerpo}.{VALOR_COOKIE}"
        larga = d / "jwt.txt"
        larga.write_text("# Netscape HTTP Cookie File\n"
                         f".traderepublic.com\tTRUE\t/\tTRUE\t{int(time.time()) + 30 * 86400}\ttr_refresh\t{jwt}\n")
        info = t.caducidad(larga)
        comprobar(info["utilizable_hasta"] == exp and info["fuente"] == "jwt",
                  "la caducidad sale del «exp» del JWT cuando es menor que el atributo de la cookie", fallos)
        comprobar(t.exp_jwt("no.es-un.jwt") is None and t.exp_jwt("x") is None, "un valor que no es JWT no rompe", fallos)
        estado_json = d / "estado" / "tr_sesion.json"
        manana = (datetime.now(ZoneInfo("Europe/Madrid")) + timedelta(hours=3)).strftime("%H:%M")
        codigo = t.main(["estado", "--cookies", str(larga), "--proxima", manana, "--json-salida", str(estado_json)])
        datos = json.loads(estado_json.read_text())
        comprobar(codigo == 1 and datos["estado"] == "aviso" and datos["fuente"] == "jwt",
                  "aviso (código 1) si la sesión no llega a la próxima lectura", fallos)
        comprobar(VALOR_COOKIE not in estado_json.read_text() and cuerpo not in estado_json.read_text(),
                  "el estado en JSON no lleva ningún valor de la sesión", fallos)
        cerca = (datetime.now(ZoneInfo("Europe/Madrid")) + timedelta(minutes=40)).strftime("%H:%M")
        comprobar(t.main(["estado", "--cookies", str(larga), "--proxima", cerca, "--margen", "15"]) == 0,
                  "sin aviso si la sesión llega a la próxima lectura con margen", fallos)
        try:
            t.main(["estado", "--cookies", str(d / "no_existe.txt"), "--json-salida", str(estado_json)])
            sin = False
        except SystemExit as exc:
            sin = exc.code == 2
        comprobar(sin and json.loads(estado_json.read_text())["estado"] == "sin_sesion",
                  "sin sesión: código 2 y el estado lo dice para el aviso", fallos)
        comprobar(not hasattr(t, "cmd_publicar") and "Sistema 1" not in Path(t.__file__).read_text(),
                  "no queda ninguna opción ni texto del Sistema 1", fallos)

    print("Resultado:", "todo correcto" if not fallos else f"{len(fallos)} fallos")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
