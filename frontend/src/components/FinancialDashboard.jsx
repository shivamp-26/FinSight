import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getAnalytics } from "../api";
import SummaryCards from "./SummaryCards";

const emptyFilters = { start_date: "", end_date: "", vendor: "", risk: "" };
const money = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 6 });
const capitalize = (name) => name[0].toUpperCase() + name.slice(1);

export function Plot({ title, rows, label, metric, metricName, color = "var(--accent)", horizontal = false, empty, valueChart = false }) {
  return (
    <article className="panel analytics-chart">
      <h3>{title}</h3>
      {!rows.length ? <p className="muted">{empty || "No records for this view."}</p> : (
        <ResponsiveContainer width="100%" height={horizontal ? 280 : 230} minWidth={0}>
          <BarChart data={rows} layout={horizontal ? "vertical" : "horizontal"} margin={{ right: 18 }}>
            <CartesianGrid stroke="var(--border)" />
            <XAxis type={horizontal ? "number" : "category"} dataKey={horizontal ? undefined : label}
              stroke="var(--muted)" allowDecimals={valueChart} minTickGap={16} />
            <YAxis type={horizontal ? "category" : "number"} dataKey={horizontal ? label : undefined}
              stroke="var(--muted)" allowDecimals={valueChart} width={horizontal ? 105 : 70} />
            <Tooltip formatter={(value) => valueChart ? money.format(value) : value.toLocaleString()}
              contentStyle={{ background: "var(--panel)", borderColor: "var(--border)" }}
              itemStyle={{ color: "var(--text)" }} />
            <Bar dataKey={metric} name={metricName} fill={color} radius={[4, 4, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      )}
    </article>
  );
}

function DataQuality({ quality }) {
  return (
    <details className="panel analytics-quality" open>
      <summary>Upload data quality</summary>
      <SummaryCards summary={{
        "Input records": quality.input_records,
        "Analyzed records": quality.analyzed_records,
        "Dropped records": quality.dropped_records,
        "Records with missing fields": quality.records_with_missing_fields,
        "Records with invalid fields": quality.records_with_invalid_fields,
        "Exact duplicate records": quality.duplicate_records,
      }} />
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Field</th><th>CSV column</th><th>Missing</th><th>Invalid</th></tr></thead>
          <tbody>
            {Object.entries(quality.columns).map(([field, column]) => (
              <tr key={field}>
                <td>{capitalize(field)}</td><td>{column || "Unavailable"}</td>
                <td>{quality.missing_by_field[field] ?? "—"}</td>
                <td>{quality.invalid_by_field[field] ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export default function FinancialDashboard({ result }) {
  const [filters, setFilters] = useState(emptyFilters);
  const [response, setResponse] = useState(null);
  const options = result.filter_options;
  const invalidRange = filters.start_date && filters.end_date && filters.start_date > filters.end_date;
  const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== "")).toString();
  useEffect(() => {
    if (!query || invalidRange) return;
    const controller = new AbortController();
    getAnalytics(result.report_id, query, controller.signal)
      .then((data) => setResponse({ query, data }))
      .catch((error) => {
        if (!controller.signal.aborted) setResponse({ query, error: error.message });
      });
    return () => controller.abort();
  }, [result.report_id, query, invalidRange]);

  const current = !query ? result : response?.query === query ? response.data : null;
  const error = invalidRange ? "Start date must be on or before end date."
    : query && response?.query === query ? response.error : null;
  const analytics = current?.analytics;
  const k = analytics?.kpis;
  const setFilter = (field) => (event) => {
    const value = event.target.value;
    setFilters((previous) => ({ ...previous, [field]: value }));
    setResponse(null);
  };
  const vendorRows = (rows) => rows.slice(0, 10).map((row) => ({ ...row, name: row.vendor ?? "(Missing vendor)" }));
  const categoryRows = analytics?.categories.slice(0, 10).map((row) => ({ ...row, name: row.category ?? "(Missing category)" }));
  const outlierLabel = { below: "≤ −3", within: "Between −3 and 3", above: "≥ 3" };

  return (
    <section className="financial-dashboard">
      <DataQuality quality={result.data_quality} />
      <fieldset className="panel analytics-fields analytics-filters">
        <legend>Filter transactions</legend>
        {options.date_start && (
          <>
            <label>From <input type="date" value={filters.start_date} onChange={setFilter("start_date")} /></label>
            <label>Through <input type="date" value={filters.end_date} onChange={setFilter("end_date")} /></label>
          </>
        )}
        {options.vendors.length > 0 && <label>Vendor
          <select aria-label="Vendor" value={filters.vendor} onChange={setFilter("vendor")}>
            <option value="">All vendors</option>
            {options.vendors.map((vendor) => <option key={vendor}>{vendor}</option>)}
          </select>
        </label>}
        <label>Risk level
          <select aria-label="Risk level" value={filters.risk} onChange={setFilter("risk")}>
            <option value="">All risk levels</option>
            {options.risk_levels.map((level) => <option key={level} value={level}>{capitalize(level)}</option>)}
          </select>
        </label>
        {query && <button type="button" onClick={() => { setFilters(emptyFilters); setResponse(null); }}>Clear filters</button>}
      </fieldset>

      {error && <p className="error" role="alert">{error}</p>}
      {!error && !current && <p className="loading" role="status">Updating financial analytics…</p>}
      {!error && k && (
        <>
          <SummaryCards summary={{
            "Transaction count": k.total_transaction_count.toLocaleString(),
            "Total transaction value": money.format(k.total_transaction_value),
            "Average transaction value": k.average_transaction_value === null ? "—" : money.format(k.average_transaction_value),
            "Median transaction value": k.median_transaction_value === null ? "—" : money.format(k.median_transaction_value),
            "Suspicious transactions": k.suspicious_transaction_count.toLocaleString(),
            "High-risk transactions": k.high_risk_percentage.toLocaleString(undefined, { maximumFractionDigits: 2 }) + "%",
            "Flagged transaction value": money.format(k.flagged_transaction_value),
            "Potential duplicate transactions": k.duplicate_transaction_count.toLocaleString(),
          }} />
          {!k.total_transaction_count && <p className="muted" role="status">No transactions match these filters.</p>}
          <div className="analytics-grid">
            <Plot title="Monthly expenditure" rows={analytics.monthly} label="month" metric="expenditure" metricName="Expenditure"
              valueChart empty={options.date_start ? undefined : "No valid transaction dates were detected."} />
            <Plot title="High-risk transactions by month" rows={analytics.monthly} label="month" metric="high_risk_count"
              metricName="High-risk transactions" color="var(--danger)" empty={options.date_start ? undefined : "No valid transaction dates were detected."} />
            <Plot title="Vendor expenditure · top 10 groups" rows={vendorRows(analytics.vendors)} label="name" metric="expenditure"
              metricName="Expenditure" horizontal valueChart empty={options.vendors.length ? undefined : "No vendor values were detected."} />
            <Plot title="Category expenditure · top 10 groups" rows={categoryRows} label="name" metric="expenditure"
              metricName="Expenditure" horizontal valueChart empty="No category groups for this view." />
            <Plot title="Top vendors by gross transaction value" rows={vendorRows(analytics.top_vendors)} label="name"
              metric="transaction_value" metricName="Gross transaction value" horizontal valueChart />
            <Plot title="Risk distribution" rows={analytics.risk_distribution.map((row) => ({ ...row, level: capitalize(row.level) }))}
              label="level" metric="count" metricName="Transactions" />
            <Plot title="Unusual transaction frequency by month" rows={analytics.unusual_frequency} label="month" metric="count"
              metricName="Transactions in repeat groups" color="var(--warn)"
              empty={options.date_start ? "No groups of three or more same-day, same-amount transactions." : "No valid transaction dates were detected."} />
            <Plot title="Amount outlier distribution (z-score)" rows={analytics.outlier_distribution.map((row) => ({ ...row, band: outlierLabel[row.band] }))}
              label="band" metric="count" metricName="Transactions" color="var(--warn)" />
          </div>
          <p className="muted">Filters use the risk scores and flags computed for the full upload.</p>
        </>
      )}
    </section>
  );
}
