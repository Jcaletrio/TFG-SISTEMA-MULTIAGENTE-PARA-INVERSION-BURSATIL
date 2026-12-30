"""
Motor de riesgo del Middle Office: los cuatro planos del riesgo de mercado para cada cartera del libro.

Oficina: Middle Office (riesgo) · Línea: segunda línea (LoD2)
Propietario: Middle Office (tfg-mo); validado y sellado por la LoD2
Cuándo corre: diario: cada noche laborable en el cierre del día, sobre esa noche (tfg-mo-motor) (en sombra mientras dure el estudio, --sombra-hasta); periodo: al cerrar
              cada periodo de evaluación (el del estudio, el 1/02/2027)
Lee: libro_carteras/resultados/catalogo.csv y diario_*.csv, precios y volúmenes, validacion_lod2/sello.json
Escribe: motor_riesgo/sombra/<fecha>.md y .json, registro.csv; motor_riesgo/periodo/

Parte del catálogo de la skill risk-metrics-calculation (wshobson/agents, commit ec7a90c) con las fórmulas
corregidas tras validarla (validar_skill_riesgo.py y validacion_lod2.py). Mide, con una sola implementación, todas
las carteras del libro del Back Office (catalogo.csv): las de los agentes, el humano, Investing, el consenso, los
modelos de referencia, las reglas de FINSABER, las constantes, 1/N comprar y mantener (la referencia de H2) y el
índice. La cartera real la mide alerta_cartera_real.py con la misma función (medir_cartera). Todo en euros.

Para cada cartera y cada día t, solo con datos hasta el cierre de t:
  1. Pérdida en la cola. A un día (pérdidas en positivo), con la ventana de 250 sesiones y el relleno de
     tfg.comun.precios.Universo para valores con poca historia:
       VaR 95, 97,5 y 99 % y ES 97,5 %: histórico (cuantil en la posición p·(n+1)), normal, Cornish-Fisher (solo
       VaR; se avisa si la expansión deja de ser monótona y no se usa), EWMA (lambda 0,94, media cero), t de
       Student (grados de libertad por verosimilitud perfilada), GARCH(1,1) con t (estimación propia con 1.000
       sesiones), simulación histórica filtrada (Barone-Adesi: días completos de residuos estandarizados con EWMA
       por valor, reescalados con la volatilidad de hoy) y Monte Carlo (t multivariante con la covarianza EWMA,
       semilla fija).
     A diez días, como el FRTB (MAR33): ES 97,5 % con rentabilidades de 10 sesiones solapadas y con la regla de la
     raíz de 10; ajustado por horizontes de liquidez en cascada (10 días para acciones grandes y divisas, 20 para
     acciones pequeñas: tfg.comun.universo.horizonte_liquidez); calibrado a estrés con un conjunto reducido de
     factores con historia propia: ES = ES_R,S · máx(ES_F,C / ES_R,C, 1), con el periodo de 250 sesiones de mayor
     pérdida desde 2007 y la cobertura ES_R,C / ES_F,C (mínimo del 75 %). Simulación histórica filtrada a 10 días.
     Contribución de cada valor al ES (Euler: suman el ES histórico) y subaditividad (ES de la cartera frente a la
     suma de los ES de cada posición; el VaR puede no ser subaditivo y se dice).
  2. Sensibilidades y exposición. Beta de la cartera frente al índice local de cada valor (suma de w·β) y frente al
     S&P 500 en euros (regresión), beta al bitcoin de los valores con tesorería en bitcoin (Dimson), correlación
     media entre valores (igual peso y EWMA), volatilidad anualizada (muestral, EWMA, GARCH y con semanas),
     contribución de cada valor a la volatilidad (Euler), ratio de diversificación, exposición bruta y neta,
     apalancamiento y efectivo, exposición por divisa, concentración (peso máximo, Herfindahl y número efectivo
     de valores), días para liquidar (posición / (20 % del volumen medio de 60 sesiones)) y dependencia en la
     cola inferior. Sin opciones ni renta fija: griegas y DV01 no aplican.
  3. Estrés. Hipotético, lineal, con el precio local y la divisa por separado: bitcoin −30 %, computación cuántica
     −40 %, semiconductores −20 %, mercado −10 % y renta variable −20 % (por beta), dólar y yen −5 % frente al euro
     y todos a la vez. Histórico con los pesos de hoy: quiebra de Lehman (2008), COVID-19, subidas de tipos de 2022,
     carry trade del yen (2024) y aranceles (2025); un valor que no cotizaba se aproxima con su beta y se marca.
     Inverso: caída del mercado que hace perder el 10 % (--perdida-inversa), multiplicador del escenario combinado
     que la produce, y peor sesión y peores 10 sesiones de toda la historia con los pesos de hoy.
  4. Backtesting (las funciones; lo corre backtesting_var.py con el libro): Kupiec, Christoffersen
     (independencia y cobertura condicional), semáforo de Basilea, mesa del FRTB al 97,5 y 99 % (más de 30 o de 12
     excepciones en 250 días), Z2 de Acerbi y Székely para el ES y prueba de atribución de P&L (Spearman y
     Kolmogorov-Smirnov entre el P&L teórico del modelo y el hipotético). El riesgo previsto de cada fila del libro
     lo pone riesgo_libro() con cinco métodos.
Además, resultados realizados hasta t (sesiones cerradas, rentabilidad real): rentabilidad, volatilidad, caídas,
Sharpe, Sortino, Omega, tracking error e information ratio frente a 1/N comprar y mantener (del libro). Límites en
sombra (plan, apartado 9): ES 97,5 % por encima del 3 %, ES más de un 50 % por encima de su media de 20 días y
pérdida del día peor que el VaR 99 % previsto.

Funciona cualquier día, no solo en el estudio: las ventanas son móviles, el periodo de estrés se busca desde 2007
hasta hoy y la sombra acaba en --sombra-hasta (por defecto, el fin del estudio). En sombra, el informe no se
muestra ni va a Telegram; la consola solo dice dónde está.

Uso:
  python -m tfg.lod2_middle_office.motor_riesgo diario --carteras libro_carteras/resultados --moneda-base EUR [--fecha 2027-01-15]
  python -m tfg.lod2_middle_office.motor_riesgo periodo --carteras libro_carteras/resultados --inicio 2027-01-01 --fin 2027-01-31
Precios con yfinance o --csv CARPETA (TICKER.csv con Date, Close y Volume; cambios EURUSD=X, EURJPY=X...).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import optimize, signal, stats
from scipy.special import gammaln, xlogy

import tfg.comun.precios as cpre
import tfg.comun.rendimiento as rd
import tfg.comun.universo as un
from tfg.comun.libro import AGENTES, HIBRIDA, REFERENCIA, leer_libro
from tfg.comun.rendimiento import resultados
from tfg.comun.presentacion import _estilo, _pct, _tabla_md, SERIES, TINTA, TINTA2


VERSION = "2.0"
CONFIANZAS = (0.95, 0.975, 0.99)
ANUAL = 252
DIAS_FRTB = 10
DESDE_ESTRES = "2007-01-01"        # MAR33.7: la búsqueda del periodo de estrés llega, al menos, a 2007
PARTICIPACION = 0.20               # fracción del volumen diario que se negociaría al liquidar

ESCENARIOS_HIPOTETICOS = [
    {"nombre": "Bitcoin −30 %", "bitcoin": -0.30},
    {"nombre": "Computación cuántica −40 %", "valores": {"IONQ": -0.40, "QBTS": -0.40, "QNC": -0.40}},
    {"nombre": "Semiconductores −20 %", "valores": {"NVDA": -0.20, "AMD": -0.20, "INTC": -0.20}},
    {"nombre": "Mercado −10 % (por beta)", "mercado": -0.10},
    {"nombre": "Renta variable −20 % (por beta)", "mercado": -0.20},
    {"nombre": "Dólar −5 % frente al euro", "divisas": {"USD": -0.05}},
    {"nombre": "Yen −5 % frente al euro", "divisas": {"JPY": -0.05}},
    {"nombre": "Todos a la vez", "mercado": -0.10, "bitcoin": -0.30, "divisas": {"USD": -0.05, "JPY": -0.05},
     "valores": {"IONQ": -0.40, "QBTS": -0.40, "QNC": -0.40, "NVDA": -0.20, "AMD": -0.20, "INTC": -0.20}},
]
COMBINADO = "Todos a la vez"
ESCENARIOS_HISTORICOS = [
    ("Quiebra de Lehman Brothers", "2008-09-12", "2008-11-20"),
    ("COVID-19", "2020-02-19", "2020-03-23"),
    ("Subidas de tipos de 2022", "2022-01-03", "2022-10-12"),
    ("Desplome del carry trade del yen", "2024-07-31", "2024-08-05"),
    ("Aranceles de abril de 2025", "2025-04-02", "2025-04-08"),
]
METODOS = ("histórico", "normal", "Cornish-Fisher", "EWMA", "t de Student", "GARCH-t", "HS filtrada", "Monte Carlo")


# ---------------------------------------------------------------------------
# 1) Fórmulas (las que valida validacion_lod2.py)
# ---------------------------------------------------------------------------

def var_historico(h: np.ndarray, c: float) -> float:
    """Pérdida (positiva) que solo se supera con probabilidad 1−c: cuantil en la posición p·(n+1)."""
    return float(-np.quantile(h, 1 - c, method="weibull"))


def es_historico(h: np.ndarray, c: float) -> float:
    """Media de las pérdidas iguales o peores que el VaR histórico."""
    q = np.quantile(h, 1 - c, method="weibull")
    return float(-h[h <= q].mean())


def var_normal(mu: float, sd: float, c: float) -> float:
    return float(-(mu + stats.norm.ppf(1 - c) * sd))


def es_normal(mu: float, sd: float, c: float) -> float:
    z = stats.norm.ppf(1 - c)
    return float(sd * stats.norm.pdf(z) / (1 - c) - mu)


def z_cornish_fisher(z, s: float, k: float):
    """Cuantil corregido por asimetría s y curtosis en exceso k (expansión de Cornish-Fisher)."""
    return z + (z ** 2 - 1) * s / 6 + (z ** 3 - 3 * z) * k / 24 - (2 * z ** 3 - 5 * z) * s ** 2 / 36


def var_cornish_fisher(h: np.ndarray, c: float) -> tuple[float, bool]:
    """VaR con la cola izquierda (z = Φ⁻¹(1−c)) y momentos insesgados; y si la expansión es monótona.
    Si no lo es (asimetría o curtosis extremas), el cuantil no es fiable y se debe descartar."""
    s, k = stats.skew(h, bias=False), stats.kurtosis(h, bias=False)
    malla = np.linspace(-4, 4, 801)
    monotona = bool(np.all(np.diff(z_cornish_fisher(malla, s, k)) > 0))
    zcf = z_cornish_fisher(stats.norm.ppf(1 - c), s, k)
    return float(-(h.mean() + zcf * h.std(ddof=1))), monotona


def sigma_ewma(h: np.ndarray, lam: float = 0.94) -> float:
    pesos = (1 - lam) * lam ** np.arange(len(h))[::-1]
    return float(np.sqrt((pesos * h ** 2).sum() / pesos.sum()))


def var_ewma(h: np.ndarray, c: float, lam: float = 0.94) -> float:
    return var_normal(0.0, sigma_ewma(h, lam), c)


def es_ewma(h: np.ndarray, c: float, lam: float = 0.94) -> float:
    return es_normal(0.0, sigma_ewma(h, lam), c)


def contribuciones(w: np.ndarray, cov: np.ndarray) -> tuple[float, np.ndarray]:
    """Volatilidad y contribución de cada posición (Euler): w_i·(Σw)_i/σ, que suman σ."""
    sigma = float(np.sqrt(w @ cov @ w))
    return sigma, (w * (cov @ w) / sigma if sigma > 0 else np.zeros_like(w))


def ratio_diversificacion(w: np.ndarray, cov: np.ndarray) -> float:
    sigma = float(np.sqrt(w @ cov @ w))
    return float(w @ np.sqrt(np.diag(cov)) / sigma) if sigma > 0 else np.nan


def beta(y: np.ndarray, x: np.ndarray) -> float:
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    if len(y) < 3 or np.var(x) == 0:
        return np.nan
    return float(np.cov(y, x, ddof=1)[0, 1] / np.var(x, ddof=1))


def beta_dimson(y: np.ndarray, x: np.ndarray, retardos: int = 1) -> float:
    """Beta de Dimson (1979): suma de las pendientes sobre x_t, x_(t−1)… x_(t−retardos), con constante.
    Para mercados con cierres a distinta hora (Tokio frente al bitcoin, que cierra a medianoche UTC),
    la beta del mismo día solo recoge parte de la reacción; la del día siguiente recoge el resto."""
    y, x = np.asarray(y, float), np.asarray(x, float)
    cols = [x[retardos - k:len(x) - k] for k in range(retardos + 1)]
    yy = y[retardos:]
    X = np.column_stack([np.ones(len(yy))] + cols)
    ok = np.isfinite(yy) & np.all(np.isfinite(X), axis=1)
    if ok.sum() < 3 + retardos:
        return np.nan
    coef = np.linalg.lstsq(X[ok], yy[ok], rcond=None)[0]
    return float(coef[1:].sum())


def dependencia_cola(x: np.ndarray, y: np.ndarray, q: float = 0.10, minimo: int = 50) -> float:
    """Dependencia en la cola inferior: P(Y en su peor q | X en su peor q). Vale q si son
    independientes y 1 si caen siempre juntos. Con 250 sesiones y q = 10 %, unas 25 observaciones:
    es descriptiva (error típico de unos 0,1)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if len(x) < minimo:
        return np.nan
    sel = x <= np.quantile(x, q)
    return float((y[sel] <= np.quantile(y, q)).mean()) if sel.any() else np.nan


