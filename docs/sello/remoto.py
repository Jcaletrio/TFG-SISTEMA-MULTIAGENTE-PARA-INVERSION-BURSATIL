"""Se ejecuta en la VM (root, solo lectura): devuelve en JSON lo que entra en el sello y no está en git.

- commit y diff de TradingAgents, con la huella que calcula la propia validacion_lod2 (huellas_tradingagents);
- los archivos del congelado de modelos_referencia;
- la huella SHA-256 de cada archivo sellado tal como está en /srv/tfg/repo (archivos_sellados de validacion_lod2).
No escribe nada.
"""
import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from tfg.lod2_validacion.riesgo_y_modelos import validacion_lod2 as v

TA = Path("/srv/tfg/tradingagents")
CONGELADO = Path("/srv/tfg/fo/modelos_referencia/congelado")
REPO = Path("/srv/tfg/repo")

diff = subprocess.run(["git", "-C", str(TA), "diff", "HEAD", "--", "."], capture_output=True, check=True).stdout
salida = {
    "ta_commit": subprocess.run(["git", "-C", str(TA), "rev-parse", "HEAD"], capture_output=True, text=True,
                                check=True).stdout.strip(),
    "ta_diff_b64": base64.b64encode(diff).decode(),
    "ta_huellas_lod2": v.huellas_tradingagents(str(TA)),
    "congelado": {p.relative_to(CONGELADO).as_posix(): base64.b64encode(p.read_bytes()).decode()
                  for p in sorted(CONGELADO.rglob("*")) if p.is_file()},
    "sellados_vm": {p.relative_to(REPO).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in v.archivos_sellados(REPO)},
}
json.dump(salida, sys.stdout)
