import { useEffect, useState } from "react";
import { BarChart3, Bot, FolderClock, LayoutDashboard, ShieldCheck, ShieldAlert, UploadCloud } from "lucide-react";
import FileUpload from "./components/FileUpload.jsx";
import SummaryCards from "./components/SummaryCards.jsx";
import FinancialDashboard, { Plot } from "./components/FinancialDashboard.jsx";
import RiskInvestigation from "./components/RiskInvestigation.jsx";
import AuditAssistant from "./components/AuditAssistant.jsx";
import AuditHistory, { AuditReview } from "./components/AuditHistory.jsx";
import ImportOptions from "./components/ImportOptions.jsx";
import ReportDownload from "./components/ReportDownload.jsx";
import WelcomeDashboard, { demoFile } from "./components/WelcomeDashboard.jsx";
import EmptyAuditState, { DemoAuditButton } from "./components/EmptyAuditState.jsx";
import { analyzeCsv, getAudit } from "./api";

const pages = {
  overview: "Overview Dashboard",
  upload: "Upload and Analyze",
  financial: "Financial Analytics",
  risk: "Risk Investigation",
  assistant: "AI Audit Assistant",
  history: "Audit History",
};
const pageIcons = { overview: LayoutDashboard, upload: UploadCloud, financial: BarChart3,
  risk: ShieldAlert, assistant: Bot, history: FolderClock };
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
  const [restoreAttempt, setRestoreAttempt] = useState(0);
  const [restoreError, setRestoreError] = useState("");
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
    if (!saved) { setRestoring(false); return; }
    let active = true;
    const stillSelected = () => active && sessionStorage.getItem(auditKey) === saved;
    getAudit(saved).then((audit) => { if (stillSelected()) setResult(audit); })
      .catch((err) => {
        if (!stillSelected()) return;
        if (err.status === 404 || err.status === 401) {
          sessionStorage.removeItem(auditKey);
          setError("The last selected audit is no longer available. Upload a ledger or open another audit from history.");
        } else {
          setRestoreError(err.message);
        }
      })
      .finally(() => { if (active) setRestoring(false); });
    return () => { active = false; };
  }, [restoreAttempt]);

  function open(audit) {
    sessionStorage.setItem(auditKey, audit.report_id);
    setResult(audit);
    setError("");
    setRestoreError("");
    window.location.hash = "overview";
  }

  async function runAudit(loadFile, importSettings) {
    setLoading(true);
    setError("");
    setNotice("");
    try {
      const file = await loadFile();
      setFileName(file.name);
      open(await analyzeCsv(file, importSettings));
      setNotice("Analysis complete. This audit was saved to history.");
    } catch (err) {
      setError(err.message || "Could not analyze the file.");
    } finally {
      setLoading(false);
    }
  }

  const runDemo = () => runAudit(demoFile, {});
  const auditBusy = loading || restoring;

  return <div className="dashboard-shell">
    <aside className="dashboard-sidebar">
      <a href="#overview" className="brand"><span className="brand-mark"><ShieldCheck size={22} aria-hidden="true" /></span><span>FinSight</span></a>
      <nav aria-label="Audit navigation">
        {Object.entries(pages).map(([key, label]) => {
          const Icon = pageIcons[key];
          return <a key={key} href={"#" + key} aria-current={page === key ? "page" : undefined}>
            <Icon size={17} aria-hidden="true" /><span>{label}</span></a>;
        })}
      </nav>
    </aside>
    <main className="dashboard-main" id="main-content">
      <header className="dashboard-header">
        <div><h1>{pages[page]}</h1>
          {result && page !== "history" && page !== "assistant" && <p className="muted active-dataset">{result.filename}</p>}
        </div>
        {result && ["overview", "risk"].includes(page) && <ReportDownload key={result.report_id} reportId={result.report_id} />}
      </header>
      {error && <p className="error feedback" role="alert">{error}</p>}
      {restoreError && <p className="error feedback" role="alert">Could not restore the selected audit. {restoreError}{" "}
        <button type="button" className="text-button" disabled={auditBusy} onClick={() => {
          setRestoreError(""); setRestoring(true); setRestoreAttempt((attempt) => attempt + 1);
        }}>Retry restoring audit</button></p>}
      {notice && <p className="success feedback" role="status">{notice}</p>}
      {loading && <p className="feedback" role="status">Analyzing and saving the ledger…</p>}
      {page === "history" && <AuditHistory auditBusy={auditBusy}
        emptyState={<EmptyAuditState module="history" onDemo={runDemo} busy={auditBusy} />}
        onOpen={(audit) => { setNotice(""); open(audit); }}
        onDelete={(id) => { if (id === result?.report_id) { setResult(null); sessionStorage.removeItem(auditKey); } setNotice("Audit deleted."); }} />}
      {page === "upload" && <div className="upload-layout">
        <section className="panel">
          <h2>Import a transaction ledger</h2>
          <p className="muted">Choose a CSV from your computer or drop the file below.</p>
          <ImportOptions settings={settings} onChange={setSettings} disabled={auditBusy} />
          <FileUpload onFileSelected={(file) => runAudit(() => file, settings)} disabled={auditBusy} />
          {fileName && <p className="muted">{fileName}</p>}
        </section>
        <aside className="panel upload-guide">
          <span className="welcome-icon"><UploadCloud size={21} aria-hidden="true" /></span>
          <h2>Before you upload</h2>
          <ul><li>Use a UTF-8 CSV with an amount column.</li><li>Add dates, vendors, and categories for more detailed analysis.</li>
            <li>Map custom headers in CSV import options.</li></ul>
          <p className="muted">Use the included synthetic ledger to see the full audit workflow.</p>
          <div className="welcome-actions"><DemoAuditButton onDemo={runDemo} busy={auditBusy} className="secondary" /></div>
        </aside>
      </div>}
      {!["history", "upload"].includes(page) && (
        restoring ? <p role="status">Loading the selected audit…</p> : result ? (
          page === "overview" ? <Overview key={result.report_id} result={result} onReview={(review) => setResult((current) => ({ ...current, review }))} /> :
          page === "financial" ? <FinancialDashboard key={result.report_id} result={result} /> :
          page === "risk" ? <RiskInvestigation key={result.report_id} result={result} /> :
          <AuditAssistant key={result.report_id} audit={result} />
        ) : page === "overview" ? <WelcomeDashboard busy={auditBusy} onDemo={runDemo}
          onOpen={(audit) => { setNotice(""); open(audit); }} /> :
          <EmptyAuditState module={page} onDemo={runDemo} busy={auditBusy} />
      )}
    </main>
  </div>;
}
