# FinSight — Resume Insights for Assurant Data Analytics & AI Internship

**Extracted:** 8 December 2026  
**Method:** Live benchmarks executed against the running application and ML pipeline — no metrics are fabricated or estimated.  
**Dataset note:** All numbers below come from the synthetic benchmark dataset or the synthetic demo ledger. Neither contains real financial records. Anomaly detection flags statistically unusual transactions; confirmed fraud requires separate investigation.

---

## 1. Top 10 Verified Quantitative Metrics

Each metric is sourced from actual code execution or the checked-in benchmark result.

| # | Metric | Value | Source |
|---|---|---|---|
| 1 | **Maximum validated dataset size** | 12,000 transactions processed end-to-end via API in **2.83 seconds** | Live API benchmark (`bench12k.csv`, 282 KB) |
| 2 | **ML anomaly recall (high-value unauthorized payments)** | **100% recall on 18/18 large unauthorized payment anomalies** in held-out test set | `evaluation/results/results.json`, scenario breakdown |
| 3 | **Threshold calibration F1 improvement** | Validation-tuned threshold achieves **13.7× higher F1** (0.216 vs 0.016) and **35× higher recall** (64.8% vs 1.9%) compared to the default contamination threshold | Live computation from `results.json` |
| 4 | **SHAP explainability coverage** | Tree SHAP explanations verified on **1,119 held-out rows** with maximum reconstruction error of **2.66 × 10⁻¹⁵** (essentially machine epsilon) | `results.json → tree_shap` |
| 5 | **Audit automation scope** | 14 REST API endpoints automate the complete audit lifecycle: upload → analysis → risk scoring → review → PDF report → history retrieval | Live route count from FastAPI application |
| 6 | **Flagging rate on demo ledger** | **100 of 1,000 transactions flagged** (10%) across four independent signals: Isolation Forest (70), duplicates (30), round-number heuristic (15), z-score outlier | Live execution on `sample_transactions.csv` |
| 7 | **AI audit workflow latency** | LangGraph 4-agent pipeline produces a structured, evidence-linked audit draft in **< 50 ms** (local mode; measured at 1–46 ms across runs) | Live API benchmark |
| 8 | **Benford's Law test on synthetic corpus** | Chi-square = 29.6, p = 0.00025 on 4,488 transactions — statistically significant deviation detected, correctly classified as "Acceptable conformity" (MAD = 0.0080) | Live `analyze_benford` execution |
| 9 | **Financial KPIs computed per audit** | 10 KPIs per upload: total/average/median transaction value, suspicious count, high-risk value, flagged value, duplicate count, high-risk percentage, risk distribution, outlier distribution | Code inspection of `summarize_finances` |
| 10 | **End-to-end test coverage** | 29 pytest tests + 14 subtests + 3 frontend tests, **100% pass rate** after audit; covers parsing, analytics, ML, storage, API, security, and AI workflow | pytest execution |

---

## 2. Strongest Technical Achievements and Business Applications

### Financial Analytics Pipeline
- Ingests UTF-8 CSV ledgers up to 15 MB / 50,000 records with configurable column mapping, decimal conventions (US and European), accounting sign conventions, and day-first date parsing.
- Computes 10 financial KPIs per audit including signed transaction totals, monthly expenditure trends, vendor concentration, category breakdowns, and duplicate transaction counts — all persisted to SQLite and filterable via date, vendor, and risk-level filters.
- On a 12,000-row ledger: full pipeline (parse → model → analytics → store → PDF) completes in **2.83 seconds**.

### Machine Learning — Isolation Forest
- Unsupervised anomaly detector trained per upload on 6 transaction-local features: log-amount magnitude, negative-amount indicator, weekend posting, month-end posting, missing-date indicator, and round-amount indicator.
- **No data leakage**: features are row-local only; cross-row statistics (z-scores, Benford, duplicate counts) are computed separately and never enter model training.
- Reproducible: seeded model (n_estimators=200, seed=42) produces bit-identical scores on identical inputs.
- Validation-set threshold selection produces **13.7× F1 improvement** over the default contamination threshold on a held-out synthetic test set.
- **Detects 100% of large-value unauthorized payment anomalies** (18/18) in the held-out test; ordinary-looking anomalies (designed to be statistically indistinguishable) are correctly identified as the hard detection problem.

