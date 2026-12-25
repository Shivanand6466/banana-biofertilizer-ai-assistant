"""Seller Module 2 — Drum Scaling (50 L / 100 L / 200 L) & Daily Submerged-Fermentation Task Checklist."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from database.db import get_all_samples, get_ingredients
from database.seller_db import (
    create_production_drum,
    drum_day_number,
    ensure_seller_tables,
    get_drums_df,
    get_tasks_df,
    save_daily_task,
    update_drum_status,
)


def _format_scaled_qty(qty: float | None, unit: str, scale_factor: float) -> str:
    if qty is None:
        return "Fill to target drum volume"
    scaled = qty * scale_factor
    if unit.lower() == "g" and scaled >= 1000.0:
        return f"{scaled / 1000.0:.2f} kg"
    if unit.lower() == "ml" and scaled >= 1000.0:
        return f"{scaled / 1000.0:.2f} L"
    return f"{scaled:.1f} {unit}"


def render(_include_demo: bool) -> None:
    ensure_seller_tables()
    st.markdown("## 🛢️ Drums, Scaling & Daily Fermentation Tasks")
    st.caption(
        "Scale the 4 **submerged aqueous fermentation** recipes cleanly for **50 L / 100 L / 200 L** village drums "
        "and track daily operator tasks (**stirring, keeping solids submerged, skimming Kahm film, vent check**)."
    )

    samples = get_all_samples()
    s_map = {s["sample_id"]: s for s in samples}
    tab_scale, tab_drums, tab_tasks = st.tabs([
        "⚖️ Drum Scaling & Start Batch",
        "🛢️ Active Drums Board",
        "✅ Daily Submerged-Fermentation Checklist",
    ])

    with tab_scale:
        st.markdown("### Scale Recipe from 500 mL Lab Batch → Production Drum")
        c1, c2 = st.columns([1.6, 1.4])
        sel_sid = c1.selectbox(
            "Batch Formulation",
            options=list(s_map.keys()),
            format_func=lambda sid: f"{s_map[sid]['name']} (Crop Stage: {s_map[sid]['crop_growth_stage']})",
        )
        preset = c2.radio("Drum Size", [50, 100, 200, 0], format_func=lambda v: f"{v} L" if v > 0 else "Custom", horizontal=True)
        if preset == 0:
            vol_l = st.number_input("Custom Volume (Litres)", min_value=1.0, max_value=5000.0, value=20.0, step=5.0)
        else:
            vol_l = float(preset)

        base_ml = float(s_map[sel_sid].get("target_volume_ml", 500.0) or 500.0)
        factor = (vol_l * 1000.0) / base_ml
        st.info(
            f"**{s_map[sel_sid]['short_name']}** scaled to **{vol_l:.0f} L** (`×{factor:.0f}` of {base_ml:.0f} mL lab recipe) · "
            f"**Target Crop Stage:** {s_map[sel_sid]['crop_growth_stage']} *(separate from **Fermentation Duration: 12–15 days**)*"
        )
        ings = get_ingredients(sel_sid)
        scaled_rows = [
            {
                "Ingredient": i["ingredient_name"],
                "Lab Base (500 mL)": f"{i['quantity']:.1f} {i['unit']}" if i["quantity"] is not None else "To 500 mL mark",
                f"Scaled for {vol_l:.0f} L Drum": _format_scaled_qty(i["quantity"], i["unit"], factor),
                "Role / Note": i["notes"] or "",
            }
            for i in ings
        ]
        st.dataframe(pd.DataFrame(scaled_rows), width="stretch", hide_index=True)
        st.caption("⚠️ Experimental formulation — not laboratory-verified NPK. Keep chopped banana residues **fully submerged in water** (submerged aqueous fermentation, not osmosis).")

        st.divider()
        st.markdown("### 🚀 Start New Production Drum")
        with st.form("start_drum_form"):
            dc1, dc2, dc3 = st.columns(3)
            drum_id = dc1.text_input("Drum ID", placeholder="e.g. DRUM-01")
            batch_id = dc2.text_input("Batch ID (used for QR & QC)", placeholder="e.g. M1-3-001")
            start_dt = dc3.date_input("Start Date", value=date.today())

            dc4, dc5, dc6 = st.columns(3)
            target_days = dc4.number_input("Fermentation Target (days)", min_value=7, max_value=30, value=14, step=1)
            base_tds = dc5.number_input("Baseline Water TDS (ppm, optional)", min_value=0.0, max_value=5000.0, value=0.0, step=10.0)
            notes = dc6.text_input("Notes (water source, vessel type)")

            if st.form_submit_button("🛢️ Start Production Drum", type="primary"):
                try:
                    create_production_drum(
                        drum_id=drum_id,
                        batch_id=batch_id,
                        sample_id=sel_sid,
                        volume_l=vol_l,
                        baseline_water_tds=float(base_tds) if base_tds > 0 else None,
                        start_date=start_dt.isoformat(),
                        target_days=int(target_days),
                        notes=notes,
                    )
                    st.success(f"Started **{drum_id.upper()}** (`{batch_id.upper()}`, {vol_l:.0f} L)! Linked automatically to **Monitoring & QC Lock** and **QR Labels**.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    with tab_drums:
        st.markdown("### Active & Historical Drums")
        df_d = get_drums_df()
        if df_d.empty:
            st.info("No production drums created yet. Start your first scaled drum in **Drum Scaling & Start Batch**.")
        else:
            for _, d in df_d.iterrows():
                day_n = drum_day_number(d["start_date"])
                td = int(d["target_days"])
                pct = min(1.0, day_n / max(1, td))
                lock_txt = "⛔ QC LOCKED" if int(d["bottling_locked"]) == 1 else f"QC: {d['qc_status']}"
                with st.expander(
                    f"{d['drum_id']} · {d['batch_id']} ({d['short_name']}, {d['volume_l']:.0f} L) — Day {day_n}/{td} · {d['status']} · {lock_txt}",
                    expanded=d["status"] in ("FERMENTING", "READY_TO_STRAIN"),
                ):
                    st.progress(pct, text=f"Fermentation Duration: Day {day_n} of {td} (Target Crop Stage: {d['crop_growth_stage']})")
                    bc1, bc2, bc3 = st.columns([1.4, 1.4, 1.2])
                    bc1.write(f"**Baseline Water TDS:** {d['baseline_water_tds'] if d['baseline_water_tds'] else 'Not recorded'} ppm")
                    bc2.write(f"**Started:** {d['start_date']}")
                    new_st = bc3.selectbox(
                        "Update Status",
                        ["FERMENTING", "READY_TO_STRAIN", "BOTTLED", "REJECTED"],
                        index=["FERMENTING", "READY_TO_STRAIN", "BOTTLED", "REJECTED"].index(d["status"]),
                        key=f"dst_{d['drum_id']}",
                    )
                    if new_st != d["status"] and st.button("Save Status", key=f"dsb_{d['drum_id']}"):
                        update_drum_status(d["drum_id"], new_st)
                        st.success(f"Updated {d['drum_id']} → {new_st}.")
                        st.rerun()

    with tab_tasks:
        st.markdown("### Daily Submerged-Fermentation Task Checklist")
        df_d = get_drums_df()
        active = df_d[df_d["status"].isin(["FERMENTING", "READY_TO_STRAIN"])] if not df_d.empty else pd.DataFrame()
        if active.empty:
            st.info("No active fermenting drums right now. Start a drum first to log daily submerged-fermentation checks.")
        else:
            t_date = st.date_input("Checklist Date", value=date.today(), key="task_log_date")
            existing = get_tasks_df(task_date=t_date.isoformat())
            ex_map = {r["drum_id"]: r for _, r in existing.iterrows()} if not existing.empty else {}

            for _, d in active.iterrows():
                did = d["drum_id"]
                prev = ex_map.get(did)
                day_n = drum_day_number(d["start_date"])
                done_tag = "✅ Logged" if prev is not None else "⏳ Due"
                with st.form(f"task_form_{did}_{t_date}"):
                    st.markdown(f"**{did} · {d['batch_id']}** ({d['short_name']}, {d['volume_l']:.0f} L — Day {day_n}/{int(d['target_days'])}) — *{done_tag}*")
                    tc1, tc2, tc3, tc4 = st.columns(4)
                    c_stir = tc1.checkbox("Stirred gently once", value=bool(prev["stirred"]) if prev is not None else False)
                    c_sub = tc2.checkbox("Solids kept submerged", value=bool(prev["solids_submerged"]) if prev is not None else False)
                    c_kahm = tc3.checkbox("Kahm film skimmed (if any)", value=bool(prev["kahm_skimmed"]) if prev is not None else False)
                    c_vent = tc4.checkbox("Airlock / vent checked", value=bool(prev["vent_checked"]) if prev is not None else False)
                    note = st.text_input("Operator note", value=str(prev["operator_note"]) if prev is not None else "", placeholder="e.g. light foam, no fuzzy mold")
                    if st.form_submit_button("💾 Save Today's Check"):
                        save_daily_task(did, t_date.isoformat(), c_stir, c_sub, c_kahm, c_vent, note)
                        st.success(f"Saved checklist for **{did}** ({t_date.isoformat()}).")
                        st.rerun()

        hist = get_tasks_df()
        if not hist.empty:
            st.markdown("### Task Log History")
            st.dataframe(hist[["task_date", "drum_id", "stirred", "solids_submerged", "kahm_skimmed", "vent_checked", "operator_note"]].head(30), width="stretch", hide_index=True)
