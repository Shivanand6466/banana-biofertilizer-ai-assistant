"""Sample Monitoring — individual sample dashboard, charts, manual entry & CSV export."""

from __future__ import annotations

from datetime import date, datetime, time

import pandas as pd
import streamlit as st

from ai.analysis import analyze_sample
from database.db import (
    delete_observation,
    evaluate_qc_tags,
    get_all_samples,
    get_batch_qc_summary,
    get_batches,
    get_ingredients,
    get_observations_df,
    get_sensor_readings_df,
    get_settings,
    insert_observation,
    insert_sensor_reading,
    parse_qc_tags,
)
from database.schema import QC_REJECT_TAGS, QC_SAFE_TAGS
from utils.charts import metric_trend_chart
from utils.helpers import (
    compute_fermentation_day,
    fmt_timestamp,
    fmt_val,
    kpi_card_html,
    safe_html,
    source_badge_html,
)
from utils.qr_label_ui import render_bottle_qr_label_section


def _qc_badge_html(qc_status: str, locked: bool = False) -> str:
    st_up = str(qc_status or "PENDING").upper()
    if st_up == "REJECTED":
        return (
            '<span style="display:inline-block;padding:0.18rem 0.6rem;border-radius:999px;'
            'background:#FDECEC;color:#B42318;border:1px solid #F5C2C0;font-size:0.74rem;font-weight:700;">'
            '⛔ qc_status = REJECTED · BOTTLING LOCKED</span>'
        )
    if st_up == "HOLD" or locked:
        return (
            '<span style="display:inline-block;padding:0.18rem 0.6rem;border-radius:999px;'
            'background:#FFF4E0;color:#9A6B00;border:1px solid #F0D290;font-size:0.74rem;font-weight:700;">'
            '⏸ qc_status = HOLD · BOTTLING LOCKED</span>'
        )
    if st_up == "APPROVED":
        return (
            '<span style="display:inline-block;padding:0.18rem 0.6rem;border-radius:999px;'
            'background:#1B5E20;color:#FFFFFF;border:1px solid #144A18;font-size:0.74rem;font-weight:700;">'
            '✅ APPROVED · QR LABEL READY</span>'
        )
    if st_up == "SAFE_ACTIVE":
        return (
            '<span style="display:inline-block;padding:0.18rem 0.6rem;border-radius:999px;'
            'background:#E8F5E9;color:#1B5E20;border:1px solid #B9DFC0;font-size:0.74rem;font-weight:700;">'
            '✓ SAFE / ACTIVE</span>'
        )
    return (
        '<span style="display:inline-block;padding:0.18rem 0.6rem;border-radius:999px;'
        'background:#F2F4F2;color:#526B58;border:1px solid #D4DDD5;font-size:0.74rem;font-weight:600;">'
        '● QC PENDING</span>'
    )


