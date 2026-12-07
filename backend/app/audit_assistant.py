"""Evidence-only audit workflow. Gemini can rank findings; the server writes every claim."""
import json
import os
import re
from time import sleep
from typing import Literal, TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence_ids: list[str] = Field(min_length=1, max_length=4)


class AuditState(TypedDict, total=False):
    evidence: dict[str, dict]
    allow_external: bool
    financial: list[str]
    risk: list[str]
    highlights: list[str]
    provider_steps: list[str]
    decision: Literal["approved", "changes_requested"]
    status: str


def build_evidence(analytics, quality, benford, flagged, model_count):
    evidence = {}

    def add(code, section, title, detail, signal, action=None, source_row=None):
        evidence[code] = {
            "section": section, "title": title, "detail": detail, "signal": signal,
            "action": action, "source_row": source_row,
        }

    k = analytics["kpis"]
    add("F1", "financial", "Ledger overview",
        f'{k["total_transaction_count"]:,} analyzed transactions with signed value {k["total_transaction_value"]:,.2f} in ledger units.',
        "ledger size and signed value computed")
    monthly = analytics["monthly"]
    if monthly:
        peak = max(monthly, key=lambda row: row["expenditure"])
        trend = ("increased" if monthly[-1]["expenditure"] > monthly[0]["expenditure"] else
                 "decreased" if monthly[-1]["expenditure"] < monthly[0]["expenditure"] else "was unchanged")
        add("F2", "financial", "Monthly expenditure",
            f'Expenditure {trend} from {monthly[0]["month"]} to {monthly[-1]["month"]}. '
            f'Peak recorded month was {peak["month"]} at {peak["expenditure"]:,.2f} ledger units.',
            f"expenditure {trend} across observed months")
    if analytics["top_vendors"]:
        vendor = analytics["top_vendors"][0]
        add("F3", "financial", "Largest vendor by gross value",
            f'{vendor["vendor"]}: {vendor["transaction_value"]:,.2f} ledger units across {vendor["transaction_count"]:,} transactions.',
            "largest vendor by gross value", "Reconcile the largest vendor balance against supplier statements.")
    if analytics["unusual_frequency"]:
        peak = max(analytics["unusual_frequency"], key=lambda row: row["count"])
        add("F4", "financial", "Repeated transaction activity",
            f'{peak["month"]} had {peak["count"]:,} transactions in repeated same-day groups.',
            "unusual repeat activity observed", "Compare recurring entries with the payment schedule and supporting invoices.")

    add("R0", "risk", "Audit screening overview",
        f'{k["suspicious_transaction_count"]:,} transactions were flagged, including {model_count:,} Isolation Forest flags. '
        f'{k["duplicate_transaction_count"]:,} rows matched potential duplicate groups. Scores are relative to this ledger.',
        "audit screening and duplicate counts")
    if benford["applicable"]:
        add("RB", "risk", "Benford screening",
            f'Eligible amounts: {benford["n"]:,}. Chi-square p-value: {benford["p_value"]:.5f}. '
            + ("The digit distribution deviated at the 5% level." if benford["significant"] else
               "The test found no significant digit deviation at the 5% level."),
            "significant digit deviation" if benford["significant"] else "no significant digit deviation",
            "Check whether the tested populations contain fixed prices, thresholds, or assigned values.")
    else:
        add("RB", "risk", "Benford screening unavailable", benford["reason"], "insufficient eligible amounts")

    for index, row in enumerate(flagged[:5], 1):
        source = row["source_row"]
        signal = ["duplicate candidate"] if row["is_duplicate"] else []
        if row["is_model_anomaly"]:
            signal.append("Isolation Forest flag")
        if any("SHAP=" in reason for reason in row["reasons"]):
            signal.append("verified Tree SHAP reason")
        add(f"T{index}", "risk", f"CSV record {source}",
            f'Amount {row["amount"]:,.2f} ledger units. Anomaly score {row["risk_score"]:.1f}/100. '
            + " ".join(row["reasons"]),
            f"rank {index}; " + (", ".join(signal) or "audit-rule flag"),
            "Compare the posting with related entries and verify the invoice and payment authorization."
            if row["is_duplicate"] else "Verify the source document, posting date, and approval trail.",
            source)

    limitations = ", ".join(field for field in ("date", "vendor", "category") if not quality["columns"][field])
    add("Q1", "quality", "Data quality and coverage",
        f'{quality["dropped_records"]:,} records excluded, {quality["records_with_missing_fields"]:,} with missing fields, '
        f'{quality["records_with_invalid_fields"]:,} with invalid fields. '
        + (f'Unmapped fields: {limitations}.' if limitations else 'Date, vendor and category columns were mapped.'),
        "data quality and available fields",
        "Resolve missing or invalid fields and rerun the audit on the reconciled ledger."
        if limitations or quality["records_with_missing_fields"] or quality["records_with_invalid_fields"] else None)
    return evidence


