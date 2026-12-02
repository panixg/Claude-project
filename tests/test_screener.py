import math
from pathlib import Path

import pandas as pd
import pytest

from cedear_screener.metrics import cagr, compute_metrics
from cedear_screener.screener import build_table, evaluate, load_config, normalize_config

from .fakedata import make_raw, sample_universe

ROOT = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------- metrics

def test_compute_metrics_basic_values():
    m = compute_metrics(make_raw("GOOD"))
    assert m["pe"] == pytest.approx(20)                          # 100 / 5
    assert m["sales_growth_5y"] == pytest.approx(12.47, abs=0.1)  # (1600/1000)^(1/4) - 1
    assert m["eps_growth_5y"] == pytest.approx(13.6, abs=0.1)
    assert m["current_ratio"] == pytest.approx(2)
    assert m["gross_margin"] == pytest.approx(60)
    assert m["operating_margin"] == pytest.approx(30)
    assert m["net_margin"] == pytest.approx(25)
    assert m["lt_debt_equity"] == pytest.approx(0.2)
    assert m["ebitda"] == pytest.approx(560)                     # 1600 * 0.35 en MUSD
    # ROIC = 480 * 0.8 / (240 + 1000 - 100)
    assert m["roic"] == pytest.approx(384 / 1140 * 100)
    assert m["piotroski"] >= 0 and m["piotroski"] <= 9
    assert not math.isnan(m["altman_z"])


def test_negative_eps_has_no_pe():
    m = compute_metrics(make_raw("LOSS", eps=[-1, 1, 2, 3, 4]))
    assert math.isnan(m["pe"])
    assert math.isnan(m["eps_growth_5y"])
    assert m["eps_positive_years"] == 4


def test_negative_equity_has_no_debt_ratio():
    m = compute_metrics(make_raw("NEG", equity=-100))
    assert math.isnan(m["lt_debt_equity"])
    assert math.isnan(m["roe"])


def test_cagr_uses_at_most_five_years():
    dates = pd.to_datetime([f"{y}-12-31" for y in range(2015, 2026)])
    s = pd.Series([100 * 1.1 ** i for i in range(11)], index=dates)
    value, years = cagr(s, max_years=5)
    assert years == pytest.approx(5, abs=0.01)
    assert value == pytest.approx(10, abs=0.01)


def test_missing_statements_do_not_crash():
    m = compute_metrics({"ticker": "X", "info": {"sector": "Technology"}, "income": None,
                         "balance": None, "cashflow": None})
    assert math.isnan(m["roic"]) and math.isnan(m["pe"])


# -------------------------------------------------------------------- screener

@pytest.fixture
def table():
    universe, raws = sample_universe()
    return build_table(universe, raws)


@pytest.fixture
def default_cfg():
    return load_config(ROOT / "configs" / "default.yaml")


def test_default_config_ranks_expected_companies(table, default_cfg):
    res, _ = evaluate(table, default_cfg)
    by_ticker = res.set_index("ticker")
    assert by_ticker.loc["GOOD", "cumple_todo"]
    assert by_ticker.loc["GOOD", "puntaje"] == 100
    assert res.iloc[0]["ticker"] in {"GOOD", "BANK"}
    assert "P/E" in by_ticker.loc["PRICY", "fallas"]
    assert "Margen neto" in by_ticker.loc["LOWMG", "fallas"]
    assert "Deuda LP / PN" in by_ticker.loc["DEBT", "fallas"]
    assert "Crec. ventas 5a" in by_ticker.loc["SHRNK", "fallas"]
    assert by_ticker.loc["ILLQ", "fallas"] == "Current ratio"


def test_sector_exemptions_apply_to_banks(table, default_cfg):
    res, _ = evaluate(table, default_cfg)
    bank = res.set_index("ticker").loc["BANK"]
    assert bank["ok_gross_margin"] == "n/a"
    assert bank["ok_current_ratio"] == "n/a"
    assert bank["cumplidos"].endswith("/4")  # P/E, crec. EPS, crec. ventas y margen neto


