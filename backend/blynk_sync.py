"""Blynk IoT Cloud bridge for pulling real ESP32 readings into Banana2Bio IoT.

Reads the Blynk Auth Token strictly from environment variable `BLYNK_AUTH_TOKEN`
(saved in local gitignored `.env`). Non-secret configuration (server host, virtual
pins, target sample ID, device label) is stored in SQLite `user_settings`.

Never fabricates sensor readings and never logs or prints raw auth tokens.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv, set_key

from backend.sensor_routes import SensorPayload, ingest_sensor_data
from database.db import get_settings, update_setting

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"

BLYNK_SERVERS = [
    "blr1.blynk.cloud",   # India (Bangalore) — common default
    "blynk.cloud",        # Global auto-routing
    "sgp1.blynk.cloud",   # Singapore
    "fra1.blynk.cloud",   # Frankfurt
    "lon1.blynk.cloud",   # London
    "ny3.blynk.cloud",    # New York
]

_PIN_RE = re.compile(r"^V\d{1,3}$", re.IGNORECASE)


def _normalize_pin(pin: str | None) -> str:
    p = (pin or "").strip().upper()
    if not p:
        return ""
    if p.isdigit():
        p = f"V{p}"
    return p if _PIN_RE.match(p) else ""


def _read_token() -> str:
    load_dotenv(ENV_PATH, override=False)
    return os.getenv("BLYNK_AUTH_TOKEN", "").strip()


def get_blynk_config() -> dict[str, Any]:
    """Return current non-secret Blynk config plus boolean `has_token`."""
    settings = get_settings()
    server = settings.get("blynk_server", "blr1.blynk.cloud").strip() or "blr1.blynk.cloud"
    if server not in BLYNK_SERVERS:
        server = "blr1.blynk.cloud"
    return {
        "server": server,
        "ph_pin": _normalize_pin(settings.get("blynk_ph_pin", "V0")) or "V0",
        "tds_pin": _normalize_pin(settings.get("blynk_tds_pin", "V1")) or "V1",
        "relay_pin": _normalize_pin(settings.get("blynk_relay_pin", "")),
        "sample_id": settings.get("blynk_sample_id", "SAMPLE_01").strip().upper() or "SAMPLE_01",
        "device_id": settings.get("blynk_device_id", "BLYNK-ESP32").strip() or "BLYNK-ESP32",
        "has_token": bool(_read_token()),
    }


def save_blynk_config(
    server: str,
    ph_pin: str,
    tds_pin: str,
    relay_pin: str,
    sample_id: str,
    device_id: str,
    auth_token: str = "",
) -> dict[str, Any]:
    """Persist non-secret Blynk settings to SQLite and optional token to local `.env`."""
    clean_server = server.strip().lower()
    if clean_server not in BLYNK_SERVERS:
        raise ValueError(f"Unsupported Blynk server '{server}'. Choose one of: {BLYNK_SERVERS}")

    clean_ph = _normalize_pin(ph_pin)
    clean_tds = _normalize_pin(tds_pin)
    clean_relay = _normalize_pin(relay_pin) if (relay_pin or "").strip() else ""
    if not clean_ph and not clean_tds:
        raise ValueError("Specify at least one valid Virtual Pin (e.g. V0 for pH or V1 for TDS).")

    update_setting("blynk_server", clean_server)
    update_setting("blynk_ph_pin", clean_ph or "V0")
    update_setting("blynk_tds_pin", clean_tds or "V1")
    update_setting("blynk_relay_pin", clean_relay)
    update_setting("blynk_sample_id", (sample_id or "SAMPLE_01").strip().upper())
    update_setting("blynk_device_id", (device_id or "BLYNK-ESP32").strip())

    tok = (auth_token or "").strip()
    if tok:
        if not ENV_PATH.exists():
            ENV_PATH.write_text("", encoding="utf-8")
        set_key(str(ENV_PATH), "BLYNK_AUTH_TOKEN", tok)
        os.environ["BLYNK_AUTH_TOKEN"] = tok

    return get_blynk_config()


def _blynk_get(server: str, endpoint: str, params: dict[str, str], timeout: float = 6.0) -> httpx.Response:
    url = f"https://{server}/external/api/{endpoint}"
    return httpx.get(url, params=params, timeout=timeout)


def _format_blynk_error(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "Timed out contacting Blynk Cloud. Check internet access or server region."
    if isinstance(exc, httpx.HTTPError):
        return f"Could not reach Blynk Cloud ({type(exc).__name__}). Ensure outbound HTTPS access is allowed."
    return str(exc)


def _extract_single_value(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if raw is None:
        return None
    text = str(raw).strip()
    return text if text != "" else None


def check_blynk_connection() -> dict[str, Any]:
    """Check whether the configured Blynk device is currently online."""
    cfg = get_blynk_config()
    token = _read_token()
    if not token:
        return {"ok": False, "online": False, "message": "BLYNK_AUTH_TOKEN is not set yet."}

    try:
        resp = _blynk_get(cfg["server"], "isHardwareConnected", {"token": token})
    except Exception as exc:
        return {"ok": False, "online": False, "message": _format_blynk_error(exc)}

    if resp.status_code == 400:
        return {"ok": False, "online": False, "message": "Blynk rejected the token (HTTP 400). Check your Auth Token and server region."}
    if resp.status_code != 200:
        return {"ok": False, "online": False, "message": f"Blynk returned HTTP {resp.status_code}."}

    body = resp.text.strip().lower()
    online = body == "true"
    msg = (
        f"Blynk Cloud connected — ESP32 device is **ONLINE** on `{cfg['server']}`."
        if online
        else f"Token accepted by `{cfg['server']}`, but ESP32 hardware is currently **OFFLINE** in Blynk."
    )
    return {"ok": True, "online": online, "message": msg}


def push_relay_to_blynk(pin: str, turn_on: bool) -> dict[str, Any]:
    """Optional: write 1 (UNLOCK/ON) or 0 (LOCK/OFF) to a Blynk virtual pin."""
    cfg = get_blynk_config()
    token = _read_token()
    clean_pin = _normalize_pin(pin)
    if not token or not clean_pin:
        return {"ok": False, "message": "Missing Blynk token or relay virtual pin."}
    val = "1" if turn_on else "0"
    try:
        resp = _blynk_get(cfg["server"], "update", {"token": token, clean_pin: val})
    except Exception as exc:
        return {"ok": False, "message": _format_blynk_error(exc)}
    if resp.status_code == 200:
        return {"ok": True, "message": f"Updated Blynk `{clean_pin}` → `{val}`."}
    return {"ok": False, "message": f"Blynk relay update returned HTTP {resp.status_code}."}


def sync_from_blynk(push_relay: bool = False) -> dict[str, Any]:
    """Fetch live pH & TDS virtual pins from Blynk Cloud and store in SQLite."""
    cfg = get_blynk_config()
    token = _read_token()
    if not token:
        return {"ok": False, "message": "BLYNK_AUTH_TOKEN is missing. Enter it in the form below (saved locally to `.env`)."}

    pins_to_fetch = [p for p in [cfg["ph_pin"], cfg["tds_pin"]] if p]
    if not pins_to_fetch:
        return {"ok": False, "message": "Configure at least one Virtual Pin (pH or TDS) first."}

    # Canonical Blynk HTTP API format: ?token=<AUTH_TOKEN>&V0&V1
    from urllib.parse import quote
    pin_query = "&".join(pins_to_fetch)
    url = f"https://{cfg['server']}/external/api/get?token={quote(token, safe='')}&{pin_query}"

    try:
        resp = httpx.get(url, timeout=6.0)
    except Exception as exc:
        return {"ok": False, "message": _format_blynk_error(exc)}

    if resp.status_code == 400:
        return {"ok": False, "message": "Blynk rejected the request (HTTP 400). Verify your Auth Token, server region, and Virtual Pins."}
    if resp.status_code != 200:
        return {"ok": False, "message": f"Blynk returned HTTP {resp.status_code}."}

    # Blynk returns JSON object when multiple pins requested, or plain scalar/array for one pin
    raw_ph: str | None = None
    raw_tds: str | None = None
    try:
        data = resp.json()
        if isinstance(data, dict):
            raw_ph = _extract_single_value(data.get(cfg["ph_pin"]))
            raw_tds = _extract_single_value(data.get(cfg["tds_pin"]))
        else:
            single = _extract_single_value(data)
            if len(pins_to_fetch) == 1:
                if pins_to_fetch[0] == cfg["ph_pin"]:
                    raw_ph = single
                else:
                    raw_tds = single
    except Exception:
        single = _extract_single_value(resp.text)
        if cfg["ph_pin"] and not cfg["tds_pin"]:
            raw_ph = single
        elif cfg["tds_pin"] and not cfg["ph_pin"]:
            raw_tds = single
        else:
            return {"ok": False, "message": "Unexpected response format from Blynk Cloud."}

    if raw_ph is None and raw_tds is None:
        return {"ok": False, "message": f"Blynk returned empty values for {pins_to_fetch}. Make sure your ESP32 has written to those virtual pins."}

    payload = SensorPayload(
        sample_id=cfg["sample_id"],
        device_id=cfg["device_id"],
        ph=raw_ph,
        tds=raw_tds,
    )
    try:
        stored = ingest_sensor_data(payload, x_api_key=os.getenv("SENSOR_API_KEY", "").strip() or None)
    except Exception as exc:
        detail = getattr(exc, "detail", str(exc))
        return {"ok": False, "message": f"Blynk values failed validation ({raw_ph=}, {raw_tds=}): {detail}"}

    relay_note = ""
    if push_relay and cfg["relay_pin"]:
        unlock = bool(stored["relay_outputs"]["bottling_valve_gpio18"]["is_unlocked"])
        r_res = push_relay_to_blynk(cfg["relay_pin"], unlock)
        relay_note = f" · Relay sync: {r_res['message']}"

    vals = stored["stored_values"]
    return {
        "ok": True,
        "result": stored,
        "message": (
            f"Synced real ESP32 reading from Blynk (`{cfg['server']}`) → `{cfg['sample_id']}`: "
            f"pH={vals['ph'] if vals['ph'] is not None else '—'}, "
            f"TDS={vals['tds'] if vals['tds'] is not None else '—'} ppm.{relay_note}"
        ),
    }
