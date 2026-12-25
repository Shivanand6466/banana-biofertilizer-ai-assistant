"""Reusable formatting, date calculation, and UI helper utilities."""

from __future__ import annotations

import html
from datetime import date, datetime
from typing import Any

import pandas as pd

SAMPLE_COLORS = {
    "SAMPLE_01": "#2E7D32",  # Deep leaf green (Batch M1–3)
    "SAMPLE_02": "#558B2F",  # Fresh olive green (Batch M4–6)
    "SAMPLE_03": "#8D6E63",  # Earthy wood-ash brown (Batch M7–8)
    "SAMPLE_04": "#C49000",  # Warm banana-peel amber (Batch M9–10)
}

SAMPLE_LABELS = {
    "SAMPLE_01": "Batch M1–3",
    "SAMPLE_02": "Batch M4–6",
    "SAMPLE_03": "Batch M7–8",
    "SAMPLE_04": "Batch M9–10",
}


def format_sample_code(sample_id: str | None) -> str:
    if not sample_id:
        return "—"
    return SAMPLE_LABELS.get(sample_id, sample_id)


def compute_fermentation_day(start_date_str: str | None) -> int | None:
    """Calculate elapsed fermentation day (Day 1 = start date) from ISO date."""
    if not start_date_str:
        return None
    try:
        start = date.fromisoformat(start_date_str[:10])
        diff = (date.today() - start).days
        return max(0, diff + 1)
    except Exception:
        return None


def compute_total_monitoring_days(df_all: pd.DataFrame) -> int:
    """Return number of distinct calendar dates with recorded sensor readings."""
    if df_all.empty or "recorded_at_dt" not in df_all.columns:
        return 0
    valid = df_all["recorded_at_dt"].dropna()
    if valid.empty:
        return 0
    return int(valid.dt.date.nunique())


def fmt_val(value: Any, precision: int = 2, suffix: str = "") -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    try:
        return f"{float(value):.{precision}f}{suffix}"
    except Exception:
        return str(value)


def fmt_timestamp(ts: str | None) -> str:
    if not ts:
        return "—"
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y, %H:%M")
    except Exception:
        return str(ts)


def source_badge_html(data_source: str | None, is_demo: int = 0) -> str:
    """Return an HTML pill badge clearly distinguishing DEMO vs ESP32 vs MANUAL."""
    src = (data_source or "").upper()
    if is_demo == 1 or src == "DEMO":
        return '<span class="bb-badge bb-badge-demo">DEMO DATA</span>'
    if src == "ESP32":
        return '<span class="bb-badge bb-badge-esp">ESP32 LIVE</span>'
    if src == "MANUAL":
        return '<span class="bb-badge bb-badge-manual">MANUAL ENTRY</span>'
    return '<span class="bb-badge bb-badge-muted">NO DATA</span>'


def safe_html(text: Any) -> str:
    return html.escape(str(text)) if text is not None else ""


def strip_markdown_for_speech(text: str) -> str:
    """Clean markdown markers so browser Text-to-Speech reads answers naturally."""
    import re

    clean = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    clean = re.sub(r"[*_`#>]+", "", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def kpi_card_html(
    title: str,
    value: str,
    subtitle: str = "",
    badge_html: str = "",
    accent: str = "#2E7D32",
    icon: str = "",
    icon_bg: str = "#EAF4E7",
    delta_text: str = "",
    delta_kind: str = "flat",
) -> str:
    icon_html = (
        f'<span class="bb-kpi-icon" style="background:{icon_bg};">{icon}</span>'
        if icon else ""
    )
    delta_cls = {"up": "bb-delta-up", "down": "bb-delta-down"}.get(delta_kind, "bb-delta-flat")
    delta_html = f'<span class="bb-kpi-delta {delta_cls}">{safe_html(delta_text)}</span>' if delta_text else ""
    return (
        f'<div class="bb-kpi-card" style="border-top: 4px solid {accent};">'
        f'<div class="bb-kpi-top">'
        f'<span class="bb-kpi-title-wrap">{icon_html}<span class="bb-kpi-title">{safe_html(title)}</span></span>'
        f'{badge_html}'
        f'</div>'
        f'<div class="bb-kpi-mid">'
        f'<div class="bb-kpi-value">{safe_html(value)}</div>'
        f'{delta_html}'
        f'</div>'
        f'<div class="bb-kpi-sub">{safe_html(subtitle)}</div>'
        f'</div>'
    )
