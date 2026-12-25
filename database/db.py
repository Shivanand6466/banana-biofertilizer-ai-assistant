"""Database access layer for Banana Bio-Fertilizer AI Assistant.

Uses SQLite with WAL mode and foreign key constraints so Streamlit and FastAPI
can safely share the same database file during local development.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

import pandas as pd
from dotenv import load_dotenv

from database.schema import (
    DEFAULT_SAMPLES,
    DEFAULT_SETTINGS,
    QC_REJECT_TAGS,
    QC_SAFE_TAGS,
    SCHEMA_SQL,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def get_db_path() -> Path:
    """Resolve the SQLite database file path from env or default location."""
    configured = os.getenv("DATABASE_PATH", "data/banana_biofertilizer.db")
    path = Path(configured)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def utc_or_local_now_iso() -> str:
    """Return current local timestamp as ISO-8601 string (seconds precision)."""
    return datetime.now().replace(microsecond=0).isoformat()


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a configured SQLite connection with row access by column name."""
    db_path = get_db_path()
    conn = sqlite3.connect(str(db_path), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    """Safely add a column to an existing SQLite table if missing."""
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db(seed_demo_if_empty: bool = True) -> None:
    """Create tables, seed the 4 experimental samples, settings, and optional demo data."""
    with get_connection() as conn:
        conn.executescript(SCHEMA_SQL)
        # Safe additive migrations for existing SQLite databases
        _ensure_column(conn, "fermentation_batches", "qc_status", "TEXT NOT NULL DEFAULT 'PENDING'")
        _ensure_column(conn, "fermentation_batches", "bottling_locked", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "fermentation_batches", "qc_reason", "TEXT DEFAULT ''")
        _ensure_column(conn, "fermentation_batches", "bottling_date", "TEXT DEFAULT ''")
        _ensure_column(conn, "observations", "qc_tags", "TEXT DEFAULT ''")
        _ensure_column(conn, "observations", "qc_result", "TEXT NOT NULL DEFAULT 'PENDING'")
        now = utc_or_local_now_iso()

        # Seed default settings without overwriting user edits
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO user_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, value, now),
            )

        # Seed the four experimental formulations if missing, or migrate legacy generic "Sample 1–4" labels
        for sample in DEFAULT_SAMPLES:
            existing = conn.execute(
                "SELECT sample_id, name FROM samples WHERE sample_id = ?",
                (sample["sample_id"],),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO samples (
                        sample_id, name, short_name, crop_growth_stage,
                        target_volume_ml, purpose, experimental_disclaimer,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sample["sample_id"],
                        sample["name"],
                        sample["short_name"],
                        sample["crop_growth_stage"],
                        sample["target_volume_ml"],
                        sample["purpose"],
                        sample["experimental_disclaimer"],
                        now,
                        now,
                    ),
                )
                for idx, (ing_name, qty, unit, is_opt, notes) in enumerate(sample["ingredients"]):
                    conn.execute(
                        """
                        INSERT INTO ingredients (
                            sample_id, ingredient_name, quantity, unit,
                            is_optional, notes, sort_order, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (sample["sample_id"], ing_name, qty, unit, is_opt, notes, idx, now),
                    )
            elif str(existing["name"]).startswith("Sample "):
                # One-time migration from generic Sample 1–4 names to Batch M1–3..M9–10 recipes
                conn.execute(
                    """
                    UPDATE samples
                    SET name = ?, short_name = ?, crop_growth_stage = ?,
                        purpose = ?, updated_at = ?
                    WHERE sample_id = ?
                    """,
                    (
                        sample["name"],
                        sample["short_name"],
                        sample["crop_growth_stage"],
                        sample["purpose"],
                        now,
                        sample["sample_id"],
                    ),
                )
                conn.execute("DELETE FROM ingredients WHERE sample_id = ?", (sample["sample_id"],))
                for idx, (ing_name, qty, unit, is_opt, notes) in enumerate(sample["ingredients"]):
                    conn.execute(
                        """
                        INSERT INTO ingredients (
                            sample_id, ingredient_name, quantity, unit,
                            is_optional, notes, sort_order, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (sample["sample_id"], ing_name, qty, unit, is_opt, notes, idx, now),
                    )
                if sample["sample_id"] == "SAMPLE_02":
                    conn.execute(
                        "UPDATE observations SET notes = ? WHERE is_demo = 1 AND notes LIKE '%flower bud%'",
                        ("DEMO observation: pseudostem & banana leaf fragments floating.",),
                    )
                conn.execute(
                    "UPDATE fermentation_batches SET notes = ? WHERE is_demo = 1 AND sample_id = ?",
                    (f"DEMO batch — {sample['name']} illustrative trial.", sample["sample_id"]),
                )
            else:
                # Normalize crop_growth_stage text to explicit "Months X–Y" format if still old format
                conn.execute(
                    """
                    UPDATE samples
                    SET crop_growth_stage = ?, updated_at = ?
                    WHERE sample_id = ? AND crop_growth_stage LIKE 'M% (%months)'
                    """,
                    (sample["crop_growth_stage"], now, sample["sample_id"]),
                )
                conn.execute(
                    """
                    UPDATE fermentation_batches
                    SET planned_fermentation_days = 14, updated_at = ?
                    WHERE is_demo = 1 AND sample_id = ? AND planned_fermentation_days = 21
                    """,
                    (now, sample["sample_id"]),
                )

        # Backfill structured QC tags for legacy demo observations created before QC upgrade
        legacy_demo_obs = conn.execute(
            "SELECT id, batch_id, odour, notes FROM observations WHERE is_demo = 1 AND (qc_tags IS NULL OR qc_tags = '')"
        ).fetchall()
        for row in legacy_demo_obs:
            low_txt = f"{row['odour'] or ''} {row['notes'] or ''}".lower()
            if any(w in low_txt for w in ("tangy", "citrus", "vinegar", "slightly tangy")):
                tag_list = ["Tangy/Pickled/LAB (Days 5–10)"]
            elif "earthy" in low_txt and "tangy" not in low_txt:
                tag_list = ["Sweet/Yeasty (Days 1–4)"]
            else:
                tag_list = ["Sweet/Yeasty (Days 1–4)"]
            conn.execute(
                "UPDATE observations SET qc_tags = ?, qc_result = 'SAFE_ACTIVE' WHERE id = ?",
                (json.dumps(tag_list), row["id"]),
            )
            if row["batch_id"]:
                conn.execute(
                    "UPDATE fermentation_batches SET qc_status = 'SAFE_ACTIVE' WHERE batch_id = ? AND qc_status = 'PENDING'",
                    (row["batch_id"],),
                )

        if seed_demo_if_empty:
            total_readings = conn.execute("SELECT COUNT(*) FROM sensor_readings").fetchone()[0]
            total_batches = conn.execute("SELECT COUNT(*) FROM fermentation_batches").fetchone()[0]
            if total_readings == 0 and total_batches == 0:
                seed_demo_data_internal(conn)


def seed_demo_data_internal(conn: sqlite3.Connection) -> None:
    """Insert clearly labelled DEMO batches, sensor readings, and observations.

    All rows are explicitly flagged with is_demo=1 and data_source='demo' so they
    can never be mistaken for real ESP32 sensor readings or lab results.
    """
    now = datetime.now().replace(microsecond=0)
    start_date = (now - timedelta(days=7)).date()

    # Fixed illustrative profiles (NOT real experimental findings)
    demo_batches = [
        ("DEMO-B01", "SAMPLE_01", 390.0, 14, "DEMO batch — Batch M1–3 (Establishment / Vegetative) illustrative trial."),
        ("DEMO-B02", "SAMPLE_02", 385.0, 14, "DEMO batch — Batch M4–6 (Active Vegetative) illustrative trial."),
        ("DEMO-B03", "SAMPLE_03", 380.0, 14, "DEMO batch — Batch M7–8 (Shooting / Flowering) with measured wood ash."),
        ("DEMO-B04", "SAMPLE_04", 375.0, 14, "DEMO batch — Batch M9–10 (Bunch Filling) with banana peels & pseudostem."),
    ]

    for batch_id, sample_id, water_ml, planned_days, notes in demo_batches:
        conn.execute(
            """
            INSERT OR IGNORE INTO fermentation_batches (
                batch_id, sample_id, preparation_date, fermentation_start_date,
                planned_fermentation_days, actual_fermentation_days, water_volume_ml,
                status, notes, is_demo, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, NULL, ?, 'active', ?, 1, ?, ?)
            """,
            (
                batch_id,
                sample_id,
                start_date.isoformat(),
                start_date.isoformat(),
                planned_days,
                water_ml,
                notes,
                now.isoformat(),
                now.isoformat(),
            ),
        )

    # Clear illustrative time series (8 days, 2 readings/day)
    series = {
        "SAMPLE_01": {
            "batch_id": "DEMO-B01",
            "ph": [6.3, 6.0, 5.7, 5.4, 5.1, 4.9, 4.7, 4.6, 4.5, 4.5, 4.4, 4.4, 4.3, 4.3, 4.2, 4.2],
            "temp": [28.0, 29.2, 29.8, 31.1, 31.5, 32.2, 31.8, 31.0, 30.2, 29.8, 29.5, 29.3, 29.0, 28.9, 28.7, 28.8],
            "tds": [320, 360, 410, 470, 530, 590, 640, 680, 710, 735, 760, 775, 790, 805, 815, 820],
        },
        "SAMPLE_02": {
            "batch_id": "DEMO-B02",
            "ph": [6.4, 6.2, 5.9, 5.6, 5.4, 5.2, 5.0, 4.9, 4.8, 4.7, 4.7, 4.6, 4.6, 4.5, 4.5, 4.5],
            "temp": [27.9, 28.8, 29.5, 30.4, 30.8, 31.5, 31.2, 30.6, 30.0, 29.6, 29.4, 29.1, 28.9, 28.7, 28.5, 28.6],
            "tds": [350, 390, 440, 495, 550, 610, 660, 700, 730, 760, 785, 800, 820, 835, 845, 855],
        },
        "SAMPLE_03": {
            "batch_id": "DEMO-B03",
            "ph": [7.5, 7.2, 7.0, 6.8, 6.6, 6.5, 6.4, 6.3, 6.2, 6.1, 6.1, 6.0, 6.0, 5.9, 5.9, 5.8],
            "temp": [28.1, 28.9, 29.4, 30.1, 30.3, 30.9, 30.7, 30.2, 29.8, 29.5, 29.2, 29.0, 28.9, 28.7, 28.6, 28.5],
            "tds": [480, 520, 575, 630, 690, 745, 800, 845, 880, 910, 940, 965, 985, 1005, 1020, 1030],
        },
        "SAMPLE_04": {
            "batch_id": "DEMO-B04",
            "ph": [6.1, 5.8, 5.5, 5.2, 4.9, 4.7, 4.5, 4.4, 4.3, 4.3, 4.2, 4.2, 4.1, 4.1, 4.0, 4.0],
            "temp": [28.2, 29.5, 30.2, 31.4, 32.0, 32.8, 32.4, 31.5, 30.8, 30.3, 29.8, 29.5, 29.2, 29.0, 28.9, 28.8],
            "tds": [380, 430, 495, 560, 625, 690, 740, 785, 820, 850, 875, 895, 915, 930, 945, 955],
        },
    }

    for sample_id, data in series.items():
        for i in range(len(data["ph"])):
            day_offset = i // 2
            hour = 9 if i % 2 == 0 else 18
            ts = datetime.combine(
                start_date + timedelta(days=day_offset),
                datetime.min.time(),
            ).replace(hour=hour)
            if ts > now:
                ts = now - timedelta(minutes=(16 - i) * 15)
            tds_val = float(data["tds"][i])
            ec_val = round(tds_val / 500.0, 3)  # approximate illustrative EC (mS/cm) using 0.5 factor
            conn.execute(
                """
                INSERT INTO sensor_readings (
                    sample_id, batch_id, ph, temperature, tds, ec,
                    data_source, is_demo, device_id, raw_payload, validation_flags,
                    recorded_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'demo', 1, 'DEMO_SIMULATOR', '', 'demo_data', ?, ?)
                """,
                (
                    sample_id,
                    data["batch_id"],
                    float(data["ph"][i]),
                    float(data["temp"][i]),
                    tds_val,
                    ec_val,
                    ts.isoformat(),
                    now.isoformat(),
                ),
            )

    demo_observations = [
        ("SAMPLE_01", "DEMO-B01", 1, "Light green-brown", "Mild sweet jaggery", ["Sweet/Yeasty (Days 1–4)"], "Low", "DEMO observation: initial mixing settled."),
        ("SAMPLE_01", "DEMO-B01", 4, "Olive brown", "Tangy / mildly sour", ["Tangy/Pickled/LAB (Days 5–10)"], "Moderate", "DEMO observation: light bubbling on surface."),
        ("SAMPLE_02", "DEMO-B02", 2, "Greenish amber", "Sweet vegetal", ["Sweet/Yeasty (Days 1–4)"], "Low", "DEMO observation: pseudostem & banana leaf fragments floating."),
        ("SAMPLE_02", "DEMO-B02", 5, "Amber brown", "Pleasant fermented citrus-sweet", ["Tangy/Pickled/LAB (Days 5–10)"], "Moderate", "DEMO observation: foam layer present."),
        ("SAMPLE_03", "DEMO-B03", 2, "Dark grey-brown", "Earthy / woody", ["Sweet/Yeasty (Days 1–4)"], "Low", "DEMO observation: measured wood ash raised starting pH."),
        ("SAMPLE_03", "DEMO-B03", 6, "Dark brown", "Earthy, slightly tangy", ["Tangy/Pickled/LAB (Days 5–10)"], "Low", "DEMO observation: sediment layer at bottom."),
        ("SAMPLE_04", "DEMO-B04", 1, "Warm golden brown", "Sweet banana-jaggery", ["Sweet/Yeasty (Days 1–4)"], "Moderate", "DEMO observation: faster initial gas release."),
        ("SAMPLE_04", "DEMO-B04", 5, "Deep amber", "Fruity vinegar-like", ["Tangy/Pickled/LAB (Days 5–10)"], "Moderate", "DEMO observation: peel solids softening."),
    ]
    for sample_id, batch_id, day_off, colour, odour, tags, gas, note in demo_observations:
        ts = datetime.combine(start_date + timedelta(days=day_off), datetime.min.time()).replace(hour=10)
        conn.execute(
            """
            INSERT INTO observations (
                sample_id, batch_id, observed_at, colour, odour, qc_tags, qc_result,
                gas_activity, notes, data_source, is_demo, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'SAFE_ACTIVE', ?, ?, 'demo', 1, ?)
            """,
            (sample_id, batch_id, ts.isoformat(), colour, odour, json.dumps(tags), gas, note, now.isoformat()),
        )
        conn.execute(
            "UPDATE fermentation_batches SET qc_status = 'SAFE_ACTIVE', bottling_locked = 0, qc_reason = '' WHERE batch_id = ? AND qc_status = 'PENDING'",
            (batch_id,),
        )


def load_demo_data() -> int:
    """Explicitly load demo data (idempotent if demo batches already exist)."""
    with get_connection() as conn:
        before = conn.execute("SELECT COUNT(*) FROM sensor_readings WHERE is_demo = 1").fetchone()[0]
        if before == 0:
            seed_demo_data_internal(conn)
        after = conn.execute("SELECT COUNT(*) FROM sensor_readings WHERE is_demo = 1").fetchone()[0]
        return after - before


def clear_demo_data() -> dict[str, int]:
    """Delete all clearly marked demo readings, observations, and demo batches."""
    with get_connection() as conn:
        r = conn.execute("DELETE FROM sensor_readings WHERE is_demo = 1 OR data_source = 'demo'").rowcount
        o = conn.execute("DELETE FROM observations WHERE is_demo = 1 OR data_source = 'demo'").rowcount
        b = conn.execute("DELETE FROM fermentation_batches WHERE is_demo = 1").rowcount
        return {"readings": r, "observations": o, "batches": b}


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def get_settings() -> dict[str, str]:
    with get_connection() as conn:
        rows = conn.execute("SELECT key, value FROM user_settings").fetchall()
        merged = dict(DEFAULT_SETTINGS)
        for row in rows:
            merged[row["key"]] = row["value"]
        return merged


def update_setting(key: str, value: str) -> None:
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO user_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, str(value), now),
        )


