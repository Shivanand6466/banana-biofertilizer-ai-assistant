"""Settings Page — alert thresholds, demo data controls, LLM & API status."""

from __future__ import annotations

import os

import streamlit as st

from ai.chatbot import ask_assistant, get_llm_config, save_llm_config
from database.db import (
    clear_demo_data,
    get_data_source_counts,
    get_db_path,
    get_settings,
    load_demo_data,
    update_setting,
)


def render(_include_demo: bool) -> None:
    st.markdown("## ⚙️ Settings & Data Controls")
    settings = get_settings()
    counts = get_data_source_counts()
    llm_cfg = get_llm_config()

    st.markdown("### 🎛️ Monitoring & Alert Thresholds")
    with st.form("settings_form"):
        proj_name = st.text_input("Project Name (used in PDF reports)", value=settings.get("project_name", "Banana Bio-Fertilizer AI Assistant"))
        c1, c2, c3 = st.columns(3)
        ph_low = c1.number_input("pH Low Alert", min_value=0.0, max_value=14.0, value=float(settings.get("ph_alert_low", "3.8")), step=0.1)
        ph_high = c2.number_input("pH High Alert", min_value=0.0, max_value=14.0, value=float(settings.get("ph_alert_high", "8.0")), step=0.1)
        tds_high = c3.number_input("TDS High Alert (ppm)", min_value=100.0, max_value=20000.0, value=float(settings.get("tds_alert_high", "2500.0")), step=50.0)

        c4, c5 = st.columns(2)
        offline_min = c4.number_input("ESP32 Offline Timeout (min)", min_value=1, max_value=10080, value=int(float(settings.get("esp32_offline_minutes", "60"))), step=5)
        ec_factor = c5.number_input("TDS-to-EC Conversion Factor (0.5 standard NaCl)", min_value=0.1, max_value=1.0, value=float(settings.get("ec_tds_factor", "0.5")), step=0.05)

        if st.form_submit_button("Save Settings", type="primary"):
            update_setting("project_name", proj_name)
            update_setting("ph_alert_low", f"{ph_low:.2f}")
            update_setting("ph_alert_high", f"{ph_high:.2f}")
            update_setting("tds_alert_high", f"{tds_high:.1f}")
            update_setting("esp32_offline_minutes", str(int(offline_min)))
            update_setting("ec_tds_factor", f"{ec_factor:.2f}")
            st.success("Settings saved to SQLite.")
            st.rerun()

    st.divider()
    st.markdown("### 🧪 Demo Data Management")
    st.write(
        f"Current database counts (`{get_db_path().name}`) — "
        f"**ESP32:** {counts['ESP32']} | **Manual:** {counts['manual']} | **Demo:** {counts['demo']}"
    )
    st.caption(
        "Demo data is strictly separated with `is_demo = 1` and `data_source = 'demo'`. "
        "Clear it anytime once you start collecting real ESP32 or manual fermentation data."
    )
    dc1, dc2 = st.columns(2)
    if dc1.button("📥 Load Clearly Labelled Demo Data", width="stretch"):
        added = load_demo_data()
        if added > 0:
            st.success(f"Loaded {added} clearly labelled DEMO sensor readings.")
        else:
            st.info("Demo readings are already present in the database.")
        st.rerun()
    if dc2.button("🧹 Clear All Demo Data (keep real data)", width="stretch"):
        removed = clear_demo_data()
        st.warning(
            f"Removed {removed['readings']} demo reading(s), {removed['observations']} demo observation(s), "
            f"and {removed['batches']} demo batch(es). All real ESP32/manual data was preserved."
        )
        st.rerun()

    st.divider()
    st.markdown("### 🤖 Connect AI / LLM (Answer Every Open-Ended Question)")
    st.caption(
        "Keys are saved ONLY to your local `.env` file (gitignored, never hardcoded). "
        "Without a key, the assistant uses the **built-in knowledge base + free Wikipedia summary fallback**."
    )
    providers = ["none", "gemini", "groq", "openai", "anthropic", "ollama", "custom"]
    cur_p = llm_cfg["provider"] if llm_cfg["provider"] in providers else "none"
    with st.form("llm_config_form"):
        lc1, lc2 = st.columns(2)
        sel_p = lc1.selectbox(
            "LLM Provider",
            providers,
            index=providers.index(cur_p),
            format_func=lambda p: {
                "none": "none (Built-in + Wikipedia fallback)",
                "gemini": "gemini (Free Google AI Studio key)",
                "groq": "groq (Free fast Llama 3.3 key)",
                "openai": "openai (GPT-4o-mini / GPT-4o)",
                "anthropic": "anthropic (Claude)",
                "ollama": "ollama (100% Free Local Model)",
                "custom": "custom (OpenAI-compatible URL)",
            }[p],
        )
        sel_model = lc2.text_input(
            "Model Name (leave blank for default)",
            value=llm_cfg["model"],
            placeholder="e.g. gemini-2.0-flash, llama-3.3-70b-versatile, llama3.2",
        )
        lc3, lc4 = st.columns(2)
        new_key = lc3.text_input(
            "API Key (masked; blank keeps existing key)",
            type="password",
            placeholder="Paste key here (saved only in local .env)",
        )
        sel_url = lc4.text_input(
            "Custom / Ollama Base URL (optional)",
            value=llm_cfg["base_url"],
            placeholder="e.g. http://localhost:11434/v1",
        )
        sb1, sb2 = st.columns([1.2, 1.2])
        if sb1.form_submit_button("💾 Save AI Settings", type="primary", width="stretch"):
            save_llm_config(sel_p, sel_model, new_key, sel_url)
            st.success(f"Saved LLM provider **`{sel_p}`** to `.env` — active immediately!")
            st.rerun()
        if sb2.form_submit_button("🧪 Test AI Connection", width="stretch"):
            if sel_p != "none":
                save_llm_config(sel_p, sel_model, new_key, sel_url)
            res = ask_assistant("Say hello in one short sentence.", include_demo=True)
            if res["used_llm"]:
                st.success(f"Connected to **`{res['provider_used']}`**: {res['answer']}")
            else:
                st.info(f"Running on **`{res['provider_used']}`** — add a valid API key or start Ollama to switch to a live LLM.")

    st.markdown(
        f"- **Database path:** `{get_db_path()}`\n"
        f"- **FastAPI Backend URL:** `{os.getenv('BACKEND_API_URL', 'http://127.0.0.1:8000')}`\n"
        f"- **ESP32 `SENSOR_API_KEY` set:** `{'Yes' if bool(os.getenv('SENSOR_API_KEY', '').strip()) else 'No (open local LAN testing)'}`\n"
        f"- **Active LLM Provider:** `{llm_cfg['provider'] or 'none'}` | **Key saved:** `{'Yes' if bool(llm_cfg['api_key']) else 'No'}`"
    )
