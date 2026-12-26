#!/usr/bin/env python3
"""
pruebas_auditoria_lod3.py — Prueba de auditoria_lod3.py con manipulaciones sembradas.

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Auditoría (tfg-lod3)
Cuándo corre: antes de cada versión de la auditoría
Lee: datos sintéticos con manipulaciones sembradas
Escribe: carpeta temporal

Fabrica una VM de juguete con la estructura de /srv/tfg (logs de los agentes, ledger, instantáneas de Trade
Republic con sus huellas, sello de la LoD2 y un repositorio git), lleva la cadena tres noches y comprueba que la
auditoría no da falsos positivos y que detecta cada manipulación: un log retocado, el ledger reescrito por
dentro, un registro borrado, un manifiesto editado, la cadena entera rehecha (solo la delata el anclaje de
Telegram), una instantánea que no cuadra con sus huellas, un archivo sellado cambiado y otro nuevo sin sellar,
TradingAgents fuera de su commit, accesos con contraseña o sudo sobre el código, una escritura en Key Vault y un
commit de enero sin desviación anotada. No usa la red.

Uso: python pruebas/pruebas_auditoria_lod3.py
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import tfg.lod3_auditoria.auditoria_lod3 as a3

fallos: list[str] = []


def ok(cond: bool, texto: str) -> None:
    print(f"  {'✔' if cond else '✘'} {texto}")
    if not cond:
        fallos.append(texto)


def escribir(p: Path, texto: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(texto, encoding="utf-8")
    return p


def h(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git(ruta: Path, *orden: str, fecha: str | None = None) -> None:
    env = {"GIT_AUTHOR_NAME": "prueba", "GIT_AUTHOR_EMAIL": "p@p", "GIT_COMMITTER_NAME": "prueba",
           "GIT_COMMITTER_EMAIL": "p@p", "HOME": str(ruta), "PATH": "/usr/bin:/bin"}
    if fecha:
        env |= {"GIT_AUTHOR_DATE": fecha, "GIT_COMMITTER_DATE": fecha}
    subprocess.run(["git", "-C", str(ruta), *orden], check=True, capture_output=True, env=env)


def correr(*argv: str) -> tuple[int, list[dict]]:
    return a3.main(list(argv)), []


def hallazgos(fn, **kw) -> list[dict]:
    base = dict(raiz=None, carpeta=None, telegram=None, repo=None, sello=None, congelado=None, tradingagents=None,
                registros=None, inicio="2027-01-01", fin="2027-01-31", auth_log=None, ips_conocidas=None,
                key_vault_log=None, identidades=None, secretos_sesion="tr-sesion", desviaciones=None, auditor="")
    base.update(kw)
    return fn(type("A", (), base)())


def altas(H: list[dict], ambito: str | None = None) -> list[str]:
    return [x["Hallazgo"] for x in H if x["Gravedad"] == "Alta" and (ambito is None or x["Ámbito"] == ambito)]


def main() -> int:
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        raiz, aud = d / "srv", d / "srv" / "lod3" / "auditoria_lod3"
        logs = raiz / "fo/.tradingagents/logs"
        ledger = raiz / "bo/ledger/thesis_ledger.jsonl"
        # Noche 1
        escribir(logs / "NVDA/full_states_log_2027-01-04.json", json.dumps({"final_trade_decision": "Overweight"}))
        escribir(ledger, '{"valor": "NVDA", "fecha": "2027-01-04", "tesis": "abierta"}\n')
        snap = raiz / "bo/tr_lectura/2027-01-04_2115Z"
        escribir(snap / "cartera_real.csv", "valor,cantidad\nNVDA,10\n")
        escribir(snap / "huellas.sha256", f"{h(snap / 'cartera_real.csv')}  cartera_real.csv\n")
        escribir(raiz / "bo/libro_carteras/resultados/diario_hibrida.csv", "fecha,retorno\n2027-01-04,0.01\n")
        base = ["--raiz", str(raiz), "--carpeta", str(aud), "--publico", str(raiz / "lod3/publico")]
        print("Cadena de tres noches sin manipulaciones")
        c1 = a3.main(["cadena", *base, "--momento", "2027-01-04T22:50:00Z"])
        # Noche 2: llegan datos nuevos y el libro se reescribe (recalculable)
        escribir(logs / "NVDA/full_states_log_2027-01-05.json", json.dumps({"final_trade_decision": "Hold"}))
        with open(ledger, "a") as f:
            f.write('{"valor": "NVDA", "fecha": "2027-01-05", "tesis": "en curso"}\n')
        escribir(raiz / "bo/libro_carteras/resultados/diario_hibrida.csv", "fecha,retorno\n2027-01-04,0.01\n2027-01-05,0.0\n")
        c2 = a3.main(["cadena", *base, "--momento", "2027-01-05T22:50:00Z"])
        c3 = a3.main(["cadena", *base, "--momento", "2027-01-06T22:50:00Z"])
        cabeza = (raiz / "lod3/publico/cabeza.txt").read_text().strip()
        ok(c1 == c2 == c3 == 0 and cabeza.startswith("LoD3 · eslabón 3 · 2027-01-06T22:50:00Z · "),
           f"tres eslabones sin alertas y cabeza para el PDF: «{cabeza}»")
        filas = a3.leer_cadena(aud)
        tg = d / "result.json"
        tg.write_text(json.dumps({"messages": [
            {"text": f"Informe diario de los agentes…\nLoD3 · eslabón {f['n']} · {f['momento_utc']} · {f['eslabon'][:16]}"}
            for f in filas]}, ensure_ascii=False))
        H = hallazgos(a3.verificar_cadena, raiz=raiz, carpeta=aud, telegram=str(tg))
        ok(not altas(H) and not [x for x in H if x["Gravedad"] == "Media"],
           "verificar: la cadena enlaza, los registros siguen igual y las tres cabezas de Telegram coinciden")
        ok(any("reescrito" in x["Hallazgo"] for x in H if x["Gravedad"] == "Informativa"),
           "el libro reescrito sale como informativo (es recalculable), no como manipulación")

        # 1) log retocado
        viejo = (logs / "NVDA/full_states_log_2027-01-04.json").read_text()
        (logs / "NVDA/full_states_log_2027-01-04.json").write_text(viejo.replace("Overweight", "Buy"))
        H = hallazgos(a3.verificar_cadena, raiz=raiz, carpeta=aud, telegram=str(tg))
        ok(any("full_states_log_2027-01-04" in x and ("lo que ya tenía" in x or "encogido" in x) for x in altas(H)),
           "detecta un log de los agentes retocado después de registrarlo")
        rc = a3.main(["cadena", *base, "--momento", "2027-01-07T22:50:00Z"])
        ok(rc == 1, "la cadena de esa noche ya avisa (código 1)")
        (logs / "NVDA/full_states_log_2027-01-04.json").write_text(viejo)

        # 2) ledger reescrito por dentro (misma longitud)
        t = ledger.read_text()
        ledger.write_text(t.replace("abierta", "cerrada"))
        H = hallazgos(a3.verificar_cadena, raiz=raiz, carpeta=aud, telegram=str(tg))
        ok(any("thesis_ledger" in x for x in altas(H)), "detecta el ledger de tesis reescrito por dentro")
        ledger.write_text(t)

        # 3) registro borrado
        (snap / "cartera_real.csv").rename(d / "fuera.csv")
        H = hallazgos(a3.verificar_cadena, raiz=raiz, carpeta=aud, telegram=str(tg))
        ok(any("cartera_real.csv" in x and "ya no existe" in x for x in altas(H)), "detecta una instantánea borrada")
        (d / "fuera.csv").rename(snap / "cartera_real.csv")

        # 4) manifiesto editado
        man = aud / filas[0]["manifiesto"]
        copia = man.read_text()
        man.write_text(copia.replace("solo_anadir", "recalculable", 1))
        H = hallazgos(a3.verificar_cadena, raiz=raiz, carpeta=aud, telegram=str(tg))
        ok(any("no cuadra con su huella" in x for x in altas(H, "Cadena")), "detecta un manifiesto editado")
        man.write_text(copia)

        # 5) cadena entera rehecha con un log cambiado: solo la delata el anclaje externo
        rehecha = d / "rehecha"
        (logs / "NVDA/full_states_log_2027-01-04.json").write_text(viejo.replace("Overweight", "Sell"))
        for i, f in enumerate(filas[:3]):
            a3.main(["cadena", "--raiz", str(raiz), "--carpeta", str(rehecha), "--momento", f["momento_utc"]])
        H_sin = hallazgos(a3.verificar_cadena, raiz=raiz, carpeta=rehecha)
        H_con = hallazgos(a3.verificar_cadena, raiz=raiz, carpeta=rehecha, telegram=str(tg))
        ok(not altas(H_sin, "Cadena"), "una cadena rehecha entera es coherente por dentro…")
        ok(len(altas(H_con, "Anclaje")) == 3, "…pero no coincide con las tres cabezas publicadas en Telegram")
        (logs / "NVDA/full_states_log_2027-01-04.json").write_text(viejo)
        shutil.rmtree(rehecha)

        # 6) huellas.sha256 de una instantánea
        (snap / "cartera_real.csv").write_text("valor,cantidad\nNVDA,11\n")
        H = a3.verificar_huellas_sha256(raiz, [aud])
        ok(any("no cuadra con" in x["Hallazgo"] for x in H), "detecta una instantánea que no cuadra con sus huellas")
        (snap / "cartera_real.csv").write_text("valor,cantidad\nNVDA,10\n")

        # 7) sello de la LoD2 frente al repositorio, y TradingAgents
        repo, ta = d / "repo", d / "tradingagents"
        escribir(repo / "tfg/lod2_middle_office/motor_riesgo.py", "VERSION = '1.1'\n")
        escribir(repo / "maquina_virtual/instalar_vm.sh", "#!/bin/bash\n")
        escribir(repo / "pyproject.toml", "[project]\n")
        escribir(ta / "tradingagents/agentes.py", "print('pm')\n")
        git(ta, "init", "-q")
        git(ta, "add", ".")
        git(ta, "commit", "-qm", "v0.7.1", fecha="2026-12-20T10:00:00")
        (ta / "tradingagents/agentes.py").write_text("print('pm reforzado')\n")
        diff = subprocess.run(["git", "-C", str(ta), "diff", "HEAD", "--", "."], capture_output=True, text=True).stdout
        commit = subprocess.run(["git", "-C", str(ta), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        archivos = {p.relative_to(repo).as_posix(): h(p) for p in repo.rglob("*") if p.is_file()}
        archivos |= {"TradingAgents (commit)": commit,
                     "TradingAgents (diff sobre el commit)": hashlib.sha256(diff.encode()).hexdigest()}
        sello = escribir(raiz / "lod2/validacion_lod2/sello.json", json.dumps({"archivos": archivos}))
        kw = dict(repo=repo, sello=sello, tradingagents=ta)
        ok(not altas(hallazgos(a3.verificar_sello, **kw)), "sello: el repositorio y TradingAgents coinciden con lo validado")
        (repo / "tfg/lod2_middle_office/motor_riesgo.py").write_text("VERSION = '1.2'\n")
        escribir(repo / "tfg/lod1_front_office/nuevo.py", "x = 1\n")
        (ta / "tradingagents/agentes.py").write_text("print('pm cambiado en enero')\n")
        A = altas(hallazgos(a3.verificar_sello, **kw))
        ok(any("motor_riesgo.py no coincide" in x for x in A), "sello: detecta el motor cambiado")
        ok(any("nuevo.py" in x and "sin validar" in x for x in A), "sello: detecta un archivo nuevo sin sellar")
        ok(any("parche aplicado a TradingAgents" in x for x in A), "sello: detecta TradingAgents con otro parche")

        # 8) accesos y Key Vault
        auth = escribir(d / "auth.log", "\n".join([
            "Jan  5 22:31:02 vm-tfg sshd[11]: Accepted publickey for javier from 203.0.113.5 port 50122 ssh2: ED25519 SHA256:x",
            "Jan  6 09:10:00 vm-tfg sshd[12]: Accepted password for javier from 203.0.113.5 port 50123 ssh2",
            "Jan  7 23:00:00 vm-tfg sshd[13]: Accepted publickey for javier from 198.51.100.9 port 4000 ssh2: ED25519 SHA256:y",
            "Jan  8 10:00:00 vm-tfg sudo:   javier : TTY=pts/0 ; PWD=/home/javier ; USER=root ; COMMAND=/usr/bin/vim /srv/tfg/repo/tfg/lod2_middle_office/motor_riesgo.py",
            "Jan  8 22:40:00 vm-tfg sudo:      n8n : PWD=/ ; USER=root ; COMMAND=/usr/bin/systemctl start tfg-bo-consenso@2027-01-07.service",
            "Jan  9 10:00:00 vm-tfg su: pam_unix(su:session): session opened for user tfg-fo(uid=1001) by javier(uid=1000)",
            "Dec 20 10:00:00 vm-tfg sudo:   javier : TTY=pts/0 ; PWD=/ ; USER=root ; COMMAND=/usr/bin/apt upgrade",
        ]) + "\n")
        kv = escribir(d / "kv.jsonl", "\n".join(json.dumps(r) for r in [
            {"time": "2027-01-05T22:45:00Z", "operationName": "SecretGet", "identity": {"claim": {"oid": "mi-vm"}},
             "properties": {"id": "https://kv-tfg.vault.azure.net/secrets/tr-cookies/1"}},
            {"time": "2027-01-12T09:00:00Z", "operationName": "SecretSet", "identity": {"claim": {"oid": "javier-portatil"}},
             "properties": {"id": "https://kv-tfg.vault.azure.net/secrets/tr-pin/2"}},
            {"time": "2027-01-10T19:46:00Z", "operationName": "SecretSet", "identity": {"claim": {"oid": "javier-portatil"}},
             "properties": {"id": "https://kv-tfg.vault.azure.net/secrets/tr-sesion/3"}},
            {"time": "2027-01-13T22:45:00Z", "operationName": "SecretGet", "identity": {"claim": {"oid": "otra"}},
             "properties": {"id": "https://kv-tfg.vault.azure.net/secrets/tr-cookies/1"}}]) + "\n")
        A = altas(hallazgos(a3.accesos, auth_log=str(auth), ips_conocidas="203.0.113.5", key_vault_log=str(kv),
                            identidades="mi-vm,javier-portatil"))
        ok(any("contraseña" in x for x in A), "accesos: acceso SSH con contraseña")
        ok(any("IP desconocida" in x for x in A), "accesos: acceso desde una IP desconocida")
        ok(any("/srv/tfg/repo" in x for x in A), "accesos: sudo para editar el código sellado")
        ok(any("tfg-fo" in x for x in A), "accesos: sesión abierta como un usuario de oficina")
        ok(any("systemctl start tfg-bo" in x for x in A) and not any("apt upgrade" in x for x in A),
           "accesos: n8n ya no arranca nada (su sudo es un hallazgo); lo de fuera del periodo, no")
        ok(any("SecretSet de tr-pin" in x for x in A) and any("no esperada" in x for x in A)
           and not any("tr-sesion" in x for x in A),
           "Key Vault: escribir el PIN en enero y leer con otra identidad son hallazgos; renovar tr-sesion desde el portátil, no")

        # 9) cambios frente al registro de desviaciones
        escribir(repo / "README.md", "repo\n")
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "versión sellada", fecha="2026-12-26T10:00:00")
        escribir(repo / "tfg/lod1_front_office/limites.py", "LIMITE = 0.02\n")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "ajuste de un límite", fecha="2027-01-15T10:00:00")
        desv = escribir(d / "desviaciones.csv", "fecha,cambio\n22/12/2026,Reorganización por oficinas\n")
        A = altas(hallazgos(a3.cambios, repo=repo, desviaciones=str(desv)))
        ok(any("sin desviación anotada" in x for x in A), "cambios: commit de enero sin desviación anotada")
        desv.write_text("fecha,cambio\n22/12/2026,Reorganización por oficinas\n15/01/2027,Límite diario corregido\n")
        A = altas(hallazgos(a3.cambios, repo=repo, desviaciones=str(desv)))
        ok(not any("sin desviación" in x for x in A), "cambios: con la desviación anotada deja de ser hallazgo alto")

        # 10) informe completo
        rc = a3.main(["informe", "--raiz", str(raiz), "--carpeta", str(aud), "--telegram", str(tg), "--repo", str(repo),
                      "--sello", str(sello), "--tradingagents", str(ta), "--auth-log", str(auth),
                      "--key-vault-log", str(kv), "--desviaciones", str(desv)])
        texto = (aud / "informe_lod3.md").read_text()
        ok(rc == 1 and "Con salvedades" in texto and "| L3-01 |" in texto,
           "informe_lod3.md con dictamen, hallazgos numerados y código 1 si hay alguno alto")

    print("Resultado:", "todo correcto" if not fallos else f"{len(fallos)} fallos")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
