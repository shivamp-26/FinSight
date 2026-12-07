import { useEffect, useState } from "react";
import { deleteAudit, getAudit, getHistory, saveReview } from "../api";

const pageSize = 50;
const statuses = ["Pending", "Reviewed", "Confirmed Concern", "Dismissed"];

export function AuditReview({ audit, onSaved }) {
  const [saved, setSaved] = useState(audit.review);
  const [status, setStatus] = useState(saved?.status ?? "Pending");
  const [notes, setNotes] = useState(saved?.notes ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const review = await saveReview(audit.report_id, { status, notes });
      setSaved(review);
      onSaved(review);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="panel audit-review" onSubmit={submit}>
      <h2>Manual audit review</h2>
      <label>Status
        <select value={status} onChange={(event) => setStatus(event.target.value)} disabled={busy}>
          {statuses.map((option) => <option key={option}>{option}</option>)}
        </select>
      </label>
      <label>Auditor notes
        <textarea maxLength={5000} rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} disabled={busy} />
      </label>
      <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save review"}</button>
      {saved?.reviewed_at && <p className="muted" role="status">{saved.status} · {new Date(saved.reviewed_at).toLocaleString()}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  );
}

export default function AuditHistory({ onOpen, onDelete, emptyState, auditBusy }) {
  const [rows, setRows] = useState([]);
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setBusy(true);
    setError("");
    getHistory(offset)
      .then((result) => { if (active) setRows(result); })
      .catch((err) => { if (active) setError(err.message); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [offset, reload]);

  async function open(id) {
    setBusy(true);
    setError("");
    try {
      onOpen(await getAudit(id));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  async function remove(audit) {
    if (!window.confirm("Permanently delete this audit and its source transactions, report, and reviews?")) return;
    setBusy(true);
    setError("");
    try {
      await deleteAudit(audit.id);
      onDelete(audit.id);
      if (rows.length === 1 && offset) setOffset(offset - pageSize);
      else setReload((value) => value + 1);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <h2>Audit History</h2>
      {error && <p className="error" role="alert">{error} <button onClick={() => setReload((value) => value + 1)}>Retry</button></p>}
      {busy && <p role="status">Loading audit history…</p>}
      {!busy && !error && !rows.length && (offset ? <p>No audits on this page.</p> : emptyState)}
      {rows.length > 0 && <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Audit identifier</th><th>Dataset</th><th>Transactions</th><th>Flagged</th><th>Audit date</th><th>Review status</th><th>Actions</th></tr></thead>
          <tbody>{rows.map((audit) => <tr key={audit.id}>
            <td title={audit.id}>{audit.id.slice(0, 8)}…</td><td>{audit.name}</td>
            <td>{audit.transaction_count.toLocaleString()}</td><td>{audit.flagged_count.toLocaleString()}</td>
            <td>{new Date(audit.completed_at).toLocaleString()}</td><td>{audit.review_status}</td>
            <td><div className="history-actions">
              <button disabled={busy || auditBusy} onClick={() => open(audit.id)}>View report</button>
              <button disabled={busy || auditBusy} onClick={() => remove(audit)}>Delete</button>
            </div></td>
          </tr>)}</tbody>
        </table>
      </div>}
      {(offset > 0 || rows.length === pageSize) && <div className="history-actions">
        <button disabled={busy || offset === 0} onClick={() => setOffset(offset - pageSize)}>Previous</button>
        <button disabled={busy || rows.length < pageSize} onClick={() => setOffset(offset + pageSize)}>Next</button>
      </div>}
    </section>
  );
}
