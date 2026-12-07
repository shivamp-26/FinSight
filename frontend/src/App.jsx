import { useEffect, useState } from "react";
import FileUpload from "./components/FileUpload.jsx";
import SummaryCards from "./components/SummaryCards.jsx";
import FinancialDashboard, { Plot } from "./components/FinancialDashboard.jsx";
import RiskInvestigation from "./components/RiskInvestigation.jsx";
import AuditAssistant from "./components/AuditAssistant.jsx";
import AuditHistory, { AuditReview } from "./components/AuditHistory.jsx";
import ImportOptions from "./components/ImportOptions.jsx";
import ReportDownload from "./components/ReportDownload.jsx";
import { analyzeCsv, getAudit } from "./api";

const pages = {
  overview: "Overview Dashboard",
  upload: "Upload and Analyze",
  financial: "Financial Analytics",
  risk: "Risk Investigation",
  assistant: "AI Audit Assistant",
  history: "Audit History",
};
const amounts = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const getPage = () => {
  const key = window.location.hash.slice(1);
  return Object.hasOwn(pages, key) ? key : "overview";
};
const auditKey = "finsight.active-audit";

function Overview({ result, onReview }) {
  const { analytics } = result;
  const k = analytics.kpis;
  return <>
    <SummaryCards summary={{
      "Total transactions": k.total_transaction_count.toLocaleString(),
      "Total transaction value": amounts.format(k.total_transaction_value),
      "Suspicious transactions": k.suspicious_transaction_count.toLocaleString(),
      "High-risk transaction value": amounts.format(k.high_risk_transaction_value),
      "Duplicate transactions": k.duplicate_transaction_count.toLocaleString(),
    }} />
    <div className="overview-charts">
      <Plot title="Monthly expenditure" rows={analytics.monthly} label="month" metric="expenditure"
        metricName="Expenditure" valueChart empty="No valid transaction dates were detected." />
      <Plot title="Risk distribution" rows={analytics.risk_distribution.map(({ level, count }) => ({
        level: level[0].toUpperCase() + level.slice(1), count,
      }))} label="level" metric="count" metricName="Transactions" />
    </div>
    <AuditReview audit={result} onSaved={onReview} />
  </>;
}

export default function App() {
  const [page, setPage] = useState(getPage);
  const [result, setResult] = useState(null);
  const [restoring, setRestoring] = useState(Boolean(sessionStorage.getItem(auditKey)));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [fileName, setFileName] = useState(null);
  const [settings, setSettings] = useState({});

  useEffect(() => {
    const changed = () => { setPage(getPage()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);

  useEffect(() => {
    const saved = sessionStorage.getItem(auditKey);
    if (!saved) return;
    let active = true;
    getAudit(saved).then((audit) => { if (active) setResult(audit); })
      .catch((err) => { if (active) { sessionStorage.removeItem(auditKey); setError(err.message); } })
      .finally(() => { if (active) setRestoring(false); });
    return () => { active = false; };
  }, []);

  function open(audit) {
    sessionStorage.setItem(auditKey, audit.report_id);
    setResult(audit);
    setError("");
    window.location.hash = "overview";
  }

  async function handleFile(file) {
    setLoading(true);
    setError("");
    setNotice("");
    setFileName(file.name);
    try {
      open(await analyzeCsv(file, settings));
      setNotice("Analysis complete. This audit was saved to history.");
    } catch (err) {
      setError(err.message || "Could not analyze the file.");
    } finally {
      setLoading(false);
    }
  }

  return <div className="dashboard-shell">
    <aside className="dashboard-sidebar">
      <a href="#overview" className="brand"><span aria-hidden="true" className="brand-mark">F</span><span>FinSight</span></a>
      <nav aria-label="Audit navigation">
        {Object.entries(pages).map(([key, label]) => <a key={key} href={"#" + key}
          aria-current={page === key ? "page" : undefined}>{label}</a>)}
      </nav>
    </aside>
    <main className="dashboard-main" id="main-content">
      <header className="dashboard-header">
        <div><h1>{pages[page]}</h1>
          {result && page !== "history" && <p className="muted active-dataset">{result.filename}</p>}
        </div>
        {result && ["overview", "risk"].includes(page) && <ReportDownload key={result.report_id} reportId={result.report_id} />}
      </header>
      {error && <p className="error feedback" role="alert">{error}</p>}
      {notice && <p className="success feedback" role="status">{notice}</p>}
      {page === "history" && <AuditHistory onOpen={(audit) => { setNotice(""); open(audit); }}
        onDelete={(id) => { if (id === result?.report_id) { setResult(null); sessionStorage.removeItem(auditKey); } setNotice("Audit deleted."); }} />}
      {page === "upload" && <section className="panel upload-page">
        <h2>Import a transaction ledger</h2>
        <p className="muted">Upload a UTF-8 CSV with an amount column. Map custom headers in the import options.</p>
        <ImportOptions settings={settings} onChange={setSettings} disabled={loading || restoring} />
        <FileUpload onFileSelected={handleFile} disabled={loading || restoring} />
        {fileName && <p className="muted">{fileName}</p>}
        {loading && <p role="status">Analyzing and saving transactions…</p>}
      </section>}
      {!["history", "upload"].includes(page) && (
        restoring ? <p role="status">Loading the selected audit…</p> : result ? (
          page === "overview" ? <Overview key={result.report_id} result={result} onReview={(review) => setResult((current) => ({ ...current, review }))} /> :
          page === "financial" ? <FinancialDashboard key={result.report_id} result={result} /> :
          page === "risk" ? <RiskInvestigation key={result.report_id} result={result} /> :
          <AuditAssistant key={result.report_id} reportId={result.report_id} />
        ) : <section className="panel dashboard-empty">
          <h2>Select an audit to get started</h2>
          <p className="muted">Upload a ledger or reopen a completed audit from history.</p>
          <div className="history-actions"><a className="primary" href="#upload">Upload a CSV</a>
            <a className="secondary" href="#history">Open audit history</a></div>
        </section>
      )}
    </main>
  </div>;
}
