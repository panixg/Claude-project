"""Datos del mercado argentino: precios de CEDEARs en pesos, ratios, liquidez y CCL.

Fuentes:
    data912.com      precios de CEDEARs en BYMA, precios en EE.UU. y CCL implícito por CEDEAR
                     (API gratuita mantenida por un particular, sin garantía de disponibilidad)
    comafi.com.ar    lista oficial de programas de CEDEAR de Banco Comafi con su ratio de conversión
    dolarapi.com     cotización del dólar contado con liquidación (CCL)

Todas las descargas tienen caché en disco y si fallan devuelven tablas vacías: el screener
sigue funcionando solo con los datos fundamentales.
"""

from __future__ import annotations

import io
import json
import math
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

import pandas as pd

from .data import CACHE_DIR, UNIVERSE_FILE

DATA912 = "https://data912.com"
COMAFI_URL = "https://www.comafi.com.ar/custodiaglobal/Programas-CEDEARs-2483.note.aspx"
DOLARAPI_CCL = "https://dolarapi.com/v1/dolares/contadoconliqui"
USER_AGENT = "cedear-screener/1.0"

# Cantidad de CEDEARs más líquidos usados para calcular el CCL de referencia
REFERENCE_TOP_N = 30
# Un CCL implícito que se aleja más que esto del de referencia es un dato erróneo
# (por ejemplo, un símbolo de BYMA que en realidad corresponde a otra especie)
MAX_CCL_DEVIATION = 0.4

US_MARKETS = ("new york", "nyse", "nasdaq", "otc us", "arca", "american")


# ---------------------------------------------------------------------------
# Descargas con caché
# ---------------------------------------------------------------------------

