"""
Pruebas sin Azure de la infraestructura de la VM: secretos, diario desde el portátil, copia de seguridad y rutina.

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de sellar (27/12/2026) y en cada cambio de la carpeta maquina_virtual
Lee: un Azure falso (se sustituyen las llamadas de azure_rest) y archivos fabricados
Escribe: carpeta temporal (sale con 1 si algo falla)

Comprueba:
  · secretos: cada archivo de /run solo con lo suyo, 0600, y un valor con forma rara no se usa; la clave de FRED
    es opcional (sin ella, fo.env se escribe igual y la de Claude no depende de ella);
  · diario: una versión que solo añade filas se acepta (también guardada desde Windows: CRLF, BOM, ANSI); una que
    cambia o borra filas se rechaza, se guarda aparte y no sustituye a la actual;
  · ayudante del portátil: valida la escala, el universo y «aprueba», añade sin tocar lo anterior, y lo que escribe
    lo acepta la VM;
  · copia de seguridad: sube lo nuevo, salta cachés, no repite lo que no cambió, copia Obsidian a su contenedor y
    anota los fallos;
  · rutina: la sintaxis del orquestador y que cada unidad que lanza existe en systemd/.

Uso: PYTHONPATH=. python -m maquina_virtual.pruebas_maquina_virtual
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from maquina_virtual import azure_rest as az
from maquina_virtual import diario_desde_blob as dd
from maquina_virtual import respaldo as rs
from maquina_virtual import secretos as sc
from maquina_virtual.portatil import diario as pd_

AQUI = Path(__file__).resolve().parent
CLAVE = "sk-ant-api03-" + "A" * 80
TOKEN = "123456789:" + "B" * 35
FRED = "0123456789abcdef" * 2


def main() -> int:
    fallos: list[str] = []

    def ok(c: bool, t: str) -> None:
        print(("  ✔ " if c else "  ✘ ") + t)
        if not c:
            fallos.append(t)

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        # Secretos
        valores = {"anthropic-api-key": CLAVE, "telegram-token": TOKEN, "telegram-chat": "987654321", "fred-api-key": FRED}

        def secreto(vault, nombre):
            if nombre not in valores:
                raise az.ErrorAzure(f"{nombre}: 404 SecretNotFound")
            return valores[nombre]
        az.secreto = secreto
        destino = t / "run"
        rc = sc.main(["--destino", str(destino), "--key-vault", "https://kv-x.vault.azure.net"])
        fo, tgf = (destino / "fo.env").read_text(), (destino / "tg.env").read_text()
        lod2 = (destino / "lod2.env").read_text()
        ok(rc == 0 and fo == f"ANTHROPIC_API_KEY={CLAVE}\nFRED_API_KEY={FRED}\n" and TOKEN not in fo and CLAVE not in tgf
           and FRED not in tgf and FRED not in lod2 and "TFG_TELEGRAM_CHAT=987654321" in tgf,
           "secretos: cada archivo solo con lo suyo (la clave de FRED, solo en fo.env)")
        for caso, valor in (("sin la clave de FRED", None), ("con la de FRED aún en «pendiente»", "pendiente")):
            if valor is None:
                valores.pop("fred-api-key")
            else:
                valores["fred-api-key"] = valor
            rc = sc.main(["--destino", str(destino), "--key-vault", "https://kv-x.vault.azure.net"])
            ok(rc == 0 and (destino / "fo.env").read_text() == f"ANTHROPIC_API_KEY={CLAVE}\n",
               f"secretos: {caso}, fo.env se escribe igual con la clave de Claude (FRED es opcional)")
        valores["fred-api-key"] = FRED
        ok(all(stat.S_IMODE(os.stat(p).st_mode) == 0o600 for p in destino.iterdir())
           and stat.S_IMODE(os.stat(destino).st_mode) == 0o700, "secretos: 0600 en memoria (/run), carpeta 0700")
        valores["telegram-token"] = "no es un token\nTFG_TELEGRAM_CHAT=1"
        rc = sc.main(["--destino", str(destino), "--key-vault", "https://kv-x.vault.azure.net"])
        ok(rc == 3 and not (destino / "tg.env").exists() and (destino / "fo.env").exists(),
           "secretos: un valor con forma rara (p. ej. con un salto de línea) no se usa; lo demás, sí")

        # Diario desde el portátil
        nube: dict[str, bytes] = {}
        az.bajar_blob = lambda cuenta, cont, nombre: nube.get(nombre)
        dd.os.chown = lambda *a, **k: None
        dd.pwd.getpwnam = lambda u: type("P", (), {"pw_uid": os.getuid()})()
        dd.grp.getgrnam = lambda g: type("G", (), {"gr_gid": os.getgid()})()
        carpeta, estado = t / "diario", t / "estado" / "diario.json"
        carpeta.mkdir()
        args = ["--cuenta", "st", "--humano", "javier", "--carpeta", str(carpeta), "--estado", str(estado)]
        cab = "fecha,hora,valor,decision,rating_pm,accion,motivo\n"
        v1 = cab + "2027-01-05,18:00,NVDA,Overweight,Buy,modifica,menos peso\n"
        nube["diario_decisiones.csv"] = v1.encode()
        ok(dd.main(args) == 0 and (carpeta / "diario_decisiones.csv").read_text() == v1, "diario: la primera versión entra")
        v2 = (v1 + "2027-01-06,17:30,ORCL,Hold,Hold,aprueba,sin catalizador; la tesis no ha cambiado\n")
        nube["diario_decisiones.csv"] = b"\xef\xbb\xbf" + v2.replace("\n", "\r\n").encode()
        ok(dd.main(args) == 0 and (carpeta / "diario_decisiones.csv").read_text() == v2,
           "diario: una versión que añade filas entra, aunque venga de Windows (BOM y CRLF)")
        ansi = v2 + "2027-01-07,18:00,INTC,Sell,Sell,aprueba,márgenes a la baja\n"
        nube["diario_decisiones.csv"] = ansi.encode("cp1252")
        ok(dd.main(args) == 0 and "márgenes" in (carpeta / "diario_decisiones.csv").read_text(encoding="utf-8"),
           "diario: guardado por Excel en ANSI (Windows-1252), se convierte a UTF-8")
        cambiado = ansi.replace("Overweight,Buy,modifica", "Buy,Buy,aprueba")
        nube["diario_decisiones.csv"] = cambiado.encode()
        rc = dd.main(args)
        info = json.loads(estado.read_text())
        ok(rc == 3 and "Overweight" in (carpeta / "diario_decisiones.csv").read_text()
           and "diario_decisiones.csv" in info["rechazados"] and list((carpeta / "rechazados").iterdir()),
           "diario: una fila cambiada se rechaza, se guarda aparte y la copia actual no cambia")
        nube["diario_decisiones.csv"] = (cab + "2027-01-06,17:30,ORCL,Hold,Hold,aprueba,x\n").encode()
        ok(dd.main(args) == 3 and "borrado" in json.loads(estado.read_text())["rechazados"]["diario_decisiones.csv"],
           "diario: una versión con filas de menos se rechaza")

        # Ayudante del portátil
        local = t / "portatil"
        pd_.main(["--carpeta", str(local), "decision", "NVDA", "sobreponderar", "--pm", "Buy", "--accion", "modifica",
                  "--motivo", "menos peso, hasta resultados", "--fecha", "2027-01-05", "--hora", "18:00"])
        pd_.main(["--carpeta", str(local), "investing", "nvda", "strong buy", "--fecha", "2027-01-05"])
        primero = (local / "diario_decisiones.csv").read_text()
        pd_.main(["--carpeta", str(local), "decision", "ORCL", "Hold", "--pm", "Hold", "--accion", "aprueba",
                  "--motivo", "sin catalizador"])
        segundo = (local / "diario_decisiones.csv").read_text()
        ok(segundo.startswith(primero) and '"menos peso, hasta resultados"' in primero
           and "Overweight" in primero and dd.es_ampliacion(dd.normalizar(primero.encode()), dd.normalizar(segundo.encode()))[0],
           "portátil: añade filas validadas (escala en español, comas entre comillas) que la VM acepta")
        ok((local / "investing.csv").read_text().splitlines()[1] == "2027-01-05,NVDA,diario,Strong Buy",
           "portátil: resumen de Investing con la señal normalizada")
        for malo, texto in ((["decision", "AAPL", "Buy"], "valor fuera del universo"),
                            (["decision", "NVDA", "Comprar mucho"], "palabra fuera de la escala"),
                            (["decision", "NVDA", "Hold", "--pm", "Buy", "--accion", "aprueba", "--motivo", "x"],
                             "«aprueba» con otra clase que la del PM"),
                            (["decision", "NVDA", "Hold", "--accion", "modifica"], "acción sin motivo")):
            try:
                pd_.main(["--carpeta", str(local), *malo])
                rechazado = False
            except SystemExit:
                rechazado = True
            ok(rechazado and (local / "diario_decisiones.csv").read_text() == segundo, f"portátil: rechaza {texto}")

        # Copia de seguridad
        raiz = t / "srv"
        for rel, txt in (("fo/.tradingagents/logs/NVDA/full_states_log_2027-01-05.json", "{}"),
                         ("fo/.tradingagents/cache/precios.csv", "no se sube"),
                         ("intercambio/obsidian/Tesis/NVDA.md", "# NVDA"),
                         ("mo/motor_riesgo/sombra/2027-01-05.md", "en sombra"),
                         ("bo/ledger/thesis_ledger.jsonl", "{}\n")):
            (raiz / rel).parent.mkdir(parents=True, exist_ok=True)
            (raiz / rel).write_text(txt)
        subidas: list[tuple[str, str]] = []
        az.subir_blob = lambda cuenta, cont, nombre, datos, tipo="": subidas.append((cont, nombre))
        a = ["--raiz", str(raiz), "--cuenta", "st", "--manifiesto", str(t / "man.json"), "--estado", str(t / "resp.json")]
        rc = rs.main(a)
        nombres = {n for c, n in subidas if c == "respaldo"}
        ok(rc == 0 and "fo/.tradingagents/logs/NVDA/full_states_log_2027-01-05.json" in nombres
           and not any("cache" in n for n in nombres) and ("obsidian", "Tesis/NVDA.md") in subidas,
           "respaldo: sube lo nuevo, salta las cachés y copia Obsidian a su contenedor")
        subidas.clear()
        rs.main(a)
        ok(subidas == [], "respaldo: la segunda vez no sube nada que no haya cambiado")
        with (raiz / "bo/ledger/thesis_ledger.jsonl").open("a") as f:
            f.write('{"n": 2}\n')

        def falla(*x, **k):
            raise az.ErrorAzure("HTTP 403")
        az.subir_blob = falla
        rc = rs.main(a)
        ok(rc == 3 and json.loads((t / "resp.json").read_text())["fallos"] == 1,
           "respaldo: un archivo que no se pudo subir se anota (y se reintenta la próxima vez)")

    # Rutina
    rutina = AQUI / "bin" / "rutina.sh"
    ok(subprocess.run(["bash", "-n", str(rutina)]).returncode == 0, "rutina.sh: sintaxis correcta")
    texto = rutina.read_text()
    unidades = set(re.findall(r"(tfg-[a-z0-9-]+)(?:@[^ .]*)?\.service", texto))
    existentes = {p.name.replace("@.service", "").replace(".service", "") for p in (AQUI / "systemd").glob("*.service")}
    ok(unidades and unidades <= existentes, f"rutina.sh: las {len(unidades)} unidades que lanza existen en systemd/")
    ok("Persistent=false" in (AQUI / "systemd" / "tfg-rutina.timer").read_text(),
       "temporizador sin recuperación: una rutina de ayer nunca se lanza fuera de su ventana")
    print("Resultado:", "todo correcto" if not fallos else f"{len(fallos)} fallos")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