def vol_semanal(h: np.ndarray) -> float:
    """Volatilidad anual con rentabilidades de 5 sesiones sin solapar (las más recientes). Si es mucho
    mayor que la diaria, la covarianza diaria infravalora el riesgo: horarios distintos entre bolsas
    (Tokio cierra antes de que abra Nueva York) o autocorrelación."""
    n = len(h) // 5 * 5
    if n < 50:
        return np.nan
    semanas = np.prod(1 + h[len(h) - n:].reshape(-1, 5), axis=1) - 1
    return float(np.std(semanas, ddof=1) * np.sqrt(ANUAL / 5))


def estres_lineal(w: dict, local: dict, divisa: dict) -> tuple[float, dict]:
    """Resultado de la cartera (en tanto por uno del valor) si cada valor se mueve `local` en su
    moneda y su moneda `divisa` frente al euro: Σ w·[(1+local)(1+divisa) − 1]."""
    por_valor = {v: p * ((1 + local.get(v, 0.0)) * (1 + divisa.get(v, 0.0)) - 1) for v, p in w.items()}
    return float(sum(por_valor.values())), por_valor


# Rendimiento: caídas, Sharpe, Sortino, Omega, seguimiento y resultados vienen de tfg.comun.rendimiento (una sola
# implementación para el libro, el motor, la validación y los informes de rendimiento).


def cola(h: np.ndarray) -> dict:
    """Todas las medidas de cola de una serie de rentabilidades hipotéticas de la cartera."""
    if len(h) < 30 or not np.any(h):
        return {}
    mu, sd = float(h.mean()), float(h.std(ddof=1))
    out = {}
    for c in CONFIANZAS:
        k = f"{c * 100:g}".replace(".", ",")
        out[f"VaR {k} histórico"] = var_historico(h, c)
        out[f"VaR {k} normal"] = var_normal(mu, sd, c)
        out[f"VaR {k} Cornish-Fisher"], mono = var_cornish_fisher(h, c)
        out[f"VaR {k} EWMA"] = var_ewma(h, c)
    out["ES 97,5 histórico"] = es_historico(h, 0.975)
    out["ES 97,5 normal"] = es_normal(mu, sd, 0.975)
    out["ES 97,5 EWMA"] = es_ewma(h, 0.975)
    out["Cornish-Fisher monótona"] = mono
    out["asimetría"], out["curtosis en exceso"] = float(stats.skew(h, bias=False)), float(stats.kurtosis(h, bias=False))
    return out


def _k(c: float) -> str:
    return f"{c * 100:g}".replace(".", ",")


# --- t de Student -----------------------------------------------------------

NU_MALLA = np.concatenate([np.arange(2.5, 10.01, 0.5), [11, 12, 14, 16, 18, 20, 25, 30, 40, 50, 75, 100]])


def ajustar_t(h: np.ndarray) -> tuple[float, float, float]:
    """(μ, escala, ν) de una t de Student. μ es la media y, para cada ν de la malla, la escala es la que iguala la
    desviación típica, s = sd·√((ν−2)/ν); ν es el de mayor verosimilitud (verosimilitud perfilada). Con 250
    sesiones, ν se estima con mucho error: se usa para la forma de la cola, no como dato."""
    h = np.asarray(h, float)
    mu, sd = float(h.mean()), float(h.std(ddof=1))
    if not sd > 0:
        return mu, 0.0, np.inf
    nu = NU_MALLA[:, None]
    esc = sd * np.sqrt((nu - 2) / nu)
    z2 = ((h[None, :] - mu) / esc) ** 2
    ll = (gammaln((nu + 1) / 2) - gammaln(nu / 2) - 0.5 * np.log(nu * np.pi) - np.log(esc)).ravel() * len(h) \
        - ((nu + 1) / 2 * np.log1p(z2 / nu)).sum(axis=1)
    k = int(np.argmax(ll))
    return mu, float(esc[k, 0]), float(NU_MALLA[k])


def var_t(mu: float, esc: float, nu: float, c: float) -> float:
    return float(-(mu + esc * stats.t.ppf(1 - c, nu)))


def es_t(mu: float, esc: float, nu: float, c: float) -> float:
    """ES de una t de Student con posición μ y escala `esc`: −μ + esc·f(q)/(1−c)·(ν + q²)/(ν − 1), q = t⁻¹(1−c)."""
    q = stats.t.ppf(1 - c, nu)
    return float(-mu + esc * stats.t.pdf(q, nu) / (1 - c) * (nu + q ** 2) / (nu - 1))


# --- GARCH(1,1) con innovaciones t ---------------------------------------------

def varianzas_garch(e: np.ndarray, omega: float, alfa: float, beta_: float, inicial: float) -> np.ndarray:
    """σ²_t = ω + α·e²_(t−1) + β·σ²_(t−1), con e²_(−1) = σ²_(−1) = `inicial` (media de e²)."""
    x = omega + alfa * np.concatenate([[inicial], e[:-1] ** 2])
    s2, _ = signal.lfilter([1.0], [1.0, -beta_], x, zi=[beta_ * inicial])
    return s2


def _menos_ll_garch_t(theta: np.ndarray, x: np.ndarray) -> float:
    mu, omega, alfa, beta_, nu = theta
    if omega <= 0 or alfa < 0 or beta_ < 0 or alfa + beta_ >= 0.9999 or nu <= 2.05:
        return 1e12
    e = x - mu
    s2 = varianzas_garch(e, omega, alfa, beta_, float(np.mean(e ** 2)))
    if np.any(s2 <= 0) or not np.all(np.isfinite(s2)):
        return 1e12
    c = gammaln((nu + 1) / 2) - gammaln(nu / 2) - 0.5 * np.log(np.pi * (nu - 2))
    return float(-(c - 0.5 * np.log(s2) - (nu + 1) / 2 * np.log1p(e ** 2 / (s2 * (nu - 2)))).sum())


ARRANQUES_GARCH = ((0.05, 0.90), (0.10, 0.85), (0.03, 0.95), (0.01, 0.98))


def ajustar_garch_t(h: np.ndarray, minimo: int = 250) -> dict | None:
    """GARCH(1,1) con media constante e innovaciones t estandarizadas, por máxima verosimilitud (SLSQP, en %), desde
    cuatro puntos de arranque (α, β) con ω = var·(1 − α − β): se queda con el de mayor verosimilitud, porque con
    series casi independientes la superficie es plana y un solo arranque se queda en óptimos locales. Devuelve None
    si no hay historia suficiente o si ninguna estimación converge."""
    x = np.asarray(h, float) * 100
    x = x[np.isfinite(x)]
    if len(x) < minimo or x.std() == 0:
        return None
    v = float(x.var())
    mejor = None
    for a0, b0 in ARRANQUES_GARCH:
        res = optimize.minimize(_menos_ll_garch_t, np.array([x.mean(), v * (1 - a0 - b0), a0, b0, 8.0]), args=(x,),
                                method="SLSQP",
                                bounds=[(None, None), (1e-8 * v, 10 * v), (0.0, 0.6), (0.0, 0.9999), (2.1, 200.0)],
                                constraints=[{"type": "ineq", "fun": lambda p: 0.9998 - p[2] - p[3]}],
                                options={"maxiter": 500, "ftol": 1e-11})
        if res.success and res.fun < 1e11 and (mejor is None or res.fun < mejor.fun):
            mejor = res
    if mejor is None:
        return None
    mu, omega, alfa, beta_, nu = mejor.x
    return {"mu": float(mu), "omega": float(omega), "alfa": float(alfa), "beta": float(beta_), "nu": float(nu),
            "persistencia": float(alfa + beta_), "logverosimilitud": float(-mejor.fun)}


def prevision_garch(h: np.ndarray, p: dict) -> tuple[float, float, float]:
    """(μ, σ de mañana, ν) en tanto por uno, filtrando la serie con los parámetros `p`."""
    x = np.asarray(h, float) * 100
    e = x - p["mu"]
    s2 = varianzas_garch(e, p["omega"], p["alfa"], p["beta"], float(np.mean(e ** 2)))
    s2_manana = p["omega"] + p["alfa"] * e[-1] ** 2 + p["beta"] * s2[-1]
    return p["mu"] / 100, float(np.sqrt(s2_manana)) / 100, p["nu"]


def var_garch_t(mu: float, sigma: float, nu: float, c: float) -> float:
    """VaR con innovaciones t de varianza 1: la escala de la t es σ·√((ν−2)/ν)."""
    return var_t(mu, sigma * np.sqrt((nu - 2) / nu), nu, c)


def es_garch_t(mu: float, sigma: float, nu: float, c: float) -> float:
    return es_t(mu, sigma * np.sqrt((nu - 2) / nu), nu, c)


# --- Simulación histórica filtrada (Barone-Adesi) --------------------------------

def residuos_ewma(X: np.ndarray, lam: float = 0.94) -> tuple[np.ndarray, np.ndarray]:
    """Residuos z = r/σ de cada valor, con σ EWMA conocida la víspera (arranca con la media de r²), y la varianza
    de mañana de cada valor."""
    X = np.atleast_2d(np.asarray(X, float))
    s0 = np.mean(X ** 2, axis=0)
    s2, _ = signal.lfilter([1 - lam], [1.0, -lam], X ** 2, axis=0, zi=(lam * s0)[None, :])
    previa = np.vstack([s0, s2[:-1]])
    sig = np.sqrt(previa)
    z = np.divide(X, sig, out=np.zeros_like(X), where=sig > 0)
    return z, s2[-1]


def escenarios_fhs(X: np.ndarray, lam: float = 0.94) -> np.ndarray:
    """Un escenario por sesión de la ventana: el vector de residuos de ese día (correlación incluida) reescalado
    con la volatilidad de hoy de cada valor."""
    z, s2 = residuos_ewma(X, lam)
    return z * np.sqrt(s2)


def var_es_fhs(X: np.ndarray, w: np.ndarray, c: float, lam: float = 0.94) -> tuple[float, float]:
    h = escenarios_fhs(X, lam) @ w
    return var_historico(h, c), es_historico(h, c)


def fhs_horizonte(X: np.ndarray, w: np.ndarray, dias: int, n: int, rng: np.random.Generator,
                  lam: float = 0.94) -> np.ndarray:
    """Rentabilidades a `dias` sesiones de la cartera (pesos fijos) por simulación histórica filtrada: cada día se
    sortea un vector de residuos y la volatilidad EWMA de cada valor se actualiza con lo simulado."""
    z, s2 = residuos_ewma(X, lam)
    idx = rng.integers(0, len(z), size=(n, dias))
    s2 = np.tile(s2, (n, 1))
    valor = np.ones_like(s2)
    for d in range(dias):
        r = z[idx[:, d]] * np.sqrt(s2)
        valor *= 1 + r
        s2 = lam * s2 + (1 - lam) * r ** 2
    return (valor - 1) @ w


# --- Monte Carlo -----------------------------------------------------------------

def covarianza_ewma(X: np.ndarray, lam: float = 0.94) -> np.ndarray:
    X = np.atleast_2d(np.asarray(X, float))
    p = (1 - lam) * lam ** np.arange(len(X))[::-1]
    p = p / p.sum()
    return (X * p[:, None]).T @ X


