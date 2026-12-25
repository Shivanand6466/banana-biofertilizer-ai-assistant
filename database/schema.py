"""SQLite database schema definitions and default experimental sample seed data.

IMPORTANT:
- The four sample formulations are experimental recipes intended to investigate
  nutrient availability from banana agricultural waste. They are NOT
  laboratory-verified fertilizer compositions.
- Never fabricate NPK percentages or laboratory test results.
"""

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS samples (
    sample_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    short_name TEXT NOT NULL,
    crop_growth_stage TEXT NOT NULL,
    target_volume_ml REAL NOT NULL DEFAULT 500.0,
    purpose TEXT NOT NULL,
    experimental_disclaimer TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingredients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id TEXT NOT NULL,
    ingredient_name TEXT NOT NULL,
    quantity REAL,
    unit TEXT NOT NULL,
    is_optional INTEGER NOT NULL DEFAULT 0,
    notes TEXT DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (sample_id) REFERENCES samples(sample_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS fermentation_batches (
    batch_id TEXT PRIMARY KEY,
    sample_id TEXT NOT NULL,
    preparation_date TEXT NOT NULL,
    fermentation_start_date TEXT NOT NULL,
    planned_fermentation_days INTEGER DEFAULT 14,
    actual_fermentation_days INTEGER,
    water_volume_ml REAL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'monitoring', 'paused', 'completed', 'archived')),
    qc_status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (qc_status IN ('PENDING', 'SAFE_ACTIVE', 'HOLD', 'APPROVED', 'REJECTED')),
    bottling_locked INTEGER NOT NULL DEFAULT 0,
    qc_reason TEXT DEFAULT '',
    bottling_date TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (sample_id) REFERENCES samples(sample_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id TEXT NOT NULL,
    batch_id TEXT,
    ph REAL,
    temperature REAL,
    tds REAL,
    ec REAL,
    data_source TEXT NOT NULL DEFAULT 'manual'
        CHECK (data_source IN ('ESP32', 'manual', 'demo')),
    is_demo INTEGER NOT NULL DEFAULT 0,
    device_id TEXT DEFAULT '',
    raw_payload TEXT DEFAULT '',
    validation_flags TEXT DEFAULT '',
    recorded_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (sample_id) REFERENCES samples(sample_id) ON DELETE CASCADE,
    FOREIGN KEY (batch_id) REFERENCES fermentation_batches(batch_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id TEXT NOT NULL,
    batch_id TEXT,
    observed_at TEXT NOT NULL,
    colour TEXT DEFAULT '',
    odour TEXT DEFAULT '',
    qc_tags TEXT DEFAULT '',
    qc_result TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (qc_result IN ('PENDING', 'SAFE_ACTIVE', 'REJECTED')),
    gas_activity TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    data_source TEXT NOT NULL DEFAULT 'manual'
        CHECK (data_source IN ('manual', 'demo')),
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (sample_id) REFERENCES samples(sample_id) ON DELETE CASCADE,
    FOREIGN KEY (batch_id) REFERENCES fermentation_batches(batch_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS chat_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_channel TEXT NOT NULL DEFAULT 'chat'
        CHECK (session_channel IN ('chat', 'voice')),
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    provider_used TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lab_ion_assays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id TEXT NOT NULL,
    batch_id TEXT,
    assay_status TEXT NOT NULL DEFAULT 'Pending Lab Assay'
        CHECK (assay_status IN ('Pending Lab Assay', 'Verified Assay')),
    nitrate_ammonium_n_mgl REAL,
    soluble_p_mgl REAL,
    potassium_k_mgl REAL,
    sodium_na_mgl REAL,
    chloride_cl_mgl REAL,
    lab_name TEXT DEFAULT '',
    assay_date TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (sample_id) REFERENCES samples(sample_id) ON DELETE CASCADE,
    FOREIGN KEY (batch_id) REFERENCES fermentation_batches(batch_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_sensor_sample_time
    ON sensor_readings(sample_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_sensor_source
    ON sensor_readings(data_source, is_demo);
CREATE INDEX IF NOT EXISTS idx_ingredients_sample
    ON ingredients(sample_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_batches_sample
    ON fermentation_batches(sample_id, fermentation_start_date DESC);
CREATE INDEX IF NOT EXISTS idx_observations_sample_time
    ON observations(sample_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_chat_channel_time
    ON chat_history(session_channel, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_lab_assays_sample
    ON lab_ion_assays(sample_id, assay_date DESC, id DESC);
"""

EXPERIMENTAL_DISCLAIMER = (
    "Experimental formulation — not a laboratory-verified fertilizer composition. "
    "Exact NPK content cannot be claimed without laboratory analysis."
)

TARGET_FERMENTATION_RANGE = "12–15 days"

# Structured Quality Control (QC) tags for Daily Odour & Surface Film Logs.
# Selecting ANY tag in QC_REJECT_TAGS sets qc_status = REJECTED and locks bottling
# even if pH appears within a normal range.
QC_SAFE_TAGS: list[str] = [
    "Sweet/Yeasty (Days 1–4)",
    "Tangy/Pickled/LAB (Days 5–10)",
    "Earthy/Mature (Days 11–15)",
    "Thin White Kahm Film (Skimmed & Submerged)",
]

QC_REJECT_TAGS: list[str] = [
    "Rotten Egg / Sulfur",
    "Sharp Ammonia",
    "Sewage / Butyric",
    "Fuzzy Colored Mold (Green/Black/Blue)",
]

DEFAULT_SAMPLES = [
    {
        "sample_id": "SAMPLE_01",
        "name": "Batch M1–3 – Establishment / Vegetative",
        "short_name": "Batch M1–3",
        "crop_growth_stage": "Months 1–3",
        "target_volume_ml": 500.0,
        "purpose": (
            "N- & K-leaning, low soluble P — pair with basal P at planting."
        ),
        "experimental_disclaimer": EXPERIMENTAL_DISCLAIMER,
        "ingredients": [
            ("Banana leaves", 75.0, "g", 0, "Fresh chopped banana leaves"),
            ("Banana pseudostem", 25.0, "g", 0, "Chopped inner/outer pseudostem"),
            ("Drumstick (moringa) leaves", 15.0, "g", 0, "N-leaning green leaf addition"),
            ("Jaggery", 10.0, "g", 0, "Carbon/energy source for fermentation microbes"),
            ("Water", None, "mL", 0, "As recorded during preparation, targeting 500 mL final batch volume"),
        ],
    },
    {
        "sample_id": "SAMPLE_02",
        "name": "Batch M4–6 – Active Vegetative",
        "short_name": "Batch M4–6",
        "crop_growth_stage": "Months 4–6",
        "target_volume_ml": 500.0,
        "purpose": (
            "Balanced N + K vegetative boost."
        ),
        "experimental_disclaimer": EXPERIMENTAL_DISCLAIMER,
        "ingredients": [
            ("Banana pseudostem", 50.0, "g", 0, "Chopped banana pseudostem"),
            ("Banana leaves", 50.0, "g", 0, "Fresh chopped banana leaves"),
            ("Jaggery", 10.0, "g", 0, "Carbon/energy source for fermentation microbes"),
            ("Water", None, "mL", 0, "As recorded during preparation, targeting 500 mL final batch volume"),
        ],
    },
    {
        "sample_id": "SAMPLE_03",
        "name": "Batch M7–8 – Shooting / Flowering",
        "short_name": "Batch M7–8",
        "crop_growth_stage": "Months 7–8",
        "target_volume_ml": 500.0,
        "purpose": (
            "K + Ca boost; wood ash adds K & Ca with 0 N and raises pH."
        ),
        "experimental_disclaimer": EXPERIMENTAL_DISCLAIMER,
        "ingredients": [
            ("Banana pseudostem", 80.0, "g", 0, "Chopped banana pseudostem"),
            ("Banana bunch stalks", 30.0, "g", 0, "Finely chopped bunch stalks"),
            ("Measured wood ash", 5.0, "g", 0, "Adds K & Ca with 0 N and raises pH"),
            ("Jaggery", 10.0, "g", 0, "Carbon/energy source for fermentation microbes"),
            ("Water", None, "mL", 0, "As recorded during preparation, targeting 500 mL final batch volume"),
        ],
    },
    {
        "sample_id": "SAMPLE_04",
        "name": "Batch M9–10 – Bunch Filling",
        "short_name": "Batch M9–10",
        "crop_growth_stage": "Months 9–10",
        "target_volume_ml": 500.0,
        "purpose": (
            "Potassium-dominant finishing feed."
        ),
        "experimental_disclaimer": EXPERIMENTAL_DISCLAIMER,
        "ingredients": [
            ("Banana peels", 40.0, "g", 0, "Chopped ripe/green banana peels (record ripeness)"),
            ("Banana pseudostem", 75.0, "g", 0, "Chopped banana pseudostem"),
            ("Jaggery", 10.0, "g", 0, "Carbon/energy source for fermentation microbes"),
            ("Water", None, "mL", 0, "As recorded during preparation, targeting 500 mL final batch volume"),
        ],
    },
]

DEFAULT_SETTINGS = {
    "project_name": "Banana Bio-Fertilizer AI Assistant",
    "institution": "Agricultural Biotechnology / IoT Academic Project",
    "ph_alert_low": "3.8",
    "ph_alert_high": "8.0",
    "temp_alert_low": "18.0",
    "temp_alert_high": "40.0",
    "tds_alert_high": "2500.0",
    "esp32_offline_minutes": "60",
    "show_demo_data": "true",
    "tts_enabled": "true",
    "tts_rate": "1.0",
    "ec_tds_factor": "0.5",
}
