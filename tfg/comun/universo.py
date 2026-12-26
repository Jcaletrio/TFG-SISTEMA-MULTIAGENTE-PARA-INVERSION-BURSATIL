"""
Universo y calendario del estudio en vivo del TFG (enero de 2027).

Oficina: Común (biblioteca, no corre sola) · Línea: todas; sus cambios rompen el sello de la LoD2
Propietario: Back Office (datos maestros del universo)
Cuándo corre: se importa
Lee: nada
Escribe: nada

Una sola fuente para los demás scripts: ticker de Yahoo Finance, nombre, ISIN, bolsa, moneda,
hora de cierre, índice de referencia y si la empresa presenta sus cuentas a la SEC.

Fuentes de los tickers (comprobadas el 21/12/2026):
  - Anthropic cotiza en el Nasdaq como ANT desde el 19/11/2026 (salida a bolsa a 83 $).
  - Quantum eMotion cotiza en el NYSE American como QNC desde el 24/02/2026 y sigue en la TSX
    Venture (QNC.V). Presenta a la SEC como emisor extranjero (40-F anual y 6-K) en NIIF.
  - Metaplanet cotiza en Tokio como 3350; sus ADR (MPJPY) son OTC de nivel I: no presenta a la SEC.
"""

from __future__ import annotations

import pandas as pd

INICIO = "2027-01-01"
FIN = "2027-01-31"
ZONA_USUARIO = "Europe/Madrid"

UNIVERSO = {
    "ANT":    {"nombre": "Anthropic", "isin": "US03703U1079", "bolsa": "Nasdaq", "pais": "EE. UU.",
               "sec": "us-gaap", "desde": "2026-11-19"},
    "AMD":    {"nombre": "Advanced Micro Devices", "isin": "US0079031078", "bolsa": "Nasdaq", "pais": "EE. UU.",
               "sec": "us-gaap"},
    "QBTS":   {"nombre": "D-Wave Quantum", "isin": "US26740W1099", "bolsa": "NYSE", "pais": "EE. UU.",
               "sec": "us-gaap"},
    "INTC":   {"nombre": "Intel", "isin": "US4581401001", "bolsa": "Nasdaq", "pais": "EE. UU.", "sec": "us-gaap"},
    "IONQ":   {"nombre": "IonQ", "isin": "US46222L1089", "bolsa": "NYSE", "pais": "EE. UU.", "sec": "us-gaap"},
    "3350.T": {"nombre": "Metaplanet", "isin": "JP3481200008", "bolsa": "Bolsa de Tokio", "pais": "Japón",
               "sec": None, "tesoreria": "BTC"},
    "NFLX":   {"nombre": "Netflix", "isin": "US64110L1061", "bolsa": "Nasdaq", "pais": "EE. UU.", "sec": "us-gaap"},
    "NVDA":   {"nombre": "NVIDIA", "isin": "US67066G1040", "bolsa": "Nasdaq", "pais": "EE. UU.", "sec": "us-gaap"},
    "ORCL":   {"nombre": "Oracle", "isin": "US68389X1054", "bolsa": "NYSE", "pais": "EE. UU.", "sec": "us-gaap"},
    "QNC":    {"nombre": "Quantum eMotion", "isin": "CA74767K1030", "bolsa": "NYSE American", "pais": "Canadá",
               "sec": "ifrs-full", "desde": "2026-02-24", "otra_cotizacion": "QNC.V", "capitalizacion": "pequeña"},
}
VALORES = list(UNIVERSO)
NOMBRES = {k: v["nombre"] for k, v in UNIVERSO.items()}

