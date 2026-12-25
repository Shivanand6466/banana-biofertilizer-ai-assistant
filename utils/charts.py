"""Interactive Plotly chart builders for fermentation monitoring & comparison."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from utils.helpers import SAMPLE_COLORS

PLOTLY_LAYOUT_BASE = dict(
    template="plotly_white",
    font=dict(family="Inter, Segoe UI, sans-serif", color="#1B2E1E", size=12),
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="#FFFFFF",
    margin=dict(l=48, r=42, t=54, b=118),
    hovermode="x unified",
    legend=dict(
        orientation="h",
        yanchor="top",
        y=-0.34,
        xanchor="center",
        x=0.5,
        font=dict(size=10.5),
    ),
)


def _empty_chart(title: str, message: str = "No readings available yet.") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
        showarrow=False,
        font=dict(size=14, color="#6B7F6E"),
    )
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color="#1B4332")),
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        height=310,
        **{k: v for k, v in PLOTLY_LAYOUT_BASE.items() if k not in ("hovermode", "legend")},
    )
    return fig


def metric_trend_chart(
    df: pd.DataFrame,
    column: str,
    title: str,
    yaxis_title: str,
    multi_sample: bool = True,
    height: int = 380,
    alert_low: float | None = None,
    alert_high: float | None = None,
) -> go.Figure:
    """Build an interactive Plotly line chart distinguishing DEMO vs real series."""
    if df.empty or column not in df.columns:
        return _empty_chart(title)

    valid = df.dropna(subset=[column, "recorded_at_dt"]).sort_values("recorded_at_dt", ascending=True).copy()
    if valid.empty:
        return _empty_chart(title, f"No {yaxis_title} measurements recorded yet.")

    fig = go.Figure()

    if multi_sample:
        for (sid, is_demo), grp in valid.groupby(["sample_id", "is_demo"]):
            color = SAMPLE_COLORS.get(sid, "#2E7D32")
            short_name = grp["short_name"].iloc[0] if "short_name" in grp.columns else sid
            suffix = " [DEMO]" if int(is_demo) == 1 else " [LIVE/MANUAL]"
            dash = "dot" if int(is_demo) == 1 else "solid"
            fig.add_trace(
                go.Scatter(
                    x=grp["recorded_at_dt"],
                    y=grp[column],
                    mode="lines+markers",
                    name=f"{sid} ({short_name}){suffix}",
                    line=dict(color=color, width=2.7, dash=dash, shape="spline", smoothing=0.65),
                    marker=dict(size=6.5, color=color, line=dict(width=1.4, color="#FFFFFF")),
                    customdata=grp["data_source"].tolist(),
                    hovertemplate=(
                        f"<b>{sid}</b><br>"
                        "Time: %{x|%d %b %Y %H:%M}<br>"
                        f"{yaxis_title}: %{{y:.2f}}<br>"
                        "Source: %{customdata}<extra></extra>"
                    ),
                )
            )
    else:
        sid = valid["sample_id"].iloc[0]
        color = SAMPLE_COLORS.get(sid, "#2E7D32")
        for is_demo, grp in valid.groupby("is_demo"):
            label = "DEMO Readings" if int(is_demo) == 1 else "Measured (ESP32 / Manual)"
            dash = "dot" if int(is_demo) == 1 else "solid"
            fig.add_trace(
                go.Scatter(
                    x=grp["recorded_at_dt"],
                    y=grp[column],
                    mode="lines+markers",
                    name=label,
                    line=dict(color=color, width=3.0, dash=dash, shape="spline", smoothing=0.65),
                    marker=dict(size=7.5, color=color, line=dict(width=1.5, color="#FFFFFF")),
                    customdata=grp["data_source"].tolist(),
                    hovertemplate=(
                        "Time: %{x|%d %b %Y %H:%M}<br>"
                        f"{yaxis_title}: %{{y:.2f}}<br>"
                        "Source: %{customdata}<extra></extra>"
                    ),
                )
            )

    if alert_low is not None:
        fig.add_hline(
            y=alert_low,
            line_dash="dash",
            line_color="#D97706",
            line_width=1.2,
            annotation_text=f"Low alert ({alert_low})",
            annotation_position="bottom right",
        )
    if alert_high is not None:
        fig.add_hline(
            y=alert_high,
            line_dash="dash",
            line_color="#C62828",
            line_width=1.2,
            annotation_text=f"High alert ({alert_high})",
            annotation_position="top right",
        )

    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color="#163A26")),
        xaxis=dict(title=dict(text="Time", standoff=12), gridcolor="#EDF3EA", showline=True, linecolor="#CFDDC9"),
        yaxis=dict(title=yaxis_title, gridcolor="#EDF3EA", showline=True, linecolor="#CFDDC9"),
        height=height,
        **PLOTLY_LAYOUT_BASE,
    )
    return fig


def latest_comparison_bar(comp_df: pd.DataFrame, col: str, title: str, yaxis_title: str) -> go.Figure:
    """Bar chart comparing the latest metric across all four formulations."""
    if comp_df.empty or col not in comp_df.columns or comp_df[col].dropna().empty:
        return _empty_chart(title, "No readings available for comparison.")

    colors = [SAMPLE_COLORS.get(sid, "#2E7D32") for sid in comp_df["Sample ID"]]
    fig = go.Figure(
        go.Bar(
            x=comp_df["Sample ID"] + "<br>" + comp_df["Formulation"],
            y=comp_df[col],
            marker=dict(color=colors, line=dict(width=0)),
            text=[f"{v:.2f}" if pd.notna(v) else "—" for v in comp_df[col]],
            textposition="outside",
            hovertemplate="<b>%{x}</b><br>" + f"{yaxis_title}: %{{y:.2f}}<extra></extra>",
        )
    )
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color="#163A26")),
        xaxis=dict(title="", gridcolor="#EDF3EA"),
        yaxis=dict(title=yaxis_title, gridcolor="#EDF3EA"),
        height=320,
        showlegend=False,
        **{k: v for k, v in PLOTLY_LAYOUT_BASE.items() if k != "legend"},
    )
    return fig


def data_source_donut(counts: dict[str, int]) -> go.Figure:
    """Donut chart showing proportion of ESP32 vs Manual vs DEMO readings."""
    all_items = [
        ("ESP32 Live", counts.get("ESP32", 0), "#2E7D32"),
        ("Manual Entry", counts.get("manual", 0), "#1976D2"),
        ("DEMO Data", counts.get("demo", 0), "#F59E0B"),
    ]
    total = sum(v for _, v, _ in all_items)
    if total == 0:
        return _empty_chart("Readings by Data Source", "No readings logged yet.")

    non_zero = [(lbl, val, clr) for lbl, val, clr in all_items if val > 0]
    fig = go.Figure(
        go.Pie(
            labels=[x[0] for x in non_zero],
            values=[x[1] for x in non_zero],
            hole=0.64,
            marker=dict(colors=[x[2] for x in non_zero], line=dict(color="#FFFFFF", width=2.5)),
            textinfo="percent",
            textposition="inside",
            insidetextfont=dict(color="#FFFFFF", size=12),
            hovertemplate="<b>%{label}</b>: %{value} reading(s) (%{percent})<extra></extra>",
        )
    )
    fig.add_annotation(
        text=f"<b>{total}</b><br><span style='font-size:11px;color:#5C7362;'>readings</span>",
        x=0.5, y=0.5, showarrow=False, font=dict(size=20, color="#143322"),
    )
    fig.update_layout(
        title=dict(text="Readings by Data Source", font=dict(size=15, color="#163A26"), x=0.5, xanchor="center"),
        height=315,
        showlegend=True,
        legend=dict(orientation="h", yanchor="top", y=-0.06, xanchor="center", x=0.5, font=dict(size=11)),
        margin=dict(l=20, r=20, t=54, b=46),
        paper_bgcolor="rgba(0,0,0,0)",
    )
    return fig