# ---------------------------------------------------------------------------
# Samples & Ingredients
# ---------------------------------------------------------------------------

def get_all_samples() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM samples ORDER BY sample_id ASC").fetchall()
        return [dict(r) for r in rows]


def get_sample(sample_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM samples WHERE sample_id = ?", (sample_id,)).fetchone()
        return dict(row) if row else None


def get_ingredients(sample_id: str) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM ingredients WHERE sample_id = ? ORDER BY sort_order ASC, id ASC",
            (sample_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_ingredients_df() -> pd.DataFrame:
    with get_connection() as conn:
        return pd.read_sql_query(
            "SELECT * FROM ingredients ORDER BY sample_id ASC, sort_order ASC, id ASC",
            conn,
        )


def update_ingredient(
    ingredient_id: int,
    ingredient_name: str,
    quantity: float | None,
    unit: str,
    is_optional: int,
    notes: str,
) -> None:
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE ingredients
            SET ingredient_name = ?, quantity = ?, unit = ?, is_optional = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (ingredient_name.strip(), quantity, unit.strip(), int(is_optional), notes.strip(), now, ingredient_id),
        )


def add_ingredient(
    sample_id: str,
    ingredient_name: str,
    quantity: float | None,
    unit: str,
    is_optional: int = 0,
    notes: str = "",
) -> int:
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        max_order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) FROM ingredients WHERE sample_id = ?",
            (sample_id,),
        ).fetchone()[0]
        cur = conn.execute(
            """
            INSERT INTO ingredients (
                sample_id, ingredient_name, quantity, unit, is_optional, notes, sort_order, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (sample_id, ingredient_name.strip(), quantity, unit.strip(), int(is_optional), notes.strip(), max_order + 1, now),
        )
        return int(cur.lastrowid)


def delete_ingredient(ingredient_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM ingredients WHERE id = ?", (ingredient_id,))


def update_sample_meta(sample_id: str, purpose: str, target_volume_ml: float, crop_growth_stage: str) -> None:
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE samples
            SET purpose = ?, target_volume_ml = ?, crop_growth_stage = ?, updated_at = ?
            WHERE sample_id = ?
            """,
            (purpose.strip(), float(target_volume_ml), crop_growth_stage.strip(), now, sample_id),
        )