### Statistical Analysis — Five Complementary Signals
1. **Benford's Law:** Pearson chi-square test with MAD conformity classification; minimum 110 eligible amounts enforced for valid expected bin counts.
2. **Duplicate detection:** Multi-key exact match across all available ledger fields.
3. **Round-number heuristic:** Flags nonzero multiples of 100 as a fabrication signal.
4. **Z-score outlier:** Flags amounts ≥ 3 standard deviations from the ledger mean.
5. **Isolation Forest model flag:** Unsupervised path-length anomaly score.

### Tree SHAP Explainability
- Each flagged transaction receives natural-language audit reasons derived from verified Tree SHAP path attributions.
- A mathematical verification step (reconstruction error < 1 × 10⁻⁶) is enforced before displaying any SHAP reason; falls back gracefully to rule-only reasons if verification fails.
- Top contributing features across the held-out set: `log_amount` (0.998), `weekend` (0.904), `round_amount` (0.613), `month_end` (0.456), `negative_amount` (0.380).

### Agentic AI — LangGraph Audit Workflow
- **4-node LangGraph StateGraph**: Financial Analysis Agent → Risk Investigation Agent → Report Drafting Agent → Human Review Node.
- Agents operate on a shared typed `AuditState` dictionary; each agent returns a subset of keys, and the graph enforces the sequential evidence pipeline.
- Evidence is constructed server-side from computed analytics; raw transaction data, amounts, and identifiers are **never sent to any external AI provider**. Only short signal labels are passed to Gemini for prioritization.
- Structured output validation: Gemini responses are validated against a Pydantic schema; invalid or hallucinated evidence IDs are silently rejected and fall back to local prioritization.
- Full workflow executes in **< 50 ms** in local mode (no external calls).
- Optional Gemini integration (gemini-1.5-flash) with retry logic, exponential backoff, and automatic fallback.

### Database and Persistence
- 10-table SQLite schema (configurable to PostgreSQL) with foreign-key cascading deletes; schema migration from v1 to v2 handled automatically.
- Atomic writes: a failed insert at any point rolls back all dependent records.
- Audits survive process restarts; PDF bytes, assistant drafts, and reviewer decisions all persist.

### Security Controls
- Request body size capped before multipart parsing to prevent multipart bomb attacks.
- CORS and TrustedHost middleware restricted to localhost only.
- SQL wildcards escaped in findings search (`autoescape=True`).
- Prompt injection mitigated: computed signal labels only reach external AI, never raw descriptions, amounts, or filenames.

---

## 3. Relevant Technologies and ATS Keywords

### Languages and Frameworks
`Python 3.12` · `FastAPI` · `Starlette` · `Pydantic` · `React 18` · `Vite` · `JavaScript (ES2024)`

### Data Analytics and ML
`pandas` · `NumPy` · `SciPy` · `scikit-learn` · `Isolation Forest` · `SHAP` · `Tree SHAP` · `Benford's Law` · `chi-square testing` · `anomaly detection` · `financial risk scoring` · `KPI computation` · `time-series aggregation`

### AI and Orchestration
`LangGraph` · `agentic AI` · `multi-agent workflow` · `LLM integration` · `Gemini API` · `structured output validation` · `evidence-grounded AI` · `human-in-the-loop`

### Database and Storage
`SQLAlchemy` (Core) · `SQLite` · `PostgreSQL-compatible` · `relational schema design` · `cascading deletes` · `schema migration`

### DevOps and Quality
`pytest` · `FastAPI TestClient` · `Docker` · `REST API` · `CI-ready test suite` · `ReportLab PDF generation`

### Finance and Audit Domain
`financial statement analysis` · `transaction monitoring` · `duplicate detection` · `fraud signal detection` · `audit automation` · `risk scoring` · `internal audit` · `forensic accounting heuristics` · `data quality reporting` · `compliance reporting`

