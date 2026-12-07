import { useEffect, useRef, useState } from "react";
import { ArrowDownToLine, ChevronDown, CircleCheck, FileText, ScanLine, Sparkles } from "lucide-react";
import { downloadAssistantReport, getAssistantProgress, requestAssistant } from "../api";

const statuses = { pending_review: "Awaiting Review", approved: "Approved", changes_requested: "Revision Requested", revised: "Revised" };
const modes = { gemini: "Gemini AI Analysis", local: "Local Analysis", fallback: "Local Fallback — Gemini Unavailable" };
const sections = [["overview", "Executive summary"], ["financial", "Financial insights"], ["risk", "Risk findings"],
  ["actions", "Corrective actions"], ["history", "Versions"]];
const dateTime = (value) => value ? new Date(value).toLocaleString() : "—";
const count = (value) => Number.isFinite(value) ? value.toLocaleString() : "—";

function Evidence({ item, code }) {
  return <div className="assistant-evidence">
    <span className="assistant-reference">[{code}]</span>
    {item.severity && <span className={"risk risk--" + item.severity.toLowerCase()}>{item.severity} risk</span>}
    <p>{item.detail}</p>
    {item.reasons?.length > 0 && <ul>{item.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}
    {item.impact && <p className="muted"><strong>Review implication</strong> · {item.impact}</p>}
  </div>;
}

function Modal({ title, onClose, children }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => { if (element.open) element.close(); };
  }, []);
  return <dialog ref={dialog} className="assistant-dialog" aria-labelledby="assistant-dialog-title"
    onCancel={(event) => { event.preventDefault(); onClose(); }}>
    <h3 id="assistant-dialog-title">{title}</h3>
    {children}
  </dialog>;
}