# ---------------------------------------------------------------------------
# Fermentation Batches
# ---------------------------------------------------------------------------

def get_batches(sample_id: str | None = None, include_demo: bool = True) -> list[dict[str, Any]]:
    query = "SELECT * FROM fermentation_batches WHERE 1=1"
    params: list[Any] = []
    if sample_id:
        query += " AND sample_id = ?"
        params.append(sample_id)
    if not include_demo:
        query += " AND is_demo = 0"
    query += " ORDER BY fermentation_start_date DESC, created_at DESC"
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_active_batch(sample_id: str, include_demo: bool = True) -> dict[str, Any] | None:
    batches = get_batches(sample_id=sample_id, include_demo=include_demo)
    for b in batches:
        if b["status"] in ("active", "monitoring"):
            return b
    return batches[0] if batches else None


def upsert_batch(
    batch_id: str,
    sample_id: str,
    preparation_date: str,
    fermentation_start_date: str,
    planned_fermentation_days: int | None,
    actual_fermentation_days: int | None,
    water_volume_ml: float | None,
    status: str,
    notes: str,
    is_demo: int = 0,
) -> None:
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO fermentation_batches (
                batch_id, sample_id, preparation_date, fermentation_start_date,
                planned_fermentation_days, actual_fermentation_days, water_volume_ml,
                status, notes, is_demo, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(batch_id) DO UPDATE SET
                sample_id = excluded.sample_id,
                preparation_date = excluded.preparation_date,
                fermentation_start_date = excluded.fermentation_start_date,
                planned_fermentation_days = excluded.planned_fermentation_days,
                actual_fermentation_days = excluded.actual_fermentation_days,
                water_volume_ml = excluded.water_volume_ml,
                status = excluded.status,
                notes = excluded.notes,
                is_demo = excluded.is_demo,
                updated_at = excluded.updated_at
            """,
            (
                batch_id.strip(),
                sample_id,
                preparation_date,
                fermentation_start_date,
                planned_fermentation_days,
                actual_fermentation_days,
                water_volume_ml,
                status,
                notes.strip(),
                int(is_demo),
                now,
                now,
            ),
        )


def delete_batch(batch_id: str) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM fermentation_batches WHERE batch_id = ?", (batch_id,))


# ---------------------------------------------------------------------------
# Sensor Readings
# ---------------------------------------------------------------------------

def insert_sensor_reading(
    sample_id: str,
    ph: float | None = None,
    temperature: float | None = None,
    tds: float | None = None,
    ec: float | None = None,
    data_source: str = "manual",
    batch_id: str | None = None,
    device_id: str = "",
    raw_payload: dict[str, Any] | str = "",
    validation_flags: list[str] | str = "",
    recorded_at: str | None = None,
    is_demo: int | None = None,
) -> int:
    if is_demo is None:
        is_demo = 1 if data_source == "demo" else 0
    if not recorded_at:
        recorded_at = utc_or_local_now_iso()
    if isinstance(raw_payload, dict):
        raw_payload = json.dumps(raw_payload)
    if isinstance(validation_flags, list):
        validation_flags = ",".join(validation_flags)
    if batch_id is None:
        active = get_active_batch(sample_id, include_demo=(is_demo == 1))
        batch_id = active["batch_id"] if active else None

    now = utc_or_local_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO sensor_readings (
                sample_id, batch_id, ph, temperature, tds, ec,
                data_source, is_demo, device_id, raw_payload, validation_flags,
                recorded_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sample_id,
                batch_id,
                ph,
                temperature,
                tds,
                ec,
                data_source,
                int(is_demo),
                device_id,
                raw_payload,
                validation_flags,
                recorded_at,
                now,
            ),
        )
        return int(cur.lastrowid)


def get_sensor_readings_df(
    sample_id: str | None = None,
    include_demo: bool = True,
    source_filter: str | None = None,
    limit: int | None = None,
) -> pd.DataFrame:
    query = """
        SELECT sr.*, s.name AS sample_name, s.short_name
        FROM sensor_readings sr
        JOIN samples s ON sr.sample_id = s.sample_id
        WHERE 1=1
    """
    params: list[Any] = []
    if sample_id:
        query += " AND sr.sample_id = ?"
        params.append(sample_id)
    if not include_demo:
        query += " AND sr.is_demo = 0 AND sr.data_source != 'demo'"
    if source_filter and source_filter != "All":
        query += " AND sr.data_source = ?"
        params.append(source_filter)
    query += " ORDER BY sr.recorded_at DESC, sr.id DESC"
    if limit is not None:
        query += " LIMIT ?"
        params.append(int(limit))

    with get_connection() as conn:
        df = pd.read_sql_query(query, conn, params=params)
    if not df.empty:
        df["recorded_at_dt"] = pd.to_datetime(df["recorded_at"], errors="coerce")
    return df


def get_latest_reading(sample_id: str | None = None, include_demo: bool = True) -> dict[str, Any] | None:
    df = get_sensor_readings_df(sample_id=sample_id, include_demo=include_demo, limit=1)
    if df.empty:
        return None
    row = df.iloc[0].to_dict()
    for k, v in list(row.items()):
        if pd.isna(v):
            row[k] = None
    return row


def get_latest_reading_per_sample(include_demo: bool = True) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for sample in get_all_samples():
        latest = get_latest_reading(sample_id=sample["sample_id"], include_demo=include_demo)
        if latest:
            result[sample["sample_id"]] = latest
    return result


def get_esp32_status(offline_minutes: int = 60) -> dict[str, Any]:
    """Return real ESP32 connectivity summary (never counts demo readings)."""
    with get_connection() as conn:
        total_esp = conn.execute(
            "SELECT COUNT(*) FROM sensor_readings WHERE data_source = 'ESP32' AND is_demo = 0"
        ).fetchone()[0]
        latest = conn.execute(
            """
            SELECT * FROM sensor_readings
            WHERE data_source = 'ESP32' AND is_demo = 0
            ORDER BY recorded_at DESC, id DESC
            LIMIT 1
            """
        ).fetchone()

    if not latest or total_esp == 0:
        return {
            "connected": False,
            "state": "not_connected",
            "label": "No Real ESP32 Data Yet",
            "total_esp32_readings": 0,
            "last_seen": None,
            "minutes_ago": None,
            "device_id": None,
            "sample_id": None,
        }

    try:
        last_dt = datetime.fromisoformat(latest["recorded_at"].replace("Z", "+00:00"))
        if last_dt.tzinfo is not None:
            last_dt = last_dt.replace(tzinfo=None)
        delta_min = (datetime.now() - last_dt).total_seconds() / 60.0
    except Exception:
        delta_min = None

    connected = delta_min is not None and delta_min <= offline_minutes
    return {
        "connected": connected,
        "state": "online" if connected else "stale",
        "label": "ESP32 Connected" if connected else "ESP32 Idle / Offline",
        "total_esp32_readings": total_esp,
        "last_seen": latest["recorded_at"],
        "minutes_ago": round(delta_min, 1) if delta_min is not None else None,
        "device_id": latest["device_id"] or "ESP32",
        "sample_id": latest["sample_id"],
    }


def get_data_source_counts() -> dict[str, int]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT data_source, COUNT(*) AS cnt FROM sensor_readings GROUP BY data_source"
        ).fetchall()
        counts = {"ESP32": 0, "manual": 0, "demo": 0}
        for r in rows:
            counts[r["data_source"]] = int(r["cnt"])
        return counts


# ---------------------------------------------------------------------------
# Observations & Structured QC Tags
# ---------------------------------------------------------------------------

def parse_qc_tags(raw: Any) -> list[str]:
    """Parse stored qc_tags (JSON list or comma-separated string) into a clean list."""
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(t).strip() for t in raw if str(t).strip()]
    text = str(raw).strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(t).strip() for t in parsed if str(t).strip()]
    except Exception:
        pass
    return [part.strip() for part in text.split(",") if part.strip()]


def evaluate_qc_tags(selected_tags: list[str] | str) -> tuple[str, int, str]:
    """Evaluate structured QC tags against Auto-Reject and Safe/Active rules.

    Rule: Selecting ANY Auto-Reject Tag sets qc_status = 'REJECTED' and
    bottling_locked = 1 even if pH looks normal.

    Returns:
        (qc_result, bottling_locked, qc_reason)
    """
    tags = parse_qc_tags(selected_tags)
    reject_set = set(QC_REJECT_TAGS)
    safe_set = set(QC_SAFE_TAGS)

    reject_hits = [t for t in tags if t in reject_set]
    if reject_hits:
        reason = "Auto-Reject QC tag(s): " + ", ".join(reject_hits)
        return "REJECTED", 1, reason

    if any(t in safe_set for t in tags):
        return "SAFE_ACTIVE", 0, ""

    return "PENDING", 0, ""


def _recalculate_batch_qc(conn: sqlite3.Connection, batch_id: str) -> tuple[str, int, str]:
    """Recompute a batch's qc_status and bottling_locked from all linked observations.

    Auto-Reject tags ALWAYS override even an APPROVED batch and lock bottling.
    Explicit APPROVED or HOLD states are preserved when no Auto-Reject tag exists.
    """
    existing = conn.execute(
        "SELECT qc_status, qc_reason, bottling_date FROM fermentation_batches WHERE batch_id = ?",
        (batch_id,),
    ).fetchone()
    prev_status = str(existing["qc_status"]).upper() if existing and existing["qc_status"] else "PENDING"
    prev_reason = str(existing["qc_reason"] or "") if existing else ""

    rows = conn.execute(
        "SELECT qc_tags, qc_result FROM observations WHERE batch_id = ? ORDER BY observed_at DESC, id DESC",
        (batch_id,),
    ).fetchall()
    reject_hits: list[str] = []
    has_safe = False
    reject_set = set(QC_REJECT_TAGS)
    for row in rows:
        tags = parse_qc_tags(row["qc_tags"])
        for t in tags:
            if t in reject_set and t not in reject_hits:
                reject_hits.append(t)
        if row["qc_result"] == "REJECTED" and not tags:
            if "Rejected QC observation" not in reject_hits:
                reject_hits.append("Rejected QC observation")
        if row["qc_result"] == "SAFE_ACTIVE":
            has_safe = True

    now = utc_or_local_now_iso()
    if reject_hits:
        qc_status = "REJECTED"
        locked = 1
        reason = "Auto-Reject QC tag(s): " + ", ".join(reject_hits)
    elif prev_status == "APPROVED":
        qc_status = "APPROVED"
        locked = 0
        reason = prev_reason
    elif prev_status == "HOLD":
        qc_status = "HOLD"
        locked = 1
        reason = prev_reason or "Batch placed on HOLD pending review"
    elif has_safe:
        qc_status = "SAFE_ACTIVE"
        locked = 0
        reason = ""
    else:
        qc_status = "PENDING"
        locked = 0
        reason = ""

    conn.execute(
        """
        UPDATE fermentation_batches
        SET qc_status = ?, bottling_locked = ?, qc_reason = ?, updated_at = ?
        WHERE batch_id = ?
        """,
        (qc_status, locked, reason, now, batch_id),
    )
    return qc_status, locked, reason


def set_batch_qc_status(
    batch_id: str,
    new_status: str,
    reason: str = "",
    bottling_date: str | None = None,
) -> tuple[bool, str]:
    """Explicitly set a batch's QC status (APPROVED, HOLD, SAFE_ACTIVE, PENDING, or REJECTED).

    Safety interlock: refuses to mark a batch APPROVED if ANY Auto-Reject
    observation is linked to it.
    """
    status = new_status.strip().upper()
    if status not in ("PENDING", "SAFE_ACTIVE", "HOLD", "APPROVED", "REJECTED"):
        return False, f"Invalid QC status: {new_status}"

    with get_connection() as conn:
        batch = conn.execute(
            "SELECT batch_id, bottling_date FROM fermentation_batches WHERE batch_id = ?",
            (batch_id,),
        ).fetchone()
        if not batch:
            return False, f"Batch '{batch_id}' not found."

        reject_rows = conn.execute(
            "SELECT qc_tags, qc_result FROM observations WHERE batch_id = ?",
            (batch_id,),
        ).fetchall()
        reject_set = set(QC_REJECT_TAGS)
        reject_hits: list[str] = []
        for row in reject_rows:
            for t in parse_qc_tags(row["qc_tags"]):
                if t in reject_set and t not in reject_hits:
                    reject_hits.append(t)
            if row["qc_result"] == "REJECTED" and not reject_hits:
                reject_hits.append("Rejected QC observation")

        if status == "APPROVED" and reject_hits:
            return False, (
                "Cannot approve batch while Auto-Reject QC tag(s) exist: "
                + ", ".join(reject_hits)
            )

        locked = 1 if status in ("HOLD", "REJECTED") else 0
        bdate = (
            bottling_date
            if bottling_date is not None
            else (datetime.now().date().isoformat() if status == "APPROVED" else (batch["bottling_date"] or ""))
        )
        now = utc_or_local_now_iso()
        conn.execute(
            """
            UPDATE fermentation_batches
            SET qc_status = ?, bottling_locked = ?, qc_reason = ?, bottling_date = ?, updated_at = ?
            WHERE batch_id = ?
            """,
            (status, locked, reason.strip(), bdate, now, batch_id),
        )
    return True, f"Batch `{batch_id}` updated to `qc_status = {status}`."


def find_batch_by_id(batch_id: str) -> dict[str, Any] | None:
    """Look up a fermentation batch by exact batch_id (case-insensitive) for QR URL scans."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM fermentation_batches WHERE UPPER(batch_id) = UPPER(?)",
            (batch_id.strip(),),
        ).fetchone()
        return dict(row) if row else None