def montecarlo_t(X: np.ndarray, w: np.ndarray, nu: float, n: int, rng: np.random.Generator,
                 lam: float = 0.94) -> np.ndarray:
    """Rentabilidades de la cartera simuladas con una t multivariante de media cero, covarianza EWMA de los valores
    y los grados de libertad de la cartera: Z·L'/√(W/ν), W ~ χ²(ν)."""
    cov = covarianza_ewma(X, lam)
    nu = float(min(max(nu, 2.5), 200.0))
    escala = cov * (nu - 2) / nu
    k = len(w)
    L = np.linalg.cholesky(escala + 1e-14 * np.eye(k) * max(np.trace(escala) / k, 1e-12))
    Z = rng.standard_normal((n, k)) @ L.T
    R = Z / np.sqrt(rng.chisquare(nu, n) / nu)[:, None]
    return R @ w


# --- Composición de la cola y subaditividad -----------------------------------------

def es_componentes(X: np.ndarray, w: np.ndarray, c: float = 0.975) -> np.ndarray:
    """Contribución de cada posición al ES histórico (Euler): −w_i·media(r_i | la cartera está en la cola).
    Suman el ES histórico de la cartera."""
    h = X @ w
    q = np.quantile(h, 1 - c, method="weibull")
    cola_ = h <= q
    return -(X[cola_] * w).mean(axis=0)


def subaditividad(X: np.ndarray, w: np.ndarray) -> dict:
    """ES 97,5 % y VaR 99 % de la cartera frente a la suma de los de cada posición por separado. El ES siempre es
    subaditivo (medida coherente); el VaR puede no serlo con colas gruesas o asimétricas."""
    h = X @ w
    sueltos = X * w
    es_p, var_p = es_historico(h, 0.975), var_historico(h, 0.99)
    es_s = float(sum(es_historico(sueltos[:, i], 0.975) for i in range(len(w))))
    var_s = float(sum(var_historico(sueltos[:, i], 0.99) for i in range(len(w))))
    return {"ES 97,5 cartera": es_p, "ES 97,5 suma por valor": es_s,
            "beneficio de diversificación (ES)": 1 - es_p / es_s if es_s > 0 else np.nan,
            "ES subaditivo": bool(es_p <= es_s + 1e-12),
            "VaR 99 cartera": var_p, "VaR 99 suma por valor": var_s, "VaR subaditivo": bool(var_p <= var_s + 1e-12)}


# --- FRTB: ES a 10 días, horizontes de liquidez y calibración a estrés ---------------

def rentabilidades_horizonte(X: np.ndarray, dias: int = DIAS_FRTB) -> np.ndarray:
    """Rentabilidades de `dias` sesiones solapadas de cada columna: Π(1 + r) − 1."""
    X = np.atleast_2d(np.asarray(X, float))
    if len(X) < dias:
        return np.empty((0, X.shape[1]))
    acum = np.vstack([np.zeros(X.shape[1]), np.cumsum(np.log1p(X), axis=0)])
    return np.expm1(acum[dias:] - acum[:-dias])


def es_cascada(es_por_horizonte: dict) -> float:
    """ES ajustado por liquidez (MAR33.4): √(ES_T(P)² + Σ_j≥2 (ES_T(P, j)·√((LH_j − LH_(j−1))/T))²). Recibe
    {LH_j: ES_T del subconjunto de factores con horizonte ≥ LH_j}; el de 10 días es el de todos los factores."""
    lh = list(un.HORIZONTES_LIQUIDEZ)
    total = es_por_horizonte.get(lh[0], 0.0) ** 2
    for j in range(1, len(lh)):
        total += (es_por_horizonte.get(lh[j], 0.0) * np.sqrt((lh[j] - lh[j - 1]) / DIAS_FRTB)) ** 2
    return float(np.sqrt(total))


def es_ajustado_liquidez(X10: np.ndarray, w: np.ndarray, horizontes: list[int]) -> float:
    """ES 97,5 % a 10 días con horizontes de liquidez. Con todos los factores, la rentabilidad de la cartera; con los
    de horizonte ≥ LH_j (j ≥ 2), la de esas acciones solas. Se usa su rentabilidad en euros, que incluye su divisa
    (un par de 10 días): sobrestima un poco el término de 20 días, lo prudente."""
    if not len(X10):
        return np.nan
    es = {un.HORIZONTES_LIQUIDEZ[0]: es_historico(X10 @ w, 0.975)}
    hz = np.asarray(horizontes)
    for lh in un.HORIZONTES_LIQUIDEZ[1:]:
        sel = hz >= lh
        if sel.any():
            es[lh] = es_historico(X10[:, sel] @ w[sel], 0.975)
    return es_cascada(es)


def peor_ventana(p10: np.ndarray, n: int, c: float = 0.975) -> tuple[int, float]:
    """Inicio y ES de la ventana de `n` observaciones solapadas a 10 días con mayor ES (búsqueda del periodo de
    estrés): ES por la media de las k peores, k = ⌊(1−c)(n+1)⌋, como es_historico sin empates."""
    if len(p10) < n:
        return -1, np.nan
    v = np.lib.stride_tricks.sliding_window_view(p10, n)
    k = max(int(np.floor((1 - c) * (n + 1))), 1)
    peores = np.partition(v, k - 1, axis=1)[:, :k]
    es = -peores.mean(axis=1)
    i = int(np.argmax(es))
    return i, float(es[i])


# --- Exposición, concentración y liquidez ------------------------------------------------

def concentracion(w: np.ndarray) -> dict:
    """Peso máximo, índice de Herfindahl de los pesos invertidos (Σw²/(Σw)²) y número efectivo de valores (1/HHI)."""
    w = np.asarray(w, float)
    neta = float(w.sum())
    hhi = float((w ** 2).sum() / neta ** 2) if neta > 0 else np.nan
    return {"peso máximo": float(w.max()) if len(w) else 0.0, "Herfindahl": hhi,
            "número efectivo de valores": 1 / hhi if hhi > 0 else np.nan}


def dias_liquidacion(posicion_eur: float, adv_eur: float, participacion: float = PARTICIPACION) -> float:
    """Sesiones para deshacer una posición negociando `participacion` del volumen medio diario."""
    if not (np.isfinite(adv_eur) and adv_eur > 0):
        return np.nan
    return float(posicion_eur / (participacion * adv_eur))


# --- Estrés inverso ------------------------------------------------------------------

def caida_mercado_inversa(beta_cartera: float, perdida: float) -> float:
    """Movimiento del mercado que, con las betas de hoy, hace perder `perdida` a la cartera (P&L = β·k). NaN si la
    beta no es positiva o si haría falta una caída de más del 100 % (el mercado solo no llega a esa pérdida)."""
    if not beta_cartera > 0:
        return np.nan
    k = -perdida / beta_cartera
    return float(k) if k >= -1 else np.nan


def multiplicador_inverso(resultado, perdida: float, maximo: float = 10.0) -> float:
    """Menor s > 0 con resultado(s) = −perdida, donde resultado(s) es el del escenario escalado por s; NaN si ni
    con s = `maximo` se pierde tanto."""
    f = lambda s: resultado(s) + perdida
    if f(maximo) > 0:
        return np.nan
    return float(optimize.brentq(f, 0.0, maximo, xtol=1e-6))


# --- Backtesting: cobertura condicional, mesa del FRTB y atribución de P&L ---------------

def kupiec(exc: np.ndarray, p: float) -> tuple[int, float, float]:
    """Excepciones, esperadas y p-valor del test de proporción de fallos."""
    t, x = len(exc), int(exc.sum())
    if t == 0:
        return 0, 0.0, np.nan
    pi = x / t
    lr = -2 * (xlogy(t - x, 1 - p) + xlogy(x, p) - xlogy(t - x, 1 - pi) - xlogy(x, pi))
    return x, t * p, float(stats.chi2.sf(lr, 1))


def christoffersen(exc: np.ndarray) -> float:
    """p-valor del test de independencia de las excepciones."""
    e = exc.astype(int)
    if len(e) < 2:
        return np.nan
    pares = list(zip(e[:-1], e[1:]))
    n00, n01 = pares.count((0, 0)), pares.count((0, 1))
    n10, n11 = pares.count((1, 0)), pares.count((1, 1))
    if n01 + n11 == 0:
        return np.nan
    pi01 = n01 / (n00 + n01) if n00 + n01 else 0.0
    pi11 = n11 / (n10 + n11) if n10 + n11 else 0.0
    pi = (n01 + n11) / (n00 + n01 + n10 + n11)
    lr = -2 * (xlogy(n00 + n10, 1 - pi) + xlogy(n01 + n11, pi)
               - xlogy(n00, 1 - pi01) - xlogy(n01, pi01) - xlogy(n10, 1 - pi11) - xlogy(n11, pi11))
    return float(stats.chi2.sf(lr, 1))


def semaforo(exc99: np.ndarray) -> str:
    """Zona de Basilea con las 250 últimas observaciones del VaR al 99 %."""
    if len(exc99) < 250:
        return f"no aplica ({len(exc99)} días; hacen falta 250)"
    x = int(exc99[-250:].sum())
    zona = "verde" if x <= 4 else ("ámbar" if x <= 9 else "roja")
    return f"{zona} ({x} {'excepción' if x == 1 else 'excepciones'} en 250 días)"


def z2_acerbi(r: np.ndarray, var975: np.ndarray, es975: np.ndarray) -> float:
    """Z2 de Acerbi y Székely (2014). Cerca de 0 si el ES es correcto; por debajo de -0,7, se queda corto (5 %)."""
    ok = es975 > 0
    if not ok.any():
        return np.nan
    r, var975, es975 = r[ok], var975[ok], es975[ok]
    indicador = r < -var975
    return float((r * indicador / (len(r) * 0.025 * es975)).sum() + 1)


def cobertura_condicional(exc: np.ndarray, p: float) -> float:
    """p-valor de la cobertura condicional de Christoffersen (1998): LR_pof + LR_ind frente a una χ² con 2 grados
    de libertad. Rechaza si hay demasiadas o demasiado pocas excepciones o si llegan agrupadas."""
    e = np.asarray(exc).astype(int)
    t, x = len(e), int(e.sum())
    if t < 2:
        return np.nan
    pi = x / t
    lr_pof = -2 * (xlogy(t - x, 1 - p) + xlogy(x, p) - xlogy(t - x, 1 - pi) - xlogy(x, pi))
    pares = list(zip(e[:-1], e[1:]))
    n00, n01 = pares.count((0, 0)), pares.count((0, 1))
    n10, n11 = pares.count((1, 0)), pares.count((1, 1))
    pi01 = n01 / (n00 + n01) if n00 + n01 else 0.0
    pi11 = n11 / (n10 + n11) if n10 + n11 else 0.0
    pi2 = (n01 + n11) / (n00 + n01 + n10 + n11)
    lr_ind = -2 * (xlogy(n00 + n10, 1 - pi2) + xlogy(n01 + n11, pi2)
                   - xlogy(n00, 1 - pi01) - xlogy(n01, pi01) - xlogy(n10, 1 - pi11) - xlogy(n11, pi11))
    return float(stats.chi2.sf(lr_pof + lr_ind, 2))


LIMITES_MESA = {0.99: 12, 0.975: 30}          # MAR32.45: excepciones máximas en 250 días para un desk con IMA


def backtesting_mesa(exc975: np.ndarray, exc99: np.ndarray) -> dict:
    """Backtesting de mesa del FRTB con las 250 últimas observaciones: la mesa deja de poder usar el modelo
    interno si tiene más de 12 excepciones al 99 % o más de 30 al 97,5 %."""
    n = min(len(exc975), len(exc99))
    x99, x975 = int(np.sum(exc99[-250:])), int(np.sum(exc975[-250:]))
    if n < 250:
        estado = f"no aplica ({n} días; hacen falta 250)"
    else:
        estado = "apta" if x99 <= LIMITES_MESA[0.99] and x975 <= LIMITES_MESA[0.975] else "no apta"
    return {"dias": n, "excepciones_99": x99, "excepciones_975": x975, "estado": estado}


def zona_pla(rho: float, ks: float) -> str:
    """Zona de la PLA (MAR32.42): verde si ρ ≥ 0,80 y KS ≤ 0,09; roja si ρ < 0,70 o KS > 0,12; si no, ámbar."""
    if rho < 0.70 or ks > 0.12:
        return "roja"
    return "verde" if rho >= 0.80 and ks <= 0.09 else "ámbar"


def pla(rtpl: np.ndarray, hpl: np.ndarray) -> dict:
    """Prueba de atribución de P&L (MAR32.40-32.44): correlación de Spearman y distancia de Kolmogorov-Smirnov entre
    el P&L teórico del modelo de riesgo (RTPL) y el P&L hipotético (HPL). Verde: ρ ≥ 0,80 y KS ≤ 0,09; roja:
    ρ < 0,70 o KS > 0,12; ámbar en medio. Con menos de 250 días es descriptiva."""
    a, b = np.asarray(rtpl, float), np.asarray(hpl, float)
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    if len(a) < 10:
        return {"dias": len(a), "spearman": np.nan, "ks": np.nan, "zona": "sin datos"}
    rho = 1.0 if np.allclose(a, b) else float(stats.spearmanr(a, b)[0])
    ks = float(stats.ks_2samp(a, b).statistic)
    zona = zona_pla(rho, ks)
    return {"dias": len(a), "spearman": rho, "ks": ks,
            "zona": zona if len(a) >= 250 else f"{zona} (descriptiva: {len(a)} días)"}


