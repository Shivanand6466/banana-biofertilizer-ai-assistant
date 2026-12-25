"""Automated Hardware Relay & Safety Lock logic for Banana2Bio IoT.

Two ESP32 control outputs:
  - Water Dilution Pump (GPIO 17):
      Turns ON automatically if TDS/EC exceeds the safe upper limit.
  - Bottling Solenoid Valve (GPIO 18):
      Automatically stays LOCKED (RED) if pH is out of range, TDS is out of
      range, or qc_status is HOLD/REJECTED; unlocks READY TO BOTTLE (GREEN)
      only when ALL checks pass.
"""

from __future__ import annotations

from typing import Any

LOCKED_QC_STATES = {"HOLD", "REJECTED"}


def evaluate_hardware_relays(
    ph: float | None,
    tds: float | None,
    qc_status: str | None = "PENDING",
    *,
    ph_low: float = 3.8,
    ph_high: float = 8.0,
    tds_low: float = 0.0,
    tds_high: float = 2500.0,
    bottling_locked: bool = False,
    pump_override: str = "AUTO",
    valve_override: str = "AUTO",
) -> dict[str, Any]:
    """Evaluate safe states for GPIO 17 (Dilution Pump) and GPIO 18 (Bottling Valve)."""
    qc_norm = str(qc_status or "PENDING").strip().upper()

    # Check 1: pH in safe range
    if ph is None:
        ph_ok = False
        ph_msg = "pH reading missing"
    elif ph < ph_low:
        ph_ok = False
        ph_msg = f"pH {ph:.2f} below safe min ({ph_low:.2f})"
    elif ph > ph_high:
        ph_ok = False
        ph_msg = f"pH {ph:.2f} above safe max ({ph_high:.2f})"
    else:
        ph_ok = True
        ph_msg = f"pH {ph:.2f} within safe range ({ph_low:.2f}–{ph_high:.2f})"

    # Check 2: TDS in safe range
    if tds is None:
        tds_ok = False
        tds_msg = "TDS reading missing"
        tds_exceeds_high = False
    elif tds > tds_high:
        tds_ok = False
        tds_exceeds_high = True
        tds_msg = f"TDS {tds:.0f} ppm exceeds safe upper limit ({tds_high:.0f} ppm)"
    elif tds < tds_low:
        tds_ok = False
        tds_exceeds_high = False
        tds_msg = f"TDS {tds:.0f} ppm below minimum ({tds_low:.0f} ppm)"
    else:
        tds_ok = True
        tds_exceeds_high = False
        tds_msg = f"TDS {tds:.0f} ppm within safe limit (≤ {tds_high:.0f} ppm)"

    # Check 3: QC status must NOT be HOLD or REJECTED (or externally locked)
    qc_blocked = bottling_locked or (qc_norm in LOCKED_QC_STATES)
    if qc_blocked:
        qc_ok = False
        effective_qc = qc_norm if qc_norm in LOCKED_QC_STATES else "REJECTED"
        qc_msg = f"qc_status is {effective_qc} (safety lock active)"
    else:
        qc_ok = True
        qc_msg = f"qc_status is {qc_norm} (no HOLD/REJECTED lock)"

    # Auto states
    pump_auto_on = tds_exceeds_high
    valve_auto_unlocked = ph_ok and tds_ok and qc_ok

    # Apply optional manual test overrides (for dry-run demos without liquid)
    p_ov = pump_override.upper()
    if p_ov == "ON":
        pump_on = True
        pump_mode = "MANUAL TEST"
    elif p_ov == "OFF":
        pump_on = False
        pump_mode = "MANUAL TEST"
    else:
        pump_on = pump_auto_on
        pump_mode = "AUTO"

    v_ov = valve_override.upper()
    if v_ov == "LOCKED":
        valve_unlocked = False
        valve_mode = "MANUAL TEST"
    elif v_ov == "UNLOCKED":
        valve_unlocked = True
        valve_mode = "MANUAL TEST"
    else:
        valve_unlocked = valve_auto_unlocked
        valve_mode = "AUTO"

    lock_reasons: list[str] = []
    if not ph_ok:
        lock_reasons.append(ph_msg)
    if not tds_ok:
        lock_reasons.append(tds_msg)
    if not qc_ok:
        lock_reasons.append(qc_msg)

    return {
        "dilution_pump_gpio17": {
            "gpio": 17,
            "name": "Water Dilution Pump",
            "is_on": pump_on,
            "auto_state": "ON" if pump_auto_on else "OFF",
            "state": "ON" if pump_on else "OFF",
            "mode": pump_mode,
            "reason": (
                tds_msg
                if pump_auto_on
                else (
                    f"Manual test override: forced {'ON' if pump_on else 'OFF'}"
                    if pump_mode != "AUTO"
                    else f"Standby — TDS {'within' if tds is not None else 'awaiting'} safe limit (≤ {tds_high:.0f} ppm)"
                )
            ),
            "tds_high_limit": tds_high,
        },
        "bottling_valve_gpio18": {
            "gpio": 18,
            "name": "Bottling Solenoid Valve",
            "is_unlocked": valve_unlocked,
            "auto_unlocked": valve_auto_unlocked,
            "state": "READY TO BOTTLE" if valve_unlocked else "LOCKED",
            "color": "GREEN" if valve_unlocked else "RED",
            "mode": valve_mode,
            "lock_reasons": lock_reasons,
            "checks": [
                {"label": "pH in safe range", "ok": ph_ok, "detail": ph_msg},
                {"label": "TDS/EC in safe limit", "ok": tds_ok, "detail": tds_msg},
                {"label": "QC status clear (not HOLD/REJECTED)", "ok": qc_ok, "detail": qc_msg},
            ],
        },
        "thresholds": {
            "ph_low": ph_low,
            "ph_high": ph_high,
            "tds_low": tds_low,
            "tds_high": tds_high,
        },
    }
