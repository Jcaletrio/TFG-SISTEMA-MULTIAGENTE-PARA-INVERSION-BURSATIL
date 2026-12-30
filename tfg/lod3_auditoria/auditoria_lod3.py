"""
Auditoría interna (tercera línea): integridad de los registros, sellos, accesos y cambios del sistema.

Oficina: Auditoría interna · Línea: tercera línea (LoD3)
Propietario: Auditoría interna (tfg-lod3); solo lectura de todo
Cuándo corre: cadena: cada mañana de martes a sábado, al final de la rutina (tfg-lod3-cadena); informe: 1/02 y
  24/02/2027
Lee: logs y registro de llamadas de TradingAgents, registros (ledger, huellas, libro, sombra, diario, gobierno), sello de la LoD2, auth.log de SSH, registro de Key Vault, git log
Escribe: auditoria_lod3/cadena.csv, auditoria_lod3/informe_lod3.md

No programa ni opera nada de lo que audita y no comparte usuario con ninguna oficina. Sus pruebas no
dependen del código auditado: calcula sus propias huellas SHA-256 con la biblioteca estándar.

Subcomandos
  cadena     (cada noche) huella de cada registro de la VM (logs de los agentes, registro completo de cada llamada
             al modelo con los mensajes enviados y la respuesta, diario del humano,
             ledger de tesis, instantáneas de Trade Republic, emisiones de los modelos de referencia, libro,
             informes en sombra, sello...) en un manifiesto, y un eslabón nuevo de una cadena de huellas:
                 eslabón_n = SHA-256(eslabón_{n−1} | n | momento | huella del manifiesto).
             Imprime una línea «LoD3 · eslabón n · momento · 16 primeros hexadecimales» (la deja en
             lod3/publico/cabeza.txt) que el PDF diario de Telegram (n8n_telegram/pdf_diario.py, usuario tfg-tg) lleva
             al pie a la mañana siguiente: así la cabeza de la cadena queda anclada fuera de la VM, en un sitio que nadie
             de la VM puede reescribir. Corre cada noche laborable, en el cierre del día (hasta el 30/12/2026, cada
             mañana de martes a sábado; §11 del plan), y avisa en el acto si un registro inmutable cambió desde el
             eslabón anterior.
  verificar  rehace la cadena desde los manifiestos; comprueba que cada registro inmutable sigue igual, que
             cada registro de solo añadir conserva intacto lo que ya tenía, que no falta nada, que las cabezas
             publicadas en Telegram (exportación result.json) coinciden con la cadena, el sello de la LoD2
             frente al repositorio (archivos cambiados y archivos nuevos sin sellar), el commit y el diff de
             TradingAgents, el congelado de los modelos de referencia y cada huellas.sha256 de los registros.
  accesos    auth.log de SSH y sudo y registro de diagnóstico de Key Vault: accesos con contraseña, desde IP
             desconocidas o con los usuarios de las oficinas (que no tienen shell), sudo durante el periodo,
             escrituras de secretos y lecturas de identidades no esperadas.
  cambios    commits y cambios sin confirmar del repositorio y de TradingAgents en el periodo, cada uno frente
             al registro de desviaciones del plan (apartado 11, exportado a CSV fecha,cambio[,commit]).
  supervision  supervisión humana y controles, con los manifiestos de la cadena: decisiones del diario sin motivo,
             aprobaciones en bloque (tres o más el mismo día a la misma hora con el mismo motivo), filas del diario
             añadidas dos o más días después de su fecha (relleno a posteriori, visto por el tamaño del diario en
             cada manifiesto) y noches laborables del periodo en que los límites no se recalcularon.
  informe    todo lo anterior → informe_lod3.md con los hallazgos, su gravedad y el dictamen.

Tipos de registro: inmutable (no puede cambiar una vez visto), solo_anadir (solo puede crecer por el final:
lo que había debe seguir idéntico) y recalculable (se reescribe por diseño, como el libro de carteras; sus
cambios se listan como informativos).

Uso (en la VM, con el usuario tfg-lod3):
  python -m tfg.lod3_auditoria.auditoria_lod3 cadena --raiz /srv/tfg --carpeta /srv/tfg/lod3/auditoria_lod3 \\
         --publico /srv/tfg/lod3/publico
  python -m tfg.lod3_auditoria.auditoria_lod3 informe --raiz /srv/tfg --carpeta /srv/tfg/lod3/auditoria_lod3 \\
         --telegram result.json --repo /srv/tfg/repo --sello /srv/tfg/lod2/validacion_lod2/sello.json \\
         --tradingagents /srv/tfg/tradingagents --auth-log /var/log/auth.log --key-vault-log kv.jsonl \\
         --desviaciones desviaciones.csv --inicio 2027-01-01 --fin 2027-01-31
Código de salida 1 si hay algún hallazgo de gravedad alta.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

GENESIS = "0" * 64
SELLADO = ("tfg", "pruebas", "maquina_virtual", "trade_republic", "n8n_telegram", "api_key")
SELLADO_RAIZ = ("pyproject.toml", "requirements.txt")
ORDEN = {"Alta": 0, "Media": 1, "Baja": 2, "Informativa": 3}

# Registros de la VM (rutas relativas a --raiz, la estructura de maquina_virtual/LEEME_MAQUINA_VIRTUAL.md): patrón, tipo,
# descripción. Gana el primer patrón que encaja.
REGISTROS = [
    ("fo/.tradingagents/logs/**/*", "solo_anadir", "Logs de TradingAgents: estados, informes y decisiones de cada ejecución"),
    ("fo/.tradingagents/llamadas/**/*", "solo_anadir",
     "Registro completo de cada llamada al modelo: mensajes enviados, respuesta, modelo de la API, parámetros, tokens, "
     "latencia y errores"),
    ("fo/pruebas_modelo/**/llamadas/**/*", "solo_anadir", "Registro de llamadas de las pruebas del modelo (diciembre y enero)"),
    ("fo/pruebas_modelo/**/*", "recalculable", "Pruebas del modelo: repeticiones y sensibilidad (evidencia del dictamen)"),
    ("fo/.tradingagents/memory/*", "recalculable", "Memoria de TradingAgents (las reflexiones reescriben entradas)"),
    ("fo/modelos_referencia/congelado/**/*", "inmutable", "Congelado de los modelos de referencia"),
    ("fo/modelos_referencia/vivo/huellas.csv", "solo_anadir", "Libro de huellas de las emisiones diarias (crece cada día)"),
    ("fo/modelos_referencia/vivo/**/*", "inmutable", "Emisiones diarias de los modelos de referencia"),
    ("fo/modelos_referencia/referencias_5niveles_vivo.csv", "recalculable", "Emisiones exportadas que lee el libro de carteras"),
    ("fo/limites/**/*", "recalculable", "Límites de primera línea en sombra"),
    ("fo/datos/tesoreria_btc.csv", "solo_anadir", "Anuncios de tesorería en bitcoin que lee el agente fundamental"),
    ("bo/ledger/*.jsonl", "solo_anadir", "Ledger de tesis que lee el PM"),
    ("bo/tr_lectura/huellas.csv", "solo_anadir", "Libro de huellas de las instantáneas de Trade Republic"),
    ("bo/tr_lectura/20*/**/*", "inmutable", "Instantáneas de Trade Republic (solo lectura)"),
    ("bo/consenso_yahoo/capturas/huellas.csv", "solo_anadir", "Libro de huellas de las capturas del consenso (crece cada día)"),
    ("bo/consenso_yahoo/capturas/**/*", "inmutable", "Capturas diarias del consenso de Yahoo"),
    ("bo/calendario_macro/*", "inmutable", "Calendario macro congelado"),
    ("bo/estr/descargas.csv", "solo_anadir", "Registro de las descargas diarias del €STR del BCE"),
    ("bo/estr/*", "recalculable", "€STR del BCE (tipo libre de riesgo), que se vuelve a descargar entero cada día"),
    ("bo/libro_carteras/**/*", "recalculable", "Libro de las carteras simuladas"),
    ("bo/registro_tesis/**/*", "recalculable", "Fichas de tesis"),
    ("bo/conciliacion/**/*", "recalculable", "Conciliaciones del Back Office"),
    ("mo/motor_riesgo/sombra/*.md", "inmutable", "Informes en sombra del motor de riesgo"),
    ("mo/motor_riesgo/sombra/*.json", "inmutable", "Informes en sombra del motor de riesgo (datos)"),
    ("mo/motor_riesgo/sombra/registro.csv", "recalculable", "Registro diario del motor (se reordena)"),
    ("mo/alerta_cartera_real/*", "recalculable", "Riesgo, registro y backtesting en sombra de la cartera real"),
    ("mo/backtesting_var/**/*", "recalculable", "Backtesting mensual del VaR y del ES de todas las carteras del libro"),
    ("intercambio/diario/diario_decisiones.csv", "solo_anadir",
     "Diario del humano: solo se amplía; una corrección es una fila nueva"),
    ("intercambio/diario/rechazados/*", "inmutable", "Versiones del diario rechazadas por no ser solo ampliación"),
    ("intercambio/diario/*", "recalculable", "Resumen técnico de Investing que lee el libro y otras notas del humano"),
    ("intercambio/parada/**/*", "recalculable", "Estado de parada de la LoD2 y decisión del Front Office de cada noche (la lee esa noche)"),
    ("bo/calidad_datos/**/*", "recalculable", "Calidad de los datos de mercado de cada día"),
    ("lod2/gobierno/adecuacion/*/dictamen.json", "inmutable", "Dictámenes de adecuación al uso (inicial y final)"),
    ("lod2/gobierno/inventario/comprobaciones/*", "inmutable", "Comprobaciones diarias del inventario de modelos"),
    ("lod2/gobierno/seguimiento/visible/*", "inmutable", "Seguimiento diario de los modelos (operativo)"),
    ("lod2/gobierno/seguimiento/sombra/*", "inmutable", "Seguimiento diario de los modelos (en sombra)"),
    ("lod2/gobierno/**/*", "recalculable", "Inventario, fichas, historiales, sensibilidad y adecuación (informes)"),
    ("lod2/validacion_lod2/sello.json", "inmutable", "Sello de la validación independiente"),
    ("lod2/comprobaciones/*", "inmutable", "Comprobaciones diarias del sello"),
    ("intercambio/telegram/*/*.pdf", "inmutable", "PDF diarios enviados por Telegram"),
    ("intercambio/telegram/*.json", "recalculable", "Registro de los envíos y de los avisos ya enviados"),
    ("intercambio/recomendaciones/**/*", "inmutable", "Recomendación de cada valor y noche, tal como fue al PDF"),
    ("intercambio/estado/**/*", "recalculable", "Estado operativo sin secretos (sesión, gasto, rutina, respaldo)"),
]
PATRON_CABEZA = re.compile(r"LoD3 · eslabón (\d+) · [^·]+ · ([0-9a-f]{16})")


# ---------------------------------------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------------------------------------

def sha256(ruta: Path, limite: int | None = None) -> str:
    h = hashlib.sha256()
    resto = limite
    with open(ruta, "rb") as f:
        while True:
            n = 1 << 20 if resto is None else min(1 << 20, resto)
            if n == 0:
                break
            trozo = f.read(n)
            if not trozo:
                break
            h.update(trozo)
            if resto is not None:
                resto -= len(trozo)
    return h.hexdigest()


def sha256_texto(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def hallazgo(ambito: str, gravedad: str, texto: str, evidencia: str = "") -> dict:
    return {"Ámbito": ambito, "Gravedad": gravedad, "Hallazgo": texto, "Evidencia": evidencia}


def leer_registros(ruta: str | None) -> list[tuple[str, str, str]]:
    if not ruta:
        return REGISTROS
    with open(ruta, encoding="utf-8") as f:
        return [(r["patron"], r["tipo"], r.get("descripcion", "")) for r in csv.DictReader(f)]


def inventario(raiz: Path, registros) -> dict[str, tuple[str, int]]:
    """ruta relativa → (tipo, tamaño); el primer patrón que la recoge decide su tipo."""
    out: dict[str, tuple[str, int]] = {}
    for patron, tipo, _ in registros:
        for p in sorted(raiz.glob(patron)):
            if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts:
                rel = p.relative_to(raiz).as_posix()
                out.setdefault(rel, (tipo, p.stat().st_size))
    return out


def leer_manifiesto(ruta: Path) -> dict[str, dict]:
    out = {}
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            if linea.startswith("#") or not linea.strip():
                continue
            tipo, tam, h, prefijo, rel = linea.rstrip("\n").split("\t", 4)
            out[rel] = {"tipo": tipo, "tamano": int(tam), "sha256": h, "prefijo_anterior": prefijo}
    return out


def leer_cadena(carpeta: Path) -> list[dict]:
    ruta = carpeta / "cadena.csv"
    if not ruta.exists():
        return []
    with open(ruta, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def eslabon(anterior: str, n: int, momento: str, huella: str) -> str:
    return sha256_texto(f"{anterior}|{n}|{momento}|{huella}")


def comparar_estado(previo: dict[str, dict], actual: dict[str, dict], cuando: str) -> list[dict]:
    """Registros de `previo` frente a `actual` (otro manifiesto o el disco). Manda el tipo vigente (el de `actual`):
    si la clasificación de REGISTROS se corrige, el archivo se juzga con la regla nueva desde ese eslabón."""
    H = []
    for rel, p in previo.items():
        a = actual.get(rel)
        if a is not None and a.get("tipo") and a["tipo"] != p["tipo"]:
            p = {**p, "tipo": a["tipo"]}
        if a is None:
            H.append(hallazgo("Registros", "Informativa" if p["tipo"] == "recalculable" else "Alta",
                              f"{rel} ({p['tipo']}) ya no existe {cuando}", f"sha256 anterior {p['sha256'][:16]}…"))
        elif p["tipo"] == "inmutable" and a["sha256"] != p["sha256"]:
            H.append(hallazgo("Registros", "Alta", f"{rel} (inmutable) ha cambiado {cuando}",
                              f"{p['sha256'][:16]}… → {a['sha256'][:16]}…"))
        elif p["tipo"] == "solo_anadir":
            if a["tamano"] < p["tamano"]:
                H.append(hallazgo("Registros", "Alta", f"{rel} (solo añadir) ha encogido {cuando}",
                                  f"{p['tamano']} → {a['tamano']} bytes"))
            elif a.get("prefijo_anterior") not in (None, "-", p["sha256"]):
                H.append(hallazgo("Registros", "Alta", f"{rel} (solo añadir): lo que ya tenía ha cambiado {cuando}",
                                  f"primeros {p['tamano']} bytes: {p['sha256'][:16]}… → {a['prefijo_anterior'][:16]}…"))
        elif p["tipo"] == "recalculable" and a["sha256"] != p["sha256"]:
            H.append(hallazgo("Registros", "Informativa", f"{rel} (recalculable) se ha reescrito {cuando}"))
    return H


# ---------------------------------------------------------------------------------------------------------
# cadena
# ---------------------------------------------------------------------------------------------------------

def cadena(args) -> int:
    raiz, carpeta = Path(args.raiz), Path(args.carpeta)
    (carpeta / "manifiestos").mkdir(parents=True, exist_ok=True)
    filas = leer_cadena(carpeta)
    previo = leer_manifiesto(carpeta / filas[-1]["manifiesto"]) if filas else {}
    momento = args.momento or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    n = len(filas) + 1
    inv = inventario(raiz, leer_registros(args.registros))
    lineas, actual = [], {}
    for rel, (tipo, tam) in sorted(inv.items()):
        h = sha256(raiz / rel)
        prefijo = "-"
        if rel in previo and tipo == "solo_anadir" and tam >= previo[rel]["tamano"]:
            prefijo = sha256(raiz / rel, previo[rel]["tamano"])
        actual[rel] = {"tipo": tipo, "tamano": tam, "sha256": h, "prefijo_anterior": prefijo}
        lineas.append(f"{tipo}\t{tam}\t{h}\t{prefijo}\t{rel}")
    nombre = f"manifiestos/{n:05d}_{momento[:10]}.tsv"
    texto = f"# manifiesto {n} · {momento} · raíz {raiz}\n" + "\n".join(lineas) + "\n"
    (carpeta / nombre).write_text(texto, encoding="utf-8")
    huella = sha256(carpeta / nombre)
    anterior = filas[-1]["eslabon"] if filas else GENESIS
    nuevo = eslabon(anterior, n, momento, huella)
    nueva_cadena = not (carpeta / "cadena.csv").exists()
    with open(carpeta / "cadena.csv", "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if nueva_cadena:
            w.writerow(["n", "momento_utc", "archivos", "bytes", "manifiesto", "huella_manifiesto",
                        "eslabon_anterior", "eslabon"])
        w.writerow([n, momento, len(actual), sum(a["tamano"] for a in actual.values()), nombre, huella, anterior, nuevo])
    cabeza = f"LoD3 · eslabón {n} · {momento} · {nuevo[:16]}"
    if args.publico:
        Path(args.publico).mkdir(parents=True, exist_ok=True)
        (Path(args.publico) / "cabeza.txt").write_text(cabeza + "\n", encoding="utf-8")
    H = [h for h in comparar_estado(previo, actual, "desde la noche anterior") if h["Gravedad"] != "Informativa"]
    for h in H:
        print(f"  ALERTA LoD3: {h['Hallazgo']} ({h['Evidencia']})", file=sys.stderr)
    print(cabeza)
    return 1 if any(h["Gravedad"] == "Alta" for h in H) else 0


# ---------------------------------------------------------------------------------------------------------
# verificar
# ---------------------------------------------------------------------------------------------------------

def anclas_telegram(ruta: str) -> dict[int, list[str]]:
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    mensajes = datos.get("messages", []) if isinstance(datos, dict) else datos
    out: dict[int, list[str]] = {}
    for m in mensajes:
        t = m.get("text", "") if isinstance(m, dict) else str(m)
        if isinstance(t, list):
            t = "".join(x if isinstance(x, str) else x.get("text", "") for x in t)
        for n, h in PATRON_CABEZA.findall(str(t)):
            out.setdefault(int(n), []).append(h)
    return out


def verificar_cadena(args) -> list[dict]:
    carpeta, raiz = Path(args.carpeta), Path(args.raiz)
    filas, H = leer_cadena(carpeta), []
    if not filas:
        return [hallazgo("Cadena", "Alta", f"no hay cadena en {carpeta}")]
    anterior, manifiestos = GENESIS, []
    for i, f in enumerate(filas, start=1):
        ruta = carpeta / f["manifiesto"]
        if int(f["n"]) != i:
            H.append(hallazgo("Cadena", "Alta", f"eslabón {f['n']} fuera de orden (se esperaba {i})"))
        if f["eslabon_anterior"] != anterior:
            H.append(hallazgo("Cadena", "Alta", f"el eslabón {i} no enlaza con el anterior"))
        if not ruta.exists():
            H.append(hallazgo("Cadena", "Alta", f"falta el manifiesto {f['manifiesto']}"))
            manifiestos.append(None)
        else:
            if sha256(ruta) != f["huella_manifiesto"]:
                H.append(hallazgo("Cadena", "Alta", f"el manifiesto {f['manifiesto']} no cuadra con su huella en la cadena"))
            manifiestos.append(leer_manifiesto(ruta))
        if eslabon(f["eslabon_anterior"], int(f["n"]), f["momento_utc"], f["huella_manifiesto"]) != f["eslabon"]:
            H.append(hallazgo("Cadena", "Alta", f"el eslabón {i} no es la huella de sus datos (cadena reescrita a mano)"))
        anterior = f["eslabon"]
    for k in range(1, len(manifiestos)):
        if manifiestos[k - 1] is not None and manifiestos[k] is not None:
            H += comparar_estado(manifiestos[k - 1], manifiestos[k], f"entre los eslabones {k} y {k + 1}")
    ultimo = manifiestos[-1]
    if ultimo is not None:
        disco = {}
        for rel, m in ultimo.items():
            p = raiz / rel
            if p.is_file():
                tam = p.stat().st_size
                pref = sha256(p, m["tamano"]) if m["tipo"] == "solo_anadir" and tam >= m["tamano"] else "-"
                disco[rel] = {"tipo": m["tipo"], "tamano": tam, "sha256": sha256(p), "prefijo_anterior": pref}
        H += comparar_estado(ultimo, disco, "desde el último eslabón (estado actual del disco)")
    if args.telegram:
        anclas = anclas_telegram(args.telegram)
        por_n = {int(f["n"]): f["eslabon"] for f in filas}
        for n, hs in sorted(anclas.items()):
            if n not in por_n:
                H.append(hallazgo("Anclaje", "Alta", f"Telegram publica el eslabón {n}, que no está en la cadena"))
            elif any(h != por_n[n][:16] for h in hs):
                H.append(hallazgo("Anclaje", "Alta", f"la cabeza publicada del eslabón {n} no coincide con la cadena",
                                  f"Telegram {hs[0]} · cadena {por_n[n][:16]}"))
        sin = [n for n in por_n if n not in anclas]
        if sin:
            H.append(hallazgo("Anclaje", "Media", f"{len(sin)} eslabones sin publicar en Telegram",
                              ", ".join(map(str, sin[:15]))))
    else:
        H.append(hallazgo("Anclaje", "Media", "no se ha comprobado el anclaje en Telegram (falta --telegram)"))
    return H


def verificar_huellas_sha256(raiz: Path, excluir: list[Path]) -> list[dict]:
    """Cada huellas.sha256 de los registros («hash  nombre», relativo a su carpeta) frente a sus archivos."""
    H = []
    for lista in sorted(raiz.rglob("huellas.sha256")):
        if any(lista.is_relative_to(e) for e in excluir):
            continue
        for linea in lista.read_text(encoding="utf-8").splitlines():
            if not linea.strip() or linea.startswith("#"):
                continue
            partes = linea.split(None, 1)
            if len(partes) != 2:
                continue
            h, nombre = partes[0], partes[1].strip().lstrip("*")
            p = lista.parent / nombre
            if not p.is_file():
                H.append(hallazgo("Huellas", "Alta", f"{p.relative_to(raiz)} figura en {lista.relative_to(raiz)} y no existe"))
            elif sha256(p) != h:
                H.append(hallazgo("Huellas", "Alta", f"{p.relative_to(raiz)} no cuadra con {lista.relative_to(raiz)}"))
    return H


def git(ruta: Path, *orden: str) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(ruta), *orden], capture_output=True, text=True, check=True,
                              timeout=120).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def verificar_sello(args) -> list[dict]:
    if not (args.sello and args.repo):
        return [hallazgo("Sello", "Media", "no se ha comprobado el sello de la LoD2 (faltan --sello y --repo)")]
    sello_p, repo = Path(args.sello), Path(args.repo)
    if not sello_p.exists():
        return [hallazgo("Sello", "Alta", f"no existe el sello {sello_p}")]
    s = json.loads(sello_p.read_text(encoding="utf-8"))
    H = []
    archivos = s.get("archivos", {})
    for rel, h in archivos.items():
        if rel.startswith("TradingAgents") or rel.startswith("modelos_referencia/"):
            continue
        p = repo / rel
        if not p.is_file():
            H.append(hallazgo("Sello", "Alta", f"{rel} está sellado y no existe en el repositorio"))
        elif sha256(p) != h:
            H.append(hallazgo("Sello", "Alta", f"{rel} no coincide con la versión validada", f"sello {h[:16]}…"))
    presentes = [repo / f for f in SELLADO_RAIZ if (repo / f).is_file()]
    for c in SELLADO:
        presentes += [p for p in (repo / c).rglob("*") if p.is_file() and "__pycache__" not in p.parts
                      and p.suffix not in (".pyc", ".pyo")]
    for p in sorted(presentes):
        rel = p.relative_to(repo).as_posix()
        if rel not in archivos:
            H.append(hallazgo("Sello", "Alta", f"{rel} está en el repositorio y no en el sello (archivo nuevo sin validar)"))
    clave_c = "modelos_referencia/congelado (huellas.sha256)"
    if clave_c in archivos:
        if not args.congelado:
            H.append(hallazgo("Sello", "Media", "no se ha comprobado el congelado de los modelos de referencia (--congelado)"))
        else:
            lista = Path(args.congelado) / "huellas.sha256"
            if not lista.exists() or sha256(lista) != archivos[clave_c]:
                H.append(hallazgo("Sello", "Alta", "las huellas del congelado de los modelos de referencia no son las selladas"))
    if any(k.startswith("TradingAgents") for k in archivos):
        if not args.tradingagents:
            H.append(hallazgo("Sello", "Media", "no se ha comprobado TradingAgents (falta --tradingagents)"))
        else:
            commit = git(Path(args.tradingagents), "rev-parse", "HEAD")
            diff = git(Path(args.tradingagents), "diff", "HEAD", "--", ".")
            if commit is None or diff is None:
                H.append(hallazgo("Sello", "Alta", f"{args.tradingagents} no es un repositorio git legible"))
            else:
                if commit.strip() != archivos.get("TradingAgents (commit)"):
                    H.append(hallazgo("Sello", "Alta", "TradingAgents no está en el commit sellado",
                                      f"{commit.strip()[:12]} frente a {archivos.get('TradingAgents (commit)', '')[:12]}"))
                if sha256_texto(diff) != archivos.get("TradingAgents (diff sobre el commit)"):
                    H.append(hallazgo("Sello", "Alta", "el parche aplicado a TradingAgents no es el sellado"))
    return H


def verificar(args) -> list[dict]:
    H = verificar_cadena(args)
    excluir = [Path(args.carpeta).resolve()] + ([Path(args.repo).resolve()] if args.repo else [])
    H += verificar_huellas_sha256(Path(args.raiz).resolve(), excluir)
    H += verificar_sello(args)
    return H


# ---------------------------------------------------------------------------------------------------------
# accesos
# ---------------------------------------------------------------------------------------------------------

MESES = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
                                     "Dec"], start=1)}


def _momento_syslog(linea: str, anio: int) -> datetime | None:
    m = re.match(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", linea)
    if m:
        return datetime.fromisoformat(m.group(1))
    m = re.match(r"([A-Z][a-z]{2})\s+(\d{1,2}) (\d{2}):(\d{2}):(\d{2})", linea)
    if m and m.group(1) in MESES:
        return datetime(anio, MESES[m.group(1)], int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)))
    return None


def accesos(args) -> list[dict]:
    H = []
    inicio = datetime.fromisoformat(args.inicio)
    fin = datetime.fromisoformat(args.fin) + timedelta(days=1)
    conocidas = {x.strip() for x in (args.ips_conocidas or "").split(",") if x.strip()}
    oficinas = {"tfg-fo", "tfg-bo", "tfg-mo", "tfg-lod2", "tfg-lod3", "tfg-tg", "n8n"}
    if args.auth_log:
        n_ssh = 0
        for linea in Path(args.auth_log).read_text(encoding="utf-8", errors="replace").splitlines():
            t = _momento_syslog(linea, inicio.year)
            if t is None or not (inicio <= t < fin):
                continue
            m = re.search(r"Accepted (\S+) for (\S+) from (\S+)", linea)
            if m:
                n_ssh += 1
                metodo, usuario, ip = m.groups()
                if metodo == "password":
                    H.append(hallazgo("Accesos", "Alta", f"acceso SSH con contraseña de {usuario} desde {ip} el {t}",
                                      "la VM solo admite clave pública"))
                if usuario in oficinas:
                    H.append(hallazgo("Accesos", "Alta", f"acceso SSH con el usuario de oficina {usuario} el {t}"))
                if conocidas and ip not in conocidas:
                    H.append(hallazgo("Accesos", "Alta", f"acceso SSH de {usuario} desde una IP desconocida ({ip}) el {t}"))
                continue
            m = re.search(r"sudo:\s+(\S+) : .*?USER=(\S+) ; COMMAND=(.*)$", linea)
            if m:
                usuario, como, orden = m.groups()
                sensible = any(x in orden for x in ("/srv/tfg/repo", "/srv/tfg/tradingagents", "/etc/systemd",
                                                    "/etc/sudoers", "/etc/tfg", "setfacl", "chmod", "chown", "useradd",
                                                    "usermod", "iptables", "nft"))
                desde_sistema = usuario in oficinas      # ningún usuario de oficina, ni tfg-tg ni n8n, tiene sudo
                H.append(hallazgo("Accesos", "Alta" if sensible or como in oficinas or desde_sistema else "Media",
                                  f"sudo de {usuario} como {como} el {t}: {orden.strip()[:140]}",
                                  "cambio en código, servicios, permisos o red" if sensible else
                                  ("un usuario de sistema no debería poder usar sudo" if desde_sistema else
                                   "actuar como una oficina" if como in oficinas else "")))
                continue
            m = re.search(r"pam_unix\((su|su-l|sudo-i|sudo):session\): session opened for user (\S+)", linea)
            if m and m.group(2).split("(")[0] in oficinas:
                H.append(hallazgo("Accesos", "Alta", f"sesión abierta como {m.group(2)} con {m.group(1)} el {t}"))
        H.append(hallazgo("Accesos", "Informativa", f"{n_ssh} accesos SSH aceptados en el periodo"))
    else:
        H.append(hallazgo("Accesos", "Media", "no se ha revisado el registro de SSH y sudo (falta --auth-log)"))
    if args.key_vault_log:
        texto = Path(args.key_vault_log).read_text(encoding="utf-8")
        try:
            datos = json.loads(texto)
            registros = datos.get("records", datos) if isinstance(datos, dict) else datos
        except json.JSONDecodeError:
            registros = [json.loads(x) for x in texto.splitlines() if x.strip()]
        esperadas = {x.strip() for x in (args.identidades or "").split(",") if x.strip()}
        vistas = {}
        for r in registros:
            t = datetime.fromisoformat(str(r.get("time", "")).replace("Z", "+00:00")).replace(tzinfo=None)
            if not (inicio <= t < fin):
                continue
            op = r.get("operationName", "")
            claim = (r.get("identity") or {}).get("claim") or {}
            quien = claim.get("oid") or claim.get("appid") or claim.get("upn") or "desconocida"
            secreto = str((r.get("properties") or {}).get("id", "")).split("/secrets/")[-1].split("/")[0]
            vistas[quien] = vistas.get(quien, 0) + 1
            escritura = any(op.startswith(p) for p in ("SecretSet", "SecretDelete", "SecretPurge", "SecretRestore",
                                                       "SecretUpdate", "VaultPut", "VaultPatch"))
            if escritura:
                renovacion = secreto == args.secretos_sesion and (not esperadas or quien in esperadas)
                H.append(hallazgo("Key Vault", "Informativa" if renovacion else "Alta",
                                  f"{op} de {secreto or 'la bóveda'} por {quien} el {t}",
                                  "renovación de la sesión de Trade Republic" if renovacion else "escritura en enero"))
            elif esperadas and quien not in esperadas:
                H.append(hallazgo("Key Vault", "Alta", f"{op} de {secreto} por una identidad no esperada ({quien}) el {t}"))
        H.append(hallazgo("Key Vault", "Informativa", "identidades vistas en el periodo: "
                          + (", ".join(f"{k} ({v})" for k, v in sorted(vistas.items())) if vistas else "ninguna")))
    else:
        H.append(hallazgo("Key Vault", "Media", "no se ha revisado el registro de Key Vault (falta --key-vault-log)"))
    return H


# ---------------------------------------------------------------------------------------------------------
# cambios
# ---------------------------------------------------------------------------------------------------------

def leer_desviaciones(ruta: str | None) -> list[dict]:
    if not ruta:
        return []
    with open(ruta, encoding="utf-8") as f:
        return [{"fecha": datetime.strptime(r["fecha"].strip(), "%d/%m/%Y" if "/" in r["fecha"] else "%Y-%m-%d").date(),
                 "texto": " ".join(str(v) for v in r.values())} for r in csv.DictReader(f)]


def cambios(args) -> list[dict]:
    H = []
    desv = leer_desviaciones(args.desviaciones)
    if not args.desviaciones:
        H.append(hallazgo("Cambios", "Media", "no se ha cruzado con el registro de desviaciones (falta --desviaciones)"))
    for nombre, ruta in (("repositorio del TFG", args.repo), ("TradingAgents", args.tradingagents)):
        if not ruta:
            continue
        salida = git(Path(ruta), "log", f"--since={args.inicio} 00:00", f"--until={args.fin} 23:59:59",
                     "--date=short", "--pretty=format:%H|%ad|%an|%s", "--name-only")
        if salida is None:
            H.append(hallazgo("Cambios", "Alta", f"{ruta} no es un repositorio git legible ({nombre})"))
            continue
        commits, actual = [], None
        for linea in salida.splitlines():
            if "|" in linea and re.match(r"^[0-9a-f]{40}\|", linea):
                h, fecha, autor, asunto = linea.split("|", 3)
                actual = {"hash": h, "fecha": datetime.strptime(fecha, "%Y-%m-%d").date(), "autor": autor,
                          "asunto": asunto, "archivos": []}
                commits.append(actual)
            elif linea.strip() and actual is not None:
                actual["archivos"].append(linea.strip())
        for c in commits:
            anotado = [d for d in desv if c["hash"][:7] in d["texto"] or abs((d["fecha"] - c["fecha"]).days) <= 1]
            H.append(hallazgo("Cambios", "Informativa" if anotado else "Alta",
                              f"{nombre}: commit {c['hash'][:10]} del {c['fecha']} ({c['asunto'][:80]})"
                              + ("" if anotado else " sin desviación anotada en el apartado 11"),
                              f"{len(c['archivos'])} archivos: " + ", ".join(c["archivos"][:6])))
        pendiente = git(Path(ruta), "status", "--porcelain")
        if pendiente and pendiente.strip():
            n = len(pendiente.strip().splitlines())
            H.append(hallazgo("Cambios", "Alta" if nombre == "repositorio del TFG" else "Media",
                              f"{nombre}: {n} cambios sin confirmar en la copia de trabajo",
                              pendiente.strip().splitlines()[0][:100]))
    return H


# ---------------------------------------------------------------------------------------------------------
# supervision
# ---------------------------------------------------------------------------------------------------------

DIARIO = "intercambio/diario/diario_decisiones.csv"
LIMITES = "fo/limites/cortacircuitos/rentabilidades_con_y_sin.csv"


def _filas_csv(texto: str, cabecera: list[str] | None = None) -> list[dict]:
    lineas = [x for x in texto.splitlines() if x.strip()]
    if cabecera is None:
        return list(csv.DictReader(lineas))
    return [dict(zip(cabecera, r)) for r in csv.reader(lineas)]


def _manifiestos(carpeta: Path) -> list[tuple[str, dict]]:
    return [(f["momento_utc"], leer_manifiesto(carpeta / f["manifiesto"])) for f in leer_cadena(carpeta)
            if (carpeta / f["manifiesto"]).is_file()]


def supervision(args) -> list[dict]:
    """Supervisión humana y controles, con la biblioteca estándar (no depende del código auditado)."""
    H, raiz, carpeta = [], Path(args.raiz), Path(args.carpeta)
    inicio, fin = args.inicio, args.fin
    ruta = raiz / DIARIO
    if not ruta.is_file():
        return [hallazgo("Supervisión", "Media", "no hay diario de decisiones del humano", str(ruta))]
    bruto = ruta.read_bytes()
    filas = _filas_csv(bruto.decode("utf-8", errors="replace"))
    norm = [{(k or "").strip().lower(): (v or "").strip() for k, v in f.items()} for f in filas]
    norm = [f for f in norm if inicio <= f.get("fecha", "")[:10] <= fin]
    sin_motivo = [f for f in norm if f.get("accion") and not f.get("motivo")]
    if sin_motivo:
        H.append(hallazgo("Supervisión", "Media", f"{len(sin_motivo)} decisiones del diario con acción y sin motivo",
                          ", ".join(f"{f.get('fecha')} {f.get('valor')}" for f in sin_motivo[:8])))
    bloques: dict[tuple, list[dict]] = {}
    for f in norm:
        if f.get("accion", "").lower() == "aprueba":
            bloques.setdefault((f.get("fecha", "")[:10], f.get("hora", ""), f.get("motivo", "").lower()), []).append(f)
    for (dia, hora, motivo), g in sorted(bloques.items()):
        if len(g) >= 3:
            H.append(hallazgo("Supervisión", "Media", f"aprobación en bloque: {len(g)} aprobaciones el {dia} a las "
                              f"{hora or '(sin hora)'} con el mismo motivo", f"motivo: «{motivo[:60] or 'vacío'}»"))
    # Relleno a posteriori: filas que aparecen en el diario dos o más días después de su fecha
    cabecera = next(csv.reader([bruto.decode("utf-8", errors="replace").splitlines()[0]])) if bruto else []
    cabecera = [c.strip().lower() for c in cabecera]
    previo, tardias = None, []
    for momento, man in _manifiestos(carpeta):
        m = man.get(DIARIO)
        if m is None:
            continue
        if previo is not None and m["tamano"] > previo and m["tamano"] <= len(bruto):
            nuevas = _filas_csv(bruto[previo:m["tamano"]].decode("utf-8", errors="replace"), cabecera)
            dia_cadena = datetime.strptime(momento[:10], "%Y-%m-%d").date()
            for f in nuevas:
                try:
                    dia_f = datetime.strptime(f.get("fecha", "")[:10], "%Y-%m-%d").date()
                except ValueError:
                    continue
                if (dia_cadena - dia_f).days >= 2 and inicio <= str(dia_f) <= fin:
                    tardias.append(f"{dia_f} {f.get('valor')} (anotada antes del eslabón del {dia_cadena})")
        previo = m["tamano"]
    if tardias:
        H.append(hallazgo("Supervisión", "Media", f"{len(tardias)} filas del diario añadidas dos o más días después de "
                          "su fecha (posible relleno a posteriori)", "; ".join(tardias[:8])))
    # Límites recalculados cada noche laborable del periodo. Desde el 30/12/2026 el eslabón se hace esa misma noche, en
    # el cierre del día (hacia las 23:15 de Madrid, las 22 en UTC); antes, a la mañana siguiente, de martes a sábado
    # (§11). Un eslabón de antes del mediodía (UTC) cubre la noche anterior; uno de la tarde o la noche, la suya.
    anterior, sin_recalcular, vistas = None, [], 0
    for momento, man in _manifiestos(carpeta):
        manana = momento[11:13].isdigit() and int(momento[11:13]) < 12
        dia = datetime.strptime(momento[:10], "%Y-%m-%d").date() - timedelta(days=1 if manana else 0)
        m = man.get(LIMITES)
        if inicio <= str(dia) <= fin and dia.weekday() < 5:
            vistas += 1
            if m is None or (anterior is not None and m["sha256"] == anterior):
                sin_recalcular.append(str(dia))
        anterior = m["sha256"] if m else anterior
    if vistas == 0:
        H.append(hallazgo("Supervisión", "Media", "ningún eslabón de la cadena en noches laborables del periodo: no se "
                          "puede comprobar que los límites corrieran", LIMITES))
    elif sin_recalcular:
        H.append(hallazgo("Supervisión", "Media", f"los límites no se recalcularon {len(sin_recalcular)} noches "
                          "laborables (revisa si fueron festivos en todas las bolsas)", ", ".join(sin_recalcular[:10])))
    return H


# ---------------------------------------------------------------------------------------------------------
# informe
# ---------------------------------------------------------------------------------------------------------

def _tabla(H: list[dict]) -> str:
    if not H:
        return "Sin hallazgos."
    filas = ["| ID | Ámbito | Gravedad | Hallazgo | Evidencia |", "|---|---|---|---|---|"]
    for i, h in enumerate(H, start=1):
        filas.append(f"| L3-{i:02d} | {h['Ámbito']} | {h['Gravedad']} | {h['Hallazgo'].replace('|', '/')} | "
                     f"{h['Evidencia'].replace('|', '/')} |")
    return "\n".join(filas)


def informe(args) -> list[dict]:
    partes = {"Integridad de registros, cadena y sellos": verificar(args), "Accesos": accesos(args),
              "Cambios frente al registro de desviaciones": cambios(args),
              "Supervisión humana y controles": supervision(args)}
    todos = [h for H in partes.values() for h in H]
    altas = sum(h["Gravedad"] == "Alta" for h in todos)
    medias = sum(h["Gravedad"] == "Media" for h in todos)
    dictamen = ("Sin salvedades" if not altas and not medias else
                "Con salvedades (limitaciones de alcance)" if not altas else "Con salvedades")
    hoy = datetime.now().strftime("%Y-%m-%d %H:%M")
    filas = leer_cadena(Path(args.carpeta))
    L = ["# Informe de auditoría interna (tercera línea)\n",
         f"Fecha: {hoy} · Periodo: {args.inicio} a {args.fin} · Auditor: {args.auditor or '________'}\n",
         "## 1. Dictamen\n",
         f"**{dictamen}.** {altas} hallazgos de gravedad alta, {medias} de gravedad media.\n",
         "## 2. Alcance\n",
         f"- Cadena de huellas: {len(filas)} eslabones" + (f", del {filas[0]['momento_utc']} al {filas[-1]['momento_utc']}"
                                                          if filas else "") + ".",
         f"- Anclaje externo: {'exportación de Telegram ' + args.telegram if args.telegram else 'no comprobado'}.",
         f"- Sello de la LoD2: {args.sello or 'no comprobado'}; repositorio: {args.repo or '-'}; "
         f"TradingAgents: {args.tradingagents or 'no comprobado'}.",
         f"- Accesos: {args.auth_log or 'sin auth.log'}; Key Vault: {args.key_vault_log or 'sin registro'}.",
         f"- Desviaciones del plan: {args.desviaciones or 'sin registro'}.\n",
         "La auditoría no comprueba si los modelos son correctos (eso es de la validación) ni si el riesgo está bien "
         "medido (eso es del Middle Office): comprueba que lo que se registró es lo que pasó, que no se ha tocado y que "
         "cada cambio está anotado.\n"]
    for i, (titulo, H) in enumerate(partes.items(), start=3):
        H = sorted(H, key=lambda h: ORDEN[h["Gravedad"]])
        L += [f"## {i}. {titulo}\n", _tabla(H), ""]
    L += ["## Firma\n", "Auditor: ________________________    Fecha: ____________\n"]
    Path(args.carpeta).mkdir(parents=True, exist_ok=True)
    (Path(args.carpeta) / "informe_lod3.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Dictamen: {dictamen}. Informe en {Path(args.carpeta) / 'informe_lod3.md'}")
    return todos


def _imprimir(H: list[dict]) -> int:
    for h in sorted(H, key=lambda h: ORDEN[h["Gravedad"]]):
        print(f"  [{h['Gravedad']}] {h['Ámbito']}: {h['Hallazgo']}" + (f" · {h['Evidencia']}" if h["Evidencia"] else ""))
    altas = sum(h["Gravedad"] == "Alta" for h in H)
    print(f"{altas} hallazgos de gravedad alta.")
    return 1 if altas else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Auditoría interna (LoD3) del sistema multiagente")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def comunes(p, registros=True):
        p.add_argument("--raiz", default="/srv/tfg", help="raíz de los registros de la VM")
        p.add_argument("--carpeta", default="auditoria_lod3", help="carpeta de la auditoría (cadena y manifiestos)")
        if registros:
            p.add_argument("--registros", help="CSV patron,tipo,descripcion en vez de la lista de la VM")

    def sellos(p):
        p.add_argument("--telegram", help="result.json de la exportación del chat de Telegram")
        p.add_argument("--repo", help="raíz del repositorio sellado")
        p.add_argument("--sello", help="sello.json de la validación (LoD2)")
        p.add_argument("--congelado", help="carpeta congelado de los modelos de referencia")
        p.add_argument("--tradingagents", help="copia de trabajo de TradingAgents (git)")

    def periodo(p):
        p.add_argument("--inicio", default="2027-01-01")
        p.add_argument("--fin", default="2027-01-31")

    def acc(p):
        p.add_argument("--auth-log", help="auth.log de la VM (SSH, sudo, su)")
        p.add_argument("--ips-conocidas", help="IP desde las que se espera entrar, separadas por comas")
        p.add_argument("--key-vault-log", help="registro de diagnóstico de Key Vault (JSON o JSON por línea)")
        p.add_argument("--identidades", help="identidades (oid o appid) que pueden leer secretos, separadas por comas")
        p.add_argument("--secretos-sesion", default="tr-sesion",
                       help="secreto de la sesión de Trade Republic (el único que se puede reescribir: renovación)")

    p = sub.add_parser("cadena")
    comunes(p)
    p.add_argument("--publico", help="carpeta donde se deja cabeza.txt para el PDF de Telegram")
    p.add_argument("--momento", help="solo pruebas: momento UTC del eslabón")
    p.set_defaults(f=lambda a: cadena(a))
    p = sub.add_parser("verificar")
    comunes(p)
    sellos(p)
    p.set_defaults(f=lambda a: _imprimir(verificar(a)))
    p = sub.add_parser("accesos")
    periodo(p)
    acc(p)
    p.set_defaults(f=lambda a: _imprimir(accesos(a)))
    p = sub.add_parser("cambios")
    periodo(p)
    p.add_argument("--repo")
    p.add_argument("--tradingagents")
    p.add_argument("--desviaciones", help="registro de desviaciones del plan (CSV fecha,cambio[,commit])")
    p.set_defaults(f=lambda a: _imprimir(cambios(a)))
    p = sub.add_parser("supervision")
    comunes(p)
    periodo(p)
    p.set_defaults(f=lambda a: _imprimir(supervision(a)))
    p = sub.add_parser("informe")
    comunes(p)
    sellos(p)
    periodo(p)
    acc(p)
    p.add_argument("--desviaciones", help="registro de desviaciones del plan (CSV fecha,cambio[,commit])")
    p.add_argument("--auditor", default="")
    p.set_defaults(f=lambda a: _imprimir(informe(a)))
    args = ap.parse_args(argv)
    return args.f(args)


if __name__ == "__main__":
    sys.exit(main())
