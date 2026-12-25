"""PDF and CSV report generation using ReportLab (no headless browser required)."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

import pandas as pd
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

GREEN_DARK = colors.HexColor("#1B5E20")
GREEN_MID = colors.HexColor("#2E7D32")
GREEN_LIGHT = colors.HexColor("#EDF5EB")
AMBER_BG = colors.HexColor("#FFF8E1")
EARTH_BROWN = colors.HexColor("#6D4C41")
GRID_COLOR = colors.HexColor("#CFDDC9")

SERIES_COLORS = [
    colors.HexColor("#2E7D32"),
    colors.HexColor("#558B2F"),
    colors.HexColor("#8D6E63"),
    colors.HexColor("#C49000"),
]


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("BBTitle", parent=base["Title"], textColor=GREEN_DARK, fontSize=18, spaceAfter=4, alignment=0),
        "subtitle": ParagraphStyle("BBSub", parent=base["Normal"], textColor=EARTH_BROWN, fontSize=10, spaceAfter=10),
        "h2": ParagraphStyle("BBH2", parent=base["Heading2"], textColor=GREEN_MID, fontSize=12.5, spaceBefore=12, spaceAfter=5),
        "body": ParagraphStyle("BBBody", parent=base["Normal"], fontSize=9.2, leading=13, textColor=colors.HexColor("#1F2933")),
        "small": ParagraphStyle("BBSmall", parent=base["Normal"], fontSize=8, leading=11, textColor=colors.HexColor("#52606D")),
        "note": ParagraphStyle("BBNote", parent=base["Normal"], fontSize=8.5, leading=12, textColor=colors.HexColor("#6B4F00")),
    }


def _styled_table(data: list[list[Any]], col_widths=None, header_bg=GREEN_MID) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8.5),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, GREEN_LIGHT]),
        ("GRID", (0, 0), (-1, -1), 0.4, GRID_COLOR),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return tbl


def _build_line_chart_drawing(
    df_list: list[tuple[str, pd.DataFrame]],
    column: str,
    title: str,
    width: float = 470,
    height: float = 155,
) -> Drawing | None:
    """Create a crisp vector line chart in ReportLab for pH, temperature, or TDS."""
    series_data: list[list[tuple[float, float]]] = []
    legend_labels: list[str] = []
    all_y: list[float] = []
    max_len = 0

    for label, df in df_list:
        if df.empty or column not in df.columns:
            continue
        valid = df.dropna(subset=[column]).sort_values("recorded_at_dt", ascending=True)
        if valid.empty:
            continue
        pts = [(float(i + 1), float(v)) for i, v in enumerate(valid[column].tolist())]
        series_data.append(pts)
        legend_labels.append(label)
        all_y.extend([p[1] for p in pts])
        max_len = max(max_len, len(pts))

    if not series_data or max_len < 1:
        return None

    y_min = min(all_y)
    y_max = max(all_y)
    pad = max((y_max - y_min) * 0.15, 0.5)

    d = Drawing(width, height + 22)
    d.add(String(10, height + 8, title, fontName="Helvetica-Bold", fontSize=9.5, fillColor=GREEN_DARK))

    lp = LinePlot()
    lp.x = 42
    lp.y = 22
    lp.width = width - 62
    lp.height = height - 28
    lp.data = series_data
    lp.xValueAxis.valueMin = 1
    lp.xValueAxis.valueMax = max(2, max_len)
    lp.xValueAxis.labels.fontSize = 7
    lp.yValueAxis.valueMin = round(y_min - pad, 1)
    lp.yValueAxis.valueMax = round(y_max + pad, 1)
    lp.yValueAxis.labels.fontSize = 7
    lp.xValueAxis.strokeColor = GRID_COLOR
    lp.yValueAxis.strokeColor = GRID_COLOR

    for idx in range(len(series_data)):
        lp.lines[idx].strokeColor = SERIES_COLORS[idx % len(SERIES_COLORS)]
        lp.lines[idx].strokeWidth = 1.8

    d.add(lp)

    # Compact inline legend
    lx = 45
    for idx, label in enumerate(legend_labels):
        d.add(String(lx, 5, f"■ {label}", fontName="Helvetica", fontSize=7, fillColor=SERIES_COLORS[idx % len(SERIES_COLORS)]))
        lx += 98
    return d


def generate_sample_pdf(
    sample: dict[str, Any],
    ingredients: list[dict[str, Any]],
    batches: list[dict[str, Any]],
    readings_df: pd.DataFrame,
    observations_df: pd.DataFrame,
    analysis: dict[str, Any],
    project_name: str = "Banana Bio-Fertilizer AI Assistant",
) -> bytes:
    """Generate a formatted PDF report for a single bio-fertilizer sample."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm)
    st = _styles()
    story: list[Any] = []

    story.append(Paragraph(project_name, st["title"]))
    story.append(Paragraph(
        f"Individual Sample Report  |  <b>{sample['sample_id']}</b> — {sample['name']}<br/>"
        f"Generated: {datetime.now().strftime('%d %b %Y, %H:%M')}",
        st["subtitle"],
    ))

    # Disclaimer box
    disc = Table([[Paragraph(
        "<b>Experimental Notice:</b> This is an experimental banana waste fermentation formulation, NOT a laboratory-verified fertilizer composition. "
        "TDS/EC is not a direct NPK measurement. Laboratory testing is required before claiming nutrient content, maturity, or safety.",
        st["note"],
    )]], colWidths=[17.6 * cm])
    disc.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), AMBER_BG),
        ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#E0B000")),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(disc)
    story.append(Spacer(1, 8))

    # Sample summary
    story.append(Paragraph("1. Sample Overview", st["h2"]))
    overview_data = [
        ["Field", "Value"],
        ["Sample ID", sample["sample_id"]],
        ["Formulation Name", sample["name"]],
        ["Target Crop Stage (plant age)", sample["crop_growth_stage"]],
        ["Fermentation Duration (jar time)", "12–15 days (separate from target crop stage)"],
        ["Target Final Batch Volume", f"{sample['target_volume_ml']:.0f} mL"],
        ["Purpose", sample["purpose"]],
    ]
    story.append(_styled_table(overview_data, col_widths=[5.2 * cm, 12.4 * cm]))

    # Ingredients
    story.append(Paragraph("2. Ingredient Composition (Experimental)", st["h2"]))
    ing_rows = [["Ingredient", "Quantity", "Unit", "Optional", "Notes"]]
    for i in ingredients:
        qty = f"{i['quantity']:.2f}" if i["quantity"] is not None else "As recorded"
        ing_rows.append([i["ingredient_name"], qty, i["unit"], "Yes" if i["is_optional"] else "No", i["notes"] or ""])
    story.append(_styled_table(ing_rows, col_widths=[4.6 * cm, 2.2 * cm, 1.3 * cm, 1.7 * cm, 7.8 * cm]))

    # Batches
    if batches:
        story.append(Paragraph("3. Fermentation Batches", st["h2"]))
        b_rows = [["Batch ID", "Prep Date", "Start Date", "Planned Days", "Water (mL)", "Status", "Demo?"]]
        for b in batches[:5]:
            b_rows.append([
                b["batch_id"],
                b["preparation_date"],
                b["fermentation_start_date"],
                str(b["planned_fermentation_days"] or "—"),
                f"{b['water_volume_ml']:.0f}" if b["water_volume_ml"] is not None else "—",
                b["status"],
                "DEMO" if b["is_demo"] else "Real",
            ])
        story.append(_styled_table(b_rows, col_widths=[3.1 * cm, 2.5 * cm, 2.5 * cm, 2.3 * cm, 2.2 * cm, 2.5 * cm, 2.5 * cm]))

    # Charts
    story.append(Paragraph("4. Sensor Trends (pH & TDS)", st["h2"]))
    if not readings_df.empty:
        ph_d = _build_line_chart_drawing([(sample["sample_id"], readings_df)], "ph", "pH vs. Reading Index")
        tds_d = _build_line_chart_drawing([(sample["sample_id"], readings_df)], "tds", "TDS (ppm) vs. Reading Index")
        for d in (ph_d, tds_d):
            if d:
                story.append(d)
                story.append(Spacer(1, 6))
    else:
        story.append(Paragraph("No sensor readings recorded yet for this sample.", st["body"]))

    # Rule-based observations
    story.append(Paragraph("5. Rule-Based AI Observations", st["h2"]))
    for line in analysis.get("observations", []):
        story.append(Paragraph(f"• {line}", st["body"]))

    # Reading history table
    story.append(Paragraph("6. Recent Sensor Reading History (max 25 rows)", st["h2"]))
    if not readings_df.empty:
        hist_rows = [["Timestamp", "pH", "TDS (ppm)", "EC (mS/cm)", "Source", "Demo?"]]
        for _, r in readings_df.head(25).iterrows():
            hist_rows.append([
                str(r["recorded_at"])[:16].replace("T", " "),
                f"{r['ph']:.2f}" if pd.notna(r["ph"]) else "—",
                f"{r['tds']:.0f}" if pd.notna(r["tds"]) else "—",
                f"{r['ec']:.3f}" if pd.notna(r["ec"]) else "—",
                str(r["data_source"]),
                "DEMO" if int(r["is_demo"]) == 1 else "Real",
            ])
        story.append(_styled_table(hist_rows, col_widths=[4.2 * cm, 2.3 * cm, 3.0 * cm, 3.0 * cm, 2.6 * cm, 2.5 * cm]))
    else:
        story.append(Paragraph("No sensor reading history available.", st["body"]))

    # Qualitative observations log
    story.append(Paragraph("7. Preparation & Qualitative Observations Log", st["h2"]))
    if not observations_df.empty:
        obs_rows = [["Date", "Colour", "Odour", "Gas", "Notes", "Demo?"]]
        for _, o in observations_df.head(15).iterrows():
            obs_rows.append([
                str(o["observed_at"])[:10],
                str(o["colour"] or "—"),
                str(o["odour"] or "—"),
                str(o["gas_activity"] or "—"),
                str(o["notes"] or "")[:70],
                "DEMO" if int(o["is_demo"]) == 1 else "Real",
            ])
        story.append(_styled_table(obs_rows, col_widths=[2.3 * cm, 2.8 * cm, 3.0 * cm, 2.0 * cm, 5.8 * cm, 1.7 * cm]))
    else:
        story.append(Paragraph("No qualitative observations recorded yet.", st["body"]))

    doc.build(story)
    return buf.getvalue()


