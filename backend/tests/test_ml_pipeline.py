import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from app.analysis.anomaly import (
    ModelConfig, anomaly_strength, build_features, detect_anomalies, explain_detector, fit_detector, relative_risk,
)
from app.analysis.benford import MIN_BENFORD_ROWS, analyze_benford
from app.analysis.explain import build_flagged_transactions
from app.utils.parsing import parse_ledger_csv
from evaluation.benchmark import choose_threshold, classification_results, chronological_split, generate_transactions


class DetectorTests(unittest.TestCase):
    def test_features_are_row_local_and_labels_and_identifiers_are_excluded(self):
        first = b"83.19,broken,New vendor,001,0\n"
        header = b"amount,date,vendor,account,label\n"
        small = parse_ledger_csv(header + first)
        large = parse_ledger_csv(header + first + b"90002.50,2025-05-04,Other vendor,100,1\n" + first)
        expected = build_features(small)
        pd.testing.assert_series_equal(expected.iloc[0], build_features(large).iloc[0])
        self.assertEqual(expected.iloc[0]["missing_date"], 1)
        self.assertEqual(expected.iloc[0]["weekend"], 0)
        self.assertNotIn("label", expected.columns)
        large.df.loc[0, "amount"] = np.inf
        with self.assertRaisesRegex(ValueError, "finite amounts"):
            build_features(large)

    def test_seeded_detector_and_shap_reconstruct_out_of_sample_score(self):
        training = parse_ledger_csv(("amount\n" + "\n".join(str(i * 3.15) for i in range(1, 85))).encode())
        test = parse_ledger_csv(b"amount,date\n-12,2025-10-04\n2340,2025-11-02\n20,2025-11-03\n")
        config = ModelConfig(n_estimators=40)
        model = fit_detector(build_features(training), config)
        second = fit_detector(build_features(training), config)
        features = build_features(test)
        np.testing.assert_array_equal(anomaly_strength(model, features), anomaly_strength(second, features))
        values, baseline, error = explain_detector(model, features)
        self.assertEqual(values.shape, features.shape)
        self.assertTrue(np.isfinite(baseline))
        self.assertLess(error, 1e-6)
        np.testing.assert_array_equal(relative_risk(np.array([0.2, 0.3, 0.4])), [0, 50, 100])
        np.testing.assert_array_equal(relative_risk(np.array([0.5])), [0])

    def test_model_reason_survives_explainer_failure(self):
        ledger = parse_ledger_csv(("amount\n" + "\n".join(str(i * 4.17) for i in range(1, 100)) + "\n1000000").encode())
        with patch("app.analysis.anomaly.explain_detector", side_effect=ValueError("simulated disagreement")):
            with self.assertLogs("app.analysis.anomaly", level="WARNING"):
                anomaly = detect_anomalies(ledger)
        self.assertEqual(anomaly["explanation_status"], "unavailable")
        self.assertIsNone(anomaly["shap_values"])
        rows = build_flagged_transactions(ledger, anomaly, {})
        model_rows = [row for row in rows if row["is_model_anomaly"]]
        self.assertTrue(model_rows)
        self.assertTrue(all("Isolation Forest flagged" in row["reasons"][0] for row in model_rows))

    def test_benford_requires_minimum_expected_counts(self):
        self.assertFalse(analyze_benford(pd.Series([100] * (MIN_BENFORD_ROWS - 1)))["applicable"])
        result = analyze_benford(pd.Series([100] * MIN_BENFORD_ROWS))
        self.assertTrue(result["significant"])
        self.assertEqual(result["deviating_digits"], [1])


class EvaluationTests(unittest.TestCase):
    def test_generator_and_chronological_partitions(self):
        frame = generate_transactions()
        pd.testing.assert_frame_equal(frame, generate_transactions())
        train, validation, test = chronological_split(frame)
        self.assertLess(train["date"].max(), validation["date"].min())
        self.assertLess(validation["date"].max(), test["date"].min())
        self.assertEqual(sum(len(part) for part in (train, validation, test)), len(frame))

    def test_validation_threshold_and_confusion_matrix(self):
        threshold = choose_threshold(np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.6, 0.8]))
        self.assertEqual(threshold, 0.6)
        scores = np.array([0.1, 0.7, 0.2, 0.9])
        result = classification_results(np.array([0, 0, 1, 1]), scores, scores >= threshold)
        self.assertEqual(result["confusion_matrix"], [[1, 1], [1, 1]])
        self.assertEqual(result["f1"], 0.5)
        with self.assertRaisesRegex(ValueError, "both classes"):
            classification_results(np.ones(4), scores, scores >= threshold)
