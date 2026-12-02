"""Cálculo de indicadores fundamentales a partir de los datos crudos de una empresa.

Los datos crudos (``raw``) son un dict con:
    info      -> dict con los datos de resumen de Yahoo Finance
    income    -> DataFrame del estado de resultados anual (filas = cuentas, columnas = fechas)
    balance   -> DataFrame del balance anual
    cashflow  -> DataFrame del flujo de fondos anual

Todas las funciones son puras (no acceden a internet) para poder testearlas.
Los porcentajes se expresan en unidades de porcentaje (35 = 35%).
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

NAN = float("nan")

# Registro de indicadores disponibles.
# higher_is_better se usa para ordenar y para la ayuda en la interfaz.
METRICS: dict[str, dict[str, Any]] = {
    # --- Indicadores pedidos originalmente ---
    "pe": {"label": "P/E", "unit": "x", "higher_is_better": False,
           "desc": "Precio / ganancia por acción de los últimos 12 meses. Vacío si la ganancia es negativa."},
    "eps_growth_5y": {"label": "Crec. EPS 5a", "unit": "%", "higher_is_better": True,
                      "desc": "Crecimiento anual compuesto (CAGR) del EPS diluido en el historial disponible (hasta 5 años)."},
    "sales_growth_5y": {"label": "Crec. ventas 5a", "unit": "%", "higher_is_better": True,
                        "desc": "CAGR de las ventas en el historial disponible (hasta 5 años)."},
    "current_ratio": {"label": "Current ratio", "unit": "x", "higher_is_better": True,
                      "desc": "Activo corriente / pasivo corriente."},
    "operating_margin": {"label": "Margen operativo", "unit": "%", "higher_is_better": True,
                         "desc": "Resultado operativo / ventas."},
    "net_margin": {"label": "Margen neto", "unit": "%", "higher_is_better": True,
                   "desc": "Ganancia neta / ventas."},
    "gross_margin": {"label": "Margen bruto", "unit": "%", "higher_is_better": True,
                     "desc": "Ganancia bruta / ventas."},
    "ebitda": {"label": "EBITDA (MUSD)", "unit": "MUSD", "higher_is_better": True,
               "desc": "EBITDA en millones de USD."},
    "lt_debt_equity": {"label": "Deuda LP / PN", "unit": "x", "higher_is_better": False,
                       "desc": "Deuda de largo plazo / patrimonio neto. Vacío si el patrimonio es negativo."},
    "roic": {"label": "ROIC", "unit": "%", "higher_is_better": True,
             "desc": "Retorno sobre el capital invertido: resultado operativo después de impuestos / (deuda + patrimonio - caja)."},
    # --- Indicadores adicionales sugeridos ---
    "roe": {"label": "ROE", "unit": "%", "higher_is_better": True,
            "desc": "Ganancia neta / patrimonio neto."},
    "peg": {"label": "PEG", "unit": "x", "higher_is_better": False,
            "desc": "P/E dividido el crecimiento del EPS (histórico). Vacío si el crecimiento no es positivo."},
    "ev_ebitda": {"label": "EV/EBITDA", "unit": "x", "higher_is_better": False,
                  "desc": "Valor de empresa / EBITDA."},
    "fcf_yield": {"label": "FCF yield", "unit": "%", "higher_is_better": True,
                  "desc": "Flujo de caja libre / capitalización bursátil."},
    "interest_coverage": {"label": "Cobertura intereses", "unit": "x", "higher_is_better": True,
                          "desc": "EBIT / intereses pagados. 999 si no paga intereses."},
    "net_debt_ebitda": {"label": "Deuda neta / EBITDA", "unit": "x", "higher_is_better": False,
                        "desc": "(Deuda total - caja) / EBITDA. Negativo = más caja que deuda."},
    "piotroski": {"label": "Piotroski F", "unit": "pts", "higher_is_better": True,
                  "desc": "Puntaje de calidad financiera de 0 a 9 (Piotroski)."},
    "altman_z": {"label": "Altman Z", "unit": "pts", "higher_is_better": True,
                 "desc": "Riesgo de quiebra: >3 zona segura, <1.8 zona de riesgo. No aplica a financieras."},
    "share_dilution": {"label": "Dilución anual", "unit": "%", "higher_is_better": False,
                       "desc": "CAGR de la cantidad de acciones. Negativo = recompras."},
    "eps_positive_years": {"label": "Años EPS > 0", "unit": "años", "higher_is_better": True,
                           "desc": "Cantidad de años con EPS positivo en el historial anual disponible."},
    "price_vs_sma200": {"label": "Precio vs media 200d", "unit": "%", "higher_is_better": True,
                        "desc": "Distancia del precio a su media móvil de 200 días (indicador técnico)."},
    # --- Mercado argentino (data912 / Comafi) ---
    "volumen_ars_mm": {"label": "Volumen BYMA (M$)", "unit": "M ARS", "higher_is_better": True, "local": True,
                       "desc": "Monto operado del CEDEAR en BYMA en la última rueda, en millones de pesos."},
    "premio_ccl": {"label": "Premio vs CCL", "unit": "%", "higher_is_better": False, "local": True,
                   "desc": "CCL implícito del CEDEAR contra el CCL de referencia. Positivo = el CEDEAR está "
                           "caro respecto de la acción en EE.UU.; negativo = barato."},
}

# Indicadores que vienen del mercado local y no de los balances
LOCAL_METRICS = [k for k, v in METRICS.items() if v.get("local")]

CORE_METRICS = [
    "pe", "eps_growth_5y", "sales_growth_5y", "current_ratio", "operating_margin",
    "net_margin", "gross_margin", "ebitda", "lt_debt_equity", "roic",
]


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def _num(x: Any) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return NAN
    return v if math.isfinite(v) else NAN


def _div(a: float, b: float) -> float:
    a, b = _num(a), _num(b)
    if math.isnan(a) or math.isnan(b) or b == 0:
        return NAN
    return a / b


def _series(df: pd.DataFrame | None, *names: str) -> pd.Series:
    """Devuelve la primera fila encontrada, ordenada de la fecha más vieja a la más nueva."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.Series(dtype=float)
    for name in names:
        if name in df.index:
            row = df.loc[name]
            if isinstance(row, pd.DataFrame):
                row = row.iloc[0]
            s = pd.to_numeric(row, errors="coerce").dropna()
            if not s.empty:
                try:
                    s.index = pd.to_datetime(s.index)
                except (ValueError, TypeError):
                    pass
                return s.sort_index()
    return pd.Series(dtype=float)


