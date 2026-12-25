"""FastAPI routes for ESP32 IoT sensor ingestion and sample data access.

Supports:
  POST /api/sensor-data           - Ingest pH, temperature, TDS/EC readings
  GET  /api/sensor-data/{id}      - Retrieve stored readings for a sample
  GET  /api/samples               - List the 4 experimental formulations
  GET  /api/status                - ESP32 connectivity & data source counts
"""

from __future__ import annotations

import math
import os
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from database.db import (
    get_all_samples,
    get_batch_qc_summary,
    get_data_source_counts,
    get_esp32_status,
    get_ingredients,
    get_latest_reading_per_sample,
    get_sample,
    get_sensor_readings_df,
    get_settings,
    insert_sensor_reading,
    utc_or_local_now_iso,
)
from utils.relay_control import evaluate_hardware_relays

router = APIRouter(prefix="/api", tags=["IoT Sensors"])


class SensorPayload(BaseModel):
    """Incoming ESP32 or REST client sensor payload.

    Accepts missing or null values gracefully so a single disconnected probe
    does not drop valid measurements from the remaining probes.
    """

    model_config = ConfigDict(extra="allow")

    sample_id: str = Field(..., examples=["SAMPLE_01"])
    ph: float | str | None = Field(default=None, examples=[5.8])
    temperature: float | str | None = Field(default=None, examples=[29.5])
    tds: float | str | None = Field(default=None, examples=[450])
    ec: float | str | None = Field(default=None, examples=[0.9])
    timestamp: str | None = Field(default=None, examples=["2026-12-25T10:30:00"])
    device_id: str | None = Field(default="ESP32", examples=["ESP32-LAB-01"])
    batch_id: str | None = Field(default=None, examples=["BATCH-S01-2026"])


def _verify_api_key(x_api_key: str | None) -> None:
    expected = os.getenv("SENSOR_API_KEY", "").strip()
    if expected and x_api_key != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header.")


def _parse_float(value: Any, field_name: str, min_val: float, max_val: float, flags: list[str]) -> float | None:
    """Safely parse and range-check a sensor reading."""
    if value is None or (isinstance(value, str) and value.strip().lower() in ("", "null", "none", "nan", "err", "error")):
        flags.append(f"{field_name}_missing")
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        flags.append(f"{field_name}_invalid_format")
        return None
    if math.isnan(num) or math.isinf(num):
        flags.append(f"{field_name}_non_finite")
        return None
    # DS18B20 disconnected sentinel value is -127.0 C or 85.0 power-on reset
    if field_name == "temperature" and (num <= -126.0):
        flags.append("ds18b20_disconnected_sentinel")
        return None
    if num < min_val or num > max_val:
        flags.append(f"{field_name}_out_of_range({num})")
        return None
    return round(num, 3)


def _normalize_timestamp(raw_ts: str | None, flags: list[str]) -> str:
    if not raw_ts or not raw_ts.strip():
        flags.append("timestamp_server_assigned")
        return utc_or_local_now_iso()
    candidate = raw_ts.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(candidate)
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        return dt.replace(microsecond=0).isoformat()
    except ValueError:
        flags.append("timestamp_invalid_used_server_time")
        return utc_or_local_now_iso()


