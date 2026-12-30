"""
Validación independiente (segunda línea) del motor de riesgo del Middle Office (motor_riesgo.py) y de
las piezas del libro de carteras (libro_carteras.py) y de tfg.comun.precios que usa. Sigue el esquema de un informe de validación de modelos:
alcance, pruebas, hallazgos, condiciones de uso, dictamen y sello.

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2); no programa el motor ni lo opera
Cuándo corre: antes del 27/12/2026 (dictamen y sello); --comprobar el 1/01 y el 24/02/2027 (y cada mañana, en tfg-lod2-comprobar; la LoD3 lo verifica)
Lee: todo el repositorio en solo lectura, el congelado de los modelos de referencia, precios, el libro de carteras, la copia de TradingAgents (--tradingagents)
Escribe: validacion_lod2/sello.json, validacion_lod2/informe_validacion.md

  A. Pruebas con resultado conocido: cada fórmula frente a su valor analítico o a un caso hecho a mano.
  B. Réplica independiente: una segunda implementación de cada medida, escrita de otra forma
     (estadísticos de orden, integración numérica, polinomios de Hermite, recursión EWMA, diferencias
     finitas, mínimos cuadrados, tablas de transición), sobre series simuladas; y coherencia del motor
     con un cálculo a mano del riesgo previsto en cada fila del libro (motor_riesgo.riesgo_libro).
  C. Sin anticipación: el resultado del día t es idéntico con los archivos de precios y carteras
     cortados en t, y el relleno de valores con poca historia no cambia al cortar los datos.
  D. Análisis de resultados con historia larga (desde --historico, por defecto diez años antes del inicio): VaR y
     ES de las carteras del libro largo del Back Office (las sin LLM ni calibración dentro de la muestra), frente al
     P&L hipotético: excepciones, Kupiec, Christoffersen, cobertura condicional, semáforo de Basilea y Z2 de Acerbi y
     Székely, para los cinco métodos del motor y para dos retadores que no forman parte de él, GARCH(1,1)-t del
     paquete arch y GARCH-EVT (McNeil y Frey, 2000): sirven para saber si el motor se queda corto frente a modelos
     que tratan la volatilidad cambiante y la cola por separado.
  F. Métricas de rendimiento y contrastes: cada métrica de tfg.comun.rendimiento y cada contraste de
     tfg.comun.estadistica frente a scikit-learn, statsmodels, arch, un ejemplo publicado o un cálculo a mano.
  E. Hallazgos: los de la skill de origen (wshobson/agents, commit ec7a90c), cada fórmula tal como
     está escrita frente a la del motor, y los encontrados en los scripts propios.
Dictamen: «No apto» si falla una prueba A, B, C o F; «Apto con condiciones» si la historia larga rechaza
algún método o hay limitaciones de uso; si no, «Apto». El sello guarda la huella SHA-256 de cada
archivo validado: el motor avisa en su informe si deja de coincidir.

Uso:
  python -m tfg.lod2_validacion.riesgo_y_modelos.validacion_lod2 --csv precios --carteras libro_carteras/resultados [--historico 2017-01-01]
  python -m tfg.lod2_validacion.riesgo_y_modelos.validacion_lod2 --comprobar        (el 1 de enero y el 24 de febrero: ¿siguen siendo los validados?)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import scipy
from scipy import integrate, stats

import tfg.comun.etiquetado as et
import tfg.comun.rendimiento as rd
import tfg.comun.precios as cpre
import tfg.comun.universo as un
import tfg.lod1_back_office.libro_carteras as libro_bo
import tfg.lod1_front_office.modelos_referencia as mref
import tfg.lod2_middle_office.motor_riesgo as mr
from tfg.comun.escala import a_clase_humano, CINCO
from tfg.comun.presentacion import _estilo, _tabla_md, SERIES, TINTA, TINTA2


RAIZ = Path(__file__).resolve().parents[3]          # raíz del repositorio
# Todo lo que contienen, salvo cachés de Python. Desde el 24/12/2026 el repositorio se organiza también en las carpetas
# de infraestructura que pidió Javier (máquina virtual, Trade Republic, Telegram y API): se sellan igual.
SELLADO = ("tfg", "pruebas", "maquina_virtual", "trade_republic", "n8n_telegram", "api_key")
SELLADO_RAIZ = ("pyproject.toml", "requirements.txt")
CONGELADO_MODELOS = Path("modelos_referencia/congelado")     # cortes, coeficientes y modelos: también se sellan (--congelado)
CONGELADO_HASTA = "2027-02-24"
rng = np.random.default_rng(20261221)
PRUEBAS: list[dict] = []


def prueba(id_: str, nombre: str, motor, referencia, tol: float, nota: str = "", relativa: bool = True) -> bool:
    """Registra una comparación. tol relativa a |referencia| (o absoluta si relativa=False).
    Si la referencia es booleana o texto, exige igualdad."""
    if isinstance(referencia, (bool, np.bool_, str)):
        ok = motor == referencia
    else:
        m, r = float(motor), float(referencia)
        ok = bool(np.isfinite(m) and np.isfinite(r) and abs(m - r) <= tol * (abs(r) if relativa and r != 0 else 1))
    PRUEBAS.append({"ID": id_, "Prueba": nombre, "Motor": motor, "Referencia": referencia,
                    "Tolerancia": (f"{tol:g} rel." if relativa else f"{tol:g} abs.") if not isinstance(referencia, (bool, np.bool_, str)) else "igual",
                    "Resultado": "OK" if ok else "FALLA", "Nota": nota})
    return ok


# ---------------------------------------------------------------------------
# A. Pruebas con resultado conocido
# ---------------------------------------------------------------------------

def bloque_a() -> None:
    mu, sd = 0.0005, 0.02
    n = rng.normal(mu, sd, 400_000)
    for c in (0.95, 0.99):
        prueba(f"A01-{c:g}", f"VaR histórico {c:.0%} de una normal frente al cuantil teórico", mr.var_historico(n, c),
               -(mu + stats.norm.ppf(1 - c) * sd), 0.01)
    prueba("A02", "ES histórico 97,5 % de una normal frente al teórico", mr.es_historico(n, 0.975),
           sd * stats.norm.pdf(stats.norm.ppf(0.025)) / 0.025 - mu, 0.01)
    prueba("A03", "VaR normal 99 % con μ y σ dados (signo: pérdida positiva)", mr.var_normal(mu, sd, 0.99),
           2.326347874 * sd - mu, 1e-8)
    prueba("A04", "ES normal 97,5 % de la normal estándar = φ(1,96)/0,025", mr.es_normal(0, 1, 0.975), 2.33780, 1e-5)
    cf, mono = mr.var_cornish_fisher(n, 0.99)
    prueba("A05", "Cornish-Fisher 99 % sin asimetría ni curtosis = VaR normal", cf, mr.var_normal(n.mean(), n.std(ddof=1), 0.99), 0.01)
    sk = -stats.lognorm.rvs(0.5, size=400_000, random_state=3) * 0.01 + 0.012          # cola izquierda larga
    prueba("A06", "Cornish-Fisher 95 % con cola izquierda larga frente al cuantil empírico",
           mr.var_cornish_fisher(sk, 0.95)[0], -np.quantile(sk, 0.05), 0.10, "aproximación: tolerancia del 10 %")
    prueba("A07a", "Cornish-Fisher marca monótona una normal", mono, True, 0)
    prueba("A07b", "Cornish-Fisher marca no monótona una t de Student con 3 grados de libertad",
           mr.var_cornish_fisher(stats.t.rvs(3, size=20_000, random_state=5) * 0.01, 0.99)[1], False, 0)
    prueba("A08", "EWMA de una serie de ±1 % constante: σ = 1 %, VaR 99 % = 2,326 %",
           mr.var_ewma(np.tile([0.01, -0.01], 125), 0.99), 0.02326347874, 1e-8)
    cd = rd.caidas(pd.Series([-0.10, 0.01, 0.01]))
    prueba("A09a", "Caída máxima si el primer día pierde un 10 %", cd["caida_maxima"], -0.10, 1e-12)
    cd = rd.caidas(pd.Series([0.10, -0.20, 0.05, 0.30]))
    prueba("A09b", "Caída máxima de 1 → 1,1 → 0,88 → 0,924 → 1,2012", cd["caida_maxima"], -0.20, 1e-12)
    prueba("A09c", "Duración máxima de esa caída (sesiones bajo el máximo)", cd["duracion_maxima"], 2, 0, relativa=False)
    alt = pd.Series([0.02, -0.010, 0.02, -0.012] * 5)
    prueba("A10", "Semidesviación de +2/−1/+2/−1,2 % frente al cálculo a mano", rd.semidesviacion(alt, 0.0),
           np.sqrt((0.0001 + 0.000144) / 4), 1e-12)
    z = rng.standard_normal(500)
    z = (z - z.mean()) / z.std(ddof=1)
    r = pd.Series(0.001 + 0.02 * z)
    prueba("A11", "Sharpe con media 0,1 %, σ 2 % y tipo del 2 %: (0,001 − tipo diario)/0,02·√252",
           rd.sharpe(r, 0.02), (0.001 - (1.02 ** (1 / 252) - 1)) / 0.02 * np.sqrt(252), 1e-10)
    m, s, u = 0.0005, 0.015, 0.0
    d = (m - u) / s
    omega_teorica = (s * stats.norm.pdf(d) + (m - u) * stats.norm.cdf(d)) / (s * stats.norm.pdf(d) - (m - u) * stats.norm.cdf(-d))
    prueba("A12", "Omega de una normal frente a su fórmula cerrada", rd.omega(pd.Series(rng.normal(m, s, 1_000_000)), u),
           omega_teorica, 0.01)
    cov = np.array([[0.09, 0.02, 0.01], [0.02, 0.04, 0.005], [0.01, 0.005, 0.0225]])
    w = np.array([0.5, 0.3, 0.2])
    sigma, crc = mr.contribuciones(w, cov)
    prueba("A13", "Las contribuciones de Euler suman la volatilidad", crc.sum(), sigma, 1e-12)
    prueba("A14", "Ratio de diversificación de 4 valores independientes con igual volatilidad = 2",
           mr.ratio_diversificacion(np.full(4, 0.25), np.eye(4) * 0.04), 2.0, 1e-12)
    x = rng.normal(0, 0.01, 200_000)
    prueba("A15", "Beta de y = 1,5·x + ruido", mr.beta(1.5 * x + rng.normal(0, 0.01, 200_000), x), 1.5, 0.01)
    a = 0.0004 + 0.005 * z
    rb = pd.Series(rng.normal(0, 0.01, 500))
    te, ir = rd.seguimiento(rb + a, rb)
    prueba("A16a", "Tracking error de una diferencia activa con σ 0,5 %", te, 0.005 * np.sqrt(252), 1e-10)
    prueba("A16b", "Information ratio de esa diferencia (media 0,04 %)", ir, 0.0004 / 0.005 * np.sqrt(252), 1e-10)
    total, _ = mr.estres_lineal({"A": 0.5, "B": 0.3}, {"A": -0.10}, {"A": -0.05, "B": -0.05})
    prueba("A17", "Estrés lineal hecho a mano: 0,5·(0,9·0,95 − 1) + 0,3·(0,95 − 1)", total, -0.0875, 1e-12)
    x7, _, p = mr.kupiec(np.r_[np.ones(7), np.zeros(243)].astype(bool), 0.01)
    lr = 2 * (stats.binom.logpmf(7, 250, 7 / 250) - stats.binom.logpmf(7, 250, 0.01))
    prueba("A18", "Kupiec con 7 excepciones en 250 días al 1 % frente a la razón de verosimilitud binomial",
           p, stats.chi2.sf(lr, 1), 1e-10)
    prueba("A19a", "Semáforo de Basilea: 4 excepciones → verde", mr.semaforo(np.r_[np.ones(4), np.zeros(246)]).split()[0], "verde", 0)
    prueba("A19b", "Semáforo de Basilea: 5 excepciones → ámbar", mr.semaforo(np.r_[np.ones(5), np.zeros(245)]).split()[0], "ámbar", 0)
    prueba("A19c", "Semáforo de Basilea: 10 excepciones → roja", mr.semaforo(np.r_[np.ones(10), np.zeros(240)]).split()[0], "roja", 0)
    rr = rng.normal(0, 0.01, 400_000)
    v, e = np.full_like(rr, mr.var_normal(0, 0.01, 0.975)), np.full_like(rr, mr.es_normal(0, 0.01, 0.975))
    prueba("A20a", "Z2 de Acerbi y Székely con el ES correcto ≈ 0", mr.z2_acerbi(rr, v, e), 0.0, 0.03, relativa=False)
    prueba("A20b", "Z2 con el ES infravalorado un 30 % ≈ 1 − 1/0,7", mr.z2_acerbi(rr, v, e * 0.7), 1 - 1 / 0.7, 0.03, relativa=False)
    res = rd.resultados(pd.Series(rng.normal(0.001, 0.02, 19)), None, 0.0)
    prueba("A21", "Con 19 sesiones no se anualiza la rentabilidad ni hay Calmar",
           bool(np.isnan(res["rentabilidad_anualizada"]) and np.isnan(res["calmar"])), True, 0)
    eur = pd.DataFrame({"A": [10.0, 11.0], "B": [20.0, 18.0]}, index=pd.to_datetime(["2027-01-04", "2027-01-05"]))
    df = pd.DataFrame({"pesos": [json.dumps({"A": 0.5, "B": 0.4})]}, index=pd.to_datetime(["2027-01-04"]))
    w2, _ = mr.pesos_en(df, pd.Timestamp("2027-01-05"), eur)
    prueba("A22", "Pesos movidos por los precios: A 0,5·1,1/(0,1 + 0,55 + 0,36)", w2["A"], 0.55 / 1.01, 1e-12)
    prueba("A23", "Moneda de un par de criptomonedas (BTC-JPY)", cpre.moneda_de("BTC-JPY"), "JPY", 0)
    m = rng.normal(0, 0.01, 20_000)
    tarde = np.r_[0, m[:-1]] + rng.normal(0, 0.015, 20_000)
    prueba("A24a", "Beta de Dimson cuando el valor reacciona al día siguiente (verdadera 1)", mr.beta_dimson(tarde, m, 1), 1.0, 0.05)
    prueba("A24b", "Beta de Dimson cuando reacciona el mismo día (verdadera 1,2)",
           mr.beta_dimson(1.2 * m + rng.normal(0, 0.01, 20_000), m, 1), 1.2, 0.05)
    x, y = rng.normal(size=200_000), rng.normal(size=200_000)
    prueba("A25a", "Dependencia en la cola al 10 % de dos series independientes = 0,10", mr.dependencia_cola(x, y), 0.10, 0.01,
           relativa=False)
    prueba("A25b", "Dependencia en la cola de una serie consigo misma = 1", mr.dependencia_cola(x, x), 1.0, 1e-12)
    prueba("A26a", "Volatilidad con semanas = volatilidad diaria si los días son independientes",
           mr.vol_semanal(rng.normal(0, 0.01, 250_000)), 0.01 * np.sqrt(252), 0.02)
    a_, b_ = rng.normal(0, 0.01, 250_001), rng.normal(0, 0.01, 250_001)
    cartera = 0.5 * a_[1:] + 0.5 * (0.8 * a_[:-1] + 0.6 * b_[1:])          # el segundo reacciona un día tarde
    prueba("A26b", "Con un valor que reacciona un día tarde, la volatilidad con semanas supera a la diaria",
           bool(mr.vol_semanal(cartera) > 1.10 * np.std(cartera, ddof=1) * np.sqrt(252)), True, 0)
    # Costes de libro_carteras.simular: 1 € por orden + (0,05 % + 0,25 %) del volumen fuera del euro
    idx = pd.bdate_range("2027-01-04", periods=40)
    pr = pd.DataFrame({"AMD": 100 * np.cumprod(1 + rng.normal(0, 0.01, 40)), "NVDA": 50 * np.cumprod(1 + rng.normal(0, 0.01, 40))},
                      index=idx)
    u = cpre.Universo(pr)
    sim = libro_bo.simular(u, lambda t: {"AMD": 0.5, "NVDA": 0.5}, idx[25:30], {idx[25]},
                     SimpleNamespace(coste_orden=1.0, capital=10000.0, ventana_var=20, cambio=0.0025, deslizamiento=0.0005))
    prueba("A29", "Coste del primer día de una cartera 50/50 en dólares: 2 órdenes × 1 €/10.000 + 100 % × 0,30 %",
           float(sim["coste"].iloc[0]), 2 / 10000 + 1.0 * 0.003, 1e-12)
    import tfg.lod2_middle_office.costes_liquidez as cl

    def mercado(s_, sd, dias=600, pasos=390):
        lp = np.cumsum(rng.normal(0, sd / np.sqrt(pasos), dias * pasos)).reshape(dias, pasos)
        obs = np.exp(lp) * (1 + rng.choice([-1, 1], (dias, pasos)) * s_ / 2)
        return pd.Series(obs.max(1)), pd.Series(obs.min(1)), pd.Series(obs[:, -1])
    hh, ll, cc = mercado(0.01, 0.01)
    for nombre, est in (("Roll", cl.roll(cc)), ("Corwin-Schultz", cl.corwin_schultz(hh, ll, cc)), ("Abdi-Ranaldo", cl.abdi_ranaldo(hh, ll, cc))):
        prueba(f"A30-{nombre}", f"Diferencial de {nombre} con horquilla del 1 % y volatilidad diaria del 1 % (±25 %)", est, 0.01, 0.25)
    hh, ll, cc = mercado(0.0004, 0.02)
    prueba("A31", "Limitación conocida: con horquilla real del 0,04 % y volatilidad del 2 % (un valor grande), Corwin-Schultz "
           "da más de 10 veces la horquilla", bool(cl.corwin_schultz(hh, ll, cc) > 0.004), True, 0,
           "por eso costes_liquidez.py usa horquillas cotizadas; Abdi-Ranaldo, en ese caso, oscila entre 0 y 0,6 %")
    prueba("A32", "Impacto por la raíz cuadrada: σ 2 %, orden del 1 % del volumen → 0,2 %", cl.impacto(0.02, 1e4, 1e6), 0.002, 1e-12)
    prueba("A33", "Diario humano en la escala del Portfolio Manager: Buy, Overweight, Hold, Underweight y Sell dan las "
           "mismas clases que las decisiones de los agentes",
           bool(all(a_clase_humano(w.title()) == c for w, c in CINCO.items())), True, 0,
           "antes Overweight y Underweight se perdían y Buy o Sell valían B o S (escala de Investing)")
    for c in (0.99, 0.975):
        nu = 5
        prueba(f"A27-{c:g}", f"ES {c:.1%} de una t de Student tipificada (ν = 5) frente a integración numérica",
               var_es_t(0.0, 1.0, nu, c)[1],
               -integrate.quad(lambda p: stats.t.ppf(p, nu) * np.sqrt((nu - 2) / nu), 0, 1 - c)[0] / (1 - c), 1e-7)
    g = _garch_t(6000, 99)
    mu_, sig_, nu_ = garch_t_prevision(g[:-1])
    prueba("A28", "GARCH(1,1)-t: la previsión de σ de un GARCH simulado se acerca a la verdadera (±15 %)",
           sig_, np.sqrt(4e-6 + 0.08 * (g[-2] - 0.0003) ** 2 + 0.90 * _var_garch(g[:-1])), 0.15,
           "estimación con 6.000 sesiones")


# ---------------------------------------------------------------------------
# B. Réplica independiente
# ---------------------------------------------------------------------------

def _garch_t(n: int, semilla: int) -> np.ndarray:
    g = np.random.default_rng(semilla)
    h, e = np.empty(n), np.empty(n)
    h[0], e[0] = 2e-4, 0.0
    for t in range(1, n):
        h[t] = 4e-6 + 0.08 * e[t - 1] ** 2 + 0.90 * h[t - 1]
        e[t] = np.sqrt(h[t]) * g.standard_t(5) / np.sqrt(5 / 3)
    return e + 0.0003


def _var_garch(e: np.ndarray) -> float:
    """Varianza condicional verdadera del último día del proceso simulado por _garch_t."""
    h, x = 2e-4, e - 0.0003
    for t in range(1, len(x)):
        h = 4e-6 + 0.08 * x[t - 1] ** 2 + 0.90 * h
    return h


def var_es_t(mu: float, sd: float, nu: float, c: float) -> tuple[float, float]:
    """VaR y ES (pérdidas en positivo) con innovaciones t de Student tipificadas (varianza 1)."""
    k = np.sqrt((nu - 2) / nu)
    tq = stats.t.ppf(1 - c, nu)
    es_z = k * (nu + tq ** 2) / (nu - 1) * stats.t.pdf(tq, nu) / (1 - c)
    return float(-(mu + sd * tq * k)), float(sd * es_z - mu)


def garch_t_prevision(h: np.ndarray) -> tuple[float, float, float]:
    """Modelo retador: GARCH(1,1) con media constante e innovaciones t, ajustado por máxima
    verosimilitud (paquete arch) a la ventana; devuelve μ, σ y ν de la previsión a un día."""
    try:
        from arch import arch_model
    except ImportError:
        return np.nan, np.nan, np.nan
    try:
        res = arch_model(np.asarray(h) * 100, mean="Constant", vol="GARCH", p=1, q=1, dist="t").fit(
            disp="off", show_warning=False)
        f = res.forecast(horizon=1, reindex=False)
        return (float(f.mean.values[-1, 0]) / 100, float(np.sqrt(f.variance.values[-1, 0])) / 100,
                float(res.params["nu"]))
    except Exception:
        return np.nan, np.nan, np.nan


def _cuantil_weibull(x: np.ndarray, p: float) -> float:
    s = np.sort(x)
    pos = p * (len(s) + 1)
    if pos <= 1:
        return s[0]
    if pos >= len(s):
        return s[-1]
    k = int(np.floor(pos))
    return s[k - 1] + (pos - k) * (s[k] - s[k - 1])


def _hermite_cf(z, s, k):
    from numpy.polynomial import hermite_e as H
    he = [H.hermeval(z, [0] * i + [1]) for i in range(4)]     # He0..He3
    return he[1] + he[2] * s / 6 + he[3] * k / 24 - (2 * he[3] + he[1]) * s ** 2 / 36


def bloque_b(datos: mr.Datos | None) -> None:
    for i, sem in enumerate((11, 12, 13)):
        h = _garch_t(250, sem)
        for c in (0.95, 0.99):
            prueba(f"B01-{i}-{c:g}", f"VaR histórico {c:.0%}: estadístico de orden interpolado (serie {i + 1})",
                   mr.var_historico(h, c), -_cuantil_weibull(h, 1 - c), 1e-12)
        q = _cuantil_weibull(h, 0.025)
        cola = sorted(x for x in h if x <= q)
        prueba(f"B02-{i}", f"ES histórico 97,5 %: media de las peores ordenadas (serie {i + 1})",
               mr.es_historico(h, 0.975), -sum(cola) / len(cola), 1e-12)
        s_, k_ = stats.skew(h, bias=False), stats.kurtosis(h, bias=False)
        zcf = _hermite_cf(stats.norm.ppf(0.01), s_, k_)
        prueba(f"B04-{i}", f"Cornish-Fisher 99 % con polinomios de Hermite (serie {i + 1})",
               mr.var_cornish_fisher(h, 0.99)[0], -(h.mean() + zcf * h.std(ddof=1)), 1e-12)
        var_ = h[0] ** 2
        for x in h[1:]:
            var_ = 0.94 * var_ + 0.06 * x ** 2
        prueba(f"B05-{i}", f"σ EWMA: recursión frente a pesos normalizados (serie {i + 1})", mr.sigma_ewma(h),
               np.sqrt(var_), 1e-3, "la recursión arrastra el arranque: diferencia de orden 0,94^250")
        r = pd.Series(h)
        valor, pico, peor = 1.0, 1.0, 0.0
        for x in h:
            valor *= 1 + x
            pico = max(pico, valor)
            peor = min(peor, valor / pico - 1)
        prueba(f"B06-{i}", f"Caída máxima con un bucle (serie {i + 1})", rd.caidas(r)["caida_maxima"], peor, 1e-12)
        u = 0.0001
        prueba(f"B07-{i}", f"Sortino con un bucle (serie {i + 1})", rd.sortino(r, (1 + u) ** 252 - 1),
               (r.mean() - u) / np.sqrt(sum(min(x - u, 0) ** 2 for x in h) / len(h)) * np.sqrt(252), 1e-9)
        prueba(f"B08-{i}", f"Omega con un bucle de ganancias y pérdidas sobre el umbral (serie {i + 1})",
               rd.omega(r, u), sum(max(x - u, 0) for x in h) / sum(max(u - x, 0) for x in h), 1e-12)
    prueba("B03", "ES normal 97,5 % por integración numérica del cuantil",
           mr.es_normal(0.0004, 0.018, 0.975),
           -integrate.quad(lambda p: stats.norm.ppf(p, 0.0004, 0.018), 0, 0.025)[0] / 0.025, 1e-8)
    X = np.column_stack([_garch_t(500, s) for s in (21, 22, 23, 24)]) @ np.array(
        [[1, 0.3, 0.2, 0.1], [0, 1, 0.4, 0.2], [0, 0, 1, 0.3], [0, 0, 0, 1]])
    cov, w = np.cov(X.T, ddof=1) * 252, np.array([0.4, 0.3, 0.2, 0.1])
    sigma, crc = mr.contribuciones(w, cov)
    eps = 1e-6
    fd = [(np.sqrt((w + eps * e) @ cov @ (w + eps * e)) - np.sqrt((w - eps * e) @ cov @ (w - eps * e))) / (2 * eps)
          for e in np.eye(4)]
    prueba("B09", "Contribución de Euler del primer valor por diferencias finitas", crc[0], w[0] * fd[0], 1e-6)
    y = X[:, 0] * 1.2 + X[:, 1] * 0.1
    coef = np.linalg.lstsq(np.column_stack([np.ones(len(y)), X[:, 0]]), y, rcond=None)[0][1]
    prueba("B10", "Beta por mínimos cuadrados con constante", mr.beta(y, X[:, 0]), coef, 1e-10)
    exc = (rng.random(1000) < 0.03) | np.r_[np.zeros(500, bool), np.repeat([True, True, False, False], 125)]
    tab = pd.crosstab(pd.Series(exc[:-1].astype(int), name="a"), pd.Series(exc[1:].astype(int), name="b"))
    n00, n01, n10, n11 = tab.loc[0, 0], tab.loc[0, 1], tab.loc[1, 0], tab.loc[1, 1]
    p01, p11, p = n01 / (n00 + n01), n11 / (n10 + n11), (n01 + n11) / tab.values.sum()
    lr = -2 * ((n00 + n10) * np.log(1 - p) + (n01 + n11) * np.log(p) - n00 * np.log(1 - p01) - n01 * np.log(p01)
               - n10 * np.log(1 - p11) - n11 * np.log(p11))
    prueba("B11", "Christoffersen con tabla de transiciones", mr.christoffersen(exc), stats.chi2.sf(lr, 1), 1e-10)
    m = rng.normal(0, 0.01, 1000)
    yv = 0.4 * m + 0.7 * np.r_[0, m[:-1]] + rng.normal(0, 0.01, 1000)
    X = np.column_stack([np.ones(999), m[1:], m[:-1]])
    coef = np.linalg.solve(X.T @ X, X.T @ yv[1:])
    prueba("B14", "Beta de Dimson por ecuaciones normales", mr.beta_dimson(yv, m, 1), coef[1] + coef[2], 1e-10)
    xa, ya = _garch_t(1000, 41), _garch_t(1000, 42) + 0.5 * _garch_t(1000, 41)
    qa, qb = np.quantile(xa, 0.10), np.quantile(ya, 0.10)
    cuenta = [1 if (xa[i] <= qa and ya[i] <= qb) else 0 for i in range(1000)]
    prueba("B15", "Dependencia en la cola con un bucle", mr.dependencia_cola(xa, ya), sum(cuenta) / sum(x <= qa for x in xa), 1e-12)
    rr = pd.Series(_garch_t(300, 31))
    prueba("B12", "Sharpe del motor = Sharpe de libro_carteras.metricas (misma convención del tipo diario)",
           rd.sharpe(rr, 0.02), libro_bo.metricas(pd.DataFrame({"retorno": rr, "invertido": 1.0, "ordenes": 0, "coste": 0.0}), 0.02)["Sharpe"], 1e-12)
    if datos is None:
        return
    # B13: el riesgo previsto de cada fila del libro lo calcula solo el motor (riesgo_libro, desde el 22/12/2026);
    # aquí se recalcula sin sus funciones: estadísticos de orden a mano y recursión EWMA explícita.
    universo = cpre.Universo(datos.eur, datos.indice)
    z99, z975 = stats.norm.ppf(0.99), stats.norm.ppf(0.975)

    def orden(h, p):                              # cuantil en la posición p·(n+1), interpolado a mano
        x = np.sort(h)
        pos = p * (len(x) + 1) - 1
        i = int(np.clip(np.floor(pos), 0, len(x) - 1))
        j = min(i + 1, len(x) - 1)
        return x[i] + (pos - np.floor(pos)) * (x[j] - x[i]) if 0 <= pos <= len(x) - 1 else x[0 if pos < 0 else -1]

    def ewma(h):
        v, wsum = 0.0, 0.0
        for k, x in enumerate(h[::-1]):           # del día más reciente hacia atrás
            v += 0.06 * 0.94 ** k * x * x
            wsum += 0.06 * 0.94 ** k
        return np.sqrt(v / wsum)
    def t_a_mano(h):                              # ν por un bucle sobre la malla con scipy y VaR/ES de la t tipificada
        mejor, ll_m = None, -np.inf
        for nu in mr.NU_MALLA:
            ll = stats.t.logpdf(h, nu, loc=h.mean(), scale=h.std(ddof=1) * np.sqrt((nu - 2) / nu)).sum()
            if ll > ll_m:
                mejor, ll_m = nu, ll
        return h.mean(), h.std(ddof=1), mejor

    def garch_a_mano(hg, prm):                    # filtro GARCH con un bucle, con los parámetros que estimó el motor
        x = hg * 100 - prm["mu"]
        v0 = np.mean(x ** 2)
        s2, ant_e, ant_s = [], v0, v0
        for e in x:
            ant_s = prm["omega"] + prm["alfa"] * ant_e + prm["beta"] * ant_s
            s2.append(ant_s)
            ant_e = e ** 2
        return prm["mu"] / 100, np.sqrt(prm["omega"] + prm["alfa"] * x[-1] ** 2 + prm["beta"] * s2[-1]) / 100, prm["nu"]

    def fhs_a_mano(X, w):                         # residuos EWMA por valor con un bucle y escenarios reescalados
        v = np.mean(X ** 2, axis=0)
        z = []
        for fila in X:
            z.append(np.divide(fila, np.sqrt(v), out=np.zeros_like(fila), where=v > 0))
            v = 0.94 * v + 0.06 * fila ** 2
        return np.array(z) * np.sqrt(v) @ w
    peor, filas = {}, 0
    for n, df in datos.carteras.items():
        libro = df[[c for c in df.columns if c not in mr.COLUMNAS_LIBRO]]
        mot = mr.riesgo_libro(universo, libro, 250, 1000, 63)
        prm, edad = None, 63
        for t, fila in libro.iterrows():
            w = json.loads(fila["pesos"])
            nombres = [v for v in w if v in universo.rets and w[v] > 0]
            if not nombres or t not in universo.pos:
                continue
            i = universo.pos[t]
            wv = np.array([w[v] for v in nombres])
            X = universo.rets_riesgo.iloc[max(0, i - 249):i + 1][nombres].fillna(0.0).to_numpy()
            h = X @ wv
            hg = universo.rets_riesgo.iloc[max(0, i - 999):i + 1][nombres].fillna(0.0).to_numpy() @ wv
            if edad >= 63:                         # mismo calendario de reestimación que riesgo_libro
                prm, edad = mr.ajustar_garch_t(hg), 0
            edad += 1
            q975 = orden(h, 0.025)
            sd = ewma(h)
            mu_t, sd_t, nu_t = t_a_mano(h)
            fh = fhs_a_mano(X, wv)
            qf = orden(fh, 0.025)
            calc = {"var95": -orden(h, 0.05), "var975": -q975, "var99": -orden(h, 0.01),
                    "es975": -np.mean([x for x in h if x <= q975]),
                    "var95_ewma": stats.norm.ppf(0.95) * sd, "var975_ewma": z975 * sd, "var99_ewma": z99 * sd,
                    "es975_ewma": sd * stats.norm.pdf(z975) / 0.025,
                    "var95_fhs": -orden(fh, 0.05), "var975_fhs": -qf, "var99_fhs": -orden(fh, 0.01),
                    "es975_fhs": -np.mean([x for x in fh if x <= qf])}
            for c, k in ((0.95, "95"), (0.975, "975"), (0.99, "99")):
                calc[f"var{k}_t"] = var_es_t(mu_t, sd_t, nu_t, c)[0]
            calc["es975_t"] = var_es_t(mu_t, sd_t, nu_t, 0.975)[1]
            if prm:
                mg, sg, ng = garch_a_mano(hg, prm)
                for c, k in ((0.95, "95"), (0.975, "975"), (0.99, "99")):
                    calc[f"var{k}_garch"] = var_es_t(mg, sg, ng, c)[0]
                calc["es975_garch"] = var_es_t(mg, sg, ng, 0.975)[1]
            for k, v in calc.items():
                dif = abs(v - mot.loc[t, k]) / max(abs(v), 1e-12) if k.endswith("_garch") else abs(v - mot.loc[t, k])
                if dif > peor.get(k, (0, None))[0]:
                    peor[k] = (dif, f"{n}, {t.date()}")
            filas += 1
    for k in mr.COLUMNAS_LIBRO:
        d, donde = peor.get(k, (0.0, "-"))
        prueba(f"B13-{k}", f"Riesgo por fila del libro (motor_riesgo.riesgo_libro) frente a un cálculo a mano, columna {k} "
               f"({filas} filas; mayor diferencia: {donde or '-'})", d, 0.0, 1e-8 if k.endswith("_garch") else 1e-9,
               "GARCH: diferencia relativa; mismos parámetros, filtro con un bucle" if k.endswith("_garch") else "",
               relativa=False)


# ---------------------------------------------------------------------------
# A y B de la versión 2.0 del motor: los cuatro planos para todas las carteras (22/12/2026)
# ---------------------------------------------------------------------------

def bloque_a2() -> None:
    """Pruebas con resultado conocido de las fórmulas nuevas."""
    t4 = stats.t.rvs(4, size=200_000, random_state=7) * 0.01
    mu, esc, nu = mr.ajustar_t(t4)
    prueba("A41", "t de Student: los grados de libertad de una muestra con ν = 4 (malla de la verosimilitud perfilada)",
           nu, 4.0, 0.13, "la malla va de 0,5 en 0,5 hasta 10")
    prueba("A42", "VaR 99 % de una t con ν = 5, posición 0 y escala 1 = −t⁻¹(0,01; 5)", mr.var_t(0.0, 1.0, 5.0, 0.99),
           -stats.t.ppf(0.01, 5), 1e-12)
    prueba("A43", "ES 97,5 % de una t (ν = 5, escala 0,01) frente a integración numérica del cuantil",
           mr.es_t(0.0, 0.01, 5.0, 0.975), -integrate.quad(lambda p: stats.t.ppf(p, 5) * 0.01, 0, 0.025)[0] / 0.025, 1e-7)
    prueba("A44", "VaR GARCH-t: con σ = 1 % y ν = 6, escala de la t = σ·√(4/6)",
           mr.var_garch_t(0.0, 0.01, 6.0, 0.99), -stats.t.ppf(0.01, 6) * 0.01 * np.sqrt(4 / 6), 1e-12)
    g = np.random.default_rng(5)
    Xn = g.normal(0, 0.01, (100_000, 2))
    wv = np.array([0.6, 0.4])
    s2_hoy = mr.residuos_ewma(Xn, 0.999)[1]
    prueba("A45", "Simulación histórica filtrada de normales independientes (λ = 0,999) ≈ VaR normal 99 % con la volatilidad "
           "de hoy", mr.var_es_fhs(Xn, wv, 0.99, 0.999)[0], 2.326347874 * np.sqrt((wv ** 2 * s2_hoy).sum()), 0.02,
           "con λ = 0,94 la σ de cada día se estima con unas 30 sesiones y los residuos tienen algo más de cola (≈ +3 %)")
    Xm = g.normal(0, 0.01, (250, 3))
    w3 = np.array([0.5, 0.3, 0.2])
    sd = np.sqrt(w3 @ mr.covarianza_ewma(Xm) @ w3)
    mc = mr.montecarlo_t(Xm, w3, 200.0, 400_000, np.random.default_rng(2))
    prueba("A46", "Monte Carlo con ν = 200 ≈ VaR normal 99 % con la covarianza EWMA", mr.var_historico(mc, 0.99),
           2.326347874 * sd, 0.02)
    Xc = np.column_stack([_garch_t(500, s) for s in (61, 62, 63)])
    prueba("A47", "Las contribuciones de Euler al ES suman el ES histórico", mr.es_componentes(Xc, w3).sum(),
           mr.es_historico(Xc @ w3, 0.975), 1e-12)
    # Contraejemplo clásico: dos bonos que impagan con probabilidad 0,6 % cada uno, en escenarios distintos
    B = np.zeros((10_000, 2))
    B[:60, 0], B[60:120, 1] = -1.0, -1.0
    sa = mr.subaditividad(B, np.array([0.5, 0.5]))
    prueba("A48a", "VaR 99 % no subaditivo con dos impagos del 0,6 % (cada uno, VaR 0; juntos, 1,2 %)", sa["VaR subaditivo"], False, 0)
    prueba("A48b", "El ES 97,5 % sí es subaditivo en ese mismo caso", sa["ES subaditivo"], True, 0)
    prueba("A49", "ES ajustado por liquidez (MAR33.4) hecho a mano: √(a² + b²·(20−10)/10 + c²·(40−20)/10)",
           mr.es_cascada({10: 0.05, 20: 0.03, 40: 0.02}), np.sqrt(0.05 ** 2 + 0.03 ** 2 + 0.02 ** 2 * 2), 1e-12)
    X10 = g.normal(0, 0.03, (241, 2))
    w2 = np.array([0.7, 0.3])
    prueba("A50", "ES con liquidez de una grande y una pequeña: √(ES(cartera)² + ES(pequeña sola)²)",
           mr.es_ajustado_liquidez(X10, w2, [10, 20]),
           np.sqrt(mr.es_historico(X10 @ w2, 0.975) ** 2 + mr.es_historico(X10[:, 1] * 0.3, 0.975) ** 2), 1e-12)
    r = np.array([0.01, -0.02, 0.03] + [0.0] * 8)
    prueba("A51", "Rentabilidad a 10 sesiones solapadas: (1,01)(0,98)(1,03) − 1", mr.rentabilidades_horizonte(r[:, None])[0, 0],
           1.01 * 0.98 * 1.03 - 1, 1e-12)
    serie = g.normal(0, 0.01, 2000)
    serie[1200:1260] -= 0.03
    p10_ = mr.rentabilidades_horizonte(serie[:, None])[:, 0]
    i, _ = mr.peor_ventana(p10_, 241)
    peor_dia = int(np.argmin(p10_))
    prueba("A52", "Búsqueda del periodo de estrés: la peor ventana contiene la peor rentabilidad a 10 días, que cae en la crisis "
           "simulada", bool(i <= peor_dia < i + 241 and 1190 <= peor_dia <= 1260), True, 0)
    c = mr.concentracion(np.array([0.5, 0.3, 0.2]))
    prueba("A53a", "Herfindahl de 50/30/20 = 0,38", c["Herfindahl"], 0.38, 1e-12)
    prueba("A53b", "Número efectivo de valores de 50/30/20 = 1/0,38", c["número efectivo de valores"], 1 / 0.38, 1e-12)
    prueba("A53c", "Herfindahl de una cartera invertida a medias en 4 valores iguales = 1/4",
           mr.concentracion(np.full(4, 0.125))["Herfindahl"], 0.25, 1e-12)
    prueba("A54", "Días para liquidar 100.000 € con 1 M€ de volumen medio y el 20 % de participación = 0,5",
           mr.dias_liquidacion(1e5, 1e6), 0.5, 1e-12)
    prueba("A55a", "Estrés inverso: con beta 1,25, perder un 10 % exige que el mercado caiga un 8 %",
           mr.caida_mercado_inversa(1.25, 0.10), -0.08, 1e-12)
    prueba("A55b", "Estrés inverso: con beta 0,05 haría falta una caída de más del 100 % (no se alcanza)",
           bool(np.isnan(mr.caida_mercado_inversa(0.05, 0.10))), True, 0)
    prueba("A55c", "Multiplicador inverso de un escenario lineal que pierde un 4 %: 2,5 veces",
           mr.multiplicador_inverso(lambda s: -0.04 * s, 0.10), 2.5, 1e-5)
    # Cobertura condicional: razón de verosimilitud a mano (binomial + transiciones)
    exc = np.r_[np.zeros(200, bool), np.ones(4, bool), np.zeros(46, bool)]
    x, t = int(exc.sum()), len(exc)
    lr_pof = 2 * (stats.binom.logpmf(x, t, x / t) - stats.binom.logpmf(x, t, 0.01))
    pares = list(zip(exc[:-1].astype(int), exc[1:].astype(int)))
    n00, n01, n10, n11 = (pares.count(k) for k in ((0, 0), (0, 1), (1, 0), (1, 1)))
    p01, p11, p_ = n01 / (n00 + n01), n11 / (n10 + n11), (n01 + n11) / len(pares)
    lr_ind = -2 * ((n00 + n10) * np.log(1 - p_) + (n01 + n11) * np.log(p_) - n00 * np.log(1 - p01) - n01 * np.log(p01)
                   - n10 * np.log(1 - p11) - n11 * np.log(p11))
    prueba("A56", "Cobertura condicional de Christoffersen: LR_pof + LR_ind frente a una χ² con 2 grados de libertad",
           mr.cobertura_condicional(exc, 0.01), stats.chi2.sf(lr_pof + lr_ind, 2), 1e-10)
    m12 = mr.backtesting_mesa(np.r_[np.ones(30), np.zeros(220)], np.r_[np.ones(12), np.zeros(238)])
    m13 = mr.backtesting_mesa(np.r_[np.ones(30), np.zeros(220)], np.r_[np.ones(13), np.zeros(237)])
    m31 = mr.backtesting_mesa(np.r_[np.ones(31), np.zeros(219)], np.r_[np.ones(12), np.zeros(238)])
    prueba("A57a", "Mesa del FRTB: 12 excepciones al 99 % y 30 al 97,5 % → apta", m12["estado"], "apta", 0)
    prueba("A57b", "Mesa del FRTB: 13 excepciones al 99 % → no apta", m13["estado"], "no apta", 0)
    prueba("A57c", "Mesa del FRTB: 31 excepciones al 97,5 % → no apta", m31["estado"], "no apta", 0)
    h = g.normal(0, 0.01, 300)
    prueba("A58a", "PLA: P&L teórico igual al hipotético → zona verde", mr.pla(h, h)["zona"], "verde", 0)
    prueba("A58b", "PLA: P&L teórico con el signo cambiado → zona roja", mr.pla(-h, h)["zona"], "roja", 0)
    casos = [((0.75, 0.05), "ámbar"), ((0.85, 0.10), "ámbar"), ((0.80, 0.09), "verde"), ((0.69, 0.05), "roja"),
             ((0.95, 0.121), "roja")]
    prueba("A58c", "PLA: umbrales de las zonas (ρ 0,75 → ámbar; KS 0,10 → ámbar; 0,80 y 0,09 → verde; ρ 0,69 → roja; "
           "KS 0,121 → roja)", bool(all(mr.zona_pla(*x) == z for x, z in casos)), True, 0)


def bloque_a3() -> None:
    """Contabilidad del libro: una sola regla de costes para todas las carteras."""
    g = np.random.default_rng(17)
    idx = pd.bdate_range("2027-01-04", periods=30)
    pr = pd.DataFrame({v: 100 * np.cumprod(1 + g.normal(0, 0.02, 30)) for v in ("AMD", "NVDA", "3350.T")}, index=idx)
    u = cpre.Universo(pr)
    a = SimpleNamespace(coste_orden=1.0, capital=10000.0, cambio=0.0025, deslizamiento=0.0005)
    sim = libro_bo.simular(u, lambda t: {v: 1 / 3 for v in pr}, idx, set(), a)
    c = 3 * 1.0 / 10000 + 0.0005 + 0.0025
    valor = (pr / pr.iloc[0]).mean(axis=1) * (1 - c)
    cerrada = pd.concat([pd.Series([1.0], index=[idx[0]]), valor.iloc[1:]]).pct_change().dropna()
    r = sim.dropna(subset=["retorno"]).set_index("fecha_resultado")["retorno"]
    prueba("A59", "1/N comprar y mantener del libro = media de P_t/P_0 por (1 − coste de entrada), la fórmula cerrada",
           float((r - cerrada.reindex(r.index)).abs().max()), 0.0, 1e-14, relativa=False)
    prueba("A60", "Coste multiplicativo: rentabilidad real = (1 − coste)·(1 + hipotética) − 1 en la primera fila",
           float(sim["retorno"].iloc[0]), (1 - float(sim["coste"].iloc[0])) * (1 + float(sim["retorno_hipotetico"].iloc[0])) - 1, 1e-14)
    prueba("A61", "La última fila del libro es la posición de hoy, con el resultado pendiente",
           bool(pd.isna(sim["fecha_resultado"].iloc[-1]) and pd.isna(sim["retorno"].iloc[-1])), True, 0)


def bloque_b2() -> None:
    """Réplica independiente de las fórmulas nuevas."""
    x = _garch_t(1500, 71)
    p = mr.ajustar_garch_t(x)
    try:
        from arch import arch_model
        res = arch_model(x * 100, mean="Constant", vol="GARCH", p=1, q=1, dist="t").fit(disp="off", show_warning=False)
        sig_arch = float(np.sqrt(res.forecast(horizon=1, reindex=False).variance.values[-1, 0])) / 100
        pers_arch = float(res.params["alpha[1]"] + res.params["beta[1]"])
    except ImportError:
        sig_arch, pers_arch = np.nan, np.nan
    prueba("B17a", "GARCH-t propio del motor frente al paquete arch: σ de mañana (±3 %)", mr.prevision_garch(x, p)[1], sig_arch, 0.03)
    prueba("B17b", "GARCH-t propio frente a arch: persistencia α + β (±0,02)", p["persistencia"], pers_arch, 0.02, relativa=False)
    X = np.column_stack([_garch_t(300, s) for s in (81, 82)])
    z, s2 = mr.residuos_ewma(X)
    v = np.mean(X ** 2, axis=0)
    zz = np.empty_like(X)
    for i in range(len(X)):
        zz[i] = X[i] / np.sqrt(v)
        v = 0.94 * v + 0.06 * X[i] ** 2
    prueba("B18a", "Residuos EWMA de la simulación filtrada con un bucle", float(np.abs(z - zz).max()), 0.0, 1e-12, relativa=False)
    prueba("B18b", "Varianza de mañana de la simulación filtrada con un bucle", float(np.abs(s2 - v).max()), 0.0, 1e-15, relativa=False)
    h = _garch_t(250, 91)
    mejor, ll_mejor = None, -np.inf
    for nu in mr.NU_MALLA:
        esc = h.std(ddof=1) * np.sqrt((nu - 2) / nu)
        ll = stats.t.logpdf(h, nu, loc=h.mean(), scale=esc).sum()
        if ll > ll_mejor:
            mejor, ll_mejor = nu, ll
    prueba("B19", "Grados de libertad de la t: bucle sobre la malla con scipy.stats.t.logpdf", mr.ajustar_t(h)[2], mejor, 0)
    a, b = _garch_t(300, 92), _garch_t(300, 93) * 0.5 + _garch_t(300, 92) * 0.8
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    rho = np.corrcoef(ra, rb)[0, 1]
    todos = np.sort(np.r_[a, b])
    ks = max(abs(np.searchsorted(np.sort(a), v, "right") / len(a) - np.searchsorted(np.sort(b), v, "right") / len(b)) for v in todos)
    r = mr.pla(a, b)
    prueba("B20a", "PLA: Spearman como correlación de los rangos", r["spearman"], rho, 1e-12)
    prueba("B20b", "PLA: Kolmogorov-Smirnov como la mayor distancia entre las dos funciones de distribución empíricas",
           r["ks"], ks, 1e-12)
    Xr = np.column_stack([_garch_t(260, s) for s in (94, 95, 96)])
    w = np.array([0.5, 0.3, 0.2])
    X10 = np.array([[np.prod(1 + Xr[i:i + 10, j]) - 1 for j in range(3)] for i in range(len(Xr) - 9)])
    prueba("B21", "Rentabilidades a 10 sesiones con productos explícitos", float(np.abs(mr.rentabilidades_horizonte(Xr) - X10).max()),
           0.0, 1e-12, relativa=False)
    p10 = X10 @ w
    n = 120
    peor = max(range(len(p10) - n + 1), key=lambda i: -np.mean(np.sort(p10[i:i + n])[:int(np.floor(0.025 * (n + 1)))]))
    prueba("B22", "Periodo de estrés: búsqueda con un bucle sobre todas las ventanas", mr.peor_ventana(p10, n)[0], peor, 0,
           relativa=False)


# ---------------------------------------------------------------------------
# C. Sin anticipación
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# F. Métricas de rendimiento y contrastes (tfg.comun.rendimiento y tfg.comun.estadistica)
# ---------------------------------------------------------------------------

def bloque_f() -> None:
    """Cada métrica de rendimiento y cada contraste frente a scikit-learn, statsmodels, arch, un caso publicado o un
    cálculo a mano. Son la única implementación del TFG para agentes, humano, modelos, reglas y carteras."""
    import tfg.comun.estadistica as es
    from sklearn import metrics as skm
    g = np.random.default_rng(20261222)
    cl = et.CLASES
    # F01-F06: clasificación frente a scikit-learn (con todas las decisiones legibles)
    real = list(g.choice(cl, 400, p=[0.05, 0.15, 0.4, 0.25, 0.15]))
    pred = [r if g.random() < 0.35 else str(g.choice(cl)) for r in real]
    c = rd.clasificacion(pred, real, cl)
    prueba("F01", "Exactitud frente a scikit-learn", c["exactitud"], skm.accuracy_score(real, pred), 1e-12)
    prueba("F02", "Exactitud equilibrada frente a scikit-learn", c["exactitud_equilibrada"],
           skm.balanced_accuracy_score(real, pred), 1e-12)
    pr, rc, f1, _ = skm.precision_recall_fscore_support(real, pred, labels=cl, zero_division=0)
    prueba("F03", "Precisión, recall y F1 de las cinco clases frente a scikit-learn (máxima diferencia)",
           max(np.max(np.abs(np.array([c["precision"][k] for k in cl]) - pr)),
               np.max(np.abs(np.array([c["recall"][k] for k in cl]) - rc)),
               np.max(np.abs(np.array([c["f1"][k] for k in cl]) - f1))), 0.0, 1e-12, relativa=False)
    prueba("F04", "F1 macro frente a scikit-learn", c["f1_macro"], skm.f1_score(real, pred, labels=cl, average="macro"), 1e-12)
    prueba("F05", "Kappa de Cohen frente a scikit-learn", c["kappa_cohen"], skm.cohen_kappa_score(pred, real, labels=cl), 1e-10)
    prueba("F06", "Kappa ponderada cuadrática frente a scikit-learn (la de H3 y la de etiquetado.resumen)",
           et.resumen(pred, real)["kappa_ponderada"], skm.cohen_kappa_score(pred, real, labels=cl, weights="quadratic"), 1e-10)
    c2 = rd.clasificacion([None] * 10 + pred[10:], real, cl)
    prueba("F06b", "Un rating ilegible cuenta como fallo en la exactitud (y queda fuera de la precisión)",
           c2["exactitud"], sum(p == r for p, r in zip(pred[10:], real[10:])) / 400, 1e-12)
    # F07-F08: probabilidades
    P = g.dirichlet(np.ones(5), 300)
    y = [cl[i] for i in [g.choice(5, p=x) for x in P]]
    pb = rd.probabilidades(P, y, cl)
    Y = np.eye(5)[[cl.index(v) for v in y]]
    prueba("F07", "Brier multiclase frente al cálculo a mano", pb["brier"], float(np.mean(np.sum((P - Y) ** 2, axis=1))), 1e-12)
    orden = sorted(cl)                          # scikit-learn ordena las etiquetas alfabéticamente
    prueba("F08", "Log loss frente a scikit-learn", pb["log_loss"], skm.log_loss(y, P[:, [cl.index(k) for k in orden]], labels=orden), 1e-10)
    # F09-F10: predicción numérica
    pv, rv = g.normal(0, 0.05, 200), g.normal(0, 0.05, 200)
    e = rd.error_numerico(pv, rv)
    prueba("F09", "MAE y RMSE frente a scikit-learn (suma de las diferencias)",
           abs(e["mae"] - skm.mean_absolute_error(rv, pv)) + abs(e["rmse"] - np.sqrt(skm.mean_squared_error(rv, pv))), 0.0, 1e-12,
           relativa=False)
    prueba("F10", "U de Theil frente a su definición (RMSE entre RMSE de prever cero)", e["u_theil"],
           np.sqrt(np.mean((pv - rv) ** 2)) / np.sqrt(np.mean(rv ** 2)), 1e-12)
    # F11: IC por fecha
    df = pd.DataFrame({"fecha": np.repeat(pd.bdate_range("2026-01-05", periods=30), 10), "s": g.normal(size=300)})
    df["r"] = 0.3 * df["s"] + g.normal(size=300)
    serie = rd.ic_por_fecha(df, "s", "r")
    a_mano = [stats.spearmanr(x["s"], x["r"])[0] for _, x in df.groupby("fecha")]
    prueba("F11", "Rank IC por fecha frente a scipy (máxima diferencia en 30 fechas)", float(np.max(np.abs(serie["rank_ic"] - a_mano))),
           0.0, 1e-12, relativa=False)
    # F12-F13: Pesaran-Timmermann
    x = np.array([1, 1, -1, 1, -1, -1, 1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1, -1, 1, 1] * 3, float)
    yy = np.array([1, -1, -1, 1, -1, 1, 1, 1, -1, -1, 1, -1, 1, 1, 1, -1, -1, -1, 1, 1] * 3, float)
    n = len(x)
    P_ = np.mean(x == yy)
    px_, py_ = np.mean(x > 0), np.mean(yy > 0)
    Pe = px_ * py_ + (1 - px_) * (1 - py_)
    v = Pe * (1 - Pe) / n - ((2 * py_ - 1) ** 2 * px_ * (1 - px_) + (2 * px_ - 1) ** 2 * py_ * (1 - py_)) / n \
        - 4 * px_ * py_ * (1 - px_) * (1 - py_) / n ** 2
    prueba("F12", "Pesaran-Timmermann frente a la fórmula de 1992 escrita a mano", es.pesaran_timmermann(x, yy)["est"],
           (P_ - Pe) / np.sqrt(v), 1e-10)
    rech = np.mean([es.pesaran_timmermann(g.normal(size=150), g.normal(size=150))["p"] < 0.05 for _ in range(1000)])
    prueba("F13", "Tamaño de Pesaran-Timmermann al 5 % sin habilidad (1.000 simulaciones)", rech, 0.05, 0.025, relativa=False)
    # F14: McNemar frente a statsmodels
    from statsmodels.stats.contingency_tables import mcnemar as sm_mcnemar
    a1 = g.random(120) < 0.6
    b1 = g.random(120) < 0.45
    t = [[int((a1 & b1).sum()), int((a1 & ~b1).sum())], [int((~a1 & b1).sum()), int((~a1 & ~b1).sum())]]
    prueba("F14", "McNemar exacto frente a statsmodels", es.mcnemar(a1, b1)["p"], sm_mcnemar(t, exact=True).pvalue, 1e-10)
    # F15-F16: Holm y Benjamini-Hochberg frente a statsmodels
    from statsmodels.stats.multitest import multipletests
    pp = g.random(9) ** 2
    prueba("F15", "Holm frente a statsmodels (máxima diferencia)", float(np.max(np.abs(np.array(es.holm(pp)) - multipletests(pp, method="holm")[1]))),
           0.0, 1e-12, relativa=False)
    prueba("F16", "Benjamini-Hochberg frente a statsmodels (máxima diferencia)",
           float(np.max(np.abs(np.array(es.benjamini_hochberg(pp)) - multipletests(pp, method="fdr_bh")[1]))), 0.0, 1e-12, relativa=False)
    # F17: MCO con Newey-West frente a statsmodels (alfa y beta de Jensen)
    import statsmodels.api as sm
    rb = g.normal(0.0004, 0.01, 300)
    rr = 0.0002 + 1.2 * rb + g.normal(0, 0.008, 300)
    b, se, _ = es.ols_hac(rr, np.column_stack([np.ones(300), rb]), 5)
    ref = sm.OLS(rr, sm.add_constant(rb)).fit(cov_type="HAC", cov_kwds={"maxlags": 5, "use_correction": False})
    prueba("F17", "Alfa, beta y errores de Newey-West frente a statsmodels (máxima diferencia relativa)",
           float(np.max(np.abs(np.concatenate([b, se]) / np.concatenate([ref.params, ref.bse]) - 1))), 0.0, 1e-8, relativa=False)
    fa = rd.frente_a(pd.Series(rr), pd.Series(rb), 0.0)
    prueba("F17b", "Alfa de Jensen anual = alfa diaria × 252 con 63 sesiones o más", fa["alfa_anual"], ref.params[0] * 252, 1e-8)
    prueba("F17c", "Sin alfa anual con menos de 63 sesiones", bool(np.isnan(rd.frente_a(pd.Series(rr[:40]), pd.Series(rb[:40]), 0.0)["alfa_anual"])), True, 0)
    # F18-F19: reglas de las métricas de cartera
    r62 = pd.Series(g.normal(0.001, 0.01, 62))
    prueba("F18", "Sin rentabilidad anualizada con 62 sesiones y con ella a partir de 63",
           bool(np.isnan(rd.resultados(r62, None, 0.0)["rentabilidad_anualizada"]))
           and np.isfinite(rd.resultados(pd.concat([r62, pd.Series([0.0])], ignore_index=True), None, 0.0)["rentabilidad_anualizada"]), True, 0)
    prueba("F19", "Calmar solo con 756 sesiones o más", bool(np.isnan(rd.resultados(pd.Series(g.normal(0.001, 0.01, 755)), None, 0.0)["calmar"])),
           True, 0)
    # F20-F21: operaciones y rotación en un libro hecho a mano
    fechas = pd.bdate_range("2026-03-02", periods=6)
    precios = pd.DataFrame({"A": [100, 110, 121, 115, 120, 130.0], "B": [50, 50, 45, 45, 40, 44.0]}, index=fechas)
    pesos = ['{"A": 0.5, "B": 0.5}', '{"A": 0.5, "B": 0.5}', '{"A": 1.0}', '{"A": 1.0}', '{}', '{"B": 1.0}']
    libro = pd.DataFrame({"pesos": pesos, "rotacion": [1.0, 0, 0.5, 0, 1.0, 1.0], "retorno": [0.01] * 6}, index=fechas)
    op = rd.operaciones(libro, precios, 0.001)
    # A: entra el día 1 a 100 y sale el día 5 a 120 → (0.999)(1.2)(0.999) − 1; B: 50 → 45 el día 3; B otra vez abierta el día 6
    esperado = [(0.999 * 1.2 * 0.999) - 1, (0.999 * 0.9 * 0.999) - 1]
    prueba("F20", "Resultado de cada operación cerrada frente al cálculo a mano (A y B)",
           float(np.max(np.abs(op[~op["abierta"]].sort_values("valor")["resultado"].to_numpy() - esperado))), 0.0, 1e-12, relativa=False)
    ro = rd.resumen_operaciones(op[~op["abierta"]])
    prueba("F21", "Operaciones ganadoras de esas dos (una de dos)", ro["ganadoras"], 0.5, 1e-12)
    prueba("F21a", "Factor de beneficio y ganancia media / pérdida media frente al cálculo a mano (suma de diferencias)",
           abs(ro["factor_beneficio"] - 0.5 * esperado[0] / (-0.5 * esperado[1])) + abs(ro["ganancia_perdida"] - esperado[0] / -esperado[1]),
           0.0, 1e-12, relativa=False)
    prueba("F21b", "Rotación anual: suma de |Δw| por 252 sesiones", rd.rotacion_anual(libro), 3.5 / 6 * 252, 1e-12)
    # F22: Sharpe deflactado, el ejemplo del artículo (Bailey y López de Prado, 2014: SR0 ≈ 0,1132 y DSR ≈ 0,9004)
    sr0 = es.sr0_pruebas(0.5 / 250, 100)
    prueba("F22", "SR0 de 100 pruebas con V[SR anual] = 0,5 (artículo: 0,1132)", sr0, 0.1132, 0.001)
    prueba("F22b", "DSR del ejemplo del artículo (SR anual 2,5, T = 1.250, asimetría −3, curtosis 10; artículo: 0,9004)",
           es.psr_de(2.5 / np.sqrt(250), 1250, -3, 10, sr0), 0.9004, 0.001)
    # F23: Ledoit-Wolf
    rs = pd.Series(g.normal(0.0008, 0.012, 400))
    rt = pd.Series(0.6 * rs + g.normal(0.0002, 0.01, 400))
    lw = es.sharpe_ledoit_wolf(rs, rt, 0.0, g, 199)
    prueba("F23", "Ledoit-Wolf: la diferencia es la de los Sharpe anualizados", lw["diferencia"], rd.sharpe(rs, 0.0) - rd.sharpe(rt, 0.0), 1e-8)
    m = np.array([rs.mean(), rt.mean(), (rs ** 2).mean(), (rt ** 2).mean()])
    _, grad = es._delta_sharpe(m)
    num = np.array([(es._delta_sharpe(m + h)[0] - es._delta_sharpe(m - h)[0]) / (2e-7) for h in np.eye(4) * 1e-7])
    prueba("F23b", "Ledoit-Wolf: gradiente del método delta frente a diferencias finitas", float(np.max(np.abs(grad / num - 1))), 0.0, 1e-5,
           relativa=False)
    rech = 0
    for _ in range(100):
        z = g.multivariate_normal([0, 0], [[1, 0.5], [0.5, 1]], 250) * 0.01 + 0.0005
        rech += es.sharpe_ledoit_wolf(pd.Series(z[:, 0]), pd.Series(z[:, 1]), 0.0, g, 199)["p"] < 0.05
    prueba("F23c", "Tamaño de Ledoit-Wolf al 5 % con Sharpe iguales (100 simulaciones de 250 sesiones)", rech / 100, 0.05, 0.05, relativa=False)
    # F24-F26: bootstrap estacionario, MCS y SPA frente a arch
    from arch.bootstrap import MCS, SPA, optimal_block_length
    ar = np.zeros(1000)
    for i in range(1, 1000):
        ar[i] = 0.6 * ar[i - 1] + g.normal()
    prueba("F24", "Longitud de bloque de Politis y White (AR(1), φ = 0,6) frente a arch", es.longitud_bloque(ar),
           optimal_block_length(ar).iloc[0]["stationary"], 1e-10)
    idx = es.indices_estacionarios(500, 8.0, 400, g)
    saltos = (np.diff(idx, axis=1) != 1) & (np.diff(idx, axis=1) != -499)
    prueba("F25", "Bootstrap estacionario: longitud media de los bloques (b = 8)", float(idx.size / (saltos.sum() + 400)), 8.0, 0.05)
    bench = g.normal(0, 1, 500)
    alt = g.normal(0, 1, (500, 5))
    alt[:, 0] -= 0.12
    s_ = es.spa(pd.Series(-bench), pd.DataFrame(-alt), g, 4999, 10)
    ref = SPA(bench, alt, block_size=10, reps=4999, bootstrap="stationary", seed=1)
    ref.compute()
    prueba("F26", "SPA (p consistente) frente a arch con el mismo bloque", s_["p_spa"], ref.pvalues["consistent"], 0.04, relativa=False)
    loss = g.normal(0, 1, (500, 6))
    loss[:, 0] -= 0.3
    loss[:, 1] -= 0.25
    mc = es.model_confidence_set(pd.DataFrame(loss, columns=list("abcdef")), g, 0.10, 4999, 10)
    ref = MCS(loss, size=0.10, reps=4999, block_size=10, bootstrap="stationary", method="max", seed=1)
    ref.compute()
    prueba("F27", "Model Confidence Set al 90 % frente a arch: los mismos modelos dentro",
           ",".join(sorted(mc[mc["dentro"]]["modelo"])), ",".join(sorted("abcdef"[i] for i in ref.included)), 0)
    # F28: PBO
    ruido = pd.DataFrame(g.normal(0, 0.01, (1600, 20)))
    con = ruido.copy()
    con[0] += 0.002
    pr_ = es.pbo(ruido, 10)["pbo"]
    prueba("F28", "PBO de 20 estrategias sin habilidad: entre 0,2 y 0,8", bool(0.2 <= pr_ <= 0.8), True, 0, nota=f"PBO {pr_:.2f}")
    prueba("F28b", "PBO con una estrategia con ventaja clara: por debajo de 0,05", bool(es.pbo(con, 10)["pbo"] < 0.05), True, 0)
    # F29: tipo libre de riesgo
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / "estr.csv"
        ruta.write_text("fecha,tipo\n2026-12-31,1.90\n2027-01-04,1.93\n2027-01-05,1.95\n2027-02-01,2.10\n")
        prueba("F29", "€STR medio del periodo desde estr.csv (en tanto por uno)", rd.tipo_libre(ruta, "2027-01-01", "2027-01-31"),
               (1.93 + 1.95) / 2 / 100, 1e-12)
    # F30: permutación de medias (una sola implementación) frente a scipy; F31: PSI frente a un cálculo a mano
    a_, b_ = g.normal(0.3, 1, 40), g.normal(0, 1, 50)
    ref_p = stats.permutation_test((a_, b_), lambda x, y: np.mean(x) - np.mean(y), n_resamples=20000,
                                   alternative="two-sided", random_state=7).pvalue
    prueba("F30", "Permutación de la diferencia de medias frente a scipy.stats.permutation_test",
           es.permutacion_medias(a_, b_, np.random.default_rng(7), 20000), ref_p, 0.015, relativa=False)
    r_, a2 = np.array([.1, .2, .4, .2, .1]), np.array([.05, .15, .3, .3, .2])
    clases_ = ["SS", "S", "H", "B", "SB"]
    m_r = np.repeat(clases_, (r_ * 100).astype(int))
    m_a = np.repeat(clases_, (a2 * 100).astype(int))
    prueba("F31", "PSI de los ratings frente a Σ (a − r)·ln(a / r) a mano", es.psi(m_r, m_a, clases=clases_),
           float(np.sum((a2 - r_) * np.log(a2 / r_))), 1e-12)


def _aplanar(x, prefijo=""):
    if isinstance(x, dict):
        out = {}
        for k, v in x.items():
            out.update(_aplanar(v, f"{prefijo}/{k}"))
        return out
    if isinstance(x, (list, tuple)):
        out = {}
        for i, v in enumerate(x):
            out.update(_aplanar(v, f"{prefijo}[{i}]"))
        return out
    return {prefijo: x}


def _iguales(a, b) -> tuple[int, list]:
    fa, fb = _aplanar(a), _aplanar(b)
    malas = []
    for k in set(fa) | set(fb):
        x, y = fa.get(k), fb.get(k)
        if isinstance(x, (float, np.floating)) or isinstance(y, (float, np.floating)):
            if not (x is not None and y is not None and ((np.isnan(x) and np.isnan(y)) or abs(x - y) <= 1e-12 * max(1, abs(y)))):
                malas.append(k)
        elif x != y:
            malas.append(k)
    return len(fa), sorted(malas)


def bloque_c(datos: mr.Datos, args, dir_precios: Path) -> None:
    lo = min(df.index.min() for df in datos.carteras.values())
    hi = max(df.index.max() for df in datos.carteras.values())
    fechas = [f for f in datos.local.index if lo <= f <= hi]
    estudio = [f for f in fechas if pd.Timestamp(un.INICIO) <= f <= pd.Timestamp(un.FIN)]
    fechas = estudio or fechas
    elegidas = [fechas[len(fechas) // 4], fechas[len(fechas) // 2], fechas[-1]] if len(fechas) >= 4 else fechas[-1:]
    for t in elegidas:
        completo = mr.calcular_dia(datos.hasta(t), t, args)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "precios").mkdir()
            for f in dir_precios.glob("*.csv"):
                # Corte por líneas, sin volver a escribir los números: pandas no garantiza la ida y vuelta exacta
                # de los decimales (lee con un analizador rápido), y una diferencia de un bit cambiaría el resultado.
                lineas = f.read_text(encoding="utf-8").splitlines(keepends=True)
                nombre = "^" + f.name[1:] if f.name.startswith("_") else f.name     # caché de yfinance: ^ → _
                fechas_f = pd.to_datetime([ln.split(",", 1)[0] for ln in lineas[1:]], utc=True, errors="coerce")
                fechas_f = fechas_f.tz_localize(None).normalize()
                quedan = [ln for ln, d in zip(lineas[1:], fechas_f) if pd.notna(d) and d <= t]
                (tmp / "precios" / nombre).write_text(lineas[0] + "".join(quedan), encoding="utf-8")
            (tmp / "carteras").mkdir()
            (tmp / "carteras" / "catalogo.csv").write_bytes((Path(args.carteras) / "catalogo.csv").read_bytes())
            for f in Path(args.carteras).glob("diario_*.csv"):
                if f.name.startswith("diario_largo_"):
                    continue
                df = pd.read_csv(f, parse_dates=["fecha", "fecha_resultado"])
                df = df[df["fecha"] <= t].copy()
                pendiente = df["fecha_resultado"] > t
                df.loc[pendiente, [c for c in mr.RESULTADOS if c in df]] = np.nan
                df.loc[pendiente, "fecha_resultado"] = pd.NaT
                df.to_csv(tmp / "carteras" / f.name, index=False)
            a2 = SimpleNamespace(**{**vars(args), "csv": str(tmp / "precios"), "carteras": str(tmp / "carteras"),
                                    "carpeta": str(tmp / "cache")})
            cortado_datos = mr.cargar(a2)
            if not getattr(args, "csv", None) and len(datos.volumen):
                # Sin --csv, la caché de precios de yfinance guarda solo el cierre y el volumen llega de una descarga
                # aparte (precios.cargar_volumenes), que no está en los archivos cortados. Se da al corte el mismo
                # volumen hasta t, un dato conocido en t: sin esto, los días para liquidar salían vacíos en el corte y
                # C01 fallaba sin que hubiera anticipación (27/12/2026).
                cortado_datos.volumen = datos.volumen[datos.volumen.index <= t].reindex(cortado_datos.local.index)
            cortado = mr.calcular_dia(cortado_datos.hasta(t), t, a2)
        n, malas = _iguales(completo, cortado)
        prueba(f"C01-{t.date()}", f"Informe del {t.date()} con los archivos cortados en esa fecha ({n} cifras)",
               len(malas), 0, 0, ("distintas: " + ", ".join(malas[:5])) if malas else "", relativa=False)
        u_full = cpre.Universo(datos.eur, datos.indice)
        u_cut = cpre.Universo(datos.eur[datos.eur.index <= t], datos.indice)
        a, b = u_full.rets_riesgo.loc[:t], u_cut.rets_riesgo
        dif = float(np.nanmax(np.abs((a - b).to_numpy()))) if len(b) else 0.0
        prueba(f"C02-{t.date()}", f"Relleno de valores con poca historia igual con datos cortados en {t.date()}", dif, 0.0, 1e-15,
               relativa=False)


def _ohlcv_sintetico(n: int, semilla: int, inicio="2019-01-01") -> pd.DataFrame:
    g = np.random.default_rng(semilla)
    idx = pd.bdate_range(inicio, periods=n)
    c = 50 * np.exp(np.cumsum(g.normal(0.0004, 0.02, n)))
    o = c * np.exp(g.normal(0, 0.005, n))
    h = np.maximum(o, c) * np.exp(np.abs(g.normal(0, 0.008, n)))
    lo = np.minimum(o, c) * np.exp(-np.abs(g.normal(0, 0.008, n)))
    return pd.DataFrame({"Open": o, "High": h, "Low": lo, "Close": c, "Volume": g.lognormal(13, 0.4, n)}, idx)


def bloque_modelos() -> None:
    """Modelos de referencia (modelos_referencia.py): fórmulas (A), réplica (B) y sin anticipación (C)."""
    import tfg.comun.estrategias as cestr
    from sklearn.linear_model import LogisticRegression
    g = np.random.default_rng(20261221)
    # A34: la señal sobre una trayectoria es la de la etiqueta de Trading-R1
    p = pd.Series(100 * np.exp(np.cumsum(g.normal(0, 0.02, 60))))
    e, sig = 30, 0.017
    ref = sum(w * et._rendimiento(p, h, "futuro").iloc[e] / (sig * np.sqrt(h)) for h, w in et.PESOS.items())
    mot = mref.senal_de_trayectoria(np.array([p.iloc[e]]), p.iloc[e + 1:e + 16].to_numpy()[None, :], np.array([sig]))[0]
    prueba("A34", "Señal de ARIMA sobre su trayectoria = señal de la etiqueta de Trading-R1 con esos precios", mot, ref, 1e-12,
           "misma media exponencial anclada, pesos 0,3/0,5/0,2 y volatilidad")
    # A35 (réplica): previsión recursiva del AR frente a un bucle escalar
    phi = np.array([0.05, -0.03, 0.02, 0.01, -0.02])
    lags = g.normal(0, 0.02, (4, 5))
    mot = mref.prevision_ar(lags, phi, 16)
    ref = np.empty((4, 16))
    for i in range(4):
        hist = list(lags[i][::-1])
        for k in range(16):
            x = sum(phi[j] * hist[-1 - j] for j in range(5))
            hist.append(x)
            ref[i, k] = x
    prueba("B16", "Previsión AR(5) a 16 sesiones frente a un bucle escalar (máxima diferencia)",
           float(np.abs(mot - ref).max()), 0.0, 1e-15, relativa=False)
    x = g.normal(0, 0.02, 800)
    filas_x = np.array([[x[t - 1 - j] for j in range(5)] for t in range(5, len(x))])
    phi_ref = np.linalg.solve(filas_x.T @ filas_x, filas_x.T @ x[5:])          # ecuaciones normales, con un bucle
    prueba("A39", "AR(5) sin constante (tfg.comun.estrategias, el de FINSABER y de los modelos de referencia) frente a "
           "las ecuaciones normales", float(np.abs(cestr.ajustar_ar(x) - phi_ref).max()), 0.0, 1e-12, relativa=False,
           nota="desde el 22/12/2026 hay una sola implementación, en el módulo común")
    # A36: decisión de Bayes con la matriz de recompensa
    marg = np.array([[0.03, 0.12, 0.38, 0.32, 0.15]])
    prueba("A36a", "Decisión de Bayes con probabilidades iguales al reparto de las etiquetas → Hold",
           str(mref.decidir_bayes(marg)[0]), "H", 0)
    prueba("A36b", "Decisión de Bayes con certeza en cada clase → esa clase",
           "".join(mref.decidir_bayes(np.eye(5))), "".join(et.CLASES), 0)
    # A37: la logística guardada en JSON da las mismas probabilidades que scikit-learn
    X = g.normal(0, 1, (600, len(mref.RASGOS)))
    y = np.clip(np.round(X[:, 0] + g.normal(0, 1, 600)) + 2, 0, 4).astype(int)
    mod = mref._ajustar_logistica(X, y, 0.1)
    z = (X - X.mean(axis=0)) / X.std(axis=0)
    sk = LogisticRegression(C=0.1, max_iter=2000).fit(z, y).predict_proba(z)
    mot = mref.prob_logistica(pd.DataFrame(X, columns=mref.RASGOS), mod)
    prueba("A37", "Regresión logística congelada en JSON frente a scikit-learn (máxima diferencia de probabilidad)",
           float(np.abs(mot[:, mod["clases"]] - sk).max()), 0.0, 1e-8, relativa=False)
    # A38: el corte por percentiles reparte los ratings como las etiquetas
    df = _ohlcv_sintetico(1500, 7)
    punt = mref.puntuacion_sma(df)
    u = et.umbrales(punt, "2030-01-01")
    reparto = pd.Series(mref._clases_de(punt.dropna(), u)).value_counts(normalize=True).reindex(et.CLASES).fillna(0)
    prueba("A38", "Ratings de SMA 10/20 cortados en los percentiles de la etiqueta: desviación máxima del reparto "
           "3/12/38/32/15 %", float(np.abs(reparto.to_numpy() - np.array([0.03, 0.12, 0.38, 0.32, 0.15])).max()), 0.0, 0.01,
           relativa=False)
    prueba("A40", "Un rating ilegible o no emitido vale −1,5 (apartado 5 del plan)",
           float(et.puntuar([None], ["H"])[0]), -1.5, 0)
    # C03: ningún modelo usa datos posteriores a la fecha de la decisión
    datos = {"AAA": _ohlcv_sintetico(900, 11), "BBB": _ohlcv_sintetico(900, 12)}
    ind = _ohlcv_sintetico(900, 13)
    cortes = {}
    for m in mref.CON_CORTES:
        f = {mref.F_SMA: mref.puntuacion_sma, mref.F_MOM: mref.puntuacion_momentum}.get(m)
        punt = {v: (f(d) if f else mref.puntuacion_arima(d, np.array(phi))) for v, d in datos.items()}
        uu = et.umbrales_universo(punt, "2030-01-01")
        cortes[mref.CLAVE[m]] = {"valores": {v: x[0].tolist() for v, x in uu.items()},
                                 "agrupados": et.umbrales_agrupados(punt, "2030-01-01").tolist()}
    Xp = pd.concat([mref.rasgos(d, ind) for d in datos.values()]).fillna(0).to_numpy()
    yp = g.integers(0, 5, len(Xp))
    cong = mref.Congelado(cortes, {"valores": {}, "media": phi.tolist()}, mref._ajustar_logistica(Xp, yp, 0.1),
                          mref._ajustar_boosting(Xp, yp, 2, 30))
    fechas = datos["AAA"].index[[300, 600, 850]]
    completo = mref.ratings_en_fechas(datos, {"^GSPC": ind}, cong, fechas)
    malas = 0
    for f in fechas:
        cortado = mref.ratings_en_fechas(mref.truncar(datos, f), {"^GSPC": ind[ind.index <= f]}, cong, [f])
        a = completo[completo["fecha"] == f].set_index(["valor", "fuente"])
        b = cortado.set_index(["valor", "fuente"])
        malas += int((a["senal"] != b["senal"].reindex(a.index)).sum())
    prueba("C03", f"Ratings de los {len(mref.MODELOS)} modelos de referencia con los datos cortados en la fecha de la "
           f"decisión ({len(completo)} ratings en 3 fechas)", malas, 0, 0, relativa=False)


# ---------------------------------------------------------------------------
# D. Análisis de resultados con historia larga
# ---------------------------------------------------------------------------

RETADORES = ("GARCH-t de arch (retador)", "GARCH-EVT (retador)")
METODOS = tuple(mr.METODOS_LIBRO) + RETADORES
CARTERAS_D = ("Siempre Overweight · 1/N", "Siempre Overweight · mín. var.", "1/N comprar y mantener", "Cruce SMA 10/20 · 1/N")


def evt_cola(y: np.ndarray, c: float, umbral: float = 0.90) -> tuple[float, float]:
    """VaR y ES de una pérdida tipificada y con la cola por encima de su cuantil `umbral` ajustada a una Pareto
    generalizada (McNeil y Frey, 2000): VaR = u + β/ξ·(((n/N_u)(1−c))^(−ξ) − 1); ES = VaR/(1−ξ) + (β − ξu)/(1−ξ)."""
    u = np.quantile(y, umbral)
    exc = y[y > u] - u
    if len(exc) < 15:
        return np.nan, np.nan
    xi, _, b = stats.genpareto.fit(exc, floc=0)
    if xi >= 1:
        return np.nan, np.nan
    q = (len(y) / len(exc)) * (1 - c)
    var = u + b / xi * (q ** (-xi) - 1) if abs(xi) > 1e-8 else u - b * np.log(q)
    return float(var), float(var / (1 - xi) + (b - xi * u) / (1 - xi))


def retadores(h: np.ndarray, fijos: dict | None) -> tuple[dict, dict]:
    """Previsiones de los dos retadores, que no están en el motor: GARCH(1,1)-t del paquete arch y GARCH-EVT
    (GARCH normal por cuasi-máxima verosimilitud y Pareto generalizada en la cola de los residuos). Con `fijos`, se
    filtra con los parámetros ya estimados (se reestiman cada 5 sesiones)."""
    try:
        from arch import arch_model
    except ImportError:
        return {m: (np.nan,) * 4 for m in RETADORES}, {}
    out, par = {}, {}
    x = np.asarray(h) * 100
    for m, dist in ((RETADORES[0], "t"), (RETADORES[1], "normal")):
        try:
            am = arch_model(x, mean="Constant", vol="GARCH", p=1, q=1, dist=dist)
            res = am.fix(fijos[m]) if fijos and m in fijos else am.fit(disp="off", show_warning=False)
            par[m] = res.params.values
            f = res.forecast(horizon=1, reindex=False)
            mu, sig = float(f.mean.values[-1, 0]) / 100, float(np.sqrt(f.variance.values[-1, 0])) / 100
            if dist == "t":
                nu = float(res.params["nu"])
                vals = tuple(var_es_t(mu, sig, nu, c)[0] for c in (0.95, 0.99, 0.975)) + (var_es_t(mu, sig, nu, 0.975)[1],)
            else:
                z = res.std_resid[np.isfinite(res.std_resid)]
                y = -z                                             # pérdidas tipificadas
                v = [evt_cola(y, c) for c in (0.95, 0.99, 0.975)]
                vals = (-mu + sig * v[0][0], -mu + sig * v[1][0], -mu + sig * v[2][0], -mu + sig * v[2][1])
            out[m] = vals
        except Exception:
            out[m] = (np.nan,) * 4
    return out, par


def bloque_d(carpeta: Path, datos: mr.Datos, desde: str) -> tuple[list[dict], dict]:
    """Historia larga con el libro largo del Back Office (las mismas carteras que backtesting_var.py): los cinco
    métodos del backtesting del motor y dos retadores, frente al P&L hipotético del día siguiente."""
    try:
        largo = mr.leer_carteras(carpeta, largo=True)
    except SystemExit:
        largo = {}
    universo = cpre.Universo(datos.eur, datos.indice)
    filas, series = [], {}
    for nombre in CARTERAS_D:
        if nombre not in largo:
            continue
        df = largo[nombre]
        df = df[(df.index >= pd.Timestamp(desde)) & (df["invertido"] > 0)].dropna(subset=["retorno_hipotetico"])
        if len(df) < 60:
            continue
        mot = mr.riesgo_libro(universo, df, 250, 1000, 63)
        reg, fijos = [], None
        for k, (t, fila) in enumerate(df.iterrows()):
            w = json.loads(fila["pesos"])
            nombres = [v for v in w if v in universo.rets and w[v] > 0]
            h = universo.ventana(t, nombres, 250) @ np.array([w[v] for v in nombres])
            prev, par = retadores(h, None if k % 5 == 0 else fijos)
            if k % 5 == 0:
                fijos = {m: par[m] for m in par}
            reg.append({"fecha": t, "r": fila["retorno_hipotetico"],
                        **{f"{m}|{c}": mot.loc[t, f"{c}{suf}"] for m, suf in mr.METODOS_LIBRO.items()
                           for c in ("var95", "var99", "var975", "es975")},
                        **{f"{m}|{c}": v for m, vals in prev.items() for c, v in zip(("var95", "var99", "var975", "es975"), vals)}})
        d = pd.DataFrame(reg).set_index("fecha")
        series[nombre] = d
        for m in METODOS:
            fila = {"Cartera": nombre, "Método": m, "Días": len(d)}
            for k, p in (("var95", 0.05), ("var99", 0.01)):
                ok = d[f"{m}|{k}"].notna()
                exc = (d["r"][ok] < -d[f"{m}|{k}"][ok]).to_numpy()
                x, esp, pv = mr.kupiec(exc, p)
                fila[f"VaR {k[3:]} %: excep. / esperadas"] = f"{x} / {esp:.1f}"
                fila[f"Kupiec {k[3:]} (p)"] = pv
                fila[f"Christoffersen {k[3:]} (p)"] = mr.christoffersen(exc)
                fila[f"Cob. condicional {k[3:]} (p)"] = mr.cobertura_condicional(exc, p)
                if k == "var99":
                    fila["Semáforo"] = mr.semaforo(exc) if ok.sum() >= 250 else "-"
            ok = d[f"{m}|es975"].notna()
            fila["Z2 ES 97,5 %"] = (mr.z2_acerbi(d["r"][ok].to_numpy(), d[f"{m}|var975"][ok].to_numpy(), d[f"{m}|es975"][ok].to_numpy())
                                    if ok.any() else np.nan)
            filas.append(fila)
    return filas, series


def _grafico_d(series: dict, ruta: Path) -> None:
    nombres = list(series)
    fig, ejes = plt.subplots(len(nombres), 1, figsize=(10, 3.4 * len(nombres)), dpi=110, squeeze=False)
    for ax, n in zip(ejes[:, 0], nombres):
        df = series[n]
        _estilo(ax)
        ax.bar(df.index, df["r"] * 100, color="#c8c8c8", width=1.0, label="P&L hipotético del día siguiente")
        for m, color in (("histórico", SERIES[0]), ("GARCH-t", SERIES[1]), ("HS filtrada", SERIES[2]),
                         ("GARCH-EVT (retador)", SERIES[3])):
            ax.plot(df.index, -df[f"{m}|var99"] * 100, color=color, lw=1.5, label=f"VaR 99 % {m}")
        exc = df["r"] < -df["histórico|var99"]
        ax.scatter(df.index[exc], df["r"][exc] * 100, s=28, facecolor="none", edgecolor=TINTA, lw=1.2, zorder=5,
                   label="Excepción del VaR 99 % histórico")
        ax.set_title(n, loc="left", fontsize=10, color=TINTA)
        ax.set_ylabel("%", fontsize=8, color=TINTA2)
    ejes[-1, 0].legend(frameon=False, fontsize=8, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.12), labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(ruta, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------------------
# E. Hallazgos
# ---------------------------------------------------------------------------

# Fórmulas de la skill tal como están escritas (risk-metrics-calculation/references/details.md, ec7a90c)
def _skill_var_param(r, c):
    return r.mean() - stats.norm.ppf(c) * r.std()


def _skill_var_cf(r, c):
    z = stats.norm.ppf(c)
    s, k = stats.skew(r), stats.kurtosis(r)
    zcf = z + (z ** 2 - 1) * s / 6 + (z ** 3 - 3 * z) * k / 24 - (2 * z ** 3 - 5 * z) * s ** 2 / 36
    return -(r.mean() + zcf * r.std())


def _skill_mdd(r):
    cu = (1 + r).cumprod()
    return float(((cu - cu.cummax()) / cu.cummax()).min())


def _skill_sortino(r, rf=0.0):
    d = r[r < 0]
    dd = d.std() * np.sqrt(252) if len(d) else 0.0
    return (r.mean() * 252 - rf) / dd if dd > 0 else 0


def hallazgos(resultado: dict) -> list[dict]:
    n = pd.Series(rng.normal(0.0005, 0.02, 200_000))
    alt = pd.Series([0.02, -0.010, 0.02, -0.012] * 5)
    caso_mdd = pd.Series([-0.10, 0.01, 0.01])

    def estado(ids):
        ok = all(resultado.get(i, False) for i in ids)
        return "Corregido" if ok else "ABIERTO"
    H = [
        ("H-01", "Skill", "VaR paramétrico con el signo cambiado", "Alta",
         f"Skill {_skill_var_param(n, 0.99):+.4f} frente a {mr.var_normal(0.0005, 0.02, 0.99):+.4f}", estado(["A03"])),
        ("H-02", "Skill", "Cornish-Fisher con la cola derecha y el signo cambiado", "Alta",
         f"Skill {_skill_var_cf(n, 0.99):+.4f} frente a {mr.var_cornish_fisher(n.to_numpy(), 0.99)[0]:+.4f}", estado(["A05", "A06"])),
        ("H-03", "Skill y scripts propios", "Caída máxima sin el capital inicial como primer máximo "
         "(también cartera_hibrida.py y regimen_y_cortacircuitos.py, corregido el 21/12/2026)", "Alta",
         f"Primer día −10 %: skill {_skill_mdd(caso_mdd):.2%}, motor {rd.caidas(caso_mdd)['caida_maxima']:.2%}", estado(["A09a", "A09b"])),
        ("H-04", "Skill", "Desviación a la baja como desviación típica de los días de pérdida (Sortino inflado)", "Alta",
         f"Sortino skill {_skill_sortino(alt):.1f} frente a motor {rd.sortino(alt, 0.0):.1f}", estado(["A10", "B07-0"])),
        ("H-05", "Skill", "Dos definiciones de Sharpe (aritmética y geométrica)", "Media",
         "El motor usa una: media aritmética del exceso diario por √252", estado(["A11", "B12"])),
        ("H-06", "Skill", "Calmar y rentabilidad anualizada con un mes de datos", "Media",
         "El motor no los calcula con menos de 756 y 63 sesiones", estado(["A21"])),
        ("H-07", "Skill", "Beta móvil que no se ejecuta (IndexError)", "Baja", "El motor estima la beta con su propia función",
         estado(["A15", "B10"])),
        ("H-08", "Skill", "Monte Carlo por remuestreo de días sueltos (subestima caídas con dependencia)", "Media",
         "Excluido del motor; los intervalos del TFG usan bloques (concurso_fuentes.py)", "Excluido"),
        ("H-09", "Skill", "Backtester por eventos que no valora las posiciones y no admite cortos", "Alta",
         "Excluido; las carteras salen de carteras.py y libro_carteras.py", "Excluido"),
        ("H-10", "Skill", "Walk-forward que reinicia el capital en cada tramo y no calienta indicadores", "Media",
         "Excluido; los parámetros de referencia están fijados en el plan", "Excluido"),
        ("H-11", "Scripts propios", "cartera_hibrida.py: relleno de valores con poca historia escalado con toda la muestra y "
         "valores elegibles antes de cotizar (corregido el 21/12/2026)", "Media",
         "Escala con sus primeras 20 sesiones y elegible solo desde entonces", estado([k for k in resultado if k.startswith("C02")] or ["C02"])),
        ("H-12", "Scripts propios", "cartera_hibrida.py: tipo libre de riesgo diario como rf/252, distinto del resto "
         "(corregido el 21/12/2026)", "Baja", "Misma convención (1+rf)^(1/252) − 1 en todos", estado(["B12"])),
        ("H-13", "Scripts propios", "cartera_hibrida.py: pares de criptomonedas tratados como dólares (corregido el 21/12/2026)",
         "Baja", "BTC-JPY en yenes", estado(["A23"])),
        ("H-14", "Scripts propios", "motor_riesgo.py: beta de Metaplanet frente al bitcoin del mismo día; el bitcoin cierra a "
         "medianoche UTC, después de Tokio, y la beta recogía solo parte de la reacción (corregido el 21/12/2026 con la beta "
         "de Dimson con un retardo; hallado al revisar staskh/trading_skills)", "Media",
         "Reacción al día siguiente: beta del mismo día ≈ 0, Dimson ≈ 1", estado(["A24a", "A24b", "B14"])),
        ("H-15", "Scripts propios", "cartera_hibrida.py cobraba solo 1 € por orden y no el 0,25 % de cambio ni el "
         "0,05 % de deslizamiento que fija el plan (referencias_finsaber.py sí); favorecía a la cartera que más gira "
         "en H2 (corregido el 21/12/2026; la referencia 1/N comprar y mantener paga lo mismo al comprar)", "Alta",
         "Coste del primer día de una cartera 50/50 en dólares", estado(["A29"])),
        ("H-16", "Scripts propios", "El diario humano se leía con la escala de Investing: Overweight y Underweight se "
         "descartaban sin aviso y Buy o Sell puntuaban como B o S, no como SB o SS del Portfolio Manager. Con el diario "
         "de prueba H4 perdía 15 de 40 decisiones (corregido el 21/12/2026 con leer_humano, que además rechaza "
         "cualquier palabra fuera de la escala)", "Alta",
         "Las cinco palabras del PM dan sus mismas clases", estado(["A33"])),
        ("H-17", "Scripts propios", "H1a y H1b comparaban un PM de cinco niveles con referencias de dos (dentro = B, "
         "fuera = S) y un ARIMA que preveía solo el día siguiente: sin habilidad, la referencia perdía 0,18 puntos por "
         "decisión solo por su salida (hasta 0,29 con algo de habilidad). Corregido el 21/12/2026 con "
         "modelos_referencia.py: cinco niveles por los percentiles de la etiqueta y ARIMA a 16 sesiones", "Alta",
         "Señal de ARIMA = etiqueta; reparto de ratings = el de las etiquetas; sin datos futuros",
         estado(["A34", "A38", "C03"])),
        ("H-18", "Scripts propios", "referencias_finsaber.py vivo descartaba las decisiones sin rating legible en vez de "
         "puntuarlas con −1,5 como fija el plan; así un PM que falla no pagaba sus fallos (corregido el 21/12/2026, "
         "igual para los modelos de referencia)", "Media", "Rating ilegible → −1,5", estado(["A40"])),
        ("H-19", "Organización", "El VaR y el ES de cada día se calculaban dos veces: en cartera_hibrida.py, que mezclaba "
         "Front Office (pesos), Back Office (libro) y Middle Office (riesgo), y en el motor. Corregido el 22/12/2026: "
         "cartera_hibrida.py se separa en carteras.py, libro_carteras.py, backtesting_var.py y alerta_cartera_real.py, "
         "y el riesgo por fila solo lo calcula el motor", "Alta",
         "Riesgo por fila del motor frente a un cálculo a mano", estado([f"B13-{k}" for k in mr.COLUMNAS_LIBRO])),
        ("H-20", "Organización", "El sello solo cubría 14 scripts: etiquetado, desacuerdo, registro de tesis, régimen y "
         "cortacircuitos, el parche de TradingAgents y su commit podían cambiar en enero sin que nadie lo viera. "
         "Corregido el 22/12/2026: se sella todo el repositorio (tfg/, pruebas/, vm/), el congelado de los modelos de "
         "referencia y el commit y el diff de TradingAgents, y la auditoría (LoD3) lo verifica cada noche", "Alta",
         "Sello del repositorio completo", "Corregido"),
        ("H-21", "Organización", "Solo cinco carteras tenían los cuatro planos del riesgo de mercado y había tres "
         "construcciones de carteras: el libro (agentes y matemáticas), referencias_finsaber.py (cada valor por separado) y "
         "atribucion_factores.py (1/N fijo por valor); el motor construía además su propia 1/N comprar y mantener. Modelos y "
         "agentes no se medían igual. Corregido el 22/12/2026: el Back Office lleva una cartera por fuente y regla (1/N y "
         "mínima varianza) con un catálogo, y el motor, el backtesting, la atribución, los contrastes y FINSABER leen el libro",
         "Alta", "1/N comprar y mantener del libro igual a la fórmula cerrada; contabilidad única", estado(["A59", "A60", "A61"])),
        ("H-22", "Scripts propios", "El backtesting contrastaba el VaR con la rentabilidad después de costes; MAR32 pide el P&L "
         "hipotético y el real por separado y la atribución de P&L. Corregido el 22/12/2026: el libro apunta los tres P&L "
         "(hipotético, real y del modelo) y se contrastan por separado, con la mesa del FRTB y la PLA", "Media",
         "Cobertura condicional, mesa y PLA frente a cálculos a mano",
         estado(["A56", "A57a", "A57b", "A57c", "A58a", "A58b", "A58c", "B20a", "B20b"])),
        ("H-23", "Scripts propios", "Faltaban métricas de los cuatro planos: t de Student, GARCH en el motor, simulación "
         "histórica filtrada, Monte Carlo, ES a 10 días con horizontes de liquidez y calibrado a estrés, contribución al ES, "
         "subaditividad, beta y correlación de la cartera, exposición, concentración, días para liquidar, Lehman, renta "
         "variable −20 % y estrés inverso (corregido el 22/12/2026)", "Alta", "Cada fórmula nueva frente a su valor conocido y a "
         "una réplica independiente",
         estado(["A41", "A42", "A43", "A44", "A45", "A46", "A47", "A48a", "A48b", "A49", "A50", "A51", "A52", "A53a", "A53b",
                 "A53c", "A54", "A55a", "A55b", "A55c", "B17a", "B17b", "B18a", "B18b", "B19", "B21", "B22"])),
        ("H-24", "Scripts propios", "La historia larga empezaba en 2023 (cuatro años) con cestas construidas en la validación, y "
         "el motor descargaba precios desde diciembre de 2019: no podía estresar con Lehman ni buscar el periodo de estrés "
         "desde 2007 (MAR33.7). Corregido el 22/12/2026: precios desde 2007, historia larga desde diez años antes del inicio "
         "con el libro largo del Back Office y backtesting mensual", "Media", "Búsqueda del periodo de estrés",
         estado(["A52", "B22"])),
        ("H-25", "Scripts propios", "El libro restaba el coste sin el término cruzado (r − c) y la 1/N comprar y mantener del "
         "motor lo aplicaba multiplicando ((1 − c)(1 + r) − 1): H2 comparaba dos contabilidades distintas (diferencia de "
         "c·r el día del reajuste, del orden de 10⁻⁴). Corregido el 22/12/2026: contabilidad exacta y única en el libro",
         "Baja", "Rentabilidad real = (1 − coste)·(1 + hipotética) − 1", estado(["A60", "A59"])),
        ("H-26", "Scripts propios", "Las métricas de rendimiento estaban en cinco sitios con reglas distintas: el libro usaba un "
         "tipo libre del 0 % y anualizaba con 19 sesiones (159 % anual), FINSABER vivo un 3 %, el motor el de --rf; la kappa "
         "cuadrática y la regresión con Newey-West estaban duplicadas; Investing y el consenso se puntuaban aparte. Corregido "
         "el 22/12/2026: tfg.comun.rendimiento y tfg.comun.estadistica, una sola implementación, con el €STR de estr.csv",
         "Media", "Clasificación, probabilidades, cifras, IC, operaciones, alfa y reglas frente a scikit-learn, statsmodels y "
         "casos a mano", estado(["F01", "F02", "F03", "F04", "F05", "F06", "F07", "F08", "F09", "F11", "F17", "F18", "F19",
                                 "F20", "F21", "F29"])),
        ("H-27", "Scripts propios", "El plan pre-registraba Pesaran-Timmermann y McNemar para H1, Sharpe, caída máxima y ES para "
         "H2, H6 y el Sharpe deflactado, y ningún script los calculaba (H6 se pasaba a mano). El script de Sharpe deflactado "
         "de la colección agiprolabs no escala el máximo esperado por √V[SR]. Corregido el 22/12/2026 en "
         "contrastes_principales.py y tfg.comun.estadistica, con MCS, SPA, PBO y bootstrap estacionario",
         "Media", "Pesaran-Timmermann, McNemar, Holm, BH, Ledoit-Wolf, DSR (ejemplo del artículo), MCS, SPA, longitud de "
         "bloque y PBO frente a referencias", estado(["F12", "F13", "F14", "F15", "F16", "F22", "F22b", "F23", "F23b",
                                                      "F23c", "F24", "F25", "F26", "F27", "F28", "F28b"])),
        ("H-28", "Scripts propios", "La validación comprobaba fórmulas y el sello, pero no concluía si cada modelo es adecuado "
         "para su uso ni con qué limitaciones: no había inventario, ni registro de lo enviado al modelo, ni pruebas de "
         "sensibilidad e inyección, ni umbral de fidelidad, ni seguimiento continuo ni parada. desacuerdo_analistas.py y "
         "registro_tesis.py llevaban dos copias de la misma permutación, y cinco herramientas de la LoD2 enviaban una "
         "temperatura que el SDK actual de Anthropic ya no acepta. Corregido el 22/12/2026 (gobierno/, una sola "
         "permutación en tfg.comun.estadistica, gobierno.crear_mensaje)",
         "Alta", "Permutación frente a scipy y PSI a mano; pruebas_gobierno.py y pruebas_limites.py con fallos sembrados",
         estado(["F30", "F31"])),
    ]
    return [dict(zip(("ID", "Ámbito", "Hallazgo", "Gravedad", "Evidencia", "Estado"), h)) for h in H]


# ---------------------------------------------------------------------------
# Sello
# ---------------------------------------------------------------------------

def archivos_sellados(raiz: Path = RAIZ) -> list[Path]:
    out = [raiz / f for f in SELLADO_RAIZ if (raiz / f).is_file()]
    for carpeta in SELLADO:
        out += [p for p in (raiz / carpeta).rglob("*") if p.is_file() and "__pycache__" not in p.parts
                and p.suffix not in (".pyc", ".pyo")]
    return sorted(out)


def git(ruta: Path, *orden: str) -> str | None:
    import subprocess
    try:
        return subprocess.run(["git", "-C", str(ruta), *orden], capture_output=True, text=True, check=True,
                              timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def huellas_tradingagents(ruta: str | None) -> dict:
    """Commit de TradingAgents y huella del diff de su copia de trabajo (el parche aplicado)."""
    if not ruta:
        return {}
    commit = git(Path(ruta).expanduser(), "rev-parse", "HEAD")
    diff = git(Path(ruta).expanduser(), "diff", "HEAD", "--", ".")
    if commit is None or diff is None:
        raise SystemExit(f"{ruta} no es un repositorio git legible")
    return {"TradingAgents (commit)": commit.strip(),
            "TradingAgents (diff sobre el commit)": hashlib.sha256(diff.encode()).hexdigest()}


def huellas(tradingagents: str | None = None, congelado: Path = CONGELADO_MODELOS) -> dict:
    h = {p.relative_to(RAIZ).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in archivos_sellados()}
    if (Path(congelado) / "huellas.sha256").is_file():
        h["modelos_referencia/congelado (huellas.sha256)"] = hashlib.sha256(
            (Path(congelado) / "huellas.sha256").read_bytes()).hexdigest()
    h.update(huellas_tradingagents(tradingagents))
    return h


def diferencias_sello(sello: Path, tradingagents: str | None = None, congelado: Path = CONGELADO_MODELOS) -> dict:
    """Comparación con el sello sin parar el programa (para la comprobación nocturna y la parada de la LoD2):
    archivos cambiados, nuevos, sin comprobar (TradingAgents sin --tradingagents) y si falta el sello."""
    if not Path(sello).exists():
        return {"sin_sello": True, "cambiados": [], "nuevos": [], "sin_comprobar": [], "fecha": None, "dictamen": None}
    s = json.loads(Path(sello).read_text(encoding="utf-8"))
    actuales = huellas(tradingagents, congelado)
    sin_comprobar = [f for f in s["archivos"] if f.startswith("TradingAgents") and not tradingagents]
    cambiados = [f for f, h in s["archivos"].items() if f not in sin_comprobar and actuales.get(f) != h]
    return {"sin_sello": False, "cambiados": cambiados, "nuevos": sorted(set(actuales) - set(s["archivos"])),
            "sin_comprobar": sin_comprobar, "fecha": s["fecha"], "dictamen": s["dictamen"],
            "congelado_hasta": s.get("congelado_hasta"), "archivos": s["archivos"]}


def comprobar(sello: Path, tradingagents: str | None = None, congelado: Path = CONGELADO_MODELOS) -> None:
    d = diferencias_sello(sello, tradingagents, congelado)
    if d["sin_sello"]:
        raise SystemExit(f"No hay sello en {sello}")
    print(f"Sello del {d['fecha']} · dictamen: {d['dictamen']} · congelado hasta el {d['congelado_hasta']}")
    for f, h in d["archivos"].items():
        if f in d["sin_comprobar"]:
            print(f"  SIN COMPROBAR {f} (indica --tradingagents RUTA)")
            continue
        print(f"  {'CAMBIADO' if f in d['cambiados'] else 'OK      '} {f}  {h[:16]}…")
    for f in d["nuevos"]:
        print(f"  NUEVO    {f} (no estaba en el sello)")
    if d["cambiados"] or d["nuevos"]:
        raise SystemExit(f"{len(d['cambiados'])} archivo(s) distintos y {len(d['nuevos'])} nuevos frente a los validados: "
                         "anótalo en el registro de desviaciones del plan (apartado 11).")
    print("Todo coincide con la versión validada.")


# ---------------------------------------------------------------------------

def _fmt(v):
    if isinstance(v, (bool, np.bool_)):
        return "sí" if v else "no"
    if isinstance(v, str):
        return v
    if v is None or not np.isfinite(v):
        return "-"
    return f"{v:.6g}"


def carteras_sinteticas(args, dir_: Path) -> Path:
    """Antes del periodo aún no hay carteras de los agentes: se valida con Siempre Overweight · 1/N de las últimas 40
    sesiones, construida con la misma función del libro (libro_carteras.simular) y con su catálogo."""
    from tfg.comun.libro import COLUMNAS_CATALOGO
    hasta = (pd.Timestamp.today() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    base = SimpleNamespace(carpeta=str(dir_ / "cache"), csv=args.csv, moneda_base="EUR")
    precios = cpre.cargar_precios(un.VALORES + ["^GSPC"], mr.DESDE_ESTRES, hasta, base)
    universo = cpre.Universo(precios, "^GSPC")
    fechas = precios.index[-41:]
    a = SimpleNamespace(coste_orden=1.0, capital=10000.0, cambio=0.0025, deslizamiento=0.0005)

    def uno_n(t):
        c = universo.cotiza(t, [v for v in un.VALORES if v in precios])
        return {v: 1 / len(c) for v in c}
    df = libro_bo.simular(universo, uno_n, fechas, libro_bo.fechas_reajuste(fechas, "semanal"), a)
    salida = dir_ / "carteras_sinteticas"
    salida.mkdir(parents=True, exist_ok=True)
    df.to_csv(salida / "diario_siempre_overweight_1_n.csv")
    pd.DataFrame([{"archivo": "siempre_overweight_1_n", "nombre": "Siempre Overweight · 1/N", "fuente": "Siempre Overweight",
                   "regla": "1/N", "reajuste": "semanal", "con_llm": False, "historia_larga": True,
                   "descripcion": "cartera sintética de la validación"}], columns=COLUMNAS_CATALOGO).to_csv(salida / "catalogo.csv", index=False)
    return salida


def main() -> None:
    ap = argparse.ArgumentParser(description="Validación independiente (LoD2) del motor de riesgo")
    ap.add_argument("--csv", help="carpeta con TICKER.csv (si no, yfinance)")
    ap.add_argument("--carteras", default="libro_carteras/resultados")
    ap.add_argument("--carpeta", default="validacion_lod2")
    ap.add_argument("--historico", help="inicio del análisis de resultados con historia larga (por defecto, diez años antes "
                    "del inicio del estudio)")
    ap.add_argument("--validador", default="", help="nombre de quien firma la validación")
    ap.add_argument("--comprobar", action="store_true", help="solo comprueba el sello")
    ap.add_argument("--tradingagents", help="copia de trabajo de TradingAgents (git): su commit y su diff entran en el sello")
    ap.add_argument("--congelado", default=str(CONGELADO_MODELOS), help="congelado de modelos_referencia.py")
    args = ap.parse_args()
    dir_ = Path(args.carpeta)
    if args.comprobar:
        comprobar(dir_ / "sello.json", args.tradingagents, Path(args.congelado))
        return
    dir_.mkdir(parents=True, exist_ok=True)
    args.historico = args.historico or str((pd.Timestamp(un.INICIO) - pd.DateOffset(years=10)).date())
    margs = SimpleNamespace(carteras=args.carteras, csv=args.csv, carpeta=str(dir_ / "cache"), moneda_base="EUR",
                            indice="^GSPC", desde_precios=mr.DESDE_ESTRES, ventana=250, ventana_garch=1000, reestimar=63,
                            simulaciones=20000, semilla=20270101, perdida_inversa=0.10, rf=0.0, limite_es=0.03,
                            salto_es=0.50, coste_orden=1.0, capital=10000.0, sello=str(dir_ / "sello.json"),
                            sombra_hasta=un.FIN, mostrar=False)
    print("A. Pruebas con resultado conocido...")
    bloque_a()
    bloque_a2()
    bloque_a3()
    print("Modelos de referencia (A, B y C)...")
    bloque_modelos()
    sinteticas = not (Path(args.carteras) / "catalogo.csv").exists()
    if sinteticas:
        print("No hay carteras del periodo: se valida con una 1/N de las últimas 40 sesiones...")
        margs.carteras = str(carteras_sinteticas(args, dir_))
    print("Cargando precios y carteras...")
    datos = mr.cargar(margs)
    print("B. Réplica independiente...")
    bloque_b(datos)
    bloque_b2()
    print("F. Métricas de rendimiento y contrastes...")
    bloque_f()
    filas_d, series = [], {}
    if datos is not None:
        print("C. Sin anticipación...")
        # La caché más reciente, la que acaba de usar mr.cargar. Con carpetas de días anteriores, next(iterdir()) daba
        # una cualquiera (en la VM, la del 27/12) y al corte del bloque C le faltaba la fecha t: «no es una sesión con
        # precios» (corregido el 30/12/2026, §11).
        dir_precios = Path(args.csv) if args.csv else max((Path(margs.carpeta) / "precios").iterdir())
        bloque_c(datos, margs, dir_precios)
        print(f"D. Historia larga desde {args.historico}...")
        filas_d, series = bloque_d(Path(margs.carteras), datos, args.historico)
        _grafico_d(series, dir_ / "historia_larga.png")
    resultado = {p["ID"]: p["Resultado"] == "OK" for p in PRUEBAS}
    H = hallazgos(resultado)
    fallos = [p for p in PRUEBAS if p["Resultado"] != "OK"]
    condiciones = ["En el periodo del estudio (19 sesiones) el backtesting del VaR es descriptivo: no tiene potencia; la "
                   "evidencia de calibración es la historia larga (apartado D) y el backtesting por valor de backtesting_var.py.",
                   "El estrés es lineal (sin convexidad ni cambios de correlación) y las betas con menos de 60 sesiones "
                   "(Anthropic) son poco fiables; se informa, no se usa para límites.",
                   "El ES calibrado a estrés usa como conjunto reducido los valores con historia propia desde 2007; si su "
                   "cobertura baja del 75 % (MAR33.5), el ES estresado es orientativo y el motor lo avisa.",
                   "La atribución de P&L (PLA) es de revaluación completa con las mismas series: solo puede fallar si el modelo "
                   "usa sustitutos (relleno de valores sin historia); en una cartera de acciones al contado es esperable que pase.",
                   "Los agentes, el humano y los modelos de referencia no tienen historia larga (no hay LLM hacia atrás y los "
                   "modelos se calibraron con esos años): su VaR se valida con el de las carteras sin LLM, que usan el mismo motor.",
                   "El motor funciona en sombra hasta el fin del estudio: no se muestra ni a los agentes ni a ti."]
    rechazos = []
    for f in filas_d:
        if f["Método"] in RETADORES:                 # los retadores informan, no ponen condiciones al motor
            continue
        for k in ("95", "99"):
            p = f.get(f"Kupiec {k} (p)")
            if isinstance(p, float) and p < 0.05:
                x, esp = (float(v) for v in f[f"VaR {k} %: excep. / esperadas"].split(" / "))
                rechazos.append(f)
                if x > esp:
                    condiciones.append(f"{f['Cartera']}: el VaR {k} % {f['Método']} se queda corto con historia larga "
                                       f"({x:.0f} excepciones frente a {esp:.1f}; Kupiec p = {p:.3f}); se usa solo como contraste.")
                else:
                    condiciones.append(f"{f['Cartera']}: el VaR {k} % {f['Método']} es conservador con historia larga "
                                       f"({x:.0f} excepciones frente a {esp:.1f}; Kupiec p = {p:.3f}): exagera el riesgo, "
                                       "lo que no debilita los límites pero hay que decirlo al leerlo.")
        p = f.get("Christoffersen 95 (p)")
        if isinstance(p, float) and p < 0.05:
            condiciones.append(f"{f['Cartera']}: las excepciones del VaR 95 % {f['Método']} llegan agrupadas "
                               f"(Christoffersen p = {p:.3f}); el método reacciona tarde a los cambios de volatilidad.")
        z2 = f.get("Z2 ES 97,5 %")
        if isinstance(z2, float) and np.isfinite(z2) and z2 < -0.70:
            rechazos.append(f)
            condiciones.append(f"{f['Cartera']}: el ES 97,5 % {f['Método']} se queda corto (Z2 = {z2:.2f}).")
    for f in filas_d:
        if f["Método"] not in RETADORES:
            continue
        hist = next((g for g in filas_d if g["Cartera"] == f["Cartera"] and g["Método"] == "histórico"), None)
        pg, ph = f.get("Kupiec 99 (p)"), hist.get("Kupiec 99 (p)") if hist else np.nan
        if isinstance(pg, float) and isinstance(ph, float) and ph < 0.05 <= pg:
            condiciones.append(f"{f['Cartera']}: el retador {f['Método']} calibra el VaR 99 % mejor que el histórico (Kupiec p = "
                               f"{pg:.3f} frente a {ph:.3f}). No se cambia el motor congelado; se anota para una versión futura.")
    if sinteticas:
        condiciones.append("Validado con una cartera 1/N sintética de las últimas 40 sesiones, porque aún no hay carteras "
                           "de los agentes. Las fórmulas y el corte temporal no dependen de la cartera; la coherencia con "
                           "las carteras reales (B13) se comprueba al final, el 24/02/2027, ejecutando este script con ellas en otra carpeta "
                           "(--carpeta validacion_final).")
    if fallos or any(h["Estado"] == "ABIERTO" for h in H):
        dictamen = "No apto"
    elif rechazos:
        dictamen = "Apto con condiciones"
    else:
        dictamen = "Apto"
    hoy = datetime.now().strftime("%Y-%m-%d %H:%M")
    sello = {"fecha": hoy, "dictamen": dictamen, "validador": args.validador or None, "congelado_hasta": CONGELADO_HASTA,
             "archivos": huellas(args.tradingagents, Path(args.congelado)), "versiones": {"python": platform.python_version(), "numpy": np.__version__,
                                                  "pandas": pd.__version__, "scipy": scipy.__version__},
             "pruebas": {"total": len(PRUEBAS), "fallos": len(fallos)}}
    (dir_ / "sello.json").write_text(json.dumps(sello, indent=2, ensure_ascii=False), encoding="utf-8")

    def tabla(bloque):
        sel = [p for p in PRUEBAS if p["ID"].startswith(bloque)]
        return _tabla_md(pd.DataFrame([{k: _fmt(v) if k in ("Motor", "Referencia") else v for k, v in p.items()} for p in sel])) if sel else "No se ha hecho."
    L = ["# Informe de validación independiente del motor de riesgo (segunda línea)\n",
         f"Fecha: {hoy} · Validador: {args.validador or '________'} · Modelo: motor_riesgo.py {mr.VERSION} · "
         f"Origen: skill risk-metrics-calculation de wshobson/agents (commit ec7a90c), con las fórmulas corregidas\n",
         "## 1. Dictamen\n",
         f"**{dictamen}.** {len(PRUEBAS)} pruebas, {len(fallos)} fallidas; {len(H)} hallazgos registrados, "
         f"{sum(h['Estado'] == 'ABIERTO' for h in H)} abiertos.\n",
         "Condiciones de uso:\n"] + [f"- {c}" for c in condiciones]
    if fallos:
        L += ["\nPruebas fallidas:\n"] + [f"- {p['ID']}: {p['Prueba']}" for p in fallos]
    L += ["\n## 2. Alcance\n",
          "Se valida el cálculo, no la elección de carteras ni las decisiones de los agentes. Componentes:\n",
          "- Plano 1, pérdida en la cola: VaR y ES histórico, normal, Cornish-Fisher (solo VaR), EWMA, t de Student, "
          "GARCH(1,1)-t propio, simulación histórica filtrada y Monte Carlo t multivariante; ES a 10 días (solapado, √10 y "
          "simulación filtrada), con horizontes de liquidez en cascada (MAR33.4) y calibrado a estrés (MAR33.5); "
          "contribuciones de Euler al ES y subaditividad.",
          "- Plano 2, sensibilidades y exposición: betas (local, S&P 500 en euros, bitcoin de Dimson), correlaciones, "
          "volatilidades, contribuciones de Euler, diversificación, divisas, exposición bruta y neta, concentración "
          "(Herfindahl) y días para liquidar.",
          "- Plano 3, estrés: hipotético lineal con divisa, histórico con aproximación por beta (desde Lehman) e inverso.",
          "- Plano 4, backtesting: Kupiec, Christoffersen, cobertura condicional, semáforo, mesa del FRTB, Z2 y PLA.",
          "- Resultados: caídas, Sharpe, Sortino, Omega, tracking error, information ratio; reglas de anualización.",
          "- Rendimiento (bloque F): clasificación (exactitud, exactitud equilibrada, precisión, recall, F1, kappas), "
          "probabilidades (Brier, log loss), predicción numérica (MAE, RMSE, U de Theil), IC por fecha, operaciones, "
          "rotación y alfa de Jensen; contrastes de Pesaran-Timmermann, McNemar, Holm, Benjamini-Hochberg, Ledoit-Wolf, "
          "Sharpe deflactado, bootstrap estacionario, Model Confidence Set, SPA y PBO.",
          "- De tfg.comun.precios: ventana de riesgo con relleno; del libro (una sola construcción para todas las fuentes): "
          "costes, métricas y P&L hipotético, real y del modelo.",
          "\n## 3. Registro de hallazgos\n", _tabla_md(pd.DataFrame(H)),
          "\n## 4. Pruebas con resultado conocido (A)\n", tabla("A"),
          "\n## 5. Réplica independiente y coherencia con el libro de carteras (B)\n", tabla("B"),
          "\n## 6. Sin anticipación (C)\n", tabla("C"),
          "\n## 6 bis. Métricas de rendimiento y contrastes (F)\n",
          "tfg.comun.rendimiento y tfg.comun.estadistica: una sola implementación para medir agentes, humano, modelos, reglas "
          "y carteras. Referencias independientes: scikit-learn, statsmodels, arch, el ejemplo publicado del Sharpe "
          "deflactado y casos hechos a mano.\n", tabla("F"),
          "\n## 7. Análisis de resultados con historia larga (D)\n"]
    if filas_d:
        d = pd.DataFrame(filas_d)
        for c in d.columns:
            if "(p)" in c or c.startswith("Z2"):
                d[c] = d[c].map(lambda x: "-" if not isinstance(x, float) or not np.isfinite(x) else f"{x:.3f}")
        L += [f"Carteras del libro largo del Back Office (las mismas que usa backtesting_var.py) desde {args.historico}; "
              "previsión al cierre de t frente al P&L hipotético de t+1, en euros, con los cinco métodos que el motor apunta "
              "en cada fila y dos retadores que no están en el motor: GARCH(1,1)-t del paquete arch y GARCH-EVT (McNeil y "
              "Frey, 2000: GARCH normal por cuasi-máxima verosimilitud y Pareto generalizada en el 10 % peor de los residuos), "
              "reestimados cada 5 sesiones.\n",
              _tabla_md(d), "\n![Historia larga](historia_larga.png)\n",
              "Lectura: Kupiec por debajo de 0,05 rechaza que la tasa de excepciones sea la nominal; Christoffersen por "
              "debajo de 0,05, que sean independientes; Z2 por debajo de −0,70 indica que el ES se queda corto."]
    else:
        L.append("No se ha hecho (faltan precios y carteras).")
    L += ["\n## 8. Sello y congelación\n",
          f"Congelado hasta el {CONGELADO_HASTA}. Cualquier cambio en estos archivos se anota en el registro de desviaciones "
          "del plan y obliga a repetir esta validación. Comprobación: `python -m tfg.lod2_validacion.riesgo_y_modelos.validacion_lod2 --comprobar`.\n",
          _tabla_md(pd.DataFrame([{"Archivo": f, "SHA-256": h} for f, h in sello["archivos"].items()])),
          "\nVersiones: " + ", ".join(f"{k} {v}" for k, v in sello["versiones"].items()) + "\n",
          "\nFirma del validador: ________________________    Fecha: ____________\n"]
    (dir_ / "informe_validacion.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"\nDictamen: {dictamen}. {len(PRUEBAS)} pruebas, {len(fallos)} fallidas.")
    for p in fallos:
        print(f"  FALLA {p['ID']}: {p['Prueba']} · motor {_fmt(p['Motor'])} · ref. {_fmt(p['Referencia'])} {p['Nota']}")
    print(f"Informe en {dir_ / 'informe_validacion.md'}; sello en {dir_ / 'sello.json'}")


if __name__ == "__main__":
    main()