def get_batch_qc_summary(sample_id: str, include_demo: bool = True) -> dict[str, Any]:
    """Return latest QC status, bottling lock, and triggered Auto-Reject tags for a sample."""
    active = get_active_batch(sample_id, include_demo=include_demo)
    with get_connection() as conn:
        if active:
            rows = conn.execute(
                "SELECT qc_tags, qc_result FROM observations WHERE batch_id = ? ORDER BY observed_at DESC, id DESC",
                (active["batch_id"],),
            ).fetchall()
        else:
            q = "SELECT qc_tags, qc_result FROM observations WHERE sample_id = ?"
            params: list[Any] = [sample_id]
            if not include_demo:
                q += " AND is_demo = 0 AND data_source != 'demo'"
            q += " ORDER BY observed_at DESC, id DESC"
            rows = conn.execute(q, params).fetchall()

    reject_set = set(QC_REJECT_TAGS)
    reject_tags: list[str] = []
    has_safe = False
    for r in rows:
        for t in parse_qc_tags(r["qc_tags"]):
            if t in reject_set and t not in reject_tags:
                reject_tags.append(t)
        if r["qc_result"] == "SAFE_ACTIVE":
            has_safe = True

    active_qc = str(active.get("qc_status") or "PENDING").upper() if active else "PENDING"
    b_date = str(active.get("bottling_date") or "") if active else ""

    if active_qc == "REJECTED" or reject_tags:
        return {
            "batch_id": active["batch_id"] if active else None,
            "qc_status": "REJECTED",
            "bottling_locked": True,
            "bottling_date": b_date,
            "qc_reason": (active.get("qc_reason") if active else "") or ("Auto-Reject QC tag(s): " + ", ".join(reject_tags) if reject_tags else "Auto-Reject QC tag logged"),
            "reject_tags": reject_tags,
        }
    if active and (active_qc == "HOLD" or int(active.get("bottling_locked") or 0) == 1):
        return {
            "batch_id": active["batch_id"],
            "qc_status": "HOLD",
            "bottling_locked": True,
            "bottling_date": b_date,
            "qc_reason": active.get("qc_reason") or "Batch placed on HOLD pending review",
            "reject_tags": [],
        }
    if active and active_qc == "APPROVED":
        return {
            "batch_id": active["batch_id"],
            "qc_status": "APPROVED",
            "bottling_locked": False,
            "bottling_date": b_date,
            "qc_reason": active.get("qc_reason") or "",
            "reject_tags": [],
        }
    if active_qc == "SAFE_ACTIVE" or has_safe:
        return {
            "batch_id": active["batch_id"] if active else None,
            "qc_status": "SAFE_ACTIVE",
            "bottling_locked": False,
            "bottling_date": b_date,
            "qc_reason": "",
            "reject_tags": [],
        }
    return {
        "batch_id": active["batch_id"] if active else None,
        "qc_status": "PENDING",
        "bottling_locked": False,
        "bottling_date": b_date,
        "qc_reason": "",
        "reject_tags": [],
    }


