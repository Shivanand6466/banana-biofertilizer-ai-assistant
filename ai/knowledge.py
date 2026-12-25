"""Extended domain Q&A bank + no-key Wikipedia fallback for open-ended questions.

Never overrides SQLite sensor data, NPK honesty rules, or QC safety locks.
General-knowledge web results are always clearly labelled as Wikipedia summaries.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

# Each entry: (keywords_tuple, response_text)
EXTENDED_QA: list[tuple[tuple[str, ...], str]] = [
    (
        ("team", "who built", "who made", "creator", "author", "aitam", "quad core", "banana2bio"),
        "**Banana2Bio IoT** (*IoT-Enabled Decentralized Banana Bio-Fertilizer & Quality Platform*) was built by **Team Quad Core, AITAM** "
        "to convert local banana agricultural waste into monitored, traceable liquid bio-fertilizer batches at village scale.",
    ),
    (
        ("cost", "price", "economic", "transport", "interstate", "village", "decentralized", "why local", "water weight"),
        "The system runs on **decentralized local village units** because local banana waste within **5–25 km** costs **₹0–₹0.50/kg**, "
        "whereas interstate transport adds **₹2–₹9/kg** mainly to haul **~85–90% water weight**. Processing near farms cuts cost and spoilage.",
    ),
    (
        ("gpio 17", "dilution pump", "water pump", "pump"),
        "**Water Dilution Pump (`GPIO 17`)** automatically turns **ON** if TDS/EC exceeds the safe upper limit (default `2500 ppm` in Settings) "
        "and returns to **OFF / Standby** when within limit. You can test it safely without liquid on **ESP32 Sensor Monitoring**.",
    ),
    (
        ("gpio 18", "solenoid", "valve", "bottling valve", "relay", "safety lock"),
        "**Bottling Solenoid Valve (`GPIO 18`)** is wired fail-safe (**Normally Closed**) and automatically stays **LOCKED (RED)** if **pH is out of range**, "
        "**TDS is out of range**, or **`qc_status` is `HOLD` / `REJECTED`**. It unlocks **READY TO BOTTLE (GREEN)** only when all three checks pass.",
    ),
    (
        ("qr", "sticker", "bottle label", "barcode", "scan", "farmer view"),
        "Once a batch reaches **`APPROVED`**, **Sample Monitoring** and **Reports → Bottle QR Labels** generate a downloadable PNG & printable HTML "
        "**QR Sticker Card** encoding `http://<your-host>/?batch=<Batch ID>`. Scanning it opens a clean mobile-friendly **Farmer Verification & Dilution View** "
        "with operator controls hidden.",
    ),
    (
        ("dilut", "dosage", "dose", "how much", "ml per liter", "spray ratio", "tank volume", "foliar", "soil drench"),
        "Use the **Smart Dilution & Dosage Calculator** (by opening a bottle QR link `?batch=<ID>`): it computes **mL/L** and **total mL per tank** "
        "for both **Foliar Spray** and **Soil Drench** across **Banana, Paddy, Vegetables, Chilli, and Pulses**, adjusts down by 25% when TDS > 1500 ppm, "
        "and flags soil/stage incompatibilities (e.g., alkaline soil + high-ash `M7–8`, basal P reminder for `M1–3`).",
    ),
    (
        ("spray time", "when to spray", "should i spray", "spray foliar", "timing", "morning", "evening", "best time", "what time"),
        "Apply foliar sprays **early morning (6–9 AM)** or **late evening (after 4:30 PM)**. Avoid spraying during strong midday sunlight "
        "or directly onto open blossoms to reduce evaporation and leaf scorch.",
    ),
    (
        ("lab ion", "assay", "nitrate", "ammonium", "chloride", "sodium", "pending lab", "mg/l"),
        "The optional **Lab Ion Verification (Future / Verified Assay)** table in **Sample Management** and **AI Analytics** tracks "
        "**Nitrate/Ammonium N, Soluble P, Potassium K⁺, Sodium Na⁺, and Chloride Cl⁻ (mg/L)**. Every batch stays **`Pending Lab Assay`** by default "
        "until real laboratory results are entered — showing how bulk TDS/EC upgrades to ion-specific verification.",
    ),
    (
        ("telugu", "language", "te-in", "en-in", "translate", "భాష"),
        "Both the **Voice Assistant** page and the **Farmer QR Scan** page include a **`🌐 Language / భాష`** switcher for **English (`en-IN`)** "
        "and **తెలుగు (`te-IN`)**, with built-in offline audio scripts covering mixing ratio, morning/evening timing, and safety warnings, plus real `gTTS` MP3 playback.",
    ),
    (
        ("pitch mode", "pitch demo", "3-minute", "presentation", "demo mode"),
        "Toggle **🎬 Pitch Demo Mode** at the top of the **Home Dashboard** to bring **Live Tank Cards + Safety Valve Lock + QR Batch Preview + Voice Readout** "
        "onto one single screen for a fast 3-minute live demo.",
    ),
    (
        ("lactic acid", "lab ", "bacteria", "microbe", "fermentation", "fermentation process", "how fermentation", "submerged", "aqueous", "osmosis", "osmotic", "anaerobic", "aerobic"),
        "This project uses **submerged aqueous fermentation** (not osmosis or dry osmotic sap extraction). "
        "Chopped banana waste is kept **fully submerged in water** with dissolved **jaggery**. "
        "**Lactic Acid Bacteria (LAB)** and native microbes ferment the dissolved sugars in the liquid medium, "
        "helping break down residues, release soluble ions into the water, and produce organic acids (lactic/acetic) "
        "that naturally lower pH (~3.8–5.0) while helping suppress putrefactive spoilage microbes. "
        "Standard batch jar duration is **12–15 days** (separate from target crop stage `Months 1–10`).",
    ),
    (
        ("nitrogen", "deficiency", "yellow leaves", "chlorosis"),
        "**Nitrogen (N)** drives leafy vegetative growth and chlorophyll production; deficiency often shows as yellowing of older leaves first. "
        "In this project, **Batch M1–3** (with moringa/drumstick leaves) and **Batch M4–6** are N-leaning experimental feeds, though **exact N% requires a lab assay**.",
    ),
    (
        ("potassium", "fruit", "bunch", "flowering"),
        "**Potassium (K)** supports water regulation, stalk strength, flowering, and fruit/bunch filling in banana plants. "
        "Banana pseudostem, bunch stalks, wood ash (**M7–8**), and banana peels (**M9–10**) are investigated for potassium contribution — exact K mg/L requires lab verification.",
    ),
    (
        ("phosphorus", "basal p", "root", "phosphate"),
        "**Phosphorus (P)** is essential for early root development, energy transfer (ATP), and flowering. "
        "Because fermented banana-waste liquids are **low in soluble P**, **Batch M1–3** should always be **paired with basal phosphorus** at planting per local soil-test guidance.",
    ),
    (
        ("calcium", "cell wall", "blossom"),
        "**Calcium (Ca)** strengthens cell walls and supports shoot and fruit quality. **Measured wood ash** (5 g in **Batch M7–8**) adds **K and Ca with 0 N** and raises pH.",
    ),
    (
        ("soil ph", "alkaline soil", "acidic soil", "soil health"),
        "Most banana crops grow best in slightly acidic to neutral soils (**~pH 6.0–7.5**). On **alkaline soils (> pH 7.5)**, "
        "avoid high-ash **Batch M7–8** because extra alkalinity can lock out iron, zinc, and phosphorus.",
    ),
    (
        ("storage", "shelf life", "store", "container", "plastic", "metal", "lid", "vent"),
        "Store fermented bio-liquids in clean, food-grade **plastic or glass containers** (avoid bare reactive metals that corrode under acidic pH) "
        "in a cool, shaded place out of direct sunlight. Leave headspace or a loose/airlock vent during active **12–15 day** gas release.",
    ),
    (
        ("stir", "mix", "submerge", "agitat", "foam"),
        "Stir gently with a clean utensil once a day during active fermentation and **keep solid plant pieces submerged** below the liquid surface "
        "to discourage mold growth. If a flat **thin white Kahm yeast film** appears, skim it off and re-submerge the solids.",
    ),
    (
        ("esp32", "arduino", "wifi", "wi-fi", "wiring", "pin", "voltage divider", "api", "post /api"),
        "The **ESP32** reads analog **pH (`GPIO 34`)** and **TDS/EC (`GPIO 35`)** (using a 3.3V-safe voltage divider for pH) and sends JSON via "
        "`POST /api/sensor-data` over Wi-Fi to FastAPI (`port 8000`). The backend returns `"
        "`relay_outputs` so **`GPIO 17`** (Dilution Pump) and **`GPIO 18`** (Bottling Valve) act safely.",
    ),
    (
        ("machine learning", "ml ", "random forest", "xgboost", "predict", "model", "ai model", "train"),
        "The future ML architecture (`ai/prediction.py`) supports **Random Forest**, **XGBoost**, stage classification, and anomaly detection — "
        "but **training is intentionally locked** until at least **20 real batches and 200 real (non-demo) sensor readings** are collected. "
        "No fake data is used for training.",
    ),
    (
        ("compost", "vermicompost", "liquid fertilizer", "bio-fertilizer", "biofertilizer", "organic"),
        "Unlike solid compost (which breaks down slowly over weeks/months to build soil humus), **liquid bio-fertilizer** ferments banana waste in **12–15 days** "
        "so soluble ions and microbial metabolites can be diluted for **quick foliar spray or root-zone drenching**. Lab assays are needed to verify exact nutrient concentration.",
    ),
    (
        ("microphone", "mic ", "voice not working", "audio", "speak", "gtts", "speech"),
        "Use **Voice Assistant → Built-In Microphone** (`st.audio_input`), which records WAV audio and transcribes it via **`SpeechRecognition` (`en-IN` / `te-IN`)**, "
        "then replies with real **`gTTS` MP3 audio**. If an embedded preview iframe blocks mic access, open `http://localhost:8501` directly in Chrome/Edge or use the `.wav` upload fallback.",
    ),
    (
        ("how are you", "who are you", "what can you do", "help me", "thank"),
        "I'm your **Banana2Bio IoT AI Assistant** (Team Quad Core, AITAM)! I can check live SQLite readings for **Batch M1–3..M9–10**, explain "
        "fermentation science, QC tags, safety locks, dilution ratios, ESP32 wiring, or look up general knowledge topics. To unlock full conversational reasoning "
        "for *every* possible question, add a free **Gemini** or **Groq** key in **Settings → AI / LLM Setup**!",
    ),
    (
        ("బెల్లం", "jaggery"),
        "**బెల్లం పాత్ర (10 గ్రాములు):** నీటిలో మునిగి ఉండే కిణ్వ ప్రక్రియ (**సబ్‌మెర్జ్‌డ్ ఆక్వియస్ ఫెర్మెంటేషన్ — ఆస్మాసిస్ కాదు**) లో ల్యాక్టిక్ యాసిడ్ బ్యాక్టీరియా (LAB) కోసం కార్బన్ ఇంధనం మరియు సహజ పిహెచ్ తగ్గుదల (~3.8–5.0). ఇది **NPK మూలం కాదు**.",
    ),
    (
        ("బూడిద", "wood ash"),
        "**కర్ర బూడిద పాత్ర (బ్యాచ్ M7–8 లో 5 గ్రాములు):** **K మరియు Ca** అందిస్తుంది, **నత్రజని (N) సున్నా**, మరియు **పిహెచ్ పెంచుతుంది**. పిహెచ్ 7.5 కంటే ఎక్కువ ఉన్న క్షార నేలల్లో వాడవద్దు.",
    ),
    (
        ("నమస్కారం", "హలో", "హాయ్"),
        "నమస్కారం! **Banana2Bio IoT** వాయిస్ అసిస్టెంట్‌కు స్వాగతం. బ్యాచ్ M1–3 నుండి M9–10 వరకు పిహెచ్, టిడిఎస్, కలిపే నిష్పత్తి, స్ప్రే సమయం లేదా భద్రతా సూచనల గురించి నన్ను అడగండి.",
    ),
    (
        ("స్ప్రే", "మోతాదు", "నీరు", "ఎప్పుడు"),
        "సాధారణంగా **ఉదయం 6–9 గంటల మధ్య** లేదా **సాయంత్రం 4:30 తర్వాత** మాత్రమే ఆకులపై స్ప్రే చేయండి. మధ్యాహ్నం ఎండలో స్ప్రే చేయవద్దు. కచ్చితమైన mL/L మోతాదు కోసం **Farmer QR Scan** పేజీలోని డైల్యూషన్ కాలిక్యులేటర్ చూడండి.",
    ),
]


def match_extended_qa(question: str) -> str | None:
    """Return the best-scoring extended domain answer, if strong enough."""
    q = question.lower().strip()
    if len(q) < 2:
        return None
    best_score = 0
    best_ans: str | None = None
    for keywords, answer in EXTENDED_QA:
        score = 0
        for kw in keywords:
            if kw in q:
                # Longer phrases score slightly higher than short 3-char tokens
                score += 2 if len(kw) >= 6 else 1
        if score > best_score:
            best_score = score
            best_ans = answer
    return best_ans if best_score >= 1 else None


def _clean_search_query(question: str) -> str:
    """Strip common conversational prefixes before querying Wikipedia."""
    q = question.strip().rstrip("?!. ")
    q = re.sub(
        r"^(what is (a |an |the )?|who is |who was |explain (the )?|tell me about (the )?|"
        r"define (the )?|meaning of |how does |how do |why is |why do |can you explain |describe )",
        "",
        q,
        flags=re.IGNORECASE,
    ).strip()
    return q or question.strip()


def lookup_general_knowledge(question: str, timeout: float = 4.5) -> str | None:
    """Fetch a concise, clearly-attributed Wikipedia summary for open-ended questions."""
    query = _clean_search_query(question)
    if len(query) < 2 or len(query) > 120:
        return None
    headers = {"User-Agent": "Banana2Bio-IoT-Assistant/1.0 (academic research project)"}
    try:
        with httpx.Client(timeout=timeout, headers=headers, follow_redirects=True) as client:
            sr = client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "format": "json",
                    "srlimit": 1,
                },
            )
            sr.raise_for_status()
            hits = sr.json().get("query", {}).get("search") or []
            if not hits:
                return None
            title = hits[0]["title"]
            sum_resp = client.get(
                f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title, safe='')}"
            )
            if sum_resp.status_code != 200:
                return None
            data = sum_resp.json()
            extract = (data.get("extract") or "").strip()
            if not extract:
                return None
            # Keep spoken/chat summary crisp (~2-3 sentences)
            if len(extract) > 480:
                cut = extract[:480]
                last_dot = cut.rfind(".")
                extract = cut[: last_dot + 1] if last_dot > 120 else cut.rsplit(" ", 1)[0] + "…"
            return (
                f"🌐 **General Knowledge (Wikipedia — {data.get('title', title)}):**\n"
                f"{extract}\n\n"
                "*Tip: Add a free **Gemini** or **Groq** API key in **Settings → AI / LLM Setup** for full conversational answers to every question.*"
            )
    except Exception:
        return None
