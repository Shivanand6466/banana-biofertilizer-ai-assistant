"""Future-ready Machine Learning pipeline (Scikit-learn) for fermentation analytics.

STRICT SCIENTIFIC SAFEGUARD:
  - Does NOT train models on fabricated/demo data or only 4 sample records.
  - ML predictions remain gated until sufficient REAL, labelled batch data
    has been collected and validated by laboratory or expert ground truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

# Minimum real data thresholds before unlocking ML training/prediction
MIN_REAL_BATCHES = 20
MIN_REAL_READINGS = 200
MIN_CLASSES = 2


@dataclass
class MLReadinessStatus:
    ready_for_training: bool
    real_reading_count: int
    real_batch_count: int
    demo_reading_count: int
    min_readings_required: int
    min_batches_required: int
    reason: str
    supported_future_models: list[str]


def get_ml_readiness(df_all: pd.DataFrame, batches: list[dict[str, Any]]) -> MLReadinessStatus:
    """Evaluate whether enough REAL non-demo data exists to train ML models."""
    if df_all.empty:
        real_readings = 0
        demo_readings = 0
    else:
        real_readings = int(((df_all["is_demo"] == 0) & (df_all["data_source"] != "demo")).sum())
        demo_readings = int(((df_all["is_demo"] == 1) | (df_all["data_source"] == "demo")).sum())

    real_batches = sum(1 for b in batches if int(b.get("is_demo", 0)) == 0)
    ready = real_readings >= MIN_REAL_READINGS and real_batches >= MIN_REAL_BATCHES

    if ready:
        reason = (
            "Minimum real data count met. Ensure each batch also carries verified "
            "stage/quality labels from laboratory or expert protocols before fitting models."
        )
    else:
        reason = (
            f"ML training is intentionally LOCKED to prevent misleading predictions. "
            f"Currently collected: {real_readings}/{MIN_REAL_READINGS} real sensor readings and "
            f"{real_batches}/{MIN_REAL_BATCHES} real batches "
            f"({demo_readings} demo readings excluded)."
        )

    return MLReadinessStatus(
        ready_for_training=ready,
        real_reading_count=real_readings,
        real_batch_count=real_batches,
        demo_reading_count=demo_readings,
        min_readings_required=MIN_REAL_READINGS,
        min_batches_required=MIN_REAL_BATCHES,
        reason=reason,
        supported_future_models=[
            "Random Forest Classifier (experimental fermentation stage)",
            "XGBoost Classifier (optional plugin, nutrient/stage modelling with lab labels)",
            "Isolation Forest (unsupervised sensor drift & anomaly detection)",
            "Ridge / Random Forest Regressor (time-series trend forecasting)",
        ],
    )


def extract_batch_features(df_real: pd.DataFrame) -> pd.DataFrame:
    """Extract tabular feature matrix per real batch for future Scikit-learn pipelines.

    Strictly drops demo rows before computing features.
    """
    if df_real.empty:
        return pd.DataFrame()
    clean = df_real[(df_real["is_demo"] == 0) & (df_real["data_source"] != "demo")].copy()
    if clean.empty or "batch_id" not in clean.columns:
        return pd.DataFrame()

    rows: list[dict[str, Any]] = []
    for batch_id, grp in clean.groupby("batch_id"):
        if pd.isna(batch_id):
            continue
        g = grp.sort_values("recorded_at_dt", ascending=True)
        feat: dict[str, Any] = {
            "batch_id": batch_id,
            "sample_id": g["sample_id"].iloc[0],
            "reading_count": len(g),
        }
        for col in ("ph", "temperature", "tds", "ec"):
            vals = pd.to_numeric(g[col], errors="coerce").dropna()
            if vals.empty:
                feat[f"{col}_mean"] = np.nan
                feat[f"{col}_min"] = np.nan
                feat[f"{col}_max"] = np.nan
                feat[f"{col}_delta"] = np.nan
                feat[f"{col}_std"] = np.nan
            else:
                feat[f"{col}_mean"] = float(vals.mean())
                feat[f"{col}_min"] = float(vals.min())
                feat[f"{col}_max"] = float(vals.max())
                feat[f"{col}_delta"] = float(vals.iloc[-1] - vals.iloc[0])
                feat[f"{col}_std"] = float(vals.std(ddof=1)) if len(vals) > 1 else 0.0
        rows.append(feat)
    return pd.DataFrame(rows)


def train_stage_classifier(
    feature_df: pd.DataFrame,
    target_col: str = "verified_stage_label",
) -> dict[str, Any]:
    """Placeholder Scikit-learn training entry point gated on real labelled data.

    Will train a RandomForestClassifier inside a Pipeline with StandardScaler/Imputer
    once >= MIN_REAL_BATCHES real laboratory-labelled records are supplied.
    """
    if len(feature_df) < MIN_REAL_BATCHES:
        return {
            "trained": False,
            "reason": (
                f"Insufficient real batches ({len(feature_df)}/{MIN_REAL_BATCHES}). "
                "Training refused to prevent overfitting on tiny or fabricated datasets."
            ),
        }
    if target_col not in feature_df.columns:
        return {
            "trained": False,
            "reason": f"Missing required laboratory/expert label column '{target_col}'.",
        }
    labelled = feature_df.dropna(subset=[target_col])
    if labelled[target_col].nunique() < MIN_CLASSES:
        return {
            "trained": False,
            "reason": f"Need at least {MIN_CLASSES} distinct verified classes in '{target_col}'.",
        }

    # Deferred import so Scikit-learn loads cleanly when activated
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.model_selection import cross_val_score
    from sklearn.pipeline import Pipeline

    numeric_cols = [c for c in labelled.columns if c not in ("batch_id", "sample_id", target_col)]
    X = labelled[numeric_cols]
    y = labelled[target_col]

    pipeline = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("clf", RandomForestClassifier(n_estimators=100, random_state=42, class_weight="balanced")),
    ])
    scores = cross_val_score(pipeline, X, y, cv=min(5, int(y.value_counts().min())))
    pipeline.fit(X, y)

    return {
        "trained": True,
        "model": pipeline,
        "features": numeric_cols,
        "cv_accuracy_mean": round(float(scores.mean()), 3),
        "samples_used": int(len(labelled)),
    }


def predict_fermentation_stage(model_bundle: dict[str, Any] | None, _features: dict[str, Any]) -> dict[str, Any]:
    """Return gated prediction output — never fabricates predictions when model is absent."""
    if not model_bundle or not model_bundle.get("trained"):
        return {
            "available": False,
            "prediction": None,
            "confidence": None,
            "note": "No validated ML model is trained yet. Rely on measured sensor readings, rule-based observations, and lab testing.",
        }
    feature_names = model_bundle["features"]
    X = pd.DataFrame([{k: _features.get(k, np.nan) for k in feature_names}])
    model = model_bundle["model"]
    pred = model.predict(X)[0]
    proba = float(np.max(model.predict_proba(X))) if hasattr(model, "predict_proba") else None
    return {
        "available": True,
        "prediction": str(pred),
        "confidence": round(proba, 3) if proba is not None else None,
        "note": "Experimental ML estimate — requires laboratory verification before agronomic decisions.",
    }
