"""Sello del 31/12/2026: zip reproducible del código de evaluación y PDF del plan, con sus SHA-256.

Uso:  TFG_VM=usuario@vm python sello.py <commit> <carpeta_salida>

El zip lleva, con fecha fija y en orden, para que cualquiera lo pueda rehacer byte a byte:
  codigo/...                         las carpetas selladas del commit del sello (git archive)
  tradingagents/commit.txt           el commit congelado de TradingAgents
  tradingagents/diff_sobre_el_commit.patch   el diff de la copia de trabajo de la VM (el parche aplicado)
  modelos_referencia_congelado/...   el congelado de modelos_referencia.py de la VM
  HUELLAS.sha256                     SHA-256 de cada archivo anterior
Antes comprueba que los archivos sellados de la VM son idénticos a los del commit.
"""
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
# El repositorio (por defecto, dos carpetas por encima: docs/sello/) y la VM (usuario@dirección, por SSH).
REPO = Path(os.environ.get("TFG_REPO", AQUI.parents[1]))
VM = os.environ.get("TFG_VM", "")
SELLADO = ["tfg", "pruebas", "maquina_virtual", "trade_republic", "n8n_telegram", "api_key", "pyproject.toml",
           "requirements.txt"]
FECHA = (2026, 12, 31, 0, 0, 0)
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def main(commit: str, salida: Path) -> None:
    if not VM:
        raise SystemExit("falta TFG_VM (usuario@dirección de la VM)")
    salida = salida.resolve()
    salida.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", commit], capture_output=True, text=True,
                            check=True).stdout.strip()

    # 1. Las carpetas selladas del commit.
    tar = subprocess.run(["git", "-c", "core.autocrlf=false", "-C", str(REPO), "archive", "--format=tar", commit, *SELLADO],
                         capture_output=True, check=True).stdout
    codigo, modos = {}, {}
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        for m in t.getmembers():
            if m.isfile():
                codigo[m.name] = t.extractfile(m).read()
                modos[m.name] = m.mode
    # Mismo criterio que archivos_sellados: fuera cachés de Python.
    codigo = {k: b for k, b in codigo.items() if "__pycache__" not in k.split("/") and not k.endswith((".pyc", ".pyo"))}

    # 2. Lo que está en la VM y no en git.
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", VM,
                        "sudo env PYTHONPATH=/srv/tfg/repo PYTHONDONTWRITEBYTECODE=1 MPLBACKEND=Agg "
                        "/srv/tfg/venv/bin/python -"],
                       input=(AQUI / "remoto.py").read_bytes(), capture_output=True, check=True)
    vm = json.loads(r.stdout)
    diff = base64.b64decode(vm["ta_diff_b64"])
    huella_diff_lod2 = vm["ta_huellas_lod2"]["TradingAgents (diff sobre el commit)"]
    assert sha(diff) == huella_diff_lod2, "el diff no coincide con la huella de validacion_lod2"
    assert vm["ta_commit"] == vm["ta_huellas_lod2"]["TradingAgents (commit)"]

    # 3. La VM tiene que tener exactamente lo del commit.
    local = {k: sha(b) for k, b in codigo.items()}
    solo_vm = sorted(set(vm["sellados_vm"]) - set(local))
    solo_git = sorted(set(local) - set(vm["sellados_vm"]))
    distintos = sorted(k for k in set(local) & set(vm["sellados_vm"]) if local[k] != vm["sellados_vm"][k])
    if solo_vm or solo_git or distintos:
        print(json.dumps({"solo_en_la_vm": solo_vm, "solo_en_git": solo_git, "distintos": distintos}, indent=1))
        raise SystemExit("La VM y el commit no coinciden: no se sella.")

    # 4. El zip, reproducible.
    entradas = {f"codigo/{k}": (b, modos[k]) for k, b in codigo.items()}
    entradas["tradingagents/commit.txt"] = ((vm["ta_commit"] + "\n").encode(), 0o644)
    entradas["tradingagents/diff_sobre_el_commit.patch"] = (diff, 0o644)
    for k, b64 in vm["congelado"].items():
        entradas[f"modelos_referencia_congelado/{k}"] = (base64.b64decode(b64), 0o644)
    huellas = "".join(f"{sha(b)}  {k}\n" for k, (b, _) in sorted(entradas.items()))
    entradas["HUELLAS.sha256"] = (huellas.encode(), 0o644)
    zpath = salida / "codigo_sellado_2026-12-31.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for k in sorted(entradas):
            b, modo = entradas[k]
            info = zipfile.ZipInfo(k, FECHA)
            info.external_attr = ((modo & 0o777) | 0o100000) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            z.writestr(info, b, compresslevel=9)

    # 5. El PDF del plan, del commit del sello.
    md = subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:docs/PLAN_PREREGISTRADO.md"],
                        capture_output=True, check=True).stdout
    (salida / "plan.md").write_bytes(md)
    (salida / "plan.css").write_bytes((AQUI / "plan.css").read_bytes())
    subprocess.run(["pandoc", str(salida / "plan.md"), "-f", "gfm", "-t", "html5", "-s", "--metadata",
                    "pagetitle=Plan preregistrado del estudio en vivo", "--metadata", "lang=es", "-c", "plan.css",
                    "-o", str(salida / "plan.html")], check=True)
    ppath = salida / "plan_preregistrado_2026-12-31.pdf"
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--user-data-dir={tempfile.mkdtemp()}", f"--print-to-pdf={ppath}",
                    (salida / "plan.html").as_uri()], capture_output=True, check=True)
    for f in ("plan.md", "plan.css", "plan.html"):
        (salida / f).unlink()

    res = {
        "commit_del_sello": commit,
        "zip": zpath.name, "zip_sha256": sha(zpath.read_bytes()), "zip_archivos": len(entradas),
        "pdf": ppath.name, "pdf_sha256": sha(ppath.read_bytes()),
        "tradingagents_commit": vm["ta_commit"], "tradingagents_diff_sha256": huella_diff_lod2,
        "congelado_archivos": len(vm["congelado"]),
        "vm_igual_que_el_commit": True, "archivos_sellados": len(local),
    }
    (salida / "sello.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
