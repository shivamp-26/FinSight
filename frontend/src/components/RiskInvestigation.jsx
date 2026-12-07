import { Fragment, useEffect, useState } from "react";
import { getFindings, reviewFinding } from "../api";
import BenfordChart from "./BenfordChart";

const statuses = ["Pending", "Reviewed", "Confirmed Concern", "Dismissed"];
const columns = [["source_row", "Transaction"], ["amount", "Amount"], ["vendor", "Vendor"],
  ["date", "Date"], ["score", "Risk score"], ["status", "Review status"]];
const defaults = { q: "", risk: "", status: "", sort: "score", direction: "desc", offset: 0 };
const money = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function FindingDetail({ auditId, row, onSaved }) {
  const [status, setStatus] = useState(row.status);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await reviewFinding(auditId, row.source_row, status);
      onSaved(row.source_row, status);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  return <div className="finding-detail">
    <div><h4>Evidence for CSV record {row.source_row}</h4>
      <ul>{row.finding.reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ul>
      {row.reviewed_at && <p className="muted">Reviewed {new Date(row.reviewed_at).toLocaleString()}</p>}
    </div>
    <form onSubmit={save} className="finding-review">
      <label>Transaction review status
        <select value={status} onChange={(event) => setStatus(event.target.value)} disabled={busy}>
          {statuses.map((option) => <option key={option}>{option}</option>)}
        </select>
      </label>
      <button className="primary" disabled={busy}>{busy ? "Saving…" : "Save transaction review"}</button>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  </div>;
}

export default function RiskInvestigation({ result }) {
  const [filters, setFilters] = useState(defaults);
  const [response, setResponse] = useState(null);
  const [expanded, setExpanded] = useState(null);
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState("");
  const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== "")).toString();
  const key = query + ":" + refresh;
  useEffect(() => {
    const controller = new AbortController();
    const timeout = setTimeout(() => {
      getFindings(result.report_id, query, controller.signal)
        .then((data) => { if (!controller.signal.aborted) setResponse({ key, data }); })
        .catch((err) => { if (!controller.signal.aborted) setResponse({ key, error: err.message }); });
    }, 150);
    return () => { clearTimeout(timeout); controller.abort(); };
  }, [result.report_id, query, key]);
  const current = response?.key === key ? response : null;
  const change = (updates) => { setExpanded(null); setFilters((previous) => ({ ...previous, offset: 0, ...updates })); };

  return <>
    <section className="panel finding-panel">
      <div className="section-intro"><h2>Flagged transactions</h2>
        <p className="muted">Investigate model and rule signals, then record a disposition for each transaction.</p></div>
      <div className="analytics-fields finding-filters">
        <label>Search flagged transactions
          <input type="search" value={filters.q} maxLength={120} placeholder="CSV record, vendor or date"
            onChange={(event) => change({ q: event.target.value })} />
        </label>
        <label>Risk level<select aria-label="Filter by risk level" value={filters.risk} onChange={(event) => change({ risk: event.target.value })}>
          <option value="">All risk levels</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
        </select></label>
        <label>Review status<select aria-label="Filter by review status" value={filters.status} onChange={(event) => change({ status: event.target.value })}>
          <option value="">All statuses</option>{statuses.map((status) => <option key={status}>{status}</option>)}
        </select></label>
        <button type="button" onClick={() => change(defaults)}>Clear filters</button>
      </div>
      {message && <p className="success" role="status">{message}</p>}
      {!current && <p role="status">Loading flagged transactions…</p>}
      {current?.error && <p className="error" role="alert">{current.error} <button onClick={() => setRefresh(refresh + 1)}>Retry</button></p>}
      {current?.data && (current.data.items.length ? <>
        <div className="table-wrap"><table className="table investigation-table">
          <thead><tr>{columns.map(([field, label]) => <th key={field} scope="col" aria-sort={filters.sort === field ? (filters.direction === "asc" ? "ascending" : "descending") : "none"}>
            <button className="sort-button" onClick={() => change({ sort: field, direction: filters.sort === field && filters.direction === "asc" ? "desc" : "asc" })}>
              {label}{filters.sort === field && <span aria-hidden="true">{filters.direction === "asc" ? " ↑" : " ↓"}</span>}
            </button>
          </th>)}<th scope="col">Anomaly explanation</th></tr></thead>
          <tbody>{current.data.items.map((row) => <Fragment key={row.source_row}>
            <tr><td>CSV {row.source_row}</td><td className="numeric">{money.format(row.amount)}</td><td>{row.vendor || "—"}</td>
              <td>{row.date || "—"}</td><td><span className={"risk risk--" + row.risk}>{row.risk} · {row.score.toFixed(1)}</span></td>
              <td><span className="status-chip">{row.status}</span></td><td>
                <button className="text-button" aria-expanded={expanded === row.source_row} onClick={() => setExpanded(expanded === row.source_row ? null : row.source_row)}>
                  {expanded === row.source_row ? "Hide evidence" : "Inspect evidence"}
                </button>
                <p className="reason-preview">{row.finding.reasons[0]}</p>
              </td></tr>
            {expanded === row.source_row && <tr><td colSpan={7}><FindingDetail auditId={result.report_id} row={row} onSaved={(id, status) => {
              setMessage("CSV record " + id + " saved as " + status + ".");
              setExpanded(null);
              setRefresh((value) => value + 1);
            }} /></td></tr>}
          </Fragment>)}</tbody>
        </table></div>
        <div className="table-footer">
          <span>{filters.offset + 1}–{filters.offset + current.data.items.length} of {current.data.total.toLocaleString()} flagged transactions</span>
          <div className="history-actions">
            <button disabled={!filters.offset} onClick={() => change({ offset: filters.offset - 25 })}>Previous</button>
            <button disabled={filters.offset + 25 >= current.data.total} onClick={() => change({ offset: filters.offset + 25 })}>Next</button>
          </div>
        </div>
      </> : <p>{filters.offset ? "No transactions on this page." : "No flagged transactions match your filters."}
        {filters.offset > 0 && <button onClick={() => change({ offset: Math.max(0, filters.offset - 25) })}>Previous</button>}</p>)}
    </section>
    <BenfordChart benford={result.benford} />
  </>;
}
