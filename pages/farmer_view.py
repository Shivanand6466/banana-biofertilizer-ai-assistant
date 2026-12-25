"""Zero-Install Mobile-Friendly Farmer Verification & Dilution View (?batch=<ID>).

Hides all operator admin controls (sidebar, navigation, demo toggle, floating AI
popup) so farmers scanning a printed bottle QR code see only:
  1. Verified Batch Badge (pH, TDS, completion date, primary mineral profile)
  2. Smart Dilution & Dosage Calculator (foliar spray vs. soil drench)
  3. Incompatible Crop / Soil Warnings
"""

from __future__ import annotations

import streamlit as st

from database.db import (
    find_batch_by_id,
    get_batch_qc_summary,
    get_latest_reading_per_sample,
    get_sample,
)
from utils.dilution_calc import (
    CROPS,
    GROWTH_STAGES,
    SOIL_TYPES,
    calculate_dilution_dosage,
    compute_completion_date,
    get_primary_mineral_profile,
)
from utils.helpers import fmt_val, safe_html
from utils.voice_scripts import (
    LANG_OPTIONS,
    build_batch_audio_script,
    render_bilingual_audio_player,
)


def _inject_mobile_css() -> None:
    """Hide operator sidebar/chrome and optimize card spacing for phone screens."""
    st.markdown(
        """
        <style>
        section[data-testid="stSidebar"],
        div[data-testid="stSidebarCollapsedControl"],
        button[data-testid="stExpandSidebarButton"],
        header[data-testid="stHeader"] {
            display: none !important;
        }
        .block-container {
            max-width: 720px !important;
            padding: 1rem 1rem 2.5rem 1rem !important;
            margin: 0 auto !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_farmer_qr_page(batch_id: str) -> None:
    """Render the clean zero-install Farmer Verification & Dilution page for ?batch=<ID>."""
    _inject_mobile_css()

    # Compact mobile brand header
    st.markdown(
        '<div style="background:linear-gradient(135deg,#1B5E20 0%,#2E7D32 100%);color:#FFFFFF;'
        'border-radius:16px;padding:1rem 1.2rem;margin-bottom:0.7rem;">'
        '<div style="font-size:1.3rem;font-weight:800;">🌿 Banana2Bio IoT</div>'
        '<div style="font-size:0.82rem;color:#DCF2D8;">Bottle Batch Verification &amp; Smart Dilution Guide &middot; Team Quad Core, AITAM</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # Language Switcher (English / తెలుగు)
    lang_code = st.radio(
        "🌐 Language / భాష",
        options=list(LANG_OPTIONS.keys()),
        format_func=lambda k: LANG_OPTIONS[k],
        horizontal=True,
        key="farmer_lang_code",
    )
    is_te = lang_code == "te-IN"

    batch = find_batch_by_id(batch_id)
    if not batch:
        st.error(
            f"బ్యాచ్ ID **`{batch_id}`** డేటాబేస్‌లో కనుగొనబడలేదు. బాటిల్ లేబుల్‌ను పరిశీలించండి."
            if is_te else
            f"Batch ID **`{batch_id}`** was not found in this unit's database. Please verify the printed bottle label."
        )
        if st.button("← Open Operator Dashboard", key="farmer_exit_missing"):
            st.query_params.clear()
            st.rerun()
        return

    sid = batch["sample_id"]
    sample = get_sample(sid) or {"sample_id": sid, "name": sid, "short_name": sid, "crop_growth_stage": "—"}
    qc = get_batch_qc_summary(sid, include_demo=True)
    latest = get_latest_reading_per_sample(include_demo=True).get(sid)

    qc_status = str(qc.get("qc_status") or "PENDING").upper()
    is_rejected = qc_status == "REJECTED"
    is_hold = qc_status == "HOLD"
    is_approved = qc_status == "APPROVED"
    is_demo = bool(batch.get("is_demo")) or bool(latest and int(latest.get("is_demo") or 0) == 1)

    ph_val = float(latest["ph"]) if (latest and latest.get("ph") is not None) else None
    tds_val = float(latest["tds"]) if (latest and latest.get("tds") is not None) else None
    comp_date = compute_completion_date(batch)
    mineral_profile = get_primary_mineral_profile(sid)

    if is_rejected:
        v_border, v_bg, v_pill_bg = "#B42318", "#FDECEC", "#B42318"
        v_pill_txt = "⛔ రద్దు చేయబడింది — వాడవద్దు" if is_te else "⛔ REJECTED — DO NOT APPLY"
    elif is_hold:
        v_border, v_bg, v_pill_bg = "#B26A00", "#FFF8E1", "#B26A00"
        v_pill_txt = "⏸ హోల్డ్‌లో ఉంది — వాడవద్దు" if is_te else "⏸ ON HOLD — DO NOT APPLY"
    elif is_approved:
        v_border, v_bg, v_pill_bg = "#1B5E20", "#EEF7EC", "#1B5E20"
        v_pill_txt = "✅ ధృవీకరించబడిన బ్యాచ్ · ఆమోదించబడింది" if is_te else "✅ VERIFIED BATCH · APPROVED"
    else:
        v_border, v_bg, v_pill_bg = "#2E7D32", "#F4F8F2", "#2E7D32"
        v_pill_txt = f"● యాక్టివ్ ట్రయల్ · {qc_status}" if is_te else f"● ACTIVE TRIAL · {qc_status}"

    demo_tag = (
        '<span style="display:inline-block;margin-left:0.35rem;padding:0.15rem 0.55rem;border-radius:999px;'
        'background:#FFF3CD;color:#856404;border:1px solid #FFEEBA;font-size:0.7rem;font-weight:700;">DEMO DATA</span>'
        if is_demo else ""
    )

    # 1. VERIFIED BATCH BADGE
    lbl_done = "పూర్తయిన తేదీ" if is_te else "Completed"
    lbl_profile = "ప్రధాన ఖనిజ వివరాలు" if is_te else "Primary Mineral Profile"
    st.markdown(
        f'<div style="background:{v_bg};border:2px solid {v_border};border-radius:16px;padding:1rem 1.15rem;margin-bottom:0.9rem;">'
        f'<div style="display:flex;align-items:center;justify-content:space-between;gap:0.4rem;flex-wrap:wrap;">'
        f'<span style="display:inline-block;padding:0.22rem 0.7rem;border-radius:999px;background:{v_pill_bg};color:#FFFFFF;font-size:0.76rem;font-weight:800;">{safe_html(v_pill_txt)}</span>'
        f'{demo_tag}</div>'
        f'<h3 style="margin:0.55rem 0 0.15rem 0;color:#143322;font-size:1.15rem;">{safe_html(sample["name"])}</h3>'
        f'<div style="font-size:0.82rem;color:#46614D;">Batch ID: <b>{safe_html(batch["batch_id"])}</b> &nbsp;|&nbsp; Target Stage: <b>{safe_html(sample["crop_growth_stage"])}</b></div>'
        f'<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0.5rem;margin:0.75rem 0;">'
        f'<div style="background:#FFFFFF;border:1px solid #DCE8D8;border-radius:10px;padding:0.55rem;text-align:center;">'
        f'<div style="font-size:0.7rem;color:#526B58;font-weight:600;">pH</div>'
        f'<div style="font-size:1.15rem;font-weight:800;color:#143322;">{fmt_val(ph_val, 2)}</div></div>'
        f'<div style="background:#FFFFFF;border:1px solid #DCE8D8;border-radius:10px;padding:0.55rem;text-align:center;">'
        f'<div style="font-size:0.7rem;color:#526B58;font-weight:600;">TDS</div>'
        f'<div style="font-size:1.15rem;font-weight:800;color:#143322;">{fmt_val(tds_val, 0, " ppm")}</div></div>'
        f'<div style="background:#FFFFFF;border:1px solid #DCE8D8;border-radius:10px;padding:0.55rem;text-align:center;">'
        f'<div style="font-size:0.7rem;color:#526B58;font-weight:600;">{safe_html(lbl_done)}</div>'
        f'<div style="font-size:0.95rem;font-weight:800;color:#143322;margin-top:0.15rem;">{safe_html(comp_date)}</div></div>'
        f'</div>'
        f'<div style="font-size:0.83rem;color:#1B4332;background:#FFFFFF;border:1px solid #DCE8D8;border-radius:10px;padding:0.55rem 0.75rem;">'
        f'<b>{safe_html(lbl_profile)}:</b> {safe_html(mineral_profile)}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    if is_rejected:
        rej_script = build_batch_audio_script(sid, lang_code, qc_status="REJECTED")
        st.error(
            f"**{'ఈ బ్యాచ్‌ను బాటిల్‌లో నింపవద్దు లేదా పంటకు వాడవద్దు.' if is_te else 'DO NOT BOTTLE OR APPLY THIS BATCH.'}**  \n"
            f"{qc.get('qc_reason') or 'Auto-Reject QC tag recorded.'}"
        )
        render_bilingual_audio_player(rej_script, lang_code, height=66)
        if st.button("← Exit Farmer View", key="farmer_exit_rej"):
            st.query_params.clear()
            st.rerun()
        return

    if is_hold:
        st.warning(
            f"**{'ఈ బ్యాచ్ ప్రస్తుతం హోల్డ్‌లో ఉంది — నిర్వాహకుడి ఆమోదం కోసం వేచి ఉండండి.' if is_te else 'Batch is currently on HOLD — wait for operator clearance before applying.'}**  \n"
            f"{qc.get('qc_reason') or 'Pending review.'}"
        )

    # 2. SMART DILUTION & DOSAGE CALCULATOR
    st.markdown(
        "### 💧 స్మార్ట్ డైల్యూషన్ & మోతాదు కాలిక్యులేటర్"
        if is_te else
        "### 💧 Smart Dilution & Dosage Calculator"
    )
    st.caption(
        "పంట, పెరుగుదల దశ, నేల రకం మరియు ట్యాంక్ పరిమాణాన్ని ఎంచుకుని ప్రారంభ మోతాదు తెలుసుకోండి."
        if is_te else
        "Choose your crop, growth stage, soil pH type, and sprayer tank size for starting dilution ratios."
    )

    c1, c2 = st.columns(2)
    crop = c1.selectbox("పంట (Crop)" if is_te else "Crop", CROPS, index=0, key="farmer_crop")
    default_stage_idx = {"SAMPLE_01": 0, "SAMPLE_02": 1, "SAMPLE_03": 2, "SAMPLE_04": 3}.get(sid, 0)
    growth_stage = c2.selectbox("పెరుగుదల దశ (Growth Stage)" if is_te else "Growth Stage", GROWTH_STAGES, index=default_stage_idx, key="farmer_stage")

    c3, c4, c5 = st.columns(3)
    soil_type = c3.selectbox("నేల రకం (Soil Type)" if is_te else "Soil Type", SOIL_TYPES, index=0, key="farmer_soil")
    tank_l = c4.number_input("ట్యాంక్ పరిమాణం (L)" if is_te else "Tank Volume (Liters)", min_value=1.0, max_value=500.0, value=16.0, step=1.0, key="farmer_tank")
    land_acres = c5.number_input("విస్తీర్ణం (ఎకరాలు)" if is_te else "Land Area (Acres, optional)", min_value=0.0, max_value=50.0, value=0.0, step=0.25, key="farmer_acres")

    calc = calculate_dilution_dosage(
        sample_id=sid,
        crop=crop,
        growth_stage=growth_stage,
        soil_type=soil_type,
        tank_volume_l=tank_l,
        land_area_acres=land_acres,
        tds_ppm=tds_val,
        ph_val=ph_val,
    )

    d1, d2 = st.columns(2)
    foliar_lbl = "🍃 ఆకులపై స్ప్రే (FOLIAR)" if is_te else "🍃 FOLIAR SPRAY"
    drench_lbl = "🪴 నేలలో పోయడం (DRENCH)" if is_te else "🪴 SOIL DRENCH"
    with d1:
        acre_f = (
            f'<div style="font-size:0.75rem;color:#46614D;margin-top:0.35rem;">For {land_acres:g} acre(s): <b>{calc["acre_info"]["foliar_product_ml"]} mL</b> in {calc["acre_info"]["foliar_water_l"]} L water</div>'
            if calc["acre_info"] else ""
        )
        st.markdown(
            f'<div style="background:#FFFFFF;border:1px solid #C5DFBE;border-top:4px solid #2E7D32;border-radius:14px;padding:0.9rem 1rem;">'
            f'<div style="font-size:0.78rem;font-weight:700;color:#2E7D32;">{foliar_lbl}</div>'
            f'<div style="font-size:1.55rem;font-weight:800;color:#143322;margin:0.2rem 0;">{calc["foliar_ml_per_l"]:g} mL / L</div>'
            f'<div style="font-size:0.83rem;color:#2B3A2F;">Per {tank_l:g} L tank: <b>{calc["foliar_tank_ml"]} mL</b> bio-liquid + clean water</div>'
            f'{acre_f}</div>',
            unsafe_allow_html=True,
        )
    with d2:
        acre_d = (
            f'<div style="font-size:0.75rem;color:#46614D;margin-top:0.35rem;">For {land_acres:g} acre(s): <b>{calc["acre_info"]["drench_product_ml"]} mL</b> in {calc["acre_info"]["drench_water_l"]} L water</div>'
            if calc["acre_info"] else ""
        )
        st.markdown(
            f'<div style="background:#FFFFFF;border:1px solid #C5DFBE;border-top:4px solid #0277BD;border-radius:14px;padding:0.9rem 1rem;">'
            f'<div style="font-size:0.78rem;font-weight:700;color:#0277BD;">{drench_lbl}</div>'
            f'<div style="font-size:1.55rem;font-weight:800;color:#143322;margin:0.2rem 0;">{calc["drench_ml_per_l"]:g} mL / L</div>'
            f'<div style="font-size:0.83rem;color:#2B3A2F;">Per {tank_l:g} L tank: <b>{calc["drench_tank_ml"]} mL</b> bio-liquid + clean water</div>'
            f'{acre_d}</div>',
            unsafe_allow_html=True,
        )

    # 3. OFFLINE VOICE AUDIO GUIDE (English / Telugu — works without LLM key)
    st.markdown(
        "### 🔊 ఆడియో సూచనలు వినండి (Play Audio)"
        if is_te else
        "### 🔊 Listen to Spoken Guide (Offline)"
    )
    farmer_script = build_batch_audio_script(
        sid,
        lang_code,
        foliar_ml_per_l=calc["foliar_ml_per_l"],
        drench_ml_per_l=calc["drench_ml_per_l"],
        tank_l=tank_l,
        foliar_tank_ml=calc["foliar_tank_ml"],
        drench_tank_ml=calc["drench_tank_ml"],
        crop=crop,
        qc_status=qc_status,
    )
    render_bilingual_audio_player(farmer_script, lang_code, height=66)
    with st.expander("📝 ఆడియో స్క్రిప్ట్ చూడండి" if is_te else "📝 View spoken guide script", expanded=False):
        st.write(farmer_script)

    # 4. INCOMPATIBLE CROP / SOIL WARNINGS
    st.markdown(
        "### ⚠️ పంట & నేల భద్రతా హెచ్చరికలు"
        if is_te else
        "### ⚠️ Crop & Soil Compatibility Warnings"
    )
    for w in calc["warnings"]:
        lvl = w["level"]
        if lvl == "danger":
            st.error(f"**{w['title']}**  \n{w['detail']}")
        elif lvl == "warning":
            st.warning(f"**{w['title']}**  \n{w['detail']}")
        else:
            st.info(f"**{w['title']}**  \n{w['detail']}")

    st.divider()
    if st.button("← Exit Farmer View (Operator Dashboard)", key="farmer_exit_ok"):
        st.query_params.clear()
        st.rerun()
