"""Home Dashboard — simple, clean, easy-to-understand overview."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from database.db import (
    delete_observation,
    get_all_samples,
    get_batch_qc_summary,
    get_batches,
    get_data_source_counts,
    get_esp32_status,
    get_latest_reading,
    get_latest_reading_per_sample,
    get_observations_df,
    get_sensor_readings_df,
    get_settings,
    insert_observation,
)
from database.schema import QC_REJECT_TAGS
from utils.charts import metric_trend_chart
from utils.helpers import (
    SAMPLE_COLORS,
    compute_fermentation_day,
    compute_total_monitoring_days,
    fmt_timestamp,
    fmt_val,
    safe_html,
    source_badge_html,
)
from utils.qr_helper import (
    build_batch_qr_payload,
    generate_qr_png_bytes,
    generate_qr_svg_data_uri,
)

PITCH_REJECT_MARKER = "[PITCH_DEMO_REJECT]"


def _ph_plain_note(ph: float | None) -> str:
    if ph is None:
        return "No reading yet"
    if ph < 5.0:
        return "Acidic"
    if ph < 6.5:
        return "Slightly acidic"
    if ph <= 7.5:
        return "Near neutral"
    return "Alkaline"


def _simple_card(icon: str, label: str, value: str, helper: str, accent: str) -> str:
    return (
        f'<div class="bb-kpi-card" style="border-top:4px solid {accent}; min-height:112px; padding:1rem 1.15rem;">'
        f'<div style="display:flex; align-items:center; gap:0.45rem; font-size:0.78rem; font-weight:600; color:#526B58;">'
        f'<span style="font-size:1rem;">{icon}</span><span>{safe_html(label)}</span>'
        f'</div>'
        f'<div style="font-size:1.75rem; font-weight:800; color:#143322; margin:0.35rem 0 0.15rem 0; line-height:1.15;">{safe_html(value)}</div>'
        f'<div style="font-size:0.78rem; color:#647B6A;">{safe_html(helper)}</div>'
        f'</div>'
    )


def _render_voice_readout_bar(speech_text: str) -> None:
    """Render a compact one-click browser Text-to-Speech readout bar."""
    js_text = json.dumps(speech_text)
    html_block = (
        '<!DOCTYPE html><html><body style="margin:0;padding:0;font-family:system-ui,-apple-system,sans-serif;background:transparent;">'
        '<div style="display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:12px;'
        'background:#F4F8F2;border:1px solid #CFE2C9;">'
        '<button id="spkBtn" style="padding:8px 16px;border-radius:999px;border:none;background:#1B5E20;'
        'color:#fff;font-weight:700;font-size:13px;cursor:pointer;white-space:nowrap;">🔊 Speak Pitch Summary</button>'
        '<button id="stpBtn" style="padding:8px 12px;border-radius:999px;border:1px solid #CFE2C9;background:#fff;'
        'color:#1B4332;font-weight:600;font-size:13px;cursor:pointer;">⏹ Stop</button>'
        '<span id="spkNote" style="font-size:12px;color:#46614D;">Ready — reads live tank status, valve lock &amp; NPK honesty aloud.</span>'
        '</div>'
        '<script>'
        f'const TEXT = {js_text};'
        'const note = document.getElementById("spkNote");'
        'document.getElementById("spkBtn").onclick = () => {'
        'if (!("speechSynthesis" in window)) { note.textContent = "Speech synthesis not supported in this browser."; return; }'
        'window.speechSynthesis.cancel();'
        'const u = new SpeechSynthesisUtterance(TEXT);'
        'u.lang = navigator.language || "en-IN";'
        'u.rate = 1.0;'
        'u.onstart = () => { note.textContent = "Speaking live readout…"; };'
        'u.onend = () => { note.textContent = "Finished reading live pitch summary."; };'
        'u.onerror = () => { note.textContent = "Audio blocked in this preview — read the script below or open on localhost."; };'
        'window.speechSynthesis.speak(u);'
        '};'
        'document.getElementById("stpBtn").onclick = () => {'
        'if ("speechSynthesis" in window) window.speechSynthesis.cancel();'
        'note.textContent = "Stopped.";'
        '};'
        '</script></body></html>'
    )
    components.html(html_block, height=62)


def _render_pitch_mode(
    samples: list[dict],
    batches: list[dict],
    latest_map: dict,
    df_all: pd.DataFrame,
    include_demo: bool,
    is_demo_only: bool,
) -> None:
    """Single-screen pitch view: Live Tank Cards + Safety Valve Lock + QR + Voice Readout."""
    st.markdown(
        '<div style="background:#EEF7EC;border:1px solid #C5DFBE;border-radius:12px;padding:0.55rem 0.9rem;margin-bottom:0.65rem;'
        'font-size:0.84rem;color:#1B4332;">'
        '<b>🎬 Live 3-Minute Pitch View</b> — Live Tank Cards, Safety Valve Lock, QR Batch Preview &amp; Voice Readout on one screen.'
        f'{" &nbsp;·&nbsp; <span style=\"color:#9A6B00;font-weight:700;\">DEMO DATA</span>" if is_demo_only else ""}'
        '</div>',
        unsafe_allow_html=True,
    )

    # 1. LIVE TANK CARDS (4 across)
    st.markdown("#### 1. Live Tank Cards")
    tcols = st.columns(4)
    qc_map: dict[str, dict] = {}
    batch_map: dict[str, dict | None] = {}
    fday_map: dict[str, int | None] = {}

    for idx, sample in enumerate(samples):
        sid = sample["sample_id"]
        accent = SAMPLE_COLORS.get(sid, "#2E7D32")
        s_batches = [b for b in batches if b["sample_id"] == sid]
        active = s_batches[0] if s_batches else None
        r = latest_map.get(sid)
        qc = get_batch_qc_summary(sid, include_demo=include_demo)
        f_day = compute_fermentation_day(active["fermentation_start_date"]) if active else None
        planned = int(active["planned_fermentation_days"]) if (active and active.get("planned_fermentation_days")) else 14
        pct = min(100, int(round((f_day / planned) * 100))) if (f_day and planned) else 0
        locked = bool(qc["bottling_locked"])
        qc_map[sid] = qc
        batch_map[sid] = active
        fday_map[sid] = f_day

        top_col = "#B42318" if locked else accent
        fill_col = "linear-gradient(180deg,#E05252 0%,#B42318 100%)" if locked else f"linear-gradient(180deg,{accent}CC 0%,{accent} 100%)"
        valve_pill = (
            '<span style="display:inline-block;padding:0.1rem 0.45rem;border-radius:999px;background:#FDECEC;color:#B42318;'
            'border:1px solid #F5C2C0;font-size:0.68rem;font-weight:800;">🔒 LOCKED</span>'
            if locked else
            '<span style="display:inline-block;padding:0.1rem 0.45rem;border-radius:999px;background:#E8F5E9;color:#1B5E20;'
            'border:1px solid #B9DFC0;font-size:0.68rem;font-weight:700;">🔓 OPEN</span>'
        )
        src_badge = source_badge_html(r["data_source"], int(r["is_demo"])) if r else source_badge_html(None)
        day_txt = f"Day {f_day}/12–15d" if f_day else "Not started"
        liquid_h = max(18, pct) if r else 8

        with tcols[idx % 4]:
            st.markdown(
                f'<div style="background:#FFFFFF;border:1px solid #DCE8D8;border-top:4px solid {top_col};border-radius:14px;padding:0.75rem 0.85rem;height:100%;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.25rem;flex-wrap:wrap;">'
                f'<strong style="font-size:0.9rem;color:#143322;">{safe_html(sample["short_name"])}</strong>{valve_pill}</div>'
                f'<div style="font-size:0.72rem;color:#46614D;margin-top:0.15rem;">Crop: <b>{safe_html(sample["crop_growth_stage"])}</b></div>'
                f'<div style="display:flex;gap:0.65rem;align-items:flex-end;margin:0.55rem 0;">'
                f'<div style="width:42px;height:68px;border:2px solid #9CB39E;border-radius:6px 6px 12px 12px;background:#F4F8F2;position:relative;overflow:hidden;flex-shrink:0;">'
                f'<div style="position:absolute;bottom:0;left:0;right:0;height:{liquid_h}%;background:{fill_col};"></div>'
                f'<div style="position:absolute;top:2px;left:0;right:0;text-align:center;font-size:9px;font-weight:700;color:#2D4533;">{pct}%</div>'
                f'</div>'
                f'<div style="font-size:0.78rem;line-height:1.45;color:#143322;">'
                f'<div>pH: <b>{fmt_val(r["ph"] if r else None, 2)}</b></div>'
                f'<div>TDS: <b>{fmt_val(r["tds"] if r else None, 0, " ppm")}</b></div>'
                f'<div style="font-size:0.71rem;color:#526B58;">{safe_html(day_txt)}</div>'
                f'</div></div>'
                f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.25rem;flex-wrap:wrap;">{src_badge}'
                f'<span style="font-size:0.68rem;color:#526B58;font-weight:600;">{safe_html(qc["qc_status"])}</span></div>'
                f'</div>',
                unsafe_allow_html=True,
            )

    # Batch selector shared by Safety Valve Lock & QR Batch Preview
    sample_map = {s["sample_id"]: s for s in samples}
    selected_sid = st.selectbox(
        "Active Tank for Safety Valve Demo & QR Batch Label",
        options=list(sample_map.keys()),
        format_func=lambda sid: f"{sample_map[sid]['name']} ({'LOCKED' if qc_map[sid]['bottling_locked'] else 'OPEN'})",
        key="pitch_selected_sid",
    )
    sel_sample = sample_map[selected_sid]
    sel_batch = batch_map[selected_sid]
    sel_reading = latest_map.get(selected_sid)
    sel_qc = qc_map[selected_sid]
    sel_fday = fday_map[selected_sid]
    sel_locked = bool(sel_qc["bottling_locked"])

    # 2. SAFETY VALVE LOCK + 3. QR BATCH PREVIEW (side-by-side)
    left_col, right_col = st.columns([1.2, 1.0])

    with left_col:
        st.markdown("#### 2. Safety Valve Lock (Auto-Reject Demo)")
        v_bg = "#FDECEC" if sel_locked else "#EDF7ED"
        v_border = "#B42318" if sel_locked else "#2E7D32"
        v_title = "🔒 BOTTLE VALVE: LOCKED" if sel_locked else "🔓 BOTTLE VALVE: UNLOCKED"
        v_sub = (
            f"qc_status = REJECTED — blocked EVEN IF pH looks normal ({fmt_val(sel_reading['ph'] if sel_reading else None, 2)}). {sel_qc['qc_reason']}"
            if sel_locked else
            f"qc_status = {sel_qc['qc_status']} — lab assay still required before final NPK/safety sign-off."
        )
        st.markdown(
            f'<div style="background:{v_bg};border:2px solid {v_border};border-radius:14px;padding:0.9rem 1rem;margin-bottom:0.6rem;">'
            f'<div style="font-size:1.05rem;font-weight:800;color:{v_border};">{v_title}</div>'
            f'<div style="font-size:0.82rem;color:#2B3A2F;margin-top:0.25rem;">{safe_html(v_sub)}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        chosen_tag = st.selectbox(
            "Select Auto-Reject Tag to simulate live valve interlock:",
            options=QC_REJECT_TAGS,
            key="pitch_reject_tag",
        )
        b1, b2 = st.columns(2)
        if b1.button("⛔ Trigger Reject & Lock Valve", type="primary", width="stretch", key="pitch_lock_btn"):
            real_batches = get_batches(sample_id=selected_sid, include_demo=False)
            bid = real_batches[0]["batch_id"] if real_batches else (sel_batch["batch_id"] if sel_batch else None)
            insert_observation(
                sample_id=selected_sid,
                observed_at=pd.Timestamp.now().replace(microsecond=0).isoformat(),
                colour="",
                odour="",
                gas_activity="Moderate",
                notes=f"{PITCH_REJECT_MARKER} Live Pitch Demo test — auto-locks valve even with normal pH.",
                batch_id=bid,
                data_source="manual",
                is_demo=0,
                qc_tags=[chosen_tag],
            )
            st.rerun()

        obs_df = get_observations_df(sample_id=selected_sid, include_demo=include_demo)
        pitch_obs = obs_df[obs_df["notes"].fillna("").str.contains("PITCH_DEMO_REJECT", regex=False)] if not obs_df.empty else pd.DataFrame()
        if b2.button(
            "↺ Reset Pitch Lock",
            disabled=pitch_obs.empty,
            width="stretch",
            key="pitch_reset_btn",
            help="Deletes only the temporary [PITCH_DEMO_REJECT] test tag created from Pitch Demo Mode.",
        ):
            for oid in pitch_obs["id"].tolist():
                delete_observation(int(oid))
            st.rerun()

    with right_col:
        st.markdown("#### 3. QR Batch Preview")
        qr_payload = build_batch_qr_payload(sel_sample, sel_batch, sel_reading, sel_qc, sel_fday)
        qr_dark = "#B42318" if sel_locked else "#143322"
        qr_uri = generate_qr_svg_data_uri(qr_payload, dark=qr_dark, scale=5)
        qr_png = generate_qr_png_bytes(qr_payload, dark=qr_dark, scale=6)
        b_id_lbl = sel_batch["batch_id"] if sel_batch else "UNASSIGNED"
        valve_lbl = "LOCKED" if sel_locked else "UNLOCKED"
        qr_img_html = (
            f'<img src="{qr_uri}" alt="Batch QR code" style="width:136px;height:136px;border-radius:8px;border:1px solid #DCE8D8;background:#fff;flex-shrink:0;"/>'
            if qr_uri else
            '<div style="width:136px;height:136px;display:flex;align-items:center;justify-content:center;border:1px dashed #9CB39E;border-radius:8px;font-size:0.75rem;">Install segno</div>'
        )
        st.markdown(
            f'<div style="display:flex;gap:0.85rem;align-items:center;background:#FFFFFF;border:1px solid #DCE8D8;border-radius:14px;padding:0.8rem 0.9rem;flex-wrap:wrap;">'
            f'{qr_img_html}'
            f'<div style="flex:1 1 150px;font-size:0.78rem;line-height:1.5;color:#233B2A;">'
            f'<div style="font-weight:800;font-size:0.88rem;color:#143322;">{safe_html(sel_sample["short_name"])} · {safe_html(b_id_lbl)}</div>'
            f'<div>Crop Stage: <b>{safe_html(sel_sample["crop_growth_stage"])}</b></div>'
            f'<div>Fermentation: <b>{f"Day {sel_fday} (12–15d)" if sel_fday else "Not started"}</b></div>'
            f'<div>pH: <b>{fmt_val(sel_reading["ph"] if sel_reading else None, 2)}</b> · TDS: <b>{fmt_val(sel_reading["tds"] if sel_reading else None, 0, " ppm")}</b></div>'
            f'<div>QC: <b style="color:{qr_dark};">{safe_html(sel_qc["qc_status"])}</b> · Valve: <b style="color:{qr_dark};">{valve_lbl}</b></div>'
            f'<div style="font-size:0.7rem;color:#5D7462;margin-top:0.2rem;">N/K-leaning, low soluble P (lab assay required).</div>'
            f'</div></div>',
            unsafe_allow_html=True,
        )
        if qr_png:
            st.download_button(
                f"⬇️ Download {sel_sample['short_name']} QR (PNG)",
                data=qr_png,
                file_name=f"{selected_sid}_batch_qr.png",
                mime="image/png",
                width="stretch",
                key="pitch_dl_qr",
            )

    # 4. VOICE READOUT
    st.markdown("#### 4. Voice Readout (Live Spoken Summary)")
    locked_names = [sample_map[sid]["short_name"] for sid, q in qc_map.items() if q["bottling_locked"]]
    ph_pairs = [
        (sample_map[sid]["short_name"], float(r["ph"]))
        for sid, r in latest_map.items()
        if r and r.get("ph") is not None
    ]
    ph_summary = ""
    if len(ph_pairs) >= 2:
        lo = min(ph_pairs, key=lambda x: x[1])
        hi = max(ph_pairs, key=lambda x: x[1])
        ph_summary = f"Lowest pH is {lo[0]} at {lo[1]:.2f}, and highest is {hi[0]} at {hi[1]:.2f}. "
    valve_summary = (
        f"Safety alert: bottling valve is locked for {', '.join(locked_names)} due to an Auto-Reject QC tag, even if pH looks normal."
        if locked_names else
        "All four tank valves are currently unlocked pending final laboratory assay."
    )
    demo_note = " Showing demo readings." if is_demo_only else ""
    speech_text = (
        f"Welcome to Banana2Bio IoT by Team Quad Core, AITAM.{demo_note} "
        f"{ph_summary}{valve_summary} "
        "Decentralized village units keep banana waste cost at zero to fifty paise per kilogram locally, avoiding interstate transport. "
        "Profiles are reported honestly as nitrogen and potassium leaning with low soluble phosphorus until lab results are entered."
    )
    _render_voice_readout_bar(speech_text)
    with st.expander("📝 View spoken readout script", expanded=False):
        st.write(speech_text)


def render(include_demo: bool) -> None:
    settings = get_settings()
    samples = get_all_samples()
    batches = get_batches(include_demo=include_demo)
    df_all = get_sensor_readings_df(include_demo=include_demo)
    latest = get_latest_reading(include_demo=include_demo)
    latest_map = get_latest_reading_per_sample(include_demo=include_demo)
    counts = get_data_source_counts()
    esp = get_esp32_status(offline_minutes=int(float(settings.get("esp32_offline_minutes", "60"))))
    mon_days = compute_total_monitoring_days(df_all)
    is_demo_only = counts["demo"] > 0 and counts["ESP32"] == 0 and counts["manual"] == 0 and include_demo

    # 1. Clean, simple header
    esp_cls = {"online": "bb-conn-online", "stale": "bb-conn-idle", "not_connected": "bb-conn-offline"}[esp["state"]]
    demo_pill = '<span class="bb-hero-chip">● Demo Data</span>' if is_demo_only else ""
    st.markdown(
        (
            '<div class="bb-hero" style="padding:1.45rem 1.75rem; margin-bottom:0.75rem;">'
            '<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.8rem;">'
            '<div>'
            '<p class="bb-hero-title" style="font-size:1.65rem; margin-bottom:0.2rem;">🌿 Banana2Bio IoT</p>'
            '<p class="bb-hero-sub" style="margin:0; font-size:0.9rem;">IoT-Enabled Decentralized Banana Bio-Fertilizer &amp; Quality Platform — Team Quad Core, AITAM</p>'
            '<p style="margin:0.35rem 0 0 0; font-size:0.78rem; color:#DCF2D8; opacity:0.95;">Runs on decentralized local village units because local banana waste within 5–25 km costs ₹0–₹0.50/kg, whereas interstate transport adds ₹2–₹9/kg for ~85–90% water weight.</p>'
            '</div>'
            '<div class="bb-hero-chips">'
            f'<span class="bb-conn-pill {esp_cls}">● {safe_html(esp["label"])}</span>'
            f'{demo_pill}'
            '</div>'
            '</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )

    # Pitch Demo Mode switch right at the top of Home Dashboard
    pitch_mode = st.toggle(
        "🎬 Pitch Demo Mode — Live Tank Cards + Safety Valve Lock + QR Batch Preview + Voice Readout",
        value=False,
        key="bb_pitch_demo_mode",
        help="Brings every live demo widget onto one single screen for a 3-minute pitch.",
    )
    if pitch_mode:
        _render_pitch_mode(samples, batches, latest_map, df_all, include_demo, is_demo_only)
        return

    if is_demo_only:
        st.caption("⚠️ Currently showing **DEMO data** for preview. Real ESP32 or manual readings will replace it when you clear demo data in **Settings**.")

    # 2. Three clean summary cards (one clear row)
    c1, c2, c3 = st.columns(3)
    active_cnt = sum(1 for b in batches if b["status"] in ("active", "monitoring"))
    with c1:
        st.markdown(
            _simple_card("🧪", "Samples", str(len(samples)), f"{active_cnt} active · {mon_days} monitoring days", "#1B5E20"),
            unsafe_allow_html=True,
        )
    with c2:
        ph_val = fmt_val(latest["ph"], 2) if latest else "—"
        ph_help = f"{_ph_plain_note(latest['ph'])} · {latest['short_name']}" if latest else "No reading yet"
        st.markdown(_simple_card("⚗️", "Latest pH", ph_val, ph_help, "#2E7D32"), unsafe_allow_html=True)
    with c3:
        tds_val = fmt_val(latest["tds"], 0, " ppm") if latest else "—"
        st.markdown(_simple_card("💧", "TDS (dissolved salts)", tds_val, "Not an exact NPK value", "#C49000"), unsafe_allow_html=True)

    # 3. Four easy-to-scan sample cards (2x2 grid)
    st.markdown("### Your 4 Crop-Stage Batches")
    st.caption("**Target Crop Stage** (Months 1–10 plant age) is separate from **Fermentation Duration** (12–15 days in the jar).")
    cols = st.columns(2)
    for idx, sample in enumerate(samples):
        sid = sample["sample_id"]
        accent = SAMPLE_COLORS.get(sid, "#2E7D32")
        s_batches = [b for b in batches if b["sample_id"] == sid]
        active = s_batches[0] if s_batches else None
        r = latest_map.get(sid)
        f_day = compute_fermentation_day(active["fermentation_start_date"]) if active else None
        planned = int(active["planned_fermentation_days"]) if (active and active.get("planned_fermentation_days")) else 14
        pct = min(100, int(round((f_day / planned) * 100))) if (f_day and planned) else 0
        day_label = f"Day {f_day} · target 12–15 days" if f_day else "Not started · 12–15 days"
        badge = source_badge_html(r["data_source"], int(r["is_demo"])) if r else source_badge_html(None)
        is_rejected = bool(active and (active.get("qc_status") == "REJECTED" or int(active.get("bottling_locked") or 0) == 1))
        card_border = "#B42318" if is_rejected else accent
        qc_pill = (
            '<span style="display:inline-block;padding:0.12rem 0.5rem;border-radius:999px;background:#FDECEC;color:#B42318;'
            'border:1px solid #F5C2C0;font-size:0.7rem;font-weight:700;margin-left:0.3rem;">⛔ REJECTED · LOCKED</span>'
            if is_rejected else ""
        )

        with cols[idx % 2]:
            st.markdown(
                (
                    f'<div class="bb-sample-card" style="border-top:4px solid {card_border}; padding:1rem 1.15rem;">'
                    f'<div style="display:flex; justify-content:space-between; align-items:center; gap:0.4rem; flex-wrap:wrap;">'
                    f'<strong style="color:#143322; font-size:0.96rem;">{safe_html(sample["name"])}</strong>'
                    f'<span>{badge}{qc_pill}</span>'
                    f'</div>'
                    f'<div style="font-size:0.78rem; color:#2E7D32; font-weight:600; margin-top:0.2rem;">Target Crop Stage: {safe_html(sample["crop_growth_stage"])}</div>'
                    f'<div style="font-size:0.77rem; color:#5D7462; margin-top:0.1rem;">{safe_html(sample["purpose"])}</div>'
                    f'<div class="bb-sample-metrics" style="margin:0.65rem 0; grid-template-columns:repeat(2,minmax(0,1fr));">'
                    f'<div class="bb-mini-metric"><div class="bb-mini-label">pH</div><div class="bb-mini-val">{fmt_val(r["ph"] if r else None, 2)}</div></div>'
                    f'<div class="bb-mini-metric"><div class="bb-mini-label">TDS</div><div class="bb-mini-val">{fmt_val(r["tds"] if r else None, 0, " ppm")}</div></div>'
                    f'</div>'
                    f'<div class="bb-prog-top"><span>Fermentation Duration</span><span><b>{safe_html(day_label)}</b></span></div>'
                    f'<div class="bb-prog-track"><div class="bb-prog-fill" style="width:{pct}%; background:{card_border};"></div></div>'
                    f'</div>'
                ),
                unsafe_allow_html=True,
            )

    # 4. Single tabbed chart (one chart at a time = calm & readable)
    st.markdown("### Fermentation Trends")
    tab_ph, tab_tds = st.tabs(["pH", "TDS (ppm)"])
    with tab_ph:
        st.plotly_chart(
            metric_trend_chart(
                df_all, "ph", "pH Over Time", "pH",
                height=340,
                alert_low=float(settings.get("ph_alert_low", "3.8")),
                alert_high=float(settings.get("ph_alert_high", "8.0")),
            ),
            width="stretch",
        )
    with tab_tds:
        st.plotly_chart(
            metric_trend_chart(
                df_all, "tds", "TDS Over Time (ppm) — Not an NPK Measurement", "ppm",
                height=340,
                alert_high=float(settings.get("tds_alert_high", "2500.0")),
            ),
            width="stretch",
        )

    # 5. Short plain-English takeaway
    if not df_all.empty:
        latest_df = (
            df_all.sort_values("recorded_at_dt", ascending=True)
            .groupby("sample_id", as_index=False)
            .last()
            .dropna(subset=["ph"])
        )
        if len(latest_df) >= 2:
            lo = latest_df.loc[latest_df["ph"].idxmin()]
            hi = latest_df.loc[latest_df["ph"].idxmax()]
            tag = " *(demo data)*" if (int(lo["is_demo"]) == 1 or int(hi["is_demo"]) == 1) else ""
            st.info(
                f"**Quick Takeaway{tag}:** **{lo['short_name']}** has the lowest pH (**{lo['ph']:.2f}**) "
                f"and **{hi['short_name']}** has the highest (**{hi['ph']:.2f}**). "
                "Lab testing is still required to confirm actual nutrients (NPK) or readiness."
            )

    # 6. Compact Recent Readings (only latest 5 rows)
    with st.expander("📋 Recent Readings (latest 5)", expanded=False):
        if df_all.empty:
            st.write("No readings recorded yet.")
        else:
            recent = df_all.head(5).copy()
            recent["Source"] = recent.apply(lambda r: "DEMO" if int(r["is_demo"]) == 1 else str(r["data_source"]), axis=1)
            show = recent[["recorded_at", "short_name", "ph", "tds", "Source"]].rename(columns={
                "recorded_at": "Time",
                "short_name": "Batch",
                "ph": "pH",
                "tds": "TDS (ppm)",
            })
            st.dataframe(show, width="stretch", hide_index=True)

    st.caption(
        f"Data counts — ESP32: {counts['ESP32']} · Manual: {counts['manual']} · Demo: {counts['demo']}  |  "
        "Use the left menu for **Sample Monitoring**, **AI Assistant**, **Voice Assistant**, and **Reports**."
    )