def generate_comparison_pdf(
    samples: list[dict[str, Any]],
    comp_df: pd.DataFrame,
    df_all: pd.DataFrame,
    project_name: str = "Banana Bio-Fertilizer AI Assistant",
) -> bytes:
    """Generate a cross-sample comparison PDF report for all four formulations."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm)
    st = _styles()
    story: list[Any] = []

    story.append(Paragraph(project_name, st["title"]))
    story.append(Paragraph(
        f"Four-Sample Comparison Report  |  Generated: {datetime.now().strftime('%d %b %Y, %H:%M')}",
        st["subtitle"],
    ))

    story.append(Paragraph("1. Formulation Comparison Table", st["h2"]))
    if not comp_df.empty:
        cols = ["Sample ID", "Formulation", "Target Crop Stage", "Fermentation Duration", "Latest pH", "Latest TDS (ppm)", "Data Sources"]
        table_data = [cols]
        for _, r in comp_df.iterrows():
            table_data.append([
                str(r["Sample ID"]),
                str(r["Formulation"]),
                str(r["Target Crop Stage"]),
                str(r["Fermentation Duration"]),
                f"{r['Latest pH']:.2f}" if pd.notna(r["Latest pH"]) else "—",
                f"{r['Latest TDS (ppm)']:.0f}" if pd.notna(r["Latest TDS (ppm)"]) else "—",
                str(r["Data Sources"]),
            ])
        story.append(_styled_table(table_data, col_widths=[2.1 * cm, 2.5 * cm, 2.6 * cm, 2.7 * cm, 1.9 * cm, 2.6 * cm, 3.4 * cm]))

    story.append(Paragraph("2. Comparative Sensor Trend Charts", st["h2"]))
    if not df_all.empty:
        df_pairs = [(s["sample_id"], df_all[df_all["sample_id"] == s["sample_id"]]) for s in samples]
        for col, title in [
            ("ph", "pH Comparison (Reading Index)"),
            ("tds", "TDS (ppm) Comparison (Reading Index)"),
        ]:
            d = _build_line_chart_drawing(df_pairs, col, title)
            if d:
                story.append(d)
                story.append(Spacer(1, 6))
    else:
        story.append(Paragraph("No readings stored yet to plot comparison charts.", st["body"]))

    story.append(Paragraph("3. Experimental Disclaimers", st["h2"]))
    story.append(Paragraph(
        "• All four formulations are experimental banana agricultural waste trials — not laboratory-verified fertilizer compositions.<br/>"
        "• DEMO readings (if included) are clearly marked and exist only for interface demonstration.<br/>"
        "• TDS/EC reflects total dissolved conductive ions and is NOT a direct NPK measurement.<br/>"
        "• Do not declare any batch mature or safe for crops solely from sensor readings or duration.",
        st["body"],
    ))

    doc.build(story)
    return buf.getvalue()
