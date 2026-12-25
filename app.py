"""Banana2Bio Seller Hub — Seller-Only Production Dashboard Entry Point.

Monitors the complete end-to-end submerged aqueous fermentation workflow:
1. Raw Material Procurement, Consumables Stock, Cost (₹/L) & Profit Ledger
2. Drum Scaling (50 L / 100 L / 200 L) & Daily Submerged-Fermentation Tasks
3. Live Monitoring, pH/TDS Trends & Auto-Reject QC Bottling Lock
4. Bottling Yield, Bottle Inventory, Rejected Disposals, Buyer Orders & QR Stickers
5. ESP32 / Blynk IoT Sensors & GPIO 17/18 Safety Relays
6. Grounded AI Assistant (Pre-trained LLM + Agriculture RAG) & Telugu/English Voice

Academic / Pitch / Developer pages are hidden behind the optional
"Admin / Academic Mode" toggle in the sidebar (OFF by default).

Run with:
    streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from database.db import (
    get_data_source_counts,
    get_esp32_status,
    get_settings,
    init_db,
)
from database.seller_db import ensure_seller_tables
from pages import (
    ai_assistant,
    analytics,
    dashboard as legacy_pitch_dashboard,
    farmer_view,
    monitoring,
    project_info,
    reports,
    samples,
    seller_drums,
    seller_home,
    seller_procurement,
    seller_sales,
    sensors,
    settings as settings_page,
    voice_assistant,
)

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

st.set_page_config(
    page_title="Banana2Bio Seller Hub",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="collapsed" if st.query_params.get("batch") else "expanded",
)

# Initialize core + seller SQLite tables safely (no fabricated sales/profit numbers)
init_db(seed_demo_if_empty=True)
ensure_seller_tables()

# Load custom ag-tech CSS
css_path = PROJECT_ROOT / "assets" / "style.css"
if css_path.exists():
    st.markdown(f"<style>{css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

# Public Zero-Install Farmer QR Scan & Dilution Page (?batch=<ID>) — hides all seller/admin controls
qr_batch_param = st.query_params.get("batch")
if qr_batch_param:
    farmer_view.render_farmer_qr_page(str(qr_batch_param))
    st.stop()

# Default Clean Seller-Only Navigation
SELLER_NAV_ITEMS = [
    ("🏭  Seller Overview", seller_home.render),
    ("🌾  Procurement & Costs", seller_procurement.render),
    ("🛢️  Drums & Daily Tasks", seller_drums.render),
    ("📊  Monitoring & QC Lock", monitoring.render),
    ("🍾  Bottling & Sales", seller_sales.render),
    ("📡  Sensors & Relays", sensors.render),
    ("🤖  AI Assistant", ai_assistant.render),
    ("🎙️  Voice Assistant", voice_assistant.render),
    ("📄  Reports & QR", reports.render),
    ("⚙️  Settings", settings_page.render),
]

# Hidden behind optional "Admin / Academic Mode" toggle
ADMIN_NAV_ITEMS = [
    ("🧪  Formulations & Lab Assays", samples.render),
    ("🧠  AI Analytics & ML Gate", analytics.render),
    ("🎬  Pitch Demo Dashboard", legacy_pitch_dashboard.render),
    ("ℹ️  Project Information", project_info.render),
]

with st.sidebar:
    st.markdown(
        """
        <div style="padding:0.4rem 0.2rem 0.6rem 0.2rem;">
            <div style="font-size:1.22rem; font-weight:800; letter-spacing:-0.015em;">
                🌿 Banana2Bio Seller Hub
            </div>
            <div style="font-size:0.74rem; opacity:0.86; margin-top:0.15rem; line-height:1.3;">
                End-to-End Village Production · AITAM
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.divider()

    admin_mode = st.session_state.get("seller_admin_mode", False)
    nav_list = SELLER_NAV_ITEMS + (ADMIN_NAV_ITEMS if admin_mode else [])
    nav_labels = [item[0] for item in nav_list]

    selected_label = st.radio(
        "Navigation",
        options=nav_labels,
        label_visibility="collapsed",
        key="seller_nav_radio",
    )

    st.divider()
    admin_toggle = st.toggle(
        "🔧 Admin / Academic Mode",
        value=admin_mode,
        key="seller_admin_mode_toggle",
        help="Show optional Pitch Demo, Formulations/Lab Assays, AI Analytics, and Project Info pages.",
    )
    if admin_toggle != admin_mode:
        st.session_state["seller_admin_mode"] = admin_toggle
        st.rerun()

    app_settings = get_settings()
    counts = get_data_source_counts()
    esp_status = get_esp32_status(offline_minutes=int(float(app_settings.get("esp32_offline_minutes", "60"))))

    include_demo = st.toggle(
        "Include preview demo sensor data",
        value=st.session_state.get("show_demo_toggle", app_settings.get("show_demo_data", "true").lower() == "true"),
        help="Turn off to hide preview demo sensor readings and view only real ESP32 / manual readings.",
    )
    st.session_state["show_demo_toggle"] = include_demo

    st.markdown(
        f"""
        <div style="font-size:0.76rem; background:rgba(255,255,255,0.08); border-radius:10px; padding:0.65rem 0.75rem; margin-top:0.5rem;">
            <div><b>ESP32:</b> {esp_status['label']}</div>
            <div style="margin-top:0.25rem;">
                ESP32: <b>{counts['ESP32']}</b> &nbsp;|&nbsp;
                Manual: <b>{counts['manual']}</b> &nbsp;|&nbsp;
                Demo: <b>{counts['demo']}</b>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption("Submerged aqueous fermentation • Lab assay required for exact NPK.")

# Render selected page module safely
nav_map = dict(nav_list)
page_renderer = nav_map.get(selected_label, seller_home.render)
page_renderer(include_demo)

# Floating bottom-right AI Chat & Voice popup
from utils.floating_assistant import render_floating_assistant
render_floating_assistant(include_demo, selected_label)
