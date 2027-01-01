"""
Navegación y componentes de la interfaz (sección 7 de docs/PROMPT_DJANGO_APP.md): la lista de pestañas con su grupo,
icono, orden y sombra; el decorador que bloquea las vistas en sombra; el contexto común de todas las páginas (modo,
pestañas, cinta, frescura y sesión de Trade Republic); los iconos de línea fina y el formato español de los números.
"""

from __future__ import annotations

import functools
import importlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.shortcuts import render
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from tfg.comun.universo import NOMBRES, VALORES
from tfg_engine.datos import lector, rutas, sombra
from tfg_engine.datos.modo import MARCA_PRUEBA, NOMBRE, PRUEBA, REAL
from tfg_engine.idioma import CLASE_CORTA_ES

DIA_A_DIA, RESULTADOS, GOBIERNO = "Día a día", "Resultados del estudio", "Gobierno"
GRUPOS = (DIA_A_DIA, RESULTADOS, GOBIERNO)

# Sombra de cada pestaña con los datos reales: None (siempre), «parcial» (una parte desde el 01/02) o «total»
PARCIAL, TOTAL = "parcial", "total"


@dataclass(frozen=True)
class Pestana:
    slug: str
    titulo: str
    grupo: str
    icono: str
    pregunta: str
    sombra: str | None
    en_enero: str              # qué se ve con los datos reales antes del 01/02 (texto del panel)
    fase: int                  # fase del plan en la que se construye su contenido

    CORTOS = {"rendimiento": "Rendimiento", "aciertos": "Aciertos y matrices", "fuentes": "Contraste de fuentes"}

    @property
    def corto(self) -> str:
        """El nombre en el panel lateral (el título entero va en la barra superior)."""
        return self.CORTOS.get(self.slug, self.titulo)

    @property
    def url(self) -> str:
        return "/" if self.slug == "inicio" else f"/pestana/{self.slug}/"


PESTANAS: tuple[Pestana, ...] = (
    Pestana("inicio", "Inicio", DIA_A_DIA, "inicio", "¿Está todo bien hoy y qué recomiendan?", None, "Todo", 5),
    Pestana("recomendaciones", "Recomendaciones", DIA_A_DIA, "lista", "¿Qué dijo el PM de cada valor y por qué?",
            PARCIAL, "Lo mismo que el PDF y Obsidian", 5),
    Pestana("diario", "Mi diario", DIA_A_DIA, "diario", "¿Qué he decidido yo?", None, "Todo (y se escribe aquí)", 5),
    Pestana("cartera-real", "Cartera real", DIA_A_DIA, "cartera", "¿Qué tengo en Trade Republic?", PARCIAL,
            "Posiciones y excepciones de la conciliación", 5),
    Pestana("operacion", "Operación y costes", DIA_A_DIA, "operacion", "¿Corre la rutina y cuánto gasto?", None,
            "Todo", 5),
    Pestana("rendimiento", "Rendimiento de las carteras", RESULTADOS, "curva",
            "¿Qué cartera gana, ajustada por riesgo y neta de costes?", TOTAL, "", 6),
    Pestana("aciertos", "Aciertos y matrices de confusión", RESULTADOS, "matriz",
            "¿Acierta cada fuente la clase de cada día?", TOTAL, "", 6),
    Pestana("hipotesis", "Hipótesis", RESULTADOS, "hipotesis", "¿Qué dice cada contraste del plan?", TOTAL, "", 6),
    Pestana("fuentes", "Contraste de fuentes", RESULTADOS, "fuentes",
            "¿Agentes, humano, Investing, consenso o modelos?", TOTAL, "", 6),
    Pestana("riesgo", "Riesgo de mercado", RESULTADOS, "riesgo",
            "¿Cuánto se puede perder y aguanta el modelo de riesgo?", TOTAL, "", 6),
    Pestana("limites", "Límites y alertas", RESULTADOS, "alerta", "¿Qué habrían cortado los límites?", TOTAL, "", 6),
    Pestana("modelos", "Modelos de referencia", RESULTADOS, "modelos", "¿Qué dicen los modelos matemáticos?", TOTAL,
            "", 6),
    Pestana("validacion", "Validación (LoD2)", GOBIERNO, "escudo", "¿Es el modelo adecuado para su uso?", PARCIAL,
            "Sello, parada e inventario", 5),
    Pestana("auditoria", "Auditoría (LoD3)", GOBIERNO, "cadena", "¿Se ha hecho todo como se dijo?", PARCIAL,
            "La cadena de huellas", 5),
)
POR_SLUG = {p.slug: p for p in PESTANAS}

