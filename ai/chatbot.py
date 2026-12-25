"""Banana Bio-Fertilizer AI Assistant — Chatbot Engine.

Features:
  - Configurable LLM provider via environment variables (.env):
      openai | gemini | anthropic | ollama | custom | none
  - Never hardcodes API keys.
  - Injects live SQLite project data (samples, ingredients, batches, readings,
    observations, rule-based trends) into every prompt.
  - Explicitly labels DEMO vs ESP32 vs manual readings.
  - Never fabricates readings, NPK percentages, or safety/maturity verdicts.
  - Provides a smart, data-grounded rule-based fallback if no LLM is configured
    or if the API call fails.
"""

from __future__ import annotations

import os
import re
from typing import Any

import httpx
import pandas as pd
from dotenv import load_dotenv

from pathlib import Path

from ai.analysis import analyze_sample
from ai.knowledge import lookup_general_knowledge, match_extended_qa
from ai.rag import answer_from_agri_rag, format_rag_prompt_block, retrieve_agri_context
from database.db import (
    get_all_samples,
    get_batches,
    get_ingredients,
    get_observations_df,
    get_sensor_readings_df,
    get_settings,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"
load_dotenv(ENV_PATH)

PROJECT_NAME = "Banana Bio-Fertilizer AI Assistant"


def get_llm_config() -> dict[str, str]:
    """Read current LLM configuration dynamically from environment variables / .env."""
    load_dotenv(ENV_PATH, override=False)
    return {
        "provider": os.getenv("LLM_PROVIDER", "none").strip().lower(),
        "model": os.getenv("LLM_MODEL", "").strip(),
        "api_key": os.getenv("LLM_API_KEY", "").strip(),
        "base_url": os.getenv("LLM_BASE_URL", "").strip(),
    }


def save_llm_config(provider: str, model: str, api_key: str, base_url: str = "") -> None:
    """Persist LLM configuration to .env (never hardcoded in source) and apply immediately."""
    from dotenv import set_key

    if not ENV_PATH.exists():
        ENV_PATH.write_text("", encoding="utf-8")
    p = provider.strip().lower() or "none"
    m = model.strip()
    b = base_url.strip()
    set_key(str(ENV_PATH), "LLM_PROVIDER", p)
    set_key(str(ENV_PATH), "LLM_MODEL", m)
    set_key(str(ENV_PATH), "LLM_BASE_URL", b)
    os.environ["LLM_PROVIDER"] = p
    os.environ["LLM_MODEL"] = m
    os.environ["LLM_BASE_URL"] = b
    # Keep existing key if user leaves masked password box blank while editing model/provider
    if api_key.strip():
        set_key(str(ENV_PATH), "LLM_API_KEY", api_key.strip())
        os.environ["LLM_API_KEY"] = api_key.strip()
    elif p == "none":
        set_key(str(ENV_PATH), "LLM_API_KEY", "")
        os.environ["LLM_API_KEY"] = ""


def _build_project_context(include_demo: bool = True) -> dict[str, Any]:
    """Collect live database state for grounding chatbot and voice assistant replies."""
    samples = get_all_samples()
    settings = get_settings()
    df_all = get_sensor_readings_df(include_demo=include_demo)
    obs_df = get_observations_df(include_demo=include_demo)
    batches = get_batches(include_demo=include_demo)

    sample_summaries: list[dict[str, Any]] = []
    for s in samples:
        sid = s["sample_id"]
        sub_df = df_all[df_all["sample_id"] == sid] if not df_all.empty else pd.DataFrame()
        analysis = analyze_sample(s, sub_df, settings)
        ings = get_ingredients(sid)
        s_batches = [b for b in batches if b["sample_id"] == sid]
        s_obs = obs_df[obs_df["sample_id"] == sid].head(3).to_dict(orient="records") if not obs_df.empty else []
        sample_summaries.append({
            "sample": s,
            "ingredients": ings,
            "latest_batch": s_batches[0] if s_batches else None,
            "analysis": analysis,
            "recent_observations": s_obs,
        })

    return {
        "samples": sample_summaries,
        "df_all": df_all,
        "obs_df": obs_df,
        "batches": batches,
        "settings": settings,
        "include_demo": include_demo,
    }


def _format_context_text(ctx: dict[str, Any]) -> str:
    """Format live project data as concise text for LLM system prompt grounding."""
    lines = [
        f"You are '{PROJECT_NAME}', a scientific, helpful assistant for monitoring experimental liquid bio-fertilizer fermentation made from banana agricultural waste.",
        "STRICT RULES:",
        "1. Only cite numbers present in the STORED PROJECT DATA below. NEVER fabricate sensor readings, NPK percentages, commercial bag ratios (like 19-19-19), lab tests, or maturity status.",
        "2. Always clearly mention when a reading is labelled [DEMO] versus real [ESP32] or [MANUAL].",
        "3. Never claim a fertilizer is 'ready', 'safe', or 'NPK-verified' based solely on pH, TDS/EC, or fermentation days. Describe profiles honestly as N/K-leaning with low soluble P until lab assay values are entered.",
        "4. Key domain rules: The process uses submerged aqueous fermentation (chopped banana residues fully submerged in water with dissolved jaggery), NOT osmosis or dry osmotic sap extraction. Jaggery is microbial carbon fuel for LAB in the water medium and supports a natural pH drop (~3.8–5.0) — NOT an NPK source. Wood ash supplies K and Ca with zero N and raises pH (must stay within safe pH bounds). Thin white flat Kahm yeast film should be skimmed and solids kept submerged; fuzzy colored mold (green/black/blue) auto-rejects and locks bottling.",
        "5. Distinguish crop growth stage (Months 1–3, 4–6, 7–8, 9–10) from fermentation duration (12–15 days).",
        "6. If data is missing for a sample or metric, clearly state that it is unavailable.",
        "7. ANTI-HALLUCINATION PROTOCOL: Prefer facts directly supported by the STORED PROJECT DATA and VERIFIED AGRICULTURE KNOWLEDGE BASE below. When referencing a retrieved document, mention its source tag (e.g., [banana_agronomy.md]). If a question asks for an unverified numeric dosage, pesticide rate, lab assay value, yield guarantee, or fact you are not sure about, state honestly: 'I do not have verified data for that — please confirm with a soil/lab test or local KVK / Agricultural Officer.' NEVER guess or invent numbers.",
        "8. Keep answers clear, concise, and suitable for spoken read-back if asked via Voice Assistant.",
        "",
        "=== STORED PROJECT DATA ===",
    ]

    for entry in ctx["samples"]:
        s = entry["sample"]
        a = entry["analysis"]
        lines.append(f"\n[{s['sample_id']}] {s['name']} | Target Crop Stage: {s['crop_growth_stage']} | Target Vol: {s['target_volume_ml']} mL")
        lines.append(f"  Purpose: {s['purpose']}")
        ing_txt = ", ".join(
            f"{i['ingredient_name']}: {i['quantity'] if i['quantity'] is not None else 'as recorded'} {i['unit']}"
            + (" (optional)" if i["is_optional"] else "")
            for i in entry["ingredients"]
        )
        lines.append(f"  Ingredients: {ing_txt}")
        b = entry["latest_batch"]
        if b:
            btag = " [DEMO BATCH]" if b.get("is_demo") else ""
            qc_st = b.get("qc_status") or "PENDING"
            lock_txt = "BOTTLING LOCKED" if (b.get("bottling_locked") or qc_st == "REJECTED") else "not locked"
            lines.append(
                f"  Latest Batch: {b['batch_id']}{btag} | Prep: {b['preparation_date']} | Start: {b['fermentation_start_date']} | "
                f"Status: {b['status']} | QC: {qc_st} ({lock_txt}) | Planned Days: {b['planned_fermentation_days']} | Actual Days: {b['actual_fermentation_days'] or 'ongoing'} | "
                f"Water: {b['water_volume_ml'] or 'unrecorded'} mL"
            )
            if b.get("qc_reason"):
                lines.append(f"  QC Lock Reason: {b['qc_reason']}")
        if not a["has_data"]:
            lines.append("  Sensor Readings: NONE RECORDED")
        else:
            m = a["metrics"]
            tag = "[DEMO ONLY]" if a["demo_only"] else f"Sources: {a['sources']}"
            lines.append(f"  Sensor Readings ({a['reading_count']} rows, {tag}):")
            lines.append(
                f"    pH: latest={m['ph']['latest']}, min={m['ph']['min']}, max={m['ph']['max']}, delta={m['ph']['delta']} | "
                f"TDS(ppm): latest={m['tds']['latest']}, delta={m['tds']['delta']} | EC(mS/cm): latest={m['ec']['latest']}"
            )
            if a["observations"]:
                lines.append("  Rule-based trends: " + " ".join(a["observations"]))
        if entry["recent_observations"]:
            obs_str = "; ".join(
                f"{o['observed_at'][:10]} qc={o.get('qc_result','PENDING')} tags='{o.get('qc_tags') or o.get('odour','')}' gas='{o['gas_activity']}'"
                for o in entry["recent_observations"]
            )
            lines.append(f"  Recent manual/demo QC logs: {obs_str}")

    return "\n".join(lines)


def _call_llm(user_message: str, system_prompt: str, history: list[dict[str, str]] | None = None) -> tuple[str | None, str]:
    """Attempt a live LLM call using configured environment variables."""
    cfg = get_llm_config()
    provider = cfg["provider"]
    model = cfg["model"]
    api_key = cfg["api_key"]
    base_url = cfg["base_url"]

    if provider in ("", "none", "fallback", "rule-based"):
        return None, "rule-based"

    msgs: list[dict[str, str]] = []
    if history:
        for h in history[-6:]:
            if h.get("role") in ("user", "assistant") and h.get("content"):
                msgs.append({"role": h["role"], "content": h["content"]})
    msgs.append({"role": "user", "content": user_message})

    try:
        with httpx.Client(timeout=25.0) as client:
            if provider in ("openai", "groq", "ollama", "custom"):
                default_endpoints = {
                    "ollama": "http://localhost:11434/v1",
                    "groq": "https://api.groq.com/openai/v1",
                    "openai": "https://api.openai.com/v1",
                }
                default_models = {
                    "ollama": "llama3.2",
                    "groq": "llama-3.3-70b-versatile",
                    "openai": "gpt-4o-mini",
                    "custom": "gpt-4o-mini",
                }
                endpoint = (base_url.rstrip("/") if base_url else default_endpoints.get(provider, "https://api.openai.com/v1")) + "/chat/completions"
                if provider in ("openai", "groq", "custom") and not api_key:
                    return None, "rule-based (missing LLM_API_KEY)"
                headers = {"Content-Type": "application/json"}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
                payload = {
                    "model": model or default_models.get(provider, "gpt-4o-mini"),
                    "messages": [{"role": "system", "content": system_prompt}] + msgs,
                    "temperature": 0.1,
                }
                resp = client.post(endpoint, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"].strip(), f"{provider}:{payload['model']}"

            if provider == "gemini":
                if not api_key:
                    return None, "rule-based (missing LLM_API_KEY)"
                gem_model = model or "gemini-2.0-flash"
                endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{gem_model}:generateContent"
                contents = [
                    {
                        "role": "model" if m["role"] == "assistant" else "user",
                        "parts": [{"text": m["content"]}],
                    }
                    for m in msgs
                ]
                payload = {
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                    "generationConfig": {"temperature": 0.1},
                }
                resp = client.post(endpoint, params={"key": api_key}, json=payload)
                resp.raise_for_status()
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                return text, f"gemini:{gem_model}"

            if provider == "anthropic":
                if not api_key:
                    return None, "rule-based (missing LLM_API_KEY)"
                ant_model = model or "claude-3-5-haiku-latest"
                endpoint = "https://api.anthropic.com/v1/messages"
                headers = {
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                }
                payload = {
                    "model": ant_model,
                    "max_tokens": 700,
                    "temperature": 0.1,
                    "system": system_prompt,
                    "messages": msgs,
                }
                resp = client.post(endpoint, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                text = data["content"][0]["text"].strip()
                return text, f"anthropic:{ant_model}"

    except Exception as exc:
        return None, f"rule-based (LLM error: {type(exc).__name__})"

    return None, "rule-based"


# ---------------------------------------------------------------------------
# Rule-Based Fallback (Grounded in live SQLite data)
# ---------------------------------------------------------------------------

def _fmt_sample_report(entry: dict[str, Any]) -> str:
    s = entry["sample"]
    a = entry["analysis"]
    b = entry["latest_batch"]
    lines = [f"**{s['name']}** (`{s['sample_id']}`) — Target Crop Stage: *{s['crop_growth_stage']}* | Fermentation Duration target: *12–15 days* (separate from crop stage)."]
    if b:
        btag = " [DEMO]" if b.get("is_demo") else ""
        qc_st = b.get("qc_status") or "PENDING"
        b_locked = bool(b.get("bottling_locked") or qc_st == "REJECTED")
        qc_note = f"⛔ `qc_status = REJECTED` (BOTTLING LOCKED — {b.get('qc_reason') or 'Auto-Reject tag logged'})" if b_locked else f"QC: `{qc_st}`"
        lines.append(
            f"- Batch `{b['batch_id']}`{btag} | Status: `{b['status']}` | {qc_note} | "
            f"Started: {b['fermentation_start_date']} | Planned jar duration: {b['planned_fermentation_days']} days."
        )
    if not a["has_data"]:
        lines.append("- Sensor readings: **No readings recorded yet.** Add manual readings or connect an ESP32 node.")
        return "\n".join(lines)

    m = a["metrics"]
    tag = " *(DEMO data — not real ESP32 hardware)*" if a["demo_only"] else f" *(sources: {a['sources']})*"
    ph_txt = f"{m['ph']['latest']:.2f} (Δ {m['ph']['delta']:+.2f})" if m["ph"]["latest"] is not None else "unavailable"
    tds_txt = f"{m['tds']['latest']:.0f} ppm (Δ {m['tds']['delta']:+.0f} ppm)" if m["tds"]["latest"] is not None else "unavailable"
    lines.append(f"- Latest readings{tag}: **pH** {ph_txt}, **TDS** {tds_txt}.")
    if a["observations"]:
        lines.append(f"- Observation: {a['observations'][0]}")
    if entry["recent_observations"]:
        ro = entry["recent_observations"][0]
        raw_tags = ro.get("qc_tags") or ""
        tags_txt = raw_tags if raw_tags else f"odour: {ro.get('odour') or '—'}"
        lines.append(f"- Latest QC log ({ro['observed_at'][:10]}): `{ro.get('qc_result', 'PENDING')}` | {tags_txt} | gas *{ro['gas_activity']}*.")
    lines.append("- Note: These measurements track fermentation behaviour only; lab testing is required to verify NPK or maturity.")
    return "\n".join(lines)


def _rule_based_answer(question: str, ctx: dict[str, Any], out_sources: list[str] | None = None) -> str:
    q = question.lower().strip()
    samples = ctx["samples"]
    by_id = {e["sample"]["sample_id"]: e for e in samples}

    # Greetings
    if re.fullmatch(r"(hi|hello|hey|good morning|good afternoon|good evening|hello assistant|hi assistant)[!. ]*", q):
        return (
            "Hello! Welcome to your Banana Bio-Fertilizer Monitoring System. "
            "I can check the four experimental samples, compare pH and TDS readings, "
            "or explain fermentation concepts. How can I help you?"
        )

    # Judge-question core domain rules (checked early so generic words like 'safe' or 'npk' don't shadow them)
    if "jaggery" in q:
        return (
            "**Jaggery role** (10 g per experimental batch):\n"
            "- **Microbial carbon fuel** for Lactic Acid Bacteria (LAB) in our **submerged aqueous fermentation** medium (not osmosis).\n"
            "- Dissolves in the water alongside fully submerged chopped banana residues, supporting microbial breakdown and release of soluble nutrients into the liquid.\n"
            "- Supports a **natural pH drop (~3.8–5.0)** as organic acids form.\n"
            "- It is **not an NPK source**."
        )
    if any(w in q for w in ["osmosis", "osmotic", "submerged aqueous", "aqueous fermentation", "submerged fermentation"]):
        return (
            "**Fermentation process update — Submerged Aqueous Fermentation:**\n"
            "- This project uses **submerged aqueous fermentation**, **not** osmosis or dry osmotic sap extraction.\n"
            "- Chopped banana residues are kept **fully submerged in water** with dissolved **jaggery** (targeting 500 mL final batch volume).\n"
            "- **Lactic Acid Bacteria (LAB)** and native microbes ferment the dissolved sugars in the aqueous liquid, releasing organic acids that naturally lower pH (~3.8–5.0) while helping suppress spoilage microbes over **12–15 days**."
        )
    if "wood ash" in q or re.search(r"\bash\b", q):
        return (
            "**Wood ash role** (measured 5 g in **Batch M7–8 – Shooting / Flowering**):\n"
            "- Supplies **K and Ca with zero N (0 N)**.\n"
            "- **Raises pH** because it is alkaline — measure carefully so pH **stays within safe bounds**."
        )
    if any(w in q for w in ["kahm", "white layer", "white film", "surface layer", "surface film", "mold", "mould", "fungus"]) or re.search(r"\bfilm\b", q):
        return (
            "**White surface layer (Kahm yeast) vs. fuzzy mold:**\n"
            "- **Thin White Kahm Film (Kahm yeast):** A flat, dryish white surface film from aerobic yeasts (**Safe / Active** QC tag). **Skim it off** and **keep solids submerged** under the liquid level.\n"
            "- **Fuzzy Colored Mold (Green/Black/Blue):** Raised, fuzzy colored growth (**Auto-Reject** QC tag) — immediately sets **`qc_status = REJECTED`** and **locks bottling even if pH looks normal**."
        )
    if any(k in q for k in ["npk", "n-p-k", "19-19-19", "bag ratio", "fertilizer ratio", "exact nitrogen", "exact potassium", "exact phosphorus", "soluble p", "lab assay", "lab result"]):
        return (
            "**NPK honesty:** Until **lab assay values** are entered, these experimental formulations are reported honestly as "
            "**N/K-leaning, low soluble P** — **never** output fabricated commercial bag ratios like **19-19-19** or exact NPK percentages "
            "from pH, TDS/EC, or fermentation duration alone.\n"
            "- **Batch M1–3:** N- & K-leaning, low soluble P (pair with basal P at planting).\n"
            "- **Batch M4–6:** Balanced N + K vegetative boost.\n"
            "- **Batch M7–8:** K + Ca boost (wood ash adds K & Ca with 0 N and raises pH).\n"
            "- **Batch M9–10:** Potassium-dominant finishing feed."
        )
    # Readiness / safety queries (word boundary so 'safely' in storage questions still hits AgriRAG)
    if re.search(r"\b(ready|safe|mature|harvest)\b", q):
        return (
            "I cannot declare any sample ready or safe for field application based solely on pH, TDS/EC, or fermentation duration. "
            "Check structured **QC tags** first (any Auto-Reject tag locks bottling), and confirm nutrient composition and safety with laboratory testing."
        )

    # Project purpose
    if any(k in q for k in ["purpose of this project", "about this project", "what is this project", "project overview"]):
        return (
            "The **Banana Bio-Fertilizer AI Assistant** investigates liquid fermentation of banana agricultural waste "
            "(leaves, pseudostem, male flower buds, bunch stalks, and peels) across four experimental formulations "
            "targeting different banana crop growth stages (1–3, 4–6, 7–8, and 9–10 months). "
            "It combines an interactive dashboard, SQLite logging, ESP32 REST sensor ingestion (pH, DS18B20 temperature, TDS/EC), "
            "rule-based analytics, voice interaction, and downloadable reports."
        )

    # Compare all four samples
    if any(k in q for k in ["compare", "all four", "all samples", "overview of samples", "summary"]):
        parts = ["Here is a live summary of all four experimental formulations based on stored data:"]
        for entry in samples:
            parts.append(_fmt_sample_report(entry))
        return "\n\n".join(parts)

    # Lowest / highest pH, temp, TDS
    for metric_key, metric_label, unit in [
        ("ph", "pH", ""),
        ("temperature", "temperature", " °C"),
        ("tds", "TDS", " ppm"),
    ]:
        if metric_key in q or (metric_key == "temperature" and "temp" in q):
            if any(w in q for w in ["lowest", "minimum", "min ", "least", "acidic"]):
                candidates = [
                    (e["sample"]["sample_id"], e["sample"]["short_name"], e["analysis"]["metrics"][metric_key]["latest"], e["analysis"]["demo_only"])
                    for e in samples
                    if e["analysis"]["has_data"] and e["analysis"]["metrics"][metric_key]["latest"] is not None
                ]
                if not candidates:
                    return f"No {metric_label} readings are currently available in the database."
                best = min(candidates, key=lambda x: x[2])
                tag = " [DEMO data]" if best[3] else ""
                return f"**{best[0]} ({best[1]})** currently has the lowest latest {metric_label}: **{best[2]:.2f}{unit}**{tag}."
            if any(w in q for w in ["highest", "maximum", "max ", "most", "alkaline"]):
                candidates = [
                    (e["sample"]["sample_id"], e["sample"]["short_name"], e["analysis"]["metrics"][metric_key]["latest"], e["analysis"]["demo_only"])
                    for e in samples
                    if e["analysis"]["has_data"] and e["analysis"]["metrics"][metric_key]["latest"] is not None
                ]
                if not candidates:
                    return f"No {metric_label} readings are currently available in the database."
                best = max(candidates, key=lambda x: x[2])
                tag = " [DEMO data]" if best[3] else ""
                return f"**{best[0]} ({best[1]})** currently has the highest latest {metric_label}: **{best[2]:.2f}{unit}**{tag}."

    # Specific batch mentioned (Batch M1–3, M4–6, M7–8, M9–10 OR Sample 1..4 alias)
    sid = None
    if re.search(r"(?:batch\s*)?m[\s_-]*1[\s–-]*3\b", q):
        sid = "SAMPLE_01"
    elif re.search(r"(?:batch\s*)?m[\s_-]*4[\s–-]*6\b", q):
        sid = "SAMPLE_02"
    elif re.search(r"(?:batch\s*)?m[\s_-]*7[\s–-]*8\b", q):
        sid = "SAMPLE_03"
    elif re.search(r"(?:batch\s*)?m[\s_-]*9[\s–-]*10\b", q):
        sid = "SAMPLE_04"
    else:
        sample_match = re.search(r"sample[\s_-]*0?([1-4])", q)
        if sample_match:
            sid = f"SAMPLE_0{sample_match.group(1)}"

    if sid:
        entry = by_id.get(sid)
        if entry:
            if "ingredient" in q or "recipe" in q or "contain" in q:
                ings = "\n".join(
                    f"- {i['ingredient_name']}: {i['quantity'] if i['quantity'] is not None else 'as recorded'} {i['unit']}"
                    + (" *(optional)*" if i["is_optional"] else "")
                    for i in entry["ingredients"]
                )
                return f"**{entry['sample']['name']}** experimental ingredients:\n{ings}\n\n*Note: Experimental recipe targeting 500 mL final batch volume; exact NPK requires lab testing.*"
            return _fmt_sample_report(entry)

    # Conceptual Q&A
    if "pseudostem" in q:
        return (
            "**Banana pseudostem** is a moisture-rich agricultural residue providing organic biomass, water-soluble "
            "minerals, and substrate across all four batches (Batch M1–3: 25 g, M4–6: 50 g, M7–8: 80 g, M9–10: 75 g)."
        )
    if "banana peel" in q or "peels" in q:
        return (
            "**Banana peels** (40 g in **Batch M9–10 – Bunch Filling**) form the potassium-dominant finishing feed alongside "
            "banana pseudostem and jaggery. Record whether ripe or green peels were used."
        )
    if any(w in q for w in ["drumstick", "moringa"]):
        return (
            "**Drumstick (moringa) leaves** (15 g in **Batch M1–3 – Establishment / Vegetative**) support the N- & K-leaning "
            "establishment feed. This formulation is low in soluble P — pair with basal P at planting."
        )
    if "tds" in q or "ec " in q or "electrical conductivity" in q:
        return (
            "**Increasing TDS/EC** indicates a higher concentration of dissolved conductive ions and salts entering the liquid "
            "solution as organic materials break down. **Important:** TDS/EC is *not* an exact NPK measurement — it cannot tell "
            "you how much nitrogen, phosphorus, or potassium is present individually."
        )
    if "ph" in q and any(w in q for w in ["change", "drop", "rise", "why", "reason"]):
        return (
            "Possible reasons for **pH changes** during bio-fertilizer fermentation include:\n"
            "- **pH decreasing:** Microbial conversion of sugars (e.g., jaggery) into organic acids (lactic/acetic acids).\n"
            "- **pH increasing:** Alkaline ingredients (like measured wood ash in **Batch M7–8**), buffering interactions, ammonia formation, or sensor drift.\n"
            "- Always check probe calibration against pH 4.01 and 6.86/7.00 buffers if a sudden jump appears."
        )
    if any(w in q for w in ["qc tag", "auto-reject", "auto reject", "bottling lock", "sulfur", "ammonia", "butyric"]):
        return (
            "Structured **QC Tags** on the **Sample Monitoring** page link directly to batch status:\n"
            "- **Safe / Active Tags:** Sweet/Yeasty (Days 1–4), Tangy/Pickled/LAB (Days 5–10), Earthy/Mature (Days 11–15), Thin White Kahm Film (Skimmed & Submerged).\n"
            "- **Auto-Reject Tags:** Rotten Egg / Sulfur, Sharp Ammonia, Sewage / Butyric, Fuzzy Colored Mold (Green/Black/Blue).\n"
            "- **Rule:** Selecting **any Auto-Reject Tag** sets **`qc_status = REJECTED`** and **locks bottling even if pH looks normal**."
        )
    if "observation" in q or "record today" in q or "what should i log" in q:
        return (
            "Useful daily logs on the **Sample Monitoring** page:\n"
            "1. Sensor values: pH and TDS (ppm) / EC (mS/cm) — plus whether source is ESP32 or manual.\n"
            "2. **Structured QC Tags** — pick **Safe / Active Tags** (Sweet/Yeasty, Tangy/Pickled/LAB, Earthy/Mature, Thin White Kahm Film) or **Auto-Reject Tags** (Rotten Egg / Sulfur, Sharp Ammonia, Sewage / Butyric, Fuzzy Colored Mold).\n"
            "3. **Gas / foam activity** (None, Low, Moderate, Vigorous) and any optional notes."
        )
    if any(w in q for w in ["foul", "bad smell", "rotten", "stink", "unpleasant"]):
        return (
            "Log the matching **Auto-Reject Tag** (*Rotten Egg / Sulfur*, *Sharp Ammonia*, or *Sewage / Butyric*) immediately on **Sample Monitoring**. "
            "That sets **`qc_status = REJECTED`** and **locks bottling even if pH looks normal**. Avoid inhaling vapours closely."
        )
    if any(w in q for w in ["no bubble", "not bubbling", "no gas", "slow ferment"]):
        return (
            "**Little or no bubbling** can happen if ambient conditions are cool, sugars (jaggery) are depleted or unevenly mixed, "
            "the microbial activity is slow to establish, or the vessel lid is leaking gas. Log QC tags alongside gas activity over several days."
        )
    if "calibrat" in q:
        return (
            "Basic sensor calibration reminders:\n"
            "- **pH probe:** Rinse with distilled water and calibrate with **pH 6.86/7.00** and **pH 4.01** buffers; update `PH_SLOPE` and `PH_OFFSET` in `config.h`.\n"
            "- **TDS/EC probe:** Check against a known standard (e.g., `1413 µS/cm` ≈ 707 ppm at 0.5 factor) and adjust `TDS_CAL_FACTOR`."
        )
    if "crop" in q and ("stage" in q or "duration" in q or "different" in q or "difference" in q):
        return (
            "**Target Crop Stage** (Months 1–3, Months 4–6, Months 7–8, Months 9–10) describes the *plant age* each batch "
            "is intended for — it is completely separate from **Fermentation Duration (12–15 days)**, which is the "
            "actual number of days the liquid batch ferments in its container."
        )
    if any(w in q for w in ["bunch stalk", "stalk"]):
        return (
            "**Banana bunch stalks** (30 g in **Batch M7–8 – Shooting / Flowering**) are fibrous crop residues paired with "
            "pseudostem and measured wood ash for a K + Ca boost."
        )
    if any(w in q for w in ["banana leaf", "banana leaves", "green leaves"]):
        return (
            "**Banana leaves** (75 g in **Batch M1–3**, 50 g in **Batch M4–6**) provide fresh organic biomass for the "
            "establishment and active vegetative formulations."
        )

    # 1. Verified local Agriculture RAG (cited, anti-hallucination threshold gate)
    rag_hit = answer_from_agri_rag(question)
    if rag_hit:
        if out_sources is not None:
            out_sources.extend(rag_hit["sources"])
        return rag_hit["answer"]

    # 2. Extended hardware, QR, relay, dilution & Telugu Q&A bank
    ext_ans = match_extended_qa(question)
    if ext_ans:
        if out_sources is not None:
            out_sources.append("ai/knowledge.py (verified project rules)")
        return ext_ans

    # 3. Open-ended general knowledge fallback (free no-key Wikipedia summary, clearly attributed)
    wiki_ans = lookup_general_knowledge(question)
    if wiki_ans:
        if out_sources is not None:
            out_sources.append("Wikipedia summary (external reference)")
        return wiki_ans

    # 4. Strict anti-hallucination refusal when no verified source meets confidence threshold
    present = sum(1 for e in samples if e["analysis"]["has_data"])
    return (
        "I do **not** have verified project or agriculture knowledge base data for that exact question, "
        "so I will **not guess** or fabricate an answer.\n\n"
        f"- **Checked:** Live SQLite data ({present}/4 batches) + verified **Agriculture RAG** corpus.\n"
        "- **To add domain facts:** Upload `.md`/`.txt` notes (e.g., ICAR/KVK bulletins) in **AI Assistant → Verified Agriculture Knowledge Base**.\n"
        "- **To enable a pre-trained AI model:** Open **Settings → Connect AI / LLM** and pick **Gemini (`gemini-2.0-flash`)**, **Groq (`llama-3.3-70b-versatile`)**, or local **Ollama** — it will stay grounded in your RAG corpus at `temperature = 0.1`."
    )


def ask_assistant(
    question: str,
    include_demo: bool = True,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Answer via pre-trained LLM grounded in live SQLite + Agriculture RAG (low-hallucination)."""
    ctx = _build_project_context(include_demo=include_demo)
    rag_chunks = retrieve_agri_context(question, top_k=4)
    rag_block = format_rag_prompt_block(rag_chunks)
    system_prompt = _format_context_text(ctx) + "\n\n" + rag_block

    llm_reply, provider_used = _call_llm(question, system_prompt, history=history)
    if llm_reply:
        return {
            "answer": llm_reply,
            "provider_used": f"{provider_used} + AgriRAG",
            "used_llm": True,
            "sources": [c["citation"] for c in rag_chunks],
        }

    sources: list[str] = []
    fallback = _rule_based_answer(question, ctx, out_sources=sources)
    label = f"{provider_used} + AgriRAG" if any(".md" in s or ".txt" in s for s in sources) else provider_used
    return {
        "answer": fallback,
        "provider_used": label,
        "used_llm": False,
        "sources": sources,
    }
