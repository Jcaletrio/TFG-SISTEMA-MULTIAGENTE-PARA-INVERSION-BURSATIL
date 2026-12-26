#!/usr/bin/env python3
"""
prueba_estructura.py — Reglas de la organización por oficinas y líneas de defensa, comprobadas en el código.

Oficina: Validación independiente (pruebas) · Línea: segunda línea (LoD2)
Propietario: Validación (tfg-lod2)
Cuándo corre: antes de sellar y en cada cambio
Lee: el paquete tfg y los de infraestructura (api_key, trade_republic, n8n_telegram, maquina_virtual)
Escribe: nada (sale con 1 si una regla se incumple)

Reglas
  R1  Cada módulo se importa sin errores.
  R2  Dependencias permitidas (de quién puede usar el código de quién):
        comun            → solo comun
        lod1_front_office → comun y Front Office
        lod1_back_office  → comun, Front Office y Back Office (apunta lo que decide el Front Office)
        lod2_middle_office → comun, primera línea y Middle Office
        lod2_validacion   → comun, primera línea, Middle Office y validación
        lod3_auditoria    → nada del paquete: su comprobación no depende del código que audita
      La primera línea nunca importa código de la segunda ni de la tercera.
      Infraestructura (carpetas pedidas el 24/12/2026):
        api_key          → nada del repositorio (solo librería estándar: lo importan el lanzador y la LoD2)
        trade_republic   → solo tfg.comun (el universo)
        n8n_telegram     → nada del repositorio (no puede importar nada en sombra: ni riesgo, ni límites, ni
                           modelos de referencia)
        maquina_virtual  → solo maquina_virtual (corre como root con el Python del sistema)
        comun y lod1_front_office pueden importar api_key (precio y topes de la API: una sola forma de calcularlos).
  R3  pytr solo se importa en trade_republic/tr_lectura.py, y ningún otro módulo usa sus métodos de órdenes.
  R4  Cada script lleva la cabecera estándar: Oficina, Propietario, Cuándo corre, Lee y Escribe.
  R5  Ningún script toca sys.path (todo se importa como paquete: python -m tfg.…).
  R6  En la carpeta de los agentes (lod1_front_office/agentes) no hay código Python que se pueda ejecutar.
  R7  Ningún módulo de la primera línea escribe en las carpetas por defecto del Middle Office, de la validación o
      de la auditoría.

Uso: PYTHONPATH=. python pruebas/prueba_estructura.py
"""
from __future__ import annotations

import ast
import importlib
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PAQUETE = RAIZ / "tfg"
INFRA = ("api_key", "trade_republic", "n8n_telegram", "maquina_virtual")
PERMITIDO_INFRA = {          # paquete de infraestructura → prefijos del repositorio que puede importar
    "api_key": {"api_key"},
    "trade_republic": {"trade_republic", "tfg.comun"},
    "n8n_telegram": {"n8n_telegram"},
    "maquina_virtual": {"maquina_virtual"},
}
LECTOR_TR = "trade_republic.tr_lectura"
PERMITIDO = {
    "comun": {"comun"},
    "lod1_front_office": {"comun", "lod1_front_office"},
    "lod1_back_office": {"comun", "lod1_front_office", "lod1_back_office"},
    "lod2_middle_office": {"comun", "lod1_front_office", "lod1_back_office", "lod2_middle_office"},
    "lod2_validacion": {"comun", "lod1_front_office", "lod1_back_office", "lod2_middle_office", "lod2_validacion"},
    "lod3_auditoria": set(),
}
CABECERA = ("Oficina:", "Propietario:", "Cuándo corre:", "Lee:", "Escribe:")
CARPETAS_LOD2_LOD3 = ("motor_riesgo", "backtesting_var", "alerta_cartera_real", "validacion_lod2", "auditoria_lod3",
                      "gobierno")


def modulos() -> list[Path]:
    return sorted(p for p in PAQUETE.rglob("*.py") if p.name != "__init__.py")


def modulos_infra() -> list[Path]:
    return sorted(p for c in INFRA for p in (RAIZ / c).rglob("*.py") if p.name != "__init__.py")


def nombre(p: Path) -> str:
    return ".".join(p.relative_to(RAIZ).with_suffix("").parts)


def capa(mod: str) -> str:
    return mod.split(".")[1]


def importados(arbol: ast.Module) -> set[str]:
    out = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            out.add(n.module)
    return out


