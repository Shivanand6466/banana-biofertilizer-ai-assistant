"""Reports Page — CSV exports and downloadable PDF reports with embedded charts."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ai.analysis import analyze_sample, build_comparison_dataframe
from database.db import (
    get_all_samples,
    get_batch_qc_summary,
    get_batches,
    get_ingredients,
    get_observations_df,
    get_sensor_readings_df,
    get_settings,
)
from utils.qr_label_ui import render_bottle_qr_label_section
from utils.report_generator import generate_comparison_pdf, generate_sample_pdf


def render(include_demo: bool) -> None:
    st.markdown("## 📄 Reports & Data Export")
    settings = get_settings()
    project_name = settings.get("project_name", "Banana Bio-Fertilizer AI Assistant")
    samples = get_all_samples()
    sample_map = {s["sample_id"]: s for s in samples}
    df_all = get_sensor_readings_df(include_demo=include_demo)

    if include_demo and not df_all.empty and (df_all["is_demo"] == 1).any():
        st.info("Note: Demo readings are currently included (`Show Demo Data` is ON in the sidebar). Toggle it off to export only real ESP32/manual data.")

    tab_ind, tab_cmp, tab_qr = st.tabs([
        "🧪 Individual Sample Report",
        "⚖️ Four-Sample Comparison Report",
        "🏷️ Bottle QR Labels",
    ])

    with tab_ind:
        sid = st.selectbox(
            "Choose Sample",
            list(sample_map.keys()),
            format_func=lambda k: f"{k} — {sample_map[k]['name']}",
        )
        sample = sample_map[sid]
        ings = get_ingredients(sid)
        batches = get_batches(sample_id=sid, include_demo=include_demo)
        df_s = df_all[df_all["sample_id"] == sid].copy() if not df_all.empty else pd.DataFrame()
        obs_s = get_observations_df(sample_id=sid, include_demo=include_demo)
        analysis = analyze_sample(sample, df_s, settings)

        st.markdown(f"#### Preview: {sample['name']}")
        c1, c2, c3 = st.columns(3)
        c1.metric("Sensor Readings", len(df_s))
        c2.metric("Observations", len(obs_s))
        c3.metric("Batches", len(batches))

        dl1, dl2, dl3 = st.columns(3)
        if st.button("🛠️ Generate Sample PDF Report", type="primary", key="btn_gen_sample_pdf"):
            with st.spinner("Rendering PDF report with vector charts…"):
                pdf_bytes = generate_sample_pdf(
                    sample=sample,
                    ingredients=ings,
                    batches=batches,
                    readings_df=df_s,
                    observations_df=obs_s,
                    analysis=analysis,
                    project_name=project_name,
                )
            st.session_state[f"pdf_{sid}"] = pdf_bytes
            st.success("PDF generated! Click Download below.")

        if f"pdf_{sid}" in st.session_state:
            dl1.download_button(
                f"⬇️ Download {sid} Report (PDF)",
                data=st.session_state[f"pdf_{sid}"],
                file_name=f"banana_biofertilizer_{sid}_report.pdf",
                mime="application/pdf",
            )
        if not df_s.empty:
            dl2.download_button(
                f"⬇️ Download {sid} Readings (CSV)",
                data=df_s.drop(columns=["recorded_at_dt"], errors="ignore").to_csv(index=False).encode("utf-8"),
                file_name=f"{sid}_sensor_readings.csv",
                mime="text/csv",
            )
        if not obs_s.empty:
            dl3.download_button(
                f"⬇️ Download {sid} Observations (CSV)",
                data=obs_s.to_csv(index=False).encode("utf-8"),
                file_name=f"{sid}_observations.csv",
                mime="text/csv",
            )

        st.markdown("##### Recent Reading History")
        if df_s.empty:
            st.info("No sensor readings available for this sample.")
        else:
            st.dataframe(df_s.drop(columns=["recorded_at_dt"], errors="ignore").head(20), width="stretch", hide_index=True)

        st.divider()
        active_b = batches[0] if batches else None
        latest_r = df_s.iloc[0].to_dict() if not df_s.empty else None
        qc_sum = get_batch_qc_summary(sid, include_demo=include_demo)
        render_bottle_qr_label_section(
            sample=sample,
            active_batch=active_b,
            latest_reading=latest_r,
            qc_summary=qc_sum,
            key_prefix="rep_ind",
            show_approval_controls=True,
        )

    with tab_cmp:
        comp_df = build_comparison_dataframe(samples, df_all, settings)
        st.markdown("#### Cross-Sample Comparison Summary")
        st.dataframe(comp_df, width="stretch", hide_index=True)

        cc1, cc2, cc3 = st.columns(3)
        if st.button("🛠️ Generate Comparison PDF Report", type="primary", key="btn_gen_cmp_pdf"):
            with st.spinner("Rendering comparison PDF…"):
                pdf_bytes = generate_comparison_pdf(
                    samples=samples,
                    comp_df=comp_df,
                    df_all=df_all,
                    project_name=project_name,
                )
            st.session_state["pdf_comparison"] = pdf_bytes
            st.success("Comparison PDF generated!")

        if "pdf_comparison" in st.session_state:
            cc1.download_button(
                "⬇️ Download Comparison Report (PDF)",
                data=st.session_state["pdf_comparison"],
                file_name="banana_biofertilizer_comparison_report.pdf",
                mime="application/pdf",
            )
        if not comp_df.empty:
            cc2.download_button(
                "⬇️ Download Comparison Summary (CSV)",
                data=comp_df.to_csv(index=False).encode("utf-8"),
                file_name="banana_biofertilizer_comparison.csv",
                mime="text/csv",
            )
        if not df_all.empty:
            cc3.download_button(
                "⬇️ Download All Sensor Readings (CSV)",
                data=df_all.drop(columns=["recorded_at_dt"], errors="ignore").to_csv(index=False).encode("utf-8"),
                file_name="all_sensor_readings.csv",
                mime="text/csv",
            )

    with tab_qr:
        st.markdown("#### Printable QR Bottle Labels (`APPROVED` Batches)")
        st.caption("Select any batch to approve it for bottling or download/print its QR Sticker Card (PNG or printable HTML).")
        q_sid = st.selectbox(
            "Select Batch for QR Sticker Card",
            list(sample_map.keys()),
            format_func=lambda k: f"{k} — {sample_map[k]['name']} ({get_batch_qc_summary(k, include_demo=include_demo)['qc_status']})",
            key="rep_tab_qr_sid",
        )
        q_sample = sample_map[q_sid]
        q_batches = get_batches(sample_id=q_sid, include_demo=include_demo)
        q_df = df_all[df_all["sample_id"] == q_sid].copy() if not df_all.empty else pd.DataFrame()
        render_bottle_qr_label_section(
            sample=q_sample,
            active_batch=q_batches[0] if q_batches else None,
            latest_reading=q_df.iloc[0].to_dict() if not q_df.empty else None,
            qc_summary=get_batch_qc_summary(q_sid, include_demo=include_demo),
            key_prefix="rep_tab",
            show_approval_controls=True,
        )
