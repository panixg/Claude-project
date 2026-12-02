"""Aplicación de filtros, comparación contra el sector y puntaje."""

from __future__ import annotations

import copy
import math
import operator
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from .metrics import METRICS, compute_metrics

OPERATORS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
MODES = {
    "absolute": "Valor fijo",
    "sector_relative": "Relativo al sector",
    "sector_percentile": "Percentil del sector",
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "sector_benchmark": "median",
    "min_companies_per_sector": 5,
    "missing_data": "fail",
    "include_etfs": False,
    "excluded_sectors": [],
    "excluded_countries": [],
    "min_market_cap_musd": 0,
    "min_volume_ars_mm": 0,
    "cache_hours": 24,
    "sector_exemptions": {},
}

DEFAULT_FILTER: dict[str, Any] = {
    "enabled": True,
    "mode": "absolute",
    "operator": ">",
    "value": 0,
    "sector_factor": 1.0,
    "percentile": 50,
    "weight": 1.0,
}


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

def normalize_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Completa valores por defecto y valida la configuración."""
    cfg = copy.deepcopy(cfg or {})
    settings = {**DEFAULT_SETTINGS, **(cfg.get("settings") or {})}
    if settings["sector_benchmark"] not in ("median", "mean"):
        raise ValueError("settings.sector_benchmark debe ser 'median' o 'mean'")
    if settings["missing_data"] not in ("fail", "ignore"):
        raise ValueError("settings.missing_data debe ser 'fail' o 'ignore'")

    filters: dict[str, dict[str, Any]] = {}
    for key, f in (cfg.get("filters") or {}).items():
        if key not in METRICS:
            raise ValueError(f"Indicador desconocido en filters: '{key}'. Opciones: {', '.join(METRICS)}")
        f = {**DEFAULT_FILTER, **(f or {})}
        if f["operator"] not in OPERATORS:
            raise ValueError(f"Operador inválido en '{key}': {f['operator']}")
        if f["mode"] not in MODES:
            raise ValueError(f"Modo inválido en '{key}': {f['mode']}. Opciones: {', '.join(MODES)}")
        if not 0 < float(f["percentile"]) <= 100:
            raise ValueError(f"percentile de '{key}' debe estar entre 0 y 100")
        filters[key] = f
    return {"settings": settings, "filters": filters}


def load_config(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return normalize_config(yaml.safe_load(fh))


def dump_config(cfg: dict[str, Any]) -> str:
    return yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)


# ---------------------------------------------------------------------------
# Construcción de la tabla de indicadores
# ---------------------------------------------------------------------------

def build_table(universe: pd.DataFrame, raw_data: dict[str, dict[str, Any]],
                local: pd.DataFrame | None = None) -> pd.DataFrame:
    """Una fila por ticker con todos los indicadores calculados.

    ``local``: tabla de mercado argentino indexada por ticker (ver ``local_market.build_local_table``).
    """
    rows = []
    for _, u in universe.iterrows():
        raw = raw_data.get(u["ticker"])
        if raw is None:
            continue
        if raw.get("error"):
            rows.append({"ticker": u["ticker"], "nombre": u.get("nombre", ""), "tipo": u.get("tipo", ""),
                         "sector": "Sin datos", "error": raw["error"]})
            continue
        m = compute_metrics(raw)
        m["nombre"] = m["nombre"] or u.get("nombre", "")
        rows.append({"ticker": u["ticker"], "tipo": u.get("tipo", ""), "fuente": u.get("fuente", ""),
                     "error": "", **m})
    df = pd.DataFrame(rows)
    if local is not None and not local.empty and not df.empty:
        df = df.join(local, on="ticker", rsuffix="_local")
    for key in METRICS:
        if key not in df.columns:
            df[key] = math.nan
    return df


def apply_universe_settings(df: pd.DataFrame, settings: dict[str, Any]) -> pd.DataFrame:
    """Saca ETFs, tickers sin datos, sectores/países excluidos y empresas chicas."""
    out = df[df["error"].fillna("") == ""]
    if not settings["include_etfs"]:
        out = out[(out["tipo"] != "etf") & (out.get("tipo_yahoo", "") != "ETF")]
    if settings["excluded_sectors"]:
        out = out[~out["sector"].isin(settings["excluded_sectors"])]
    if settings["excluded_countries"]:
        out = out[~out["pais"].isin(settings["excluded_countries"])]
    if settings["min_market_cap_musd"]:
        out = out[out["market_cap_musd"].fillna(0) >= float(settings["min_market_cap_musd"])]
    if settings.get("min_volume_ars_mm"):
        out = out[out["volumen_ars_mm"].fillna(0) >= float(settings["min_volume_ars_mm"])]
    return out.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Comparación contra el sector
# ---------------------------------------------------------------------------

def sector_benchmarks(df: pd.DataFrame, metrics: list[str], how: str = "median",
                      min_n: int = 5) -> pd.DataFrame:
    """Promedio/mediana de cada indicador por sector.

    Si un sector tiene menos de ``min_n`` empresas con dato, se usa el valor de todo el universo.
    """
    if df.empty:
        return pd.DataFrame(columns=metrics)
    grouped = df.groupby("sector")[metrics]
    bench = grouped.median() if how == "median" else grouped.mean()
    counts = grouped.count()
    overall = df[metrics].median() if how == "median" else df[metrics].mean()
    for m in metrics:
        bench.loc[counts[m] < min_n, m] = overall[m]
    return bench


def _percentile_thresholds(df: pd.DataFrame, metric: str, op: str, pct: float, min_n: int) -> pd.Series:
    """Umbral para quedar en el ``pct``% mejor del sector (según la dirección del operador)."""
    q = pct / 100 if op in ("<", "<=") else 1 - pct / 100
    overall = df[metric].quantile(q)
    per_sector = df.groupby("sector")[metric].agg(lambda s: s.quantile(q) if s.count() >= min_n else math.nan)
    return df["sector"].map(per_sector).fillna(overall)


def thresholds_for(df: pd.DataFrame, key: str, f: dict[str, Any], bench: pd.DataFrame,
                   settings: dict[str, Any]) -> pd.Series:
    """Umbral aplicable a cada empresa para el filtro ``key``."""
    if f["mode"] == "absolute":
        return pd.Series(float(f["value"]), index=df.index)
    if f["mode"] == "sector_relative":
        b = df["sector"].map(bench[key]) if key in bench else pd.Series(math.nan, index=df.index)
        factor = float(f["sector_factor"])
        # bench + |bench| * (factor - 1): funciona bien aunque el promedio del sector sea negativo
        return b + b.abs() * (factor - 1)
    return _percentile_thresholds(df, key, f["operator"], float(f["percentile"]),
                                  int(settings["min_companies_per_sector"]))


# ---------------------------------------------------------------------------
# Evaluación
# ---------------------------------------------------------------------------

def evaluate(table: pd.DataFrame, cfg: dict[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Aplica los filtros. Devuelve (resultados ordenados por puntaje, referencias por sector)."""
    cfg = normalize_config(cfg)
    settings, filters = cfg["settings"], cfg["filters"]
    df = apply_universe_settings(table, settings)
    active = {k: f for k, f in filters.items() if f["enabled"]}
    bench = sector_benchmarks(df, list(METRICS), settings["sector_benchmark"],
                              int(settings["min_companies_per_sector"]))

    exemptions = settings.get("sector_exemptions") or {}
    weighted_ok = pd.Series(0.0, index=df.index)
    weighted_total = pd.Series(0.0, index=df.index)
    n_ok = pd.Series(0, index=df.index)
    n_applicable = pd.Series(0, index=df.index)
    failures: list[list[str]] = [[] for _ in range(len(df))]

    for key, f in active.items():
        thr = thresholds_for(df, key, f, bench, settings)
        values = df[key].astype(float)
        op = OPERATORS[f["operator"]]
        missing = values.isna() | thr.isna()
        passed = pd.Series([bool(op(v, t)) if not miss else False
                            for v, t, miss in zip(values, thr, missing)], index=df.index)
        exempt = df["sector"].map(lambda s: key in (exemptions.get(s) or [])).astype(bool)
        applicable = ~exempt
        if settings["missing_data"] == "ignore":
            applicable &= ~missing

        status = pd.Series("✗", index=df.index)
        status[passed] = "✓"
        status[missing & ~passed] = "s/d"
        status[~applicable] = "n/a"

        df[f"umbral_{key}"] = thr
        df[f"ok_{key}"] = status
        w = float(f["weight"])
        weighted_ok += (passed & applicable) * w
        weighted_total += applicable * w
        n_ok += (passed & applicable).astype(int)
        n_applicable += applicable.astype(int)
        label = METRICS[key]["label"]
        for i in df.index[applicable & ~passed]:
            failures[i].append(label)

    df["puntaje"] = (100 * weighted_ok / weighted_total.where(weighted_total > 0)).round(1)
    df["cumplidos"] = n_ok.astype(str) + "/" + n_applicable.astype(str)
    df["n_cumplidos"] = n_ok
    df["cumple_todo"] = (n_ok == n_applicable) & (n_applicable > 0)
    df["fallas"] = [", ".join(x) for x in failures]
    sort_cols = ["puntaje", "n_cumplidos"] + (["roic"] if "roic" in df else [])
    df = df.sort_values(sort_cols, ascending=False, na_position="last").reset_index(drop=True)
    df.insert(0, "ranking", range(1, len(df) + 1))
    return df, bench
