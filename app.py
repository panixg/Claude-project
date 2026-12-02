"""Interfaz web del screener. Ejecutar con:  streamlit run app.py"""

from __future__ import annotations

import base64
import io
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from cedear_screener import charts
from cedear_screener.data import cache_timestamp, get_data, load_universe, read_cache
from cedear_screener.export import results_view, to_excel
from cedear_screener.local_market import build_local_table, build_universe, local_cache_timestamp, save_universe
from cedear_screener.metrics import METRICS, annual_history
from cedear_screener.screener import MODES, build_table, dump_config, evaluate, load_config, normalize_config

ROOT = Path(__file__).resolve().parent
CONFIG_DIR = ROOT / "configs"
ASSETS = ROOT / "assets"
MODE_BY_LABEL = {v: k for k, v in MODES.items()}

st.set_page_config(page_title="Warrencito · Screener de CEDEARs", page_icon=str(ASSETS / "favicon.png"),
                   layout="wide")
HEADER_IMG = base64.b64encode((ASSETS / "warrencito.webp").read_bytes()).decode()

HEADER_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Press+Start+2P&display=swap');
.wz-header { display: flex; align-items: center; gap: 1.25rem; flex-wrap: wrap; margin: 0.5rem 0 1.25rem; }
.wz-art { width: 168px; height: 168px; border-radius: 16px; overflow: hidden; flex-shrink: 0;
          box-shadow: 0 0 0 3px #4c8a2b, 0 6px 18px rgba(0, 0, 0, 0.18); }
.wz-art img { width: 100%; height: 100%; object-fit: cover; display: block; }
.wz-title { font-family: 'Press Start 2P', monospace; font-size: clamp(1.6rem, 4vw, 2.6rem);
            line-height: 1.2; margin: 0; padding: 0; letter-spacing: 0.02em; }
.wz-sub { margin: 0.6rem 0 0; font-size: 1.05rem; opacity: 0.7; }
.wz-side { font-family: 'Press Start 2P', monospace; font-size: 1rem; margin: 0.5rem 0 1rem; }
</style>
"""
st.markdown(HEADER_CSS, unsafe_allow_html=True)


# ----------------------------------------------------------------------------- datos

@st.cache_data(show_spinner=False)
def load_raw(tickers: tuple[str, ...], cache_hours: float, refresh_token: int) -> dict:
    bar = st.progress(0.0, text="Descargando datos de Yahoo Finance…")

    def progress(done: int, total: int, tk: str) -> None:
        bar.progress(done / max(total, 1), text=f"Descargando datos fundamentales {done}/{total} {tk}")

    raw = get_data(list(tickers), max_age_hours=cache_hours, force_refresh=refresh_token > 0,
                   progress=progress)
    bar.empty()
    return raw


@st.cache_data(show_spinner="Descargando precios de BYMA…", ttl=15 * 60)
def load_local(universe: pd.DataFrame, usd_prices: pd.Series, refresh_token: int):
    return build_local_table(universe, usd_prices, max_age_minutes=0 if refresh_token else 15)


# ----------------------------------------------------------------------- configuración

st.sidebar.markdown('<p class="wz-side">🧉 Warrencito</p>', unsafe_allow_html=True)
presets = sorted(p.name for p in CONFIG_DIR.glob("*.yaml"))
preset = st.sidebar.selectbox("Configuración base", presets,
                              index=presets.index("default.yaml") if "default.yaml" in presets else 0)
uploaded = st.sidebar.file_uploader("…o cargá tu propia configuración (.yaml)", type=["yaml", "yml"])
if uploaded is not None:
    import yaml
    base_cfg = normalize_config(yaml.safe_load(uploaded.getvalue()))
    editor_key = f"upload-{uploaded.name}-{uploaded.size}"
else:
    base_cfg = load_config(CONFIG_DIR / preset)
    editor_key = preset
settings = dict(base_cfg["settings"])

with st.sidebar.expander("Opciones generales", expanded=False):
    settings["sector_benchmark"] = st.radio(
        "Referencia del sector", ["median", "mean"],
        index=["median", "mean"].index(settings["sector_benchmark"]), horizontal=True,
        format_func={"median": "Mediana", "mean": "Promedio"}.get)
    settings["missing_data"] = st.radio(
        "Si falta un dato", ["fail", "ignore"], index=["fail", "ignore"].index(settings["missing_data"]),
        format_func={"fail": "Cuenta como no cumplido", "ignore": "Se ignora ese filtro"}.get)
    settings["min_market_cap_musd"] = st.number_input(
        "Capitalización mínima (millones USD)", min_value=0.0, step=500.0,
        value=float(settings["min_market_cap_musd"]))
    settings["min_companies_per_sector"] = st.number_input(
        "Mínimo de empresas para comparar contra el sector", min_value=1, step=1,
        value=int(settings["min_companies_per_sector"]),
        help="Si un sector tiene menos empresas, se compara contra todo el universo.")
    settings["min_volume_ars_mm"] = st.number_input(
        "Volumen mínimo en BYMA (millones de pesos)", min_value=0.0, step=10.0,
        value=float(settings.get("min_volume_ars_mm", 0)),
        help="Monto operado en la última rueda. Sirve para descartar CEDEARs que casi no se operan.")
    settings["include_etfs"] = st.checkbox("Incluir ETFs", value=bool(settings["include_etfs"]))

st.markdown(
    f'''<div class="wz-header"><div class="wz-art"><img src="data:image/webp;base64,{HEADER_IMG}"
    alt="Warrencito: Warren Buffett en pixel art tomando mate"></div>
    <div><div class="wz-title" role="heading" aria-level="1">Warrencito</div><p class="wz-sub">Screener fundamental de CEDEARs</p></div></div>''',
    unsafe_allow_html=True,
)
filters_box = st.expander("⚙️ Filtros: editá la tabla directamente", expanded=True)
filter_rows = pd.DataFrame([
    {"clave": k, "Indicador": METRICS[k]["label"], "Activo": f["enabled"], "Modo": MODES[f["mode"]],
     "Op.": f["operator"], "Valor": float(f["value"]), "Factor sector": float(f["sector_factor"]),
     "Percentil": float(f["percentile"]), "Peso": float(f["weight"])}
    for k, f in base_cfg["filters"].items()
]).set_index("clave")
edited = filters_box.data_editor(
    filter_rows, key=f"filters-{editor_key}", hide_index=True, width="stretch",
    disabled=["Indicador"],
    column_config={
        "Activo": st.column_config.CheckboxColumn(width="small"),
        "Modo": st.column_config.SelectboxColumn(options=list(MODES.values()), required=True),
        "Op.": st.column_config.SelectboxColumn(options=["<", "<=", ">", ">="], required=True, width="small"),
        "Valor": st.column_config.NumberColumn(help="Umbral para el modo 'Valor fijo'. Porcentajes en %."),
        "Factor sector": st.column_config.NumberColumn(
            help="Modo 'Relativo al sector': 1.2 = 20% mejor que el sector; 0.8 = 20% peor.", step=0.05),
        "Percentil": st.column_config.NumberColumn(
            help="Modo 'Percentil del sector': 30 = estar en el 30% mejor del sector.",
            min_value=1, max_value=100),
        "Peso": st.column_config.NumberColumn(min_value=0, max_value=100, step=0.5),
    },
)
cfg = normalize_config({
    "settings": settings,
    "filters": {
        k: {"enabled": bool(r["Activo"]), "mode": MODE_BY_LABEL[r["Modo"]], "operator": r["Op."],
            "value": float(r["Valor"]), "sector_factor": float(r["Factor sector"]),
            "percentile": float(r["Percentil"]), "weight": float(r["Peso"])}
        for k, r in edited.iterrows()
    },
})
st.sidebar.download_button("💾 Guardar configuración (.yaml)", dump_config(cfg),
                           file_name="mi_configuracion.yaml", mime="text/yaml")

# ------------------------------------------------------------------------------ datos

universe = load_universe()
if not settings["include_etfs"]:
    universe = universe[universe["tipo"] != "etf"]
tickers = tuple(universe["ticker"])

if "refresh" not in st.session_state:
    st.session_state.refresh = 0
if st.sidebar.button("🔄 Volver a descargar los datos"):
    st.session_state.refresh += 1
    load_raw.clear()
    load_local.clear()
if st.sidebar.button("📋 Actualizar lista de CEDEARs",
                     help="Regenera data/cedears.csv con la lista oficial de Comafi y los CEDEARs que cotizan "
                          "en BYMA. Los agregados a mano (fuente = manual) se conservan."):
    with st.spinner("Descargando la lista de CEDEARs…"):
        try:
            new_universe = build_universe(load_universe())
            save_universe(new_universe)
            st.sidebar.success(f"Lista actualizada: {len(new_universe)} CEDEARs.")
            load_local.clear()
            st.rerun()
        except Exception as exc:  # noqa: BLE001
            st.sidebar.error(f"No se pudo actualizar la lista: {exc}")

raw = load_raw(tickers, float(settings["cache_hours"]), st.session_state.refresh)
usd_prices = pd.Series({tk: (r.get("info") or {}).get("currentPrice") for tk, r in raw.items()}, dtype=float)
local, local_summary = load_local(universe, usd_prices, st.session_state.refresh)
table = build_table(universe, raw, local)
results, bench = evaluate(table, cfg)
errors = table[table["error"].fillna("") != ""]

ts, ts_local = cache_timestamp(list(tickers)), local_cache_timestamp()
sources = [f"Yahoo Finance ({datetime.fromtimestamp(ts):%d/%m %H:%M})" if ts else "Yahoo Finance"]
if local_summary["ok_precios"]:
    sources.append(f"BYMA vía data912 ({datetime.fromtimestamp(ts_local):%d/%m %H:%M})" if ts_local
                   else "BYMA vía data912")
st.caption("Fuentes: " + " · ".join(sources) + " · ratios: Comafi")
if not local_summary["ok_precios"]:
    st.warning("No se pudieron descargar los precios de BYMA (data912). Se muestran solo los datos fundamentales.")
if not errors.empty:
    with st.expander(f"⚠️ Sin datos para {len(errors)} tickers"):
        st.write(", ".join(errors["ticker"]))
        st.caption("Puede ser un ticker mal escrito en data/cedears.csv o un límite temporal de Yahoo. "
                   "Probá volver a descargar más tarde.")

active = [k for k, f in cfg["filters"].items() if f["enabled"]]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Empresas analizadas", len(results))
c2.metric("Cumplen todos los filtros", int(results["cumple_todo"].sum()) if len(results) else 0)
c3.metric("Filtros activos", len(active))
ccl_ref = local_summary["ccl_referencia"]
c4.metric("CCL de referencia", f"$ {ccl_ref:,.2f}" if pd.notna(ccl_ref) else "s/d",
          help="Mediana del CCL implícito de los 30 CEDEARs más operados. "
               + (f"Dólar CCL según dolarapi: $ {local_summary['ccl_dolarapi']:,.2f}"
                  if pd.notna(local_summary["ccl_dolarapi"]) else ""))

tab_rank, tab_detail, tab_map, tab_sector, tab_help = st.tabs(
    ["🏆 Ranking", "🔍 Detalle por empresa", "🗺️ Mapa", "🏭 Sectores", "ℹ️ Indicadores"])

# ---------------------------------------------------------------------------- ranking
with tab_rank:
    f1, f2, f3, f4 = st.columns([2, 1, 1, 1])
    sectors = sorted(results["sector"].dropna().unique()) if len(results) else []
    sel_sectors = f1.multiselect("Sectores", sectors, placeholder="Todos")
    min_score = f2.slider("Puntaje mínimo", 0, 100, 0, step=5)
    only_all = f3.toggle("Solo las que cumplen todo")
    all_metrics = f4.toggle("Ver todos los indicadores")

    view = results
    if sel_sectors:
        view = view[view["sector"].isin(sel_sectors)]
    view = view[view["puntaje"].fillna(0) >= min_score]
    if only_all:
        view = view[view["cumple_todo"]]

    shown = results_view(view, cfg, show_all_metrics=all_metrics).drop(columns=["industria", "cumple_todo"])
    st.dataframe(
        shown, hide_index=True, width="stretch", height=600,
        column_config={
            "ranking": st.column_config.NumberColumn("#", width="small"),
            "puntaje": st.column_config.ProgressColumn("Puntaje", min_value=0, max_value=100, format="%.0f"),
            "simbolo_byma": st.column_config.TextColumn("BYMA"),
            "precio_usd": st.column_config.NumberColumn("Precio USD", format="%.2f"),
            "market_cap_musd": st.column_config.NumberColumn("Cap. (MUSD)", format="%,.0f"),
            "precio_ars": st.column_config.NumberColumn("Precio CEDEAR $", format="%,.2f"),
            "ratio": st.column_config.NumberColumn("Ratio", format="%.2f",
                                                   help="CEDEARs equivalentes a 1 acción"),
            "volumen_ars_mm": st.column_config.NumberColumn("Volumen BYMA (M$)", format="%,.1f"),
            "premio_ccl": st.column_config.NumberColumn(
                "Premio vs CCL %", format="%+.2f",
                help="Positivo: el CEDEAR está caro respecto de la acción en EE.UU. Negativo: barato."),
            "fallas": st.column_config.TextColumn("No cumple", width="medium"),
        },
    )
    buf = io.BytesIO()
    to_excel(view, bench, cfg, buf)
    st.download_button("📥 Descargar Excel", buf.getvalue(), file_name=f"cedears_{datetime.now():%Y%m%d}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ---------------------------------------------------------------------------- detalle
with tab_detail:
    if results.empty:
        st.info("No hay empresas para mostrar.")
    else:
        options = results["ticker"].tolist()
        tk = st.selectbox("Empresa", options,
                          format_func=lambda t: f"{t} · {results.set_index('ticker').loc[t, 'nombre']}")
        row = results.set_index("ticker").loc[tk]
        st.subheader(f"{row['nombre']} ({tk})")
        st.caption(f"{row['sector']} · {row['industria']} · {row['pais']} · "
                   f"Puntaje {row['puntaje']:.0f} · cumple {row['cumplidos']}")

        def fmt(v, pattern):
            return pattern.format(v) if pd.notna(v) else "s/d"

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric(f"CEDEAR {row.get('simbolo_byma') or ''}", fmt(row.get("precio_ars"), "$ {:,.2f}"),
                  fmt(row.get("variacion_dia"), "{:+.2f}%") if pd.notna(row.get("variacion_dia")) else None)
        m2.metric("Acción en EE.UU.", fmt(row.get("precio_usd"), "US$ {:,.2f}"))
        r = row.get("ratio")
        ratio_txt = "s/d" if pd.isna(r) or r <= 0 else (f"{r:g}:1" if r >= 1 else f"1:{round(1 / r):g}")
        m3.metric("Ratio", ratio_txt, help="Cantidad de CEDEARs equivalentes a una acción."
                  + (" Estimado a partir de los precios: verificalo." if row.get("fuente") == "estimado" else ""))
        m4.metric("CCL implícito", fmt(row.get("ccl_implicito"), "$ {:,.2f}"))
        m5.metric("Premio vs CCL", fmt(row.get("premio_ccl"), "{:+.2f}%"),
                  help="Positivo = pagás el CEDEAR más caro que la acción en EE.UU. al CCL de referencia.")
        if pd.notna(row.get("volumen_ars_mm")):
            st.caption(f"Monto operado en BYMA en la última rueda: $ {row['volumen_ars_mm']:,.1f} millones")

        raw_tk = raw.get(tk) or read_cache(tk)
        hist = annual_history(raw_tk) if raw_tk else pd.DataFrame()
        if not charts.is_empty_history(hist):
            g1, g2, g3 = st.columns(3)
            g1.plotly_chart(charts.revenue_income_chart(hist), width="stretch")
            g2.plotly_chart(charts.margins_chart(hist), width="stretch")
            g3.plotly_chart(charts.eps_chart(hist), width="stretch")

        pct_keys = active or [k for k in METRICS if not METRICS[k].get("local")][:10]
        pct = charts.sector_percentiles(results, tk, pct_keys)
        if not pct.empty:
            st.plotly_chart(charts.sector_position_chart(pct, row["sector"]), width="stretch")
            st.caption("Compara la empresa con las demás de su sector en el universo de CEDEARs, "
                       "para los filtros activos. 100 = la mejor del sector en ese indicador.")
        sector_col = f"Sector ({'mediana' if settings['sector_benchmark'] == 'median' else 'promedio'})"
        detail = []
        for k, meta in METRICS.items():
            f = cfg["filters"].get(k, {})
            sector_ref = bench.loc[row["sector"], k] if row["sector"] in bench.index else float("nan")
            detail.append({
                "Indicador": meta["label"],
                "Valor": row[k],
                sector_col: sector_ref,
                "Filtro": (f"{f['operator']} {row.get(f'umbral_{k}', float('nan')):.2f}"
                           if f.get("enabled") and pd.notna(row.get(f"umbral_{k}")) else
                           ("activo" if f.get("enabled") else "—")),
                "Resultado": row.get(f"ok_{k}", "—") if f.get("enabled") else "—",
                "Qué mide": meta["desc"],
            })
        st.dataframe(pd.DataFrame(detail), hide_index=True, width="stretch",
                     column_config={"Valor": st.column_config.NumberColumn(format="%.2f"),
                                    sector_col: st.column_config.NumberColumn(format="%.2f")})
        if pd.notna(row.get("anios_historia")) and row["anios_historia"] < 5:
            st.caption(f"Los crecimientos se calcularon con {row['anios_historia']:.1f} años de historia "
                       "(Yahoo Finance suele dar 4 años de balances anuales).")

# ---------------------------------------------------------------------------- mapa
with tab_map:
    if results.empty:
        st.info("No hay datos.")
    else:
        keys = list(METRICS)
        a1, a2, a3, a4 = st.columns([1, 1, 1, 1])
        x = a1.selectbox("Eje horizontal", keys, index=keys.index("pe"), format_func=lambda k: METRICS[k]["label"])
        y = a2.selectbox("Eje vertical", keys, index=keys.index("roic"), format_func=lambda k: METRICS[k]["label"])
        map_sectors = a3.multiselect("Sectores ", sorted(results["sector"].dropna().unique()), placeholder="Todos")
        clip = a4.toggle("Ocultar valores extremos", value=True,
                         help="Oculta el 3% de valores más altos y más bajos de cada eje para que se lea mejor.")
        data = results[results["sector"].isin(map_sectors)] if map_sectors else results
        fig, hidden = charts.universe_scatter(data, x, y, clip=clip)
        st.plotly_chart(fig, width="stretch")
        notes = ["Se rotulan las empresas que cumplen todos los filtros."]
        if hidden:
            notes.append(f"{hidden} empresas con valores extremos ocultas.")
        missing = int(data[[x, y]].isna().any(axis=1).sum())
        if missing:
            notes.append(f"{missing} sin dato en alguno de los dos indicadores.")
        st.caption(" ".join(notes))

# ---------------------------------------------------------------------------- sectores
with tab_sector:
    if results.empty:
        st.info("No hay datos.")
    else:
        counts = results.groupby("sector").size().rename("Empresas")
        st.caption("Valor de referencia de cada sector dentro del universo de CEDEARs. Los sectores con menos de "
                   f"{settings['min_companies_per_sector']} empresas usan el valor de todo el universo.")
        st.dataframe(
            pd.concat([counts, bench.round(2)], axis=1).rename(columns={k: v["label"] for k, v in METRICS.items()}),
            width="stretch")

# ---------------------------------------------------------------------------- ayuda
with tab_help:
    st.markdown("""
**Cómo funciona el puntaje:** cada filtro activo que la empresa cumple suma su peso. El puntaje es el
porcentaje de peso cumplido sobre el total aplicable (0 a 100). Los filtros que no aplican a un sector
(por ejemplo, margen bruto en bancos) no cuentan.

**Modos de cada filtro**
- **Valor fijo:** compara contra el número de la columna *Valor*.
- **Relativo al sector:** compara contra la mediana (o promedio) del sector multiplicada por *Factor sector*.
  Con `>` y factor 1.2 la empresa debe ser 20% mejor que el sector; con `<` y factor 0.8, 20% más baja.
- **Percentil del sector:** la empresa tiene que estar dentro del *Percentil*% mejor de su sector.

**Resultados por filtro:** ✓ cumple · ✗ no cumple · s/d sin datos · n/a no aplica al sector.
""")
    st.dataframe(pd.DataFrame([{"Indicador": v["label"], "Unidad": v["unit"],
                                "Mejor si es": "más alto" if v["higher_is_better"] else "más bajo",
                                "Descripción": v["desc"]} for v in METRICS.values()]),
                 hide_index=True, width="stretch")
    st.caption("Herramienta de análisis. No constituye una recomendación de inversión.")
