"""Gráficos de la app (Plotly).

Colores: paleta categórica validada (azul, naranja, aguamarina en ese orden fijo).
Cada gráfico tiene un solo eje Y; las magnitudes distintas van en gráficos separados.
"""

from __future__ import annotations


import pandas as pd
import plotly.graph_objects as go

from .metrics import METRICS

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
GRAY = "#9c9c9c"
FONT = dict(size=12)


def _layout(fig: go.Figure, title: str, height: int = 320, **kw) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=14), x=0, xanchor="left"),
        height=height, margin=dict(l=10, r=10, t=50, b=10), font=FONT,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1, title=None),
        hoverlabel=dict(font_size=12), **kw,
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.18)", zeroline=True,
                     zerolinecolor="rgba(128,128,128,0.45)")
    return fig


# ---------------------------------------------------------------------------
# Detalle por empresa
# ---------------------------------------------------------------------------

def revenue_income_chart(hist: pd.DataFrame) -> go.Figure:
    years = [str(y) for y in hist.index]
    fig = go.Figure()
    for col, name, color in (("ventas", "Ventas", BLUE), ("ganancia_neta", "Ganancia neta", ORANGE)):
        fig.add_bar(x=years, y=hist[col], name=name, marker_color=color,
                    hovertemplate=f"{name}: %{{y:,.0f}} MUSD<extra>%{{x}}</extra>")
    fig.update_traces(marker_line_width=0)
    _layout(fig, "Ventas y ganancia neta (millones USD)", barmode="group", bargap=0.35, bargroupgap=0.08)
    return fig


def margins_chart(hist: pd.DataFrame) -> go.Figure:
    years = [str(y) for y in hist.index]
    fig = go.Figure()
    for col, name, color in (("margen_bruto", "Bruto", BLUE), ("margen_operativo", "Operativo", ORANGE),
                             ("margen_neto", "Neto", AQUA)):
        fig.add_scatter(x=years, y=hist[col], name=name, mode="lines+markers",
                        line=dict(color=color, width=2), marker=dict(size=8),
                        hovertemplate=f"{name}: %{{y:.1f}}%<extra>%{{x}}</extra>")
    _layout(fig, "Márgenes (%)", hovermode="x unified")
    fig.update_yaxes(ticksuffix="%")
    return fig


def eps_chart(hist: pd.DataFrame) -> go.Figure:
    years = [str(y) for y in hist.index]
    fig = go.Figure(go.Bar(x=years, y=hist["eps"], marker_color=BLUE, marker_line_width=0,
                           text=[f"{v:.2f}" if pd.notna(v) else "" for v in hist["eps"]],
                           textposition="outside", cliponaxis=False,
                           hovertemplate="EPS: %{y:.2f} USD<extra>%{x}</extra>"))
    _layout(fig, "Ganancia por acción (USD)", bargap=0.45, showlegend=False)
    return fig


def sector_percentiles(results: pd.DataFrame, ticker: str, keys: list[str]) -> pd.DataFrame:
    """Percentil (0-100, 100 = mejor) de la empresa en su sector para cada indicador."""
    row = results.set_index("ticker").loc[ticker]
    peers = results[results["sector"] == row["sector"]]
    out = []
    for k in keys:
        vals = peers[k].astype(float).dropna()
        v = row[k]
        if pd.isna(v) or len(vals) < 2:
            continue
        better_or_equal = (vals <= v) if METRICS[k]["higher_is_better"] else (vals >= v)
        pct = (better_or_equal.sum() - 1) / (len(vals) - 1) * 100
        out.append({"clave": k, "indicador": METRICS[k]["label"], "percentil": pct, "valor": float(v),
                    "mediana": float(vals.median()), "n": len(vals)})
    return pd.DataFrame(out)