def _latest(s: pd.Series) -> float:
    return float(s.iloc[-1]) if len(s) else NAN


def _prev(s: pd.Series) -> float:
    return float(s.iloc[-2]) if len(s) >= 2 else NAN


def _years_between(s: pd.Series) -> float:
    try:
        days = (s.index[-1] - s.index[0]).days
        if days > 0:
            return days / 365.25
    except (TypeError, AttributeError):
        pass
    return float(len(s) - 1)


def cagr(s: pd.Series, max_years: int = 5) -> tuple[float, float]:
    """CAGR en % usando hasta ``max_years`` años de historia. Devuelve (cagr, años usados).

    Si el valor inicial o final no es positivo, el CAGR no está definido y devuelve NaN.
    """
    s = s.dropna().iloc[-(max_years + 1):]
    if len(s) < 2:
        return NAN, 0.0
    start, end = float(s.iloc[0]), float(s.iloc[-1])
    years = _years_between(s)
    if start <= 0 or end <= 0 or years <= 0:
        return NAN, years
    return ((end / start) ** (1 / years) - 1) * 100, years


def _pct(x: float) -> float:
    return x * 100 if not math.isnan(x) else NAN


# ---------------------------------------------------------------------------
# Indicadores compuestos
# ---------------------------------------------------------------------------

def piotroski_score(income: pd.DataFrame, balance: pd.DataFrame, cashflow: pd.DataFrame) -> float:
    """Piotroski F-Score (0-9). NaN si faltan datos para 3 o más de los 9 criterios."""
    ni = _series(income, "Net Income", "Net Income Common Stockholders")
    ta = _series(balance, "Total Assets")
    cfo = _series(cashflow, "Operating Cash Flow")
    ltd = _series(balance, "Long Term Debt")
    ca = _series(balance, "Current Assets")
    cl = _series(balance, "Current Liabilities")
    shares = _series(balance, "Ordinary Shares Number", "Share Issued")
    gp = _series(income, "Gross Profit")
    rev = _series(income, "Total Revenue", "Operating Revenue")

    roa, roa_prev = _div(_latest(ni), _latest(ta)), _div(_prev(ni), _prev(ta))
    lev = _div(_latest(ltd) if len(ltd) else 0.0, _latest(ta))
    lev_prev = _div(_prev(ltd) if len(ltd) else 0.0, _prev(ta))
    cr, cr_prev = _div(_latest(ca), _latest(cl)), _div(_prev(ca), _prev(cl))
    gm, gm_prev = _div(_latest(gp), _latest(rev)), _div(_prev(gp), _prev(rev))
    at, at_prev = _div(_latest(rev), _latest(ta)), _div(_prev(rev), _prev(ta))

    tests = [
        (roa, lambda: roa > 0),
        (_latest(cfo), lambda: _latest(cfo) > 0),
        (roa - roa_prev, lambda: roa > roa_prev),
        (_latest(cfo) - _latest(ni), lambda: _latest(cfo) > _latest(ni)),
        (lev - lev_prev, lambda: lev < lev_prev),
        (cr - cr_prev, lambda: cr > cr_prev),
        (_latest(shares) - _prev(shares), lambda: _latest(shares) <= _prev(shares)),
        (gm - gm_prev, lambda: gm > gm_prev),
        (at - at_prev, lambda: at > at_prev),
    ]
    available = [t for t in tests if not math.isnan(_num(t[0]))]
    if len(available) < 7:
        return NAN
    return float(sum(1 for _, check in available if check()))


