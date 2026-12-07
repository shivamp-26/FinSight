# FinSight QA and security review

Review date **8 December 2026**. Verification used Windows, Python 3.12, Node.js 20, SQLite, Chrome, and synthetic ledgers. The tests exercise the local workspace. This review does not certify the application for shared or public deployment.

## Functional and edge-case checks

| Area | Evidence |
| --- | --- |
| CSV ingestion and preprocessing | FastAPI TestClient covered empty CSVs, non-CSV extensions, invalid UTF-8, missing headers and amounts, a single zero-amount row, negative values, repeated rows, invalid dates, and a ledger of 12,000 rows at roughly 12 MiB. Parser tests also cover locale-specific numbers, column mapping, and ambiguous schemas. |
| Financial analytics | Tests asserted signed totals, duplicate counts, monthly expenditure, and vendor filtering against known fixtures. Chrome exercised the overview, filtered charts, and risk investigation against the loopback API. |
| Model and explanations | The real detector ran through HTTP on the large ledger. Tests checked Benford applicability, verified Tree SHAP explanations, and 0–100 risk bounds. The backend suite checks reproducibility, explanation reconstruction, and a working fallback when explanation verification fails. |
| Assistant and review | TestClient and Chrome exercised local draft generation and approval. Automated tests also cover timeout retries, invalid provider evidence IDs, provider request minimization, and a persistent local fallback. Gemini transport responses were mocked for those cases. |
| PDF, storage and history | The suite checked PDF bytes and cache policy, database reconnects, schema upgrade, rollback after a failed write, and persistent auditor notes and transaction reviews. Chrome downloaded the PDF, reopened the audit, and exercised confirmed deletion. |
| Invalid responses | Node tests checked malformed JSON, invalid payloads, and unknown assistant evidence IDs. Chrome injected an invalid success response for Audit History, verified an error state, and recovered with Retry. |

## Security checks and fixes

| Area | Result |
| --- | --- |
| Credentials and scope | Pattern scan found no Gemini keys or private-key blocks in the inspected project sources. Gemini credentials remain server-side environment variables. The browser holds a bearer workspace credential, and the database stores its hash. |
| Upload limits | Added a request-body byte limit before multipart parsing and capped CSV dimensions at 50,000 records and 128 columns. Tests reject announced oversize requests, streamed bodies over the limit, and a CSV beyond the record cap. |
| CORS and network exposure | Restricted origins and HTTP hosts to loopback names, bound Docker’s published ports to loopback, and disabled the public deployment blueprint. Tests verified allowed and denied CORS preflights and rejection of an untrusted host. |
| Authorization and confidentiality | Verified a different workspace cannot read, review, or delete a saved audit or download its PDF. Verified no-store on a protected PDF response. The documented server and Docker startup disable access logs to avoid logging search terms. Database failure responses omit internal diagnostics. |
| SQL and rendered text | Reviewed parameterized SQLAlchemy queries and enumerated sort and review parameters. A search test confirms wildcard characters are taken literally. Chrome confirmed ledger text containing an HTML tag is displayed as text. |
| Prompt injection | Assistant tests confirm uploaded descriptions, references, names, and amounts stay out of provider requests. Only allowlisted evidence IDs can influence report ordering. The financial claims remain server-generated. |

## Test execution

| Check | Final result |
| --- | --- |
| Backend pytest and FastAPI TestClient | 29 tests and 14 subtests passed, 0 failed. |
| Frontend `npm test` | 3 passed, 0 failed. |
| Clean frontend install and production build | `npm ci` and Vite build passed. |
| Chrome and Playwright regression | Passed all six views, upload error recovery, analytics filtering, finding review, assistant approval, PDF download, mobile layout, and history deletion. The saved assistant approval remained visible after restarting the backend. |
| Model benchmark | Generated result JSON matched the checked-in synthetic benchmark byte-for-byte. |
| Python dependency check and OSV audit | No version conflicts in the installed environment. OSV reported zero known vulnerabilities across 79 resolved packages. |
| npm dependency audit | Zero known vulnerabilities reported in the updated lockfile. |

The review updated FastAPI, Starlette, the multipart parser, LangGraph and its affected dependencies, pytest, and the Vite toolchain. The browser ran against a production preview and a temporary SQLite database on loopback. Use the [test commands](README.md#tests) to rerun the repository suites.

## Documentation and welcome dashboard follow-up

The replacement 1,000-row demo CSV reproduced byte-for-byte. An isolated Python environment installed the runtime manifest and completed ingestion, verified SHAP, SQLite persistence, dotenv loading, and PDF export without Matplotlib or the development server extras. The benchmark JSON again matched the checked-in results.

Chrome verified the welcome screen, empty and populated recent audit states, and desktop and 390-pixel layouts. The production build on isolated loopback ports passed navigation, byte-identical sample download, demo submission and recovery from an injected service error, persisted history selection, and independent CSV upload. The successful demo returned 1,000 analyzed rows and replaced the welcome screen with computed analytics. See the [welcome screenshot](docs/screenshots/welcome.png).

## Assistant revision and provider verification

The configured retired model returned HTTP 404 on a synthetic probe. The replacement `gemini-3.5-flash-lite` returned valid structured output. Chrome verified a live three-stage Gemini run and separately exercised the quota fallback from `gemini-4-neon`. The test sent anonymous labels derived from a synthetic ledger. Local generation, regeneration, evidence drill-down, feedback-driven revision, approval after confirmation, saved version history, refresh persistence, and approved PDF download were also exercised. Backend regressions cover provider response validation, timeout fallback, stage progress, evidence preservation, and denial of PDF export to another workspace.

## Remaining limitations

- FinSight is a local, single-user demo. Workspace tokens do not provide individual login, recovery, expiration, or rate limiting. Keep it on loopback and protect the SQLite file with operating-system permissions.
- PostgreSQL, Docker runtime, parallel-user load, and deployment on an external host were outside verification. The large-ledger result verifies one supported input, not application throughput.
- Dependency scans check published advisories. They do not cover unpublished defects. Credential checks were a source-pattern scan, not a scan of repository history or external secrets stores.
- Vite still reports a JavaScript chunk-size warning. Python dependencies emit deprecation warnings on Python 3.12. Neither warning prevented the tested workflows from completing.
