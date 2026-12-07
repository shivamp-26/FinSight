import { useEffect, useState } from "react";
import { requestAssistant } from "../api";

const statuses = {
  pending_review: "Awaiting human review",
  approved: "Approved by reviewer",
  changes_requested: "Changes requested",
};

function Findings({ title, ids, evidence }) {
  return (
    <section>
      <h3>{title}</h3>
      <ul>
        {ids.map((id) => (
          <li key={id}><strong>{evidence[id].title} [{id}]</strong><p>{evidence[id].detail}</p></li>
        ))}
      </ul>
    </section>
  );
}

export default function AuditAssistant({ reportId }) {
  const [report, setReport] = useState(null);
  const [external, setExternal] = useState(false);
  const [busy, setBusy] = useState("Loading assistant status…");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    requestAssistant(reportId)
      .then((data) => { if (active) setReport(data); })
      .catch((err) => { if (active) setError(err.message); })
      .finally(() => { if (active) setBusy(""); });
    return () => { active = false; };
  }, [reportId]);

  async function submit(decision) {
    setBusy(decision ? "Saving review…" : "Preparing the audit draft…");
    setError("");
    try {
      setReport(await requestAssistant(
        reportId, decision ? "/review" : "", decision ? { decision } : { allow_external: external },
      ));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <section className="panel audit-assistant" aria-label="AI Audit Assistant">
      <h2>AI Audit Assistant</h2>
      <p className="muted">Drafts use evidence from the full upload. A reviewer must verify the findings.</p>
      {!report && (
        <div className="assistant-controls">
          <label><input type="checkbox" checked={external} disabled={!!busy} onChange={(event) => setExternal(event.target.checked)} />
            Allow Gemini to prioritize findings using anonymous signal labels
          </label>
          <button type="button" disabled={!!busy} onClick={() => submit()}>Generate AI Insights</button>
        </div>
      )}
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {report && (
        <>
          <p><strong>Human review</strong> · {statuses[report.status]}</p>
          <p className="muted">
            {report.mode === "local" ? "Local summary · Gemini was unavailable, unconfigured, or skipped."
              : report.mode === "mixed" ? "Gemini prioritization with local fallback for some steps."
              : "Gemini prioritized the findings. All facts come from the ledger analysis."}
          </p>
          <div className="assistant-grid">
            <Findings title="Executive summary" ids={report.executive_summary} evidence={report.evidence} />
            <Findings title="Financial summary" ids={report.financial_summary} evidence={report.evidence} />
            <Findings title="High-risk findings and explanations" ids={report.risk_findings} evidence={report.evidence} />
            <div>
              <Findings title="Data quality limitations" ids={report.limitations} evidence={report.evidence} />
              <h3>Recommended corrective actions</h3>
              {report.recommendations.length ? (
                <ul>{report.recommendations.map(({ evidence_id, action }) => (
                  <li key={evidence_id}>{action} <small>[{evidence_id}] {report.evidence[evidence_id].title}</small></li>
                ))}</ul>
              ) : <p className="muted">No targeted corrective actions were identified.</p>}
            </div>
          </div>
          {report.status === "pending_review" && (
            <div className="assistant-controls">
              <button type="button" disabled={!!busy} onClick={() => submit("approved")}>Approve draft</button>
              <button type="button" disabled={!!busy} onClick={() => submit("changes_requested")}>Request changes</button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
