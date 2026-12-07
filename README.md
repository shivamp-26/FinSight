# FinSight

FinSight is a local financial audit and risk analytics platform. It imports transaction ledgers, checks data quality, calculates financial trends, and ranks unusual transactions for review. Analysts can inspect the evidence, record dispositions, and download the original audit PDF. Use the application as a single-user demonstration with synthetic or approved test data.

## Business problem and objectives

Transaction reviews often span spreadsheets, statistical tools, and manually assembled reports. That makes it difficult to reconcile exception counts, trace a finding to its source row, and reproduce a review decision. FinSight brings those steps into one workflow. Its objectives are to make rejected data visible, explain why transactions were flagged, prepare evidence-linked review drafts, and retain audit results and human decisions across restarts.

## Implemented features

| Area | Functionality |
| --- | --- |
| Import | UTF-8 CSV, custom column mapping, decimal and date conventions, expenditure sign, data-quality counts, and source record numbers. |
| Financial analytics | Signed transaction totals and flagged value, mean and median, high-risk and duplicate counts, monthly expenditure, vendor and category breakdowns, and risk distribution. |
| Risk investigation | Benford analysis, Isolation Forest ranking, verified Tree SHAP, duplicate and round-amount checks, and searchable, sortable findings with per-transaction dispositions. |
| Audit assistant | Three-stage LangGraph workflow, optional Gemini prioritization, deterministic local drafts, and human approval or changes requested. |
| Audit history | Browser-scoped history, saved results and PDF bytes, manual review notes, and confirmed cascading deletion. |
| Interface | Overview, Upload and Analyze, Financial Analytics, Risk Investigation, AI Audit Assistant, and Audit History. |

## Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 18, Vite 8, Recharts |
| API and validation | Python 3.12, FastAPI, Starlette, Pydantic, Uvicorn |
| Analytics and ML | Pandas, NumPy, SciPy, scikit-learn Isolation Forest, SHAP |
| Workflow and persistence | LangGraph, optional Gemini REST, SQLAlchemy, SQLite, ReportLab |
| Verification | pytest, FastAPI TestClient, Node test runner, Playwright with Chrome, Matplotlib for benchmark figures |

## System architecture

~~~mermaid
flowchart LR
    UI["React dashboard"] -->|"HTTP and workspace token"| API["FastAPI on loopback"]
    API --> CSV["CSV validation and normalization"]
    CSV --> ANALYTICS["Financial KPIs and risk signals"]
    ANALYTICS --> PDF["ReportLab PDF"]
    ANALYTICS --> DB["SQLite via SQLAlchemy"]
    PDF --> DB
    API --> GRAPH["LangGraph audit assistant"]
    GRAPH -->|"Optional ranking of anonymous evidence"| GEMINI["Gemini REST"]
    GRAPH --> DB
    DB --> API
~~~

## Application workflow

1. Start from the welcome dashboard. **Try Demo Audit** sends the bundled [synthetic CSV](backend/sample_data/sample_transactions.csv) through the same upload API as a custom ledger. Choose **Start New Audit** to upload your own file, or open a saved audit from Recent Audits. The browser creates or reuses a local workspace credential.
2. Review the **Overview** and **Financial Analytics**. Check dropped records, then filter the saved analysis by dates, vendor, or risk. The overview and original PDF cover the full uploaded ledger.
3. Open **Risk Investigation**. Search by CSV record number, vendor, or date, filter the flagged rows, inspect their statistical or model reasons, and save transaction-level dispositions.
4. Generate an **AI Audit Assistant** draft. Choose local prioritization or opt in to Gemini if configured. Approve the draft or record that changes are requested.
5. Reopen the audit from **Audit History**, record audit-level notes and status, download the original PDF, or delete the audit and its related records.

Before a ledger is selected, each module previews the tools available after analysis. Upload a ledger or run the same demo from any empty module. The selected audit stays active as you switch tabs and is restored after a page refresh in the same browser tab.

## Financial analytics pipeline

- **Validate and normalize.** The API bounds request bodies before multipart processing. The ledger must be UTF-8 CSV, with at most 15 MiB, 50,000 records, and 128 columns. It supports decimal point or decimal comma, accounting negatives, explicit column mapping, and day-first dates. Missing, non-finite, or invalid amounts are excluded. Rows with invalid dates remain in general totals and are excluded from date trends and date-filtered views.
- **Aggregate.** Pandas calculates counts, signed totals, mean and median, risk bands, expenditure by period and vendor, and duplicate and flagged totals. High-risk transaction value is the signed sum of rows with scores of at least 75. Expenditure views use the selected expense sign. Amounts retain the original ledger units.
- **Investigate.** The model ranks unusual rows. Benford, duplicate, round-amount, and amount-outlier rules provide additional review signals. Cohort rules and transaction counts are calculated before the results are saved.
- **Persist and report.** A transaction writes the audit, ledger rows, findings, analytics, and original PDF. Findings retain the CSV record number. Subsequent filtering and review reuse the recorded results.