# Sufijo de Yahoo → (moneda, zona horaria, hora de cierre, índice local)
_MERCADOS = {
    ".T":  ("JPY", "Asia/Tokyo", "15:30", "^N225"),
    ".TO": ("CAD", "America/Toronto", "16:00", "^GSPTSE"),
    ".V":  ("CAD", "America/Toronto", "16:00", "^GSPTSE"),
    ".MC": ("EUR", "Europe/Madrid", "17:35", "^IBEX"),
    ".DE": ("EUR", "Europe/Berlin", "17:30", "^GDAXI"),
    ".PA": ("EUR", "Europe/Paris", "17:30", "^FCHI"),
    ".L":  ("GBp", "Europe/London", "16:30", "^FTSE"),
}
_EEUU = ("USD", "America/New_York", "16:00", "^GSPC")
MONEDA_INDICE = {"^GSPC": "USD", "^NDX": "USD", "^IXIC": "USD", "^N225": "JPY", "^GSPTSE": "CAD",
                 "^IBEX": "EUR", "^GDAXI": "EUR", "^FCHI": "EUR", "^FTSE": "GBp"}
# Índice local por sufijo, en el formato «sufijo=índice» de los argumentos --indices
INDICES_POR_SUFIJO = ".T=^N225,.TO=^GSPTSE,.V=^GSPTSE,=^GSPC"


def _mercado(valor: str) -> tuple[str, str, str, str]:
    v = valor.upper()
    for sufijo, datos in sorted(_MERCADOS.items(), key=lambda x: -len(x[0])):
        if v.endswith(sufijo):
            return datos
    return _EEUU


def moneda_de(valor: str) -> str:
    if valor in MONEDA_INDICE:
        return MONEDA_INDICE[valor]
    return _mercado(valor)[0]


def indice_local(valor: str) -> str:
    return _mercado(valor)[3]


def cierre_local(valor: str, dia) -> pd.Timestamp:
    """Hora del cierre de la bolsa del valor ese día, en hora de Madrid."""
    _, zona, hora, _ = _mercado(valor)
    return pd.Timestamp(f"{pd.Timestamp(dia):%Y-%m-%d} {hora}", tz=zona).tz_convert(ZONA_USUARIO)


def par_divisa(base: str, moneda: str) -> str | None:
    """Ticker de Yahoo del cambio «unidades de `moneda` por 1 `base`» (EURUSD=X, EURJPY=X...)."""
    if moneda == base:
        return None
    return f"{base}{moneda.upper()}=X"


def nombre(valor: str) -> str:
    return NOMBRES.get(valor, valor)


# Horizontes de liquidez del FRTB (MAR33.12) para el riesgo de renta variable: 10 días para el precio de las
# acciones de gran capitalización (2.000 millones de dólares o más) y 20 para las pequeñas. La capitalización es un
# dato maestro: se revisa cada año con la recalibración y, si cambia, se anota en el plan. Un valor fuera del
# universo se trata como pequeño (lo prudente). Las divisas del universo (EUR/USD y EUR/JPY) son pares
# especificados: 10 días.
HORIZONTES_LIQUIDEZ = (10, 20, 40, 60, 120)


def horizonte_liquidez(valor: str) -> int:
    datos = UNIVERSO.get(valor)
    if datos is None:
        return 20
    return 20 if datos.get("capitalizacion") == "pequeña" else 10


def presenta_a_la_sec(valor: str) -> str | None:
    return (UNIVERSO.get(valor) or {}).get("sec")


# Festivos de bolsa del periodo y de las semanas en que se cierran las etiquetas (hasta marzo de 2027)
FESTIVOS = {
    "USD": ["2027-01-01", "2027-01-18", "2027-02-15"],                  # NYSE/Nasdaq/NYSE American
    "JPY": ["2027-01-01", "2027-01-11", "2027-02-11", "2027-02-23"],    # Bolsa de Tokio
    "CAD": ["2027-01-01", "2027-02-15"],                                # TSX y TSX Venture
}


def siguiente_sesion(valor: str, fecha) -> pd.Timestamp:
    """Primera sesión de la bolsa del valor posterior a `fecha` (días laborables menos festivos)."""
    import numpy as np
    festivos = FESTIVOS.get(moneda_de(valor), [])
    d = np.busday_offset(pd.Timestamp(fecha).strftime("%Y-%m-%d"), 1, roll="forward", holidays=festivos)
    return pd.Timestamp(d)
