"""AI & ML Analytics — clearly separates measured data, rule-based insights, ML gate, and lab results."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ai.analysis import analyze_sample, build_comparison_dataframe, detect_anomalies
from ai.prediction import get_ml_readiness
from database.db import (
    count_verified_lab_assays,
    get_all_samples,
    get_batches,
    get_sensor_readings_df,
    get_settings,
)
from utils.charts import latest_comparison_bar
from utils.lab_assay_ui import render_lab_ion_verification


def render(include_demo: bool) -> None:
    st.markdown("## 🧠 AI & ML Analytics")
    settings = get_settings()
    samples = get_all_samples()
    df_all = get_sensor_readings_df(include_demo=include_demo)
    batches_all = get_batches(include_demo=True)
    verified_assays = count_verified_lab_assays()

    # Evidence tier legend (transparent scientific separation)
    st.markdown("### 🏷️ Evidence & Interpretation Categories")
    e1, e2, e3, e4 = st.columns(4)
    e1.info("**1. Measured Sensor Values**\n\nDirect pH and TDS/EC readings (ESP32 or manual; demo values tagged separately).")
    e2.success("**2. Rule-Based Observations**\n\nTransparent trend slopes, comparisons & threshold flags (active now).")
    e3.warning("**3. Machine Learning Predictions**\n\nScikit-learn / XGBoost pipeline — **locked** until sufficient real labelled data exists.")
    if verified_assays > 0:
        e4.success(f"**4. Laboratory-Confirmed Results**\n\nIon-specific assays — **{verified_assays} verified** record(s) logged.")
    else:
        e4.error("**4. Laboratory-Confirmed Results**\n\n**Pending Lab Assay** — TDS tracks total dissolved ions until ion-specific results are entered.")

    # Optional Lab Ion Verification Table (Future / Verified Assay)
    render_lab_ion_verification(sample_id=None, include_demo=include_demo, key_prefix="ana", expanded=False)

    # Cross-sample comparison table & bar charts
    st.markdown("### ⚖️ Cross-Sample Comparison")
    comp_df = build_comparison_dataframe(samples, df_all, settings)
    st.dataframe(comp_df, width="stretch", hide_index=True)

    b1, b2 = st.columns(2)
    with b1:
        st.plotly_chart(latest_comparison_bar(comp_df, "Latest pH", "Latest pH by Sample", "pH"), width="stretch")
    with b2:
        st.plotly_chart(latest_comparison_bar(comp_df, "Latest TDS (ppm)", "Latest TDS (Not NPK)", "ppm"), width="stretch")

    # Per-sample rule-based insights
    st.markdown("### 🔬 Per-Sample Rule-Based Trend Explanations")
    for s in samples:
        sid = s["sample_id"]
        sub = df_all[df_all["sample_id"] == sid] if not df_all.empty else pd.DataFrame()
        info = analyze_sample(s, sub, settings)
        badge = " [DEMO ONLY]" if info["demo_only"] else ""
        with st.expander(f"{sid} — {s['short_name']}{badge} ({info['reading_count']} reading(s))", expanded=True):
            for line in info["observations"]:
                st.write(f"- {line}")
            if info["has_data"]:
                m = info["metrics"]
                stat_df = pd.DataFrame([
                    {"Metric": "pH", **m["ph"]},
                    {"Metric": "TDS (ppm)", **m["tds"]},
                    {"Metric": "EC (mS/cm)", **m["ec"]},
                ])
                st.dataframe(stat_df[["Metric", "count", "missing", "min", "max", "mean", "latest", "delta", "slope_per_day"]], width="stretch", hide_index=True)

    # Anomaly / unusual reading alerts
    st.markdown("### 🚨 Threshold & Statistical Outlier Checks (IQR)")
    anomalies = detect_anomalies(df_all, settings)
    if not anomalies:
        st.success("No threshold breaches or statistical IQR outliers detected in the currently selected dataset.")
    else:
        st.dataframe(pd.DataFrame(anomalies), width="stretch", hide_index=True)

    # ML Readiness Gate
    st.markdown("### 🤖 Future Machine Learning Pipeline (Scikit-learn / XGBoost)")
    # Evaluate on ALL readings so demo rows are transparently shown as excluded
    df_everything = get_sensor_readings_df(include_demo=True)
    readiness = get_ml_readiness(df_everything, batches_all)

    m1, m2, m3 = st.columns(3)
    m1.metric("Real Readings (non-demo)", f"{readiness.real_reading_count} / {readiness.min_readings_required}")
    m2.metric("Real Batches (non-demo)", f"{readiness.real_batch_count} / {readiness.min_batches_required}")
    m3.metric("Demo Readings Excluded", str(readiness.demo_reading_count))

    st.progress(min(1.0, readiness.real_reading_count / max(1, readiness.min_readings_required)), text="Real Sensor Data Readiness")
    if readiness.ready_for_training:
        st.success(readiness.reason)
    else:
        st.warning(readiness.reason)

    st.markdown("**Prepared Future Model Architecture (`ai/prediction.py`):**")
    for model_desc in readiness.supported_future_models:
        st.write(f"- {model_desc}")