@router.post("/sensor-data", status_code=201)
def ingest_sensor_data(
    payload: SensorPayload,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> dict[str, Any]:
    """Validate and store a sensor reading from an ESP32 device in SQLite."""
    _verify_api_key(x_api_key)

    sample_id = payload.sample_id.strip().upper()
    sample = get_sample(sample_id)
    if sample is None:
        valid_ids = [s["sample_id"] for s in get_all_samples()]
        raise HTTPException(
            status_code=404,
            detail=f"Unknown sample_id '{sample_id}'. Valid values: {valid_ids}",
        )

    flags: list[str] = []
    ph_val = _parse_float(payload.ph, "ph", 0.0, 14.0, flags)
    temp_val = _parse_float(payload.temperature, "temperature", -10.0, 100.0, flags)
    tds_val = _parse_float(payload.tds, "tds", 0.0, 20000.0, flags)
    ec_val = _parse_float(payload.ec, "ec", 0.0, 40.0, flags)
    recorded_at = _normalize_timestamp(payload.timestamp, flags)

    if ph_val is None and temp_val is None and tds_val is None and ec_val is None:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "No valid sensor values found in payload; reading was not stored.",
                "validation_flags": flags,
            },
        )

    # Compute EC estimate ONLY if TDS was given and EC was absent, and flag it clearly
    if ec_val is None and tds_val is not None:
        settings = get_settings()
        try:
            factor = float(settings.get("ec_tds_factor", "0.5"))
            if factor > 0:
                ec_val = round(tds_val / (factor * 1000.0), 3)
                flags.append(f"ec_estimated_from_tds_factor_{factor}")
        except ValueError:
            pass

    reading_id = insert_sensor_reading(
        sample_id=sample_id,
        ph=ph_val,
        temperature=temp_val,
        tds=tds_val,
        ec=ec_val,
        data_source="ESP32",
        batch_id=payload.batch_id,
        device_id=(payload.device_id or "ESP32").strip(),
        raw_payload=payload.model_dump(),
        validation_flags=flags,
        recorded_at=recorded_at,
        is_demo=0,
    )

    settings = get_settings()
    qc_summary = get_batch_qc_summary(sample_id, include_demo=False)
    relay_outputs = evaluate_hardware_relays(
        ph=ph_val,
        tds=tds_val,
        qc_status=qc_summary["qc_status"],
        ph_low=float(settings.get("ph_alert_low", "3.8")),
        ph_high=float(settings.get("ph_alert_high", "8.0")),
        tds_high=float(settings.get("tds_alert_high", "2500.0")),
        bottling_locked=bool(qc_summary["bottling_locked"]),
    )

    return {
        "status": "stored",
        "reading_id": reading_id,
        "sample_id": sample_id,
        "data_source": "ESP32",
        "recorded_at": recorded_at,
        "stored_values": {
            "ph": ph_val,
            "temperature": temp_val,
            "tds": tds_val,
            "ec": ec_val,
        },
        "relay_outputs": relay_outputs,
        "validation_flags": flags,
        "note": (
            "TDS/EC is not an exact NPK measurement and sensor readings alone "
            "do not confirm fertilizer maturity or safety."
        ),
    }


@router.get("/relays/{sample_id}")
def get_relay_states(
    sample_id: str,
    include_demo: bool = Query(default=True),
) -> dict[str, Any]:
    """Return live evaluated GPIO 17 & GPIO 18 relay states for a sample."""
    sid = sample_id.strip().upper()
    if get_sample(sid) is None:
        raise HTTPException(status_code=404, detail=f"Unknown sample_id '{sid}'.")
    settings = get_settings()
    latest = get_latest_reading_per_sample(include_demo=include_demo).get(sid)
    qc_summary = get_batch_qc_summary(sid, include_demo=include_demo)
    relays = evaluate_hardware_relays(
        ph=float(latest["ph"]) if (latest and latest.get("ph") is not None) else None,
        tds=float(latest["tds"]) if (latest and latest.get("tds") is not None) else None,
        qc_status=qc_summary["qc_status"],
        ph_low=float(settings.get("ph_alert_low", "3.8")),
        ph_high=float(settings.get("ph_alert_high", "8.0")),
        tds_high=float(settings.get("tds_alert_high", "2500.0")),
        bottling_locked=bool(qc_summary["bottling_locked"]),
    )
    return {"sample_id": sid, "qc_status": qc_summary["qc_status"], "relay_outputs": relays}


@router.get("/samples")
def list_samples() -> dict[str, Any]:
    """Return all four experimental sample profiles with their ingredients."""
    samples = get_all_samples()
    for s in samples:
        s["ingredients"] = get_ingredients(s["sample_id"])
    return {"count": len(samples), "samples": samples}


@router.get("/sensor-data/{sample_id}")
def get_sample_readings(
    sample_id: str,
    include_demo: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=5000),
) -> dict[str, Any]:
    """Return stored sensor readings for a specific sample."""
    sid = sample_id.strip().upper()
    if get_sample(sid) is None:
        raise HTTPException(status_code=404, detail=f"Unknown sample_id '{sid}'.")
    df = get_sensor_readings_df(sample_id=sid, include_demo=include_demo, limit=limit)
    records = df.drop(columns=["recorded_at_dt"], errors="ignore").where(df.notna(), None).to_dict(orient="records")
    return {"sample_id": sid, "count": len(records), "readings": records}


@router.get("/status")
def system_status() -> dict[str, Any]:
    """Return real ESP32 connectivity status and counts grouped by data source."""
    settings = get_settings()
    offline_min = int(float(settings.get("esp32_offline_minutes", "60")))
    return {
        "esp32": get_esp32_status(offline_minutes=offline_min),
        "reading_counts_by_source": get_data_source_counts(),
    }
