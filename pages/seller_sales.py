"""Seller Module 3 — Bottling Yield, Bottle Inventory, Disposals, Buyer Orders & QR Labels."""

from __future__ import annotations

from datetime import date

import plotly.express as px
import streamlit as st

from database.db import (
    get_all_samples,
    get_batch_qc_summary,
    get_batches,
    get_latest_reading_per_sample,
)
from database.seller_db import (
    BOTTLE_LITRES,
    ensure_seller_tables,
    get_bottling_df,
    get_disposals_df,
    get_drums_df,
    get_inventory_df,
    get_orders_df,
    mark_order_paid,
    record_bottling_run,
    record_buyer_order,
    record_rejected_disposal,
)
from utils.qr_label_ui import render_bottle_qr_label_section


def render(include_demo: bool) -> None:
    ensure_seller_tables()
    st.markdown("## 🍾 Bottling Yield, Inventory & Buyer Sales")
    st.caption(
        "Strain & bottle **APPROVED / safe** batches only (REJECTED/HOLD batches are **hard-locked**), "
        "track filtration loss % and shelf life, manage bottle stock, record buyer orders, and print **QR Bottle Stickers**."
    )

    samples = get_all_samples()
    s_map = {s["sample_id"]: s for s in samples}

    tab_bottle, tab_inv, tab_sales, tab_disp, tab_qr = st.tabs([
        "🍾 Log Bottling Yield",
        "📦 Bottle Inventory",
        "🧾 Buyer Orders & Sales",
        "⛔ Rejected Disposals",
        "🏷️ QR Bottle Stickers",
    ])

    with tab_bottle:
        st.markdown("### Record Straining & Bottling Run")
        df_drums = get_drums_df()
        drum_opts = ["(Manual Batch ID)"] + (df_drums["drum_id"].tolist() if not df_drums.empty else [])
        sel_drum = st.selectbox("Select Production Drum (optional)", drum_opts)

        def_sid = "SAMPLE_01"
        def_bid = ""
        def_vol = 100.0
        drum_id_val = ""
        if sel_drum != "(Manual Batch ID)" and not df_drums.empty:
            row = df_drums[df_drums["drum_id"] == sel_drum].iloc[0]
            def_sid = row["sample_id"]
            def_bid = row["batch_id"]
            def_vol = float(row["volume_l"])
            drum_id_val = sel_drum

        with st.form("bottling_run_form"):
            c1, c2, c3 = st.columns(3)
            b_date = c1.date_input("Bottling Date", value=date.today())
            b_sid = c2.selectbox("Batch Type", list(s_map.keys()), index=list(s_map.keys()).index(def_sid), format_func=lambda sid: s_map[sid]["short_name"])
            b_id = c3.text_input("Batch ID", value=def_bid, placeholder="e.g. M1-3-001")

            c4, c5, c6, c7 = st.columns(4)
            drum_vol = c4.number_input("Drum Liquid (L)", min_value=0.5, max_value=5000.0, value=def_vol, step=1.0)
            b_500 = c5.number_input("500 mL Bottles", min_value=0, value=0, step=1)
            b_1l = c6.number_input("1 L Bottles", min_value=0, value=0, step=1)
            b_5l = c7.number_input("5 L Cans", min_value=0, value=0, step=1)

            c8, c9, c10 = st.columns([1.2, 1.0, 1.4])
            prod_cost = c8.number_input("Direct Batch Cost (₹, optional)", min_value=0.0, value=0.0, step=50.0)
            shelf_days = c9.number_input("Shelf-Life (days)", min_value=7, max_value=365, value=90, step=5)
            deduct = c10.checkbox("Auto-deduct bottles, caps & QR labels from stock", value=True)
            b_notes = st.text_input("Straining / filtration notes")

            if st.form_submit_button("🍾 Record Bottling Run", type="primary"):
                try:
                    record_bottling_run(
                        bottling_date=b_date.isoformat(),
                        batch_id=b_id,
                        sample_id=b_sid,
                        drum_volume_l=float(drum_vol),
                        bottles_500ml=int(b_500),
                        bottles_1l=int(b_1l),
                        bottles_5l=int(b_5l),
                        production_cost_inr=float(prod_cost),
                        shelf_life_days=int(shelf_days),
                        drum_id=drum_id_val,
                        notes=b_notes,
                        deduct_packaging=deduct,
                    )
                    st.success(f"Bottling run saved for **`{b_id.upper()}`**! Inventory updated automatically.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        df_b = get_bottling_df()
        if not df_b.empty:
            st.markdown("### Bottling Run History")
            st.dataframe(
                df_b[["bottling_date", "batch_id", "short_name", "drum_volume_l", "strained_l", "loss_pct", "bottles_500ml", "bottles_1l", "bottles_5l", "best_before_date"]],
                width="stretch",
                hide_index=True,
            )

    with tab_inv:
        st.markdown("### Live Bottle Stock (Bottled − Sold)")
        inv = get_inventory_df()
        st.dataframe(inv.drop(columns=["sample_id"]), width="stretch", hide_index=True)
        if not inv.empty and inv["Stock (L)"].sum() > 0:
            fig = px.bar(inv, x="Batch Type", y="Stock (L)", color="Bottle Size", barmode="stack", title="Available Litres in Stock")
            fig.update_layout(height=300, plot_bgcolor="#FFFFFF", paper_bgcolor="#FFFFFF")
            st.plotly_chart(fig, width="stretch")

    with tab_sales:
        st.markdown("### Record Farmer / Buyer Order")
        with st.form("buyer_order_form"):
            oc1, oc2, oc3 = st.columns(3)
            o_date = oc1.date_input("Order Date", value=date.today())
            buyer = oc2.text_input("Buyer / Farmer Name", placeholder="e.g. Srinivas Rao")
            village = oc3.text_input("Village / Town", placeholder="e.g. Tekkali")

            oc4, oc5, oc6 = st.columns(3)
            phone = oc4.text_input("Phone (optional)")
            crop = oc5.selectbox("Crop", ["Banana", "Paddy", "Vegetables", "Chilli", "Pulses", "Other"])
            o_sid = oc6.selectbox("Batch Type", list(s_map.keys()), format_func=lambda sid: s_map[sid]["short_name"], key="ord_sid")

            oc7, oc8, oc9, oc10 = st.columns([1.2, 1.0, 1.0, 1.0])
            o_bid = oc7.text_input("Batch ID (traceability)", placeholder="e.g. M1-3-001")
            b_size = oc8.selectbox("Size", list(BOTTLE_LITRES.keys()), index=1)
            o_qty = oc9.number_input("Qty (bottles)", min_value=1, value=1, step=1)
            u_price = oc10.number_input("Price / Bottle (₹)", min_value=0.0, value=0.0, step=10.0)

            oc11, oc12, oc13 = st.columns(3)
            pay_st = oc11.selectbox("Payment Status", ["Paid", "Pending"])
            pay_mode = oc12.selectbox("Payment Mode", ["UPI", "Cash", "Credit", "Bank Transfer"])
            o_notes = oc13.text_input("Delivery notes")

            if st.form_submit_button("🧾 Save Order", type="primary"):
                try:
                    record_buyer_order(
                        o_date.isoformat(), buyer, village, phone, crop, o_sid, o_bid,
                        b_size, int(o_qty), float(u_price), pay_st, pay_mode, o_notes,
                    )
                    st.success(f"Saved order for **{buyer}** — ₹{int(o_qty) * float(u_price):,.2f} ({pay_st}).")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        df_o = get_orders_df()
        if df_o.empty:
            st.info("No buyer orders recorded yet.")
        else:
            st.dataframe(
                df_o[["id", "order_date", "buyer_name", "village", "crop", "short_name", "batch_id", "bottle_size", "quantity_bottles", "total_amount_inr", "payment_status", "payment_mode"]],
                width="stretch",
                hide_index=True,
            )
            c_exp, c_pay = st.columns([1.2, 2.5])
            c_exp.download_button(
                "⬇️ Export Sales CSV",
                df_o.to_csv(index=False).encode("utf-8"),
                file_name="seller_sales_ledger.csv",
                mime="text/csv",
                width="stretch",
            )
            pending_df = df_o[df_o["payment_status"] == "Pending"]
            if not pending_df.empty:
                with c_pay.expander(f"Mark Pending Order as Paid ({len(pending_df)} pending)"):
                    pid = st.selectbox("Select Order ID", pending_df["id"].tolist())
                    if st.button("✅ Mark Paid"):
                        mark_order_paid(int(pid))
                        st.success(f"Order #{pid} marked Paid.")
                        st.rerun()

    with tab_disp:
        st.markdown("### Rejected-Batch Disposal & Cost Loss Log")
        st.caption("Never bottle spoiled batches. Record every `REJECTED` batch disposal here so losses appear honestly in the **Profit Ledger**.")
        with st.form("disposal_form"):
            dc1, dc2, dc3 = st.columns(3)
            d_date = dc1.date_input("Disposal Date", value=date.today())
            d_bid = dc2.text_input("Rejected Batch ID", placeholder="e.g. M7-8-002")
            d_sid = dc3.selectbox("Batch Type", list(s_map.keys()), format_func=lambda sid: s_map[sid]["short_name"], key="disp_sid")

            dc4, dc5, dc6 = st.columns(3)
            d_reason = dc4.selectbox("Reject Reason", ["Rotten Egg / Sulfur", "Sharp Ammonia", "Sewage / Butyric", "Fuzzy Colored Mold (Green/Black/Blue)", "Out-of-range pH / TDS", "Other"])
            d_litres = dc5.number_input("Litres Lost", min_value=0.0, value=0.0, step=1.0)
            d_loss = dc6.number_input("Cost Loss (₹)", min_value=0.0, value=0.0, step=20.0)

            d_method = st.text_input("Safe Disposal Method", value="Composted safely / neutralized away from water sources")
            d_drum = st.text_input("Drum ID (optional)")
            if st.form_submit_button("⛔ Log Disposal", type="primary"):
                try:
                    record_rejected_disposal(d_date.isoformat(), d_bid, d_sid, d_reason, float(d_litres), float(d_loss), d_method, d_drum)
                    st.success("Disposal & cost loss recorded.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        df_disp = get_disposals_df()
        if not df_disp.empty:
            st.dataframe(df_disp[["disposal_date", "batch_id", "reason", "litres_lost", "cost_loss_inr", "disposal_method"]], width="stretch", hide_index=True)

    with tab_qr:
        st.markdown("### 🏷️ Bottle QR Sticker Cards (Unlocked Only for `APPROVED` Batches)")
        sel_s = st.selectbox("Select Batch Type for QR Labels", list(s_map.keys()), format_func=lambda sid: f"{s_map[sid]['name']}", key="seller_qr_sid")
        batches = get_batches(sel_s, include_demo=include_demo)
        if not batches:
            st.info("No batches found for this formulation yet. Start a drum in **Drums & Daily Tasks**.")
        else:
            latest_r = get_latest_reading_per_sample(include_demo=include_demo).get(sel_s)
            qc_sum = get_batch_qc_summary(sel_s, include_demo=include_demo)
            render_bottle_qr_label_section(
                s_map[sel_s],
                batches[0],
                latest_r,
                qc_sum,
                key_prefix=f"seller_qr_{sel_s}",
            )