POR_QUE_SOMBRA = "Mientras dura el estudio, ver resultados cambiaría tus decisiones (H4)."


# ── reloj, modo y sombra ────────────────────────────────────────────────────────────────────────────────────────
def ahora() -> datetime:
    """El reloj de la aplicación (las pruebas lo fijan con unittest.mock)."""
    return timezone.now()


def modo_de(request) -> str | None:
    return request.session.get("modo")


def raiz(request) -> Path:
    """La carpeta de la que leen los lectores para esta petición: la del modo (rutas.raiz) o, con los datos reales y
    una sincronización anterior elegida en el Historial, la copia rehecha de esa sincronización."""
    modo = modo_de(request)
    historico = request.session.get("historico")
    if modo == REAL and historico:
        carpeta = rutas.DATOS_LOCALES / "historial" / f"{int(historico):05d}" / "respaldo"
        if carpeta.is_dir():
            return carpeta
    return rutas.raiz(modo)


def en_sombra(request) -> bool:
    """¿Se aplica la sombra a esta petición? Solo con los datos reales y antes del fin de la sombra."""
    return modo_de(request) == REAL and sombra.en_sombra(ahora(), settings.FIN_SOMBRA)


def bloqueada(pestana: Pestana, request) -> bool:
    return pestana.sombra == TOTAL and en_sombra(request)


def visible_desde(slug: str):
    """Decorador de las vistas en sombra (@visible_desde("rendimiento")): con los datos reales y antes de
    settings.FIN_SOMBRA devuelve el panel bloqueado en lugar de la vista, que ni se ejecuta ni lee nada. Con los
    datos de prueba no hay sombra (son sintéticos)."""
    pestana = POR_SLUG[slug]

    def decorador(vista):
        @functools.wraps(vista)
        def envoltura(request, *args, **kwargs):
            if en_sombra(request):
                return render(request, "myapp/pestanas/bloqueada.html", {"pestana": pestana}, status=200)
            return vista(request, *args, **kwargs)

        return envoltura

    return decorador


# ── contexto común ──────────────────────────────────────────────────────────────────────────────────────────────
def _pastilla_tr(request) -> dict | None:
    """Pastilla de la sesión de Trade Republic: verde con la hora, ámbar si caduca hoy antes de la ventana de la
    mañana, roja si ha caducado."""
    hasta_iso = request.session.get("tr_hasta")
    if not hasta_iso:
        return None
    hasta = datetime.fromisoformat(hasta_iso).astimezone(sombra.ZONA)
    momento = ahora().astimezone(sombra.ZONA)
    manana = (momento + timedelta(days=1)).replace(hour=7, minute=30, second=0, microsecond=0)
    if hasta <= momento:
        tono, texto = "critico", "Trade Republic caducada"
    elif hasta < manana:
        tono, texto = "aviso", f"Trade Republic hasta {hasta:%H:%M}"
    else:
        tono, texto = "bien", f"Trade Republic hasta {hasta:%d/%m %H:%M}"
    return {"tono": tono, "texto": texto, "simulado": request.session.get("tr_simulado", False)}


def _hora(dt: datetime) -> str:
    """«a las 09:14» si es de hoy y «el 26/01 a las 09:14» si no (hora de Madrid)."""
    local, hoy = dt.astimezone(sombra.ZONA), ahora().astimezone(sombra.ZONA).date()
    return f"a las {local:%H:%M}" if local.date() == hoy else f"el {local:%d/%m} a las {local:%H:%M}"


