"""Run a chronological benchmark on generated, labelled financial transactions."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (
    ConfusionMatrixDisplay, auc, average_precision_score, confusion_matrix, f1_score,
    precision_recall_curve, precision_score, recall_score,
)

from app.analysis.anomaly import ModelConfig, anomaly_strength, build_features, explain_detector, fit_detector
from app.utils.parsing import parse_ledger_csv

DATA_SEED = 314159
TRAIN_END = "2025-07-01"
TEST_START = "2025-10-01"
TRANSACTION_FIELDS = ("amount", "date", "vendor", "category")


def generate_transactions(seed: int = DATA_SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    records = []
    for month in pd.period_range("2025-01", "2025-12", freq="M"):
        dates = pd.date_range(month.start_time, month.end_time.normalize())
        weekdays = dates[dates.dayofweek < 5]
        weekends = dates[dates.dayofweek >= 5]
        for day in dates:
            for _ in range(rng.poisson(15 if day.dayofweek < 5 else 4)):
                category = rng.choice(["office", "travel", "equipment"], p=[0.57, 0.30, 0.13])
                center = {"office": 85, "travel": 275, "equipment": 1450}[category]
                amount = rng.lognormal(np.log(center), 0.85) * (1 + 0.012 * month.month)
                scenario = "ordinary purchase"
                draw = rng.random()
                if draw < 0.025:
                    amount *= -1
                    scenario = "legitimate refund"
                elif draw < 0.05:
                    amount = rng.uniform(2600, 17000)
                    scenario = "legitimate large purchase"
                elif draw < 0.10:
                    amount = max(100, round(amount / 100) * 100)
                    scenario = "legitimate round payment"
                records.append((day, amount, category, scenario, 0))

        # Each class has ordinary-looking and unusual observations. Labels are assigned
        # by the scenario generator and are never exposed to feature engineering.
        for _ in range(6):
            records.append((rng.choice(weekdays), rng.uniform(5000, 24000), "equipment", "large unauthorized payment", 1))
            records.append((rng.choice(weekends), rng.lognormal(np.log(180), 0.75), "travel", "unauthorized weekend payment", 1))
            records.append((rng.choice(weekdays), rng.lognormal(np.log(200), 0.8), "office", "ordinary-looking unauthorized payment", 1))

    frame = pd.DataFrame(records, columns=["date", "amount", "category", "scenario", "label"])
    frame["amount"] = frame["amount"].round(2)
    frame["vendor"] = frame["category"].map({"office": "Office supplier", "travel": "Travel provider", "equipment": "Equipment dealer"})
    frame = frame.sort_values("date", kind="stable").reset_index(drop=True)
    frame.insert(0, "transaction_id", np.arange(1, len(frame) + 1))
    return frame


def chronological_split(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    train = frame.loc[frame["date"].lt(TRAIN_END)]
    validation = frame.loc[frame["date"].ge(TRAIN_END) & frame["date"].lt(TEST_START)]
    test = frame.loc[frame["date"].ge(TEST_START)]
    return train, validation, test


def detector_features(frame: pd.DataFrame) -> pd.DataFrame:
    csv = frame.loc[:, TRANSACTION_FIELDS].to_csv(index=False).encode()
    return build_features(parse_ledger_csv(csv))


def choose_threshold(labels: np.ndarray, scores: np.ndarray) -> float:
    precision, recall, thresholds = precision_recall_curve(labels, scores)
    numerator = 2 * precision[:-1] * recall[:-1]
    denominator = precision[:-1] + recall[:-1]
    f1 = np.divide(numerator, denominator, out=np.zeros_like(numerator), where=denominator > 0)
    best = max(range(len(thresholds)), key=lambda i: (f1[i], precision[i], thresholds[i]))
    return float(thresholds[best])


def classification_results(labels: np.ndarray, scores: np.ndarray, predictions: np.ndarray) -> dict:
    if set(np.unique(labels)) != {0, 1}:
        raise ValueError("Classification metrics require binary labels with both classes present.")
    precision, recall, _ = precision_recall_curve(labels, scores)
    return {
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "recall": float(recall_score(labels, predictions, zero_division=0)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "pr_auc_trapezoidal": float(auc(recall, precision)),
        "average_precision": float(average_precision_score(labels, scores)),
        "confusion_matrix": confusion_matrix(labels, predictions, labels=[0, 1]).tolist(),
    }


def analyze_errors(test: pd.DataFrame, predictions: np.ndarray, scores: np.ndarray) -> dict:
    evaluated = test.assign(predicted=predictions, score=scores)
    buckets = {}
    for name, positive, predicted in (("false_positives", 0, True), ("false_negatives", 1, False)):
        eligible = evaluated.loc[evaluated["label"].eq(positive)]
        errors = eligible.loc[eligible["predicted"].eq(predicted)]
        buckets[name] = {
            "by_scenario": [
                {"scenario": scenario, "errors": int(errors["scenario"].eq(scenario).sum()), "total": int(total)}
                for scenario, total in eligible["scenario"].value_counts().sort_index().items()
            ],
            "examples": errors.sort_values("score", ascending=not predicted).head(5)[
                ["transaction_id", "amount", "scenario", "score"]
            ].to_dict("records"),
        }
    return buckets


def plot_results(output: Path, metrics: dict, importance: pd.Series) -> None:
    fig, ax = plt.subplots(figsize=(6.5, 5), layout="constrained")
    ConfusionMatrixDisplay(
        np.asarray(metrics["confusion_matrix"]), display_labels=["Ordinary", "Injected anomaly"],
    ).plot(ax=ax, cmap="Blues", colorbar=False)
    ax.set_title("Synthetic held-out test · validation-selected threshold")
    fig.savefig(output / "confusion_matrix.png", dpi=160)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.5, 4.5), layout="constrained")
    importance.rename(index=lambda name: name.replace("_", " ")).sort_values().plot.barh(ax=ax, color="#176B87")
    ax.set(title="Isolation Forest feature attribution · held-out synthetic test",
           xlabel="Mean absolute Tree SHAP attribution (isolation path steps)")
    fig.savefig(output / "feature_importance.png", dpi=160)
    plt.close(fig)


def run(output: Path, config: ModelConfig, data_seed: int) -> dict:
    train, validation, test = chronological_split(generate_transactions(data_seed))
    model = fit_detector(detector_features(train), config)
    validation_scores = anomaly_strength(model, detector_features(validation))
    threshold = choose_threshold(validation["label"].to_numpy(), validation_scores)

    test_features = detector_features(test)
    scores = anomaly_strength(model, test_features)
    labels = test["label"].to_numpy()
    predictions = scores >= threshold
    metrics = classification_results(labels, scores, predictions)
    shap_values, baseline, error = explain_detector(model, test_features)
    importance = pd.Series(np.abs(shap_values).mean(axis=0), index=test_features.columns).sort_values(ascending=False)
    result = {
        "benchmark": "Synthetic financial transactions, generator v1",
        "data_seed": data_seed,
        "model": asdict(config),
        "versions": {name: version(name) for name in ("numpy", "pandas", "scikit-learn", "shap", "matplotlib")},
        "splits": {
            name: {
                "first_date": part["date"].min().date().isoformat(), "last_date": part["date"].max().date().isoformat(),
                "rows": len(part), "labelled_anomalies": int(part["label"].sum()),
            }
            for name, part in (("train", train), ("validation", validation), ("test", test))
        },
        "score": "negative IsolationForest.score_samples; larger values are more unusual",
        "validation_selected_threshold": threshold,
        "training_contamination_threshold": float(-model.offset_),
        "test": metrics,
        "test_at_training_contamination": classification_results(labels, scores, scores > -model.offset_),
        "test_errors": analyze_errors(test, predictions, scores),
        "tree_shap": {
            "explained_rows": len(test), "expected_path_length": baseline,
            "maximum_score_reconstruction_error": error, "mean_absolute_path_attribution": importance.to_dict(),
        },
    }
    output.mkdir(parents=True, exist_ok=True)
    plot_results(output, metrics, importance)
    (output / "results.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--data-seed", type=int, default=DATA_SEED)
    parser.add_argument("--model-seed", type=int, default=ModelConfig.random_state)
    parser.add_argument("--trees", type=int, default=ModelConfig.n_estimators)
    parser.add_argument("--contamination", type=float, default=ModelConfig.contamination)
    args = parser.parse_args()
    if args.data_seed < 0 or not 0 <= args.model_seed < 2**32 or args.trees < 1 or not 0 < args.contamination <= 0.5:
        parser.error("Use valid nonnegative seeds, at least one tree, and contamination in (0, 0.5].")
    results = run(args.output, ModelConfig(args.trees, args.model_seed, args.contamination), args.data_seed)
    print(json.dumps(results["test"], indent=2))


if __name__ == "__main__":
    main()
