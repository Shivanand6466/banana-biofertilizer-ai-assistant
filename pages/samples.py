"""Sample Management — view & edit the four experimental formulations and batches."""

from __future__ import annotations

from datetime import date

import streamlit as st

from database.db import (
    add_ingredient,
    delete_batch,
    delete_ingredient,
    get_all_samples,
    get_batches,
    get_ingredients,
    update_ingredient,
    update_sample_meta,
    upsert_batch,
)
from utils.helpers import compute_fermentation_day
from utils.lab_assay_ui import render_lab_ion_verification


def render(include_demo: bool) -> None:
    st.markdown("## 🧪 Sample Management")
    st.markdown(
        '<div class="bb-disclaimer"><b>Experimental Formulations Notice:</b> The four banana waste recipes below '
        'are <b>experimental formulations</b>, not laboratory-verified fertilizers. Do not claim exact NPK content '
        'without laboratory results. <b>Crop growth stage</b> is distinct from <b>fermentation duration (days)</b>.</div>',
        unsafe_allow_html=True,
    )

    samples = get_all_samples()
    tabs = st.tabs([s["short_name"] for s in samples])

    for tab, sample in zip(tabs, samples):
        sid = sample["sample_id"]
        with tab:
            st.markdown(f"### {sample['name']}")
            c_meta1, c_meta2 = st.columns([2, 1])
            with c_meta1:
                st.write(f"**Purpose:** {sample['purpose']}")
            with c_meta2:
                st.info(
                    f"**Target Crop Stage (plant age):** {sample['crop_growth_stage']}\n\n"
                    f"**Fermentation Duration (jar time):** 12–15 days *(separate from crop stage)*\n\n"
                    f"**Target Final Volume:** {sample['target_volume_ml']:.0f} mL"
                )

            # Edit sample metadata
            with st.expander("✏️ Edit Formulation Purpose / Metadata"):
                with st.form(f"meta_form_{sid}"):
                    new_stage = st.text_input("Target Crop Stage (plant age — NOT fermentation duration)", value=sample["crop_growth_stage"])
                    new_vol = st.number_input("Target final batch volume (mL)", min_value=50.0, max_value=100000.0, value=float(sample["target_volume_ml"]), step=50.0)
                    new_purpose = st.text_area("Experimental purpose", value=sample["purpose"], height=90)
                    if st.form_submit_button("Save Metadata", type="primary"):
                        update_sample_meta(sid, new_purpose, new_vol, new_stage)
                        st.success("Sample metadata updated.")
                        st.rerun()

            # Ingredient editor
            st.markdown("#### 🧾 Ingredients (Editable)")
            ingredients = get_ingredients(sid)
            for ing in ingredients:
                with st.form(f"ing_form_{ing['id']}"):
                    col1, col2, col3, col4, col5 = st.columns([2.6, 1.2, 0.9, 1.0, 2.2])
                    name_val = col1.text_input("Ingredient", value=ing["ingredient_name"], label_visibility="collapsed")
                    qty_default = float(ing["quantity"]) if ing["quantity"] is not None else 0.0
                    qty_val = col2.number_input("Qty", value=qty_default, min_value=0.0, step=0.5, label_visibility="collapsed")
                    unit_val = col3.selectbox("Unit", ["g", "mL", "kg", "L"], index=["g", "mL", "kg", "L"].index(ing["unit"]) if ing["unit"] in ["g", "mL", "kg", "L"] else 0, label_visibility="collapsed")
                    opt_val = col4.checkbox("Optional", value=bool(ing["is_optional"]))
                    notes_val = col5.text_input("Notes", value=ing["notes"] or "", label_visibility="collapsed", placeholder="Notes")
                    b1, b2, _ = st.columns([1.2, 1.1, 4])
                    save_btn = b1.form_submit_button("Update")
                    del_btn = b2.form_submit_button("Delete")
                    if save_btn:
                        # Keep None if water is left at 0
                        stored_qty = None if (name_val.strip().lower() == "water" and qty_val == 0.0) else qty_val
                        update_ingredient(ing["id"], name_val, stored_qty, unit_val, int(opt_val), notes_val)
                        st.success(f"Updated '{name_val}'.")
                        st.rerun()
                    if del_btn:
                        delete_ingredient(ing["id"])
                        st.warning(f"Removed '{ing['ingredient_name']}'.")
                        st.rerun()

            with st.expander("➕ Add Ingredient to Formulation"):
                with st.form(f"add_ing_{sid}"):
                    a1, a2, a3, a4 = st.columns([2.6, 1.2, 1.0, 1.0])
                    aname = a1.text_input("Ingredient Name")
                    aqty = a2.number_input("Quantity", min_value=0.0, value=5.0, step=0.5)
                    aunit = a3.selectbox("Unit", ["g", "mL", "kg", "L"])
                    aopt = a4.checkbox("Optional additive")
                    anotes = st.text_input("Notes (optional)")
                    if st.form_submit_button("Add Ingredient", type="primary"):
                        if not aname.strip():
                            st.error("Ingredient name is required.")
                        else:
                            add_ingredient(sid, aname, aqty, aunit, int(aopt), anotes)
                            st.success(f"Added '{aname}' to {sid}.")
                            st.rerun()

            # Fermentation batches section
            st.markdown("#### 🪣 Fermentation Batches & Actual Duration")
            batches = get_batches(sample_id=sid, include_demo=include_demo)
            if batches:
                for b in batches:
                    fday = compute_fermentation_day(b["fermentation_start_date"])
                    tag = " [DEMO]" if b["is_demo"] else " [REAL]"
                    qc_st = b.get("qc_status") or "PENDING"
                    b_locked = bool(int(b.get("bottling_locked") or 0) == 1 or qc_st == "REJECTED")
                    qc_lbl = "⛔ REJECTED · BOTTLING LOCKED" if b_locked else f"QC: {qc_st}"
                    with st.expander(f"Batch `{b['batch_id']}`{tag} — {b['status'].upper()} | {qc_lbl} | Started {b['fermentation_start_date']} (Day {fday})"):
                        if b_locked:
                            st.error(
                                f"**`qc_status = REJECTED` — Bottling is LOCKED even if pH looks normal.** "
                                f"{b.get('qc_reason') or 'Auto-Reject QC tag logged.'}"
                            )
                        with st.form(f"edit_batch_{b['batch_id']}"):
                            bc1, bc2, bc3 = st.columns(3)
                            prep_d = bc1.date_input("Preparation date", value=date.fromisoformat(b["preparation_date"][:10]))
                            start_d = bc2.date_input("Fermentation start date", value=date.fromisoformat(b["fermentation_start_date"][:10]))
                            status = bc3.selectbox(
                                "Status",
                                ["active", "monitoring", "paused", "completed", "archived"],
                                index=["active", "monitoring", "paused", "completed", "archived"].index(b["status"]),
                            )
                            bc4, bc5, bc6 = st.columns(3)
                            planned_d = bc4.number_input("Fermentation Duration target (days · typical: 12–15)", min_value=1, max_value=365, value=int(b["planned_fermentation_days"] or 14))
                            actual_d = bc5.number_input("Actual Fermentation Duration (days, 0 if ongoing)", min_value=0, max_value=365, value=int(b["actual_fermentation_days"] or 0))
                            water_ml = bc6.number_input("Water recorded (mL)", min_value=0.0, max_value=50000.0, value=float(b["water_volume_ml"] or 0.0), step=5.0)
                            bnotes = st.text_area("Batch notes", value=b["notes"] or "", height=70)
                            sb1, sb2, _ = st.columns([1.3, 1.3, 4])
                            if sb1.form_submit_button("Save Batch", type="primary"):
                                if b_locked and status == "completed":
                                    st.error("Cannot mark batch as **completed / bottled** while `qc_status = REJECTED` and bottling is LOCKED.")
                                else:
                                    upsert_batch(
                                        b["batch_id"], sid, prep_d.isoformat(), start_d.isoformat(),
                                        int(planned_d), int(actual_d) if actual_d > 0 else None,
                                        float(water_ml) if water_ml > 0 else None, status, bnotes, is_demo=int(b["is_demo"]),
                                    )
                                    st.success(f"Updated batch {b['batch_id']}.")
                                    st.rerun()
                            if sb2.form_submit_button("Delete Batch"):
                                delete_batch(b["batch_id"])
                                st.warning(f"Deleted batch {b['batch_id']}.")
                                st.rerun()
            else:
                st.info("No batches recorded for this sample yet. Create a real fermentation batch below.")

            with st.expander("➕ Create New Real Fermentation Batch"):
                with st.form(f"new_batch_{sid}"):
                    default_bid = f"BATCH-{sid.replace('SAMPLE_', 'S')}-{date.today().strftime('%Y%m%d')}"
                    n_bid = st.text_input("Batch ID", value=default_bid)
                    nc1, nc2, nc3 = st.columns(3)
                    n_prep = nc1.date_input("Preparation date", value=date.today())
                    n_start = nc2.date_input("Fermentation start date", value=date.today())
                    n_status = nc3.selectbox("Initial status", ["active", "monitoring", "paused", "completed"])
                    nc4, nc5, nc6 = st.columns(3)
                    n_plan = nc4.number_input("Fermentation Duration target (days · typical: 12–15)", min_value=1, max_value=365, value=14)
                    n_act = nc5.number_input("Actual Fermentation Duration (days, 0 if ongoing)", min_value=0, max_value=365, value=0)
                    n_water = nc6.number_input("Water added (mL, targeting 500 mL final)", min_value=0.0, max_value=50000.0, value=380.0, step=5.0)
                    n_notes = st.text_area("Preparation notes (e.g., moringa leaf freshness, wood ash weight, peel ripeness)")
                    if st.form_submit_button("Create Batch", type="primary"):
                        if not n_bid.strip():
                            st.error("Batch ID is required.")
                        else:
                            upsert_batch(
                                n_bid.strip(), sid, n_prep.isoformat(), n_start.isoformat(),
                                int(n_plan), int(n_act) if n_act > 0 else None,
                                float(n_water) if n_water > 0 else None, n_status, n_notes, is_demo=0,
                            )
                            st.success(f"Created real batch `{n_bid.strip()}`.")
                            st.rerun()

            # Optional Lab Ion Verification (Future / Verified Assay) — Pending Lab Assay by default
            st.markdown("#### 🧪 Lab Ion Verification")
            render_lab_ion_verification(
                sample_id=sid,
                include_demo=include_demo,
                key_prefix=f"smp_{sid}",
                expanded=False,
            )