def _get(url: str, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _cached(name: str, max_age_minutes: float, loader) -> Any:
    """Devuelve el contenido cacheado si está vigente; si no, lo descarga.

    Si la descarga falla, devuelve la caché vieja (o None si no hay).
    """
    path = CACHE_DIR / f"local_{name}.json"
    cached = None
    if path.exists():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = None
    if cached and time.time() - cached["fetched_at"] < max_age_minutes * 60:
        return cached["data"]
    try:
        data = loader()
    except Exception:  # noqa: BLE001 - red, formato inesperado, etc.
        return cached["data"] if cached else None
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fetched_at": time.time(), "data": data}), encoding="utf-8")
    return data


def local_cache_timestamp() -> float | None:
    path = CACHE_DIR / "local_arg_cedears.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))["fetched_at"]
    except (OSError, ValueError, KeyError):
        return None


def fetch_data912(endpoint: str, max_age_minutes: float = 15) -> pd.DataFrame:
    data = _cached(endpoint.strip("/").replace("/", "_"), max_age_minutes,
                   lambda: json.loads(_get(f"{DATA912}/live/{endpoint}")))
    return pd.DataFrame(data or [])


def fetch_ccl_dolarapi(max_age_minutes: float = 15) -> float:
    data = _cached("dolarapi_ccl", max_age_minutes, lambda: json.loads(_get(DOLARAPI_CCL)))
    try:
        return float(data["venta"])
    except (TypeError, KeyError, ValueError):
        return math.nan


# ---------------------------------------------------------------------------
# Ratios de conversión
# ---------------------------------------------------------------------------

def parse_ratio(text: str) -> float:
    """'10:1' -> 10 (10 CEDEARs = 1 acción); '1:4' -> 0.25."""
    m = re.match(r"\s*([\d.,]+)\s*:\s*([\d.,]+)", str(text))
    if not m:
        return math.nan
    a, b = (float(x.replace(",", ".")) for x in m.groups())
    return a / b if b else math.nan


def yahoo_symbol(ticker: str) -> str:
    """'BRK/B' o 'BRK.B' -> 'BRK-B' (formato de Yahoo Finance); 'VIST US' -> 'VIST'."""
    t = re.sub(r"\s+US$", "", str(ticker).strip().upper())
    return re.sub(r"[/.\s]+", "-", t)


def _foreign_listing(ticker: str) -> bool:
    """True para tickers de bolsas no estadounidenses, como 'BAS GR' (Alemania) o 'SMSN LI' (Londres)."""
    m = re.search(r"\s([A-Z]{2})$", str(ticker).strip().upper())
    return bool(m) and m.group(1) != "US"


def parse_comafi_table(html: str) -> pd.DataFrame:
    tables = pd.read_html(io.StringIO(html))
    for t in tables:
        t.columns = [re.sub(r"\s+", " ", str(c)).strip() for c in t.columns]
        if "Id de mercado" in t.columns and "Ticker en mercado de origen" in t.columns:
            break
    else:
        raise ValueError("No se encontró la tabla de programas en la página de Comafi")
    ratio_col = next(c for c in t.columns if c.startswith("Ratio"))
    t = t[~t["Ticker en mercado de origen"].map(_foreign_listing)]
    out = pd.DataFrame({
        "simbolo_byma": t["Id de mercado"].astype(str).str.strip().str.upper(),
        "ticker": t["Ticker en mercado de origen"].map(yahoo_symbol),
        "nombre": t["Programa de CEDEAR"].astype(str).str.strip().str.title(),
        "ratio": t[ratio_col].map(parse_ratio),
        "tipo": t["Valor sub-yacente"].astype(str).str.contains("ETF", case=False).map({True: "etf", False: "accion"}),
        "mercado": t["Mercado de valor subyacente"].astype(str),
    })
    return out.dropna(subset=["ratio"]).drop_duplicates("simbolo_byma")


def fetch_comafi(max_age_minutes: float = 24 * 60) -> pd.DataFrame:
    data = _cached("comafi", max_age_minutes,
                   lambda: parse_comafi_table(_get(COMAFI_URL).decode("utf-8", "replace")).to_dict("records"))
    return pd.DataFrame(data or [])


def round_ratio(r: float) -> float:
    """Redondea un ratio estimado a un valor 'redondo' (5:1, 1:4, ...)."""
    if not r or math.isnan(r) or r <= 0:
        return math.nan
    return float(round(r)) if r >= 1 else 1 / round(1 / r)


# ---------------------------------------------------------------------------
# Tabla de mercado local
# ---------------------------------------------------------------------------

def reference_ccl(ccl: pd.DataFrame) -> float:
    """Mediana del CCL implícito de los CEDEARs más operados (el 'CCL de CEDEARs')."""
    if ccl.empty:
        return math.nan
    ced = ccl[(ccl["arg_panel"] == "cedear") & ccl["CCL_mark"].notna()]
    top = ced.sort_values("ars_volume", ascending=False).head(REFERENCE_TOP_N)
    return float(top["CCL_mark"].median()) if not top.empty else math.nan


def build_local_table(universe: pd.DataFrame, usd_prices: pd.Series | None = None,
                      max_age_minutes: float = 15) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Datos de mercado local por ticker de Yahoo.

    ``usd_prices``: precio en USD por ticker (de Yahoo) para calcular el CCL implícito
    de los CEDEARs que data912 no cubre.
    Devuelve (tabla indexada por ticker, resumen con el CCL de referencia y estado de las fuentes).
    """
    arg = fetch_data912("arg_cedears", max_age_minutes)
    ccl = fetch_data912("ccl", max_age_minutes)
    ccl_ref = reference_ccl(ccl)
    ccl_api = fetch_ccl_dolarapi(max_age_minutes)
    if math.isnan(ccl_ref):
        ccl_ref = ccl_api
    summary = {"ccl_referencia": ccl_ref, "ccl_dolarapi": ccl_api,
               "ok_precios": not arg.empty, "ok_ccl": not ccl.empty}

    cols = ["simbolo_byma", "ratio", "precio_ars", "variacion_dia", "volumen_ars_mm",
            "ccl_implicito", "premio_ccl"]
    if universe.empty:
        return pd.DataFrame(columns=cols), summary

    u = universe.set_index("ticker")
    sym = u["simbolo_byma"] if "simbolo_byma" in u else pd.Series(u.index, index=u.index)
    sym = sym.replace("", pd.NA).fillna(pd.Series(u.index.str.replace("-", ""), index=u.index))
    out = pd.DataFrame(index=u.index)
    out["simbolo_byma"] = sym
    out["ratio"] = pd.to_numeric(u["ratio"], errors="coerce") if "ratio" in u else math.nan

    if not arg.empty:
        prices = arg.drop_duplicates("symbol").set_index("symbol")
        out["precio_ars"] = sym.map(prices["c"]).astype(float)
        out["variacion_dia"] = sym.map(prices["pct_change"]).astype(float)
        out["volumen_ars_mm"] = (sym.map(prices["c"]) * sym.map(prices["v"])).astype(float) / 1e6
    else:
        out[["precio_ars", "variacion_dia", "volumen_ars_mm"]] = math.nan

    # CCL implícito: primero el de data912; si no, precio en pesos x ratio / precio en USD
    implied = pd.Series(math.nan, index=out.index)
    if not ccl.empty:
        c = ccl[ccl["arg_panel"] == "cedear"].drop_duplicates("ticker_ar").set_index("ticker_ar")
        implied = sym.map(c["CCL_mark"]).astype(float)
        vol = sym.map(c["ars_volume"]).astype(float) / 1e6
        out["volumen_ars_mm"] = vol.fillna(out["volumen_ars_mm"])
    if usd_prices is not None:
        usd = usd_prices.reindex(out.index).astype(float)
        computed = out["precio_ars"] * out["ratio"] / usd
        implied = implied.fillna(computed.where(usd > 0))
    if "fuente" in u:
        # con ratio estimado a partir del propio CCL, el premio no tiene sentido
        implied = implied.where(u["fuente"].reindex(out.index) != "estimado")
    out["ccl_implicito"] = implied
    if ccl_ref and not math.isnan(ccl_ref):
        bad = (implied / ccl_ref - 1).abs() > MAX_CCL_DEVIATION
        out.loc[bad, ["precio_ars", "variacion_dia", "volumen_ars_mm", "ccl_implicito"]] = math.nan
    out["premio_ccl"] = ((out["ccl_implicito"] / ccl_ref - 1) * 100
                         if ccl_ref and not math.isnan(ccl_ref) else math.nan)
    return out[cols], summary


# ---------------------------------------------------------------------------
# Actualización automática del universo
# ---------------------------------------------------------------------------

def build_universe(existing: pd.DataFrame | None = None) -> pd.DataFrame:
    """Arma la lista de CEDEARs combinando Comafi, data912 y la lista actual.

    - Comafi: programas con subyacente en EE.UU., con ratio oficial.
    - data912: CEDEARs con CCL implícito publicado (incluye otros emisores); el ratio
      se deduce de los precios y se redondea.
    - Filas de la lista actual con fuente 'manual' se conservan siempre.
    """
    comafi = fetch_comafi(max_age_minutes=0)
    ccl = fetch_data912("ccl", max_age_minutes=0)
    arg = fetch_data912("arg_cedears", max_age_minutes=0)
    usa = pd.concat([fetch_data912("usa_stocks", max_age_minutes=0),
                     fetch_data912("usa_adrs", max_age_minutes=0)], ignore_index=True)
    if comafi.empty and ccl.empty:
        raise RuntimeError("No se pudo descargar ninguna fuente (Comafi / data912)")

    rows: dict[str, dict[str, Any]] = {}
    if not comafi.empty:
        us = comafi[comafi["mercado"].str.lower().str.contains("|".join(US_MARKETS))]
        for r in us.itertuples():
            rows[r.ticker] = {"ticker": r.ticker, "simbolo_byma": r.simbolo_byma, "nombre": r.nombre,
                              "tipo": r.tipo, "ratio": r.ratio, "fuente": "comafi"}

    if not ccl.empty and not arg.empty and not usa.empty:
        ars = arg.drop_duplicates("symbol").set_index("symbol")["c"]
        usd = usa.drop_duplicates("symbol").set_index("symbol")["c"]
        ced = ccl[ccl["arg_panel"] == "cedear"].drop_duplicates("ticker_ar")
        for r in ced.itertuples():
            tk = yahoo_symbol(r.ticker_usa)
            if tk in rows:
                continue
            p_ars, p_usd = ars.get(r.ticker_ar, math.nan), usd.get(r.ticker_usa, math.nan)
            ratio = round_ratio(r.CCL_close * p_usd / p_ars) if p_ars and p_usd else math.nan
            rows[tk] = {"ticker": tk, "simbolo_byma": r.ticker_ar, "nombre": "", "tipo": "accion",
                        "ratio": ratio, "fuente": "data912"}

    if existing is not None and not existing.empty:
        for r in existing.fillna("").to_dict("records"):
            tk = r["ticker"]
            if r.get("fuente") == "manual" or tk not in rows:
                merged = {**rows.get(tk, {}), **{k: v for k, v in r.items() if v not in ("", None)}}
                merged.setdefault("fuente", "manual" if r.get("fuente") == "manual" else "lista anterior")
                rows[tk] = {"ticker": tk, **merged}
            elif not rows[tk].get("nombre"):
                rows[tk]["nombre"] = r.get("nombre", "")

    df = pd.DataFrame(rows.values())
    df["ratio"] = pd.to_numeric(df["ratio"], errors="coerce")

    # CEDEARs sin ratio conocido (otros emisores): se estima con el CCL de referencia.
    # El premio contra el CCL de estos no se calcula, porque sería circular.
    if not arg.empty and not usa.empty:
        ars = arg.drop_duplicates("symbol").set_index("symbol")["c"]
        usd = usa.drop_duplicates("symbol").set_index("symbol")["c"]
        ccl_ref = reference_ccl(ccl)
        for i in df.index[df["ratio"].isna()]:
            tk = df.at[i, "ticker"]
            sym = df.at[i, "simbolo_byma"] if isinstance(df.at[i, "simbolo_byma"], str) and df.at[i, "simbolo_byma"] \
                else tk.replace("-", "")
            p_ars = float(ars.get(sym, math.nan))
            p_usd = float(usd.get(tk.replace("-", "."), usd.get(tk, math.nan)))
            if p_ars > 0 and p_usd > 0 and ccl_ref > 0:
                df.at[i, "simbolo_byma"] = sym
                df.at[i, "ratio"] = round_ratio(ccl_ref * p_usd / p_ars)
                df.at[i, "fuente"] = "estimado"
    df["ratio"] = df["ratio"].round(4)
    cols = ["ticker", "simbolo_byma", "nombre", "tipo", "ratio", "fuente"]
    return df[cols].sort_values(["tipo", "ticker"]).reset_index(drop=True)


HEADER = """# Lista de CEDEARs (activo subyacente con cotización en EE.UU.)
# ticker       símbolo en Yahoo Finance / EE.UU.
# simbolo_byma símbolo del CEDEAR en BYMA (en pesos)
# ratio        cantidad de CEDEARs equivalentes a 1 acción (0.25 = 1 CEDEAR equivale a 4 acciones)
# fuente       comafi (ratio oficial) | data912 (ratio deducido del CCL publicado por data912) |
#              estimado (ratio deducido con el CCL de referencia; verificarlo) | manual (agregado a mano,
#              se conserva al actualizar) | lista anterior (no aparece en las fuentes automáticas)
# Se regenera con:  python cli.py --actualizar-lista   (o el botón de la app)
"""


def save_universe(df: pd.DataFrame, path: Path | str = UNIVERSE_FILE) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(HEADER)
        df.to_csv(fh, index=False)