## Machine learning methodology

Isolation Forest uses transaction-local inputs such as log amount magnitude, sign, posting-date indicators, and roundness. Ledger-wide frequencies and duplicate groups are kept outside the model inputs. The displayed score is a within-ledger 0–100 scaling of negative Isolation Forest sample scores. Confirming fraud requires investigation. Benford’s chi-square check requires at least 110 eligible nonzero amounts and still depends on the suitability of the ledger population.

Tree SHAP explains the fitted forest’s adjusted isolation path length. The backend checks that path attributions reconstruct the model score before showing explanations. If that check fails, the audit can still show the model flag and independent rule reasons. See the [model methodology](backend/evaluation/README.md).

### Actual evaluation results

The reproducible synthetic benchmark trains on January–June, selects a threshold on July–September, and evaluates on October–December 2025. The test partition contains 1,119 rows and 54 injected anomalies.

| Precision | Recall | F1 | PR-AUC |
| ---: | ---: | ---: | ---: |
| 13.0% | 64.8% | 21.6% | 0.0800 |

The validation-selected threshold produced **35 true positives, 235 false positives, 19 false negatives, and 830 true negatives**. These figures describe this synthetic benchmark. The experiment provides no estimate of real-world fraud detection performance.

To reproduce, run from **backend/** using the Python 3.12 virtual environment:

~~~text
python -m pip install -r requirements-eval.txt
python -m evaluation.benchmark --output evaluation/results
~~~

[Machine-readable results](backend/evaluation/results/results.json) · [Confusion matrix](backend/evaluation/results/confusion_matrix.png) · [SHAP feature attribution](backend/evaluation/results/feature_importance.png)

## Agentic AI architecture

| Stage | Responsibility |
| --- | --- |
| Financial analysis | Builds an evidence shortlist from ledger totals, expenditure trends, vendor concentrations, and repeated activity. |
| Risk investigation | Prioritizes saved transaction findings and the supporting model, duplicate, and Benford evidence. |
| Report drafting | Selects executive highlights and links recommendations and limitations to evidence IDs. |
| Human review | Records an explicit approval or request for changes against the saved draft. |

Gemini chooses and ranks allowlisted evidence IDs and follow-up strategies in three stages. The server attaches the original computed values and renders the claims. Prompts exclude raw descriptions, names, amounts, and transaction identifiers. Provider errors appear alongside the local fallback, with completed Gemini stages identified separately. Select a mode and use **Regenerate Insights** to create a fresh version.

**Request changes** records reviewer notes and focus and generates a revision from the same evidence. The workflow uses the selected focus and derived review topics. The original notes stay local. **Approve draft** records approval time and unlocks export of the approved assistant report. This PDF is separate from the original ledger audit PDF. The Versions view shows the submitted feedback and review history. If Gemini cannot complete a revision, the draft is labelled as a fallback and can still be reviewed.

## Database design

| Table | Purpose |
| --- | --- |
| **owners** | Hashes of browser workspace credentials used for ownership checks. |
| **datasets**, **audit_sessions** | Dataset name, size, fingerprint, and quality metadata paired with an owned audit and its creation/completion timestamps. |
| **financial_transactions**, **anomaly_findings** | Normalized rows plus linked model scores and audit reasons, keyed by audit and row position. |
| **financial_analytics**, **audit_reports** | Saved summaries, Benford results, filter options, model settings, and original PDF bytes. |
| **ai_insights**, **human_reviews**, **finding_reviews** | Assistant drafts and approval decisions, audit review history, and current per-finding status. |

SQLite is the tested database. Schema revision 3 adds versioned assistant drafts while retaining legacy drafts and review events. Foreign keys and indexed ownership and review queries support retrieval and cascading deletion. PostgreSQL can be configured with SQLAlchemy and an installed driver. It was outside the verification environment. The original CSV upload is discarded after parsing.

## Installation and local setup

Use **Python 3.12** and **Node.js 20.19+ or 22.12+** on a supported release line. Start the API and frontend in separate terminals.

### Backend on Windows PowerShell

~~~powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
~~~

On macOS or Linux, create the environment with **python3.12 -m venv .venv** and use **.venv/bin/python** in place of the Windows interpreter path. API documentation is available at [localhost:8000/docs](http://localhost:8000/docs). A fresh SQLite file is created at **backend/data/finsight.sqlite3**.

### Frontend

~~~text
cd frontend
npm ci
npm run dev
~~~

Open [localhost:5173](http://localhost:5173). The optional Docker Compose configuration publishes both services to loopback and uses a named data volume.

### Environment variables

Copy [backend/.env.example](backend/.env.example) to **backend/.env** if you require overrides. Append **--env-file .env** to the Uvicorn command. The [frontend example](frontend/.env.example) can be copied to **frontend/.env.local**.

| Variable | Default and purpose |
| --- | --- |
| **ALLOWED_ORIGINS** | Explicit frontend origins on localhost or 127.0.0.1, defaulting to port 5173 on both. |
| **AUDIT_DATABASE_URL** | Unset uses the default SQLite path. Set a SQLAlchemy URL for another location or a supported database driver. |
| **GEMINI_API_KEY** | Optional server-side credential. An empty value keeps the assistant local. |
| **GEMINI_MODEL** | Defaults to gemini-3.5-flash-lite. Explicit model settings are honored, and the retired gemini-1.5-flash setting resolves to the default. |
| **VITE_API_BASE_URL** | http://localhost:8000; client API origin. Client-prefixed settings are public. |

## API overview

Save the token returned by **POST /api/workspace** and send it as an **Authorization: Bearer** credential for audit operations. The built-in UI handles this automatically. The full request schemas are available through [OpenAPI](http://localhost:8000/docs) on the running service.

| Methods and routes | Purpose |
| --- | --- |
| GET /api/health, POST /api/workspace | Health check and local workspace registration. |
| POST /api/analyze | Multipart CSV and import settings. Creates a completed audit and returns the analysis. |
| GET /api/audits, GET /api/audits/{id} | Paginated history and saved audit details. |
| DELETE /api/audits/{id} | Delete an owned audit and its dependent records. |
| GET /api/report/{id}/analytics, GET /api/report/{id}/pdf | Filter the saved analysis or retrieve the original PDF. |
| GET /api/audits/{id}/findings, PUT /api/audits/{id}/findings/{row}/review | Query ranked findings or save a disposition for a source record. |
| POST /api/audits/{id}/review | Append a timestamped audit-level decision and notes. |
| GET and POST /api/report/{id}/assistant, POST /api/report/{id}/assistant/review | Retrieve the latest draft, generate a new version, or record a version-specific review decision. |
| GET /api/report/{id}/assistant/progress and /api/report/{id}/assistant/pdf | Read the current workflow stage or download the latest approved assistant version. |

## Screenshots

![FinSight welcome dashboard](docs/screenshots/welcome.png)

| View | Screenshot placeholder |
| --- | --- |
| Overview | Capture the demo ledger’s KPI cards and monthly expenditure chart. |
| Risk Investigation | Capture an expanded flagged record showing a SHAP reason and review status. |
| Assistant and Audit History | Capture a local draft and its saved audit row using only synthetic data. |

## Testing

Backend tests run with pytest and FastAPI TestClient. From **backend/** with the virtual environment active:

~~~text
python -m pip install -r requirements-dev.txt
python -m pytest -q
~~~

From **frontend/** run **npm test** and **npm run build**. The recorded QA run passed **29 backend tests, 14 subtests, and 3 frontend tests**. Chrome verified the six views, upload validation, filtering, persistent transaction review, assistant approval, PDF download, and history recovery after a backend restart. The [QA report](QA_REPORT.md) documents the cases tested and remaining limits.

## Limitations and future work

- The workspace credential is stored in the browser. Shared accounts, credential recovery, organizational authorization, and public deployment are outside this demo. Keep both services on loopback.
- This benchmark measures synthetic anomalies. Its 235 false positives demonstrate why alert review remains necessary. Evaluation against approved labelled data and calibration across multiple ledgers are future work.
- Gemini is optional and uses existing evidence. Live verification with synthetic data confirmed structured analysis on gemini-3.5-flash-lite and fallback when the configured account hit a quota on gemini-4-neon. PostgreSQL, high-volume concurrent uploads, and production capacity remain outside verification.
- Future work includes organization-level authentication, retention and backup policies, broader evaluated ledger populations, and documented approval controls for shared deployments. See [ROADMAP.md](ROADMAP.md).

## Data rights, provenance, and attribution

The [demo generator and CSV](backend/sample_data/README.md) are original synthetic fixtures with express permission for reuse. The separate [benchmark](backend/evaluation/README.md) also generates its inputs locally. Third-party runtime and build dependencies retain their own terms. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for verification and distribution guidance.

The supplied workspace referenced AuditTrail AI. The public upstream repository showed no reuse license, and prior source provenance remains unresolved. Documented FinSight additions are distinguishable from inherited files. Confirm rights to the inherited application before publishing or redistributing it. [AuditTrail AI](https://github.com/Harshitha-Yallamati/AuditTrailAI) · [GitHub licensing guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)
