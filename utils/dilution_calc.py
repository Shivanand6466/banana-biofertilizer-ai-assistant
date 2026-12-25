"""Smart Dilution & Dosage Calculator and Crop/Soil Compatibility Rules.

NOTE:
- Recommended dilution ratios are conservative starting guidelines for
  experimental fermented banana-waste bio-liquids (NOT lab-certified NPK dosages).
- Always run a small leaf patch test before wide foliar spraying, and confirm
  nutrient ratios with a laboratory assay.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

CROPS = ["Banana", "Paddy", "Vegetables", "Chilli", "Pulses"]

GROWTH_STAGES = [
    "Seedling / Establishment",
    "Active Vegetative",
    "Flowering / Shooting",
    "Fruiting / Bunch Filling",
]

SOIL_TYPES = [
    "Neutral (pH 6.5–7.5)",
    "Slightly Acidic (pH < 6.5)",
    "Alkaline / High-pH (pH > 7.5)",
]

PRIMARY_MINERAL_PROFILES: dict[str, str] = {
    "SAMPLE_01": "N/K-leaning, low soluble P (pair with basal P at planting)",
    "SAMPLE_02": "Balanced N + K vegetative boost (low soluble P)",
    "SAMPLE_03": "K + Ca boost (wood ash adds K & Ca with 0 N and raises pH)",
    "SAMPLE_04": "Potassium-dominant (K-leaning) finishing feed (low soluble P)",
}

# Base conservative dilution rates (mL of bio-liquid per 1 L of water) by crop
_BASE_RATES: dict[str, dict[str, float]] = {
    "Banana":     {"foliar": 15.0, "drench": 30.0},
    "Paddy":      {"foliar": 12.0, "drench": 25.0},
    "Vegetables": {"foliar": 10.0, "drench": 20.0},
    "Chilli":     {"foliar": 8.0,  "drench": 20.0},
    "Pulses":     {"foliar": 8.0,  "drench": 18.0},
}

# Stage adjustment multiplier (gentler for seedlings, standard for active/reproductive)
_STAGE_MULT: dict[str, float] = {
    "Seedling / Establishment": 0.65,
    "Active Vegetative": 1.00,
    "Flowering / Shooting": 1.00,
    "Fruiting / Bunch Filling": 1.15,
}

# Approximate standard spray tank volume (Liters) per acre for soil drench / foliar estimate
_LITERS_PER_ACRE: dict[str, dict[str, float]] = {
    "Banana":     {"foliar": 180.0, "drench": 250.0},
    "Paddy":      {"foliar": 160.0, "drench": 200.0},
    "Vegetables": {"foliar": 150.0, "drench": 200.0},
    "Chilli":     {"foliar": 150.0, "drench": 200.0},
    "Pulses":     {"foliar": 120.0, "drench": 160.0},
}


def compute_completion_date(batch: dict[str, Any] | None) -> str:
    """Return bottling date if recorded, else projected completion date from start + planned days."""
    if not batch:
        return "—"
    b_date = str(batch.get("bottling_date") or "").strip()
    if b_date:
        return b_date[:10]
    start = str(batch.get("fermentation_start_date") or "").strip()
    days = int(batch.get("actual_fermentation_days") or batch.get("planned_fermentation_days") or 14)
    if start:
        try:
            d0 = date.fromisoformat(start[:10])
            return (d0 + timedelta(days=days)).isoformat()
        except Exception:
            return start[:10]
    return "—"


def get_primary_mineral_profile(sample_id: str | None) -> str:
    return PRIMARY_MINERAL_PROFILES.get(
        str(sample_id or ""),
        "N/K-leaning experimental profile (lab assay required for NPK)",
    )


def calculate_dilution_dosage(
    *,
    sample_id: str,
    crop: str,
    growth_stage: str,
    soil_type: str,
    tank_volume_l: float = 16.0,
    land_area_acres: float = 0.0,
    tds_ppm: float | None = None,
    ph_val: float | None = None,
) -> dict[str, Any]:
    """Compute foliar spray & soil drench dosage (mL/L and total mL) + safety warnings."""
    base = _BASE_RATES.get(crop, _BASE_RATES["Banana"])
    mult = _STAGE_MULT.get(growth_stage, 1.0)

    # Extra gentle dilution for high-ash M7-8 or high TDS (> 1500 ppm)
    safety_factor = 1.0
    if sample_id == "SAMPLE_03":
        safety_factor *= 0.85
    if tds_ppm is not None and tds_ppm > 1500:
        safety_factor *= 0.75

    foliar_ml_per_l = round(max(4.0, base["foliar"] * mult * safety_factor), 1)
    drench_ml_per_l = round(max(8.0, base["drench"] * mult * safety_factor), 1)

    tank_l = max(1.0, float(tank_volume_l))
    foliar_tank_ml = round(foliar_ml_per_l * tank_l)
    drench_tank_ml = round(drench_ml_per_l * tank_l)

    acre_info: dict[str, float] | None = None
    if land_area_acres and land_area_acres > 0:
        lpa = _LITERS_PER_ACRE.get(crop, _LITERS_PER_ACRE["Banana"])
        f_water = round(lpa["foliar"] * land_area_acres)
        d_water = round(lpa["drench"] * land_area_acres)
        acre_info = {
            "foliar_water_l": f_water,
            "foliar_product_ml": round(f_water * foliar_ml_per_l),
            "drench_water_l": d_water,
            "drench_product_ml": round(d_water * drench_ml_per_l),
        }

    warnings: list[dict[str, str]] = []

    # High-ash M7-8 warnings
    if sample_id == "SAMPLE_03":
        if "Alkaline" in soil_type:
            warnings.append({
                "level": "danger",
                "title": "Incompatible Soil Warning (Alkaline Soil + High-Ash M7–8)",
                "detail": (
                    "Batch M7–8 contains measured wood ash (K + Ca, 0 N), which raises pH further. "
                    "Avoid using on alkaline / high-pH soils (> 7.5) because it can lock out iron, zinc, and phosphorus."
                ),
            })
        if growth_stage == "Seedling / Establishment":
            warnings.append({
                "level": "warning",
                "title": "Not Ideal for Seedlings (High-Ash M7–8)",
                "detail": (
                    "High-ash Batch M7–8 supplies K & Ca with zero N and is stronger in alkalinity. "
                    "Prefer gentler dilution or Batch M1–3 for seedling establishment."
                ),
            })
        if crop == "Pulses":
            warnings.append({
                "level": "warning",
                "title": "Caution on Pulses (High-Ash M7–8)",
                "detail": (
                    "Pulses are sensitive to high-pH root zones; keep application diluted, avoid foliar spray on tender shoots, "
                    "and test soil pH before applying M7–8."
                ),
            })

    # M1-3 basal phosphorus reminder
    if sample_id == "SAMPLE_01":
        warnings.append({
            "level": "warning",
            "title": "Pair with Basal Phosphorus (Low Soluble P in M1–3)",
            "detail": (
                "Batch M1–3 is N/K-leaning and low in soluble phosphorus. "
                "Pair with a recommended basal P source (e.g., composted rock phosphate / DAP per soil test) at planting or early establishment."
            ),
        })
        if growth_stage == "Fruiting / Bunch Filling":
            warnings.append({
                "level": "warning",
                "title": "Stage Mismatch (M1–3 at Fruiting Stage)",
                "detail": "Batch M1–3 leans toward vegetative N & K; for bunch filling / fruiting, Batch M9–10 is better aligned.",
            })

    # M9-10 stage mismatch
    if sample_id == "SAMPLE_04" and growth_stage == "Seedling / Establishment":
        warnings.append({
            "level": "warning",
            "title": "Stage Mismatch (Potassium-Dominant M9–10 on Seedlings)",
            "detail": "Batch M9–10 is a finishing feed designed for late bunch filling; young seedlings need balanced establishment nutrition.",
        })

    # High TDS warning
    if tds_ppm is not None and tds_ppm > 1500:
        warnings.append({
            "level": "warning",
            "title": f"High TDS Detected ({tds_ppm:.0f} ppm) — Dilution Auto-Reduced",
            "detail": "Dosage has been reduced by 25% to lower leaf-burn risk. Always check with a small patch test first.",
        })

    # Chilli / Vegetables flowering foliar caution
    if crop in ("Chilli", "Vegetables") and growth_stage == "Flowering / Shooting":
        warnings.append({
            "level": "info",
            "title": "Gentle Foliar Timing",
            "detail": f"For flowering {crop.lower()}, apply foliar spray only in early morning or late evening — avoid open blossoms and midday sun.",
        })

    # Extreme pH advisory
    if ph_val is not None and (ph_val < 3.8 or ph_val > 8.0):
        warnings.append({
            "level": "danger",
            "title": f"Unusual Batch pH ({ph_val:.2f})",
            "detail": "Batch pH is outside the typical 3.8–8.0 operating window. Do NOT apply before checking calibration and lab safety.",
        })

    # Always include honest NPK reminder
    warnings.append({
        "level": "info",
        "title": "Lab Assay Reminder",
        "detail": "Rates above are conservative starting dilutions for experimental banana-waste liquid fertilizer — not exact NPK prescriptions.",
    })

    return {
        "foliar_ml_per_l": foliar_ml_per_l,
        "drench_ml_per_l": drench_ml_per_l,
        "tank_volume_l": tank_l,
        "foliar_tank_ml": foliar_tank_ml,
        "drench_tank_ml": drench_tank_ml,
        "acre_info": acre_info,
        "warnings": warnings,
    }