def sector_position_chart(pct: pd.DataFrame, sector: str) -> go.Figure:
    pct = pct.iloc[::-1]  # el primer indicador arriba
    fig = go.Figure(go.Bar(
        x=pct["percentil"], y=pct["indicador"], orientation="h", marker_color=BLUE, marker_line_width=0,
        text=[f"{p:.0f}" for p in pct["percentil"]], textposition="outside", cliponaxis=False,
        customdata=pct[["valor", "mediana", "n"]].values,
        hovertemplate=("%{y}<br>Percentil %{x:.0f} de 100<br>Valor: %{customdata[0]:,.2f}"
                       "<br>Mediana del sector: %{customdata[1]:,.2f}<br>Empresas: %{customdata[2]}<extra></extra>"),
    ))
    fig.add_vline(x=50, line=dict(color=GRAY, width=1, dash="dash"),
                  annotation_text="mediana", annotation_position="top", annotation_font_color=GRAY)
    _layout(fig, f"Posición dentro del sector {sector} (100 = la mejor)",
            height=max(260, 34 * len(pct) + 80), showlegend=False, bargap=0.35)
    fig.update_xaxes(range=[0, 108], showgrid=True, gridcolor="rgba(128,128,128,0.18)", dtick=25)
    fig.update_yaxes(showgrid=False, zeroline=False)
    return fig


# ---------------------------------------------------------------------------
# Mapa del universo
# ---------------------------------------------------------------------------

GROUPS = [("Cumple todo", BLUE), ("Puntaje ≥ 70", ORANGE), ("Resto", AQUA)]


def universe_scatter(results: pd.DataFrame, x: str, y: str, clip: bool = True,
                     max_labels: int = 15) -> tuple[go.Figure, int]:
    """Dispersión de dos indicadores. Devuelve (figura, cantidad de empresas ocultas por extremos)."""
    df = results.dropna(subset=[x, y]).copy()
    hidden = 0
    if clip and len(df) > 20:
        mask = pd.Series(True, index=df.index)
        for c in (x, y):
            lo, hi = df[c].quantile(0.03), df[c].quantile(0.97)
            mask &= df[c].between(lo, hi)
        hidden = int((~mask).sum())
        df = df[mask]
    df["grupo"] = "Resto"
    df.loc[df["puntaje"] >= 70, "grupo"] = "Puntaje ≥ 70"
    df.loc[df["cumple_todo"], "grupo"] = "Cumple todo"
    labeled = set(df[df["grupo"] == "Cumple todo"].nlargest(max_labels, "puntaje")["ticker"])

    fig = go.Figure()
    for name, color in reversed(GROUPS):  # 'Cumple todo' se dibuja arriba
        g = df[df["grupo"] == name]
        fig.add_scatter(
            x=g[x], y=g[y], name=f"{name} ({len(g)})", mode="markers+text",
            text=[t if t in labeled else "" for t in g["ticker"]], textposition="top center",
            textfont=dict(size=11), marker=dict(color=color, size=9, line=dict(color="white", width=1.5)),
            customdata=g[["ticker", "nombre", "sector", "puntaje"]].values,
            hovertemplate=(f"<b>%{{customdata[0]}}</b> %{{customdata[1]}}<br>%{{customdata[2]}}"
                           f"<br>{METRICS[x]['label']}: %{{x:,.2f}}<br>{METRICS[y]['label']}: %{{y:,.2f}}"
                           "<br>Puntaje: %{customdata[3]:.0f}<extra></extra>"),
        )
    _layout(fig, f"{METRICS[y]['label']} vs {METRICS[x]['label']}", height=560, hovermode="closest",
            legend_traceorder="reversed")
    fig.update_xaxes(title=_axis_title(x), showgrid=True, gridcolor="rgba(128,128,128,0.18)")
    fig.update_yaxes(title=_axis_title(y))
    return fig, hidden


def _axis_title(key: str) -> str:
    m = METRICS[key]
    better = "mejor más alto" if m["higher_is_better"] else "mejor más bajo"
    return f"{m['label']} ({m['unit']}, {better})"


def is_empty_history(hist: pd.DataFrame) -> bool:
    return hist.empty or all(hist[c].isna().all() for c in ("ventas", "margen_neto", "eps") if c in hist)


__all__ = ["revenue_income_chart", "margins_chart", "eps_chart", "sector_percentiles",
           "sector_position_chart", "universe_scatter", "is_empty_history"]