def _info_demo() -> dict | None:
    try:
        return json.loads((rutas.DATOS_DEMO / "_demo" / "demo.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _ventana(raiz_real: Path) -> str:
    """«Ventana de la mañana del 26/01» con la última rutina de la copia real."""
    from tfg_engine.operacion import estado

    try:
        r = estado.ultima_rutina(raiz_real)
    except lector.ErrorSombra:
        return ""
    if not r or not r.get("fecha"):
        return ""
    dia = datetime.fromisoformat(estado.dia_de_la_ventana(r))          # el día en que corrió, no el de los agentes
    return f"Ventana de la {estado.NOMBRE_VENTANA.get(r.get('ventana'), r.get('ventana'))} del {dia:%d/%m}"


def frescura(request) -> str:
    """De cuándo son los datos que se ven (sección 3: «Ventana de la mañana del 26/01, sincronizado a las 09:14»)."""
    modo = modo_de(request)
    if modo == PRUEBA:
        info = _info_demo()
        if info is None:
            if (rutas.DATOS_DEMO / "_demo" / "generando").is_file():        # demo.generandose(), sin cargar el generador
                return "Datos de prueba · generándose (unos 25 minutos)"
            return "Datos de prueba · aún no generados (run_django_app.py --generar-demo)"
        generado = datetime.fromisoformat(info["generado_utc"]).astimezone(sombra.ZONA)
        return f"Datos de prueba · generados el {generado:%d/%m/%Y a las %H:%M}"
    if modo != REAL:
        return ""
    from .models import Sincronizacion

    historico = request.session.get("historico")
    if historico:
        fila = Sincronizacion.objects.filter(pk=historico).first()
        return f"Viendo la sincronización del {fila.inicio.astimezone(sombra.ZONA):%d/%m a las %H:%M}" if fila else ""
    if importlib.import_module("myapp.global").sincronizando():
        return "Sincronizando con Azure…"
    fila = Sincronizacion.objects.exclude(resultado="en_marcha").first()
    if fila is None:
        return "Sin sincronizar todavía · pulsa «Actualizar datos»"
    if fila.resultado == "error":
        try:
            motivo = json.loads(fila.detalle or "{}").get("mensaje", "")
        except ValueError:
            motivo = ""
        return f"La última sincronización ({_hora(fila.inicio)}) ha fallado: {motivo}".strip()
    partes = [x for x in (_ventana(rutas.RESPALDO_LOCAL), f"sincronizado {_hora(fila.fin or fila.inicio)}") if x]
    texto = ", ".join(partes)
    return texto[0].upper() + texto[1:] + (" · con fallos" if fila.resultado == "con_fallos" else "")


def _cinta(request) -> list[dict]:
    """El rating de la última noche de cada valor (visible siempre: es lo que trae el PDF)."""
    from tfg_engine.front_office import recomendaciones

    ratings = {}
    modo = modo_de(request)
    if modo in (PRUEBA, REAL):
        try:
            ratings = {r.get("valor"): r.get("rating") for r in recomendaciones.recomendaciones(raiz(request))}
        except (lector.ErrorSombra, OSError):
            ratings = {}
    return [{"valor": v, "nombre": NOMBRES[v], "rating": ratings.get(v)} for v in VALORES]


def contexto(request) -> dict:
    """Variables de todas las plantillas."""
    modo = modo_de(request)
    pestanas = [{"p": p, "bloqueada": bloqueada(p, request)} for p in PESTANAS]
    return {
        "app_nombre": "Sistema multiagente en apoyo a la inversión bursátil",
        "modo": modo,
        "modo_nombre": NOMBRE.get(modo, ""),
        "es_prueba": modo == PRUEBA,
        "marca_prueba": MARCA_PRUEBA,
        "arranque_demo": settings.DEMO,
        "arranque_dev": settings.DEV,
        "grupos": [(g, [x for x in pestanas if x["p"].grupo == g]) for g in GRUPOS],
        "cinta": _cinta(request),
        "frescura": frescura(request),
        "sincronizando": modo == REAL and importlib.import_module("myapp.global").sincronizando(),
        "historico": modo == REAL and bool(request.session.get("historico")),
        "pastilla_tr": _pastilla_tr(request),
        "fin_sombra": settings.FIN_SOMBRA.astimezone(sombra.ZONA),
    }


# ── iconos de línea fina (dibujos propios, 24 × 24, trazo de 1,5) ───────────────────────────────────────────────
ICONOS = {
    "inicio": '<path d="M4 10.5 12 4l8 6.5V20H4z"/><path d="M10 20v-5h4v5"/>',
    "lista": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="5" cy="6" r="1"/><circle cx="5" cy="12" r="1"/>'
             '<circle cx="5" cy="18" r="1"/>',
    "diario": '<path d="M6 3h11a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H6z"/><path d="M6 3v18M10 8h5M10 12h5"/>',
    "cartera": '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2"/>'
               '<path d="M3 13h18"/>',
    "operacion": '<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/>',
    "curva": '<path d="M4 19h16"/><path d="m4 15 4-4 3 3 6-7 3 3"/>',
    "matriz": '<rect x="4" y="4" width="16" height="16" rx="1"/><path d="M4 9.3h16M4 14.6h16M9.3 4v16M14.6 4v16"/>',
    "hipotesis": '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V3"/><path d="M7.5 15h9"/>',
    "fuentes": '<path d="M12 4v16M5 8l7-4 7 4M5 8l-2 6a3 3 0 0 0 4 0zM19 8l-2 6a3 3 0 0 0 4 0z"/>',
    "riesgo": '<path d="M4 18a8 8 0 0 1 16 0"/><path d="m12 18 4-6"/><circle cx="12" cy="18" r="1"/>',
    "alerta": '<path d="M12 4 3 20h18z"/><path d="M12 10v4M12 17v.5"/>',
    "modelos": '<rect x="7" y="7" width="10" height="10" rx="1"/><path d="M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4'
               'M17 10h4M17 14h4"/>',
    "escudo": '<path d="M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6z"/><path d="m9 12 2 2 4-4"/>',
    "cadena": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
              '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "candado": '<rect x="5" y="11" width="14" height="9" rx="1.5"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "usuario": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "salir": '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>',
    "actualizar": '<path d="M20 11a8 8 0 0 0-14.8-3.5M4 4v4h4M4 13a8 8 0 0 0 14.8 3.5M20 20v-4h-4"/>',
    "prueba": '<path d="M9 3h6M10 3v5L5 18a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-10V3"/>',
    "real": '<path d="M4 19h16"/><path d="M6 16v-5M10 16V8M14 16v-3M18 16V6"/>',
    "plegar": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "ojo": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "vacio": '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 9h16M9 13h6"/>',
    "descargar": '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    "tabla": '<rect x="4" y="5" width="16" height="14" rx="1"/><path d="M4 10h16M4 14.5h16M10 10v9"/>',
}


def icono(nombre: str, tam: int = 18, clase: str = "") -> str:
    trazos = ICONOS.get(nombre, ICONOS["vacio"])
    return format_html('<svg class="icono {}" width="{}" height="{}" viewBox="0 0 24 24" fill="none" '
                       'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" '
                       'aria-hidden="true">{}</svg>', clase, tam, tam, mark_safe(trazos))


# ── formato español ─────────────────────────────────────────────────────────────────────────────────────────────
def num_es(valor, decimales: int = 2) -> str:
    """1234567.891 → «1.234.567,89». Sin valor, «—»."""
    if valor is None or valor == "":
        return "—"
    try:
        x = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    texto = f"{x:,.{decimales}f}"
    return texto.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def moneda(valor, simbolo: str = "€", decimales: int = 2) -> str:
    """El símbolo detrás del número, con espacio fino: «1.234,50 €», «0,08 $»."""
    texto = num_es(valor, decimales)
    return texto if texto == "—" else f"{texto}\u202f{simbolo}"


def porcentaje(valor, decimales: int = 1) -> str:
    texto = num_es(None if valor is None else float(valor) * 100, decimales)
    return texto if texto == "—" else f"{texto}\u202f%"


# ── texto de Obsidian y de los informes, sin HTML ajeno ─────────────────────────────────────────────────────────
def markdown_seguro(texto: str | None, coma_decimal: bool = False) -> str:
    """Un markdown mínimo y seguro para las notas de Obsidian y los informes de los agentes: todo el texto se escapa
    (nunca se interpreta HTML que venga en los archivos) y solo se reconocen títulos (#), listas (- o *), negritas
    (**…**), citas (>), tablas de markdown (como tabla HTML; si no cuadran, como texto monoespaciado) y párrafos. Los
    enlaces de Obsidian [[…]] quedan como texto y las líneas con solo una imagen (![…](…)) se omiten. Con
    `coma_decimal`, los números con punto decimal se escriben con coma (para los informes en español de la VM)."""
    import html
    import re

    if not texto:
        return ""
    def linea(s: str) -> str:
        if coma_decimal:            # los informes de la LoD2, la LoD3 y el Middle Office: «36.2%» → «36,2 %»
            s = re.sub(r"(?<![\d.])(\d+)\.(\d+)(?![\d.])", r"\1,\2", s)
            s = re.sub(r"(\d)%", "\\1\u202f%", s)
        s = html.escape(s)
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    out, lista, tabla = [], False, []

    def cerrar():
        nonlocal lista, tabla
        if lista:
            out.append("</ul>")
            lista = False
        if tabla:
            out.append(tabla_html(tabla))
            tabla = []

    def celdas(fila: str) -> list[str]:
        partes = fila.strip().split("|")
        return [c.strip() for c in partes[1:-1 if fila.strip().endswith("|") else None]]

    def tabla_html(filas: list[str]) -> str:
        filas_c = [celdas(f) for f in filas]
        ancho = len(filas_c[0])
        separador = len(filas_c) > 1 and all(re.fullmatch(r":?-{3,}:?", c) for c in filas_c[1] if c)
        if not separador or ancho == 0 or any(len(f) != ancho for f in filas_c):
            return '<pre class="md__tabla">' + html.escape("\n".join(filas)) + "</pre>"

        # Tablas con las cinco clases (SS … SB, o pred_SS … en las matrices): sus abreviaturas, en español
        de_clases = {"SS", "SB"} <= {re.sub(r"^(pred|real)_", "", c) for f in filas_c for c in f}

        def td(c: str, etiqueta: str) -> str:
            m = re.fullmatch(r"(pred_|real_)?(SS|S|H|N|B|SB)", c) if de_clases else None
            if m:
                c = {"pred_": "Pred. ", "real_": "Real "}.get(m.group(1) or "", "") + CLASE_CORTA_ES[m.group(2)]
            num = ' class="num"' if re.fullmatch(r"[-+−]?[\d.,]+\s*[%$€]?", c) else ""
            return f"<{etiqueta}{num}>{linea(c)}</{etiqueta}>"
        cabecera = "".join(td(c, "th") for c in filas_c[0])
        cuerpo = "".join("<tr>" + "".join(td(c, "td") for c in f) + "</tr>" for f in filas_c[2:])
        return (f'<div class="md__caja"><table class="md__tabla-html"><thead><tr>{cabecera}</tr></thead>'
                f"<tbody>{cuerpo}</tbody></table></div>")
    for bruta in str(texto).replace("\r\n", "\n").split("\n"):
        s = bruta.rstrip()
        if re.fullmatch(r"\s*!\[[^\]]*\]\([^)]*\)\s*", s):
            continue                    # las imágenes PNG de los informes no se enseñan: la pestaña dibuja las suyas
        if s.lstrip().startswith("|"):
            if lista:
                out.append("</ul>")
                lista = False
            tabla.append(s)
            continue
        if tabla:
            cerrar()
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            cerrar()
            nivel = min(len(m.group(1)) + 2, 6)
            out.append(f'<h{nivel} class="md__titulo">{linea(m.group(2))}</h{nivel}>')
        elif re.match(r"^\s*[-*]\s+", s):
            if not lista:
                out.append('<ul class="md__lista">')
                lista = True
            out.append(f"<li>{linea(re.sub(r'^\s*[-*]\s+', '', s))}</li>")
        elif not s.strip():
            cerrar()
        elif s.lstrip().startswith(">"):
            cerrar()
            out.append(f'<blockquote class="md__cita">{linea(s.lstrip()[1:].strip())}</blockquote>')
        else:
            if lista:
                out.append("</ul>")
                lista = False
            out.append(f"<p>{linea(s)}</p>")
    cerrar()
    return mark_safe("\n".join(out))
