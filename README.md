# Banana Bio-Fertilizer AI Assistant

A modern, modular agricultural-technology web application for monitoring the liquid fermentation of experimental bio-fertilizer formulations made from banana agricultural waste.

Combines a polished **Streamlit dashboard**, **SQLite database**, **FastAPI REST backend for ESP32 IoT sensors**, **rule-based AI analytics** (with a future-ready **Scikit-learn** pipeline), a **configurable LLM chatbot** with grounded fallback, a **push-to-talk browser voice assistant**, and **CSV/PDF report generation**.

> **Scientific & Experimental Disclaimer**
> - All four formulations are **experimental recipes** — they are *not* laboratory-verified fertilizer compositions.
> - Do not claim exact NPK content, pathogen safety, or fertilizer maturity based solely on pH, TDS/EC, or fermentation duration.
> - **TDS/EC** measures total dissolved conductive ions, *not* individual N, P, or K levels.
> - Preview readings are explicitly flagged as **DEMO DATA** (`is_demo = 1`) and strictly separated from real **ESP32** and **manual** entries.

---

## Project Structure

```text
banana_biofertilizer_ai/
├── app.py                   # Streamlit frontend entry point
├── requirements.txt         # Python 3.11+ dependencies
├── .env.example             # Environment variable template (copy to .env)
├── README.md
├── .streamlit/config.toml   # Theme & custom sidebar navigation config
├── pages/                   # 10 modular UI pages
│   ├── dashboard.py
│   ├── samples.py
│   ├── monitoring.py
│   ├── sensors.py
│   ├── ai_assistant.py
│   ├── voice_assistant.py
│   ├── analytics.py
│   ├── reports.py
│   ├── project_info.py
│   └── settings.py
├── backend/                 # FastAPI REST API (ESP32 & future React backend)
│   ├── api.py
│   └── sensor_routes.py     # POST /api/sensor-data, GET /api/samples, GET /api/status
├── database/
│   ├── db.py                # SQLite CRUD layer (WAL mode, foreign keys)
│   └── schema.py            # Normalized tables + 4 experimental formulations
├── ai/
│   ├── chatbot.py           # Configurable LLM client + grounded rule-based fallback
│   ├── analysis.py          # Rule-based trends, slopes, IQR anomaly checks
│   └── prediction.py        # Scikit-learn pipeline (gated on real labelled data)
├── components/voice_widget/
│   └── index.html           # Web Speech API push-to-talk STT/TTS widget
├── hardware/
│   ├── esp32_code.ino       # ESP32 Arduino IDE sketch (pH, DS18B20, TDS/EC)
│   └── config.example.h     # Secure Wi-Fi & calibration config template
├── utils/
│   ├── charts.py            # Interactive Plotly charts
│   ├── helpers.py           # Formatting, badges, fermentation day math
│   └── report_generator.py  # ReportLab PDF reports with vector line charts
├── data/                    # SQLite database file (created automatically)
└── assets/
    └── style.css            # Green/white/earthy responsive theme
```

---

## Windows Setup & Run Commands (PowerShell)

1. **Open PowerShell inside the project folder:**
   ```powershell
   cd banana_biofertilizer_ai
   ```

2. **Create and activate a Python 3.11 virtual environment:**
   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   *(If PowerShell blocks script execution, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.)*

3. **Install dependencies:**
   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   ```powershell
   copy .env.example .env
   notepad .env
   ```
   *(Optional: set `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, and `SENSOR_API_KEY`. Leave `LLM_PROVIDER=none` to use the built-in grounded rule-based assistant without any API key.)*

5. **Run the Streamlit Web Application (Terminal 1):**
   ```powershell
   streamlit run app.py
   ```
   Open the local URL printed in the terminal (usually `http://localhost:8501`).

6. **Run the FastAPI ESP32 REST Backend (Terminal 2 — optional for IoT ingestion):**
   ```powershell
   .\.venv\Scripts\Activate.ps1
   uvicorn backend.api:app --host 0.0.0.0 --port 8000 --reload
   ```
   - Interactive API docs: `http://localhost:8000/docs`
   - Health check: `http://localhost:8000/api/health`
   - Sensor ingestion endpoint: `POST http://<YOUR_PC_LAN_IP>:8000/api/sensor-data`

   *(Find your PC LAN IP on Windows by running `ipconfig` and reading the IPv4 Address under your Wi-Fi adapter. Allow TCP port 8000 in Windows Defender Firewall for Private networks if your ESP32 cannot connect.)*

---

## Linux / macOS Quick Start

```bash
cd banana_biofertilizer_ai
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
# In a second terminal for ESP32 REST API:
uvicorn backend.api:app --host 0.0.0.0 --port 8000 --reload
```

---

## Testing `POST /api/sensor-data`

Example JSON request:
```json
{
  "sample_id": "SAMPLE_01",
  "ph": 5.8,
  "temperature": 29.5,
  "tds": 450,
  "timestamp": "2026-12-25T10:30:00"
}
```

PowerShell test command:
```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/sensor-data" `
  -ContentType "application/json" `
  -Body '{"sample_id":"SAMPLE_01","ph":5.8,"temperature":29.5,"tds":450,"timestamp":"2026-12-25T10:30:00"}'
```

Or use the built-in **API Simulator** directly on the **ESP32 Sensor Monitoring** page inside the web app.

---

## ESP32 Hardware Setup

1. Install Arduino IDE libraries: **OneWire**, **DallasTemperature**, **ArduinoJson**.
2. Copy `hardware/config.example.h` to `hardware/config.h` and enter your Wi-Fi credentials, PC LAN IP, `SAMPLE_ID`, and calibration constants.
3. **Important:** ESP32 ADC pins are **3.3V max** (not 5V tolerant). Use a voltage divider if your pH sensor outputs > 3.3V.
4. Perform two-point pH calibration (pH 4.01 and pH 6.86/7.00 buffers) and TDS calibration before collecting experimental measurements. See the **Sensor Calibration Guide** tab inside the app.

---

## Voice Assistant Notes

- Uses the browser's built-in **Web Speech API** (`SpeechRecognition` + `speechSynthesis`) inside a custom bidirectional Streamlit component.
- Works best in **Google Chrome** or **Microsoft Edge** on `localhost` or HTTPS with a standard microphone and speakers.
- Operates in **push-to-talk** mode (tap the microphone orb to speak); it does **not** claim continuous wake-word listening.
- Quick command buttons and a text input fallback are provided for browsers without Speech Recognition support.

---

## Switching from Demo Data to Real Data

1. Open **Settings** in the sidebar.
2. Click **Clear All Demo Data (keep real data)** to remove all `is_demo = 1` rows while keeping any real ESP32 or manual records.
3. Use **Sample Management** to create your real batch IDs, preparation dates, and actual fermentation durations.
4. **AI Analytics** will keep Machine Learning training locked until at least **20 real batches** and **200 real sensor readings** (plus verified lab labels) are collected.

---

## Future Migration to FastAPI + React

All database queries (`database/`), analytics (`ai/`), and REST endpoints (`backend/`) are decoupled from Streamlit UI code. To migrate to a separate React frontend, add any remaining CRUD/chat endpoints to `backend/api.py` and point the React app at `http://<host>:8000/api/*`.
