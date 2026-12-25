"""Seller Module 1 — Raw Material Procurement, Consumables Stock, Cost (₹/L) & Profit Ledger."""

from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from database.seller_db import (
    add_procurement,
    delete_procurement,
    ensure_seller_tables,
    get_consumables_df,
    get_disposals_df,
    get_orders_df,
    get_procurement_df,
    get_seller_kpis,
    update_consumable,
)


def render(_include_demo: bool) -> None:
    ensure_seller_tables()
    st.markdown("## 🌾 Procurement, Consumables & Profit Ledger")
    st.caption(
        "Track local banana waste sourcing (benchmark: **₹0–₹0.50/kg within 5–25 km** vs. ₹2–₹9/kg interstate), "
        "packaging stock, real making cost (**₹/L**), and net profit/loss."
    )

    kpis = get_seller_kpis()
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Spent", f"₹{kpis['total_spent_inr']:,.2f}", f"Loss (rejected): ₹{kpis['total_loss_inr']:,.2f}")
    m2.metric("Total Revenue", f"₹{kpis['revenue_total_inr']:,.2f}", f"Pending: ₹{kpis['pending_amount_inr']:,.2f}")
    m3.metric("Net Profit / Loss", f"₹{kpis['net_profit_inr']:,.2f}", delta=None)
    m4.metric(
        "Making Cost (₹/L)",
        f"₹{kpis['cost_per_l']:.2f}/L" if kpis["cost_per_l"] is not None else "—",
        f"{kpis['total_litres_bottled']:.1f} L bottled",
    )

    tab_proc, tab_stock, tab_ledger = st.tabs([
        "🚜 Raw Material Procurement",
        "📦 Consumables & Low-Stock Alerts",
        "💹 Cost (₹/L) & Profit Ledger",
    ])

    with tab_proc:
        st.markdown("### Log Raw Waste / Material Purchase")
        with st.form("add_procurement_form"):
            c1, c2, c3 = st.columns(3)
            p_date = c1.date_input("Date", value=date.today())
            supplier = c2.text_input("Farm / Supplier Name", placeholder="e.g. Ravi Banana Farm")
            dist_km = c3.number_input("Distance (km)", min_value=0.0, max_value=2000.0, value=8.0, step=1.0)

            c4, c5, c6, c7 = st.columns([1.6, 1.0, 0.8, 1.1])
            mat = c4.selectbox(
                "Material",
                [
                    "Banana leaves", "Banana pseudostem", "Banana bunch stalks",
                    "Banana peels", "Drumstick (moringa) leaves", "Jaggery",
                    "Clean wood ash", "Empty bottles / cans", "Caps & QR stickers",
                    "Labour / Electricity", "Other",
                ],
            )
            qty = c5.number_input("Weight / Qty", min_value=0.1, value=25.0, step=1.0)
            unit = c6.selectbox("Unit", ["kg", "L", "pcs", "batch"])
            cost = c7.number_input("Total Cost (₹)", min_value=0.0, value=0.0, step=10.0)

            c8, c9 = st.columns([1, 2])
            batch_link = c8.text_input("Linked Batch ID (optional)", placeholder="e.g. M1-3-001")
            notes = c9.text_input("Notes (optional)")

            if st.form_submit_button("➕ Save Procurement Entry", type="primary"):
                try:
                    add_procurement(p_date.isoformat(), supplier, dist_km, mat, qty, unit, cost, batch_link, notes)
                    if dist_km > 25:
                        st.warning("Saved — note: distance > 25 km may raise transport cost toward interstate ₹2–₹9/kg rates.")
                    else:
                        st.success("Procurement entry saved to SQLite.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        df_p = get_procurement_df()
        if df_p.empty:
            st.info("No procurement entries yet. Log your first waste collection or material purchase above.")
        else:
            df_show = df_p.copy()
            df_show["Distance"] = df_show["distance_km"].apply(lambda d: f"{float(d):.1f} km" + (" ⚠️" if float(d) > 25 else ""))
            df_show["Weight / Qty"] = df_show.apply(lambda r: f"{float(r['quantity']):.1f} {r['unit']}", axis=1)
            df_show["Cost (₹)"] = df_show["total_cost_inr"].apply(lambda c: f"₹{float(c):,.2f}")
            df_show["₹/unit"] = df_show.apply(lambda r: f"₹{float(r['total_cost_inr']) / max(float(r['quantity']), 0.0001):.2f}/{r['unit']}", axis=1)
            st.dataframe(
                df_show[["id", "procured_date", "supplier_name", "Distance", "material_type", "Weight / Qty", "Cost (₹)", "₹/unit", "batch_id"]],
                width="stretch",
                hide_index=True,
            )
            dc1, dc2 = st.columns([1, 3])
            dc1.download_button(
                "⬇️ Export CSV",
                df_p.to_csv(index=False).encode("utf-8"),
                file_name="seller_procurement_log.csv",
                mime="text/csv",
                width="stretch",
            )
            with dc2.expander("Delete a procurement row"):
                del_id = st.number_input("Row ID to delete", min_value=1, step=1, key="del_proc_id")
                if st.button("🗑️ Delete Entry"):
                    delete_procurement(int(del_id))
                    st.success(f"Deleted row {int(del_id)}.")
                    st.rerun()

    with tab_stock:
        st.markdown("### Consumables & Packaging Stock")
        st.caption("Bottling runs automatically deduct bottles, caps, and QR sticker labels when logged in **Bottling & Sales**.")
        df_c = get_consumables_df()
        for _, row in df_c.iterrows():
            is_low = float(row["quantity"]) <= float(row["low_threshold"])
            status_txt = "🔴 LOW STOCK" if is_low else "🟢 OK"
            with st.expander(f"{row['item_name']} — {row['quantity']:.1f} {row['unit']} ({status_txt})", expanded=is_low):
                with st.form(f"cons_form_{row['id']}"):
                    sc1, sc2, sc3 = st.columns(3)
                    nq = sc1.number_input("Current Qty", min_value=0.0, value=float(row["quantity"]), step=1.0)
                    nl = sc2.number_input("Low-Stock Alert At", min_value=0.0, value=float(row["low_threshold"]), step=1.0)
                    nc = sc3.number_input("Est. Cost / Unit (₹)", min_value=0.0, value=float(row["unit_cost_inr"]), step=1.0)
                    if st.form_submit_button("💾 Update Stock"):
                        update_consumable(row["item_name"], nq, nl, nc)
                        st.success(f"Updated {row['item_name']}.")
                        st.rerun()

    with tab_ledger:
        st.markdown("### Cost (₹/L) vs. Revenue & Profit Breakdown")
        fig = go.Figure(
            data=[
                go.Bar(
                    name="Amount (₹)",
                    x=["Total Spent", "Rejected Loss", "Total Revenue", "Net Profit"],
                    y=[kpis["total_spent_inr"], kpis["total_loss_inr"], kpis["revenue_total_inr"], kpis["net_profit_inr"]],
                    marker_color=["#6D4C41", "#C62828", "#2E7D32", "#1565C0" if kpis["net_profit_inr"] >= 0 else "#B42318"],
                    text=[
                        f"₹{kpis['total_spent_inr']:,.0f}",
                        f"₹{kpis['total_loss_inr']:,.0f}",
                        f"₹{kpis['revenue_total_inr']:,.0f}",
                        f"₹{kpis['net_profit_inr']:,.0f}",
                    ],
                    textposition="auto",
                )
            ]
        )
        fig.update_layout(height=320, margin=dict(l=20, r=20, t=20, b=20), plot_bgcolor="#FFFFFF", paper_bgcolor="#FFFFFF", yaxis_title="INR (₹)")
        st.plotly_chart(fig, width="stretch")

        df_o = get_orders_df()
        df_d = get_disposals_df()
        if not df_o.empty:
            st.markdown("**Sales Summary by Batch Type:**")
            grp = df_o.groupby("short_name", as_index=False).agg(
                Orders=("id", "count"),
                Litres_Sold=("litres_total", "sum"),
                Revenue_INR=("total_amount_inr", "sum"),
            )
            st.dataframe(grp, width="stretch", hide_index=True)
        if not df_d.empty:
            st.markdown("**Rejected-Batch Cost Losses:**")
            st.dataframe(df_d[["disposal_date", "batch_id", "reason", "litres_lost", "cost_loss_inr"]], width="stretch", hide_index=True)
        if df_o.empty and kpis["total_spent_inr"] == 0:
            st.info("No real expenses or sales recorded yet. Everything starts honestly at **₹0** until you enter real data.")