def insert_observation(
    sample_id: str,
    observed_at: str,
    colour: str = "",
    odour: str = "",
    gas_activity: str = "",
    notes: str = "",
    batch_id: str | None = None,
    data_source: str = "manual",
    is_demo: int = 0,
    qc_tags: list[str] | str = "",
) -> int:
    if batch_id is None:
        active = get_active_batch(sample_id, include_demo=(is_demo == 1))
        batch_id = active["batch_id"] if active else None
    tag_list = parse_qc_tags(qc_tags)
    qc_result, _, _ = evaluate_qc_tags(tag_list)
    stored_tags = json.dumps(tag_list) if tag_list else ""
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO observations (
                sample_id, batch_id, observed_at, colour, odour, qc_tags, qc_result,
                gas_activity, notes, data_source, is_demo, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sample_id,
                batch_id,
                observed_at,
                colour.strip(),
                odour.strip(),
                stored_tags,
                qc_result,
                gas_activity.strip(),
                notes.strip(),
                data_source,
                int(is_demo),
                now,
            ),
        )
        obs_id = int(cur.lastrowid)
        if batch_id:
            _recalculate_batch_qc(conn, batch_id)
        return obs_id


def get_observations_df(sample_id: str | None = None, include_demo: bool = True) -> pd.DataFrame:
    query = """
        SELECT o.*, s.name AS sample_name
        FROM observations o
        JOIN samples s ON o.sample_id = s.sample_id
        WHERE 1=1
    """
    params: list[Any] = []
    if sample_id:
        query += " AND o.sample_id = ?"
        params.append(sample_id)
    if not include_demo:
        query += " AND o.is_demo = 0 AND o.data_source != 'demo'"
    query += " ORDER BY o.observed_at DESC, o.id DESC"
    with get_connection() as conn:
        return pd.read_sql_query(query, conn, params=params)


