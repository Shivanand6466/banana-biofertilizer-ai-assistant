"""Project Information — methodology, formulations overview, architecture & disclaimers."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from database.db import get_all_samples, get_ingredients


def render(_include_demo: bool) -> None:
    st.markdown("## ℹ️ Project Information")
    st.markdown(
        """
        <div class="bb-card">
            <h3 style="margin:0 0 0.25rem 0; color:#1B4332;">Banana2Bio IoT</h3>
            <p style="font-size:0.9rem; font-weight:600; color:#2E7D32; margin:0 0 0.65rem 0;">
                IoT-Enabled Decentralized Banana Bio-Fertilizer &amp; Quality Platform — Team Quad Core, AITAM
            </p>
            <p style="font-size:0.86rem; line-height:1.5; color:#334E3A; background:#F1F8E9; border-left:3px solid #2E7D32; padding:0.55rem 0.8rem; border-radius:0 8px 8px 0; margin:0 0 0.75rem 0;">
                Designed for decentralized local village units because local banana waste within 5–25 km costs ₹0–₹0.50/kg, whereas interstate transport adds ₹2–₹9/kg for ~85–90% water weight.
            </p>
            <p style="font-size:0.93rem; line-height:1.55; color:#2D3F31;">
                An academic and practical agricultural-technology platform for monitoring the submerged aqueous fermentation of
                experimental bio-fertilizer formulations prepared from banana agricultural waste residues
                (green leaves, pseudostem, male flower buds, bunch stalks, and peels).
            </p>
            <p style="font-size:0.9rem; line-height:1.55; color:#455A49; margin-bottom:0;">
                The system integrates a responsive Streamlit dashboard, normalized SQLite database, modular FastAPI
                REST backend for ESP32 IoT sensor ingestion (pH, TDS/EC), rule-based trend analytics,
                a future-ready Scikit-learn pipeline, an LLM-configurable chatbot with rule-based fallback, and a
                push-to-talk browser voice interface.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("### 🌿 Four Experimental Formulations")
    st.markdown(
        '<div class="bb-disclaimer"><b>Scientific Integrity Note:</b> These four recipes are experimental formulations, '
        '<b>NOT</b> laboratory-verified fertilizer compositions. Exact NPK content, pathogen safety, and fertilizer maturity '
        'require independent laboratory testing. <b>Target Crop Stage</b> (Months 1–3, 4–6, 7–8, 9–10) refers to the plant age — '
        'it is completely distinct from <b>Fermentation Duration (12–15 days)</b> in the jar.</div>',
        unsafe_allow_html=True,
    )

    for s in get_all_samples():
        ings = get_ingredients(s["sample_id"])
        with st.expander(f"{s['name']} — Target Crop Stage: {s['crop_growth_stage']} | Fermentation: 12–15 days", expanded=False):
            st.write(f"**Purpose:** {s['purpose']}")
            df = pd.DataFrame([
                {
                    "Ingredient": i["ingredient_name"],
                    "Quantity": f"{i['quantity']}" if i["quantity"] is not None else "As recorded",
                    "Unit": i["unit"],
                    "Optional": "Yes" if i["is_optional"] else "No",
                    "Notes": i["notes"] or "",
                }
                for i in ings
            ])
            st.dataframe(df, width="stretch", hide_index=True)

    st.markdown("### 🏗️ Modular Architecture (FastAPI + React Migration Ready)")
    st.code(
        """banana_biofertilizer_ai/
├── app.py                   # Streamlit entry point & custom sidebar navigation
├── backend/
│   ├── api.py               # FastAPI server (CORS, lifespan, /api/health)
│   └── sensor_routes.py     # POST /api/sensor-data, GET /api/samples, GET /api/status
├── database/
│   ├── schema.py            # Normalized SQLite schema & 4 sample seed definitions
│   └── db.py                # CRUD layer (WAL mode, demo vs real separation)
├── ai/
│   ├── chatbot.py           # Configurable LLM REST client + rule-based fallback
│   ├── analysis.py          # Rule-based trends, slopes, IQR anomaly checks
│   └── prediction.py        # Scikit-learn pipeline (locked until real data threshold)
├── components/voice_widget/ # Web Speech API push-to-talk STT/TTS component
├── hardware/
│   ├── esp32_code.ino       # ESP32 Arduino IDE sketch (pH, DS18B20, TDS/EC)
│   └── config.example.h     # Secure Wi-Fi & calibration template
├── utils/
│   ├── charts.py            # Plotly interactive trend & comparison charts
│   ├── helpers.py           # Formatting, fermentation days, badges
│   └── report_generator.py  # ReportLab PDF reports with vector charts
└── pages/                   # 10 modular Streamlit page views""",
        language="text",
    )

    st.markdown("### 🛠️ Technology Stack")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            "- **Frontend:** Streamlit (custom CSS theme)\n"
            "- **Backend API:** FastAPI + Uvicorn + Pydantic\n"
            "- **Database:** SQLite (WAL mode, foreign keys)\n"
            "- **Data & Charts:** Pandas, NumPy, Plotly"
        )
    with c2:
        st.markdown(
            "- **IoT Hardware:** ESP32, pH probe, DS18B20, TDS/EC sensor\n"
            "- **AI / ML:** Scikit-learn (ready), configurable LLM API\n"
            "- **Voice:** Browser Web Speech API (STT + TTS)\n"
            "- **Reports:** CSV + ReportLab PDF with vector line charts"
        )
