"""Descarga de datos desde Yahoo Finance (yfinance) con caché local en disco."""

from __future__ import annotations

import os
import pickle
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = Path(os.environ.get("CEDEAR_CACHE_DIR", ROOT / "cache"))
UNIVERSE_FILE = ROOT / "data" / "cedears.csv"


UNIVERSE_COLUMNS = ["ticker", "simbolo_byma", "nombre", "tipo", "ratio", "fuente"]


def load_universe(path: Path | str = UNIVERSE_FILE) -> pd.DataFrame:
    """Lista de CEDEARs. Columnas: ticker (símbolo en Yahoo/EE.UU.), simbolo_byma, nombre,
    tipo (accion/etf), ratio y fuente. Solo ``ticker`` es obligatoria."""
    df = pd.read_csv(path, comment="#", dtype=str).fillna("")
    for col in UNIVERSE_COLUMNS:
        if col not in df.columns:
            df[col] = ""
    df["ticker"] = df["ticker"].str.strip().str.upper()
    df["tipo"] = df["tipo"].str.strip().str.lower().replace("", "accion")
    df = df[df["ticker"] != ""]
    return df.drop_duplicates("ticker").reset_index(drop=True)


def _cache_path(ticker: str) -> Path:
    return CACHE_DIR / f"{ticker.replace('/', '_')}.pkl"


def read_cache(ticker: str, max_age_hours: float | None = None) -> dict[str, Any] | None:
    path = _cache_path(ticker)
    if not path.exists():
        return None
    try:
        with path.open("rb") as fh:
            raw = pickle.load(fh)
    except Exception:
        return None
    if max_age_hours is not None and time.time() - raw.get("fetched_at", 0) > max_age_hours * 3600:
        return None
    return raw


def write_cache(raw: dict[str, Any]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with _cache_path(raw["ticker"]).open("wb") as fh:
        pickle.dump(raw, fh)


def fetch_ticker(ticker: str, retries: int = 2) -> dict[str, Any]:
    """Descarga info y estados contables anuales de un ticker."""
    import yfinance as yf  # import diferido: los tests no lo necesitan

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            t = yf.Ticker(ticker)
            info = t.info or {}
            raw = {
                "ticker": ticker,
                "info": info,
                "income": t.income_stmt,
                "balance": t.balance_sheet,
                "cashflow": t.cashflow,
                "fetched_at": time.time(),
                "error": None,
            }
            if not info or (info.get("quoteType") is None and raw["income"].empty):
                raise ValueError("Yahoo Finance no devolvió datos")
            return raw
        except Exception as exc:  # noqa: BLE001 - yfinance lanza excepciones muy variadas
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    return {"ticker": ticker, "info": {}, "income": None, "balance": None, "cashflow": None,
            "fetched_at": time.time(), "error": str(last_error)}


def get_data(
    tickers: list[str],
    max_age_hours: float = 24,
    force_refresh: bool = False,
    workers: int = 4,
    progress: Callable[[int, int, str], None] | None = None,
) -> dict[str, dict[str, Any]]:
    """Devuelve los datos crudos de cada ticker, usando la caché si está vigente."""
    result: dict[str, dict[str, Any]] = {}
    pending: list[str] = []
    for tk in tickers:
        cached = None if force_refresh else read_cache(tk, max_age_hours)
        if cached is not None and not cached.get("error"):
            result[tk] = cached
        else:
            pending.append(tk)

    done = len(result)
    total = len(tickers)
    if progress:
        progress(done, total, "")
    if not pending:
        return result

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_ticker, tk): tk for tk in pending}
        for fut in as_completed(futures):
            tk = futures[fut]
            raw = fut.result()
            if not raw.get("error"):
                write_cache(raw)
            else:
                # Si falla la descarga, usar una caché vieja antes que nada
                stale = read_cache(tk)
                if stale is not None and not stale.get("error"):
                    raw = stale
            result[tk] = raw
            done += 1
            if progress:
                progress(done, total, tk)
    return result


def cache_timestamp(tickers: list[str]) -> float | None:
    """Fecha de la descarga más vieja en caché, para mostrarla en la interfaz."""
    times = [r["fetched_at"] for tk in tickers if (r := read_cache(tk)) is not None]
    return min(times) if times else None
