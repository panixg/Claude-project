"""Exportación de resultados a Excel."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

import pandas as pd

from .metrics import METRICS
from .screener import MODES

INFO_COLS = ["ranking", "ticker", "simbolo_byma", "nombre", "sector", "industria", "pais", "puntaje",
             "cumplidos", "cumple_todo", "fallas", "precio_usd", "market_cap_musd", "precio_ars", "ratio",
             "volumen_ars_mm", "premio_ccl"]


def results_view(results: pd.DataFrame, cfg: dict[str, Any], show_all_metrics: bool = False) -> pd.DataFrame:
    """Tabla para mostrar: columnas descriptivas + indicadores (activos o todos) con nombres legibles."""
    active = [k for k, f in cfg["filters"].items() if f["enabled"]]
    keys = list(METRICS) if show_all_metrics else active
    cols = [c for c in INFO_COLS if c in results.columns and c not in keys] + keys
    view = results[cols].copy()
    for k in keys:
        view[k] = view[k].astype(float).round(2)
    return view.rename(columns={k: METRICS[k]["label"] for k in keys})


def filters_table(cfg: dict[str, Any]) -> pd.DataFrame:
    rows = []
    for k, f in cfg["filters"].items():
        rows.append({"indicador": METRICS[k]["label"], "clave": k, "activo": f["enabled"],
                     "modo": MODES[f["mode"]], "operador": f["operator"], "valor": f["value"],
                     "factor sector": f["sector_factor"], "percentil": f["percentile"], "peso": f["weight"],
                     "descripción": METRICS[k]["desc"]})
    return pd.DataFrame(rows)


def to_excel(results: pd.DataFrame, bench: pd.DataFrame, cfg: dict[str, Any],
             path: str | io.BytesIO, fecha: datetime | None = None) -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        results_view(results, cfg).to_excel(xw, sheet_name="Ranking", index=False)
        results_view(results, cfg, show_all_metrics=True).to_excel(xw, sheet_name="Todos los indicadores",
                                                                   index=False)
        ok_cols = ["ticker"] + [c for c in results.columns if c.startswith("ok_") or c.startswith("umbral_")]
        results[ok_cols].to_excel(xw, sheet_name="Detalle filtros", index=False)
        bench.rename(columns={k: v["label"] for k, v in METRICS.items()}).round(2).to_excel(
            xw, sheet_name="Referencia sectores")
        ft = filters_table(cfg)
        ft.loc[len(ft)] = {"indicador": f"Generado: {(fecha or datetime.now()):%Y-%m-%d %H:%M}"}
        ft.to_excel(xw, sheet_name="Configuración", index=False)
        for ws in xw.book.worksheets:
            for col in ws.columns:
                width = max(len(str(c.value or "")) for c in col[:50])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 45)
            ws.freeze_panes = "C2" if ws.title in ("Ranking", "Todos los indicadores") else "A2"
