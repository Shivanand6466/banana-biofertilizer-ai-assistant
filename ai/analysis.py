"""Rule-based fermentation analytics engine for Banana Bio-Fertilizer AI Assistant.

Clearly distinguishes:
  - Measured sensor values (ESP32 or manual) vs. clearly labelled DEMO values
  - Rule-based observations (heuristic trend explanations)
  - Machine learning predictions (gated in ai/prediction.py)
  - Laboratory-confirmed results (none unless entered/verified externally)

Never declares fertilizer safe, ready, or NPK-verified based solely on pH,
TDS/EC, or fermentation duration.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _compute_slope_per_day(times: pd.Series, values: pd.Series) -> float | None:
    """Compute linear trend slope (units per day) using NumPy polyfit."""
    valid = pd.DataFrame({"t": times, "v": values}).dropna()
    if len(valid) < 2:
        return None
    t_days = (valid["t"] - valid["t"].min()).dt.total_seconds() / 86400.0
    span = float(t_days.max() - t_days.min())
    if span < 0.05:  # Less than ~1.2 hours apart — slope would be noisy
        return None
    try:
        slope, _ = np.polyfit(t_days.to_numpy(dtype=float), valid["v"].to_numpy(dtype=float), 1)
        return float(round(slope, 3))
    except Exception:
        return None


def _summarize_metric(df_sorted: pd.DataFrame, col: str) -> dict[str, Any]:
    s = pd.to_numeric(df_sorted[col], errors="coerce").dropna()
    if s.empty:
        return {
            "count": 0,
            "missing": int(len(df_sorted)),
            "latest": None,
            "first": None,
            "min": None,
            "max": None,
            "mean": None,
            "std": None,
            "delta": None,
            "slope_per_day": None,
        }
    valid_df = df_sorted[df_sorted[col].notna()].copy()
    valid_df[col] = pd.to_numeric(valid_df[col], errors="coerce")
    first = float(valid_df[col].iloc[0])
    latest = float(valid_df[col].iloc[-1])
    slope = _compute_slope_per_day(valid_df["recorded_at_dt"], valid_df[col])
    return {
        "count": int(len(s)),
        "missing": int(len(df_sorted) - len(s)),
        "latest": round(latest, 3),
        "first": round(first, 3),
        "min": round(float(s.min()), 3),
        "max": round(float(s.max()), 3),
        "mean": round(float(s.mean()), 3),
        "std": round(float(s.std(ddof=1)), 3) if len(s) > 1 else 0.0,
        "delta": round(latest - first, 3),
        "slope_per_day": slope,
    }


def detect_anomalies(
    df: pd.DataFrame,
    settings: dict[str, str],
) -> list[dict[str, Any]]:
    """Flag threshold breaches and statistical IQR outliers across sensor readings."""
    if df.empty:
        return []

    ph_low = float(settings.get("ph_alert_low", "3.8"))
    ph_high = float(settings.get("ph_alert_high", "8.0"))
    temp_low = float(settings.get("temp_alert_low", "18.0"))
    temp_high = float(settings.get("temp_alert_high", "40.0"))
    tds_high = float(settings.get("tds_alert_high", "2500.0"))

    alerts: list[dict[str, Any]] = []

    for sample_id, group in df.groupby("sample_id"):
        g = group.sort_values("recorded_at_dt", ascending=True)

        # Threshold checks on each row
        for _, row in g.iterrows():
            src = row.get("data_source", "unknown")
            ts = str(row.get("recorded_at", ""))
            tag = "[DEMO] " if row.get("is_demo", 0) == 1 else ""

            ph = row.get("ph")
            if pd.notna(ph):
                if float(ph) < ph_low:
                    alerts.append({
                        "sample_id": sample_id,
                        "metric": "pH",
                        "value": round(float(ph), 2),
                        "recorded_at": ts,
                        "data_source": src,
                        "severity": "warning",
                        "type": "threshold",
                        "message": f"{tag}pH {float(ph):.2f} is below configured alert threshold ({ph_low}).",
                    })
                elif float(ph) > ph_high:
                    alerts.append({
                        "sample_id": sample_id,
                        "metric": "pH",
                        "value": round(float(ph), 2),
                        "recorded_at": ts,
                        "data_source": src,
                        "severity": "warning",
                        "type": "threshold",
                        "message": f"{tag}pH {float(ph):.2f} is above configured alert threshold ({ph_high}).",
                    })

            tds = row.get("tds")
            if pd.notna(tds) and float(tds) > tds_high:
                alerts.append({
                    "sample_id": sample_id,
                    "metric": "TDS (ppm)",
                    "value": round(float(tds), 1),
                    "recorded_at": ts,
                    "data_source": src,
                    "severity": "info",
                    "type": "threshold",
                    "message": f"{tag}TDS {float(tds):.0f} ppm exceeds configured threshold ({tds_high:.0f} ppm). Verify probe calibration.",
                })

        # Statistical IQR jump/outlier detection when enough samples exist
        for col, label in [("ph", "pH"), ("tds", "TDS (ppm)")]:
            s = pd.to_numeric(g[col], errors="coerce").dropna()
            if len(s) >= 6:
                q1, q3 = float(s.quantile(0.25)), float(s.quantile(0.75))
                iqr = q3 - q1
                if iqr > 0:
                    lower = q1 - 1.5 * iqr
                    upper = q3 + 1.5 * iqr
                    outliers = g[(pd.to_numeric(g[col], errors="coerce") < lower) | (pd.to_numeric(g[col], errors="coerce") > upper)]
                    for _, row in outliers.iterrows():
                        val = float(row[col])
                        tag = "[DEMO] " if row.get("is_demo", 0) == 1 else ""
                        alerts.append({
                            "sample_id": sample_id,
                            "metric": label,
                            "value": round(val, 2),
                            "recorded_at": str(row.get("recorded_at", "")),
                            "data_source": row.get("data_source", "unknown"),
                            "severity": "info",
                            "type": "iqr_outlier",
                            "message": f"{tag}Statistical outlier detected in {label}: {val:.2f} (outside IQR range [{lower:.2f}, {upper:.2f}]).",
                        })

    # Most recent first
    alerts.sort(key=lambda x: x["recorded_at"], reverse=True)
    return alerts


def analyze_sample(
    sample: dict[str, Any],
    df_sample: pd.DataFrame,
    settings: dict[str, str],
) -> dict[str, Any]:
    """Produce structured rule-based trend analysis for a single sample."""
    sid = sample["sample_id"]
    if df_sample.empty:
        return {
            "sample_id": sid,
            "sample_name": sample["name"],
            "has_data": False,
            "reading_count": 0,
            "demo_only": False,
            "sources": {},
            "metrics": {},
            "observations": [
                "No sensor readings are recorded for this sample yet. "
                "Add a manual reading or connect an ESP32 sensor node to begin trend analysis."
            ],
            "anomalies": [],
            "analysis_type": "rule-based (no measured data available)",
        }

    df_sorted = df_sample.sort_values("recorded_at_dt", ascending=True).copy()
    sources = df_sorted["data_source"].value_counts().to_dict()
    demo_only = set(sources.keys()) == {"demo"}

    metrics = {
        "ph": _summarize_metric(df_sorted, "ph"),
        "temperature": _summarize_metric(df_sorted, "temperature"),
        "tds": _summarize_metric(df_sorted, "tds"),
        "ec": _summarize_metric(df_sorted, "ec"),
    }

    obs: list[str] = []
    prefix = "[DEMO DATA] " if demo_only else ""

    # pH rule-based explanation
    ph = metrics["ph"]
    if ph["count"] >= 2 and ph["delta"] is not None:
        if ph["delta"] < -0.3:
            obs.append(
                f"{prefix}pH decreased by {abs(ph['delta']):.2f} units ({ph['first']:.2f} → {ph['latest']:.2f}), "
                "which is commonly consistent with organic acid production during active microbial fermentation."
            )
        elif ph["delta"] > 0.3:
            obs.append(
                f"{prefix}pH increased by {ph['delta']:.2f} units ({ph['first']:.2f} → {ph['latest']:.2f}). "
                "Possible factors include alkaline ingredients (such as wood ash), buffering effects, ammonia release, or probe drift."
            )
        else:
            obs.append(
                f"{prefix}pH has stayed relatively steady around {ph['mean']:.2f} (latest {ph['latest']:.2f}, Δ {ph['delta']:+.2f})."
            )
        if sid == "SAMPLE_03" and ph["first"] >= 6.8:
            obs.append(
                f"{prefix}Batch M7–8 includes measured wood ash, which adds K & Ca with 0 N and raises pH compared with the other formulations."
            )
    elif ph["count"] == 1:
        obs.append(f"{prefix}Only one pH reading ({ph['latest']:.2f}) is available — more time points are needed to determine a trend.")
    else:
        obs.append(f"{prefix}No pH readings recorded yet.")

    # TDS/EC rule-based explanation (strict disclaimer!)
    tds = metrics["tds"]
    if tds["count"] >= 2 and tds["delta"] is not None:
        if tds["delta"] > 50:
            obs.append(
                f"{prefix}TDS rose by +{tds['delta']:.0f} ppm ({tds['first']:.0f} → {tds['latest']:.0f} ppm), "
                "suggesting more dissolved conductive ions/solubles entering solution. Note: TDS is NOT a direct NPK measurement."
            )
        elif tds["delta"] < -50:
            obs.append(
                f"{prefix}TDS dropped by {tds['delta']:.0f} ppm ({tds['first']:.0f} → {tds['latest']:.0f} ppm). "
                "Possible causes include precipitation, microbial uptake, dilution, or sensor calibration drift."
            )
        else:
            obs.append(
                f"{prefix}TDS stayed relatively steady (mean {tds['mean']:.0f} ppm, latest {tds['latest']:.0f} ppm). "
                "Reminder: TDS does not identify specific N, P, or K levels."
            )
    elif tds["count"] == 1:
        obs.append(f"{prefix}Single TDS reading recorded: {tds['latest']:.0f} ppm (not an exact NPK value).")

    anomalies = detect_anomalies(df_sorted, settings)

    return {
        "sample_id": sid,
        "sample_name": sample["name"],
        "has_data": True,
        "reading_count": int(len(df_sorted)),
        "demo_only": demo_only,
        "sources": sources,
        "metrics": metrics,
        "observations": obs,
        "anomalies": anomalies,
        "analysis_type": "rule-based heuristic analysis",
    }


def build_comparison_dataframe(
    samples: list[dict[str, Any]],
    df_all: pd.DataFrame,
    settings: dict[str, str],
) -> pd.DataFrame:
    """Build a side-by-side comparison table across all four experimental formulations."""
    rows: list[dict[str, Any]] = []
    for sample in samples:
        sid = sample["sample_id"]
        sub = df_all[df_all["sample_id"] == sid] if not df_all.empty else pd.DataFrame()
        info = analyze_sample(sample, sub, settings)
        m = info["metrics"]
        sources = ", ".join(f"{k}:{v}" for k, v in info["sources"].items()) if info["sources"] else "None"
        rows.append({
            "Sample ID": sid,
            "Formulation": sample["short_name"],
            "Target Crop Stage": sample["crop_growth_stage"],
            "Fermentation Duration": "12–15 days",
            "Readings": info["reading_count"],
            "Data Sources": sources,
            "Latest pH": m["ph"]["latest"] if m else None,
            "pH Δ": m["ph"]["delta"] if m else None,
            "Latest TDS (ppm)": m["tds"]["latest"] if m else None,
            "TDS Δ (ppm)": m["tds"]["delta"] if m else None,
            "Latest EC (mS/cm)": m["ec"]["latest"] if m else None,
        })
    return pd.DataFrame(rows)


def generate_dashboard_observations(
    samples: list[dict[str, Any]],
    df_all: pd.DataFrame,
    settings: dict[str, str],
) -> list[dict[str, str]]:
    """Generate concise rule-based observation cards for the Home Dashboard."""
    observations: list[dict[str, str]] = []
    if df_all.empty:
        observations.append({
            "badge": "Info",
            "title": "Waiting for Sensor Readings",
            "body": (
                "No readings are stored yet. Connect an ESP32 sensor node to POST /api/sensor-data, "
                "enter manual readings on the Sample Monitoring page, or load clearly labelled demo data in Settings."
            ),
        })
        return observations

    sources = set(df_all["data_source"].unique())
    if sources == {"demo"}:
        observations.append({
            "badge": "DEMO DATA ONLY",
            "title": "Illustrative Demo Readings Active",
            "body": (
                "All currently visible trends come from clearly labelled DEMO data for UI verification — "
                "not live ESP32 hardware readings or laboratory test results."
            ),
        })

    # Find lowest & highest latest pH
    latest_per_sample = (
        df_all.sort_values("recorded_at_dt", ascending=True)
        .groupby("sample_id", as_index=False)
        .last()
    )
    ph_valid = latest_per_sample.dropna(subset=["ph"])
    if len(ph_valid) >= 2:
        low_row = ph_valid.loc[ph_valid["ph"].idxmin()]
        high_row = ph_valid.loc[ph_valid["ph"].idxmax()]
        tag = "[DEMO] " if (low_row["is_demo"] == 1 or high_row["is_demo"] == 1) else ""
        observations.append({
            "badge": "Rule-Based",
            "title": f"pH Spread Across Samples ({low_row['ph']:.2f} – {high_row['ph']:.2f})",
            "body": (
                f"{tag}{low_row['sample_id']} ({low_row['short_name']}) currently has the lowest latest pH "
                f"({low_row['ph']:.2f}), while {high_row['sample_id']} ({high_row['short_name']}) has the highest "
                f"({high_row['ph']:.2f}). Formulation differences (e.g., peels vs. wood ash) can influence buffering and acidity."
            ),
        })

    tds_valid = latest_per_sample.dropna(subset=["tds"])
    if len(tds_valid) >= 2:
        max_tds = tds_valid.loc[tds_valid["tds"].idxmax()]
        tag = "[DEMO] " if max_tds["is_demo"] == 1 else ""
        observations.append({
            "badge": "Rule-Based",
            "title": f"Highest Dissolved Solids: {max_tds['sample_id']}",
            "body": (
                f"{tag}{max_tds['sample_id']} shows the highest latest TDS ({max_tds['tds']:.0f} ppm). "
                "TDS reflects total dissolved conductive ions — it cannot confirm exact N, P, or K content."
            ),
        })

    anomalies = detect_anomalies(df_all, settings)
    if anomalies:
        observations.append({
            "badge": f"{len(anomalies)} Flag(s)",
            "title": "Outliers / Threshold Flags Detected",
            "body": f"Most recent flag ({anomalies[0]['sample_id']}): {anomalies[0]['message']}",
        })

    observations.append({
        "badge": "Scientific Note",
        "title": "Maturity & Safety Require Lab Verification",
        "body": (
            "Sensor readings (pH, temperature, TDS/EC) monitor process behaviour only. "
            "Do not declare any batch ready, safe, or NPK-verified without laboratory testing."
        ),
    })
    return observations
