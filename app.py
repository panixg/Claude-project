"""Interfaz web del screener. Ejecutar con:  streamlit run app.py"""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from cedear_screener.data import cache_timestamp, get_data, load_universe
from cedear_screener.export import results_view, to_excel
from cedear_screener.metrics import METRICS
from cedear_screener.screener import MODES, build_table, dump_config, evaluate, load_config, normalize_config

ROOT = Path(__file__).resolve().parent
CONFIG_DIR = ROOT / "configs"
MODE_BY_LABEL = {v: k for k, v in MODES.items()}

st.set_page_config(page_title="Screener de CEDEARs", page_icon="📈", layout="wide")


# ----------------------------------------------------------------------------- datos

@st.cache_data(show_spinner=False)
def load_table(tickers: tuple[str, ...], cache_hours: float, refresh_token: int) -> pd.DataFrame:
    bar = st.progress(0.0, text="Descargando datos de Yahoo Finance…")

    def progress(done: int, total: int, tk: str) -> None:
        bar.progress(done / max(total, 1), text=f"Descargando datos {done}/{total} {tk}")

    raw = get_data(list(tickers), max_age_hours=cache_hours, force_refresh=refresh_token > 0,
                   progress=progress)
    bar.empty()
    universe = load_universe()
    return build_table(universe[universe["ticker"].isin(tickers)], raw)


# ----------------------------------------------------------------------- configuración

st.sidebar.title("📈 Screener de CEDEARs")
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
    settings["include_etfs"] = st.checkbox("Incluir ETFs", value=bool(settings["include_etfs"]))

st.title("Screener fundamental de CEDEARs")
filters_box = st.expander("⚙️ Filtros: editá la tabla directamente", expanded=True)
filter_rows = pd.DataFrame([
    {"clave": k, "Indicador": METRICS[k]["label"], "Activo": f["enabled"], "Modo": MODES[f["mode"]],
     "Op.": f["operator"], "Valor": float(f["value"]), "Factor sector": float(f["sector_factor"]),
     "Percentil": float(f["percentile"]), "Peso": float(f["weight"])}
    for k, f in base_cfg["filters"].items()
]).set_index("clave")
edited = filters_box.data_editor(
    filter_rows, key=f"filters-{editor_key}", hide_index=True, use_container_width=True,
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
    load_table.clear()

table = load_table(tickers, float(settings["cache_hours"]), st.session_state.refresh)
results, bench = evaluate(table, cfg)
errors = table[table["error"].fillna("") != ""]

ts = cache_timestamp(list(tickers))
st.caption(
    f"Fuente: Yahoo Finance · datos de {datetime.fromtimestamp(ts):%d/%m/%Y %H:%M}" if ts else "Fuente: Yahoo Finance"
)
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
c4.metric("Sectores", results["sector"].nunique() if len(results) else 0)

tab_rank, tab_detail, tab_sector, tab_help = st.tabs(
    ["🏆 Ranking", "🔍 Detalle por empresa", "🏭 Sectores", "ℹ️ Indicadores"])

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
        shown, hide_index=True, use_container_width=True, height=600,
        column_config={
            "ranking": st.column_config.NumberColumn("#", width="small"),
            "puntaje": st.column_config.ProgressColumn("Puntaje", min_value=0, max_value=100, format="%.0f"),
            "precio_usd": st.column_config.NumberColumn("Precio USD", format="%.2f"),
            "market_cap_musd": st.column_config.NumberColumn("Cap. (MUSD)", format="%,.0f"),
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
        st.dataframe(pd.DataFrame(detail), hide_index=True, use_container_width=True,
                     column_config={"Valor": st.column_config.NumberColumn(format="%.2f"),
                                    sector_col: st.column_config.NumberColumn(format="%.2f")})
        if pd.notna(row.get("anios_historia")) and row["anios_historia"] < 5:
            st.caption(f"Los crecimientos se calcularon con {row['anios_historia']:.1f} años de historia "
                       "(Yahoo Finance suele dar 4 años de balances anuales).")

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
            use_container_width=True)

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
                 hide_index=True, use_container_width=True)
    st.caption("Herramienta de análisis. No constituye una recomendación de inversión.")
