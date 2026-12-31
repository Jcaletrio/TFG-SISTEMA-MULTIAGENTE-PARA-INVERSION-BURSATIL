"""
Inventario de las salidas del Sistema 2 y raíz de los datos de cada modo.

Fase 0 de docs/PROMPT_DJANGO_APP.md. Cada salida dice qué pestañas la enseñan, su ruta relativa a /srv/tfg (la misma
en la copia local del contenedor «respaldo» y en datos_demo/), el formato, el script que la escribe, cuándo se
actualiza y desde cuándo se puede ver con los datos reales. Sale de la línea «Escribe:» y de «Cuándo corre:» del
docstring de cada script, comprobadas el 28/12/2026.

Reglas que salen de aquí:
  - Ningún lector elige la raíz por su cuenta: la pide a raiz(modo). El modo de prueba solo recibe datos_demo/.
  - Con los datos reales, antes del fin de la sombra solo se descargan las rutas marcadas SIEMPRE (lista de
    permitidos, no de prohibidos: una carpeta nueva que nadie haya clasificado no se descarga).
  - Los registros de llamadas de TradingAgents (fo/.tradingagents/llamadas/) llevan el texto completo de los
    mensajes y de las respuestas, es decir, los informes de los analistas: están en sombra. En enero, el gasto de la
    API sale de intercambio/estado/fo/gasto_api.json, que ya calcula api_key.coste en la VM («una sola forma»).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .modo import PRUEBA, validar

APP = Path(__file__).resolve().parents[2]          # django_app/
DATOS_DEMO = APP / "datos_demo"
DATOS_LOCALES = APP / "datos_locales"
RESPALDO_LOCAL = DATOS_LOCALES / "respaldo"         # espejo del contenedor «respaldo» (mismas rutas que /srv/tfg)
OBSIDIAN_LOCAL = DATOS_LOCALES / "obsidian"         # espejo del contenedor «obsidian» (notas que ya ve el humano)
# El diario del portátil (el que escribe Javier y sube al contenedor «diario»): la carpeta «diario» junto al
# repositorio, la misma que usa por defecto maquina_virtual/portatil/diario.py. TFG_DIARIO, si está puesta, manda.
DIARIO_LOCAL = Path(os.environ["TFG_DIARIO"]) if os.environ.get("TFG_DIARIO") else APP.parent.parent / "diario"

SIEMPRE = "siempre"
SOMBRA = "sombra"                                   # visible desde el fin de la sombra (01/02/2027, H4)


@dataclass(frozen=True)
class Salida:
    clave: str
    pestanas: tuple[str, ...]
    ruta: str            # relativa a /srv/tfg; <fecha>, <valor>, <ventana> y <instante> son marcadores
    formato: str
    script: str
    cuando: str
    visible: str         # SIEMPRE o SOMBRA
    contenedor: str = "respaldo"

    @property
    def prefijo(self) -> str:
        """La parte fija de la ruta (hasta la carpeta del primer marcador): lo que pide la sincronización."""
        if "<" not in self.ruta:
            return self.ruta
        base = self.ruta[: self.ruta.index("<")]
        return base[: base.rfind("/") + 1]


SALIDAS: tuple[Salida, ...] = (
    # ── Front Office (noche) ────────────────────────────────────────────────────────────────────────────────────
    Salida("recomendaciones", ("inicio", "recomendaciones"), "intercambio/recomendaciones/<fecha>/<valor>.json",
           "JSON", "tfg/lod1_front_office/ejecutar_universo.py", "cada noche laborable, 22:35–23:00", SIEMPRE),
    Salida("agentes_estado", ("inicio", "operacion"), "intercambio/estado/fo/agentes_<fecha>.json",
           "JSON", "tfg/lod1_front_office/ejecutar_universo.py", "cada noche laborable", SIEMPRE),
    Salida("gasto_api", ("inicio", "operacion"), "intercambio/estado/fo/gasto_api.json",
           "JSON (api_key.coste)", "tfg/lod1_front_office/ejecutar_universo.py", "cada noche laborable", SIEMPRE),
    Salida("parada_fo", ("inicio",), "intercambio/parada/fo/ultima.txt",
           "texto", "tfg/lod1_front_office/antes_de_ejecutar.py", "cada noche laborable, 22:35", SIEMPRE),
    Salida("informes_analistas", ("recomendaciones",), "fo/.tradingagents/logs/",
           "JSON (full_states_log_*.json)", "TradingAgents (tfg-fo-agentes)", "cada noche laborable", SOMBRA),
    Salida("llamadas_api", ("operacion",), "fo/.tradingagents/llamadas/",
           "JSONL (mensajes y respuestas completos)", "TradingAgents (registro de llamadas del parche)",
           "cada noche laborable", SOMBRA),
    Salida("limites", ("limites",), "fo/limites/",
           "CSV y Markdown", "tfg/lod1_front_office/limites.py", "riesgo y cortacircuitos: cada noche",
           SOMBRA),
    Salida("modelos_referencia", ("modelos",), "fo/modelos_referencia/",
           "CSV y JSON (congelado/ y vivo/<instante>/)", "tfg/lod1_front_office/modelos_referencia.py",
           "cada noche laborable de enero", SOMBRA),
    # ── Back Office (mañana) ────────────────────────────────────────────────────────────────────────────────────
    Salida("tr_sesion", ("inicio", "operacion"), "intercambio/estado/bo/tr_sesion.json",
           "JSON", "trade_republic/tr_lectura.py estado", "al empezar cada ventana (22:33, otra vez a las 23:00 si hace falta, y 07:47)", SIEMPRE),
    Salida("cartera_real", ("cartera-real",), "bo/tr_lectura/<instante>/cartera_real.csv",
           "CSV (y movimientos.csv, ordenes_abiertas.csv)", "trade_republic/tr_lectura.py instantanea",
           "cada noche laborable, en el cierre del día", SIEMPRE),
    Salida("conciliacion", ("cartera-real",), "bo/conciliacion/",
           "informe de excepciones C0–C6, sin rentabilidades", "tfg/lod1_back_office/conciliacion_back_office.py",
           "cada noche laborable, en el cierre del día", SIEMPRE),
    Salida("registro_tesis", ("recomendaciones",), "bo/registro_tesis/",
           "CSV y JSONL (fichas, ledger y auditoría)", "tfg/lod1_back_office/registro_tesis.py",
           "cada noche laborable, en el cierre del día", SOMBRA),
    Salida("libro_carteras", ("rendimiento", "riesgo"), "bo/libro_carteras/resultados/",
           "CSV (catalogo.csv, diario_*.csv)", "tfg/lod1_back_office/libro_carteras.py",
           "cada noche laborable, en el cierre del día", SOMBRA),
    # Copia de los cierres de Yahoo que baja el libro cada mañana (tfg.comun.precios: Date, Close; divisas EUR…=X).
    # Visible siempre (decisión de Javier del 29/12/2026): solo da el último cierre de lo que ya tiene en Trade
    # Republic, para su valor de mercado; la aplicación no dibuja precios ni los cruza con ratings en enero.
    Salida("precios", ("cartera-real",), "bo/libro_carteras/precios/<fecha>/<ticker>.csv",
           "CSV (Date, Close)", "tfg/lod1_back_office/libro_carteras.py (tfg.comun.precios)",
           "cada noche laborable, en el cierre del día", SIEMPRE),
    Salida("consenso_yahoo", ("fuentes",), "bo/consenso_yahoo/",
           "CSV", "tfg/lod1_back_office/consenso_yahoo.py", "cada noche de enero, en el cierre del día; evaluación en febrero", SOMBRA),
    Salida("estr", ("rendimiento",), "bo/estr/estr.csv",
           "CSV (fecha, tipo en %)", "tfg/lod1_back_office/estr_bce.py", "cada noche laborable, en el cierre del día", SOMBRA),
    # ── Middle Office (mañana, todo en sombra) ──────────────────────────────────────────────────────────────────
    Salida("riesgo_cartera_real", ("cartera-real", "limites"), "mo/alerta_cartera_real/",
           "JSON y CSV (registro.csv)", "tfg/lod2_middle_office/alerta_cartera_real.py",
           "cada noche laborable, en el cierre del día", SOMBRA),
    Salida("motor_riesgo", ("riesgo",), "mo/motor_riesgo/",
           "JSON y Markdown (sombra/<fecha>.json)", "tfg/lod2_middle_office/motor_riesgo.py",
           "cada noche laborable, en el cierre del día", SOMBRA),
    Salida("backtesting_var", ("riesgo",), "mo/backtesting_var/resultados/",
           "CSV y Markdown", "tfg/lod2_middle_office/backtesting_var.py", "el día 1 de cada mes", SOMBRA),
    Salida("costes_liquidez", ("rendimiento",), "mo/costes_liquidez/",
           "CSV", "tfg/lod2_middle_office/costes_liquidez.py", "congelado el 31/12/2026; sensibilidad en febrero",
           SOMBRA),
    # ── Validación (LoD2) ───────────────────────────────────────────────────────────────────────────────────────
    Salida("parada_lod2", ("inicio", "validacion"), "intercambio/parada/lod2/estado.json",
           "JSON", "tfg/lod2_validacion/gobierno/parada.py", "cada noche laborable, en el cierre del día", SIEMPRE),
    Salida("historial_paradas", ("validacion",), "lod2/gobierno/parada/historial.csv",
           "CSV", "tfg/lod2_validacion/gobierno/parada.py", "cada noche laborable, en el cierre del día", SIEMPRE),
    Salida("inventario", ("validacion",), "lod2/gobierno/inventario/inventario.json",
           "JSON (y inventario.csv)", "tfg/lod2_validacion/gobierno/inventario_modelos.py",
           "al sellar y el 24/02/2027", SIEMPRE),
    Salida("comprobaciones", ("validacion",), "lod2/gobierno/inventario/comprobaciones/",
           "JSON", "tfg/lod2_validacion/gobierno/inventario_modelos.py comprobar", "cada noche laborable, en el cierre del día",
           SIEMPRE),
    Salida("seguimiento_visible", ("validacion",), "lod2/gobierno/seguimiento/visible/<fecha>.json",
           "JSON (y historial.csv)", "tfg/lod2_validacion/gobierno/seguimiento_modelos.py",
           "cada noche laborable, en el cierre del día", SIEMPRE),
    Salida("seguimiento_sombra", ("validacion",), "lod2/gobierno/seguimiento/sombra/",
           "JSON", "tfg/lod2_validacion/gobierno/seguimiento_modelos.py", "cada noche laborable, en el cierre del día", SOMBRA),
    Salida("fichas_modelos", ("validacion",), "lod2/gobierno/inventario/fichas/",
           "Markdown", "tfg/lod2_validacion/gobierno/inventario_modelos.py fichas", "al sellar y el 24/02/2027",
           SOMBRA),
    Salida("adecuacion", ("validacion",), "lod2/gobierno/adecuacion/",
           "JSON y CSV (dictamen)", "tfg/lod2_validacion/gobierno/adecuacion_modelos.py",
           "inicial el 31/12/2026; final el 24/02/2027", SOMBRA),
    Salida("sello_lod2", ("validacion",), "lod2/validacion_lod2/",
           "JSON y Markdown (sello.json lleva el dictamen)", "tfg/lod2_validacion/riesgo_y_modelos/validacion_lod2.py",
           "al sellar; --comprobar cada noche, en el cierre del día", SOMBRA),
    Salida("robustez", ("validacion",), "lod2/robustez/",
           "CSV y Markdown", "tfg/lod2_validacion/hipotesis/robustez.py", "febrero de 2027", SOMBRA),
    Salida("sensibilidad", ("validacion",), "lod2/gobierno/sensibilidad/",
           "CSV y JSON", "tfg/lod2_validacion/gobierno/sensibilidad_agentes.py", "febrero de 2027", SOMBRA),
    Salida("auditoria_cifras", ("validacion",), "lod2/auditoria_cifras/",
           "CSV y JSON", "tfg/lod2_validacion/agentes/auditoria_cifras.py", "febrero de 2027", SOMBRA),
    Salida("control_anticipacion", ("validacion",), "lod2/control_anticipacion/",
           "CSV y JSON", "tfg/lod2_validacion/agentes/control_anticipacion.py", "febrero de 2027", SOMBRA),
    Salida("senales_puntuadas", ("aciertos", "fuentes"), "lod2/referencias_finsaber/",
           "CSV (vivo/senales_puntuadas.csv)", "tfg/lod2_validacion/hipotesis/referencias_finsaber.py",
           "24/02/2027", SOMBRA),
    Salida("rendimiento_fuentes", ("rendimiento", "aciertos"), "lod2/rendimiento_fuentes/",
           "CSV", "tfg/lod2_validacion/hipotesis/rendimiento_fuentes.py", "24/02/2027 (y 3/03/2027)", SOMBRA),
    Salida("contrastes", ("hipotesis",), "lod2/contrastes_principales/",
           "CSV y JSON", "tfg/lod2_validacion/hipotesis/contrastes_principales.py", "24/02/2027", SOMBRA),
    Salida("potencia", ("hipotesis",), "lod2/potencia/",
           "CSV (efecto mínimo detectable del §6)", "tfg/lod2_validacion/hipotesis/potencia.py",
           "calibrado antes del 27/12/2026", SOMBRA),
    Salida("humano_en_el_bucle", ("fuentes",), "lod2/humano_en_el_bucle/",
           "CSV", "tfg/lod2_validacion/agentes/humano_en_el_bucle.py", "24/02/2027", SOMBRA),
    Salida("concurso_fuentes", ("fuentes",), "lod2/concurso_fuentes/",
           "CSV", "tfg/lod2_validacion/agentes/concurso_fuentes.py", "febrero de 2027", SOMBRA),
    Salida("replica_investing", ("fuentes",), "lod2/replica_investing/",
           "CSV", "tfg/lod2_validacion/hipotesis/replica_investing.py", "febrero de 2027", SOMBRA),
    # ── Auditoría (LoD3) ────────────────────────────────────────────────────────────────────────────────────────
    Salida("cadena", ("inicio", "auditoria"), "lod3/auditoria_lod3/cadena.csv",
           "CSV", "tfg/lod3_auditoria/auditoria_lod3.py cadena", "cada noche laborable, en el cierre del día", SIEMPRE),
    Salida("cabeza", ("inicio", "auditoria"), "lod3/publico/cabeza.txt",
           "texto", "tfg/lod3_auditoria/auditoria_lod3.py cadena", "cada noche laborable, en el cierre del día", SIEMPRE),
    Salida("informe_lod3", ("auditoria",), "lod3/auditoria_lod3/informe_lod3.md",
           "Markdown", "tfg/lod3_auditoria/auditoria_lod3.py informe", "01/02/2027 y 24/02/2027", SOMBRA),
    # ── Máquina virtual y Telegram ──────────────────────────────────────────────────────────────────────────────
    Salida("rutina", ("inicio", "operacion"), "intercambio/estado/vm/rutina_<ventana>_<fecha>.json",
           "JSON", "maquina_virtual/bin/rutina.sh", "en cada ventana", SIEMPRE),
    Salida("diario_estado", ("diario",), "intercambio/estado/vm/diario.json",
           "JSON", "maquina_virtual/diario_desde_blob.py", "al empezar la ventana de la noche (22:31)", SIEMPRE),
    Salida("diario", ("diario",), "intercambio/diario/",
           "CSV (diario_decisiones.csv, investing.csv y rechazados/)", "maquina_virtual/diario_desde_blob.py",
           "al empezar cada ventana", SIEMPRE),
    Salida("gasto_azure", ("inicio", "operacion"), "intercambio/estado/vm/gasto_azure.json",
           "JSON", "maquina_virtual/gasto_azure.py", "cada noche, al final de la rutina", SIEMPRE),
    Salida("respaldo_estado", ("operacion",), "intercambio/estado/vm/respaldo.json",
           "JSON", "maquina_virtual/respaldo.py", "al final de la ventana de la noche (23:15)", SIEMPRE),
    # La carpeta, con la noche en que se decidieron; el nombre, con el día para el que valen (desde el 31/12/2026; los
    # PDF de antes llevan la noche en los dos sitios)
    Salida("pdf_diario", ("recomendaciones",), "intercambio/telegram/<fecha>/recomendaciones_<sesion>.pdf",
           "PDF", "n8n_telegram/pdf_diario.py", "cada mañana laborable, a las 08:00", SIEMPRE),
    Salida("avisos", ("operacion",), "intercambio/telegram/avisos_enviados.json",
           "JSON", "n8n_telegram/avisos.py", "en cada ventana", SIEMPRE),
    Salida("obsidian", ("recomendaciones",), "intercambio/obsidian/",
           "Markdown (notas de tesis y de memoria)", "registro_tesis.py y memoria_a_obsidian.py",
           "cada noche", SIEMPRE, contenedor="obsidian"),
)

POR_CLAVE = {s.clave: s for s in SALIDAS}
PESTANAS_CON_DATOS = sorted({p for s in SALIDAS for p in s.pestanas})


def raiz(modo: str) -> Path:
    """La carpeta de la que leen todos los lectores en ese modo. El de prueba nunca recibe la copia real."""
    validar(modo)
    return DATOS_DEMO if modo == PRUEBA else RESPALDO_LOCAL


def de_pestana(pestana: str) -> list[Salida]:
    return [s for s in SALIDAS if pestana in s.pestanas]


def prefijos(visible: str) -> list[str]:
    """Prefijos del contenedor «respaldo» con esa visibilidad, sin repetir y del más corto al más largo."""
    return sorted({s.prefijo for s in SALIDAS if s.visible == visible and s.contenedor == "respaldo"}, key=len)
