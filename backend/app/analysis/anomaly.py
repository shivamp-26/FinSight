"""Reproducible Isolation Forest scoring and verified direct Tree SHAP."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from math import log

import numpy as np
import pandas as pd
import shap
from sklearn.ensemble import IsolationForest

from app.analysis.heuristics import flag_round_numbers
from app.utils.parsing import MAX_AMOUNT, ParsedLedger

logger = logging.getLogger(__name__)
FEATURE_LABELS = {
    "log_amount": "log transaction magnitude",
    "negative_amount": "negative amount indicator",
    "weekend": "weekend posting indicator",
    "month_end": "month-end posting indicator",
    "missing_date": "missing date indicator",
    "round_amount": "round amount indicator",
}


@dataclass(frozen=True)
class ModelConfig:
    n_estimators: int = 200
    random_state: int = 42
    contamination: float = 0.07


def build_features(parsed: ParsedLedger) -> pd.DataFrame:
    """Use transaction-local information only, independent of other ledger rows."""
    amount = parsed.df[parsed.amount_col].astype(float)
    if not amount.abs().le(MAX_AMOUNT).all():
        raise ValueError("Model inputs require finite amounts within the supported range.")
    dates = parsed.df[parsed.date_col] if parsed.date_col else pd.Series(pd.NaT, index=amount.index)
    return pd.DataFrame({
        "log_amount": np.log1p(amount.abs()),
        "negative_amount": amount.lt(0),
        "weekend": dates.dt.dayofweek.ge(5),
        "month_end": dates.dt.is_month_end,
        "missing_date": dates.isna(),
        "round_amount": flag_round_numbers(parsed),
    }, index=amount.index).astype(float)


def fit_detector(features: pd.DataFrame, config: ModelConfig = ModelConfig()) -> IsolationForest:
    return IsolationForest(
        n_estimators=config.n_estimators, contamination=config.contamination,
        random_state=config.random_state, max_samples="auto", n_jobs=1,
    ).fit(features)


def anomaly_strength(model: IsolationForest, features: pd.DataFrame) -> np.ndarray:
    """Return the continuous model output with greater values for rarer observations."""
    return -model.score_samples(features)


def relative_risk(strength: np.ndarray) -> np.ndarray:
    """Map an upload's least and most unusual scores to 0 and 100."""
    minimum = strength.min()
    span = strength.max() - minimum
    return np.round(100 * (strength - minimum) / (span or 1.0), 1)


def _path_normalizer(samples: int) -> float:
    if samples < 3:
        return float(samples == 2)
    return 2 * (log(samples - 1) + np.euler_gamma) - 2 * (samples - 1) / samples


def explain_detector(
    model: IsolationForest, features: pd.DataFrame,
) -> tuple[np.ndarray, float, float]:
    """Explain adjusted mean path length and verify it against sklearn's score."""
    explainer = shap.TreeExplainer(model, feature_perturbation="tree_path_dependent")
    values = np.asarray(explainer.shap_values(features), dtype=float)
    baseline = float(np.asarray(explainer.expected_value).item())
    if values.shape != features.shape or not np.isfinite(values).all() or not np.isfinite(baseline):
        raise ValueError("Isolation Forest SHAP returned invalid path attributions.")
    normalizer = _path_normalizer(model.max_samples_)
    path = baseline + values.sum(axis=1)
    reconstructed = np.exp2(-path / normalizer) if normalizer else np.full(len(features), 0.5)
    error = float(np.abs(reconstructed - anomaly_strength(model, features)).max())
    if not np.isfinite(error) or error > 1e-6:
        raise ValueError("Isolation Forest SHAP did not reconstruct detector scores.")
    return values, baseline, error


def detect_anomalies(parsed: ParsedLedger, config: ModelConfig = ModelConfig()) -> dict:
    model_features = build_features(parsed)
    model = fit_detector(model_features, config)
    strength = anomaly_strength(model, model_features)
    is_anomaly = strength > -model.offset_

    attributions = None
    explanation_status = "no_model_flags"
    if is_anomaly.any():
        try:
            values, _, _ = explain_detector(model, model_features.loc[is_anomaly])
            attributions = np.zeros(model_features.shape)
            attributions[is_anomaly] = values
            explanation_status = "verified_tree_shap"
        except (ValueError, TypeError, RuntimeError, AttributeError, NotImplementedError):
            explanation_status = "unavailable"
            logger.warning("Isolation Forest path explanations unavailable; using detector and rule reasons.")

    # Cohort diagnostics are calculated separately and never enter the forest.
    amount = parsed.df[parsed.amount_col]
    std = amount.std(ddof=0)
    diagnostics = pd.DataFrame({"zscore_amount": (amount - amount.mean()) / std if std else 0.0}, index=amount.index)
    return {
        "features": diagnostics,
        "risk_score": relative_risk(strength),
        "is_anomaly": is_anomaly,
        "shap_values": attributions,
        "explanation_status": explanation_status,
    }
