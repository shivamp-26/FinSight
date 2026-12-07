# Third-party notices and source provenance

## Application source

FinSight includes an inherited application workspace and subsequent additions. The new SQLite audit history and ownership model, LangGraph review pipeline, evaluation tools, dashboard redesign, QA coverage, and replacement synthetic demo are documented separately from the inherited baseline. These notes identify the work performed in this workspace. They convey no ownership or reuse permission for inherited code.

The public AuditTrail AI repository, maintained by Harshitha Yallamati, describes the reference application. Its public root and README showed no license during this review. Verify the provenance of the supplied baseline and obtain any required permission before redistribution. This repository declares no blanket license for the inherited application. The [demo-data permission](backend/sample_data/README.md) applies only to the two replacement fixture files. [AuditTrail AI](https://github.com/Harshitha-Yallamati/AuditTrailAI) · [GitHub licensing guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

The release review found byte-for-byte matches with upstream in `frontend/src/components/BenfordChart.jsx`, `frontend/src/components/SummaryCards.jsx`, and `frontend/src/main.jsx`. These files are also present in the history reachable from the configured remote `main`. Confirm redistribution rights before using this history for a public release.

## Package terms

The figures below summarize the package terms declared by the installed distributions. Preserve the original copyright, license, and notice files when redistributing a dependency or its binaries. Some distributions, including NumPy, SciPy, and Matplotlib, carry additional notices for bundled components. Their shipped license and notice files are authoritative.

| Declared terms | Direct packages and explicit compatibility pins |
| --- | --- |
| MIT | FastAPI, Pydantic, SHAP, SQLAlchemy, LangGraph, LangGraph Checkpoint, LangGraph SDK, LangSmith, pytest, React, React DOM, Recharts, Vite, and Vite React Plugin |
| BSD family | Uvicorn, Starlette, Pandas, NumPy, SciPy, scikit-learn, ReportLab, HTTPX, python-dotenv, and source-map-js |
| Apache 2.0 | python-multipart |
| ISC | Lucide React. Preserve its package license, including its attribution for inherited icon work. [Lucide license](https://lucide.dev/license) |
| Matplotlib license agreement | Matplotlib, used by the evaluation and backend test environment |

The source repository declares Python and npm dependencies through manifests. A normal Python installation retains the distribution license files under its site-packages metadata. Preserve those files when copying wheels, packaging an environment, or redistributing a container. A frontend build emits **frontend/dist/THIRD_PARTY_LICENSES.md** for the bundled client. Distribute that file with the built frontend. If you redistribute a full development environment, preserve the package-manager notices for development dependencies too.

Gemini is an optional external service. Its software and service terms are separate from the application’s package licenses. The assistant also runs locally without a Gemini credential. [Gemini API terms](https://ai.google.dev/gemini-api/terms)
