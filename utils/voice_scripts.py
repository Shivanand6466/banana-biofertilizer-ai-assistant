"""Offline Telugu (te-IN) & English (en-IN) Voice Scripts and Audio Player.

Provides pre-formatted bilingual spoken scripts covering:
  - Mixing ratio (foliar spray & soil drench mL/L)
  - Morning / evening spray timing
  - Safety warnings (including M1–3 basal P, M7–8 alkaline soil, and QC locks)

Works 100% offline using browser Web Speech API (speechSynthesis) with no LLM key.
"""

from __future__ import annotations

import json
from typing import Any

import streamlit.components.v1 as components

LANG_OPTIONS: dict[str, str] = {
    "en-IN": "English",
    "te-IN": "తెలుగు",
}

DEFAULT_SCRIPTS: dict[str, dict[str, str]] = {
    "SAMPLE_01": {
        "en-IN": (
            "Batch M1 to 3, Establishment and Vegetative feed. "
            "Mixing ratio: mix 10 mL per liter of clean water for foliar spray, or 20 mL per liter for soil drench. "
            "Spray timing: apply early morning between 6 and 9 AM, or late evening after 4:30 PM. Avoid midday heat. "
            "Safety warning: this batch is nitrogen and potassium leaning with low soluble phosphorus, so pair it with basal phosphorus at planting. "
            "Do a small leaf patch test first. Do not apply if any auto-reject odour or colored mold is present."
        ),
        "te-IN": (
            "బ్యాచ్ M1 నుండి 3, మొక్కల ప్రారంభ మరియు ఆకు పెరుగుదల ద్రావణం. "
            "కలిపే నిష్పత్తి: ఆకులపై స్ప్రే కోసం లీటరు శుభ్రమైన నీటికి 10 మిల్లీలీటర్లు, నేలలో పోయడానికి లీటరుకు 20 మిల్లీలీటర్లు కలపండి. "
            "స్ప్రే సమయం: ఉదయం 6 నుండి 9 గంటల మధ్య లేదా సాయంత్రం 4:30 తర్వాత మాత్రమే స్ప్రే చేయండి. మధ్యాహ్నం ఎండలో స్ప్రే చేయవద్దు. "
            "భద్రతా సూచన: ఇందులో నత్రజని మరియు పొటాషియం ఎక్కువగా ఉండి, కరిగే భాస్వరం తక్కువగా ఉంటుంది. నాటే సమయంలో బేసల్ భాస్వరంతో కలిపి వాడండి. "
            "ముందుగా కొద్ది ఆకులపై పరీక్షించండి. చెడు వాసన లేదా రంగు బూజు కనిపిస్తే వాడవద్దు."
        ),
    },
    "SAMPLE_02": {
        "en-IN": (
            "Batch M4 to 6, Active Vegetative feed. "
            "Mixing ratio: mix 15 mL per liter of clean water for foliar spray, or 30 mL per liter for soil drench. "
            "Spray timing: apply early morning between 6 and 9 AM, or late evening after 4:30 PM. Avoid strong midday sunlight. "
            "Safety warning: this formulation provides balanced nitrogen and potassium support, with low soluble phosphorus until lab assay results confirm exact NPK. "
            "Run a small patch test before spraying the whole field, and never apply a batch showing rotten smell or fuzzy colored mold."
        ),
        "te-IN": (
            "బ్యాచ్ M4 నుండి 6, చురుకైన ఆకు మరియు కాండం పెరుగుదల ద్రావణం. "
            "కలిపే నిష్పత్తి: ఆకులపై స్ప్రే కోసం లీటరు శుభ్రమైన నీటికి 15 మిల్లీలీటర్లు, నేలలో పోయడానికి లీటరుకు 30 మిల్లీలీటర్లు కలపండి. "
            "స్ప్రే సమయం: ఉదయం 6 నుండి 9 గంటల మధ్య లేదా సాయంత్రం 4:30 తర్వాత స్ప్రే చేయండి. మధ్యాహ్నం ఎండలో స్ప్రే చేయవద్దు. "
            "భద్రతా సూచన: ఇది సమతుల్య నత్రజని మరియు పొటాషియం అందిస్తుంది. కచ్చితమైన ఎన్‌పికె కోసం ల్యాబ్ పరీక్ష అవసరం. "
            "మొత్తం పొలానికి వాడే ముందు చిన్న భాగంపై పరీక్షించండి. కుళ్లిన వాసన లేదా రంగు బూజు ఉంటే వాడవద్దు."
        ),
    },
    "SAMPLE_03": {
        "en-IN": (
            "Batch M7 to 8, Shooting and Flowering feed with measured wood ash. "
            "Mixing ratio: dilute gently at 12.8 mL per liter of clean water for foliar spray, or 25.5 mL per liter for soil drench. "
            "Spray timing: spray only early morning between 6 and 9 AM, or late evening after 4:30 PM. Do not spray directly on open flowers in midday sun. "
            "Safety warning: wood ash supplies potassium and calcium with zero nitrogen and raises pH. "
            "Avoid using on alkaline soils above pH 7.5, and use extra caution on pulses and young seedlings. Lab assay is required to confirm exact nutrients."
        ),
        "te-IN": (
            "బ్యాచ్ M7 నుండి 8, పూత మరియు గెల వచ్చే దశ కోసం కర్ర బూడిద కలిపిన ద్రావణం. "
            "కలిపే నిష్పత్తి: ఆకులపై స్ప్రే కోసం లీటరు శుభ్రమైన నీటికి 12.8 మిల్లీలీటర్లు, నేలలో పోయడానికి లీటరుకు 25.5 మిల్లీలీటర్లు మాత్రమే కలపండి. "
            "స్ప్రే సమయం: ఉదయం 6 నుండి 9 గంటల మధ్య లేదా సాయంత్రం 4:30 తర్వాత మాత్రమే స్ప్రే చేయండి. మధ్యాహ్నం ఎండలో తెరిచిన పూలపై స్ప్రే చేయవద్దు. "
            "భద్రతా సూచన: కర్ర బూడిద పొటాషియం మరియు కాల్షియం అందిస్తుంది, కానీ నత్రజని సున్నా మరియు ఇది పిహెచ్ పెంచుతుంది. "
            "క్షార నేలల్లో, అంటే పిహెచ్ 7.5 కంటే ఎక్కువ ఉన్న నేలల్లో దీనిని వాడవద్దు. పప్పుధాన్యాలు మరియు లేత మొక్కలపై జాగ్రత్తగా వాడండి."
        ),
    },
    "SAMPLE_04": {
        "en-IN": (
            "Batch M9 to 10, Bunch Filling finishing feed with banana peels and pseudostem. "
            "Mixing ratio: mix 17.2 mL per liter of clean water for foliar spray, or 34.5 mL per liter for soil drench. "
            "Spray timing: apply early morning between 6 and 9 AM, or late evening after 4:30 PM to prevent leaf scorch. "
            "Safety warning: this is a potassium-dominant finishing feed, not suitable for young seedlings. "
            "Confirm final nutrient levels with a laboratory assay. Never apply if any auto-reject odour or colored mold is logged."
        ),
        "te-IN": (
            "బ్యాచ్ M9 నుండి 10, గెల నిండే చివరి దశ కోసం అరటి తొక్కలు మరియు కాండంతో తయారు చేసిన ద్రావణం. "
            "కలిపే నిష్పత్తి: ఆకులపై స్ప్రే కోసం లీటరు శుభ్రమైన నీటికి 17.2 మిల్లీలీటర్లు, నేలలో పోయడానికి లీటరుకు 34.5 మిల్లీలీటర్లు కలపండి. "
            "స్ప్రే సమయం: ఆకులు కాలిపోకుండా ఉండటానికి ఉదయం 6 నుండి 9 గంటల మధ్య లేదా సాయంత్రం 4:30 తర్వాత స్ప్రే చేయండి. "
            "భద్రతా సూచన: ఇది పొటాషియం ప్రధానమైన చివరి దశ ద్రావణం, లేత మొక్కలకు అనువైనది కాదు. "
            "ఖచ్చితమైన పోషక విలువల కోసం ల్యాబ్ పరీక్ష చేయించండి. చెడు వాసన లేదా రంగు బూజు ఉన్న బ్యాచ్‌ను వాడవద్దు."
        ),
    },
}

