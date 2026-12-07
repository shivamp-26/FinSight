"""Renders an audit report PDF summarizing the analysis for download."""
from __future__ import annotations

import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

styles = getSampleStyleSheet()
TITLE_STYLE = ParagraphStyle("TitleX", parent=styles["Title"], fontSize=20)
H2 = ParagraphStyle("H2", parent=styles["Heading2"], spaceBefore=14, spaceAfter=6)
BODY = styles["BodyText"]
SMALL = ParagraphStyle("Small", parent=styles["BodyText"], fontSize=8, leading=10)


def _summary_table(summary: dict) -> Table:
    rows = [["Metric", "Value"]]
    for k, v in summary.items():
        rows.append([k, str(v)])
    t = Table(rows, colWidths=[3 * inch, 3 * inch])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d1d5db")),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f4f6")]),
            ]
        )
    )
    return t


def _benford_table(benford: dict) -> Table:
    rows = [["Digit", "Observed %", "Expected %", "Diff"]]
    for d in benford.get("per_digit", []):
        rows.append([str(d["digit"]), f"{d['observed_pct']}%", f"{d['expected_pct']}%", f"{d['diff_pct']:+.2f}"])
    t = Table(rows, colWidths=[1 * inch, 1.5 * inch, 1.5 * inch, 1 * inch])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d1d5db")),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f4f6")]),
            ]
        )
    )
    return t


def _flagged_table(flagged: list[dict]) -> Table:
    rows = [["Risk", "Amount", "Date", "Description", "Reasons"]]
    for f in flagged[:50]:
        reasons = "; ".join(f.get("reasons", []))[:180]
        rows.append(
            [
                f"{f['risk_score']:.0f}",
                f"{f['amount']:.2f}",
                f.get("date", "-") or "-",
                (f.get("description", "-") or "-")[:30],
                Paragraph(escape(reasons), SMALL),
            ]
        )
    t = Table(rows, colWidths=[0.5 * inch, 0.8 * inch, 0.8 * inch, 1.4 * inch, 2.8 * inch], repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#7f1d1d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d1d5db")),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fef2f2")]),
            ]
        )
    )
    return t


def generate_pdf_report(
    filename: str,
    summary: dict,
    benford: dict,
    flagged: list[dict],
) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, topMargin=0.6 * inch, bottomMargin=0.6 * inch)
    story = []

    story.append(Paragraph("FinSight — Financial Audit & Risk Analytics Report", TITLE_STYLE))
    story.append(Paragraph(f"Source file: {escape(filename)}", BODY))
    story.append(Paragraph(f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", BODY))
    story.append(Spacer(1, 0.2 * inch))

    story.append(Paragraph("Summary", H2))
    story.append(_summary_table(summary))

    story.append(Paragraph("Benford's Law Analysis", H2))
    if benford.get("applicable"):
        story.append(Paragraph(benford["summary"], BODY))
        story.append(Spacer(1, 0.1 * inch))
        story.append(_benford_table(benford))
    else:
        story.append(Paragraph(benford.get("reason", "Not applicable."), BODY))

    story.append(Spacer(1, 0.3 * inch))
    story.append(
        Paragraph(
            "Methodology: anomaly risk scores come from an unsupervised Isolation Forest model over "
            "transaction-level features and are scaled relative to this ledger. A score measures model unusualness. "
            "Verified Tree SHAP reasons describe changes to the model's isolation path. Benford, duplicate, "
            "round-amount, and amount outlier signals can flag additional rows. Confirming fraud requires investigation.",
            SMALL,
        )
    )

    story.append(PageBreak())
    story.append(Paragraph(f"Flagged Transactions (top {min(len(flagged), 50)} by risk score)", H2))
    if flagged:
        story.append(_flagged_table(flagged))
    else:
        story.append(Paragraph("No transactions were flagged.", BODY))

    doc.build(story)
    return buf.getvalue()


def generate_assistant_pdf(report: dict) -> bytes:
    """Export the approved assistant version and its supporting evidence."""
    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=letter, title="FinSight approved assistant audit")
    story = [Paragraph("FinSight approved assistant audit", TITLE_STYLE)]
    for line in (report["audit_name"], f'Version {report["version"]}', f'Approved {report["approved_at"] or "date unavailable"}'):
        story.append(Paragraph(escape(line), BODY))
    evidence = report["evidence"]
    story.append(Paragraph("Executive priorities", H2))
    for code in report["executive_summary"]:
        item = evidence[code]
        story.append(Paragraph(escape(f'[{code}] {item["title"]} — {item.get("impact", item["detail"])}'), BODY))
    seen = set()
    for title, key in (("Financial insights", "financial_summary"), ("Risk findings", "risk_findings"),
                       ("Data limitations", "limitations")):
        ids = [code for code in report[key] if code not in seen]
        if ids:
            story.append(Paragraph(title, H2))
        for code in ids:
            item = evidence[code]
            seen.add(code)
            story.append(Paragraph(escape(f'[{code}] {item["title"]} — {item["detail"]}'), BODY))
            for reason in item.get("reasons", []):
                story.append(Paragraph(escape(reason), SMALL))
    if report["recommendations"]:
        story.append(Paragraph("Corrective actions", H2))
        for item in report["recommendations"]:
            refs = ", ".join(item.get("evidence_ids", [item["evidence_id"]]))
            story.append(Paragraph(escape(f'[{refs}] {item["action"]}'), BODY))
    story.append(Spacer(1, 12))
    story.append(Paragraph("Risk signals guide audit review. Confirming fraud requires investigation.", SMALL))
    document.build(story)
    return buffer.getvalue()