def tabla_backtesting(df: pd.DataFrame, columna_pyg: str, metodos: dict) -> list[dict]:
    """Filas de backtesting de una cartera: para cada método {nombre: sufijo de columna}, Kupiec y Christoffersen
    al 95 y al 99 %, cobertura condicional, semáforo y Z2 del ES. `df` tiene las columnas var*/es975* del libro y
    el P&L realizado en t+1 en `columna_pyg`."""
    filas = []
    s = df.dropna(subset=[columna_pyg])
    s = s[s["invertido"] > 0]
    if s.empty:
        return filas
    r = s[columna_pyg].to_numpy()
    for nombre, suf in metodos.items():
        if f"var99{suf}" not in s or s[f"var99{suf}"].isna().all():
            continue
        fila = {"Método": nombre, "Días": len(s)}
        for c, k in ((0.95, "95"), (0.99, "99")):
            col = f"var{k}{suf}"
            exc = r < -s[col].to_numpy()
            x, esp, p = kupiec(exc, 1 - c)
            fila[f"Exc. {k} %"] = f"{x} ({esp:.1f})"
            fila[f"Kupiec {k} %"] = _p(p)
            fila[f"Christoffersen {k} %"] = _p(christoffersen(exc))
            fila[f"Cob. condicional {k} %"] = _p(cobertura_condicional(exc, 1 - c))
        exc99 = r < -s[f"var99{suf}"].to_numpy()
        fila["Semáforo"] = semaforo(exc99)
        fila["Z2 (ES 97,5)"] = _n(z2_acerbi(r, s[f"var975{suf}"].to_numpy(), s[f"es975{suf}"].to_numpy()))
        filas.append(fila)
    return filas


def _p(p) -> str:
    return "-" if p is None or not np.isfinite(p) else ("<0,001" if p < 0.001 else f"{p:.3f}")


# ---------------------------------------------------------------------------
# 2) Datos: libro del Back Office, precios, cambios y volúmenes
# ---------------------------------------------------------------------------

RESULTADOS = ("retorno", "retorno_hipotetico", "retorno_riesgo")


class Datos:
    """Precios locales y en euros, valor en euros de cada moneda, volúmenes y carteras del libro, cortables en t."""

    def __init__(self, local: pd.DataFrame, eur: pd.DataFrame, divisas: pd.DataFrame,
                 carteras: dict, moneda: dict, indice: str, volumen: pd.DataFrame | None = None):
        self.local, self.eur, self.divisas = local, eur, divisas
        self.carteras, self.moneda, self.indice = carteras, moneda, indice
        self.volumen = volumen if volumen is not None else pd.DataFrame()

    def hasta(self, t: pd.Timestamp) -> "Datos":
        """Lo que se sabía al cierre de t: precios hasta t, pesos decididos hasta t, y solo las
        rentabilidades realizadas hasta t (la de la fila t se conoce en t+1)."""
        car = {}
        for n, df in self.carteras.items():
            d = df[df.index <= t].copy()
            pendiente = d["fecha_resultado"].isna() | (d["fecha_resultado"] > t)
            d.loc[pendiente, [c for c in RESULTADOS if c in d]] = np.nan
            car[n] = d
        return Datos(self.local[self.local.index <= t], self.eur[self.eur.index <= t],
                     self.divisas[self.divisas.index <= t], car, self.moneda, self.indice,
                     self.volumen[self.volumen.index <= t] if len(self.volumen) else self.volumen)


def leer_carteras(carpeta: Path, largo: bool = False) -> dict:
    """Todas las carteras del catálogo del Back Office (comun.libro): una sola forma de leerlas."""
    carteras = leer_libro(Path(carpeta), largo=largo)
    if not carteras:
        raise SystemExit(f"No hay diario_*.csv en {carpeta}; ejecuta antes "
                         "python -m tfg.lod1_back_office.libro_carteras.")
    return carteras


