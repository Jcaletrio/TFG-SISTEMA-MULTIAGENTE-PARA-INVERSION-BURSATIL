"""
Etiquetado y puntuacion de recomendaciones al estilo Trading-R1.

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Validación (define la etiqueta y la recompensa con que se puntúa todo)
Cuándo corre: se importa
Lee: precios que le pasan
Escribe: nada

Base: Xiao, Sun, Chen, Wu, Luo y Wang (2025). "Trading-R1: Financial Trading with
LLM Reasoning via Reinforcement Learning". arXiv:2509.11420. Algoritmo 1 (etiquetas
por volatilidad) y matriz de recompensa de la decision.

Que hace el articulo para etiquetar cada sesion t de cada accion:
  1. Suaviza el precio con una media exponencial de 3 sesiones (EMA).
  2. Calcula el rendimiento de esa EMA a 3, 7 y 15 sesiones.
  3. Divide cada rendimiento por su volatilidad de 20 sesiones (una especie de Sharpe).
  4. Combina: senal = 0,3 * S3 + 0,5 * S7 + 0,2 * S15.
  5. Corta en los percentiles 3, 15, 53 y 85 de la accion:
     Strong Sell (SS), Sell (S), Hold (H), Buy (B), Strong Buy (SB).

Cambios para puntuar recomendaciones emitidas en directo (declaralos en el TFG):
  a) Rendimientos hacia delante, desde el primer cierre posterior a la decision
     (la misma regla de entrada que TradingAgents), con la media exponencial ANCLADA en
     ese cierre: arranca en el precio de entrada y solo se alimenta de precios futuros.
     La EMA del articulo arrastra precios anteriores a la decision, y eso regala acierto
     a cualquier senal de momentum: en un paseo aleatorio, "precio sobre su media de 20"
     acierta un 57,7 % de las veces a 3 sesiones con la EMA del articulo y un 50 % con la
     anclada. suavizado="articulo" reproduce la del articulo; "ninguno", cierre a cierre.
  b) Volatilidad ex ante por defecto: la de los 20 dias previos, escalada por la raiz
     del horizonte. vol="articulo" reproduce la del articulo para comprobar robustez.
  c) Umbrales calibrados con la historia de cada accion ANTERIOR al periodo evaluado,
     quitando las ultimas 15 sesiones para que ningun dato del periodo se cuele. Una accion
     con menos de 250 sesiones de historia (Anthropic, en bolsa desde el 19/11/2026; Quantum
     eMotion en el NYSE American desde el 24/02/2026) usa los umbrales del resto del universo
     juntos (umbrales_agrupados): la senal ya esta dividida por la volatilidad de cada accion,
     asi que sus percentiles son comparables entre acciones.
  d) La tabla impresa del articulo dice "filas = prediccion" pero su texto dice que
     los falsos alcistas penalizan mas; solo la traspuesta cumple el texto. Por defecto
     se usa la que cumple el texto (orientacion="texto"); "tabla" usa la impresa.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

import tfg.comun.rendimiento as rd

CLASES = ["SS", "S", "H", "B", "SB"]          # de Strong Sell a Strong Buy
PESOS = {3: 0.3, 7: 0.5, 15: 0.2}             # horizonte en sesiones: peso
CUANTILES = (0.03, 0.15, 0.53, 0.85)
SIN_DECISION = -1.5                           # recompensa si no hay decision legible
SESIONES_MAX = max(PESOS)

# Tabla tal como aparece impresa en el articulo (orden SS, S, H, B, SB).
_TABLA_ARTICULO = np.array([
    [1.00, 0.75, -1.25, -2.00, -2.25],
    [0.75, 1.00, -0.75, -1.50, -2.00],
    [-1.50, -1.00, 1.00, -1.00, -1.50],
    [-1.75, -1.25, -0.75, 1.00, 0.75],
    [-2.00, -1.50, -1.25, 0.75, 1.00],
])
# Ambas indexadas como [prediccion, realidad].
RECOMPENSA_TABLA = _TABLA_ARTICULO
RECOMPENSA_TEXTO = _TABLA_ARTICULO.T   # predecir SB con realidad SS cuesta -2,25

MAPA_TRADINGAGENTS = {"Buy": "SB", "Overweight": "B", "Hold": "H",
                      "Underweight": "S", "Sell": "SS"}
MAPA_INVESTING = {"Strong Buy": "SB", "Buy": "B", "Neutral": "H",
                  "Sell": "S", "Strong Sell": "SS"}
_SENTIDO = {"SS": -1, "S": -1, "H": 0, "B": 1, "SB": 1}


def _matriz(orientacion: str) -> np.ndarray:
    if orientacion == "texto":
        return RECOMPENSA_TEXTO
    if orientacion == "tabla":
        return RECOMPENSA_TABLA
    raise ValueError("orientacion debe ser 'texto' o 'tabla'")


def _rendimiento(p: pd.Series, h: int, suavizado: str) -> pd.Series:
    """Rendimiento de una posicion abierta al cierre de t y valorada h sesiones despues."""
    if suavizado == "ninguno":
        return p.shift(-h) / p - 1
    if suavizado == "articulo":
        ema = p.ewm(span=3).mean()
        return ema.shift(-h) / ema - 1
    if suavizado == "futuro":
        # EMA de span 3 (alfa 0,5) que empieza en el cierre de entrada y solo usa precios futuros:
        # e_h = (1-a)^h * p_t + suma_k a (1-a)^(h-k) * p_(t+k)
        a = 2 / (3 + 1)
        e = (1 - a) ** h * p
        for k in range(1, h + 1):
            e = e + a * (1 - a) ** (h - k) * p.shift(-k)
        return e / p - 1
    raise ValueError("suavizado debe ser 'futuro', 'articulo' o 'ninguno'")


def senal_diaria(precios: pd.Series, referencia: pd.Series | None = None,
                 vol: str = "ex_ante", suavizado: str = "futuro") -> pd.Series:
    """Senal ponderada para una posicion abierta al cierre de cada sesion t.

    precios: cierres diarios ajustados de la accion, con fechas como indice.
    referencia: cierres del indice (S&P 500, Nikkei 225...). Si se pasa, se usa el
        precio relativo accion/indice, es decir, se etiqueta el alfa.
    vol: "ex_ante" (por defecto) o "articulo".
    suavizado: "futuro" (por defecto, sin sesgo), "articulo" o "ninguno".
    Devuelve NaN donde aun no han pasado 15 sesiones o falta historia de volatilidad.
    """
    p = precios.dropna().astype(float).sort_index()
    if referencia is not None:
        r = referencia.dropna().astype(float).sort_index().reindex(p.index).ffill()
        p = (p / r).dropna()
    diarios = p.pct_change()
    total = pd.Series(0.0, index=p.index)
    for h, w in PESOS.items():
        rend = _rendimiento(p, h, suavizado)     # hacia delante
        if vol == "ex_ante":
            v = diarios.rolling(20).std() * np.sqrt(h)
        elif vol == "articulo":
            v = rend.rolling(20).std()
        else:
            raise ValueError("vol debe ser 'ex_ante' o 'articulo'")
        total = total + w * rend / v
    return total


def senal_en_decisiones(senal: pd.Series, fechas) -> np.ndarray:
    """Senal de cada decision, entrando en el primer cierre posterior a su fecha."""
    idx = senal.index
    out = []
    for f in pd.to_datetime(list(fechas)):
        pos = idx.searchsorted(f, side="right")   # primera sesion despues de la fecha
        out.append(senal.iloc[pos] if pos < len(idx) else np.nan)
    return np.array(out, dtype=float)


def umbrales(senal: pd.Series, inicio_evaluacion: str, min_sesiones: int = 250) -> np.ndarray:
    """Cuantiles 3/15/53/85 de la senal con la historia anterior al periodo evaluado."""
    hist = senal[senal.index < pd.Timestamp(inicio_evaluacion)]
    hist = hist.iloc[:-SESIONES_MAX].dropna()   # su resultado caeria dentro del periodo
    if len(hist) < min_sesiones:
        raise ValueError(f"solo hay {len(hist)} sesiones de calibracion; hacen falta {min_sesiones}")
    return hist.quantile(list(CUANTILES)).to_numpy()


def umbrales_agrupados(senales: dict, inicio_evaluacion: str, min_sesiones: int = 250) -> np.ndarray:
    """Umbrales con la historia de todas las acciones que tienen al menos `min_sesiones` antes del periodo."""
    trozos = []
    for s in senales.values():
        hist = s[s.index < pd.Timestamp(inicio_evaluacion)].iloc[:-SESIONES_MAX].dropna()
        if len(hist) >= min_sesiones:
            trozos.append(hist)
    if not trozos:
        raise ValueError("ninguna accion tiene historia suficiente para calibrar los umbrales")
    return pd.concat(trozos).quantile(list(CUANTILES)).to_numpy()


def umbrales_universo(senales: dict, inicio_evaluacion: str, min_sesiones: int = 250) -> dict:
    """Umbrales de cada accion; las que no tienen historia suficiente reciben los agrupados.

    Devuelve {accion: (umbrales, "propios" | "agrupados")}.
    """
    out, faltan = {}, []
    for v, s in senales.items():
        try:
            out[v] = (umbrales(s, inicio_evaluacion, min_sesiones), "propios")
        except ValueError:
            faltan.append(v)
    if faltan:
        u = umbrales_agrupados(senales, inicio_evaluacion, min_sesiones)
        for v in faltan:
            out[v] = (u, "agrupados")
    return out


def etiquetar(valores, u: np.ndarray) -> np.ndarray:
    """Clase SS/S/H/B/SB de cada valor de senal; None si aun no tiene resultado."""
    v = np.asarray(valores, dtype=float)
    lab = np.select([v >= u[3], v >= u[2], v >= u[1], v >= u[0]],
                    ["SB", "B", "H", "S"], "SS").astype(object)
    lab[np.isnan(v)] = None
    return lab


def puntuar(pred, real, orientacion: str = "texto") -> np.ndarray:
    """Recompensa de cada recomendacion; NaN si su resultado aun no se conoce."""
    m = _matriz(orientacion)
    out = []
    for p, r in zip(pred, real):
        if r not in CLASES:
            out.append(np.nan)
        elif p not in CLASES:
            out.append(SIN_DECISION)
        else:
            out.append(m[CLASES.index(p), CLASES.index(r)])
    return np.array(out, dtype=float)


def resumen(pred, real, orientacion: str = "texto") -> dict:
    """Metricas de un sistema frente a las etiquetas, solo con decisiones ya resueltas: recompensa de Trading-R1
    (media, azar y normalizada) y las de clasificacion de tfg.comun.rendimiento (una sola implementacion)."""
    m = _matriz(orientacion)
    pares = [(p, r) for p, r in zip(pred, real) if r in CLASES]
    if not pares:
        raise ValueError("ninguna recomendacion tiene aun resultado")
    recompensas = puntuar([p for p, _ in pares], [r for _, r in pares], orientacion)
    decididas = [(p, r) for p, r in pares if p in CLASES]
    sin_decision = len(pares) - len(decididas)

    cl = rd.clasificacion([p for p, _ in pares], [r for _, r in pares], CLASES)
    conf = cl["matriz"].to_numpy(float)
    pi_pred = conf.sum(axis=1) / max(conf.sum(), 1)
    pi_real = np.array([sum(r == c for _, r in pares) for c in CLASES]) / len(pares)

    # Azar: mismas proporciones de prediccion que el sistema, sin relacion con la realidad.
    azar = (len(decididas) * (pi_pred @ m @ pi_real) + sin_decision * SIN_DECISION) / len(pares)
    media = float(np.mean(recompensas))
    return {
        "n": len(pares),
        "sin_decision": sin_decision,
        "recompensa_media": media,
        "recompensa_azar": float(azar),
        "recompensa_normalizada": float((media - azar) / (1 - azar)),
        "mejor_clase_fija_a_posteriori": float((m @ pi_real).max()),
        "exactitud": cl["exactitud"],
        "exactitud_equilibrada": cl["exactitud_equilibrada"],
        "acierto_direccional": float(np.mean([p in CLASES and _SENTIDO[p] == _SENTIDO[r]
                                              for p, r in pares])),
        "f1_macro": cl["f1_macro"],
        "kappa_cohen": cl["kappa_cohen"],
        "kappa_ponderada": cl["kappa_ponderada"],
        "precision": cl["precision"], "recall": cl["recall"], "f1": cl["f1"],
        "matriz_confusion": cl["matriz"],
    }


def _demo() -> None:
    """Ejemplo con precios simulados: un oraculo, siempre Buy y un sistema al azar."""
    rng = np.random.default_rng(7)
    fechas = pd.bdate_range("2022-01-03", "2027-02-26")
    precios = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.02, len(fechas)))), fechas)
    s = senal_diaria(precios)
    u = umbrales(s, "2027-01-01")
    decisiones = pd.bdate_range("2027-01-04", "2027-01-29")
    real = etiquetar(senal_en_decisiones(s, decisiones), u)
    sistemas = {
        "oraculo": list(real),
        "siempre Buy": ["B"] * len(real),
        "azar": list(rng.choice(CLASES, len(real))),
    }
    for nombre, pred in sistemas.items():
        r = resumen(pred, real)
        print(f"{nombre:12s} n={r['n']} media={r['recompensa_media']:+.3f} "
              f"azar={r['recompensa_azar']:+.3f} normalizada={r['recompensa_normalizada']:+.3f} "
              f"kappa={r['kappa_ponderada']:+.3f}")




def etiquetas(dec: pd.DataFrame, precios: dict, inicio: str) -> pd.DataFrame:
    """Etiqueta de Trading-R1 de cada decisión y la fecha en que esa etiqueta pasa a conocerse."""
    filas = []
    senales = {v: senal_diaria(p) for v, p in precios.items() if p is not None and len(p.dropna()) > 25}
    try:
        cortes = umbrales_universo(senales, inicio)
    except ValueError as exc:
        print(f"  aviso: sin etiquetas ({exc})")
        return pd.DataFrame(columns=["valor", "fecha", "etiqueta", "conocida_en"])
    agrupados = sorted(v for v, (_, tipo) in cortes.items() if tipo == "agrupados" and v in set(dec["valor"]))
    if agrupados:
        print(f"  aviso: {', '.join(agrupados)} con menos de 250 sesiones antes del periodo: umbrales del resto del universo")
    for v, g in dec.groupby("valor"):
        if v not in cortes:
            print(f"  aviso: {v} sin precios suficientes; sin etiquetas")
            continue
        s, u = senales[v], cortes[v][0]
        lab = etiquetar(senal_en_decisiones(s, g["fecha"]), u)
        idx = s.index
        for f, l in zip(g["fecha"], lab):
            pos = idx.searchsorted(f, side="right") + SESIONES_MAX
            ok = l in CLASES and pos < len(idx)
            filas.append({"valor": v, "fecha": f, "etiqueta": l if ok else None,
                          "conocida_en": idx[pos] if ok else pd.NaT})
    return pd.DataFrame(filas, columns=["valor", "fecha", "etiqueta", "conocida_en"])


if __name__ == "__main__":
    _demo()
