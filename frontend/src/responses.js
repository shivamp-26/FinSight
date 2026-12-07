const object = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const strings = (value) => Array.isArray(value) && value.every((item) => typeof item === "string");
const number = (value) => Number.isFinite(value);
const review = (value) => object(value) && typeof value.status === "string";
const rows = (value, check) => Array.isArray(value) && value.every((row) => object(row) && check(row));
const text = (value) => typeof value === "string";
const optionalText = (value) => value === null || text(value);

function analytics(value) {
  const data = value?.analytics;
  const metrics = data?.kpis;
  return object(metrics) && ["total_transaction_count", "total_transaction_value", "suspicious_transaction_count",
    "high_risk_transaction_value", "duplicate_transaction_count", "high_risk_percentage", "flagged_transaction_value"]
    .every((name) => number(metrics[name]))
    && ["average_transaction_value", "median_transaction_value"].every((name) => metrics[name] === null || number(metrics[name]))
    && rows(data.monthly, (row) => text(row.month) && number(row.expenditure) && number(row.high_risk_count))
    && rows(data.risk_distribution, (row) => text(row.level) && number(row.count))
    && rows(data.vendors, (row) => optionalText(row.vendor) && number(row.expenditure))
    && rows(data.categories, (row) => optionalText(row.category) && number(row.expenditure))
    && rows(data.top_vendors, (row) => text(row.vendor) && number(row.transaction_value))
    && rows(data.outlier_distribution, (row) => text(row.band) && number(row.count))
    && rows(data.unusual_frequency, (row) => text(row.month) && number(row.count));
}

export const responseShapes = {
  workspace: (value) => typeof value?.token === "string" && /^[\w-]{43}$/.test(value.token),
  audit: (value) => typeof value?.report_id === "string" && typeof value.filename === "string"
    && analytics(value) && object(value.data_quality?.columns) && object(value.data_quality.missing_by_field)
    && object(value.data_quality.invalid_by_field) && object(value.benford)
    && (!value.benford.applicable || rows(value.benford.per_digit, (row) =>
      number(row.digit) && number(row.observed_pct) && number(row.expected_pct))) && object(value.summary)
    && strings(value.filter_options?.vendors) && strings(value.filter_options?.risk_levels),
  analytics,
  review,
  history: (value) => Array.isArray(value) && value.every((row) => typeof row?.id === "string"
    && typeof row.name === "string" && number(row.transaction_count) && number(row.flagged_count)),
  findings: (value) => number(value?.total) && Array.isArray(value.items)
    && value.items.every((row) => number(row?.source_row) && number(row.amount) && number(row.score)
      && typeof row.risk === "string" && review(row) && strings(row.finding?.reasons)),
  assistant: (value) => value === null || (review(value) && object(value.evidence)
    && ["executive_summary", "financial_summary", "risk_findings", "limitations"].every((section) =>
      strings(value[section]) && value[section].every((id) => object(value.evidence[id])))
    && Array.isArray(value.recommendations) && value.recommendations.every((row) =>
      typeof row?.action === "string" && object(value.evidence[row.evidence_id]) &&
      (row.evidence_ids === undefined || (strings(row.evidence_ids) && row.evidence_ids.every((id) => object(value.evidence[id])))))),
};

export async function readJson(response, validate = () => true) {
  const body = await response.json().catch(() => undefined);
  if (!response.ok) {
    const details = body?.detail;
    const message = Array.isArray(details)
      ? details.map((entry) => entry?.msg).filter((item) => typeof item === "string").join("; ")
      : typeof details === "string" ? details : "";
    throw Object.assign(new Error(message || "Request failed (" + response.status + ")."), { status: response.status });
  }
  if (body === undefined || !validate(body)) {
    throw new Error("The audit service returned an invalid response. Please retry.");
  }
  return body;
}
