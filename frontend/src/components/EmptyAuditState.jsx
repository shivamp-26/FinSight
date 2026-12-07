import {
  Archive, ArrowRight, BarChart3, Bot, CalendarDays, ChartNoAxesCombined, CircleHelp,
  FileCheck2, FileSpreadsheet, ListChecks, Search, ShieldAlert, Sparkles, UploadCloud,
} from "lucide-react";

const modules = {
  financial: {
    icon: BarChart3,
    title: "Find the story in your ledger",
    description: "Upload a ledger to reconcile totals, compare spending, and explore trends across vendors and categories.",
    preview: "Financial dashboard preview",
    cards: [
      [ChartNoAxesCombined, "Ledger KPIs", "Signed totals, average and median values"],
      [CalendarDays, "Expenditure trends", "Monthly spending and high-risk activity"],
      [ListChecks, "Vendor and category analysis", "Concentration, repeat activity, and outliers"],
    ],
  },
  risk: {
    icon: ShieldAlert,
    title: "Investigate flagged transactions",
    description: "Analyze a ledger to surface unusual postings, then review the evidence behind each flag.",
    preview: "Investigation workspace preview",
    cards: [
      [Search, "Ranked findings", "Search by source record, vendor, or date"],
      [CircleHelp, "Supporting evidence", "Benford, duplicate signals, and model explanations"],
      [ListChecks, "Review decisions", "Save a disposition for each flagged record"],
    ],
  },
  assistant: {
    icon: Bot,
    title: "Prepare an evidence-linked audit draft",
    description: "Select an analyzed ledger so the assistant can connect financial findings, risk evidence, and suggested review actions.",
    preview: "Audit draft preview",
    cards: [
      [FileSpreadsheet, "Financial summary", "Computed totals, trends, and concentration"],
      [Sparkles, "Risk investigation", "Evidence-linked findings and limitations"],
      [FileCheck2, "Reviewer decision", "Approve a draft or request changes"],
    ],
  },
  history: {
    icon: Archive,
    title: "No saved audits yet",
    description: "A completed analysis is saved here. Reopen it to inspect the results, download its PDF, or continue a review.",
    preview: "Audit history preview",
    cards: [
      [FileSpreadsheet, "Dataset", "Original ledger name and transaction count"],
      [CalendarDays, "Audit activity", "Analysis date and finding count"],
      [FileCheck2, "Review status", "Audit decisions and report access"],
    ],
  },
};

export function DemoAuditButton({ onDemo, busy, className = "primary" }) {
  return <button type="button" className={className} disabled={busy} onClick={onDemo}>
    {busy ? "Analyzing ledger…" : "Try Demo Audit"} <ArrowRight size={16} aria-hidden="true" />
  </button>;
}

export default function EmptyAuditState({ module, onDemo, busy }) {
  const { icon: Icon, title, description, preview, cards } = modules[module];
  return <section className="empty-audit panel" aria-labelledby="empty-audit-title">
    <div className="empty-audit-header">
      <span className="welcome-icon"><Icon size={23} aria-hidden="true" /></span>
      <h2 id="empty-audit-title">{title}</h2>
      <p>{description}</p>
      <div className="welcome-actions">
        <a className="primary" href="#upload"><UploadCloud size={16} aria-hidden="true" /> Upload Ledger</a>
        <DemoAuditButton onDemo={onDemo} busy={busy} className="secondary" />
      </div>
    </div>
    <div className="empty-audit-preview">
      <p className="empty-preview-label">{preview}</p>
      <ul>{cards.map(([Feature, label, details]) => <li key={label}>
        <Feature size={18} aria-hidden="true" /><div><strong>{label}</strong><p>{details}</p></div>
      </li>)}</ul>
      <p className="empty-preview-caption">Available after an audit is completed or opened.</p>
    </div>
  </section>;
}