def delete_observation(obs_id: int) -> None:
    with get_connection() as conn:
        row = conn.execute("SELECT batch_id FROM observations WHERE id = ?", (obs_id,)).fetchone()
        conn.execute("DELETE FROM observations WHERE id = ?", (obs_id,))
        if row and row["batch_id"]:
            _recalculate_batch_qc(conn, row["batch_id"])


# ---------------------------------------------------------------------------
# Chat & Voice History
# ---------------------------------------------------------------------------

def save_chat_message(session_channel: str, role: str, content: str, provider_used: str = "") -> int:
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO chat_history (session_channel, role, content, provider_used, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_channel, role, content, provider_used, now),
        )
        return int(cur.lastrowid)


def get_chat_history(session_channel: str = "chat", limit: int = 50) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM chat_history
                WHERE session_channel = ?
                ORDER BY id DESC
                LIMIT ?
            ) sub ORDER BY id ASC
            """,
            (session_channel, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def clear_chat_history(session_channel: str = "chat") -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM chat_history WHERE session_channel = ?", (session_channel,))


# ---------------------------------------------------------------------------
# Optional Lab Ion Verification (Future / Verified Assay)
# ---------------------------------------------------------------------------

def insert_lab_assay(
    sample_id: str,
    *,
    batch_id: str | None = None,
    nitrate_ammonium_n_mgl: float | None = None,
    soluble_p_mgl: float | None = None,
    potassium_k_mgl: float | None = None,
    sodium_na_mgl: float | None = None,
    chloride_cl_mgl: float | None = None,
    lab_name: str = "",
    assay_date: str = "",
    notes: str = "",
) -> int:
    """Save an optional ion-specific lab assay record.

    Defaults to 'Pending Lab Assay' unless at least one measured ion value
    (mg/L) is provided, preventing fabricated or blank verified claims.
    """
    vals = [nitrate_ammonium_n_mgl, soluble_p_mgl, potassium_k_mgl, sodium_na_mgl, chloride_cl_mgl]
    status = "Verified Assay" if any(v is not None for v in vals) else "Pending Lab Assay"
    now = utc_or_local_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO lab_ion_assays (
                sample_id, batch_id, assay_status,
                nitrate_ammonium_n_mgl, soluble_p_mgl, potassium_k_mgl,
                sodium_na_mgl, chloride_cl_mgl,
                lab_name, assay_date, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sample_id,
                batch_id or None,
                status,
                nitrate_ammonium_n_mgl,
                soluble_p_mgl,
                potassium_k_mgl,
                sodium_na_mgl,
                chloride_cl_mgl,
                lab_name.strip(),
                assay_date.strip(),
                notes.strip(),
                now,
            ),
        )
        return int(cur.lastrowid)


def get_lab_assays_df(sample_id: str | None = None) -> pd.DataFrame:
    query = """
        SELECT a.*, s.short_name AS sample_short
        FROM lab_ion_assays a
        JOIN samples s ON a.sample_id = s.sample_id
        WHERE 1=1
    """
    params: list[Any] = []
    if sample_id:
        query += " AND a.sample_id = ?"
        params.append(sample_id)
    query += " ORDER BY a.assay_date DESC, a.id DESC"
    with get_connection() as conn:
        return pd.read_sql_query(query, conn, params=params)


def get_latest_lab_assay(sample_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT * FROM lab_ion_assays
            WHERE sample_id = ?
            ORDER BY (assay_status = 'Verified Assay') DESC, assay_date DESC, id DESC
            LIMIT 1
            """,
            (sample_id,),
        ).fetchone()
        return dict(row) if row else None


def count_verified_lab_assays() -> int:
    with get_connection() as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) FROM lab_ion_assays WHERE assay_status = 'Verified Assay'"
            ).fetchone()[0]
        )


def delete_lab_assay(assay_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM lab_ion_assays WHERE id = ?", (assay_id,))
