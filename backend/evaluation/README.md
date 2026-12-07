# Isolation Forest evaluation

FinSight ranks unusual transactions for audit review. Its scores represent model unusualness within an upload. Confirming fraud requires transaction evidence and an investigation. Uploaded ledgers are unlabelled and receive no classification metrics.

## Reproduce the benchmark

From `backend/` with Python 3.12, install evaluation dependencies in the backend virtual environment. Install `requirements-dev.txt` to run the backend tests too.

```text
python -m pip install -r requirements-eval.txt
python -m evaluation.benchmark
```

The benchmark accepts `--output`, `--data-seed`, `--model-seed`, `--trees`, and `--contamination`. The checked-in run uses data seed 314159, model seed 42, 200 trees, and training contamination 0.07. Library versions, both operating thresholds, split counts, error counts, and example transaction IDs are recorded in the generated [results.json](results/results.json). The generator is part of [benchmark.py](benchmark.py) and has no external dataset or access requirements.

## Datasets and protocol

The synthetic benchmark generates daily financial activity with regular purchases, legitimate refunds, round payments, and occasional large expenses. The generator labels three injected exception scenarios: large unauthorized payments, unauthorized weekend payments, and ordinary-looking unauthorized payments. These labels describe simulated events. The generator includes legitimate transactions with overlapping characteristics, and ordinary-looking injected transactions lack a strong signal in the detector’s feature set.

| Chronological partition | Dates in 2025 | Transactions | Injected anomalies |
| --- | --- | ---: | ---: |
| Train | January–June | 2,242 | 108 |
| Validation | July–September | 1,127 | 54 |
| Test | October–December | 1,119 | 54 |

The model fits the earliest partition without labels. Validation labels select the raw-score threshold that maximizes F1. Ties prefer higher precision, then the higher threshold. The later test partition is scored by the frozen model and threshold. The saved results also show the threshold derived from training contamination for comparison. Both rows use the same continuous test scores for PR-AUC and average precision. The benchmark evaluates the detector, while the live dashboard fits one unsupervised model per upload and combines its flags with separate audit rules. The benchmark threshold stays in the evaluator.

## Held-out results

| Threshold | Precision | Recall | F1 | PR-AUC | Average precision |
| --- | ---: | ---: | ---: | ---: | ---: |
| Validation-selected | 0.1296 | 0.6481 | 0.2160 | 0.0800 | 0.0822 |
| Training contamination | 0.0137 | 0.0185 | 0.0157 | 0.0800 | 0.0822 |

At the validation-selected threshold, the detector found 35 of 54 injected anomalies, missed 19, and flagged 235 of 1,065 ordinary transactions. It flagged all 31 legitimate refunds, all 56 legitimate round payments, 15 of 19 legitimate large purchases, and 133 of 959 ordinary purchases. It missed 16 of 18 ordinary-looking injected anomalies and 3 of 18 unauthorized weekend payments. It found all 18 large injected exceptions. This observed workload makes ledger context and reviewer judgment important. One generated year provides evidence for this benchmark only. The experiment supplies no estimate of real-world detection performance or cross-ledger variability. PR-AUC uses trapezoidal integration. Average precision uses a step-weighted summary of the same curve.

![Held-out confusion matrix](results/confusion_matrix.png)

![Mean absolute Tree SHAP attribution by feature](results/feature_importance.png)

## Features, score, and attribution

| Component | Role in the detector or audit |
| --- | --- |
| Amount | `log1p(abs(amount))`, sign, and an indicator for nonzero multiples of 100. The forest learns how to split on these features. The upload parser drops missing, malformed, non-finite, and out-of-range amounts. |
| Date | Weekend, month-end, and missing-date indicators. Missing and invalid dates have both calendar indicators off and the missing-date indicator on. |
| Categories and identifiers | Vendor, account, category, and description stay available in analytics and audit evidence. They are excluded from this detector to avoid treating sparse or high-cardinality identifiers as numerical signals and to handle unseen labels without an encoder. |
| Cohort signals | Duplicate groups, amount z-scores, and Benford statistics are calculated outside model features. Frequency counts and ledger-wide normalization no longer enter the detector. Benford chi-square requires at least 110 eligible amounts. A row flag requires a globally significant test and a leading digit at least five percentage points above its expectation. Suitability still depends on the ledger population. |
| Audit flags | The forest, duplicate checks, round-amount checks, extreme amount z-scores, and eligible Benford deviations can independently flag a row. Rules add review reasons and contribute no fixed points to the score. Roundness can also affect the forest through its input feature. |

For each row, `s = -IsolationForest.score_samples(X)`. Larger `s` indicates shorter isolation paths. The displayed score is `100 × (s − min(s)) / (max(s) − min(s))`, using the current upload as the reference. Equal scores map to zero. The display uses one decimal place and the existing low, medium, and high bands at 40 and 75. Model flags use scikit-learn’s learned cutoff, `s > -offset_`, controlled by the `contamination` upload parameter. All other model settings use the seeded defaults in `ModelConfig`. The 0–100 score and the contamination setting convey no calibrated probability of fraud.

Tree SHAP explains the fitted forest’s adjusted mean path length. Baseline plus the sum of feature attributions reconstructs that path. Applying the forest’s path normalization and exponential transform must reproduce `s` within `1e-6` for every explained row. The benchmark verified all 1,119 held-out rows with a maximum absolute error of about `2.7e-15`. The live path explains detector flags and falls back to a detector and rule reason if verification fails. Negative SHAP contributions shorten the isolation path. The importance plot shows mean absolute path attribution across the held-out set. It reflects model reliance under the synthetic distribution, including correlated signals, and cannot establish causality. The forest itself is explained directly, so surrogate fidelity is inapplicable.

[SHAP TreeExplainer documentation](https://shap.readthedocs.io/en/latest/generated/shap.TreeExplainer.html) · [scikit-learn Isolation Forest documentation](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html)