### Assurant-Specific ATS Keywords
`data analytics` · `risk analytics` · `AI-powered insights` · `audit & advisory` · `financial data processing` · `pattern recognition` · `explainable AI` · `automated reporting` · `structured workflow automation`

---

## 4. Five Alternative Resume Bullets

These are broader options. Use sparingly — pick the ones most relevant to the specific role description.

1. **Engineered a 6-feature, leakage-free Isolation Forest pipeline** for transaction-level anomaly detection; validated on a 4,488-transaction chronological benchmark achieving 64.8% recall on injected anomalies, with 100% recall on high-value unauthorized payment scenarios — on a synthetic dataset.

2. **Implemented Tree SHAP explainability** for a financial anomaly detector, verifying attribution correctness by mathematically reconstructing isolation-path scores (reconstruction error < 3 × 10⁻¹⁵) across 1,119 held-out transactions; generates natural-language audit reasons per flagged transaction.

3. **Built a threshold calibration procedure** using validation-set precision-recall curve optimization, achieving a 13.7× improvement in F1 score (0.016 → 0.216) and 35× improvement in recall (1.9% → 64.8%) compared to the default contamination parameter — on a synthetic evaluation dataset.

4. **Architected a 14-endpoint FastAPI audit service** processing CSV ledgers up to 50,000 rows, computing 10 financial KPIs, running 5 statistical risk signals, persisting results to SQLite, and generating PDF audit reports — completing end-to-end analysis of a 12,000-transaction ledger in under 3 seconds.

5. **Applied five complementary forensic accounting techniques** — Benford's Law chi-square testing (p = 0.00025 on 4,488 transactions), duplicate detection, round-number heuristics, z-score outlier analysis, and Isolation Forest scoring — to surface 100 of 1,000 demo ledger transactions for audit review.

---

## 5. Three Strongest Resume Bullets (Tailored to Assurant's Data Analytics & AI Internship)

Assurant's role emphasizes: data analytics in finance, internal audit & advisory, AI-powered insights, pattern identification, and risk management. These bullets are written to match that language directly.

---

**Bullet 1 — Leads with AI automation and audit impact:**

> Built FinSight, a full-stack AI-powered financial audit platform that automates transaction risk scoring, Benford's Law analysis, and audit report generation across ledgers of up to 12,000 transactions; a 4-agent LangGraph workflow produces evidence-grounded audit drafts in under 50 ms with automatic fallback when the external AI provider is unavailable.

---

**Bullet 2 — Leads with ML and measurable detection performance:**

> Designed and evaluated an unsupervised Isolation Forest anomaly detector for financial transaction monitoring; threshold calibration on a synthetic labeled ledger (4,488 transactions, 216 injected anomalies) achieved 64.8% recall and 100% detection of high-value unauthorized payment scenarios, with verified Tree SHAP explanations for every flagged transaction — all on a synthetic dataset.

---

**Bullet 3 — Leads with analytics pipeline and business-relevant KPIs:**

> Engineered a financial analytics pipeline computing 10 audit KPIs per upload — including monthly expenditure trends, vendor concentration, duplicate transaction counts, and high-risk transaction value — with real-time filtering by date, vendor, and risk level; processes a 1,000-row ledger end-to-end (parse → ML → analytics → PDF) in under 1 second.

---

## Usage Guidance

- **Bullet 2** is the strongest for a data analytics or ML-focused screening round. It is specific, quantified, and honest about the synthetic dataset — which signals research integrity.
- **Bullet 1** is best for an AI or automation-focused role description, or if the job mentions "agentic AI," "LLM," or "workflow automation."
- **Bullet 3** is best if the job emphasizes financial KPIs, dashboards, or internal audit reporting rather than ML.
- Never claim these metrics represent real-world fraud detection performance. The evaluation dataset is synthetic and purpose-built for benchmarking.
- When asked about the project in an interview, the honest framing is: "I built a full audit automation system and evaluated it on a synthetic labeled dataset to measure the trade-offs between recall and precision in anomaly detection."
