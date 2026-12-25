"""Seller-Only Home Dashboard — End-to-End Production Control Room."""

from __future__ import annotations

import streamlit as st

from database.db import (
    get_all_samples,
    get_batch_qc_summary,
    get_esp32_status,
    get_latest_reading_per_sample,
    get_settings,
)
from database.seller_db import ensure_seller_tables, get_drums_df, get_seller_kpis
from utils.helpers import fmt_val, safe_html, source_badge_html
from utils.relay_control import evaluate_hardware_relays


def render(include_demo: bool) -> None:
    ensure_seller_tables()
    settings = get_settings()
    kpis = get_seller_kpis()
    esp = get_esp32_status(offline_minutes=int(float(settings.get("esp32_offline_minutes", "60"))))

    esp_pill_cls = "background:rgba(165,214,167,0.22);border-color:rgba(200,230,201,0.5);" if esp["connected"] else "background:rgba(255,205,210,0.2);border-color:rgba(255,205,210,0.45);"
    cost_pill = f"₹{kpis['cost_per_l']:.2f}/L cost" if kpis["cost_per_l"] is not None else "Cost/L pending"

    st.markdown(
        f'<div class="bb-hero">'
        f'<div class="bb-hero-grid"><div>'
        f'<div class="bb-hero-eyebrow">Seller-Only Production Control Room</div>'
        f'<div class="bb-hero-title">🌿 Banana2Bio Seller Hub</div>'
        f'<div class="bb-hero-sub">Monitor the complete submerged aqueous fermentation workflow — '
        f'raw waste sourcing, 50–200 L drums, live pH/TDS &amp; QC locks, bottling yield, QR traceability, and ₹/L profit.</div>'
        f'<div class="bb-hero-chips">'
        f'<span class="bb-hero-chip" style="{esp_pill_cls}">● {safe_html(esp["label"])}</span>'
        f'<span class="bb-hero-chip">🛢️ {kpis["active_drums"]} Active Drum(s)</span>'
        f'<span class="bb-hero-chip">📦 {kpis["bottles_in_stock"]} Bottles Ready</span>'
        f'<span class="bb-hero-chip">💰 {safe_html(cost_pill)}</span>'
        f'</div></div></div>'
        f'<div style="font-size:0.78rem;opacity:0.86;margin-top:0.8rem;border-top:1px solid rgba(255,255,255,0.14);padding-top:0.55rem;">'
        f'Local village-unit model: banana waste within 5–25 km costs ₹0–₹0.50/kg vs. ₹2–₹9/kg interstate for ~85–90% water weight.'
        f'</div></div>',
        unsafe_allow_html=True,
    )

    # Top 5 Seller KPIs
    c1, c2, c3, c4, c5 = st.columns(5)
    total_alerts = (
        kpis["tasks_due_today"]
        + kpis["low_stock_count"]
        + kpis["aging_batches"]
        + kpis["rejected_real_batches"]
        + (0 if esp["connected"] else 1)
    )
    kpi_cards = [
        ("🛢️ Active Drums", f"{kpis['active_drums']}", kpis["next_ready_label"], "#2E7D32"),
        ("🔔 Alerts Today", f"{total_alerts}", f"{kpis['tasks_due_today']} stir due · {kpis['rejected_real_batches']} rejected", "#D97706" if total_alerts else "#2E7D32"),
        ("🍾 Bottles in Stock", f"{kpis['bottles_in_stock']}", f"{kpis['litres_in_stock']:.1f} L sellable", "#1565C0"),
        (
            "💰 Cost / Margin",
            f"₹{kpis['cost_per_l']:.0f}/L" if kpis["cost_per_l"] is not None else "—",
            f"Margin: ₹{kpis['margin_per_l']:.0f}/L" if kpis["margin_per_l"] is not None else f"Net: ₹{kpis['net_profit_inr']:,.0f}",
            "#6A1B9A",
        ),
        ("📦 Low Stock Items", f"{kpis['low_stock_count']}", "Check Procurement tab" if kpis["low_stock_count"] else "All stocked", "#B42318" if kpis["low_stock_count"] else "#2E7D32"),
    ]
    for col, (title, val, sub, color) in zip([c1, c2, c3, c4, c5], kpi_cards):
        col.markdown(
            f'<div class="bb-kpi-card" style="border-top:4px solid {color};padding:0.9rem 1rem;">'
            f'<div class="bb-kpi-title">{safe_html(title)}</div>'
            f'<div class="bb-kpi-value" style="font-size:1.55rem;">{safe_html(val)}</div>'
            f'<div class="bb-kpi-sub">{safe_html(sub)}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    # 6-Stage End-to-End Pipeline Strip
    st.markdown("### 🔁 6-Stage Production Pipeline")
    stages = [
        ("1", "Waste Sourcing", "Procurement & Costs"),
        ("2", "Drum Scaling", "50 / 100 / 200 L"),
        ("3", "Fermenting", "12–15 d Submerged"),
        ("4", "QC & Safety Lock", "GPIO 18 Interlock"),
        ("5", "Bottling & QR", "Yield & Stickers"),
        ("6", "Sales & Profit", "Orders & ₹/L Ledger"),
    ]
    scols = st.columns(6)
    for col, (num, label, desc) in zip(scols, stages):
        col.markdown(
            f'<div style="background:#FFFFFF;border:1px solid #DCE8D8;border-radius:12px;padding:0.65rem 0.6rem;text-align:center;">'
            f'<div style="display:inline-block;width:24px;height:24px;line-height:24px;border-radius:999px;background:#E8F5E9;color:#1B5E20;font-weight:800;font-size:0.78rem;">{num}</div>'
            f'<div style="font-size:0.82rem;font-weight:700;color:#1B4332;margin-top:0.25rem;">{label}</div>'
            f'<div style="font-size:0.7rem;color:#526B58;">{desc}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    # Live Action Alerts
    st.markdown("### 🔔 Action Alerts Today")
    alerts = []
    if not esp["connected"]:
        alerts.append(("info", "**ESP32 / Blynk:** No live sensor reading received recently. Open **Sensors & Relays** to connect Blynk Cloud or REST API."))
    if kpis["tasks_due_today"] > 0:
        alerts.append(("warning", f"**Daily Submerged-Fermentation Tasks:** {kpis['tasks_due_today']} active drum(s) need today's stir/submerge check in **Drums & Daily Tasks**."))
    if kpis["rejected_real_batches"] > 0:
        alerts.append(("error", f"**Safety Lock Active:** {kpis['rejected_real_batches']} real batch(es) are **`REJECTED`** — bottling is **LOCKED**. Log safe disposal in **Bottling & Sales**."))
    if kpis["low_stock_count"] > 0:
        shown = ", ".join(kpis["low_stock_items"][:5])
        alerts.append(("warning", f"**Low Consumables ({kpis['low_stock_count']}):** {shown}. Update stock in **Procurement & Costs**."))
    if kpis["aging_batches"] > 0:
        alerts.append(("warning", f"**Shelf-Life Alert:** {kpis['aging_batches']} bottled batch(es) reach best-before within 15 days."))
    if kpis["pending_amount_inr"] > 0:
        alerts.append(("info", f"**Pending Buyer Payments:** ₹{kpis['pending_amount_inr']:,.2f} awaiting collection in **Bottling & Sales**."))

    if not alerts:
        st.success("✅ All caught up! No urgent production, stock, or safety alerts today.")
    else:
        for level, msg in alerts:
            getattr(st, level)(msg)

    # Live Tank & Bottling Safety Lock Board
    st.markdown("### 🧪 Live Batch Status & Bottling Safety Locks")
    st.caption("Target Crop Stage (Months 1–10) is separate from Fermentation Duration (12–15 days). Profiles are N/K-leaning with low soluble P until Lab Assay is entered.")
    samples = get_all_samples()
    latest_map = get_latest_reading_per_sample(include_demo=include_demo)
    ph_low = float(settings.get("ph_alert_low", "3.8"))
    ph_high = float(settings.get("ph_alert_high", "8.0"))
    tds_high = float(settings.get("tds_alert_high", "2500.0"))

    grid = st.columns(2)
    for idx, s in enumerate(samples):
        sid = s["sample_id"]
        r = latest_map.get(sid)
        qc = get_batch_qc_summary(sid, include_demo=include_demo)
        ev_ph = float(r["ph"]) if (r and r.get("ph") is not None) else None
        ev_tds = float(r["tds"]) if (r and r.get("tds") is not None) else None
        valve = evaluate_hardware_relays(
            ph=ev_ph, tds=ev_tds, qc_status=qc["qc_status"],
            ph_low=ph_low, ph_high=ph_high, tds_high=tds_high,
            bottling_locked=bool(qc["bottling_locked"]),
        )["bottling_valve_gpio18"]
        v_col = "#1B5E20" if valve["is_unlocked"] else "#B42318"
        v_bg = "#E8F5E9" if valve["is_unlocked"] else "#FDECEC"
        v_txt = "🟢 READY TO BOTTLE" if valve["is_unlocked"] else "🔴 LOCKED"
        badge = source_badge_html(r["data_source"], int(r["is_demo"])) if r else source_badge_html(None)
        grid[idx % 2].markdown(
            f'<div class="bb-card" style="padding:0.95rem 1.1rem;margin-bottom:0.65rem;border-left:4px solid {v_col};">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;">'
            f'<b style="color:#1B4332;font-size:0.96rem;">{safe_html(s["short_name"])} <small style="color:#526B58;">({safe_html(s["crop_growth_stage"])})</small></b>'
            f'{badge}</div>'
            f'<div style="display:flex;gap:1rem;flex-wrap:wrap;margin-top:0.5rem;font-size:0.86rem;color:#2D3F31;">'
            f'<span><b>pH:</b> {fmt_val(ev_ph, 2)}</span>'
            f'<span><b>TDS:</b> {fmt_val(ev_tds, 0, " ppm")}</span>'
            f'<span><b>QC:</b> {safe_html(qc["qc_status"])}</span>'
            f'<span style="background:{v_bg};color:{v_col};padding:0.1rem 0.5rem;border-radius:999px;font-weight:700;font-size:0.74rem;">{v_txt}</span>'
            f'</div></div>',
            unsafe_allow_html=True,
        )

    # Financial Snapshot
    drums = get_drums_df()
    if not drums.empty:
        st.markdown("### 🛢️ Production Drums Snapshot")
        show_cols = [c for c in ["drum_id", "batch_id", "short_name", "volume_l", "start_date", "target_days", "status", "qc_status"] if c in drums.columns]
        st.dataframe(drums[show_cols].head(8), width="stretch", hide_index=True)
    else:
        st.info("No production drums started yet. Open **🛢️ Drums & Daily Tasks** to scale your first 50 L, 100 L, or 200 L batch.")