def altman_z(income: pd.DataFrame, balance: pd.DataFrame, market_cap: float) -> float:
    ta = _latest(_series(balance, "Total Assets"))
    wc = _latest(_series(balance, "Working Capital"))
    if math.isnan(wc):
        wc = _latest(_series(balance, "Current Assets")) - _latest(_series(balance, "Current Liabilities"))
    re = _latest(_series(balance, "Retained Earnings"))
    ebit = _latest(_series(income, "EBIT", "Operating Income"))
    tl = _latest(_series(balance, "Total Liabilities Net Minority Interest", "Total Liabilities"))
    sales = _latest(_series(income, "Total Revenue", "Operating Revenue"))
    parts = [
        1.2 * _div(wc, ta), 1.4 * _div(re, ta), 3.3 * _div(ebit, ta),
        0.6 * _div(market_cap, tl), 1.0 * _div(sales, ta),
    ]
    if any(math.isnan(p) for p in parts):
        return NAN
    return sum(parts)


# ---------------------------------------------------------------------------
# Cálculo principal
# ---------------------------------------------------------------------------

def compute_metrics(raw: dict[str, Any]) -> dict[str, Any]:
    """Calcula todos los indicadores de ``METRICS`` más datos descriptivos."""
    info = raw.get("info") or {}
    inc, bal, cf = raw.get("income"), raw.get("balance"), raw.get("cashflow")

    revenue = _series(inc, "Total Revenue", "Operating Revenue")
    eps = _series(inc, "Diluted EPS", "Basic EPS")
    net_income = _series(inc, "Net Income", "Net Income Common Stockholders")
    gross_profit = _series(inc, "Gross Profit")
    op_income = _series(inc, "Operating Income", "EBIT")
    ebit_s = _series(inc, "EBIT", "Operating Income")
    pretax = _series(inc, "Pretax Income")
    tax = _series(inc, "Tax Provision")
    interest = _series(inc, "Interest Expense", "Interest Expense Non Operating")
    ebitda_s = _series(inc, "EBITDA", "Normalized EBITDA")

    equity = _latest(_series(bal, "Stockholders Equity", "Common Stock Equity"))
    lt_debt_s = _series(bal, "Long Term Debt")
    total_debt_s = _series(bal, "Total Debt")
    cash = _latest(_series(bal, "Cash And Cash Equivalents",
                           "Cash Cash Equivalents And Short Term Investments"))
    shares = _series(bal, "Ordinary Shares Number", "Share Issued")
    fcf_s = _series(cf, "Free Cash Flow")

    price = _num(info.get("currentPrice") or info.get("regularMarketPrice"))
    market_cap = _num(info.get("marketCap"))
    has_balance = isinstance(bal, pd.DataFrame) and not bal.empty
    total_debt = _latest(total_debt_s)
    if math.isnan(total_debt) and has_balance:
        total_debt = 0.0
    lt_debt = _latest(lt_debt_s)
    if math.isnan(lt_debt) and has_balance:
        lt_debt = 0.0  # sin fila de deuda de largo plazo en el balance = sin deuda de largo plazo

    # P/E (solo con ganancias positivas)
    ttm_eps = _num(info.get("trailingEps"))
    if math.isnan(ttm_eps):
        ttm_eps = _latest(eps)
    pe = _div(price, ttm_eps) if ttm_eps > 0 else NAN
    if math.isnan(pe) and ttm_eps > 0:
        pe = _num(info.get("trailingPE"))

    eps_growth, eps_years = cagr(eps)
    sales_growth, sales_years = cagr(revenue)

    current_ratio = _div(_latest(_series(bal, "Current Assets")), _latest(_series(bal, "Current Liabilities")))
    if math.isnan(current_ratio):
        current_ratio = _num(info.get("currentRatio"))

    def margin(info_key: str, numerator: pd.Series) -> float:
        v = _num(info.get(info_key))
        return _pct(v) if not math.isnan(v) else _pct(_div(_latest(numerator), _latest(revenue)))

    gross_margin = margin("grossMargins", gross_profit)
    operating_margin = margin("operatingMargins", op_income)
    net_margin = margin("profitMargins", net_income)

    ebitda = _num(info.get("ebitda"))
    if math.isnan(ebitda):
        ebitda = _latest(ebitda_s)

    lt_debt_equity = _div(lt_debt, equity) if equity > 0 else NAN

    # ROIC = NOPAT / capital invertido
    tax_rate = _div(_latest(tax), _latest(pretax))
    if math.isnan(tax_rate) or not 0 <= tax_rate <= 0.5:
        tax_rate = 0.21
    invested = total_debt + equity - (0.0 if math.isnan(cash) else cash)
    roic = _pct(_div(_latest(op_income) * (1 - tax_rate), invested)) if invested > 0 else NAN

    roe = _pct(_div(_latest(net_income), equity)) if equity > 0 else NAN
    peg = _div(pe, eps_growth) if eps_growth > 0 else NAN

    ev_ebitda = _num(info.get("enterpriseToEbitda"))
    if math.isnan(ev_ebitda) and ebitda > 0:
        ev_ebitda = _div(market_cap + total_debt - (0.0 if math.isnan(cash) else cash), ebitda)
    if ebitda <= 0:
        ev_ebitda = NAN

    fcf = _num(info.get("freeCashflow"))
    if math.isnan(fcf):
        fcf = _latest(fcf_s)
    fcf_yield = _pct(_div(fcf, market_cap))

    int_exp = abs(_latest(interest))
    if math.isnan(int_exp) or int_exp == 0:
        interest_coverage = 999.0 if not math.isnan(_latest(ebit_s)) else NAN
    else:
        interest_coverage = min(_div(_latest(ebit_s), int_exp), 999.0)

    net_debt_ebitda = _div(total_debt - (0.0 if math.isnan(cash) else cash), ebitda) if ebitda > 0 else NAN

    dilution, _ = cagr(shares)
    eps_recent = eps.iloc[-5:]
    eps_positive_years = float((eps_recent > 0).sum()) if len(eps_recent) else NAN

    sma200 = _num(info.get("twoHundredDayAverage"))
    price_vs_sma200 = _pct(_div(price, sma200) - 1) if sma200 > 0 else NAN

    return {
        "nombre": info.get("longName") or info.get("shortName") or raw.get("ticker"),
        "sector": info.get("sector") or "Sin sector",
        "industria": info.get("industry") or "",
        "pais": info.get("country") or "",
        "tipo_yahoo": info.get("quoteType") or "",
        "precio_usd": price,
        "market_cap_musd": market_cap / 1e6 if not math.isnan(market_cap) else NAN,
        "volumen_prom": _num(info.get("averageVolume")),
        "anios_historia": round(max(eps_years, sales_years), 1) if max(eps_years, sales_years) > 0 else NAN,
        "pe": pe,
        "eps_growth_5y": eps_growth,
        "sales_growth_5y": sales_growth,
        "current_ratio": current_ratio,
        "operating_margin": operating_margin,
        "net_margin": net_margin,
        "gross_margin": gross_margin,
        "ebitda": ebitda / 1e6 if not math.isnan(ebitda) else NAN,
        "lt_debt_equity": lt_debt_equity,
        "roic": roic,
        "roe": roe,
        "peg": peg,
        "ev_ebitda": ev_ebitda,
        "fcf_yield": fcf_yield,
        "interest_coverage": interest_coverage,
        "net_debt_ebitda": net_debt_ebitda,
        "piotroski": piotroski_score(inc, bal, cf),
        "altman_z": altman_z(inc, bal, market_cap),
        "share_dilution": dilution,
        "eps_positive_years": eps_positive_years,
        "price_vs_sma200": price_vs_sma200,
    }