REJECTED_SCRIPTS: dict[str, str] = {
    "en-IN": (
        "Safety alert! This batch is rejected and locked due to an auto-reject quality control tag, "
        "even if pH looks normal. Do not bottle and do not apply this batch to any crop."
    ),
    "te-IN": (
        "భద్రతా హెచ్చరిక! పిహెచ్ సాధారణంగా కనిపించినా, నాణ్యతా తనిఖీలో చెడు వాసన లేదా బూజు గుర్తించినందున ఈ బ్యాచ్ రద్దు చేయబడింది మరియు లాక్ చేయబడింది. "
        "దీనిని బాటిల్‌లో నింపవద్దు మరియు ఏ పంటకూ వాడవద్దు."
    ),
}

HOLD_SCRIPTS: dict[str, str] = {
    "en-IN": (
        "Notice: this batch is currently on hold pending review. Please wait for operator approval before bottling or applying."
    ),
    "te-IN": (
        "గమనిక: ఈ బ్యాచ్ ప్రస్తుతం సమీక్ష కోసం హోల్డ్‌లో ఉంది. బాటిలింగ్ చేయడానికి లేదా పంటకు వాడే ముందు నిర్వాహకుడి ఆమోదం కోసం వేచి ఉండండి."
    ),
}


def build_batch_audio_script(
    sample_id: str,
    lang: str = "en-IN",
    *,
    foliar_ml_per_l: float | None = None,
    drench_ml_per_l: float | None = None,
    tank_l: float | None = None,
    foliar_tank_ml: float | None = None,
    drench_tank_ml: float | None = None,
    crop: str | None = None,
    qc_status: str = "PENDING",
) -> str:
    """Return an offline pre-formatted Telugu or English spoken audio script."""
    lcode = "te-IN" if lang == "te-IN" else "en-IN"
    qc_up = str(qc_status or "PENDING").upper()
    if qc_up == "REJECTED":
        return REJECTED_SCRIPTS[lcode]
    if qc_up == "HOLD":
        return HOLD_SCRIPTS[lcode]

    # When Farmer View provides custom calculator numbers, weave them directly into the script
    if foliar_ml_per_l is not None and drench_ml_per_l is not None:
        batch_names = {
            "SAMPLE_01": ("Batch M1 to 3", "బ్యాచ్ M1 నుండి 3"),
            "SAMPLE_02": ("Batch M4 to 6", "బ్యాచ్ M4 నుండి 6"),
            "SAMPLE_03": ("Batch M7 to 8", "బ్యాచ్ M7 నుండి 8"),
            "SAMPLE_04": ("Batch M9 to 10", "బ్యాచ్ M9 నుండి 10"),
        }
        en_b, te_b = batch_names.get(sample_id, ("This batch", "ఈ బ్యాచ్"))
        crop_en = crop or "your crop"
        crop_te_map = {
            "Banana": "అరటి పంట",
            "Paddy": "వరి పంట",
            "Vegetables": "కూరగాయల పంట",
            "Chilli": "మిరప పంట",
            "Pulses": "పప్పుధాన్యాల పంట",
        }
        crop_te = crop_te_map.get(crop or "", "మీ పంట")

        safety_en = {
            "SAMPLE_01": "Pair with basal phosphorus at planting because soluble phosphorus is low.",
            "SAMPLE_02": "Balanced nitrogen and potassium support; confirm exact NPK via lab assay.",
            "SAMPLE_03": "Wood ash adds potassium and calcium with zero nitrogen and raises pH — avoid alkaline soils above pH 7.5.",
            "SAMPLE_04": "Potassium-dominant finishing feed — avoid using on young seedlings.",
        }.get(sample_id, "Always run a small leaf patch test before spraying the whole field.")

        safety_te = {
            "SAMPLE_01": "ఇందులో కరిగే భాస్వరం తక్కువగా ఉన్నందున, నాటే సమయంలో బేసల్ భాస్వరంతో కలిపి వాడండి.",
            "SAMPLE_02": "ఇది సమతుల్య నత్రజని మరియు పొటాషియం అందిస్తుంది. ఖచ్చితమైన ఎన్‌పికె కోసం ల్యాబ్ పరీక్ష చేయించండి.",
            "SAMPLE_03": "కర్ర బూడిద వల్ల పిహెచ్ పెరుగుతుంది మరియు నత్రజని సున్నా. పిహెచ్ 7.5 కంటే ఎక్కువ ఉన్న క్షార నేలల్లో వాడవద్దు.",
            "SAMPLE_04": "ఇది పొటాషియం ప్రధానమైన చివరి దశ ద్రావణం. లేత మొక్కలపై వాడవద్దు.",
        }.get(sample_id, "మొత్తం పొలానికి వాడే ముందు చిన్న భాగంపై పరీక్షించండి.")

        if lcode == "te-IN":
            tank_part = (
                f"{tank_l:g} లీటర్ల ట్యాంక్ కోసం ఆకుల స్ప్రేకు {foliar_tank_ml:g} మిల్లీలీటర్లు, నేలలో పోయడానికి {drench_tank_ml:g} మిల్లీలీటర్లు కలపండి. "
                if (tank_l and foliar_tank_ml and drench_tank_ml) else ""
            )
            return (
                f"{te_b}, {crop_te} కోసం సూచనలు. "
                f"కలిపే నిష్పత్తి: ఆకులపై స్ప్రే కోసం లీటరు నీటికి {foliar_ml_per_l:g} మిల్లీలీటర్లు, నేలలో పోయడానికి లీటరుకు {drench_ml_per_l:g} మిల్లీలీటర్లు. "
                f"{tank_part}"
                "స్ప్రే సమయం: ఉదయం 6 నుండి 9 గంటల మధ్య లేదా సాయంత్రం 4:30 తర్వాత మాత్రమే స్ప్రే చేయండి. మధ్యాహ్నం ఎండలో వాడవద్దు. "
                f"భద్రతా సూచన: {safety_te}"
            )
        tank_part_en = (
            f"For a {tank_l:g} liter tank, add {foliar_tank_ml:g} mL for foliar spray or {drench_tank_ml:g} mL for soil drench. "
            if (tank_l and foliar_tank_ml and drench_tank_ml) else ""
        )
        return (
            f"{en_b} guide for {crop_en}. "
            f"Mixing ratio: mix {foliar_ml_per_l:g} mL per liter of clean water for foliar spray, or {drench_ml_per_l:g} mL per liter for soil drench. "
            f"{tank_part_en}"
            "Spray timing: apply early morning between 6 and 9 AM, or late evening after 4:30 PM. Avoid midday heat. "
            f"Safety warning: {safety_en}"
        )

    return DEFAULT_SCRIPTS.get(sample_id, DEFAULT_SCRIPTS["SAMPLE_01"])[lcode]


