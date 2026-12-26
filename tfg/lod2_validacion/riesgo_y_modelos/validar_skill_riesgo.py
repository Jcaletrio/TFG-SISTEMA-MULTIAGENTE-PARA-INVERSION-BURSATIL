"""Validación de segunda línea de las fórmulas de wshobson/agents · quantitative-trading (commit ec7a90c).

Oficina: Validación independiente · Línea: segunda línea (LoD2)
Propietario: Validación independiente (tfg-lod2)
Cuándo corre: una vez, antes de adoptar las fórmulas de la skill (hecho)
Lee: fórmulas de la skill risk-metrics-calculation (wshobson/agents, commit ec7a90c)
Escribe: informe en consola

Cada fórmula de la skill se transcribe tal como está escrita y se compara con una referencia
independiente en casos de verdad conocida. No ejecuta ningún archivo del repositorio."""
import numpy as np, pandas as pd
from scipy import stats


def main() -> None:

    rng = np.random.default_rng(7)
    R = []
    def caso(nombre, skill, ref, tol=1e-3, nota=""):
        ok = np.isfinite(skill) and np.isfinite(ref) and abs(skill - ref) <= tol * max(abs(ref), 1e-12)
        R.append((nombre, skill, ref, "OK" if ok else "FALLA", nota))

    # ---------- transcripción de la skill ----------
    def s_var_hist(r, c): return -np.percentile(r, (1 - c) * 100)
    def s_var_param(r, c): return r.mean() - stats.norm.ppf(c) * r.std()
    def s_var_cf(r, c):
        z = stats.norm.ppf(c); s = stats.skew(r); k = stats.kurtosis(r)
        zcf = z + (z**2 - 1) * s / 6 + (z**3 - 3*z) * k / 24 - (2*z**3 - 5*z) * s**2 / 36
        return -(r.mean() + zcf * r.std())
    def s_cvar(r, c): v = s_var_hist(r, c); return -r[r <= -v].mean()
    def s_dd(r): cu = (1 + r).cumprod(); return ((cu - cu.cummax()) / cu.cummax()).min()
    def s_downdev(r, t=0): d = r[r < t]; return 0.0 if len(d) == 0 else d.std() * np.sqrt(252)
    def s_sharpe_rm(r, rf=0.02): return (r.mean()*252 - rf) / (r.std()*np.sqrt(252))
    def s_sharpe_bt(r, rf=0.02): ar = (1 + r).prod() ** (252/len(r)) - 1; return (ar - rf) / (r.std()*np.sqrt(252))
    def s_sortino(r, rf=0.02): dd = s_downdev(r); return (r.mean()*252 - rf) / dd if dd > 0 else 0
    def s_calmar(r): ar = (1 + r).prod() ** (252/len(r)) - 1; m = abs(s_dd(r)); return ar / m if m > 0 else 0

    # ---------- referencias ----------
    def f_var_param(mu, sd, c): return -(mu + stats.norm.ppf(1 - c) * sd)
    def f_es_normal(mu, sd, c): z = stats.norm.ppf(1 - c); return sd * stats.norm.pdf(z) / (1 - c) - mu
    def f_var_cf(r, c):
        z = stats.norm.ppf(1 - c); s = stats.skew(r, bias=False); k = stats.kurtosis(r, bias=False)
        zcf = z + (z**2 - 1) * s / 6 + (z**3 - 3*z) * k / 24 - (2*z**3 - 5*z) * s**2 / 36
        return -(r.mean() + zcf * r.std())
    def f_dd(r): cu = np.concatenate([[1.0], np.cumprod(1 + np.asarray(r))]); return (cu / np.maximum.accumulate(cu) - 1).min()
    def f_downdev(r, t=0): return np.sqrt(np.mean(np.minimum(np.asarray(r) - t, 0) ** 2)) * np.sqrt(252)

    mu, sd, c = 0.0005, 0.02, 0.95
    n = pd.Series(rng.normal(mu, sd, 400_000))
    caso("VaR paramétrico 95 %, normal", s_var_param(n, c), f_var_param(mu, sd, c), nota="la skill devuelve el cuantil con signo cambiado")
    caso("VaR Cornish-Fisher 95 %, normal (debe igualar al paramétrico)", s_var_cf(n, c), f_var_param(mu, sd, c), nota="usa z de la cola derecha")
    caso("VaR histórico 95 %, normal", s_var_hist(n, c), f_var_param(mu, sd, c), tol=5e-3)
    caso("CVaR 95 %, normal", s_cvar(n, c), f_es_normal(mu, sd, c), tol=5e-3)
    sk = pd.Series(-stats.lognorm.rvs(0.6, size=400_000, random_state=3) * 0.01 + 0.012)   # cola izquierda larga
    emp = -np.quantile(sk, 0.05)
    caso("VaR Cornish-Fisher 95 %, cola izquierda larga (frente al cuantil empírico)", s_var_cf(sk, c), emp, tol=0.15)
    caso("  la misma fórmula con z de la cola izquierda", f_var_cf(sk, c), emp, tol=0.15)
    caso("Caída máxima si el primer día pierde un 10 %", s_dd(pd.Series([-0.10, 0.01, 0.01])), f_dd([-0.10, 0.01, 0.01]), nota="no cuenta el capital inicial como máximo")
    alt = pd.Series([0.02, -0.010, 0.02, -0.012] * 5)
    caso("Desviación a la baja, +2 % / −1 % / +2 % / −1,2 %", s_downdev(alt), f_downdev(alt), nota="std de las pérdidas, no semidesviación")
    caso("Sortino, mismo caso", s_sortino(alt), (alt.mean()*252 - 0.02) / f_downdev(alt), nota="infla el Sortino")
    ene = pd.Series(rng.normal(0.004, 0.03, 19))
    caso("Sharpe de RiskMetrics frente al de calculate_metrics, 19 sesiones", s_sharpe_rm(ene), s_sharpe_bt(ene), tol=0.05, nota="dos definiciones distintas en el mismo plugin")
    caso("Calmar con 19 sesiones (anualiza un mes)", s_calmar(ene), np.nan, nota="no definido con menos de 36 meses")

    # rolling_beta tal como está escrito
    comb = pd.concat([pd.Series(rng.normal(0, .02, 80)), pd.Series(rng.normal(0, .01, 80))], axis=1)
    try:
        comb.rolling(63).apply(lambda x: np.cov(x.to_frame().iloc[:, 0], x.to_frame().iloc[:, 1])[0, 1], raw=False)
        rb = "se ejecuta"
    except Exception as e:
        rb = f"error: {type(e).__name__}"
    R.append(("rolling_beta", rb, "una beta por ventana", "FALLA" if "error" in rb else "OK", "apply recibe una columna, no las dos"))

    # Euler: contribuciones al riesgo suman la volatilidad
    X = rng.multivariate_normal([0, 0, 0], [[4, 1, .5], [1, 2, .3], [.5, .3, 1]], 5000) / 100
    w = np.array([.5, .3, .2]); C = np.cov(X.T) * 252; vol = np.sqrt(w @ C @ w)
    caso("Suma de contribuciones al riesgo = volatilidad", float((w * (C @ w) / vol).sum()), float(vol))

    # Bootstrap i.i.d. frente a bloques con rentabilidades autocorrelacionadas (AR(1), phi = 0,15) y la verdad simulada
    def ar1(m, T, phi=0.15, sd=0.015, mu=0.0003):
        z = rng.normal(0, sd, (m, T)); x = np.zeros((m, T))
        for t in range(T): x[:, t] = mu + (phi * (x[:, t-1] - mu) if t else 0) + z[:, t]
        return x
    def mdd_paths(paths): cu = np.cumprod(1 + paths, axis=1); return (cu / np.maximum.accumulate(cu, axis=1) - 1).min(axis=1)
    verdad = np.percentile(mdd_paths(ar1(4000, 252)), 5)
    res_iid, res_blo = [], []
    for _ in range(20):
        e = ar1(1, 1000)[0]; T = len(e)
        res_iid.append(np.percentile(mdd_paths(rng.choice(e, (1000, 252))), 5))
        b = 20; idx = (rng.integers(0, T, (1000, 252 // b + 1))[:, :, None] + np.arange(b)) % T
        res_blo.append(np.percentile(mdd_paths(e[idx.reshape(1000, -1)[:, :252]]), 5))
    R.append(("Caída máxima del 5 % peor, AR(1): bootstrap i.i.d. (media de 20 historias)", round(float(np.mean(res_iid)), 4),
              round(float(verdad), 4), "FALLA" if abs(np.mean(res_iid) - verdad) > 0.1 * abs(verdad) else "OK", "verdad simulada"))
    R.append(("  la misma con bloques de 20", round(float(np.mean(res_blo)), 4), round(float(verdad), 4),
              "FALLA" if abs(np.mean(res_blo) - verdad) > 0.1 * abs(verdad) else "OK", ""))

    pd.set_option("display.width", 220); pd.set_option("display.max_colwidth", 60)
    df = pd.DataFrame(R, columns=["Prueba", "Skill", "Referencia", "Resultado", "Nota"])
    for col in ("Skill", "Referencia"):
        df[col] = df[col].map(lambda v: f"{v:.4f}" if isinstance(v, (float, np.floating)) else v)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