def annual_history(raw: dict[str, Any]) -> pd.DataFrame:
    """Serie anual (de la más vieja a la más nueva) para los gráficos de evolución.

    Columnas: ventas y ganancia neta en millones de USD, EPS y márgenes en %.
    """
    inc, cf = raw.get("income"), raw.get("cashflow")
    data = {
        "ventas": _series(inc, "Total Revenue", "Operating Revenue") / 1e6,
        "ganancia_neta": _series(inc, "Net Income", "Net Income Common Stockholders") / 1e6,
        "flujo_libre": _series(cf, "Free Cash Flow") / 1e6,
        "eps": _series(inc, "Diluted EPS", "Basic EPS"),
        "_bruta": _series(inc, "Gross Profit") / 1e6,
        "_operativa": _series(inc, "Operating Income", "EBIT") / 1e6,
    }
    df = pd.DataFrame(data)
    if df.empty:
        return df
    df["margen_bruto"] = df["_bruta"] / df["ventas"] * 100
    df["margen_operativo"] = df["_operativa"] / df["ventas"] * 100
    df["margen_neto"] = df["ganancia_neta"] / df["ventas"] * 100
    df = df.drop(columns=["_bruta", "_operativa"]).dropna(how="all")
    df.index = [d.year if hasattr(d, "year") else d for d in df.index]
    df.index.name = "anio"
    return df