def render_bilingual_audio_player(text: str, lang: str = "en-IN", *, height: int = 66) -> None:
    """Render an offline Play Audio / Stop bar selecting te-IN or en-IN TTS voice."""
    lcode = "te-IN" if lang == "te-IN" else "en-IN"
    play_lbl = "▶ ఆడియో ప్లే చేయండి (Play Audio)" if lcode == "te-IN" else "▶ Play Audio"
    stop_lbl = "⏹ ఆపు" if lcode == "te-IN" else "⏹ Stop"
    ready_lbl = (
        "ఆఫ్‌లైన్ తెలుగు వాయిస్ సిద్ధంగా ఉంది (LLM కీ అవసరం లేదు)."
        if lcode == "te-IN"
        else "Offline English (en-IN) voice ready — no LLM key needed."
    )
    js_text = json.dumps(text, ensure_ascii=False)
    js_lang = json.dumps(lcode)

    html_block = (
        '<!DOCTYPE html><html><body style="margin:0;padding:0;font-family:system-ui,-apple-system,sans-serif;background:transparent;">'
        '<div style="display:flex;align-items:center;gap:8px;padding:10px 12px;border-radius:12px;'
        'background:#EEF7EC;border:1px solid #C5DFBE;flex-wrap:wrap;">'
        f'<button id="pBtn" style="padding:8px 15px;border-radius:999px;border:none;background:#1B5E20;'
        f'color:#fff;font-weight:700;font-size:13px;cursor:pointer;white-space:nowrap;">{play_lbl}</button>'
        f'<button id="sBtn" style="padding:8px 12px;border-radius:999px;border:1px solid #C5DFBE;background:#fff;'
        f'color:#1B4332;font-weight:600;font-size:13px;cursor:pointer;">{stop_lbl}</button>'
        f'<span id="nEl" style="font-size:12px;color:#3E5B46;">{ready_lbl}</span>'
        '</div>'
        '<script>'
        f'const TEXT = {js_text};'
        f'const LANG = {js_lang};'
        'const nEl = document.getElementById("nEl");'
        'function pickVoice(targetLang) {'
        '  const vs = window.speechSynthesis ? window.speechSynthesis.getVoices() : [];'
        '  const prefix = targetLang.split("-")[0].toLowerCase();'
        '  return vs.find(v => v.lang && v.lang.toLowerCase() === targetLang.toLowerCase())'
        '      || vs.find(v => v.lang && v.lang.toLowerCase().startsWith(prefix))'
        '      || null;'
        '}'
        'document.getElementById("pBtn").onclick = () => {'
        '  if (!("speechSynthesis" in window)) { nEl.textContent = "Speech synthesis unavailable in this browser."; return; }'
        '  window.speechSynthesis.cancel();'
        '  const u = new SpeechSynthesisUtterance(TEXT);'
        '  u.lang = LANG;'
        '  u.rate = LANG === "te-IN" ? 0.95 : 1.0;'
        '  const v = pickVoice(LANG);'
        '  if (v) u.voice = v;'
        '  u.onstart = () => { nEl.textContent = LANG === "te-IN" ? "తెలుగులో చదువుతోంది…" : "Playing audio (" + LANG + ")…"; };'
        '  u.onend = () => { nEl.textContent = LANG === "te-IN" ? "పూర్తయింది." : "Finished playing."; };'
        '  u.onerror = () => { nEl.textContent = "Audio blocked in this preview — read the script below or open in Chrome/Edge on localhost."; };'
        '  window.speechSynthesis.speak(u);'
        '};'
        'document.getElementById("sBtn").onclick = () => {'
        '  if ("speechSynthesis" in window) window.speechSynthesis.cancel();'
        '  nEl.textContent = LANG === "te-IN" ? "ఆపబడింది." : "Stopped.";'
        '};'
        '</script></body></html>'
    )
    components.html(html_block, height=height)
