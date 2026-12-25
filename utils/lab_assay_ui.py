"""Reusable expandable UI for Optional Lab Ion Verification (Future / Verified Assay)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd
import streamlit as st

from database.db import (
    delete_lab_assay,
    get_all_samples,
    get_batches,
    get_lab_assays_df,
    insert_lab_assay,
)


def _parse_opt_mg_l(raw: str) -> float | None:
    txt = (raw or "").strip()
    if not txt:
        return None
    val = float(txt)
    if val < 0:
        raise ValueError("Ion concentration cannot be negative.")
    return round(val, 3)


def _fmt_ion(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "Pending Lab Assay"
    try:
        return f"{float(val):.2f}"
    except Exception:
        return str(val)


def render_lab_ion_verification(
    *,
    sample_id: str | None = None,
    include_demo: bool = True,
    key_prefix: str = "lab",
    expanded: bool = False,
) -> None:
    """Render expandable Lab Ion Verification table & optional entry form.

    When sample_id is None, displays the full 4-batch upgrade roadmap table
    defaulting every unassayed batch to 'Pending Lab Assay'.
    """
    samples = get_all_samples()
    sample_map = {s["sample_id"]: s for s in samples}
    assays_df = get_lab_assays_df(sample_id=sample_id)
    verified_count = (
        int((assays_df["assay_status"] == "Verified Assay").sum())
        if not assays_df.empty
        else 0
    )
    status_label = f"Verified Assay ({verified_count})" if verified_count > 0 else "Pending Lab Assay"
    exp_title = f"🧪 Lab Ion Verification (Future / Verified Assay) — {status_label}"

    with st.expander(exp_title, expanded=expanded):
        st.caption(
            "**Sensor Upgrade Path:** Your current ESP32 **TDS/EC** sensor tracks **total dissolved ions** now. "
            "This table stays marked **`Pending Lab Assay`** by default until real laboratory ion-specific results "
            "(**mg/L**) are entered — never showing fabricated NPK numbers."
        )

        # Build overview table defaulting unassayed samples to 'Pending Lab Assay'
        target_sids = [sample_id] if sample_id else [s["sample_id"] for s in samples]
        overview_rows: list[dict[str, Any]] = []
        for sid in target_sids:
            sub = assays_df[assays_df["sample_id"] == sid] if not assays_df.empty else pd.DataFrame()
            v_sub = sub[sub["assay_status"] == "Verified Assay"] if not sub.empty else pd.DataFrame()
            row_src = v_sub.iloc[0] if not v_sub.empty else (sub.iloc[0] if not sub.empty else None)
            if row_src is not None:
                overview_rows.append({
                    "Batch": sample_map[sid]["short_name"] if sid in sample_map else sid,
                    "Status": row_src["assay_status"],
                    "Nitrate/Ammonium N (mg/L)": _fmt_ion(row_src["nitrate_ammonium_n_mgl"]),
                    "Soluble P (mg/L)": _fmt_ion(row_src["soluble_p_mgl"]),
                    "Potassium K+ (mg/L)": _fmt_ion(row_src["potassium_k_mgl"]),
                    "Sodium Na+ (mg/L)": _fmt_ion(row_src["sodium_na_mgl"]),
                    "Chloride Cl- (mg/L)": _fmt_ion(row_src["chloride_cl_mgl"]),
                    "Lab / Date": f"{row_src['lab_name'] or '—'} ({row_src['assay_date'] or '—'})",
                })
            else:
                overview_rows.append({
                    "Batch": sample_map[sid]["short_name"] if sid in sample_map else sid,
                    "Status": "Pending Lab Assay",
                    "Nitrate/Ammonium N (mg/L)": "Pending Lab Assay",
                    "Soluble P (mg/L)": "Pending Lab Assay",
                    "Potassium K+ (mg/L)": "Pending Lab Assay",
                    "Sodium Na+ (mg/L)": "Pending Lab Assay",
                    "Chloride Cl- (mg/L)": "Pending Lab Assay",
                    "Lab / Date": "—",
                })
        st.dataframe(pd.DataFrame(overview_rows), width="stretch", hide_index=True)

        # Optional Lab Assay Entry Form
        st.markdown("##### Enter Optional Lab Ion Assay (leave blank for Pending)")
        with st.form(f"{key_prefix}_lab_ion_form_{sample_id or 'all'}", clear_on_submit=True):
            if sample_id:
                chosen_sid = sample_id
                batches = get_batches(sample_id=sample_id, include_demo=include_demo)
                batch_opts = ["(Unassigned)"] + [b["batch_id"] for b in batches]
                chosen_bid = st.selectbox("Linked Batch (optional)", batch_opts, key=f"{key_prefix}_bid_{sample_id}")
            else:
                c_sel1, c_sel2 = st.columns(2)
                chosen_sid = c_sel1.selectbox(
                    "Sample / Batch Group",
                    options=[s["sample_id"] for s in samples],
                    format_func=lambda k: sample_map[k]["name"],
                    key=f"{key_prefix}_sid_all",
                )
                batches = get_batches(sample_id=chosen_sid, include_demo=include_demo)
                batch_opts = ["(Unassigned)"] + [b["batch_id"] for b in batches]
                chosen_bid = c_sel2.selectbox("Linked Batch (optional)", batch_opts, key=f"{key_prefix}_bid_all")

            i1, i2, i3, i4, i5 = st.columns(5)
            n_in = i1.text_input("Nitrate/Ammonium N (mg/L)", placeholder="e.g. 120")
            p_in = i2.text_input("Soluble P (mg/L)", placeholder="e.g. 18")
            k_in = i3.text_input("Potassium K+ (mg/L)", placeholder="e.g. 480")
            na_in = i4.text_input("Sodium Na+ (mg/L)", placeholder="e.g. 35")
            cl_in = i5.text_input("Chloride Cl- (mg/L)", placeholder="e.g. 60")

            m1, m2, m3 = st.columns([1.4, 1.0, 1.6])
            lab_in = m1.text_input("Lab / Institution Name", placeholder="e.g. District Soil & Water Lab")
            date_in = m2.date_input("Assay Date", value=date.today())
            notes_in = m3.text_input("Method / Notes (optional)", placeholder="e.g. IC / Flame photometry / Kit")

            if st.form_submit_button("Save Lab Assay Record", type="primary"):
                try:
                    n_val = _parse_opt_mg_l(n_in)
                    p_val = _parse_opt_mg_l(p_in)
                    k_val = _parse_opt_mg_l(k_in)
                    na_val = _parse_opt_mg_l(na_in)
                    cl_val = _parse_opt_mg_l(cl_in)
                    bid = None if chosen_bid == "(Unassigned)" else chosen_bid
                    insert_lab_assay(
                        sample_id=chosen_sid,
                        batch_id=bid,
                        nitrate_ammonium_n_mgl=n_val,
                        soluble_p_mgl=p_val,
                        potassium_k_mgl=k_val,
                        sodium_na_mgl=na_val,
                        chloride_cl_mgl=cl_val,
                        lab_name=lab_in,
                        assay_date=date_in.isoformat(),
                        notes=notes_in,
                    )
                    if any(v is not None for v in (n_val, p_val, k_val, na_val, cl_val)):
                        st.success(f"Saved **Verified Assay** for {sample_map[chosen_sid]['short_name']}.")
                    else:
                        st.info(f"Saved placeholder as **Pending Lab Assay** for {sample_map[chosen_sid]['short_name']}.")
                    st.rerun()
                except ValueError as exc:
                    st.error(f"Invalid number entered: {exc}")

        if not assays_df.empty:
            st.markdown("##### Logged Assay History")
            for _, row in assays_df.iterrows():
                c_txt, c_del = st.columns([9, 1])
                c_txt.markdown(
                    f"**{row['sample_short']}** (`{row['assay_status']}`) — "
                    f"N: `{_fmt_ion(row['nitrate_ammonium_n_mgl'])}` | "
                    f"P: `{_fmt_ion(row['soluble_p_mgl'])}` | "
                    f"K+: `{_fmt_ion(row['potassium_k_mgl'])}` | "
                    f"Na+: `{_fmt_ion(row['sodium_na_mgl'])}` | "
                    f"Cl-: `{_fmt_ion(row['chloride_cl_mgl'])}` mg/L · "
                    f"*{row['lab_name'] or 'Lab not specified'} ({row['assay_date'] or '—'})*"
                )
                if c_del.button("🗑️", key=f"{key_prefix}_del_assay_{row['id']}", help="Delete lab assay record"):
                    delete_lab_assay(int(row["id"]))
                    st.rerun()
