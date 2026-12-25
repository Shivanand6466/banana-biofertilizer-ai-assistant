"""ESP32 Sensor Monitoring — REST API status, test payload sender, sketch & calibration."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import httpx
import streamlit as st

from backend.blynk_sync import (
    BLYNK_SERVERS,
    check_blynk_connection,
    get_blynk_config,
    save_blynk_config,
    sync_from_blynk,
)
from backend.sensor_routes import SensorPayload, ingest_sensor_data
from database.db import (
    get_all_samples,
    get_batch_qc_summary,
    get_data_source_counts,
    get_esp32_status,
    get_latest_reading_per_sample,
    get_sensor_readings_df,
    get_settings,
)
from utils.helpers import fmt_timestamp, fmt_val, safe_html, source_badge_html
from utils.relay_control import evaluate_hardware_relays

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _render_relay_panel(include_demo: bool, settings: dict[str, str]) -> None:
    """Render live GPIO 17 & GPIO 18 status badges with manual dry-run test toggles."""
    st.markdown("### ⚡ Automated Hardware Relay & Safety Lock Indicators")
    st.caption(
        "Live ESP32 output logic driven by latest pH, TDS/EC, and `qc_status` — "
        "plus **manual test toggles** for demonstrating without liquid (never overwrites real DB readings)."
    )

    samples = get_all_samples()
    latest_map = get_latest_reading_per_sample(include_demo=include_demo)
    ph_low = float(settings.get("ph_alert_low", "3.8"))
    ph_high = float(settings.get("ph_alert_high", "8.0"))
    tds_high = float(settings.get("tds_alert_high", "2500.0"))

    sample_map = {s["sample_id"]: s for s in samples}
    top1, top2 = st.columns([2.2, 1.3])
    selected_sid = top1.selectbox(
        "Monitor Tank / Batch",
        options=list(sample_map.keys()),
        format_func=lambda sid: f"{sample_map[sid]['name']} ({sample_map[sid]['crop_growth_stage']})",
        key="relay_selected_sid",
    )
    dry_run = top2.toggle(
        "🧪 Dry-Run Input Simulator",
        value=False,
        key="relay_dry_run_toggle",
        help="Test GPIO 17 & 18 thresholds without liquid or touching the database.",
    )

    live_r = latest_map.get(selected_sid)
    live_qc = get_batch_qc_summary(selected_sid, include_demo=include_demo)

    if dry_run:
        d1, d2, d3 = st.columns(3)
        sim_ph = d1.number_input("Simulated pH", min_value=0.0, max_value=14.0, value=float(live_r["ph"]) if (live_r and live_r.get("ph") is not None) else 5.2, step=0.1, key="relay_sim_ph")
        sim_tds = d2.number_input("Simulated TDS (ppm)", min_value=0.0, max_value=10000.0, value=float(live_r["tds"]) if (live_r and live_r.get("tds") is not None) else 650.0, step=50.0, key="relay_sim_tds")
        sim_qc = d3.selectbox("Simulated qc_status", ["SAFE_ACTIVE", "PENDING", "HOLD", "REJECTED"], index=0, key="relay_sim_qc")
        eval_ph, eval_tds, eval_qc, eval_locked = float(sim_ph), float(sim_tds), sim_qc, sim_qc in ("HOLD", "REJECTED")
        src_badge = '<span class="bb-badge bb-badge-demo">DRY-RUN SIM</span>'
    else:
        eval_ph = float(live_r["ph"]) if (live_r and live_r.get("ph") is not None) else None
        eval_tds = float(live_r["tds"]) if (live_r and live_r.get("tds") is not None) else None
        eval_qc = str(live_qc["qc_status"])
        eval_locked = bool(live_qc["bottling_locked"])
        src_badge = source_badge_html(live_r["data_source"], int(live_r["is_demo"])) if live_r else source_badge_html(None)

    # Active input summary strip
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:0.75rem;flex-wrap:wrap;background:#F4F8F2;'
        f'border:1px solid #DCE8D8;border-radius:10px;padding:0.45rem 0.85rem;margin-bottom:0.65rem;font-size:0.83rem;color:#1B4332;">'
        f'<span><b>Batch:</b> {safe_html(sample_map[selected_sid]["short_name"])}</span>'
        f'<span><b>pH:</b> {fmt_val(eval_ph, 2)} <small style="color:#526B58;">(safe {ph_low:.1f}–{ph_high:.1f})</small></span>'
        f'<span><b>TDS:</b> {fmt_val(eval_tds, 0, " ppm")} <small style="color:#526B58;">(limit ≤ {tds_high:.0f} ppm)</small></span>'
        f'<span><b>qc_status:</b> {safe_html(eval_qc)}</span>'
        f'{src_badge}</div>',
        unsafe_allow_html=True,
    )

    rc1, rc2 = st.columns(2)
    with rc1:
        pump_ov = st.radio(
            "Water Dilution Pump (GPIO 17) Mode",
            ["AUTO", "ON", "OFF"],
            format_func=lambda x: {"AUTO": "AUTO (TDS rule)", "ON": "TEST: Force ON", "OFF": "TEST: Force OFF"}[x],
            horizontal=True,
            key="relay_pump_mode",
        )
    with rc2:
        valve_ov = st.radio(
            "Bottling Solenoid Valve (GPIO 18) Mode",
            ["AUTO", "LOCKED", "UNLOCKED"],
            format_func=lambda x: {"AUTO": "AUTO (all checks)", "LOCKED": "TEST: Force LOCKED", "UNLOCKED": "TEST: Force UNLOCK"}[x],
            horizontal=True,
            key="relay_valve_mode",
        )

    relays = evaluate_hardware_relays(
        ph=eval_ph,
        tds=eval_tds,
        qc_status=eval_qc,
        ph_low=ph_low,
        ph_high=ph_high,
        tds_high=tds_high,
        bottling_locked=eval_locked,
        pump_override=pump_ov,
        valve_override=valve_ov,
    )
    pump = relays["dilution_pump_gpio17"]
    valve = relays["bottling_valve_gpio18"]

    p_col = "#0277BD" if pump["is_on"] else "#546E7A"
    p_bg = "#E1F5FE" if pump["is_on"] else "#F3F6F4"
    p_pill = "🟢 PUMP ON · DILUTING" if pump["is_on"] else "⚪ PUMP OFF · STANDBY"
    p_mode_badge = (
        '<span style="font-size:0.68rem;font-weight:700;padding:0.1rem 0.45rem;border-radius:999px;background:#FFF4E0;color:#9A6B00;border:1px solid #F0D290;">MANUAL TEST</span>'
        if pump["mode"] != "AUTO" else
        '<span style="font-size:0.68rem;font-weight:700;padding:0.1rem 0.45rem;border-radius:999px;background:#E8F5E9;color:#1B5E20;border:1px solid #B9DFC0;">AUTO</span>'
    )

    v_col = "#1B5E20" if valve["is_unlocked"] else "#B42318"
    v_bg = "#E8F5E9" if valve["is_unlocked"] else "#FDECEC"
    v_pill = "🟢 READY TO BOTTLE" if valve["is_unlocked"] else "🔴 LOCKED"
    v_mode_badge = (
        '<span style="font-size:0.68rem;font-weight:700;padding:0.1rem 0.45rem;border-radius:999px;background:#FFF4E0;color:#9A6B00;border:1px solid #F0D290;">MANUAL TEST</span>'
        if valve["mode"] != "AUTO" else
        '<span style="font-size:0.68rem;font-weight:700;padding:0.1rem 0.45rem;border-radius:999px;background:#E8F5E9;color:#1B5E20;border:1px solid #B9DFC0;">AUTO</span>'
    )

    checks_html = "".join(
        f'<div style="font-size:0.78rem;color:{"#1B5E20" if c["ok"] else "#B42318"};margin-top:0.2rem;">'
        f'{"✓" if c["ok"] else "✕"} <b>{safe_html(c["label"])}</b> — {safe_html(c["detail"])}</div>'
        for c in valve["checks"]
    )

    card1, card2 = st.columns(2)
    with card1:
        st.markdown(
            f'<div style="background:{p_bg};border:2px solid {p_col};border-radius:14px;padding:0.95rem 1.05rem;min-height:175px;">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.4rem;flex-wrap:wrap;">'
            f'<strong style="font-size:0.95rem;color:#102A43;">💧 Water Dilution Pump <code style="font-size:0.78rem;">GPIO 17</code></strong>{p_mode_badge}</div>'
            f'<div style="margin:0.55rem 0;"><span style="display:inline-block;padding:0.28rem 0.75rem;border-radius:999px;background:{p_col};color:#FFFFFF;font-weight:800;font-size:0.86rem;">{p_pill}</span></div>'
            f'<div style="font-size:0.8rem;color:#243B53;">{safe_html(pump["reason"])}</div>'
            f'<div style="font-size:0.74rem;color:#486581;margin-top:0.45rem;">Rule: Automatically turns <b>ON</b> if TDS exceeds <b>{tds_high:.0f} ppm</b> (safe upper limit).</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with card2:
        st.markdown(
            f'<div style="background:{v_bg};border:2px solid {v_col};border-radius:14px;padding:0.95rem 1.05rem;min-height:175px;">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.4rem;flex-wrap:wrap;">'
            f'<strong style="font-size:0.95rem;color:#143322;">🚰 Bottling Solenoid Valve <code style="font-size:0.78rem;">GPIO 18</code></strong>{v_mode_badge}</div>'
            f'<div style="margin:0.55rem 0;"><span style="display:inline-block;padding:0.28rem 0.75rem;border-radius:999px;background:{v_col};color:#FFFFFF;font-weight:800;font-size:0.86rem;">{v_pill}</span></div>'
            f'{checks_html}'
            f'</div>',
            unsafe_allow_html=True,
        )

    if valve["mode"] != "AUTO" and valve["is_unlocked"] and not valve["auto_unlocked"]:
        st.warning("⚠️ **Manual test override active:** GPIO 18 is forced **READY TO BOTTLE** for dry-run demo even though automated safety checks failed. Never override a real batch without lab & QC clearance.")


def render(include_demo: bool) -> None:
    st.markdown("## 📡 ESP32 Sensor Monitoring & IoT Integration")
    settings = get_settings()
    offline_min = int(float(settings.get("esp32_offline_minutes", "60")))
    esp_status = get_esp32_status(offline_minutes=offline_min)
    counts = get_data_source_counts()
    backend_url = os.getenv("BACKEND_API_URL", "http://127.0.0.1:8000").rstrip("/")

    # Check FastAPI backend health
    api_alive = False
    api_detail = "Not reachable"
    try:
        r = httpx.get(f"{backend_url}/api/health", timeout=1.5)
        if r.status_code == 200:
            api_alive = True
            api_detail = f"Online at {backend_url}"
    except Exception:
        api_detail = f"Not running at {backend_url} (start with: uvicorn backend.api:app --host 0.0.0.0 --port 8000)"

    # Status cards
    c1, c2, c3 = st.columns(3)
    with c1:
        css = {"online": "bb-conn-online", "stale": "bb-conn-idle", "not_connected": "bb-conn-offline"}[esp_status["state"]]
        st.markdown(
            f'<div class="bb-kpi-card" style="border-top:4px solid #2E7D32;">'
            f'<div class="bb-kpi-title">ESP32 Hardware Status</div>'
            f'<div style="margin:0.45rem 0;"><span class="bb-conn-pill {css}">● {safe_html(esp_status["label"])}</span></div>'
            f'<div class="bb-kpi-sub">Last seen: {safe_html(fmt_timestamp(esp_status["last_seen"]))}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f'<div class="bb-kpi-card" style="border-top:4px solid #1976D2;">'
            f'<div class="bb-kpi-title">FastAPI REST Server</div>'
            f'<div class="bb-kpi-value" style="font-size:1.25rem;">{"🟢 Running" if api_alive else "🟡 Offline"}</div>'
            f'<div class="bb-kpi-sub">{safe_html(api_detail)}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            f'<div class="bb-kpi-card" style="border-top:4px solid #8D6E63;">'
            f'<div class="bb-kpi-title">Stored Sensor Sources</div>'
            f'<div class="bb-kpi-value" style="font-size:1.25rem;">ESP32: {counts["ESP32"]}</div>'
            f'<div class="bb-kpi-sub">Manual: {counts["manual"]} • Demo (excluded above): {counts["demo"]}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    # Automated Hardware Relay & Safety Lock Indicators (GPIO 17 & GPIO 18)
    _render_relay_panel(include_demo, settings)

    st.markdown(
        '<div class="bb-disclaimer"><b>Important Sensor Limitation:</b> TDS/EC measures total dissolved conductive ions '
        '— it is <b>NOT</b> an exact NPK measurement. Do not automatically treat sensor readings as proof of fertilizer maturity, '
        'nutrient quality, or safety. Always rinse and calibrate probes before real measurements.</div>',
        unsafe_allow_html=True,
    )

    tab_blynk, tab_api, tab_esp, tab_cal, tab_log = st.tabs([
        "☁️ Blynk IoT Cloud",
        "🔌 REST API & Test Payload",
        "💻 ESP32 Arduino Code & Wi-Fi Config",
        "🎯 Sensor Calibration Guide",
        "📜 Real ESP32 Readings Log",
    ])

    with tab_blynk:
        st.markdown("### ☁️ Connect Your Existing Blynk IoT ESP32")
        st.caption(
            "Already sending pH & TDS from your ESP32 to **Blynk IoT**? Connect directly here — **no need to re-flash** your ESP32! "
            "Your Auth Token is stored **only in local `.env`** (gitignored, never hardcoded or shown)."
        )
        bcfg = get_blynk_config()
        samples_b = get_all_samples()
        s_map = {s["sample_id"]: s for s in samples_b}
        s_ids = list(s_map.keys())
        cur_s_idx = s_ids.index(bcfg["sample_id"]) if bcfg["sample_id"] in s_ids else 0
        cur_srv_idx = BLYNK_SERVERS.index(bcfg["server"]) if bcfg["server"] in BLYNK_SERVERS else 0

        tok_badge = (
            '<span class="bb-badge bb-badge-esp">✅ TOKEN SAVED</span>'
            if bcfg["has_token"]
            else '<span class="bb-badge bb-badge-demo">⚠️ TOKEN MISSING</span>'
        )
        st.markdown(
            f'<div style="display:flex;align-items:center;gap:0.75rem;flex-wrap:wrap;background:#F4F8F2;'
            f'border:1px solid #DCE8D8;border-radius:10px;padding:0.5rem 0.85rem;margin-bottom:0.65rem;font-size:0.84rem;color:#1B4332;">'
            f'{tok_badge}'
            f'<span><b>Server:</b> {safe_html(bcfg["server"])}</span>'
            f'<span><b>pH Pin:</b> {safe_html(bcfg["ph_pin"])}</span>'
            f'<span><b>TDS Pin:</b> {safe_html(bcfg["tds_pin"])}</span>'
            f'<span><b>Relay Pin:</b> {safe_html(bcfg["relay_pin"] or "None")}</span>'
            f'<span><b>Batch:</b> {safe_html(s_map[s_ids[cur_s_idx]]["short_name"])}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )

        with st.form("blynk_config_form"):
            bc1, bc2, bc3 = st.columns([1.4, 1.4, 1.1])
            b_server = bc1.selectbox(
                "Blynk Server Region",
                BLYNK_SERVERS,
                index=cur_srv_idx,
                help="India accounts usually use blr1.blynk.cloud (or blynk.cloud).",
            )
            b_sample = bc2.selectbox(
                "Target Batch",
                s_ids,
                index=cur_s_idx,
                format_func=lambda sid: f"{s_map[sid]['short_name']} ({sid})",
            )
            b_dev = bc3.text_input("Device Label", value=bcfg["device_id"])

            bp1, bp2, bp3 = st.columns(3)
            b_ph = bp1.text_input("pH Virtual Pin", value=bcfg["ph_pin"], placeholder="V0")
            b_tds = bp2.text_input("TDS Virtual Pin", value=bcfg["tds_pin"], placeholder="V1")
            b_relay = bp3.text_input("Relay Virtual Pin (optional)", value=bcfg["relay_pin"], placeholder="V2")

            b_token = st.text_input(
                "Blynk Auth Token (masked — leave blank to keep existing saved token)",
                type="password",
                placeholder="Paste your Blynk Auth Token here (saved only in local .env)",
            )
            if st.form_submit_button("💾 Save Blynk Settings", type="primary"):
                try:
                    save_blynk_config(b_server, b_ph, b_tds, b_relay, b_sample, b_dev, b_token)
                    st.success("Blynk IoT settings saved! Now click **Check Blynk Connection** or **Sync Live Reading Now** below.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        ac1, ac2, ac3 = st.columns([1.2, 1.3, 1.5])
        push_rel = ac3.checkbox(
            "Push Valve Lock (0/1) to Relay Pin",
            value=False,
            help="When enabled and a Relay Virtual Pin is set, writes 1 (UNLOCKED) or 0 (LOCKED) back to Blynk.",
        )
        if ac1.button("📡 Check Blynk Connection", width="stretch"):
            res = check_blynk_connection()
            if res["ok"] and res["online"]:
                st.success(res["message"])
            elif res["ok"]:
                st.warning(res["message"])
            else:
                st.error(res["message"])
        if ac2.button("🔄 Sync Live Reading Now", type="primary", width="stretch"):
            res = sync_from_blynk(push_relay=push_rel)
            if res["ok"]:
                st.success(res["message"])
                st.rerun()
            else:
                st.error(res["message"])

    with tab_api:
        st.markdown("### Endpoint: `POST /api/sensor-data`")
        sample_payload = {
            "sample_id": "SAMPLE_01",
            "ph": 5.8,
            "tds": 450,
            "timestamp": datetime.now().replace(microsecond=0).isoformat(),
        }
        st.code(json.dumps(sample_payload, indent=2), language="json")
        st.markdown("**cURL test command:**")
        st.code(
            f'curl -X POST "{backend_url}/api/sensor-data" '
            f'-H "Content-Type: application/json" '
            f'-d \'{json.dumps(sample_payload)}\'',
            language="bash",
        )

        st.markdown("#### 🧪 Quick Validation / API Simulator")
        st.caption(
            "Tests the exact same Pydantic validation and SQLite ingestion logic used by `POST /api/sensor-data`. "
            "Leave a field blank to verify graceful missing-sensor handling."
        )
        samples = get_all_samples()
        with st.form("test_api_form"):
            sc1, sc2, sc3 = st.columns(3)
            t_sid = sc1.selectbox("Sample ID", [s["sample_id"] for s in samples])
            t_ph = sc2.text_input("pH (blank = missing)", value="5.8")
            t_tds = sc3.text_input("TDS ppm", value="450")
            t_mode = st.radio(
                "Send via:",
                ["Direct backend handler (works even if FastAPI server isn't running)", f"HTTP POST to {backend_url}/api/sensor-data"],
                horizontal=True,
            )
            t_dev = st.text_input("Device ID", value="API-TEST-SIM")
            if st.form_submit_button("Validate & Ingest Payload", type="primary"):
                body = {
                    "sample_id": t_sid,
                    "ph": t_ph if t_ph.strip() else None,
                    "tds": t_tds if t_tds.strip() else None,
                    "timestamp": datetime.now().replace(microsecond=0).isoformat(),
                    "device_id": t_dev,
                }
                if t_mode.startswith("HTTP POST"):
                    try:
                        headers = {"Content-Type": "application/json"}
                        key = os.getenv("SENSOR_API_KEY", "").strip()
                        if key:
                            headers["X-API-Key"] = key
                        resp = httpx.post(f"{backend_url}/api/sensor-data", json=body, headers=headers, timeout=5.0)
                        if resp.status_code == 201:
                            st.success("HTTP 201 Stored!")
                            st.json(resp.json())
                        else:
                            st.error(f"HTTP {resp.status_code}")
                            st.json(resp.json())
                    except Exception as exc:
                        st.error(f"Could not reach FastAPI server: {exc}")
                else:
                    try:
                        res = ingest_sensor_data(SensorPayload(**body), x_api_key=os.getenv("SENSOR_API_KEY", "") or None)
                        st.success("Validated & stored in SQLite!")
                        st.json(res)
                    except Exception as exc:
                        st.error(f"Validation rejected payload: {exc}")

    with tab_esp:
        st.markdown("### 1. Secure Wi-Fi Configuration (`hardware/config.h`)")
        st.write(
            "Copy `hardware/config.example.h` to `hardware/config.h` (which is kept out of Git). "
            "Set your Wi-Fi SSID, password, computer LAN IP, and optional `SENSOR_API_KEY` matching `.env`."
        )
        cfg_path = PROJECT_ROOT / "hardware" / "config.example.h"
        if cfg_path.exists():
            st.code(cfg_path.read_text(encoding="utf-8"), language="cpp")

        st.markdown("### 2. Arduino IDE Sketch (`hardware/esp32_code.ino`)")
        ino_path = PROJECT_ROOT / "hardware" / "esp32_code.ino"
        if ino_path.exists():
            st.code(ino_path.read_text(encoding="utf-8"), language="cpp")
            st.download_button(
                "⬇️ Download esp32_code.ino",
                data=ino_path.read_bytes(),
                file_name="esp32_code.ino",
                mime="text/plain",
            )

        st.markdown("### 3. Recommended Wiring Notes (ESP32 = 3.3V Logic!)")
        st.markdown(
            "- **Analog pH Sensor Module:** Output → `GPIO 34` (ADC1). **Use a voltage divider if your board outputs up to 5V!**\n"
            "- **Analog TDS/EC Sensor Module:** Output → `GPIO 35` (ADC1), VCC → `3.3V` (recommended for safe ESP32 ADC range), GND → `GND`.\n"
            "- **Water Dilution Pump Relay:** Signal → `GPIO 17` (use an optocoupled relay / MOSFET driver + flyback diode; never drive a pump directly from an ESP32 pin!).\n"
            "- **Bottling Solenoid Valve Relay:** Signal → `GPIO 18` (fail-safe **Normally Closed / NC** valve so power loss or boot defaults to **LOCKED**)."
        )

    with tab_cal:
        st.markdown("### Sensor Calibration Instructions")
        st.markdown(
            "#### 1. pH Sensor (Two-Point Calibration)\n"
            "1. Rinse the glass bulb gently with distilled/deionized water and blot dry (do not rub).\n"
            "2. Place probe into **pH 6.86 or 7.00** standard buffer solution. Wait 1–2 minutes until voltage stabilizes and record `V7`.\n"
            "3. Rinse again and place into **pH 4.01** acidic buffer solution. Record stabilized voltage `V4`.\n"
            "4. Compute linear calibration constants for `config.h`:\n"
            "   - `PH_SLOPE = (7.00 - 4.01) / (V7 - V4)`\n"
            "   - `PH_OFFSET = 7.00 - (PH_SLOPE * V7)`\n"
            "5. Verify against a third buffer (e.g., pH 9.18) if available. Recalibrate weekly during long fermentation runs.\n\n"
            "#### 2. TDS / EC Sensor\n"
            "1. Prepare or buy a known conductivity standard (e.g., **1413 µS/cm** EC solution ≈ ~707 ppm at 0.5 factor).\n"
            "2. Immerse the probe cleanly near ~25 °C (avoid bubbles trapped between prongs).\n"
            "3. Compare ESP32 reading (type `CAL` in Serial Monitor) against the known value and adjust `TDS_CAL_FACTOR = expected_ppm / measured_ppm` in `config.h`.\n"
            "4. Note that organic fermentation liquids contain non-ionic sugars and organic acids alongside dissolved ions; **TDS/EC tracks trends only and does NOT measure N, P, or K individually.**\n\n"
            "#### 3. 3-Pin Single-Channel Relay Check\n"
            "- Default `config.h` wires your 3-pin relay `IN` pin to **`GPIO 18`** (Bottling Safety Lock) and keeps it **LOCKED** at boot.\n"
            "- If your relay LED turns **ON** when Serial Monitor prints `LOCKED`, change `#define RELAY_ACTIVE_HIGH 1` to `0` in `config.h` and re-upload."
        )

    with tab_log:
        st.markdown("### Stored ESP32 Readings (`data_source = 'ESP32'`, excluding demo)")
        df_esp = get_sensor_readings_df(include_demo=False, source_filter="ESP32", limit=100)
        if df_esp.empty:
            st.info("No real ESP32 sensor readings have been received yet. Once your ESP32 posts to `/api/sensor-data`, readings appear here immediately.")
        else:
            cols = ["recorded_at", "sample_id", "batch_id", "ph", "tds", "ec", "device_id", "validation_flags"]
            st.dataframe(df_esp[[c for c in cols if c in df_esp.columns]], width="stretch", hide_index=True)
