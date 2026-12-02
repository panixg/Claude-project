import math

import pandas as pd
import pytest

from cedear_screener import local_market as lm
from cedear_screener.metrics import annual_history
from cedear_screener.screener import build_table, evaluate, normalize_config

from .fakedata import make_raw


def test_parse_ratio():
    assert lm.parse_ratio("10:1") == 10
    assert lm.parse_ratio("1:4") == 0.25
    assert lm.parse_ratio(" 120 : 1 ") == 120
    assert math.isnan(lm.parse_ratio("s/d"))


def test_yahoo_symbol():
    assert lm.yahoo_symbol("BRK/B") == "BRK-B"
    assert lm.yahoo_symbol("brk.b") == "BRK-B"
    assert lm.yahoo_symbol("AAPL") == "AAPL"
    assert lm.yahoo_symbol("VIST US") == "VIST"
    assert lm._foreign_listing("BAS GR") and not lm._foreign_listing("VIST US")


def test_round_ratio():
    assert lm.round_ratio(4.97) == 5
    assert lm.round_ratio(0.2502) == 0.25
    assert math.isnan(lm.round_ratio(float("nan")))


COMAFI_HTML = """<table><tr><th>Programa de CEDEAR</th><th>Ratio Cedear / valor sub-yacente</th>
<th>Id de mercado</th><th>Ticker en mercado de origen</th><th>Valor sub-yacente</th>
<th>Mercado de valor subyacente</th></tr>
<tr><td>BERKSHIRE HATHAWAY INC-CL B</td><td>22:1</td><td>BRKB</td><td>BRK/B</td><td>Acción ordinaria</td><td>New York</td></tr>
<tr><td>AMBEV SA-ADR</td><td>1:3</td><td>ABEV</td><td>ABEV</td><td>ADR</td><td>New York</td></tr>
<tr><td>BASF SE</td><td>2:1</td><td>BAS</td><td>BAS GR</td><td>Acción ordinaria</td><td>OTC US</td></tr>
<tr><td>ISHARES BITCOIN TRUST</td><td>10:1</td><td>IBIT</td><td>IBIT</td><td>ETF Share</td><td>NASDAQ GM</td></tr>
</table>"""


def test_parse_comafi_table():
    df = lm.parse_comafi_table(COMAFI_HTML).set_index("ticker")
    assert df.loc["BRK-B", "simbolo_byma"] == "BRKB"
    assert df.loc["BRK-B", "ratio"] == 22
    assert df.loc["ABEV", "ratio"] == pytest.approx(1 / 3)
    assert df.loc["IBIT", "tipo"] == "etf"
    assert "BAS-GR" not in df.index


@pytest.fixture
def fake_sources(monkeypatch):
    arg = pd.DataFrame([
        {"symbol": "AAPL", "c": 30000.0, "v": 1000.0, "pct_change": 1.0},
        {"symbol": "BRKB", "c": 40000.0, "v": 500.0, "pct_change": -0.5},
        {"symbol": "XYZ", "c": 5000.0, "v": 10.0, "pct_change": 0.0},
        {"symbol": "BAC", "c": 7.26, "v": 1.0, "pct_change": 7.7},  # en realidad es Boeing en dólar cable
    ])
    ccl = pd.DataFrame([
        {"ticker_usa": "AAPL", "ticker_ar": "AAPL", "CCL_mark": 1750.0, "ars_volume": 2e9, "arg_panel": "cedear"},
        {"ticker_usa": "KO", "ticker_ar": "KO", "CCL_mark": 1760.0, "ars_volume": 1e9, "arg_panel": "cedear"},
        {"ticker_usa": "GGAL", "ticker_ar": "GGAL", "CCL_mark": 1700.0, "ars_volume": 5e9, "arg_panel": "stock"},
    ])
    monkeypatch.setattr(lm, "fetch_data912", lambda ep, *a, **k: {"arg_cedears": arg, "ccl": ccl}[ep])
    monkeypatch.setattr(lm, "fetch_ccl_dolarapi", lambda *a, **k: 1748.0)


def test_build_local_table(fake_sources):
    universe = pd.DataFrame([
        {"ticker": "AAPL", "simbolo_byma": "AAPL", "ratio": "20", "fuente": "comafi"},
        {"ticker": "BRK-B", "simbolo_byma": "BRKB", "ratio": "22", "fuente": "comafi"},
        {"ticker": "XYZ", "simbolo_byma": "XYZ", "ratio": "20", "fuente": "estimado"},
        {"ticker": "NOPE", "simbolo_byma": "", "ratio": "", "fuente": ""},
        {"ticker": "BAC", "simbolo_byma": "BAC", "ratio": "4", "fuente": "comafi"},
    ])
    usd = pd.Series({"AAPL": 280.0, "BRK-B": 500.0, "XYZ": 60.0, "BAC": 50.0})
    local, summary = lm.build_local_table(universe, usd)
    # Referencia: mediana de los CEDEARs (no incluye GGAL, que es una acción local)
    assert summary["ccl_referencia"] == pytest.approx(1755)
    assert local.loc["AAPL", "ccl_implicito"] == 1750           # el de data912
    assert local.loc["AAPL", "volumen_ars_mm"] == 2000
    assert local.loc["BRK-B", "ccl_implicito"] == pytest.approx(40000 * 22 / 500)  # calculado
    assert local.loc["BRK-B", "premio_ccl"] == pytest.approx((1760 / 1755 - 1) * 100)
    assert local.loc["BRK-B", "volumen_ars_mm"] == pytest.approx(20)
    assert math.isnan(local.loc["XYZ", "premio_ccl"])           # ratio estimado: no se calcula
    assert math.isnan(local.loc["NOPE", "precio_ars"])
    assert math.isnan(local.loc["BAC", "precio_ars"]) and math.isnan(local.loc["BAC", "premio_ccl"])


def test_local_sources_down(monkeypatch):
    monkeypatch.setattr(lm, "fetch_data912", lambda *a, **k: pd.DataFrame())
    monkeypatch.setattr(lm, "fetch_ccl_dolarapi", lambda *a, **k: math.nan)
    local, summary = lm.build_local_table(pd.DataFrame([{"ticker": "AAPL"}]))
    assert not summary["ok_precios"]
    assert local["premio_ccl"].isna().all()


def test_local_metrics_can_be_filtered():
    universe = pd.DataFrame({"ticker": ["A", "B"], "nombre": "", "tipo": "accion"})
    raws = {"A": make_raw("A"), "B": make_raw("B")}
    local = pd.DataFrame({"volumen_ars_mm": [100.0, 5.0], "premio_ccl": [1.0, 6.0]}, index=["A", "B"])
    cfg = normalize_config({"filters": {
        "volumen_ars_mm": {"operator": ">", "value": 50},
        "premio_ccl": {"operator": "<", "value": 3},
    }})
    res, _ = evaluate(build_table(universe, raws, local), cfg)
    r = res.set_index("ticker")
    assert r.loc["A", "cumple_todo"] and r.loc["B", "puntaje"] == 0
    cfg["settings"]["min_volume_ars_mm"] = 10
    res, _ = evaluate(build_table(universe, raws, local), cfg)
    assert list(res["ticker"]) == ["A"]


def test_annual_history():
    h = annual_history(make_raw("A"))
    assert list(h.index) == [2021, 2022, 2023, 2024, 2025]
    assert h.loc[2025, "ventas"] == pytest.approx(1600)
    assert h.loc[2021, "margen_neto"] == pytest.approx(25)
    assert annual_history({"income": None, "cashflow": None}).empty