def main() -> int:
    fallos: list[str] = []

    def ok(cond: bool, texto: str) -> None:
        print(f"  {'✔' if cond else '✘'} {texto}")
        if not cond:
            fallos.append(texto)

    ms = modulos()
    mi = modulos_infra()
    print(f"{len(ms)} módulos en tfg/ y {len(mi)} en las carpetas de infraestructura ({', '.join(INFRA)})")
    errores = []
    for p in ms + mi:
        try:
            importlib.import_module(nombre(p))
        except Exception as exc:                       # noqa: BLE001
            errores.append(f"{nombre(p)}: {exc!r}")
    ok(not errores, "R1 todos los módulos se importan" + (f": {errores}" if errores else ""))

    malas, pytr_fuera, sin_cabecera, con_syspath, escriben_lejos = [], [], [], [], []
    for p in mi:
        mod, texto = nombre(p), p.read_text(encoding="utf-8")
        arbol = ast.parse(texto)
        paquete = mod.split(".")[0]
        for imp in importados(arbol):
            raiz_imp = imp.split(".")[0]
            if raiz_imp in INFRA + ("tfg",) and not any(imp == x or imp.startswith(x + ".")
                                                         for x in PERMITIDO_INFRA[paquete]):
                malas.append(f"{mod} → {imp}")
            if raiz_imp == "pytr" and mod != LECTOR_TR:
                pytr_fuera.append(mod)
        if mod != LECTOR_TR and re.search(r"\.(buy_order|sell_order|limit_order|market_order|"
                                          r"stop_market_order|cancel_order)\(", texto):
            pytr_fuera.append(f"{mod} (órdenes)")
        if not all(c in (ast.get_docstring(arbol) or "") for c in CABECERA):
            sin_cabecera.append(mod)
        if "sys.path.insert" in texto or "sys.path.append" in texto:
            con_syspath.append(mod)
    for p in ms:
        mod, texto = nombre(p), p.read_text(encoding="utf-8")
        arbol = ast.parse(texto)
        for imp in importados(arbol):
            if imp.startswith("tfg."):
                destino = imp.split(".")[1]
                if destino not in PERMITIDO[capa(mod)]:
                    malas.append(f"{mod} → {imp}")
            raiz_imp = imp.split(".")[0]
            if raiz_imp in INFRA and not (raiz_imp == "api_key" and capa(mod) in ("comun", "lod1_front_office")):
                malas.append(f"{mod} → {imp}")
            if raiz_imp == "pytr":
                pytr_fuera.append(mod)
        if re.search(r"\.(buy_order|sell_order|limit_order|market_order|"
                                                                   r"stop_market_order|cancel_order)\(", texto):
            pytr_fuera.append(f"{mod} (órdenes)")
        doc = ast.get_docstring(arbol) or ""
        if not all(c in doc for c in CABECERA):
            sin_cabecera.append(mod)
        if "sys.path.insert" in texto or "sys.path.append" in texto:
            con_syspath.append(mod)
        if capa(mod).startswith("lod1"):
            for c in CARPETAS_LOD2_LOD3:
                if re.search(rf'default="{c}', texto):
                    escriben_lejos.append(f"{mod} → {c}")
    ok(not malas, "R2 cada oficina solo usa código de las capas permitidas" + (f": {malas}" if malas else ""))
    ok(not pytr_fuera, "R3 pytr y sus órdenes solo en trade_republic/tr_lectura.py" + (f": {pytr_fuera}" if pytr_fuera else ""))
    pruebas = sorted((RAIZ / "pruebas").glob("*.py"))
    sin_cabecera += [p.name for p in pruebas if not all(c in (ast.get_docstring(ast.parse(p.read_text())) or "")
                                                        for c in CABECERA)]
    ok(not sin_cabecera, f"R4 cabecera estándar en los {len(ms) + len(mi) + len(pruebas)} scripts"
       + (f": faltan {sin_cabecera}" if sin_cabecera else ""))
    ok(not con_syspath, "R5 ningún script toca sys.path" + (f": {con_syspath}" if con_syspath else ""))
    agentes = PAQUETE / "lod1_front_office" / "agentes"
    ok(agentes.is_dir() and not list(agentes.rglob("*.py")) and not (agentes / "__init__.py").exists(),
       "R6 la carpeta de los agentes solo tiene el parche, sus notas y datos (ningún .py ejecutable)")
    ok(not escriben_lejos, "R7 la primera línea no escribe en carpetas de la segunda ni de la tercera"
       + (f": {escriben_lejos}" if escriben_lejos else ""))
    # Sanidad de la propia regla R2: un caso prohibido se detecta
    ok("lod2_validacion" not in PERMITIDO["lod1_front_office"] and not PERMITIDO["lod3_auditoria"],
       "R2 (control de la regla): el Front Office no puede importar validación y la auditoría no importa nada del paquete")
    ok(PERMITIDO_INFRA["n8n_telegram"] == {"n8n_telegram"} and PERMITIDO_INFRA["api_key"] == {"api_key"},
       "R2 (control de la regla): Telegram no importa nada del paquete (nada en sombra llega al móvil) y api_key tampoco")
    print("Resultado:", "todo correcto" if not fallos else f"{len(fallos)} fallos")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