def _gemini_selection(key, instruction, candidates):
    model = os.getenv("GEMINI_MODEL", "gemini-4-neon")
    if not re.fullmatch(r"gemini-[a-z0-9.-]+", model):
        raise ValueError("Invalid Gemini model name")
    body = json.dumps({
        "contents": [{"parts": [{"text": (
            f"{instruction} Rank up to four supplied evidence IDs. Output IDs only. "
            f"Candidates: {json.dumps(candidates)}"
        )}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": Selection.model_json_schema(),
            "maxOutputTokens": 512,
        },
    }).encode()
    request = Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=body, headers={"Content-Type": "application/json"},
    )
    request.add_unredirected_header("x-goog-api-key", key)
    for attempt in range(2):
        try:
            with urlopen(request, timeout=5) as response:
                data = json.loads(response.read(65536))
            parts = data["candidates"][0]["content"]["parts"]
            result = Selection.model_validate_json("".join(p["text"] for p in parts if not p.get("thought")))
            ids = result.evidence_ids
            if len(set(ids)) != len(ids) or not set(ids) <= candidates.keys():
                raise ValueError("Invalid evidence references")
            return ids
        except HTTPError as exc:
            if exc.code not in {408, 429, 500, 502, 503, 504}:
                raise
            if attempt:
                raise
        except (TimeoutError, URLError, OSError):
            if attempt:
                raise
        sleep(0.25)


def _select(state, step, instruction, ids):
    key = os.environ.get("GEMINI_API_KEY") if state["allow_external"] else None
    steps = state.get("provider_steps", [])
    if key:
        try:
            candidates = {code: state["evidence"][code]["signal"] for code in ids}
            return {step: _gemini_selection(key, instruction, candidates), "provider_steps": [*steps, step]}
        except (ValueError, KeyError, IndexError, TypeError, OSError):
            pass
    return {step: ids[:4], "provider_steps": steps}


def financial_agent(state):
    return _select(state, "financial", "Prioritize expenditure changes, vendor exposure and recurring activity.",
                   [code for code in state["evidence"] if code.startswith("F")])


def risk_agent(state):
    evidence = state["evidence"]
    candidates = [code for code in evidence if code.startswith(("T", "R"))]
    return _select(state, "risk", "Prioritize transactions for human investigation using model and audit-rule signals.",
                   sorted(candidates, key=lambda code: not code.startswith("T")))


def report_agent(state):
    return {
        **_select(state, "highlights", "Choose executive highlights that cover financial and risk findings and limitations.",
                  list(dict.fromkeys([state["financial"][0], state["risk"][0], "Q1", *state["financial"], *state["risk"]]))),
        "status": "pending_review",
    }


def human_review(state):
    return {"status": state["decision"]}


graph = StateGraph(AuditState)
for name, node in (("analyze_finances", financial_agent), ("investigate_risk", risk_agent), ("draft_report", report_agent), ("human", human_review)):
    graph.add_node(name, node)
graph.add_conditional_edges(START, lambda state: "human" if state.get("decision") else "financial",
                            {"financial": "analyze_finances", "human": "human"})
graph.add_edge("analyze_finances", "investigate_risk")
graph.add_edge("investigate_risk", "draft_report")
graph.add_edge("draft_report", END)
graph.add_edge("human", END)
workflow = graph.compile()


def run_workflow(state):
    with tracing_context(enabled=False):
        return workflow.invoke(state)


def public_report(state):
    evidence = state["evidence"]
    action_ids = dict.fromkeys([*state["highlights"], *state["risk"], *state["financial"], "Q1"])
    return {
        "status": state["status"],
        "mode": "gemini" if len(state["provider_steps"]) == 3 else "mixed" if state["provider_steps"] else "local",
        "provider_steps": state["provider_steps"],
        "executive_summary": state["highlights"], "financial_summary": state["financial"],
        "risk_findings": list(dict.fromkeys(["R0", "RB", *state["risk"]])),
        "limitations": ["Q1"],
        "recommendations": [{"evidence_id": code, "action": evidence[code]["action"]}
                            for code in action_ids if evidence[code]["action"]],
        "evidence": {code: {key: value for key, value in item.items() if key != "signal"}
                     for code, item in evidence.items()},
    }