def test_sector_relative_mode_lets_good_consumer_company_pass(table, default_cfg):
    cfg = default_cfg
    cfg["filters"]["net_margin"].update(mode="sector_relative", sector_factor=1.0)
    cfg["filters"]["gross_margin"].update(mode="sector_relative", sector_factor=1.0)
    res, bench = evaluate(table, cfg)
    by_ticker = res.set_index("ticker")
    # CONS2 tiene márgenes por encima de la mediana de consumo (aunque < 20% neto)
    assert by_ticker.loc["CONS2", "ok_net_margin"] == "✓"
    assert by_ticker.loc["CONS2", "ok_gross_margin"] == "✓"
    assert by_ticker.loc["CONS4", "ok_net_margin"] == "✗"
    assert bench.loc["Consumer Defensive", "net_margin"] == pytest.approx(5)


def test_sector_relative_threshold_with_negative_benchmark():
    from cedear_screener.screener import thresholds_for
    df = pd.DataFrame({"sector": ["A"], "operating_margin": [-5.0]})
    bench = pd.DataFrame({"operating_margin": [-10.0]}, index=["A"])
    f = normalize_config({"filters": {"operating_margin": {"mode": "sector_relative", "operator": ">",
                                                           "sector_factor": 1.2}}})["filters"]["operating_margin"]
    thr = thresholds_for(df, "operating_margin", f, bench, normalize_config({})["settings"])
    assert thr.iloc[0] == pytest.approx(-8)  # 20% mejor que -10 es -8, no -12


def test_percentile_mode(table, default_cfg):
    cfg = default_cfg
    cfg["filters"]["net_margin"].update(mode="sector_percentile", percentile=40)
    res, _ = evaluate(table, cfg)
    cons = res[res["sector"] == "Consumer Defensive"].set_index("ticker")["ok_net_margin"]
    assert set(cons[cons == "✓"].index) == {"CONS2", "CONS1"}


def test_missing_data_ignore_vs_fail(table, default_cfg):
    table.loc[table["ticker"] == "GOOD", "roic"] = math.nan
    res_fail, _ = evaluate(table, default_cfg)
    assert res_fail.set_index("ticker").loc["GOOD", "ok_roic"] == "s/d"
    assert not res_fail.set_index("ticker").loc["GOOD", "cumple_todo"]
    default_cfg["settings"]["missing_data"] = "ignore"
    res_ign, _ = evaluate(table, default_cfg)
    assert res_ign.set_index("ticker").loc["GOOD", "cumple_todo"]


def test_weights_change_score(table, default_cfg):
    default_cfg["filters"]["pe"]["weight"] = 9
    res, _ = evaluate(table, default_cfg)
    # PRICY solo falla P/E: 9 de 18 puntos
    assert res.set_index("ticker").loc["PRICY", "puntaje"] == pytest.approx(50)


def test_invalid_config_is_rejected():
    with pytest.raises(ValueError):
        normalize_config({"filters": {"inventado": {}}})
    with pytest.raises(ValueError):
        normalize_config({"filters": {"pe": {"operator": "=="}}})


def test_both_presets_load():
    for name in ("default.yaml", "sector_relative.yaml"):
        cfg = load_config(ROOT / "configs" / name)
        assert len(cfg["filters"]) == 23


def test_etfs_and_errors_are_excluded(default_cfg):
    universe, raws = sample_universe()
    universe = pd.concat([universe, pd.DataFrame([{"ticker": "SPY", "nombre": "ETF", "tipo": "etf"},
                                                  {"ticker": "FAIL", "nombre": "x", "tipo": "accion"}])])
    raws["SPY"] = make_raw("SPY")
    raws["FAIL"] = {"ticker": "FAIL", "error": "sin datos"}
    res, _ = evaluate(build_table(universe, raws), default_cfg)
    assert "SPY" not in set(res["ticker"]) and "FAIL" not in set(res["ticker"])