def render(include_demo: bool) -> None:
    st.markdown("## 📊 Sample Monitoring")
    samples = get_all_samples()
    settings = get_settings()

    sample_map = {s["sample_id"]: s for s in samples}
    selected_sid = st.selectbox(
        "Select Sample to Monitor",
        options=list(sample_map.keys()),
        format_func=lambda sid: f"{sid} — {sample_map[sid]['name']} (Crop stage: {sample_map[sid]['crop_growth_stage']})",
    )
    sample = sample_map[selected_sid]
    ingredients = get_ingredients(selected_sid)
    batches = get_batches(sample_id=selected_sid, include_demo=include_demo)
    active_batch = batches[0] if batches else None
    qc_summary = get_batch_qc_summary(selected_sid, include_demo=include_demo)
    is_locked = bool(qc_summary["bottling_locked"])
    qc_status = qc_summary["qc_status"]
    df_s = get_sensor_readings_df(sample_id=selected_sid, include_demo=include_demo)
    obs_df = get_observations_df(sample_id=selected_sid, include_demo=include_demo)

    # Top sample info banner
    f_day = compute_fermentation_day(active_batch["fermentation_start_date"]) if active_batch else None
    b_label = f"{active_batch['batch_id']} ({'DEMO' if active_batch['is_demo'] else 'REAL'})" if active_batch else "No batch yet"
    prep_date = active_batch["preparation_date"] if active_batch else "—"
    border_col = "#B42318" if is_locked else "#2E7D32"
    st.markdown(
        (
            f'<div class="bb-card" style="border-left: 5px solid {border_col};">'
            f'<div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:0.8rem;">'
            f'<div style="flex:1 1 320px;">'
            f'<div style="display:flex; align-items:center; gap:0.55rem; flex-wrap:wrap;">'
            f'<h3 style="margin:0; color:#1B4332;">{safe_html(sample["name"])}</h3>'
            f'{_qc_badge_html(qc_status, is_locked)}'
            f'</div>'
            f'<div style="font-size:0.86rem; color:#546E5A; margin-top:0.28rem;">{safe_html(sample["purpose"])}</div>'
            f'</div>'
            f'<div style="flex:0 0 auto; text-align:left; font-size:0.82rem; color:#334E3A; background:#F4F8F2; padding:0.55rem 0.85rem; border-radius:10px; border:1px solid #DCE8D8;">'
            f'<div>Batch: <b>{safe_html(b_label)}</b></div>'
            f'<div>Target Crop Stage: <b>{safe_html(sample["crop_growth_stage"])}</b></div>'
            f'<div>Fermentation Duration: <b>{f"Day {f_day}" if f_day else "—"}</b> (target 12–15 days)</div>'
            f'<div>Prepared: <b>{safe_html(prep_date)}</b></div>'
            f'<div>Bottling: <b style="color:{"#B42318" if is_locked else "#1B5E20"};">{"LOCKED" if is_locked else "Allowed (pending lab check)"}</b></div>'
            f'</div>'
            f'</div>'
            f'</div>'
        ),
        unsafe_allow_html=True,
    )

    if qc_status == "REJECTED":
        st.error(
            f"**qc_status = REJECTED — Bottling is LOCKED even if pH looks normal.**  \n"
            f"Reason: {qc_summary['qc_reason'] or 'Auto-Reject QC tag logged.'}  \n"
            "Do not bottle or apply this batch. Review/delete only if a tag was entered by mistake."
        )
    elif qc_status == "HOLD":
        st.warning(
            f"**qc_status = HOLD — Bottling is LOCKED pending review.**  \n"
            f"Reason: {qc_summary['qc_reason'] or 'Batch placed on HOLD.'}"
        )

    latest = df_s.iloc[0].to_dict() if not df_s.empty else None
    badge = source_badge_html(latest["data_source"], int(latest["is_demo"])) if latest else source_badge_html(None)
    sub = fmt_timestamp(latest["recorded_at"]) if latest else "No reading yet"

    k1, k2, k3 = st.columns(3)
    with k1:
        st.markdown(kpi_card_html("Current pH", fmt_val(latest["ph"] if latest else None, 2), sub, badge, accent="#2E7D32"), unsafe_allow_html=True)
    with k2:
        st.markdown(kpi_card_html("TDS", fmt_val(latest["tds"] if latest else None, 0, " ppm"), "Not a direct NPK value", badge, accent="#C49000"), unsafe_allow_html=True)
    with k3:
        st.markdown(kpi_card_html("EC", fmt_val(latest["ec"] if latest else None, 3, " mS/cm"), "Conductive ions estimate", badge, accent="#1976D2"), unsafe_allow_html=True)

    # QR Code Bottle Label Generator (unlocks when batch reaches APPROVED)
    render_bottle_qr_label_section(
        sample=sample,
        active_batch=active_batch,
        latest_reading=latest,
        qc_summary=qc_summary,
        key_prefix="mon_qr",
        show_approval_controls=True,
    )

    # Ingredients expander
    with st.expander("🧾 View Experimental Ingredient Composition"):
        ing_df = pd.DataFrame([
            {
                "Ingredient": i["ingredient_name"],
                "Quantity": f"{i['quantity']:.2f}" if i["quantity"] is not None else "As recorded",
                "Unit": i["unit"],
                "Optional": "Yes" if i["is_optional"] else "No",
                "Notes": i["notes"] or "",
            }
            for i in ingredients
        ])
        st.dataframe(ing_df, width="stretch", hide_index=True)

    # Interactive Plotly charts
    st.markdown("### 📈 Historical Sensor Charts")
    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(
            metric_trend_chart(
                df_s, "ph", f"{selected_sid} — pH vs. Time", "pH", multi_sample=False,
                alert_low=float(settings.get("ph_alert_low", "3.8")),
                alert_high=float(settings.get("ph_alert_high", "8.0")),
            ),
            width="stretch",
        )
    with c2:
        st.plotly_chart(
            metric_trend_chart(
                df_s, "tds", f"{selected_sid} — TDS/EC vs. Time (TDS ppm)", "TDS (ppm)", multi_sample=False,
                alert_high=float(settings.get("tds_alert_high", "2500.0")),
            ),
            width="stretch",
        )

    # Rule-based observations quick summary
    analysis = analyze_sample(sample, df_s, settings)
    st.markdown("#### 🔍 Rule-Based Trend Notes")
    for line in analysis["observations"]:
        st.write(f"- {line}")

    # Manual data entry tabs
    st.markdown("### ✍️ Record Manual Reading or Observation")
    tab_reading, tab_obs = st.tabs(["➕ Add Sensor Reading (Manual)", "🏷️ Daily QC Tags (Odour & Film)"])

    with tab_reading:
        st.caption("Use this form when your ESP32 node is not connected. Readings are saved with `data_source='manual'` and `is_demo=0`.")
        with st.form(f"manual_reading_{selected_sid}"):
            r1, r2, r3 = st.columns(3)
            ph_in = r1.number_input("pH (0–14)", min_value=0.0, max_value=14.0, value=5.5, step=0.05)
            tds_enabled = r2.checkbox("Include TDS/EC", value=True)
            tds_in = r3.number_input("TDS (ppm)", min_value=0.0, max_value=20000.0, value=500.0, step=5.0)
            d1, d2, d3 = st.columns(3)
            rec_date = d1.date_input("Date", value=date.today())
            rec_time = d2.time_input("Time", value=datetime.now().time().replace(second=0, microsecond=0))
            ec_in = d3.number_input("EC (mS/cm, optional — 0 to auto-estimate)", min_value=0.0, max_value=40.0, value=0.0, step=0.01)
            if st.form_submit_button("Save Manual Reading", type="primary"):
                ts_iso = datetime.combine(rec_date, rec_time).replace(microsecond=0).isoformat()
                factor = float(settings.get("ec_tds_factor", "0.5"))
                final_tds = float(tds_in) if tds_enabled else None
                final_ec = float(ec_in) if ec_in > 0 else (round(final_tds / (factor * 1000.0), 3) if (final_tds is not None and factor > 0) else None)
                flags = ["manual_entry"]
                if tds_enabled and ec_in == 0:
                    flags.append(f"ec_estimated_from_tds_factor_{factor}")
                # Prefer real batch if one exists
                real_batches = get_batches(sample_id=selected_sid, include_demo=False)
                bid = real_batches[0]["batch_id"] if real_batches else None
                insert_sensor_reading(
                    sample_id=selected_sid,
                    ph=float(ph_in),
                    temperature=None,
                    tds=final_tds,
                    ec=final_ec,
                    data_source="manual",
                    batch_id=bid,
                    device_id="MANUAL_ENTRY",
                    validation_flags=flags,
                    recorded_at=ts_iso,
                    is_demo=0,
                )
                st.success(f"Saved manual reading for {selected_sid} at {ts_iso}.")
                st.rerun()

    with tab_obs:
        st.caption(
            "Select structured **Quality Control (QC) Tags** instead of free-text smell/colour notes. "
            "**Rule:** Selecting **any Auto-Reject Tag** immediately sets **`qc_status = REJECTED`** and **locks bottling even if pH looks normal**."
        )
        with st.form(f"manual_obs_{selected_sid}"):
            o1, o2 = st.columns(2)
            o_date = o1.date_input("Observation date", value=date.today())
            o_gas = o2.selectbox("Gas / Bubbling", ["None", "Low", "Moderate", "Vigorous"])

            sel_safe = st.multiselect(
                "✅ Safe / Active Tags",
                options=QC_SAFE_TAGS,
                placeholder="Choose expected fermentation odour / surface film tags…",
            )
            sel_reject = st.multiselect(
                "⛔ Auto-Reject Tags (sets qc_status = REJECTED & locks bottling)",
                options=QC_REJECT_TAGS,
                placeholder="Only select if off-odour or colored mold is present…",
            )
            o_notes = st.text_area(
                "Notes (optional)",
                placeholder="Optional: skimming action, water top-up, peel ripeness, photo reference…",
                height=72,
            )
            if st.form_submit_button("Save QC Log", type="primary"):
                all_tags = list(sel_safe) + list(sel_reject)
                if not all_tags and not o_notes.strip():
                    st.warning("Please select at least one QC Tag (Safe / Active or Auto-Reject) before saving.")
                else:
                    obs_ts = datetime.combine(o_date, time(10, 0)).isoformat()
                    real_batches = get_batches(sample_id=selected_sid, include_demo=False)
                    # Link to real batch if present; otherwise link to the active visible batch so the QC lock applies immediately.
                    bid = real_batches[0]["batch_id"] if real_batches else (active_batch["batch_id"] if active_batch else None)
                    qc_res, locked_flag, reason = evaluate_qc_tags(all_tags)
                    insert_observation(
                        sample_id=selected_sid,
                        observed_at=obs_ts,
                        colour="",
                        odour="",
                        gas_activity=o_gas,
                        notes=o_notes,
                        batch_id=bid,
                        data_source="manual",
                        is_demo=0,
                        qc_tags=all_tags,
                    )
                    if locked_flag:
                        st.error(f"⛔ Auto-Reject triggered: `{selected_sid}` set to `qc_status = REJECTED` and **bottling LOCKED** ({reason}).")
                    else:
                        st.success(f"Saved QC log for {selected_sid} (`{qc_res}`).")
                    st.rerun()

    # Daily readings table + CSV export
    st.markdown("### 📋 Daily Sensor Readings & CSV Export")
    if df_s.empty:
        st.info("No readings stored for this sample yet.")
    else:
        export_df = df_s.drop(columns=["recorded_at_dt"], errors="ignore").copy()
        export_df["label"] = export_df.apply(lambda r: "DEMO" if int(r["is_demo"]) == 1 else str(r["data_source"]), axis=1)
        st.download_button(
            label=f"⬇️ Download {selected_sid} Readings (CSV)",
            data=export_df.to_csv(index=False).encode("utf-8"),
            file_name=f"{selected_sid}_sensor_readings.csv",
            mime="text/csv",
        )
        show_cols = ["recorded_at", "batch_id", "ph", "tds", "ec", "label", "validation_flags"]
        st.dataframe(export_df[[c for c in show_cols if c in export_df.columns]], width="stretch", hide_index=True)

    # Structured QC tags history
    st.markdown("### 🧪 QC Tag, Odour & Surface Film Logs")
    if obs_df.empty:
        st.info("No QC observations recorded for this sample yet.")
    else:
        for _, row in obs_df.iterrows():
            src_tag = "DEMO" if int(row["is_demo"]) == 1 else "MANUAL"
            qc_res = str(row.get("qc_result") or "PENDING") if hasattr(row, "get") else "PENDING"
            tags = parse_qc_tags(row["qc_tags"]) if "qc_tags" in obs_df.columns else []
            res_color = "#B42318" if qc_res == "REJECTED" else ("#1B5E20" if qc_res == "SAFE_ACTIVE" else "#526B58")
            res_bg = "#FDECEC" if qc_res == "REJECTED" else ("#E8F5E9" if qc_res == "SAFE_ACTIVE" else "#F2F4F2")
            res_label = "REJECTED · LOCKED" if qc_res == "REJECTED" else ("SAFE / ACTIVE" if qc_res == "SAFE_ACTIVE" else "PENDING")

            tag_pills = []
            for t in tags:
                if t in QC_REJECT_TAGS:
                    tag_pills.append(f'<span style="display:inline-block;margin:0.15rem 0.25rem 0 0;padding:0.14rem 0.5rem;border-radius:999px;background:#FDECEC;color:#B42318;border:1px solid #F5C2C0;font-size:0.74rem;font-weight:600;">⛔ {safe_html(t)}</span>')
                else:
                    tag_pills.append(f'<span style="display:inline-block;margin:0.15rem 0.25rem 0 0;padding:0.14rem 0.5rem;border-radius:999px;background:#E8F5E9;color:#1B5E20;border:1px solid #B9DFC0;font-size:0.74rem;font-weight:600;">✓ {safe_html(t)}</span>')

            legacy_html = ""
            if not tag_pills and (row["colour"] or row["odour"]):
                legacy_html = f'<div style="font-size:0.8rem;color:#526B58;margin-top:0.2rem;">Legacy log — Colour: <i>{safe_html(row["colour"] or "—")}</i> | Odour: <i>{safe_html(row["odour"] or "—")}</i></div>'

            notes_html = f'<div style="font-size:0.82rem;color:#334E3A;margin-top:0.25rem;">{safe_html(row["notes"])}</div>' if row["notes"] else ""
            c_txt, c_del = st.columns([9, 1])
            c_txt.markdown(
                f'<div style="border:1px solid #DCE8D8;border-left:4px solid {res_color};border-radius:10px;padding:0.65rem 0.85rem;margin-bottom:0.45rem;background:#FFFFFF;">'
                f'<div style="display:flex;align-items:center;gap:0.45rem;flex-wrap:wrap;font-size:0.84rem;">'
                f'<b>{safe_html(str(row["observed_at"])[:10])}</b>'
                f'<span style="font-size:0.7rem;padding:0.08rem 0.42rem;border-radius:999px;background:#EEF2EE;color:#445B49;font-weight:600;">{src_tag}</span>'
                f'<span style="font-size:0.7rem;padding:0.08rem 0.45rem;border-radius:999px;background:{res_bg};color:{res_color};font-weight:700;">{res_label}</span>'
                f'<span style="color:#5D7462;font-size:0.78rem;">Gas: <b>{safe_html(row["gas_activity"] or "—")}</b></span>'
                f'</div>'
                f'<div style="margin-top:0.2rem;">{"".join(tag_pills)}</div>'
                f'{legacy_html}{notes_html}'
                f'</div>',
                unsafe_allow_html=True,
            )
            if c_del.button("🗑️", key=f"del_obs_{row['id']}", help="Delete observation"):
                delete_observation(int(row["id"]))
                st.rerun()
