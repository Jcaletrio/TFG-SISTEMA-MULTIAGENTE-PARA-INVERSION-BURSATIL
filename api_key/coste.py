"""
Coste de la API de Claude: precio de cada llamada, gasto por día y por mes, y topes duros del lanzador.

Oficina: Front Office (consume la API) · Línea: primera línea (LoD1); la LoD2 lo usa en el seguimiento
Propietario: Front Office (tfg-fo); los precios y los topes están en api_key/configuracion_agentes.env (sellado)
Cuándo corre: lo importa el lanzador de los agentes antes de cada valor; «resumen» y «plan-pruebas» a mano
Lee: los registros de llamadas de TradingAgents (<raíz>/<AAAA-MM-DD>/*.jsonl) y la configuración fijada
Escribe: con «resumen --salida», un JSON sin secretos con el gasto del día y del mes (para los avisos de Telegram)

Solo usa la librería estándar: lo importa el lanzador, que corre en el entorno de TradingAgents (venv-ta), y la LoD2,
que corre en el común. Una sola forma de calcular el coste para todo el sistema.

Topes: la rutina tiene su tope diario (TFG_TOPE_DIARIO_USD) y las pruebas de la LoD2 el suyo
(TFG_TOPE_DIARIO_PRUEBAS_USD; son pruebas los registros dentro de TFG_RAIZ_PRUEBAS); el mensual es común, y una prueba
nunca empieza si dejaría sin dinero a la rutina que queda del mes.

Precio de una llamada = tokens de entrada × precio de entrada + tokens de salida × precio de salida, por millón, con
el precio del modelo que devolvió la API. Los tokens de salida incluyen el razonamiento (la API lo factura como
salida). Haiku 5.5 tiene un precio mayor para la petición entera si su entrada pasa de 100.000 tokens. Un modelo sin
precio en la tabla se cobra al más caro de la tabla, nunca a cero, para no subestimar el gasto.

Subcomandos
  resumen        gasto del día y del mes, coste medio por ejecución y proyección del mes.
  plan-pruebas   con el coste medio medido, qué pruebas caben sin pasar de los topes del día y del mes (regla del
                 plan, §7): K repeticiones, perturbaciones y días de prueba. --mes usa los días fijados en el plan.

Ejemplos
  python -m api_key.coste resumen --config api_key/configuracion_agentes.env --fecha 2027-01-12
  python -m api_key.coste plan-pruebas --mes diciembre          (el 28/12 por la mañana, con el coste del 27/12)
  python -m api_key.coste plan-pruebas --mes enero              (el 31/12, con el coste medido del 27 al 31/12)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "configuracion_agentes.env"
MILLON = 1_000_000
FACTOR_RESERVA = 1.25          # margen sobre la media de las últimas ejecuciones
ULTIMAS = 20                   # ejecuciones con las que se estima el coste de la siguiente


@dataclass(frozen=True)
class Precio:
    entrada: float
    salida: float
    entrada_larga: float | None = None
    salida_larga: float | None = None
    umbral: int | None = None          # tokens de entrada a partir de los que se cobra el precio largo

    def coste(self, n_in: int, n_out: int) -> float:
        largo = self.umbral is not None and n_in > self.umbral and self.entrada_larga is not None
        pe = self.entrada_larga if largo else self.entrada
        ps = (self.salida_larga or self.salida) if largo else self.salida
        return (n_in * pe + n_out * ps) / MILLON


def leer_config(ruta: str | Path = CONFIG) -> dict[str, str]:
    """KEY=valor por línea (la misma lectura que tfg.comun.gobierno.leer_configuracion, sin pandas)."""
    out = {}
    for linea in Path(ruta).read_text(encoding="utf-8").splitlines():
        if linea.strip().startswith("#"):
            continue
        linea = linea.split(" #")[0].strip()
        if "=" not in linea:
            continue
        k, v = linea.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def leer_precios(texto: str) -> dict[str, Precio]:
    """«modelo=e/s[/e_larga/s_larga@umbral];…» → {modelo: Precio}. Lanza ValueError si el formato no es válido."""
    precios = {}
    for parte in filter(None, (p.strip() for p in (texto or "").split(";"))):
        modelo, valor = parte.split("=", 1)
        umbral = None
        if "@" in valor:
            valor, u = valor.split("@", 1)
            umbral = int(u)
        nums = [float(x) for x in valor.split("/")]
        if len(nums) == 2:
            precios[modelo.strip()] = Precio(nums[0], nums[1])
        elif len(nums) == 4 and umbral:
            precios[modelo.strip()] = Precio(nums[0], nums[1], nums[2], nums[3], umbral)
        else:
            raise ValueError(f"precio mal escrito: {parte!r}")
    if not precios:
        raise ValueError("no hay precios (TFG_PRECIOS_USD_MTOK)")
    return precios


def precio_de(modelo: str | None, precios: dict[str, Precio]) -> Precio:
    """El precio del modelo; un identificador con fecha (claude-haiku-5-5-20261007) usa el de su alias. Sin precio:
    el más caro de la tabla."""
    m = str(modelo or "")
    if m in precios:
        return precios[m]
    for k in sorted(precios, key=len, reverse=True):
        if m.startswith(k):
            return precios[k]
    return max(precios.values(), key=lambda p: (p.salida, p.entrada))


def _usage(ev: dict) -> tuple[int, int]:
    u = ev.get("usage") or {}
    return int(u.get("input_tokens", 0) or 0), int(u.get("output_tokens", 0) or 0)


def coste_archivo(ruta: Path, precios: dict[str, Precio]) -> dict:
    """Coste y tokens de un registro de llamadas (una ejecución de un valor, o outside_runs.jsonl)."""
    total, n_in, n_out, llamadas, errores, tipos = 0.0, 0, 0, 0, 0, set()
    ticker, completa = None, False
    for linea in ruta.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(linea)
        except json.JSONDecodeError:
            continue
        tipo = ev.get("event")
        if tipo == "run":
            ticker = ev.get("ticker")
        elif tipo == "end":
            i, o = _usage(ev)
            total += precio_de(ev.get("model"), precios).coste(i, o)
            n_in, n_out, llamadas = n_in + i, n_out + o, llamadas + 1
        elif tipo == "error":
            errores += 1
            tipos.add(str(ev.get("error")))
            if "credit balance is too low" in str(ev.get("detail", "")):
                tipos.add("sin_saldo")
        elif tipo == "summary":
            completa = True
    return {"archivo": str(ruta), "ticker": ticker, "coste_usd": total, "tokens_entrada": n_in,
            "tokens_salida": n_out, "llamadas": llamadas, "errores": errores, "tipos_error": sorted(tipos),
            "completa": completa}


def _dias(raices: list[Path], desde: date, hasta: date):
    for raiz in raices:
        if not raiz.exists():
            continue
        for carpeta in raiz.rglob("*"):
            if not carpeta.is_dir():
                continue
            try:
                d = date.fromisoformat(carpeta.name)
            except ValueError:
                continue
            if desde <= d <= hasta:
                yield d, carpeta


def ejecuciones(raices: list[Path], desde: date, hasta: date, precios: dict[str, Precio],
                raiz_pruebas: str | Path | None = None) -> list[dict]:
    """Una fila por registro de llamadas con fecha de análisis entre desde y hasta, en todas las raíces; «prueba»
    dice si el registro está dentro de la raíz de las pruebas de la LoD2."""
    out = []
    for d, carpeta in _dias(raices, desde, hasta):
        for ruta in sorted(carpeta.glob("*.jsonl")):
            out.append({"fecha": d.isoformat(), **coste_archivo(ruta, precios), "prueba": _bajo(ruta, raiz_pruebas)})
    return out


def raices_de(fijada: dict[str, str]) -> list[Path]:
    texto = fijada.get("TFG_RAICES_LLAMADAS") or fijada.get("TRADINGAGENTS_CALL_LOG_DIR", "")
    return [Path(p) for p in texto.split(":") if p]


def _bajo(ruta: str | Path | None, raiz: str | Path | None) -> bool:
    """¿Está ruta dentro de raiz? Falso si falta alguna de las dos."""
    if not ruta or not raiz:
        return False
    try:
        Path(ruta).resolve().relative_to(Path(raiz).resolve())
        return True
    except ValueError:
        return False


def es_prueba(fijada: dict[str, str], entorno: dict[str, str]) -> bool:
    """¿Es el proceso una prueba de la LoD2 (repeticiones o perturbaciones)? Lo es si su registro de llamadas
    (TRADINGAGENTS_CALL_LOG_DIR del entorno) está dentro de TFG_RAIZ_PRUEBAS; la rutina escribe fuera."""
    return _bajo(entorno.get("TRADINGAGENTS_CALL_LOG_DIR"), fijada.get("TFG_RAIZ_PRUEBAS"))


@dataclass
class Presupuesto:
    tope_dia: float                # el de su tipo: TFG_TOPE_DIARIO_USD (rutina) o TFG_TOPE_DIARIO_PRUEBAS_USD
    tope_mes: float                # común
    reserva: float
    gastado_dia: float             # lo gastado hoy por las ejecuciones de su tipo
    gastado_mes: float             # lo gastado en el mes por todas
    coste_medio: float | None
    prueba: bool = False
    reserva_rutina: float = 0.0    # solo en las pruebas: lo que necesita la rutina que queda del mes

    @property
    def estimacion(self) -> float:
        """Lo que se reserva para la siguiente ejecución."""
        return self.coste_medio * FACTOR_RESERVA if self.coste_medio else self.reserva

    def cabe(self, en_curso: int = 0) -> tuple[bool, str]:
        """¿Cabe una ejecución más, con en_curso ejecuciones ya empezadas y sin terminar? Una prueba, además, no
        empieza si dejaría sin dinero a la rutina que queda del mes."""
        pendiente = self.estimacion * (en_curso + 1)
        quien = "de las pruebas" if self.prueba else "de la rutina"
        if self.gastado_dia + pendiente > self.tope_dia:
            return False, (f"tope diario {quien}: gastado {self.gastado_dia:.2f} $ + {pendiente:.2f} $ previstos > "
                           f"{self.tope_dia:.2f} $")
        if self.gastado_mes + pendiente + self.reserva_rutina > self.tope_mes:
            extra = f" + {self.reserva_rutina:.2f} $ para la rutina que queda del mes" if self.reserva_rutina else ""
            return False, (f"tope mensual: gastado {self.gastado_mes:.2f} $ + {pendiente:.2f} $ previstos{extra} > "
                           f"{self.tope_mes:.2f} $")
        return True, ""


def presupuesto(fijada: dict[str, str], hoy: date, prueba: bool = False, valores_rutina: int = 10) -> Presupuesto:
    """Topes, lo gastado hoy y en el mes y el coste medio de las últimas ejecuciones completas. El día es la fecha de
    análisis de los registros (la carpeta), que en la rutina es la fecha del día.
      - rutina (prueba=False): tope diario de la rutina sobre lo que gastó hoy la rutina; tope mensual sobre todo;
      - pruebas de la LoD2 (prueba=True): tope diario de las pruebas sobre lo que gastaron hoy las pruebas; tope
        mensual sobre todo y dejando el dinero de la rutina que queda del mes (los valores de hoy que la rutina no ha
        empezado y los días laborables que faltan, al coste medio, más el margen de sus dos últimos valores)."""
    precios = leer_precios(fijada.get("TFG_PRECIOS_USD_MTOK", ""))
    raices = raices_de(fijada)
    inicio_mes = hoy.replace(day=1)
    filas = ejecuciones(raices, inicio_mes - timedelta(days=45), hoy, precios, fijada.get("TFG_RAIZ_PRUEBAS"))
    mes = [f for f in filas if f["fecha"] >= inicio_mes.isoformat()]
    dia = [f for f in filas if f["fecha"] == hoy.isoformat() and f["prueba"] == prueba]
    completas = [f["coste_usd"] for f in sorted(filas, key=lambda f: f["archivo"]) if f["completa"] and f["ticker"]]
    medio = sum(completas[-ULTIMAS:]) / len(completas[-ULTIMAS:]) if completas else None
    reserva = float(fijada.get("TFG_COSTE_RESERVA_USD") or 0.30)
    clave_dia = "TFG_TOPE_DIARIO_PRUEBAS_USD" if prueba else "TFG_TOPE_DIARIO_USD"
    reserva_rutina = 0.0
    if prueba:
        empezados_hoy = {f["ticker"] for f in filas if f["fecha"] == hoy.isoformat() and not f["prueba"] and f["ticker"]}
        hoy_quedan = max(valores_rutina - len(empezados_hoy), 0) if hoy.weekday() < 5 else 0
        fin_mes = inicio_mes.replace(year=inicio_mes.year + (inicio_mes.month == 12), month=inicio_mes.month % 12 + 1)
        dias = sum(1 for k in range(1, (fin_mes - hoy).days) if (hoy + timedelta(days=k)).weekday() < 5)
        unidad = medio or reserva
        reserva_rutina = (hoy_quedan + dias * valores_rutina) * unidad + FACTOR_RESERVA * unidad * PARALELO_RUTINA
    return Presupuesto(float(fijada.get(clave_dia) or 0), float(fijada.get("TFG_TOPE_MENSUAL_USD") or 0), reserva,
                       sum(f["coste_usd"] for f in dia), sum(f["coste_usd"] for f in mes), medio, prueba,
                       reserva_rutina)


def resumen(fijada: dict[str, str], hoy: date) -> dict:
    """Gasto del día y del mes y proyección del mes (sin secretos: es lo que leen los avisos de Telegram)."""
    precios = leer_precios(fijada.get("TFG_PRECIOS_USD_MTOK", ""))
    raices = raices_de(fijada)
    inicio = hoy.replace(day=1)
    filas = ejecuciones(raices, inicio, hoy, precios, fijada.get("TFG_RAIZ_PRUEBAS"))
    p = presupuesto(fijada, hoy)
    dias_mes = (inicio.replace(year=inicio.year + (inicio.month == 12), month=inicio.month % 12 + 1) - inicio).days
    dias_con_gasto = len({f["fecha"] for f in filas if f["coste_usd"] > 0}) or 1
    proyeccion = p.gastado_mes / dias_con_gasto * _dias_laborables(inicio, dias_mes) if filas else 0.0
    tipos = sorted({t for f in filas if f["fecha"] == hoy.isoformat() for t in f["tipos_error"]})
    return {"momento_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "fecha": hoy.isoformat(),
            "gasto_dia_usd": round(sum(f["coste_usd"] for f in filas if f["fecha"] == hoy.isoformat()), 4),
            "gasto_dia_rutina_usd": round(p.gastado_dia, 4),
            "gasto_dia_pruebas_usd": round(sum(f["coste_usd"] for f in filas
                                               if f["fecha"] == hoy.isoformat() and f["prueba"]), 4),
            "gasto_mes_usd": round(p.gastado_mes, 4),
            "tope_dia_usd": p.tope_dia, "tope_dia_pruebas_usd": float(fijada.get("TFG_TOPE_DIARIO_PRUEBAS_USD") or 0),
            "tope_mes_usd": p.tope_mes,
            "coste_medio_ejecucion_usd": None if p.coste_medio is None else round(p.coste_medio, 4),
            "ejecuciones_mes": sum(1 for f in filas if f["ticker"]),
            "proyeccion_mes_usd": round(proyeccion, 2), "errores_hoy": tipos}


def _dias_laborables(inicio: date, n: int) -> int:
    return sum(1 for k in range(n) if (inicio + timedelta(days=k)).weekday() < 5)


DIAS_PRUEBA_DICIEMBRE = ("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31")
# Enero: los miércoles 13, 20 y 27 si caben K >= 3 cada día; si no, dos (13 y 27) o uno (20). Fijado en el plan (§7).
DIAS_PRUEBA_ENERO = {3: ("2027-01-13", "2027-01-20", "2027-01-27"), 2: ("2027-01-13", "2027-01-27"), 1: ("2027-01-20",)}
PARALELO_RUTINA = 2            # valores a la vez en la rutina (fo.env: --paralelo 2)
PARALELO_PRUEBAS = 4           # valores a la vez en las repeticiones y las perturbaciones
K_MAX = 5                      # repeticiones por día de prueba como mucho: más apenas mejora la estimación, cuesta y
                               # no cabe entre las 22:00 y las 23:45 con las perturbaciones


def plan_pruebas(coste: float, tope_mes: float, dias_rutina: int, valores: int, k_min: int = 3,
                 dias_prueba: int = 1, perturbaciones: int = 0, tope_dia: float | None = None,
                 paralelo: int = PARALELO_PRUEBAS, gastado_mes: float = 0.0,
                 tope_dia_rutina: float | None = None) -> dict:
    """Regla del plan (§7, 24/12/2026). Primero la rutina del mes; lo que sobra del tope del mes se reparte entre los
    días de prueba, y las pruebas de cada día tienen que caber en el tope diario de las pruebas (tope_dia; la rutina
    tiene el suyo, tope_dia_rutina, que solo se comprueba). Por construcción, lo que dice la regla es lo que el
    lanzador dejará correr:
      - margen: antes de empezar un valor, el lanzador suma lo gastado y lo previsto para los valores en curso (media
        × 1,25 cada uno); por eso se deja libre FACTOR_RESERVA × coste × valores a la vez, en el día y en el mes;
      - repeticiones: K tiradas de los valores por día de prueba, como mínimo k_min y como mucho K_MAX; si no caben
        k_min, ninguna este mes;
      - perturbaciones: después de las K mínimas; si no caben en todos los valores, en cuántos (rotando cada día);
        si caben enteras, lo que sobre sube K hasta K_MAX (el resto no se gasta);
      - si ni la rutina cabe en el tope del mes, el nivel profundo pasa a Haiku 5.5 antes del sello."""
    d = max(int(dias_prueba), 1)
    pase = coste * valores                                     # una tirada de todos los valores
    rutina = pase * dias_rutina
    margen_mes = FACTOR_RESERVA * coste * PARALELO_RUTINA      # el último día del mes corre la rutina
    margen_dia = FACTOR_RESERVA * coste * max(int(paralelo), 1)
    sobra = tope_mes - gastado_mes - rutina - margen_mes
    por_mes = sobra / d if sobra > 0 else 0.0
    por_dia = (tope_dia - margen_dia) if tope_dia is not None else math.inf
    hueco = max(min(por_mes, por_dia), 0.0)                    # dólares para pruebas en cada día de prueba
    tiradas = int((hueco + 1e-9) // pase) if pase > 0 else 0
    k, n_val = 0, 0
    if rutina + gastado_mes + margen_mes > tope_mes:
        decision = "cambiar el nivel profundo a claude-haiku-5-5 antes del sello"
    elif tiradas < k_min:
        decision = (f"sin repetibilidad este mes: caben {tiradas} repeticiones por día de prueba (mínimo {k_min})")
    else:
        if perturbaciones and tiradas >= k_min + perturbaciones:
            k, n_val = min(tiradas - perturbaciones, max(K_MAX, k_min)), valores
        elif perturbaciones:
            k = k_min
            n_val = min(int((hueco - pase * k + 1e-9) // (coste * perturbaciones)), valores)
        else:
            k = min(tiradas, max(K_MAX, k_min))
        decision = f"repetibilidad con K = {k}"
        if perturbaciones:
            decision += (f" y las {perturbaciones} perturbaciones" if n_val == valores else
                         f" y las {perturbaciones} perturbaciones en {n_val} de {valores} valores" if n_val else
                         ", sin perturbaciones (no caben en los topes)")
    dia_prueba = pase * (1 + k) + coste * perturbaciones * n_val
    out = {"coste_medio_usd": coste, "rutina_mes_usd": round(rutina, 2), "gastado_mes_usd": round(gastado_mes, 2),
           "sobra_usd": round(max(sobra, 0.0), 2), "dias_prueba": d, "repeticiones_que_caben": k,
           "perturbaciones_valores": n_val, "cabe_la_rutina": rutina + gastado_mes + margen_mes <= tope_mes,
           "decision": decision, "coste_dia_de_prueba_usd": round(dia_prueba, 2),
           "coste_pruebas_mes_usd": round((dia_prueba - pase) * d if k else 0.0, 2),
           "gasto_previsto_mes_usd": round(gastado_mes + rutina + ((dia_prueba - pase) * d if k else 0.0), 2)}
    if tope_dia is not None:
        out["cabe_en_el_tope_diario"] = (dia_prueba - pase) + margen_dia <= tope_dia + 1e-9
    if tope_dia_rutina is not None:
        out["cabe_la_rutina_en_su_tope_diario"] = pase + margen_mes <= tope_dia_rutina + 1e-9
    return out


def plan_mes(mes: str, coste: float, tope_mes: float, tope_dia: float, valores: int = 10, k_min: int = 3,
             gastado_mes: float = 0.0, tope_dia_rutina: float | None = None) -> dict:
    """La regla del §7 con los días fijados en el plan.
      - diciembre: rutina del 28 al 31 (4 noches) y, esos cuatro días, K repeticiones y las cuatro perturbaciones;
      - enero: rutina de 21 días; repetibilidad (sin perturbaciones) el mayor número de días de prueba (13, 20 y 27;
        si no, 13 y 27; si no, 20) en que caben K >= k_min cada día."""
    if mes == "diciembre":
        p = plan_pruebas(coste, tope_mes, len(DIAS_PRUEBA_DICIEMBRE), valores, k_min, len(DIAS_PRUEBA_DICIEMBRE), 4,
                         tope_dia, PARALELO_PRUEBAS, gastado_mes, tope_dia_rutina)
        dias = DIAS_PRUEBA_DICIEMBRE if p["repeticiones_que_caben"] else ()
    elif mes == "enero":
        for n in (3, 2, 1):
            p = plan_pruebas(coste, tope_mes, 21, valores, k_min, n, 0, tope_dia, PARALELO_PRUEBAS, gastado_mes,
                             tope_dia_rutina)
            if p["repeticiones_que_caben"] >= k_min or not p["cabe_la_rutina"]:
                break
        dias = DIAS_PRUEBA_ENERO[p["dias_prueba"]] if p["repeticiones_que_caben"] else ()
    else:
        raise ValueError(f"mes no previsto: {mes} (diciembre o enero)")
    return {"mes": mes, **p, "dias": list(dias)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Coste de la API de Claude")
    ap.add_argument("--config", default=os.environ.get("TFG_CONFIG_AGENTES", str(CONFIG)))
    sub = ap.add_subparsers(dest="orden", required=True)
    r = sub.add_parser("resumen")
    r.add_argument("--fecha", default=date.today().isoformat())
    r.add_argument("--salida", help="escribe el resumen en este JSON (avisos de Telegram)")
    q = sub.add_parser("plan-pruebas")
    q.add_argument("--mes", choices=("diciembre", "enero"),
                   help="aplica la regla con los días fijados en el plan; sin --mes, con los números que pases")
    q.add_argument("--coste", type=float, help="coste medio por ejecución; si falta, el medido")
    q.add_argument("--gastado", type=float,
                   help="gastado ya en ese mes; por defecto, el medido si el mes es el actual (si no, 0)")
    q.add_argument("--dias-rutina", type=int, default=21)
    q.add_argument("--valores", type=int, default=10)
    q.add_argument("--dias-prueba", type=int, default=1)
    q.add_argument("--perturbaciones", type=int, default=0)
    args = ap.parse_args(argv)
    fijada = leer_config(args.config)
    if args.orden == "resumen":
        res = resumen(fijada, date.fromisoformat(args.fecha))
        texto = json.dumps(res, ensure_ascii=False, indent=1)
        if args.salida:
            destino = Path(args.salida)
            destino.parent.mkdir(parents=True, exist_ok=True)
            tmp = destino.with_suffix(".tmp")
            tmp.write_text(texto + "\n", encoding="utf-8")
            tmp.replace(destino)
        print(texto)
        return 0
    hoy = date.today()
    p = presupuesto(fijada, hoy)
    coste = args.coste if args.coste is not None else p.coste_medio
    if not coste or math.isnan(coste):
        print("No hay ejecuciones medidas: pasa --coste o ejecuta antes un día completo.", file=sys.stderr)
        return 2
    tope_mes = float(fijada["TFG_TOPE_MENSUAL_USD"])
    tope_dia, tope_rutina = float(fijada["TFG_TOPE_DIARIO_PRUEBAS_USD"]), float(fijada["TFG_TOPE_DIARIO_USD"])
    if args.mes:
        es_actual = (args.mes == "diciembre" and hoy.month == 12) or (args.mes == "enero" and hoy.month == 1)
        gastado = args.gastado if args.gastado is not None else (p.gastado_mes if es_actual else 0.0)
        res = plan_mes(args.mes, coste, tope_mes, tope_dia, args.valores, gastado_mes=gastado,
                       tope_dia_rutina=tope_rutina)
    else:
        res = plan_pruebas(coste, tope_mes, args.dias_rutina, args.valores, dias_prueba=args.dias_prueba,
                           perturbaciones=args.perturbaciones, tope_dia=tope_dia, gastado_mes=args.gastado or 0.0,
                           tope_dia_rutina=tope_rutina)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
