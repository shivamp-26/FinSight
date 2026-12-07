import { useEffect, useState } from "react";
import {
  Activity, ArrowDownToLine, ArrowRight, BarChart3, Bot, FileCheck2, FileSpreadsheet,
  FolderClock, Plus, ScanLine, ShieldCheck, UploadCloud,
} from "lucide-react";
import { getAudit, getHistory } from "../api";
import { DemoAuditButton } from "./EmptyAuditState";
import sampleUrl from "../../../backend/sample_data/sample_transactions.csv?url&no-inline";

const sampleName = "sample_transactions.csv";
const capabilities = [
  [BarChart3, "Financial data analytics", "Reconcile ledger totals and compare expenditure by month, vendor, and category."],
  [Activity, "Intelligent anomaly detection", "Surface unusual postings, duplicate candidates, and amount patterns."],
  [ShieldCheck, "Explainable AI and risk assessment", "Inspect the transaction evidence and model reasons behind each flag."],
  [Bot, "Agentic AI audit assistant", "Prepare an evidence-linked review draft with local or optional Gemini prioritization."],
  [FileCheck2, "Automated audit reporting", "Download the audit PDF and keep human review decisions with the saved audit."],
];
const steps = [
  [UploadCloud, "Upload ledger"], [BarChart3, "Analyze transactions"], [ScanLine, "Investigate risks"],
  [Bot, "Generate AI insights"], [FileCheck2, "Export audit report"],
];

export async function demoFile() {
  const response = await fetch(sampleUrl);
  if (!response.ok) throw new Error("The sample CSV could not be loaded. Please retry.");
  return new File([await response.blob()], sampleName, { type: "text/csv" });
}

function RecentAudits({ onOpen, busy }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [opening, setOpening] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    getHistory(0, 4).then((rows) => { if (active) setResult(rows); })
      .catch((err) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [attempt]);

  async function view(id) {
    setOpening(id);
    setError("");
    try { onOpen(await getAudit(id)); }
    catch (err) { setError(err.message); }
    finally { setOpening(""); }
  }

  return <section className="welcome-section" aria-labelledby="recent-audits">
    <div className="welcome-section-heading">
      <div><h2 id="recent-audits">Recent audits</h2><p>Pick up where you left off.</p></div>
      <a className="welcome-text-link" href="#history">View all audits <ArrowRight size={15} aria-hidden="true" /></a>
    </div>
    {error && <p className="feedback error" role="alert">{error}{" "}
      <button type="button" className="text-button" onClick={() => {
        setError(""); setResult(null); setAttempt((count) => count + 1);
      }}>Retry</button>
    </p>}
    {result === null && !error && <p role="status" className="welcome-recent-empty">Loading recent audits…</p>}
    {result?.length === 0 && <div className="welcome-recent-empty"><FolderClock size={23} aria-hidden="true" />
      <div><strong>No audits yet</strong><p>Run a demo or upload a ledger to see completed audits here.</p></div>
    </div>}
    {result?.length > 0 && <ul className="welcome-recent-list">
      {result.map((audit) => <li key={audit.id}>
        <div className="recent-title"><FileSpreadsheet size={19} aria-hidden="true" /><strong>{audit.name}</strong></div>
        <span>{audit.transaction_count.toLocaleString()} transactions</span>
        <span>{audit.flagged_count.toLocaleString()} findings</span>
        <time dateTime={audit.completed_at}>{new Date(audit.completed_at).toLocaleDateString()}</time>
        <button type="button" className="text-button" disabled={busy || Boolean(opening)}
          aria-label={"View Audit: " + audit.name} onClick={() => view(audit.id)}>{opening === audit.id ? "Opening…" : "View Audit"}</button>
      </li>)}
    </ul>}
  </section>;
}

export default function WelcomeDashboard({ onDemo, onOpen, busy }) {
  function explore() {
    const target = document.getElementById("sample-dataset");
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "center" });
  }

  return <div className="welcome-dashboard">
    <section className="welcome-hero" aria-labelledby="welcome-heading">
      <div className="welcome-hero-content">
        <p className="welcome-eyebrow"><ShieldCheck size={16} aria-hidden="true" /> AI-powered financial audit &amp; risk analytics</p>
        <h2 id="welcome-heading">Welcome to FinSight</h2>
        <p className="welcome-description">Turn a transaction ledger into an audit you can investigate, explain, and share.</p>
        <div className="welcome-actions">
          <a className="primary welcome-start" href="#upload"><Plus size={17} aria-hidden="true" /> Upload Ledger</a>
          <button type="button" className="secondary welcome-explore" onClick={explore}>Explore Sample Dataset <ArrowRight size={16} aria-hidden="true" /></button>
        </div>
        <a className="welcome-history-link" href="#history"><FolderClock size={16} aria-hidden="true" /> Access previous audits</a>
      </div>
      <div className="welcome-illustration" aria-hidden="true">
        <div className="welcome-orbit"></div>
        <div className="illustration-main"><ShieldCheck strokeWidth={1.4} /></div>
        <div className="illustration-node illustration-ledger"><FileSpreadsheet /></div>
        <div className="illustration-node illustration-signal"><Activity /></div>
        <div className="illustration-node illustration-report"><FileCheck2 /></div>
      </div>
    </section>

    <section className="welcome-section" aria-labelledby="capabilities-heading">
      <div className="welcome-section-heading"><div><h2 id="capabilities-heading">Platform capabilities</h2><p>From ledger validation to a documented review.</p></div></div>
      <div className="welcome-capabilities">{capabilities.map(([Icon, title, description]) =>
        <article className="welcome-capability" key={title}>
          <span className="welcome-icon"><Icon size={21} aria-hidden="true" /></span><h3>{title}</h3><p>{description}</p>
        </article>)}</div>
    </section>

    <section className="welcome-section" aria-labelledby="workflow-heading">
      <div className="welcome-section-heading"><div><h2 id="workflow-heading">How FinSight works</h2></div></div>
      <ol className="welcome-workflow">{steps.map(([Icon, label]) => <li key={label}>
        <span className="welcome-step-icon"><Icon size={17} aria-hidden="true" /></span><span>{label}</span>
      </li>)}</ol>
    </section>

    <section className="welcome-section sample-panel" id="sample-dataset" tabIndex={-1} aria-labelledby="sample-heading">
      <span className="welcome-icon sample-icon"><FileSpreadsheet size={23} aria-hidden="true" /></span>
      <div><h2 id="sample-heading">Try a sample ledger</h2>
        <p>A synthetic CSV with fictional vendors, refunds, and repeated entries. Run the same audit pipeline used for your own uploads.</p></div>
      <div className="welcome-actions sample-actions">
        <DemoAuditButton busy={busy} onDemo={onDemo} />
        <a className="secondary" href={sampleUrl} download={sampleName}><ArrowDownToLine size={16} aria-hidden="true" /> Download sample CSV</a>
      </div>
    </section>

    <RecentAudits onOpen={onOpen} busy={busy} />
  </div>;
}