def cargar(args, carteras: dict | None = None, extra: list[str] | tuple = ()) -> Datos:
    """Datos para medir las carteras del libro (o las que se pasen) y los valores de `extra` (cartera real)."""
    if carteras is None:
        carteras = leer_carteras(Path(args.carteras))
    en_carteras = {v for df in carteras.values() for p in df["pesos"] if isinstance(p, str) for v in json.loads(p)}
    valores = sorted((set(un.VALORES) | en_carteras | set(extra)) - {args.indice})
    indices = {args.indice} | {un.indice_local(v) for v in valores}
    cripto = sorted({f"BTC-{un.moneda_de(v)}" for v in valores if un.UNIVERSO.get(v, {}).get("tesoreria") == "BTC"})
    tickers = valores + sorted(indices - set(valores))
    desde = getattr(args, "desde_precios", DESDE_ESTRES)
    hasta = (pd.Timestamp.today() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    base = SimpleNamespace(carpeta=args.carpeta, csv=args.csv, moneda_base=None)
    # El calendario lo marcan las bolsas (como en libro_carteras.py); el bitcoin, que cotiza
    # todos los días, se toma al último cierre disponible de cada sesión.
    local = cpre.cargar_precios(tickers, desde, hasta, base)
    eur = cpre.cargar_precios(tickers, desde, hasta, SimpleNamespace(**{**vars(base), "moneda_base": args.moneda_base}))
    for c in cripto:
        try:
            sc = cpre._serie(c, desde, hasta, Path(args.carpeta), Path(args.csv) if args.csv else None)
            local[c] = sc.reindex(local.index.union(sc.index)).ffill().reindex(local.index)
        except (FileNotFoundError, ValueError) as exc:
            print(f"  aviso: {exc}; sin estrés de bitcoin")
    tickers += [c for c in cripto if c in local]
    monedas = {t: cpre.moneda_de(t) for t in tickers}
    divisas = {}
    for m in sorted({m for m in monedas.values() if m and m != args.moneda_base}):
        fx = cpre._serie(f"{args.moneda_base}{m}=X", desde, hasta, Path(args.carpeta), Path(args.csv) if args.csv else None)
        divisas[m] = 1 / fx                                    # euros por unidad de la moneda
    divisas = pd.DataFrame(divisas).reindex(local.index).ffill()
    volumen = cpre.cargar_volumenes([v for v in valores if v in local], desde, base)
    volumen = volumen.reindex(local.index) if len(volumen) else volumen
    # El libro del Back Office solo trae pesos y resultados; el riesgo previsto de cada fila lo pone el motor.
    universo = cpre.Universo(eur, args.indice)
    for n, df in carteras.items():
        if not set(COLUMNAS_LIBRO) <= set(df.columns):
            carteras[n] = df.join(riesgo_libro(universo, df, getattr(args, "ventana", 250),
                                               getattr(args, "ventana_garch", 1000), getattr(args, "reestimar", 63)))
    return Datos(local, eur, divisas, carteras, monedas, args.indice, volumen)


# ---------------------------------------------------------------------------
# 3) Medir una cartera: los cuatro planos
# ---------------------------------------------------------------------------

def pesos_en(df: pd.DataFrame, t: pd.Timestamp, eur: pd.DataFrame) -> tuple[dict, str]:
    """Pesos al cierre de t: los de la fila t si existe; si no, los de la última fila, movidos por
    los precios hasta t (el reajuste de hoy, si lo hay, aparecerá mañana)."""
    if t in df.index:
        return json.loads(df.loc[t, "pesos"]), "fila del día"
    previas = df[df.index < t]
    if previas.empty:
        return {}, "sin pesos"
    t0 = previas.index[-1]
    w = pd.Series(json.loads(previas.iloc[-1]["pesos"]), dtype=float)
    if w.empty:
        return {}, "efectivo"
    g = (eur.loc[t, w.index] / eur.loc[t0, w.index]).fillna(1.0)
    valor = w * g
    total = (1 - w.sum()) + valor.sum()
    return (valor / total).to_dict(), f"pesos del {t0.date()} movidos por los precios"


def _betas(d: Datos, valores: list[str], t: pd.Timestamp, n: int) -> tuple[dict, dict, dict]:
    """Beta de cada valor (moneda local) frente a su índice local y, si tiene tesorería en bitcoin,
    frente al bitcoin en su moneda con un retardo (Dimson): el bitcoin cierra a medianoche UTC,
    después de Tokio, y Metaplanet recoge la mayor parte del movimiento al día siguiente.
    Con menos de 20 sesiones propias, beta 1 y se marca."""
    rl = d.local.pct_change(fill_method=None).loc[:t].tail(n)
    b_mkt, b_btc, notas = {}, {}, {}
    for v in valores:
        y = rl[v].to_numpy() if v in rl else np.array([])
        obs = int(np.isfinite(y).sum())
        idx = un.indice_local(v)
        b = beta(y, rl[idx].to_numpy()) if idx in rl and obs >= 20 else np.nan
        if not np.isfinite(b):
            b, notas[v] = 1.0, f"beta 1 por falta de historia ({obs} sesiones)"
        elif obs < 60:
            notas[v] = f"beta con {obs} sesiones"
        b_mkt[v] = b
        btc = f"BTC-{un.moneda_de(v)}"
        if un.UNIVERSO.get(v, {}).get("tesoreria") == "BTC" and btc in rl:
            b_btc[v] = beta_dimson(y, rl[btc].to_numpy(), 1)
    return b_mkt, b_btc, notas


def estres_hipotetico(w: dict, d: Datos, b_mkt: dict, b_btc: dict) -> dict:
    out = {}
    for esc in ESCENARIOS_HIPOTETICOS:
        local = {}
        for v in w:
            if v in esc.get("valores", {}):
                local[v] = esc["valores"][v]
            elif "bitcoin" in esc and np.isfinite(b_btc.get(v, np.nan)):
                local[v] = b_btc[v] * esc["bitcoin"]
            elif "mercado" in esc:
                local[v] = b_mkt.get(v, 1.0) * esc["mercado"]
        divisa = {v: esc.get("divisas", {}).get(d.moneda.get(v), 0.0) for v in w}
        total, por_valor = estres_lineal(w, local, divisa)
        peor = sorted(por_valor.items(), key=lambda x: x[1])[:3]
        out[esc["nombre"]] = {"resultado": total, "peores": [(v, x) for v, x in peor if x < 0]}
    return out


def _asof(s: pd.Series, f: pd.Timestamp) -> float:
    s = s.dropna()
    s = s[s.index <= f]
    return float(s.iloc[-1]) if len(s) else np.nan


def estres_historico(w: dict, d: Datos, t: pd.Timestamp, b_mkt: dict) -> dict:
    out = {}
    for nombre, a, b in ESCENARIOS_HISTORICOS:
        a, b = pd.Timestamp(a), pd.Timestamp(b)
        if b >= t:
            continue
        total, aprox, falta = 0.0, [], []
        for v, p in w.items():
            s = d.local[v] if v in d.local else pd.Series(dtype=float)
            primero = s.first_valid_index()
            if primero is not None and primero <= a:
                rl = _asof(s, b) / _asof(s, a) - 1
            else:
                idx = un.indice_local(v)
                if idx in d.local and np.isfinite(_asof(d.local[idx], a)):
                    rl = b_mkt.get(v, 1.0) * (_asof(d.local[idx], b) / _asof(d.local[idx], a) - 1)
                    aprox.append(v)
                else:
                    falta.append(v)
                    continue
            m = d.moneda.get(v)
            rf = (_asof(d.divisas[m], b) / _asof(d.divisas[m], a) - 1) if m in d.divisas else 0.0
            total += p * ((1 + rl) * (1 + (rf if np.isfinite(rf) else 0.0)) - 1)
        out[nombre] = {"resultado": np.nan if falta else total, "aproximados": aprox, "sin_datos": falta,
                       "ventana": f"{a.date()} a {b.date()}"}
    return out


def _colas(d: Datos, nombres: list[str], t: pd.Timestamp, n: int) -> dict:
    """Dependencia en la cola entre los valores de la cartera (rentabilidades propias en euros, sin
    relleno) y, para los de tesorería en bitcoin, frente al bitcoin del día anterior."""
    r = d.eur[nombres].pct_change(fill_method=None).loc[:t].tail(n)
    pares = {}
    for i, a in enumerate(nombres):
        for b in nombres[i + 1:]:
            x = dependencia_cola(r[a].to_numpy(), r[b].to_numpy())
            if np.isfinite(x):
                pares[f"{a}–{b}"] = x
    btc = {}
    rl = d.local.pct_change(fill_method=None).loc[:t].tail(n + 1)
    for v in nombres:
        c = f"BTC-{un.moneda_de(v)}"
        if un.UNIVERSO.get(v, {}).get("tesoreria") == "BTC" and c in rl and v in rl:
            btc[v] = dependencia_cola(rl[c].shift(1).to_numpy()[1:], rl[v].to_numpy()[1:])
    return {"media_pares": float(np.mean(list(pares.values()))) if pares else np.nan,
            "par_maximo": max(pares.items(), key=lambda z: z[1]) if pares else None,
            "bitcoin_dia_anterior": btc}


def plano_cola(X: np.ndarray, w: np.ndarray, h_garch: np.ndarray, args, rng: np.random.Generator,
               params_garch: dict | None = None) -> dict:
    """Plano 1 a un día: los ocho métodos a 95, 97,5 y 99 % y el ES 97,5 % (Cornish-Fisher, solo VaR)."""
    h = X @ w
    out = cola(h)
    if not out:
        return {}
    mu, esc, nu = ajustar_t(h)
    p = params_garch if params_garch is not None else ajustar_garch_t(h_garch)
    g = prevision_garch(h_garch, p) if p else None
    fhs = escenarios_fhs(X) @ w
    mc = montecarlo_t(X, w, nu, args.simulaciones, rng)
    for c in CONFIANZAS:
        k = _k(c)
        out[f"VaR {k} t de Student"] = var_t(mu, esc, nu, c)
        out[f"VaR {k} GARCH-t"] = var_garch_t(*g, c) if g else np.nan
        out[f"VaR {k} HS filtrada"] = var_historico(fhs, c)
        out[f"VaR {k} Monte Carlo"] = var_historico(mc, c)
    out["ES 97,5 t de Student"] = es_t(mu, esc, nu, 0.975)
    out["ES 97,5 GARCH-t"] = es_garch_t(*g, 0.975) if g else np.nan
    out["ES 97,5 HS filtrada"] = es_historico(fhs, 0.975)
    out["ES 97,5 Monte Carlo"] = es_historico(mc, 0.975)
    out["ν t de Student"] = nu
    out["ν GARCH-t"] = p["nu"] if p else np.nan
    out["persistencia GARCH"] = p["persistencia"] if p else np.nan
    out["vol GARCH diaria"] = g[1] if g else np.nan
    return out


def plano_frtb(X: np.ndarray, w: np.ndarray, nombres: list[str], historia: dict, args,
               rng: np.random.Generator) -> dict:
    """Plano 1 a diez días (MAR33): ES con observaciones solapadas y con √10, ajustado por liquidez y calibrado a
    estrés con el conjunto reducido de factores (valores con historia propia en toda la búsqueda)."""
    horizontes = [un.horizonte_liquidez(v) for v in nombres]
    X10 = rentabilidades_horizonte(X)
    es1 = es_historico(X @ w, 0.975)
    out = {"ES 97,5 10 días solapados": es_historico(X10 @ w, 0.975) if len(X10) else np.nan,
           "ES 97,5 10 días √10": es1 * np.sqrt(DIAS_FRTB),
           "ES 97,5 10 días HS filtrada": es_historico(fhs_horizonte(X, w, DIAS_FRTB, args.simulaciones // 4, rng), 0.975),
           "ES ajustado por liquidez": es_ajustado_liquidez(X10, w, horizontes),
           "horizontes": {v: lh for v, lh in zip(nombres, horizontes)}}
    # Calibración a estrés: búsqueda del peor periodo de 250 sesiones del conjunto reducido desde DESDE_ESTRES.
    R, dias = historia["eur"], historia["dias"]
    reducido = [i for i, v in enumerate(nombres) if historia["completo"].get(v, False)]
    out["conjunto reducido"] = [nombres[i] for i in reducido]
    if not reducido or len(R) < args.ventana + DIAS_FRTB:
        out.update({"ES estresado": np.nan, "periodo de estrés": "sin historia suficiente"})
        return out
    wr = w[reducido]
    R10 = rentabilidades_horizonte(R[:, reducido])
    n = args.ventana - DIAS_FRTB + 1
    i, _ = peor_ventana(R10 @ wr, n)
    hz_r = [horizontes[k] for k in reducido]
    es_rs = es_ajustado_liquidez(R10[i:i + n], wr, hz_r)
    es_rc = es_ajustado_liquidez(X10[:, reducido], wr, hz_r)
    es_fc = out["ES ajustado por liquidez"]
    cociente = max(es_fc / es_rc, 1.0) if es_rc > 0 else np.nan
    out.update({"ES R,S": es_rs, "ES R,C": es_rc, "ES F,C": es_fc,
                "cobertura del conjunto reducido": es_rc / es_fc if es_fc > 0 else np.nan,
                "ES estresado": es_rs * cociente,
                "periodo de estrés": f"{dias[i].date()} a {dias[i + n + DIAS_FRTB - 2].date()}"})
    return out


def _historia(d: Datos, universo: cpre.Universo, nombres: list[str], t: pd.Timestamp, desde: pd.Timestamp) -> dict:
    """Series completas (sin relleno) desde `desde` hasta t para el periodo de estrés y el estrés inverso."""
    rets = universo.rets.loc[(universo.rets.index >= desde) & (universo.rets.index <= t), nombres]
    primero = rets.index[0] if len(rets) else t
    completo = {v: bool(universo.rets[v].first_valid_index() is not None and universo.rets[v].first_valid_index() <= primero
                        + pd.Timedelta(days=10)) for v in nombres}
    return {"eur": rets.fillna(0.0).to_numpy(), "dias": rets.index, "completo": completo}


def plano_sensibilidades(X: np.ndarray, w: np.ndarray, nombres: list[str], d: Datos, universo: cpre.Universo,
                         t: pd.Timestamp, b_mkt: dict, b_btc: dict, nav: float, args, garch_diaria: float) -> dict:
    """Plano 2: betas, correlaciones, volatilidades, exposición, concentración y liquidez."""
    h = X @ w
    k = len(nombres)
    out = {"beta frente a los índices locales": float(sum(w[i] * b_mkt.get(v, 1.0) for i, v in enumerate(nombres)))}
    if d.indice in universo.rets:
        m = universo.ventana(t, [d.indice], args.ventana)[:, 0]
        out[f"beta frente a {d.indice} en euros"] = beta(h, m)
    btc = {v: b_btc[v] for v in nombres if v in b_btc and np.isfinite(b_btc[v])}
    out["beta al bitcoin (Dimson)"] = float(sum(w[nombres.index(v)] * b for v, b in btc.items())) if btc else 0.0
    if k > 1:
        c = np.corrcoef(X.T)
        cov_e = covarianza_ewma(X)
        sd_e = np.sqrt(np.diag(cov_e))
        ce = cov_e / np.outer(sd_e, sd_e) if np.all(sd_e > 0) else np.full_like(cov_e, np.nan)
        tri = np.triu_indices(k, 1)
        out["correlación media"] = float(np.nanmean(c[tri]))
        out["correlación media EWMA"] = float(np.nanmean(ce[tri]))
    else:
        out["correlación media"] = out["correlación media EWMA"] = np.nan
    out["volatilidad anual"] = float(np.std(h, ddof=1) * np.sqrt(ANUAL))
    out["volatilidad EWMA anual"] = sigma_ewma(h) * np.sqrt(ANUAL)
    out["volatilidad GARCH anual"] = garch_diaria * np.sqrt(ANUAL) if np.isfinite(garch_diaria) else np.nan
    out["volatilidad con semanas anual"] = vol_semanal(h)
    bruta, neta = float(np.abs(w).sum()), float(w.sum())
    out.update({"exposición bruta": bruta, "exposición neta": neta, "apalancamiento": bruta,
                "efectivo": 0.0 if abs(1 - neta) < 1e-9 else 1 - neta, **concentracion(w)})
    dias = {}
    for i, v in enumerate(nombres):
        if v in d.volumen and v in d.eur:
            adv = (d.volumen[v] * d.eur[v]).loc[:t].tail(60).median()
            dias[v] = dias_liquidacion(w[i] * args.capital * nav, adv)
    finitos = {v: x for v, x in dias.items() if np.isfinite(x)}
    out["días para liquidar (máximo)"] = max(finitos.values()) if finitos else np.nan
    out["días para liquidar (medio ponderado)"] = (float(sum(w[nombres.index(v)] * x for v, x in finitos.items())
                                                         / sum(w[nombres.index(v)] for v in finitos)) if finitos else np.nan)
    out["días para liquidar por valor"] = dias
    out["griegas y DV01"] = "no aplican: solo acciones al contado, sin opciones ni renta fija"
    return out


def resultado_escenario(esc: dict, w: dict, d: Datos, b_mkt: dict, b_btc: dict, s: float = 1.0) -> float:
    """Resultado de la cartera en un escenario hipotético con todos sus choques multiplicados por s (choques
    locales recortados en −100 %)."""
    local = {}
    for v in w:
        if v in esc.get("valores", {}):
            local[v] = esc["valores"][v] * s
        elif "bitcoin" in esc and np.isfinite(b_btc.get(v, np.nan)):
            local[v] = b_btc[v] * esc["bitcoin"] * s
        elif "mercado" in esc:
            local[v] = b_mkt.get(v, 1.0) * esc["mercado"] * s
        local[v] = max(local.get(v, 0.0), -1.0)
    divisa = {v: max(esc.get("divisas", {}).get(d.moneda.get(v), 0.0) * s, -1.0) for v in w}
    return estres_lineal(w, local, divisa)[0]


def estres_inverso(w: dict, d: Datos, b_mkt: dict, b_btc: dict, historia: dict, nombres: list[str],
                   args) -> dict:
    """Plano 3 inverso: qué hace perder `--perdida-inversa` a la cartera y lo peor de la historia con los pesos de hoy."""
    perdida = args.perdida_inversa
    beta_p = float(sum(p * b_mkt.get(v, 1.0) for v, p in w.items()))
    comb = next(e for e in ESCENARIOS_HIPOTETICOS if e["nombre"] == COMBINADO)
    out = {"pérdida objetivo": perdida, "caída del mercado que la produce": caida_mercado_inversa(beta_p, perdida),
           "multiplicador del escenario combinado": multiplicador_inverso(
               lambda s: resultado_escenario(comb, w, d, b_mkt, b_btc, s), perdida)}
    R, dias = historia["eur"], historia["dias"]
    wv = np.array([w[v] for v in nombres])
    if len(R) >= DIAS_FRTB:
        p1 = R @ wv
        p10 = rentabilidades_horizonte(R) @ wv
        i, j = int(np.argmin(p1)), int(np.argmin(p10))
        out.update({"peor sesión": float(p1[i]), "fecha de la peor sesión": str(dias[i].date()),
                    "peores 10 sesiones": float(p10[j]),
                    "fechas de las peores 10 sesiones": f"{dias[j].date()} a {dias[j + DIAS_FRTB - 1].date()}",
                    "historia desde": str(dias[0].date())})
    return out


def medir_cartera(w: dict, d: Datos, t: pd.Timestamp, args, universo: cpre.Universo, b_mkt: dict, b_btc: dict,
                  nav: float = 1.0) -> dict:
    """Los cuatro planos de una cartera con pesos `w` al cierre de t (el cuarto, el backtesting, se hace con la
    serie de estas previsiones). Es la misma función para las carteras del libro y para la cartera real."""
    nombres = [v for v, p in w.items() if p > 1e-12 and v in universo.rets]
    out = {"invertido": float(sum(w.values())), "n_valores": len(nombres), "pesos": w}
    if not nombres:
        return out
    wv = np.array([w[v] for v in nombres])
    rng = np.random.default_rng(args.semilla)
    X = universo.ventana(t, nombres, args.ventana)
    h_garch = universo.ventana(t, nombres, args.ventana_garch) @ wv
    out["cola"] = plano_cola(X, wv, h_garch, args, rng)
    if not out["cola"]:
        return out
    historia = _historia(d, universo, nombres, t, pd.Timestamp(args.desde_precios))
    out["frtb"] = plano_frtb(X, wv, nombres, historia, args, rng)
    out["es_componentes"] = {v: float(x) for v, x in zip(nombres, es_componentes(X, wv))}
    out["subaditividad"] = subaditividad(X, wv)
    cov = np.cov(X.T, ddof=1).reshape(len(nombres), len(nombres)) * ANUAL
    sigma, crc = contribuciones(wv, cov)
    out["volatilidad_ex_ante"] = sigma
    out["contribuciones"] = {v: float(x) for v, x in zip(nombres, crc)}
    out["ratio_diversificacion"] = ratio_diversificacion(wv, cov)
    out["vol_diaria_anual"] = float(np.std(X @ wv, ddof=1) * np.sqrt(ANUAL))
    out["vol_semanal_anual"] = vol_semanal(X @ wv)
    out["sensibilidades"] = plano_sensibilidades(X, wv, nombres, d, universo, t, b_mkt, b_btc, nav, args,
                                                 out["cola"].get("vol GARCH diaria", np.nan))
    out["dependencia_cola"] = _colas(d, nombres, t, args.ventana)
    exp = {}
    for v in nombres:
        exp[d.moneda.get(v) or "?"] = exp.get(d.moneda.get(v) or "?", 0.0) + w[v]
    out["divisas"] = exp
    wn = {v: w[v] for v in nombres}
    out["estres_hipotetico"] = estres_hipotetico(wn, d, b_mkt, b_btc)
    out["estres_historico"] = estres_historico(wn, d, t, b_mkt)
    out["estres_inverso"] = estres_inverso(wn, d, b_mkt, b_btc, historia, nombres, args)
    return out


def _valor_libro(df: pd.DataFrame | None) -> float:
    """Valor de la cartera (inicio = 1) con las sesiones cerradas del libro."""
    if df is None:
        return 1.0
    r = df["retorno"].dropna()
    return float((1 + r).prod()) if len(r) else 1.0


def calcular_dia(d: Datos, t: pd.Timestamp, args) -> dict:
    """Riesgo de cada cartera del libro al cierre de t. `d` debe estar cortado en t (Datos.hasta)."""
    assert d.local.index.max() <= t, "datos posteriores a t"
    universo = cpre.Universo(d.eur, d.indice)
    if t not in universo.pos:
        raise SystemExit(f"{t.date()} no es una sesión con precios")
    carteras = {}
    for n, df in d.carteras.items():
        w, origen = pesos_en(df, t, d.eur)
        carteras[n] = {"pesos": {v: p for v, p in w.items() if p > 1e-9}, "origen": origen, "diario": df}
    todos = sorted({v for c in carteras.values() for v in c["pesos"]})
    b_mkt, b_btc, notas_beta = _betas(d, todos, t, args.ventana)
    ref = d.carteras[REFERENCIA]["retorno"] if REFERENCIA in d.carteras else None
    ref = d.carteras[REFERENCIA].dropna(subset=["retorno"]).set_index("fecha_resultado")["retorno"] if ref is not None else None
    res = {"fecha": str(t.date()), "carteras": {}, "notas_beta": notas_beta}
    for n, c in carteras.items():
        out = {"origen": c["origen"], **medir_cartera(c["pesos"], d, t, args, universo, b_mkt, b_btc, _valor_libro(c["diario"]))}
        r = c["diario"].dropna(subset=["retorno"]).set_index("fecha_resultado")["retorno"]
        r = r[r.index <= t]
        out["resultados"] = resultados(r, None if n == REFERENCIA or ref is None else ref[ref.index <= t], args.rf)
        out["avisos"] = avisos(out, c["diario"], t, args)
        res["carteras"][n] = out
    return res


def avisos(out: dict, df: pd.DataFrame | None, t: pd.Timestamp, args) -> list[str]:
    a, cl = [], out.get("cola", {})
    if not cl:
        return a
    es = cl["ES 97,5 histórico"]
    if es > args.limite_es:
        a.append(f"Límite: ES 97,5 % de {_pct(es, 2)}, por encima del {_pct(args.limite_es)}")
    if df is not None:
        previas = df[df.index < t]["es975"].tail(20)
        if len(previas) >= 5 and es > (1 + args.salto_es) * previas.mean():
            a.append(f"Salto: ES 97,5 % un {es / previas.mean() - 1:.0%} por encima de su media de {len(previas)} días")
        ayer = df[df["fecha_resultado"] == t]
        if len(ayer) and np.isfinite(ayer["retorno"].iloc[0]) and ayer["retorno"].iloc[0] < -ayer["var99"].iloc[0]:
            a.append(f"Excepción: la sesión de hoy ({_pct(ayer['retorno'].iloc[0], 2)}) superó el VaR 99 % "
                     f"previsto ({_pct(ayer['var99'].iloc[0], 2)})")
    if not cl["Cornish-Fisher monótona"]:
        a.append("Cornish-Fisher no monótona con esta asimetría y curtosis: no se usa hoy")
    elif cl["VaR 99 Cornish-Fisher"] > 1.25 * cl["VaR 99 normal"]:
        a.append("Colas gruesas: el VaR 99 % de Cornish-Fisher supera en más de un 25 % al normal")
    fr = out.get("frtb", {})
    cob = fr.get("cobertura del conjunto reducido", np.nan)
    if np.isfinite(cob) and cob < 0.75:
        a.append(f"FRTB: el conjunto reducido explica solo el {cob:.0%} del ES (mínimo 75 %); el ES estresado es orientativo")
    if out.get("subaditividad", {}).get("VaR subaditivo") is False:
        a.append("El VaR 99 % de la cartera supera la suma de los VaR de sus posiciones (no subaditivo hoy)")
    return a


# ---------------------------------------------------------------------------
# 3b) Riesgo previsto en cada fila del libro (cinco métodos) y su backtesting
# ---------------------------------------------------------------------------

METODOS_LIBRO = {"histórico": "", "EWMA": "_ewma", "t de Student": "_t", "GARCH-t": "_garch", "HS filtrada": "_fhs"}
COLUMNAS_LIBRO = tuple(f"{m}{s}" for s in METODOS_LIBRO.values() for m in ("var95", "var975", "var99", "es975"))


def medidas_libro(h: np.ndarray, X: np.ndarray | None = None, w: np.ndarray | None = None,
                  h_garch: np.ndarray | None = None, params_garch: dict | bool | None = None) -> dict:
    """VaR 95, 97,5 y 99 % y ES 97,5 % a un día (pérdidas en positivo) con los cinco métodos del backtesting:
    histórico (el modelo principal), EWMA, t de Student, GARCH-t y simulación histórica filtrada. Sin X y w, la
    simulación filtrada se hace sobre la serie de la cartera; sin parámetros de GARCH, se estiman con h_garch (o h).
    Hasta el 22/12/2026 cartera_hibrida.py repetía el histórico y el EWMA por su cuenta; ahora solo están aquí."""
    if not np.any(h):
        return {k: 0.0 for k in COLUMNAS_LIBRO}
    out = {}
    mu, esc, nu = ajustar_t(h)
    hg = h if h_garch is None else h_garch
    p = (None if params_garch is False else params_garch) if params_garch is not None else ajustar_garch_t(hg)
    g = prevision_garch(hg, p) if p else None
    fhs = escenarios_fhs(X) @ w if X is not None and w is not None else escenarios_fhs(h[:, None])[:, 0]
    sig = sigma_ewma(h)
    for c, k in ((0.95, "var95"), (0.975, "var975"), (0.99, "var99")):
        out[k] = var_historico(h, c)
        out[f"{k}_ewma"] = var_normal(0.0, sig, c)
        out[f"{k}_t"] = var_t(mu, esc, nu, c)
        out[f"{k}_garch"] = var_garch_t(*g, c) if g else np.nan
        out[f"{k}_fhs"] = var_historico(fhs, c)
    out["es975"] = es_historico(h, 0.975)
    out["es975_ewma"] = es_normal(0.0, sig, 0.975)
    out["es975_t"] = es_t(mu, esc, nu, 0.975)
    out["es975_garch"] = es_garch_t(*g, 0.975) if g else np.nan
    out["es975_fhs"] = es_historico(fhs, 0.975)
    return out


def riesgo_libro(universo: cpre.Universo, diario: pd.DataFrame, ventana: int = 250, ventana_garch: int = 1000,
                 reestimar: int = 63) -> pd.DataFrame:
    """Riesgo previsto al cierre de cada fila t del libro (diario_*.csv), con los pesos de esa fila y las
    rentabilidades de las `ventana` sesiones hasta t. Es lo que se contrasta con el P&L realizado en t+1
    (backtesting_var.py) y lo que usan los avisos. Los parámetros del GARCH se reestiman cada `reestimar` filas
    (trimestral por defecto, como pide MAR33.7 para el periodo de estrés) y se filtran con la serie de cada día."""
    filas, params, edad = [], None, reestimar
    for t, fila in diario.iterrows():
        w = json.loads(fila["pesos"]) if isinstance(fila["pesos"], str) else {}
        nombres = [v for v, x in w.items() if x > 0 and v in universo.rets]
        if t not in universo.pos:
            filas.append({k: np.nan for k in COLUMNAS_LIBRO})
            continue
        if not nombres:
            filas.append({k: 0.0 for k in COLUMNAS_LIBRO})
            continue
        wv = np.array([w[v] for v in nombres])
        X = universo.ventana(t, nombres, ventana)
        hg = universo.ventana(t, nombres, ventana_garch) @ wv
        if edad >= reestimar:
            params, edad = (ajustar_garch_t(hg) or False), 0       # False: no convergió; se reintenta al reestimar
        edad += 1
        filas.append(medidas_libro(X @ wv, X, wv, hg, params))
    return pd.DataFrame(filas, index=diario.index, columns=list(COLUMNAS_LIBRO))


# ---------------------------------------------------------------------------
# Sello de validación
# ---------------------------------------------------------------------------

def huella(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def estado_validacion(sello: Path) -> str:
    if not sello.exists():
        return "sin sello de validación (ejecuta python -m tfg.lod2_validacion.riesgo_y_modelos.validacion_lod2)"
    s = json.loads(sello.read_text(encoding="utf-8"))
    propia = huella(Path(__file__).resolve())
    esperada = s.get("archivos", {}).get("tfg/lod2_middle_office/motor_riesgo.py")
    if esperada != propia:
        return "ATENCIÓN: este motor no coincide con la versión validada"
    return f"versión validada el {s.get('fecha')} · dictamen: {s.get('dictamen')}"


def _n(x, dec=2) -> str:
    return "-" if x is None or not np.isfinite(x) else f"{x:.{dec}f}"


# ---------------------------------------------------------------------------
# 4) Informes
# ---------------------------------------------------------------------------

def _fila_resumen(n: str, c: dict) -> dict:
    cl, fr, se = c.get("cola", {}), c.get("frtb", {}), c.get("sensibilidades", {})
    hip = c.get("estres_hipotetico", {})
    peor = min(hip.items(), key=lambda x: x[1]["resultado"]) if hip else None
    return {"Cartera": n, "Invertido": _pct(c["invertido"], 0), "Valores": c["n_valores"],
            "VaR 99 % hist.": _pct(cl.get("VaR 99 histórico"), 2), "ES 97,5 % hist.": _pct(cl.get("ES 97,5 histórico"), 2),
            "ES 10 días (liquidez)": _pct(fr.get("ES ajustado por liquidez"), 2), "ES estresado": _pct(fr.get("ES estresado"), 2),
            "Beta local": _n(se.get("beta frente a los índices locales", np.nan)),
            "Vol. EWMA anual": _pct(se.get("volatilidad EWMA anual")),
            "Peor estrés hipotético": f"{peor[0]}: {_pct(peor[1]['resultado'])}" if peor else "-",
            "Avisos": len(c["avisos"])}


def _tabla_metodos(car: dict, clave: str) -> pd.DataFrame:
    filas = []
    for n, c in car.items():
        cl = c.get("cola", {})
        if cl:
            filas.append({"Cartera": n, **{m: _pct(cl.get(f"{clave} {m}"), 2) for m in METODOS
                                           if not (clave.startswith("ES") and m == "Cornish-Fisher")}})
    return pd.DataFrame(filas)


def escribir_dia(res: dict, ruta: Path, estado: str, destacadas: tuple = (AGENTES, HIBRIDA, REFERENCIA)) -> None:
    car = res["carteras"]
    con = {n: c for n, c in car.items() if c.get("cola")}
    L = [f"# Riesgo de mercado · {res['fecha']}\n",
         "> En sombra mientras dure el estudio: no se muestra ni se envía por Telegram (plan, apartados 3 y 9).\n",
         f"Datos hasta el cierre del {res['fecha']} · euros · ventana de 250 sesiones · motor {VERSION} · {estado} · "
         f"{len(car)} carteras del libro\n",
         "## Resumen\n", _tabla_md(pd.DataFrame([_fila_resumen(n, c) for n, c in car.items()])),
         "\n## 1. Pérdida en la cola\n", "### VaR 99 % a un día, por método\n",
         _tabla_md(_tabla_metodos(con, "VaR 99")) if con else "Sin posiciones.",
         "\n### ES 97,5 % a un día, por método\n", _tabla_md(_tabla_metodos(con, "ES 97,5")) if con else "Sin posiciones.",
         "\nVaR 95 y 97,5 % de cada método en el .json y en registro.csv.\n",
         "### A diez días (FRTB, MAR33)\n"]
    filas = []
    for n, c in con.items():
        fr, sa = c.get("frtb", {}), c.get("subaditividad", {})
        filas.append({"Cartera": n, "ES 10 d solapados": _pct(fr.get("ES 97,5 10 días solapados"), 2),
                      "ES 10 d √10": _pct(fr.get("ES 97,5 10 días √10"), 2), "ES 10 d HS filtrada": _pct(fr.get("ES 97,5 10 días HS filtrada"), 2),
                      "ES con liquidez": _pct(fr.get("ES ajustado por liquidez"), 2), "ES estresado": _pct(fr.get("ES estresado"), 2),
                      "Periodo de estrés": fr.get("periodo de estrés", "-"),
                      "Cobertura reducido": _pct(fr.get("cobertura del conjunto reducido"), 0),
                      "Diversificación del ES": _pct(sa.get("beneficio de diversificación (ES)"), 0),
                      "VaR subaditivo": {True: "sí", False: "no"}.get(sa.get("VaR subaditivo"), "-")})
    L += [_tabla_md(pd.DataFrame(filas)) if filas else "Sin posiciones.",
          "\nES con liquidez: cascada de MAR33.4 con 10 días para acciones grandes y divisas y 20 para pequeñas. "
          "Estresado: ES_R,S · máx(ES_F,C / ES_R,C, 1) con el periodo de 250 sesiones de mayor ES del conjunto reducido "
          "(valores con historia propia) desde 2007; si la cobertura baja del 75 %, es orientativo.\n",
          "## 2. Sensibilidades y exposición\n"]
    filas = []
    for n, c in con.items():
        se = c.get("sensibilidades", {})
        filas.append({"Cartera": n, "β local": _n(se.get("beta frente a los índices locales", np.nan)),
                      "β índice (EUR)": _n(next((x for k, x in se.items() if k.startswith("beta frente a ^")), np.nan)),
                      "β bitcoin": _n(se.get("beta al bitcoin (Dimson)", np.nan)), "Correlación media": _n(se.get("correlación media", np.nan)),
                      "Vol. anual": _pct(se.get("volatilidad anual")), "Vol. EWMA": _pct(se.get("volatilidad EWMA anual")),
                      "Vol. GARCH": _pct(se.get("volatilidad GARCH anual")), "Vol. semanas": _pct(se.get("volatilidad con semanas anual")),
                      "Bruta": _pct(se.get("exposición bruta"), 0), "Efectivo": _pct(se.get("efectivo"), 0),
                      "Peso máx.": _pct(se.get("peso máximo"), 0), "Herfindahl": _n(se.get("Herfindahl", np.nan)),
                      "N efectivo": _n(se.get("número efectivo de valores", np.nan), 1),
                      "Días para liquidar (máx.)": _n(se.get("días para liquidar (máximo)", np.nan), 3)})
    L += [_tabla_md(pd.DataFrame(filas)) if filas else "Sin posiciones.",
          "\nSolo acciones al contado: griegas y DV01 no aplican. Días para liquidar con el 20 % del volumen medio de 60 "
          "sesiones y el capital del plan.\n"]
    for n in destacadas:
        c = con.get(n)
        if not c:
            continue
        contrib, sigma, ces = c.get("contribuciones", {}), c.get("volatilidad_ex_ante", 0), c.get("es_componentes", {})
        es = c["cola"].get("ES 97,5 histórico", np.nan)
        t = pd.DataFrame([{"Valor": f"{un.nombre(v)} ({v})", "Peso": _pct(c["pesos"][v]), "Moneda": cpre.moneda_de(v) or "?",
                           "Contribución a la volatilidad": _pct(x), "Cuota de la volatilidad": _pct(x / sigma if sigma else np.nan),
                           "Contribución al ES": _pct(ces.get(v), 2), "Cuota del ES": _pct(ces.get(v, np.nan) / es if es else np.nan),
                           "Horizonte de liquidez": f"{c.get('frtb', {}).get('horizontes', {}).get(v, '-')} días"}
                          for v, x in sorted(contrib.items(), key=lambda z: -z[1])])
        dc = c.get("dependencia_cola", {})
        par = dc.get("par_maximo")
        btc = "; ".join(f"{v} con el bitcoin del día anterior {x:.2f}" for v, x in dc.get("bitcoin_dia_anterior", {}).items()
                        if np.isfinite(x))
        L += [f"**{n}** · volatilidad ex ante {_pct(sigma)} · ratio de diversificación {c['ratio_diversificacion']:.2f} · "
              "por divisa: " + ", ".join(f"{m} {_pct(p, 0)}" for m, p in c["divisas"].items()) + "\n",
              f"Dependencia en la cola (10 %, independientes = 0,10): media de los pares {_n(dc.get('media_pares'))}"
              + (f"; la mayor, {par[0]} {par[1]:.2f}" if par else "") + (f"; {btc}" if btc else "") + ".\n",
              _tabla_md(t) + "\n"]
    nombres = [n for n in con if con[n].get("estres_hipotetico")]
    if nombres:
        esc = list(con[nombres[0]]["estres_hipotetico"])
        L += ["## 3. Estrés\n", "### Hipotético (resultado sobre el valor de la cartera)\n",
              _tabla_md(pd.DataFrame([{"Cartera": n, **{e: _pct(con[n]["estres_hipotetico"][e]["resultado"]) for e in esc}}
                                      for n in nombres])),
              "\nUn choque por valor: el específico; si no, el de bitcoin por su beta; si no, el de mercado por su beta.\n",
              "### Histórico (pesos de hoy)\n"]

        def celda(x):
            if not np.isfinite(x["resultado"]):
                return "sin datos"
            return _pct(x["resultado"]) + (" *" if x["aproximados"] else "")
        hist = list(con[nombres[0]]["estres_historico"])
        if hist:
            L += [_tabla_md(pd.DataFrame([{"Cartera": n, **{e: celda(con[n]["estres_historico"][e]) for e in hist}}
                                          for n in nombres])),
                  "\n\\* Algún valor no cotizaba y se aproxima con su beta frente a su índice local.\n"]
        L += ["### Inverso\n",
              _tabla_md(pd.DataFrame([{"Cartera": n,
                                       "Caída del mercado para perder el "
                                       f"{_pct(con[n]['estres_inverso']['pérdida objetivo'], 0)}":
                                           _pct(con[n]["estres_inverso"]["caída del mercado que la produce"]),
                                       "Multiplicador del combinado": _n(con[n]["estres_inverso"]["multiplicador del escenario combinado"]),
                                       "Peor sesión": f"{_pct(con[n]['estres_inverso'].get('peor sesión'))} "
                                                      f"({con[n]['estres_inverso'].get('fecha de la peor sesión', '-')})",
                                       "Peores 10 sesiones": f"{_pct(con[n]['estres_inverso'].get('peores 10 sesiones'))} "
                                                             f"({con[n]['estres_inverso'].get('fechas de las peores 10 sesiones', '-')})"}
                                      for n in nombres])),
              "\nPeor sesión y peores 10: los pesos de hoy sobre toda la historia de precios disponible (sin relleno).\n"]
    L += ["## Resultados realizados hasta hoy\n"]
    filas = []
    for n, c in car.items():
        r = c["resultados"]
        if not r.get("sesiones"):
            continue
        filas.append({"Cartera": n, "Sesiones": r["sesiones"], "Rentabilidad": _pct(r["rentabilidad"]),
                      "Volatilidad diaria": _pct(r["volatilidad_diaria"], 2), "Caída máxima": _pct(r["caida_maxima"]),
                      "Caída actual": f"{_pct(r['caida_actual'])} ({r['duracion_actual']} ses.)",
                      "Sharpe": _n(r["sharpe"]), "Sortino": _n(r["sortino"]), "Omega": _n(r["omega"]),
                      "Tracking error": _pct(r["tracking_error"]), "Information ratio": _n(r["information_ratio"])})
    L += [_tabla_md(pd.DataFrame(filas)) if filas else "Aún no hay sesiones cerradas.",
          f"\nRentabilidad real, después de costes. Sharpe, Sortino y Omega frente al tipo libre de riesgo; tracking error e "
          f"information ratio frente a {REFERENCIA}. Sharpe, Sortino e information ratio están anualizados (por raíz de "
          "252) y con pocas sesiones son muy inestables. Sin rentabilidad anualizada con menos de 63 sesiones ni Calmar con "
          "menos de 756.\n", "## Límites y avisos (en sombra)\n"]
    hay = False
    for n, c in car.items():
        for x in c["avisos"]:
            L.append(f"- **{n}**: {x}")
            hay = True
    if not hay:
        L.append("Sin avisos.")
    if res["notas_beta"]:
        L += ["\n## Notas\n"] + [f"- {v}: {x}" for v, x in res["notas_beta"].items()]
    origen = {n: c["origen"] for n, c in car.items() if c["origen"] != "fila del día"}
    if origen:
        L += ["- Pesos: " + "; ".join(f"{n}, {o}" for n, o in origen.items())]
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("\n".join(L) + "\n", encoding="utf-8")


def _plano(prefijo: str, d: dict) -> dict:
    return {f"{prefijo}{k}": v for k, v in d.items() if isinstance(v, (int, float, np.floating, np.integer)) and not isinstance(v, bool)}


def fila_registro_cartera(fecha: str, n: str, c: dict) -> dict:
    cl = c.get("cola", {})
    fila = {"fecha": fecha, "cartera": n, "invertido": c["invertido"], "n_valores": c["n_valores"],
            **{k: v for k, v in cl.items() if not isinstance(v, bool)},
            "cornish_fisher_monotona": cl.get("Cornish-Fisher monótona"),
            "volatilidad_ex_ante": c.get("volatilidad_ex_ante"), "ratio_diversificacion": c.get("ratio_diversificacion"),
            "vol_diaria_anual": c.get("vol_diaria_anual"), "vol_semanal_anual": c.get("vol_semanal_anual"),
            "dependencia_cola_media": c.get("dependencia_cola", {}).get("media_pares"),
            "cuota_maxima": (max(c["contribuciones"].values()) / c["volatilidad_ex_ante"]
                             if c.get("contribuciones") and c["volatilidad_ex_ante"] else np.nan),
            "cuota_maxima_es": (max(c["es_componentes"].values()) / cl["ES 97,5 histórico"]
                                if c.get("es_componentes") and cl.get("ES 97,5 histórico") else np.nan),
            **_plano("frtb: ", c.get("frtb", {})), "frtb: periodo de estrés": c.get("frtb", {}).get("periodo de estrés"),
            **_plano("subaditividad: ", c.get("subaditividad", {})),
            "subaditividad: VaR subaditivo": c.get("subaditividad", {}).get("VaR subaditivo"),
            **_plano("sensibilidad: ", c.get("sensibilidades", {})),
            **{f"estrés: {e}": x["resultado"] for e, x in c.get("estres_hipotetico", {}).items()},
            **{f"estrés histórico: {e}": x["resultado"] for e, x in c.get("estres_historico", {}).items()},
            **_plano("estrés inverso: ", c.get("estres_inverso", {})),
            "avisos": " | ".join(c.get("avisos", []))}
    return fila


def fila_registro(res: dict) -> list[dict]:
    return [fila_registro_cartera(res["fecha"], n, c) for n, c in res["carteras"].items()]


def en_sombra(args, fecha: pd.Timestamp) -> bool:
    return not getattr(args, "mostrar", False) and fecha <= pd.Timestamp(args.sombra_hasta)


def diario(args) -> None:
    car = getattr(args, "carteras", None)
    if car and Path(car, "catalogo.csv").exists() and not leer_libro(Path(car)):
        # el libro aún no tiene dos sesiones: no hay carteras que medir hoy (28/12/2026, §11)
        print(f"Aún no hay libro corto en {car}: no hay riesgo que medir hoy.")
        return
    datos = cargar(args)
    t = pd.Timestamp(args.fecha) if args.fecha else datos.local.index[-1]
    t = datos.local.index[datos.local.index <= t][-1]
    res = calcular_dia(datos.hasta(t), t, args)
    base = Path(args.carpeta) / "sombra"
    escribir_dia(res, base / f"{res['fecha']}.md", estado_validacion(Path(args.sello)))
    (base / f"{res['fecha']}.json").write_text(json.dumps(res, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
    reg = base / "registro.csv"
    nuevo = pd.DataFrame(fila_registro(res))
    if reg.exists():
        viejo = pd.read_csv(reg)
        nuevo = pd.concat([viejo[viejo["fecha"] != res["fecha"]], nuevo], ignore_index=True)
    nuevo.sort_values(["fecha", "cartera"]).to_csv(reg, index=False)
    if en_sombra(args, t):
        print(f"Informe en sombra guardado en {base / (res['fecha'] + '.md')} (no se abre hasta después del "
              f"{pd.Timestamp(args.sombra_hasta).date()}).")
    else:
        print((base / f"{res['fecha']}.md").read_text(encoding="utf-8"))


def periodo(args) -> None:
    datos = cargar(args)
    inicio, fin = pd.Timestamp(args.inicio), pd.Timestamp(args.fin)
    fechas = [f for f in datos.local.index if inicio <= f <= fin]
    if not fechas:
        raise SystemExit("No hay sesiones en ese periodo")
    print(f"Calculando {len(fechas)} sesiones de {len(datos.carteras)} carteras...")
    filas, ultimo = [], None
    for t in fechas:
        ultimo = calcular_dia(datos.hasta(t), t, args)
        filas += fila_registro(ultimo)
    serie = pd.DataFrame(filas)
    serie["fecha"] = pd.to_datetime(serie["fecha"])
    dir_ = Path(args.carpeta) / "periodo"
    dir_.mkdir(parents=True, exist_ok=True)
    serie.to_csv(dir_ / "serie.csv", index=False)
    escribir_dia(ultimo, dir_ / f"dia_{ultimo['fecha']}.md", estado_validacion(Path(args.sello)))

    # Backtesting del periodo de los ocho métodos del motor: previsión de t frente al P&L hipotético de t+1
    bt, real = [], {}
    for n, df in datos.carteras.items():
        rr = df.dropna(subset=["retorno_hipotetico"])["retorno_hipotetico"].rename("r_siguiente")
        s = serie[serie["cartera"] == n].set_index("fecha").join(rr, how="inner").dropna(subset=["r_siguiente"])
        s = s[s["invertido"] > 0]
        real[n] = s
        for m in METODOS:
            for c, k in ((0.95, "95"), (0.99, "99")):
                col = f"VaR {k} {m}"
                if col not in s or s[col].isna().all():
                    continue
                exc = (s["r_siguiente"] < -s[col]).to_numpy()
                x, esp, p = kupiec(exc, 1 - c)
                bt.append({"Cartera": n, "Método": m, "VaR": f"{k} %", "Días": len(s), "Excepciones": x,
                           "Esperadas": f"{esp:.1f}", "Kupiec (p)": _p(p), "Christoffersen (p)": _p(christoffersen(exc)),
                           "Cob. condicional (p)": _p(cobertura_condicional(exc, 1 - c))})
    _grafico_var(real, dir_ / "var_frente_a_realizado.png")
    _grafico_contribuciones(serie, ultimo, dir_ / "contribuciones.png")
    cols = {"VaR 99 histórico": "VaR 99 % histórico", "VaR 99 t de Student": "VaR 99 % t", "VaR 99 GARCH-t": "VaR 99 % GARCH-t",
            "VaR 99 HS filtrada": "VaR 99 % HS filtrada", "VaR 99 Monte Carlo": "VaR 99 % Monte Carlo",
            "ES 97,5 histórico": "ES 97,5 % histórico", "frtb: ES ajustado por liquidez": "ES 10 d con liquidez",
            "frtb: ES estresado": "ES estresado", "volatilidad_ex_ante": "Volatilidad ex ante anual",
            "sensibilidad: beta frente a los índices locales": "Beta local", "sensibilidad: Herfindahl": "Herfindahl",
            "cuota_maxima": "Mayor cuota de la volatilidad"}
    presentes = [c for c in cols if c in serie]
    medias = serie.groupby("cartera", sort=False)[presentes].mean().reset_index().rename(columns={"cartera": "Cartera"})
    for c in presentes:
        medias[c] = medias[c].map(lambda x: _n(x) if c in ("sensibilidad: beta frente a los índices locales",
                                                            "sensibilidad: Herfindahl") else _pct(x, 2))
    medias = medias.rename(columns=cols)
    est = [c for c in serie.columns if c.startswith("estrés: ") or c.startswith("estrés histórico: ")]
    peor = serie.groupby("cartera", sort=False)[est].min().reset_index().rename(columns={"cartera": "Cartera"})
    for c in est:
        peor[c] = peor[c].map(lambda x: _pct(x))
    peor.columns = [c.replace("estrés histórico: ", "hist.: ").replace("estrés: ", "") for c in peor.columns]
    n_avisos = serie.assign(con=serie["avisos"].fillna("").str.len() > 0).groupby("cartera", sort=False)["con"].sum()
    L = [f"# Motor de riesgo · {inicio.date()} a {fin.date()}\n",
         f"{len(fechas)} sesiones · {len(datos.carteras)} carteras del libro · motor {VERSION} · "
         f"{estado_validacion(Path(args.sello))}\n",
         "## 1. Riesgo medio del periodo (cuatro planos)\n", _tabla_md(medias),
         "\n## 2. Backtesting de los métodos del motor (previsión de t frente al P&L hipotético de t+1)\n",
         _tabla_md(pd.DataFrame(bt)) if bt else "Sin días con resultado.",
         "\nCon menos de 250 días es descriptivo: un mes no tiene potencia para rechazar un VaR al 99 %. El backtesting "
         "oficial (P&L real e hipotético, mesa del FRTB, PLA, por valor e historia larga) es el de backtesting_var.py.\n",
         "![VaR frente a lo realizado](var_frente_a_realizado.png)\n",
         "## 3. Peor resultado de cada estrés en el periodo\n", _tabla_md(peor),
         "\n## 4. Días con algún aviso\n",
         _tabla_md(pd.DataFrame({"Cartera": n_avisos.index, "Días con aviso": n_avisos.values.astype(int)})),
         f"\n## 5. Último día\n\nInforme completo del {ultimo['fecha']}: [dia_{ultimo['fecha']}.md](dia_{ultimo['fecha']}.md)\n",
         "![Cuota del riesgo por valor](contribuciones.png)\n"]
    (dir_ / "informe.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Informe en {dir_ / 'informe.md'}")


def _grafico_var(real: dict, ruta: Path) -> None:
    nombres = [n for n in (AGENTES, HIBRIDA) if n in real and len(real[n])]
    if not nombres:
        return
    fig, ejes = plt.subplots(len(nombres), 1, figsize=(9, 3.2 * len(nombres)), dpi=110, sharex=True, squeeze=False)
    for ax, n in zip(ejes[:, 0], nombres):
        s = real[n]
        _estilo(ax)
        ax.bar(s.index, s["r_siguiente"] * 100, color="#c8c8c8", width=0.8, label="P&L hipotético del día siguiente")
        for col, color, nom in (("VaR 99 histórico", SERIES[0], "VaR 99 % histórico"), ("VaR 99 GARCH-t", SERIES[1], "VaR 99 % GARCH-t"),
                                ("VaR 99 HS filtrada", SERIES[2], "VaR 99 % HS filtrada")):
            if col in s:
                ax.plot(s.index, -s[col] * 100, color=color, lw=2, label=nom)
        exc = s["r_siguiente"] < -s["VaR 99 histórico"]
        ax.scatter(s.index[exc], s["r_siguiente"][exc] * 100, s=60, facecolor="none", edgecolor=TINTA, lw=1.5,
                   zorder=5, label="Excepción del VaR histórico")
        ax.axhline(0, color="#bdbdbd", lw=0.8)
        ax.set_ylabel("%", color=TINTA2, fontsize=8)
        ax.set_title(n, loc="left", fontsize=10, color=TINTA)
    ejes[-1, 0].legend(frameon=False, fontsize=8, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.22), labelcolor=TINTA)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(ruta, bbox_inches="tight")
    plt.close(fig)


def _grafico_contribuciones(serie: pd.DataFrame, ultimo: dict, ruta: Path) -> None:
    filas = []
    for n in (AGENTES, HIBRIDA, REFERENCIA):
        c = ultimo["carteras"].get(n, {})
        if c.get("contribuciones") and c.get("volatilidad_ex_ante"):
            for v, x in c["contribuciones"].items():
                filas.append((n, v, x / c["volatilidad_ex_ante"]))
    if not filas:
        return
    df = pd.DataFrame(filas, columns=["cartera", "valor", "cuota"])
    carteras = list(dict.fromkeys(df["cartera"]))
    valores = df.groupby("valor")["cuota"].max().sort_values().index.tolist()
    fig, ax = plt.subplots(figsize=(8, 0.2 * len(valores) * len(carteras) + 1.4), dpi=110)
    _estilo(ax)
    ax.grid(axis="x", color="#e6e6e6")
    ax.grid(axis="y", visible=False)
    alto = 0.8 / len(carteras)
    for j, n in enumerate(carteras):
        x = df[df["cartera"] == n].set_index("valor")["cuota"].reindex(valores)
        ax.barh(np.arange(len(valores)) + j * alto, x * 100, height=alto - 0.04, color=SERIES[j % 4], label=n)
    ax.set_yticks(np.arange(len(valores)) + alto * (len(carteras) - 1) / 2, valores, fontsize=8, color=TINTA)
    ax.set_xlabel("Cuota del riesgo de la cartera (%)", fontsize=8, color=TINTA2)
    ax.set_title(f"Quién aporta el riesgo · {ultimo['fecha']}", loc="left", fontsize=10, color=TINTA)
    ax.legend(frameon=False, fontsize=8, labelcolor=TINTA, loc="lower right")
    fig.tight_layout()
    fig.savefig(ruta, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------------------

def argumentos(p: argparse.ArgumentParser) -> None:
    p.add_argument("--carteras", default="libro_carteras/resultados", help="carpeta del libro (catalogo.csv y diario_*.csv)")
    p.add_argument("--csv", help="carpeta con TICKER.csv en vez de yfinance")
    p.add_argument("--carpeta", default="motor_riesgo")
    p.add_argument("--moneda-base", default="EUR")
    p.add_argument("--indice", default="^GSPC", help="índice para rellenar valores con poca historia (como libro_carteras)")
    p.add_argument("--desde-precios", default=DESDE_ESTRES,
                   help="primer precio que se descarga: estrés histórico, periodo de estrés y estrés inverso")
    p.add_argument("--ventana", type=int, default=250)
    p.add_argument("--ventana-garch", type=int, default=1000, help="sesiones para estimar el GARCH")
    p.add_argument("--reestimar", type=int, default=63, help="filas del libro entre reestimaciones del GARCH")
    p.add_argument("--simulaciones", type=int, default=20000, help="escenarios de Monte Carlo (y la cuarta parte, de la HS filtrada a 10 días)")
    p.add_argument("--semilla", type=int, default=20270101)
    p.add_argument("--perdida-inversa", type=float, default=0.10, help="pérdida del estrés inverso")
    p.add_argument("--rf", type=float, help="tipo libre de riesgo anual (por defecto, el €STR medio de --estr)")
    p.add_argument("--estr", help="estr.csv (fecha,tipo en %) con el €STR del BCE")
    p.add_argument("--limite-es", type=float, default=0.03)
    p.add_argument("--salto-es", type=float, default=0.50)
    p.add_argument("--coste-orden", type=float, default=1.0)
    p.add_argument("--cambio", type=float, default=0.0025)
    p.add_argument("--deslizamiento", type=float, default=0.0005)
    p.add_argument("--capital", type=float, default=10000.0, help="capital de cada cartera simulada (días para liquidar)")
    p.add_argument("--sombra-hasta", default=un.FIN, help="hasta esta fecha el informe no se muestra")
    p.add_argument("--mostrar", action="store_true", help="muestra el informe aunque esté en sombra")
    p.add_argument("--sello", default="validacion_lod2/sello.json")


def main() -> None:
    ap = argparse.ArgumentParser(description="Motor de riesgo del Middle Office: los cuatro planos del riesgo de mercado")
    sub = ap.add_subparsers(dest="paso", required=True)
    d = sub.add_parser("diario", help="informe de un día")
    argumentos(d)
    d.add_argument("--fecha", help="por defecto, el último cierre")
    p = sub.add_parser("periodo", help="todas las sesiones de un periodo y su backtesting")
    argumentos(p)
    p.add_argument("--inicio", default=un.INICIO)
    p.add_argument("--fin", default=un.FIN)
    args = ap.parse_args()
    if args.moneda_base != "EUR":
        print("  aviso: el plan fija el euro como moneda base")
    args.rf, args.origen_rf = rd.resolver_rf(args, getattr(args, "inicio", None) or un.INICIO,
                                             getattr(args, "fin", None) or getattr(args, "fecha", None))
    {"diario": diario, "periodo": periodo}[args.paso](args)


if __name__ == "__main__":
    main()
