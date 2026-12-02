"""Datos sintéticos con el mismo formato que devuelve yfinance, para los tests."""

from __future__ import annotations

import time

import pandas as pd

DATES = pd.to_datetime(["2025-12-31", "2024-12-31", "2023-12-31", "2022-12-31", "2021-12-31"])


def _frame(rows: dict[str, list[float]]) -> pd.DataFrame:
    # yfinance devuelve las fechas de la más nueva a la más vieja
    return pd.DataFrame({k: v for k, v in rows.items()}, index=DATES[: len(next(iter(rows.values())))]).T


def make_raw(
    ticker: str,
    sector: str = "Technology",
    revenue: list[float] | None = None,
    eps: list[float] | None = None,
    gross: float = 0.6,
    operating: float = 0.3,
    net: float = 0.25,
    price: float = 100.0,
    lt_debt: float = 200.0,
    equity: float = 1000.0,
    current_assets: float = 500.0,
    current_liabilities: float = 250.0,
    shares: list[float] | None = None,
) -> dict:
    """Valores en millones salvo EPS y precio. Las listas van de la más nueva a la más vieja."""
    revenue = revenue or [1600, 1450, 1300, 1150, 1000]
    eps = eps or [5.0, 4.5, 4.0, 3.5, 3.0]
    shares = shares or [100] * len(revenue)
    n = len(revenue)
    m = 1e6
    income = _frame({
        "Total Revenue": [r * m for r in revenue],
        "Gross Profit": [r * gross * m for r in revenue],
        "Operating Income": [r * operating * m for r in revenue],
        "EBIT": [r * operating * m for r in revenue],
        "EBITDA": [r * (operating + 0.05) * m for r in revenue],
        "Pretax Income": [r * operating * m for r in revenue],
        "Tax Provision": [r * operating * 0.2 * m for r in revenue],
        "Net Income": [r * net * m for r in revenue],
        "Interest Expense": [10 * m] * n,
        "Diluted EPS": eps,
    })
    balance = _frame({
        "Total Assets": [3000 * m] * n,
        "Current Assets": [current_assets * m] * n,
        "Current Liabilities": [current_liabilities * m] * n,
        "Long Term Debt": [lt_debt * m] * n,
        "Total Debt": [lt_debt * 1.2 * m] * n,
        "Stockholders Equity": [equity * m] * n,
        "Cash And Cash Equivalents": [100 * m] * n,
        "Retained Earnings": [800 * m] * n,
        "Total Liabilities Net Minority Interest": [2000 * m] * n,
        "Ordinary Shares Number": [s * m for s in shares],
    })
    cashflow = _frame({
        "Operating Cash Flow": [r * (net + 0.05) * m for r in revenue],
        "Free Cash Flow": [r * net * m for r in revenue],
    })
    info = {
        "longName": f"{ticker} Corp",
        "sector": sector,
        "industry": "Test",
        "country": "United States",
        "quoteType": "EQUITY",
        "currentPrice": price,
        "marketCap": price * shares[0] * m,
        "trailingEps": eps[0],
        "averageVolume": 1_000_000,
        "twoHundredDayAverage": price * 0.9,
    }
    return {"ticker": ticker, "info": info, "income": income, "balance": balance,
            "cashflow": cashflow, "fetched_at": time.time(), "error": None}


def sample_universe() -> tuple[pd.DataFrame, dict[str, dict]]:
    """Universo chico: 6 tecnológicas, 5 de consumo y 1 banco."""
    raws = [
        make_raw("GOOD"),                                              # cumple todo
        make_raw("PRICY", price=200),                                  # P/E 40
        make_raw("LOWMG", gross=0.30, net=0.10),                       # márgenes bajos
        make_raw("DEBT", lt_debt=900),                                 # mucha deuda
        make_raw("SHRNK", revenue=[900, 950, 1000, 1050, 1100], eps=[2, 2.5, 3, 3.5, 4]),
        make_raw("ILLQ", current_assets=200, current_liabilities=300),  # current ratio < 1
        make_raw("CONS1", sector="Consumer Defensive", gross=0.35, operating=0.10, net=0.06, price=50),
        make_raw("CONS2", sector="Consumer Defensive", gross=0.40, operating=0.15, net=0.09, price=60),
        make_raw("CONS3", sector="Consumer Defensive", gross=0.30, operating=0.08, net=0.05, price=70),
        make_raw("CONS4", sector="Consumer Defensive", gross=0.25, operating=0.06, net=0.04, price=40),
        make_raw("CONS5", sector="Consumer Defensive", gross=0.32, operating=0.09, net=0.05, price=55),
        make_raw("BANK", sector="Financial Services", gross=0.0, operating=0.4, net=0.3, price=60),
    ]
    universe = pd.DataFrame({"ticker": [r["ticker"] for r in raws],
                             "nombre": [r["info"]["longName"] for r in raws],
                             "tipo": "accion"})
    return universe, {r["ticker"]: r for r in raws}
