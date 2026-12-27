"""
Análisis final con una sola orden (recomendación de la revisión por pares, 27/12/2026): comprueba el sello de la
LoD2 y encadena, en el orden del plan, los pasos del cierre del periodo (CONTEXTO_TFG.md, 12.7). Guarda la salida de
cada paso y un manifiesto con la huella SHA-256 de cada entrada y de cada archivo producido, para fijar los resultados
antes de redactar. No calcula nada propio: solo llama a los scripts de siempre (una sola forma de medir).

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: 24/02/2027 (y 3/03/2027 para las etiquetas a 21 sesiones), con la VM encendida a mano
Lee: el diario, el libro de carteras, las fichas de tesis, el consenso, el €STR, los logs de los agentes, las
     referencias en vivo y la nula calibrada (todo en solo lectura)
Escribe: <lod2>/analisis_final/<fecha>/ (registro de cada paso, manifiesto.json y manifiesto.sha256) y las carpetas
         de salida de cada script

Pasos, en este orden (se para en el primero que falla, salvo con --seguir):
  0  validacion_lod2 --comprobar        el sello del código y del congelado sigue intacto
  1  referencias_finsaber vivo          señales puntuadas de todas las fuentes
  2  contrastes_principales             familias principal y secundaria (Holm), complementos y sensibilidad m-6
  3  rendimiento_fuentes                rendimiento de fuentes y carteras
  4  humano_en_el_bucle                 el diario humano frente al PM
  5  adecuacion_modelos --momento final dictamen final de adecuación al uso

Uso (como tfg-lod2):
  python -m tfg.lod2_validacion.hipotesis.analisis_final [--p-secundarias H5=…,H9=…,H10=…] [--csv PRECIOS]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


def huella(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


def huellas(rutas: list[Path], base: Path | None = None) -> dict:
    """SHA-256 de cada archivo de las rutas (las carpetas, enteras); lo que no existe se anota como «falta»."""
    out = {}
    for r in rutas:
        if r.is_dir():
            for f in sorted(x for x in r.rglob("*") if x.is_file()):
                out[str(f)] = huella(f)
        elif r.is_file():
            out[str(r)] = huella(r)
        else:
            out[str(r)] = "falta"
    return out


def pasos(a) -> list[tuple[str, str, list[str], list[Path]]]:
    """(nombre, módulo, argumentos, salidas) de cada paso, con las rutas de la VM."""
    D, B, F, L, M = Path(a.diario), Path(a.bo), Path(a.fo), Path(a.lod2), Path(a.mo)
    senales = L / "referencias_finsaber" / "vivo" / "senales_puntuadas.csv"
    carteras, estr = ["--carteras", str(B / "libro_carteras" / "resultados")], ["--estr", str(B / "estr" / "estr.csv")]
    comunes = carteras + estr
    csv = ["--csv", a.csv] if a.csv else []
    contrastes = ["--senales", str(senales), "--investing", str(D / "investing.csv"),
                  "--nula", str(L / "potencia" / "nula_calibrada.json"), "--carpeta", str(L / "contrastes_principales"),
                  *comunes, *csv] + (["--p-secundarias", a.p_secundarias] if a.p_secundarias else [])
    return [
        ("0 sello", "tfg.lod2_validacion.riesgo_y_modelos.validacion_lod2",
         ["--comprobar", "--carpeta", str(L / "validacion_lod2"), "--tradingagents", a.tradingagents,
          "--congelado", str(F / "modelos_referencia" / "congelado")], []),
        ("1 referencias", "tfg.lod2_validacion.hipotesis.referencias_finsaber",
         # --carpeta, --estr y --csv son del script, antes de «vivo»; lo demás, del subcomando
         ["--carpeta", str(L / "referencias_finsaber"), *estr, *csv,
          "vivo", "--logs", str(F / ".tradingagents" / "logs"), "--humano", str(D / "diario_decisiones.csv"),
          "--referencias", str(F / "modelos_referencia" / "referencias_5niveles_vivo.csv"),
          "--investing", str(D / "investing.csv"), "--consenso", str(B / "consenso_yahoo" / "consenso.csv"), *carteras],
         [L / "referencias_finsaber"]),
        ("2 contrastes", "tfg.lod2_validacion.hipotesis.contrastes_principales", contrastes,
         [L / "contrastes_principales"]),
        ("3 rendimiento", "tfg.lod2_validacion.hipotesis.rendimiento_fuentes",
         ["--senales", str(senales), "--fichas", str(B / "registro_tesis" / "fichas.csv"),
          "--carpeta", str(L / "rendimiento_fuentes"), *comunes, *csv], [L / "rendimiento_fuentes"]),
        ("4 humano", "tfg.lod2_validacion.agentes.humano_en_el_bucle",
         ["--humano", str(D / "diario_decisiones.csv"), "--senales", str(senales),
          "--fichas", str(B / "registro_tesis" / "fichas.csv"),
          "--registro-real", str(M / "alerta_cartera_real" / "registro.csv"),
          "--carpeta", str(L / "humano_en_el_bucle"), *comunes], [L / "humano_en_el_bucle"]),
        ("5 adecuacion", "tfg.lod2_validacion.gobierno.adecuacion_modelos",
         ["--momento", "final", "--lod2", str(L), "--bo", str(B), "--mo", str(M)], [L / "gobierno" / "adecuacion"]),
    ]


def entradas(a) -> list[Path]:
    D, B, F, L, M = Path(a.diario), Path(a.bo), Path(a.fo), Path(a.lod2), Path(a.mo)
    e = [D / "diario_decisiones.csv", D / "investing.csv", B / "libro_carteras" / "resultados",
         B / "registro_tesis" / "fichas.csv", B / "consenso_yahoo" / "consenso.csv", B / "estr" / "estr.csv",
         F / "modelos_referencia" / "referencias_5niveles_vivo.csv", F / "modelos_referencia" / "congelado",
         L / "potencia" / "nula_calibrada.json", L / "validacion_lod2" / "sello.json",
         M / "alerta_cartera_real" / "registro.csv"]
    return e + ([Path(a.csv)] if a.csv else [])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Análisis final del TFG con una sola orden y manifiesto con huellas")
    ap.add_argument("--diario", default="/srv/tfg/intercambio/diario")
    ap.add_argument("--bo", default="/srv/tfg/bo")
    ap.add_argument("--fo", default="/srv/tfg/fo")
    ap.add_argument("--lod2", default="/srv/tfg/lod2")
    ap.add_argument("--mo", default="/srv/tfg/mo")
    ap.add_argument("--tradingagents", default="/srv/tfg/tradingagents")
    ap.add_argument("--csv", help="instantánea única de precios (TICKER.csv) para los pasos que la admiten")
    ap.add_argument("--p-secundarias", help="p de H5, H9 y H10 de sus scripts: «H5=0.21,H9=…,H10=…»")
    ap.add_argument("--fecha", default=datetime.now().strftime("%Y-%m-%d"), help="nombre de la carpeta de la ejecución")
    ap.add_argument("--seguir", action="store_true", help="sigue aunque falle un paso (el manifiesto lo anota)")
    a = ap.parse_args(argv)
    carpeta = Path(a.lod2) / "analisis_final" / a.fecha
    carpeta.mkdir(parents=True, exist_ok=True)
    man = {"inicio": datetime.now().isoformat(timespec="seconds"), "python": sys.version.split()[0],
           "argumentos": vars(a), "entradas": huellas(entradas(a)), "pasos": []}
    fallo = False
    for nombre, modulo, args, salidas in pasos(a):
        orden = [sys.executable, "-m", modulo, *args]
        print(f"== {nombre}: python -m {modulo}", flush=True)
        t0 = time.time()
        r = subprocess.run(orden, capture_output=True, text=True, cwd=a.lod2)     # los valores por defecto relativos, en <lod2>
        registro = carpeta / f"{nombre.replace(' ', '_')}.log"
        registro.write_text(f"$ {' '.join(orden)}\n\n{r.stdout}\n--- stderr ---\n{r.stderr}", encoding="utf-8")
        man["pasos"].append({"paso": nombre, "modulo": modulo, "argumentos": args, "codigo": r.returncode,
                             "segundos": round(time.time() - t0, 1), "registro": str(registro),
                             "salidas": huellas(salidas)})
        print(f"   código {r.returncode} · {time.time() - t0:.0f} s · registro en {registro}", flush=True)
        if r.returncode != 0:
            fallo = True
            if not a.seguir:
                print(f"   se para: el paso «{nombre}» falló (mira su registro)", flush=True)
                break
    man["fin"] = datetime.now().isoformat(timespec="seconds")
    man["completo"] = not fallo and len(man["pasos"]) == len(pasos(a))
    ruta = carpeta / "manifiesto.json"
    ruta.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    todas = {**man["entradas"], **{k: v for p in man["pasos"] for k, v in p["salidas"].items()}}
    (carpeta / "manifiesto.sha256").write_text("".join(f"{v}  {k}\n" for k, v in sorted(todas.items()) if v != "falta"),
                                              encoding="utf-8")
    print(f"\nManifiesto en {ruta}\nSHA-256 del manifiesto: {huella(ruta)} (guárdalo antes de redactar)")
    return 0 if man["completo"] else 1


if __name__ == "__main__":
    sys.exit(main())