export default function AuditAssistant({ audit }) {
  const reportId = audit.report_id;
  const [report, setReport] = useState(null);
  const [mode, setMode] = useState("local");
  const [section, setSection] = useState("overview");
  const [busy, setBusy] = useState("Loading assistant…");
  const [generating, setGenerating] = useState(false);
  const [stage, setStage] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reference, setReference] = useState(null);
  const [editing, setEditing] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [focus, setFocus] = useState("general");
  const [attempt, setAttempt] = useState(0);
  const operation = useRef(false);

  useEffect(() => {
    let active = true;
    requestAssistant(reportId).then((data) => {
      if (!active) return;
      setReport(data);
      if (data) setMode(data.requested_mode ?? (data.mode === "gemini" ? "gemini" : "local"));
    }).catch((err) => { if (active) setError(err.message); }).finally(() => { if (active) setBusy(""); });
    return () => { active = false; };
  }, [reportId, attempt]);

  useEffect(() => {
    if (!generating) return;
    const controller = new AbortController();
    async function poll() {
      try {
        const progress = await getAssistantProgress(reportId, controller.signal);
        if (!controller.signal.aborted && progress.stage) setStage(progress.stage);
      } catch { /* The generation request reports any authoritative error. */ }
    }
    const interval = setInterval(poll, 650);
    return () => { controller.abort(); clearInterval(interval); };
  }, [generating, reportId]);

  async function perform(label, action) {
    if (operation.current) return;
    operation.current = true;
    setBusy(label);
    setError("");
    setNotice("");
    try { await action(); }
    catch (err) { setError(err.message); }
    finally { operation.current = false; setBusy(""); }
  }

  async function generate(prior = report) {
    setStage("Preparing evidence");
    setGenerating(true);
    try {
      const next = await requestAssistant(reportId, "", { allow_external: mode === "gemini", version: prior?.version });
      setReport(next);
      setSection("overview");
      setNotice(next.status === "revised" ? "Revised draft saved and ready for review." : "Draft saved and ready for review.");
    } finally { setGenerating(false); }
  }

  function approve() {
    if (!window.confirm("Approve this version for export?")) return;
    perform("Saving approval…", async () => {
      setReport(await requestAssistant(reportId, "/review", { decision: "approved", version: report.version }));
      setNotice("Draft approved. The approved report is available for download.");
    });
  }

  function submitFeedback(event) {
    event.preventDefault();
    if (!feedback.trim()) return;
    setEditing(false);
    perform("Saving revision request…", async () => {
      const requested = await requestAssistant(reportId, "/review", {
        decision: "changes_requested", version: report.version, feedback: feedback.trim(), focus,
      });
      setReport(requested);
      setNotice("Feedback saved.");
      await generate(requested);
    });
  }

  const metrics = report?.metrics;
  const risk = metrics?.risk_distribution ?? audit.analytics.risk_distribution;
  const availableForReview = report && ["pending_review", "revised"].includes(report.status);

  return <section className="assistant-workspace" aria-label="AI Audit Assistant">
    <div className="panel assistant-top">
      <div><h2><Sparkles size={21} aria-hidden="true" /> {report?.audit_name ?? audit.filename}</h2>
        <div className="assistant-meta">
          <span className="status-chip">{generating ? "Draft in progress" : statuses[report?.status] ?? "Draft not started"}</span>
          {report && <><strong>{modes[report.mode] ?? "Provider not recorded"}</strong>
            {report.model && <span>{report.model}</span>}
            <span>Version {report.version} · Generated {dateTime(report.generated_at)}</span>
            {report.approved_at && <span>Approved {dateTime(report.approved_at)}</span>}</>}
        </div>
      </div>
      <div className="assistant-toolbar">
        <label>Analysis mode
          <select value={mode} disabled={!!busy} onChange={(event) => setMode(event.target.value)}>
            <option value="local">Local Analysis — Statistical and ML-based</option>
            <option value="gemini">AI-Powered Analysis — Gemini</option>
          </select>
        </label>
        <button className="primary" type="button" disabled={!!busy} onClick={() => perform("Generating…", () => generate())}>
          {report?.status === "changes_requested" ? "Revise draft" : report ? "Regenerate Insights" : "Generate Insights"}
        </button>
        {report?.approved_version && <button className="secondary assistant-download" type="button" disabled={!!busy}
          onClick={() => perform("Downloading approved report…", () => downloadAssistantReport(reportId, report.approved_version))}>
          <ArrowDownToLine size={16} aria-hidden="true" /> Download Audit Report
        </button>}
      </div>
      {mode === "gemini" && <p className="muted">Gemini receives anonymous evidence labels and review topics. Ledger values and reviewer notes stay local.</p>}
      {report?.fallback_reason && <p className="assistant-warning">{report.fallback_reason}
        {report.provider_steps?.length > 0 && " Some stages completed with Gemini. Remaining stages used local analysis."}</p>}
      {report?.revised_from && <p className="muted">Revises version {report.revised_from}. {report.mode === "local" ? "Local reprioritization used the review focus." :
        report.mode === "fallback" ? "Gemini did not complete the full revision. Review the local fallback before approving." : "Gemini used the derived review topics."}</p>}
    </div>
    {busy && <p className="feedback" role="status">{generating ? stage + "…" : busy}</p>}
    {notice && <p className="success feedback" role="status">{notice}</p>}
    {error && <p className="error feedback" role="alert">{error}{" "}
      <button type="button" className="text-button" disabled={!!busy} onClick={() => {
        setBusy("Loading assistant…"); setError(""); setAttempt((value) => value + 1);
      }}>Refresh draft</button></p>}

    <div className="assistant-metrics" aria-label="Audit metrics">
      <div><span>Total transactions</span><strong>{count(audit.total_transactions)}</strong></div>
      <div><span>Flagged transactions</span><strong>{count(audit.analytics.kpis.suspicious_transaction_count)}</strong></div>
      <div><span>High-risk findings</span><strong>{count(metrics?.high_risk_findings)}</strong></div>
      <div><span>Risk distribution</span><ul>{risk.map(({ level, count: total }) => <li key={level}><b>{level}</b> {count(total)}</li>)}</ul></div>
    </div>
    <p className="muted assistant-screening">Risk signals guide audit review. Confirming fraud requires investigation.</p>

    {!report && !busy && <div className="panel"><h3><FileText size={17} aria-hidden="true" /> Prepare the first draft</h3>
      <p className="muted">Choose an analysis mode to generate executive priorities, supporting evidence, and corrective actions.</p></div>}
    {report && <section className="panel assistant-content">
      <nav className="assistant-sections" aria-label="Assistant report sections">
        {sections.map(([id, label]) => <button key={id} type="button" aria-pressed={section === id} onClick={() => setSection(id)}>{label}</button>)}
      </nav>
      {section === "overview" && <><h3>Executive priorities</h3><ol className="assistant-items">
        {report.executive_summary.map((code) => <li key={code}><strong>{report.evidence[code].title}</strong>
          {report.evidence[code].impact && <p>{report.evidence[code].impact}</p>}
          <button className="text-button" type="button" onClick={() => setReference(code)}>View Supporting Evidence [{code}]</button></li>)}
      </ol><details className="assistant-limitations"><summary>Data quality and limitations</summary>
        {report.limitations.map((code) => <Evidence key={code} code={code} item={report.evidence[code]} />)}
      </details></>}
      {section === "financial" && <><h3>Financial insights</h3><ul className="assistant-items">
        {report.financial_summary.map((code) => <li key={code}><strong>{report.evidence[code].title}</strong><Evidence code={code} item={report.evidence[code]} /></li>)}
      </ul></>}
      {section === "risk" && <><h3>Prioritized risk findings</h3>
        {report.risk_findings.map((code) => {
          const item = report.evidence[code];
          return <details key={code} className="assistant-finding">
            <summary><ScanLine size={17} aria-hidden="true" /><strong>{item.title}</strong>
              {item.severity && <span className={"risk risk--" + item.severity.toLowerCase()}>{item.severity}</span>}
              <ChevronDown size={16} aria-hidden="true" /></summary>
            <Evidence code={code} item={item} />
          </details>;
        })}
      </>}
      {section === "actions" && <><h3>Recommended corrective actions</h3>
        {report.recommendations.length ? <ul className="assistant-items">{report.recommendations.map(({ evidence_id, evidence_ids, action }) =>
          <li key={evidence_id + action}><strong>{action}</strong><div className="assistant-toolbar">{(evidence_ids ?? [evidence_id]).map((code) =>
            <button key={code} type="button" className="text-button" onClick={() => setReference(code)}>View Supporting Evidence [{code}]</button>)}</div></li>)}
        </ul> : <p className="muted">The selected findings have no targeted corrective actions.</p>}
      </>}
      {section === "history" && <><h3>Version history</h3><ol className="assistant-items">
        {report.history?.map((entry) => <li key={entry.version}><strong>Version {entry.version} · {statuses[entry.status]}</strong>
          <p>Generated {dateTime(entry.created_at)}{entry.approved_at && " · Approved " + dateTime(entry.approved_at)}</p>
          {entry.feedback && <p>Reviewer feedback: {entry.feedback}</p>}
        </li>)}
      </ol></>}
    </section>}

    {availableForReview && <div className="panel assistant-review">
      <div><h3>Human review</h3><p className="muted">Approve this version for export or specify what the revision should address.</p></div>
      <div className="assistant-toolbar">
        <button type="button" className="secondary" disabled={!!busy} onClick={() => { setFeedback(""); setFocus("general"); setEditing(true); }}>Request changes</button>
        <button type="button" className="primary assistant-download" disabled={!!busy} onClick={approve}><CircleCheck size={16} aria-hidden="true" /> Approve draft</button>
      </div>
    </div>}
    {reference && <Modal title={report.evidence[reference].title} onClose={() => setReference(null)}>
      <Evidence item={report.evidence[reference]} code={reference} />
      <button type="button" className="secondary" onClick={() => setReference(null)}>Close evidence</button>
    </Modal>}
    {editing && <Modal title="Request changes" onClose={() => setEditing(false)}>
      <form className="assistant-revision-form" onSubmit={submitFeedback}>
        <label>Revision focus<select value={focus} onChange={(event) => setFocus(event.target.value)}>
          <option value="general">General review</option><option value="financial">Financial analysis</option>
          <option value="risk">Risk investigation</option><option value="quality">Data quality</option>
        </select></label>
        <label>Reviewer feedback<textarea required maxLength={2000} rows={4} value={feedback}
          onChange={(event) => setFeedback(event.target.value)} /></label>
        <p className="muted">The original evidence stays fixed. Gemini can use derived review topics when available.</p>
        <div className="assistant-toolbar"><button type="button" className="secondary" onClick={() => setEditing(false)}>Cancel</button>
          <button className="primary" type="submit" disabled={!feedback.trim()}>Save feedback and revise</button></div>
      </form>
    </Modal>}
  </section>;
}
