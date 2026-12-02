"""Uso por línea de comandos.

    python cli.py                                  # config por defecto, exporta resultados.xlsx
    python cli.py --config configs/sector_relative.yaml --top 30
    python cli.py --tickers AAPL MSFT KO --refresh
    python cli.py --actualizar-lista               # regenera data/cedears.csv desde Comafi y data912
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

import pandas as pd

from cedear_screener.data import get_data, load_universe
from cedear_screener.export import to_excel
from cedear_screener.local_market import build_local_table, build_universe, save_universe
from cedear_screener.screener import build_table, evaluate, load_config


def main() -> int:
    p = argparse.ArgumentParser(description="Screener fundamental de CEDEARs")
    p.add_argument("--config", default="configs/default.yaml")
    p.add_argument("--out", default="resultados.xlsx", help="archivo Excel de salida (vacío = no exportar)")
    p.add_argument("--top", type=int, default=25, help="cantidad de filas a mostrar")
    p.add_argument("--tickers", nargs="*", help="analizar solo estos tickers")
    p.add_argument("--refresh", action="store_true", help="ignorar la caché y descargar todo de nuevo")
    p.add_argument("--solo-cumplen", action="store_true", help="mostrar solo las que cumplen todos los filtros")
    p.add_argument("--actualizar-lista", action="store_true",
                   help="regenerar data/cedears.csv desde Comafi y data912 y salir")
    args = p.parse_args()

    if args.actualizar_lista:
        new = build_universe(load_universe())
        save_universe(new)
        print(f"Lista actualizada: {len(new)} CEDEARs ({new['fuente'].value_counts().to_dict()})")
        return 0

    cfg = load_config(args.config)
    universe = load_universe()
    if args.tickers:
        wanted = [t.upper() for t in args.tickers]
        universe = universe[universe["ticker"].isin(wanted)]
        missing = set(wanted) - set(universe["ticker"])
        if missing:
            universe = pd.concat([universe, pd.DataFrame({"ticker": sorted(missing), "nombre": "", "tipo": "accion"})])

    def progress(done: int, total: int, tk: str) -> None:
        print(f"\rDescargando datos {done}/{total} {tk:<8}", end="", file=sys.stderr, flush=True)

    raw = get_data(universe["ticker"].tolist(), max_age_hours=cfg["settings"]["cache_hours"],
                   force_refresh=args.refresh, progress=progress)
    print(file=sys.stderr)
    usd = pd.Series({tk: (r.get("info") or {}).get("currentPrice") for tk, r in raw.items()}, dtype=float)
    local, summary = build_local_table(universe, usd)
    if summary["ok_precios"]:
        print(f"CCL de referencia (mediana de los CEDEARs más operados): ${summary['ccl_referencia']:,.2f}",
              file=sys.stderr)
    else:
        print("No se pudieron descargar los precios de BYMA (data912): sin datos locales.", file=sys.stderr)
    table = build_table(universe, raw, local)
    errors = table[table["error"].fillna("") != ""]
    if not errors.empty:
        print(f"Sin datos para {len(errors)} tickers: {', '.join(errors['ticker'])}", file=sys.stderr)

    results, bench = evaluate(table, cfg)
    if args.solo_cumplen:
        results = results[results["cumple_todo"]]

    cols = ["ranking", "ticker", "nombre", "sector", "puntaje", "cumplidos", "premio_ccl", "fallas"]
    with pd.option_context("display.max_colwidth", 45, "display.width", 200):
        print(results[cols].head(args.top).round(1).to_string(index=False))
    n_all = int(results["cumple_todo"].sum())
    print(f"\n{len(results)} empresas analizadas, {n_all} cumplen todos los filtros activos.")

    if args.out:
        to_excel(results, bench, cfg, args.out, fecha=datetime.now())
        print(f"Resultados exportados a {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
