"""Evidence-grounded assistant. The provider can choose interpretations and actions, never invent ledger facts."""
import json
import os
import re
from pathlib import Path
from time import sleep
from typing import TypedDict
from http.client import HTTPException as TransportError
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import dotenv_values
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, ValidationError

DEFAULT_MODEL = "gemini-3.5-flash-lite"
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
STAGES = {
    "analyze_finances": ("financial", "Financial analysis"),
    "investigate_risk": ("risk", "Risk investigation"),
    "draft_report": ("highlights", "Report drafting"),
}


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence_id: str
    approach: str


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    choices: list[Choice] = Field(min_length=1, max_length=4)


class AuditState(TypedDict, total=False):
    evidence: dict[str, dict]
    allow_external: bool
    focus: str
    intent: str
    financial: list[dict]
    risk: list[dict]
    highlights: list[dict]
    provider_steps: list[str]
    provider_failures: dict[str, str]
    stop_provider: bool


class ProviderFailure(ValueError):
    def __init__(self, message, *, stop=False):
        super().__init__(message)
        self.stop = stop


def provider_config():
    file = dotenv_values(ENV_FILE)
    key = os.environ.get("GEMINI_API_KEY", file.get("GEMINI_API_KEY") or "").strip()
    model = os.environ.get("GEMINI_MODEL", file.get("GEMINI_MODEL") or DEFAULT_MODEL).strip()
    return key, DEFAULT_MODEL if model == "gemini-1.5-flash" else model


def revision_intent(feedback):
    # Send a selected review topic instead of raw notes, which may name counterparties or records.
    for word, intent in (("duplicate", "duplicate"), ("vendor", "concentration"), ("variance", "variance"),
                         ("cutoff", "cutoff"), ("missing", "coverage"), ("approval", "approval")):
        if re.search(r"\b" + word + r"s?\b", feedback.casefold()):
            return intent
    return "general"


def build_evidence(analytics, quality, benford, flagged, model_count):
    evidence = {}

    def add(code, section, title, detail, signal, topic, impact, approaches=None, **extra):
        evidence[code] = {
            "section": section, "title": title, "detail": detail, "signal": signal,
            "topic": topic, "impact": impact, "approaches": approaches or {}, **extra,
        }

    k = analytics["kpis"]
    add("F1", "financial", "Ledger activity",
        f'{k["total_transaction_count"]:,} analyzed transactions with signed value {k["total_transaction_value"]:,.2f} in ledger units.',
        "ledger coverage", "financial", "Signed totals can mask offsets between receipts and payments.")
    monthly = analytics["monthly"]
    if monthly:
        peak = max(monthly, key=lambda row: row["expenditure"])
        start, end = monthly[0], monthly[-1]
        comparison = "increased" if end["expenditure"] > start["expenditure"] else (
            "decreased" if end["expenditure"] < start["expenditure"] else "was unchanged")
        detail = (f'Expenditure {comparison} from {start["month"]} ({start["expenditure"]:,.2f}) to '
                  f'{end["month"]} ({end["expenditure"]:,.2f}). ' if len(monthly) > 1 else "Only one month has eligible activity. ")
        add("F2", "financial", "Monthly expenditure",
            detail + f'Peak month {peak["month"]} totaled {peak["expenditure"]:,.2f} ledger units.',
            f"expenditure {comparison}" if len(monthly) > 1 else "single eligible month",
            "financial", "A spending peak may reflect timing or a change in operating costs.",
            {"cutoff": f'Reconcile {peak["month"]} postings to invoice and service dates.',
             "variance": f'Compare {peak["month"]} with budget and isolate the largest spending drivers.'})
    if analytics["top_vendors"]:
        vendor = analytics["top_vendors"][0]
        universe = sum(row["transaction_value"] for row in analytics["vendors"])
        share = vendor["transaction_value"] / universe if universe else 0
        concentration = "high" if share >= .5 else "moderate" if share >= .25 else "distributed"
        add("F3", "financial", "Vendor concentration",
            f'{vendor["vendor"]} represents {share:.1%} of gross ledger value across {vendor["transaction_count"]:,} transactions.',
            f"leading vendor concentration: {concentration}", "financial",
            "Concentration increases exposure to a single counterparty and focuses substantive testing.",
            {"reconcile": f'Reconcile {vendor["vendor"]} against supplier statements and open invoices.',
             "concentration": f'Review vendor approvals, contractual terms, and independent price checks for {vendor["vendor"]}.'})
    if analytics["unusual_frequency"]:
        peak = max(analytics["unusual_frequency"], key=lambda row: row["count"])
        add("F4", "financial", "Repeated transaction activity",
            f'{peak["month"]} had {peak["count"]:,} transactions in repeated same-day groups.',
            "repeat activity observed", "financial", "Recurring entries can reflect installments or duplicate settlement.",
            {"repeats": f'Compare {peak["month"]} same-day batches to scheduled installments and invoices.'})

    add("R0", "risk", "Audit screening coverage",
        f'{k["suspicious_transaction_count"]:,} flagged transactions include {model_count:,} Isolation Forest flags. '
        f'{k["duplicate_transaction_count"]:,} rows matched potential duplicate groups.',
        "duplicate candidates present" if k["duplicate_transaction_count"] else "no duplicate candidates",
        "risk", "A flag identifies review work. It does not establish fraud.")
    if benford["applicable"]:
        add("RB", "risk", "Leading-digit screening",
            f'{benford["n"]:,} amounts qualified. Chi-square p-value: {benford["p_value"]:.5f}. '
            + ("The distribution differed at the 5% level." if benford["significant"] else
               "The test did not find a significant digit deviation."),
            "significant digit deviation" if benford["significant"] else "no significant digit deviation", "risk",
            "Fixed prices and thresholds can change the digit distribution without improper activity.",
            {"sample": "Split fixed-price and threshold-driven postings from variable amounts before follow-up."}
            if benford["significant"] else {})
    else:
        add("RB", "risk", "Leading-digit screening unavailable", benford["reason"], "insufficient eligible amounts",
            "quality", "Digit screening cannot corroborate other flags for this ledger.")

    for index, row in enumerate(flagged[:8], 1):
        source = row["source_row"]
        score = row["risk_score"]
        severity = "High" if score >= 75 else "Medium" if score >= 40 else "Low"
        signals = ["duplicate candidate"] if row["is_duplicate"] else []
        if row["is_model_anomaly"]:
            signals.append("model flag")
        if row["is_round_number"]:
            signals.append("round payment")
        approaches = {"approval": f"Trace CSV record {source} to its invoice and the approval trail."}
        if row["is_duplicate"]:
            approaches["duplicate"] = f"Match CSV record {source} to same-amount postings and verify that only one payment settled."
        if row["is_round_number"]:
            approaches["threshold"] = f"Check whether CSV record {source} falls near an approval limit or matches a fixed contract price."
        if row["is_model_anomaly"]:
            approaches["compare"] = f"Compare CSV record {source} with similar postings and document the business reason for the difference."
        add(f"T{index}", "risk", f"CSV record {source}",
            f'{row["amount"]:,.2f} ledger units · anomaly score {score:.1f}/100.',
            f"severity {severity.lower()}; " + (", ".join(signals) or "audit-rule flag"),
            "risk", "A duplicate may overstate disbursements." if row["is_duplicate"] else
            "An atypical posting merits evidence of a legitimate business purpose.",
            approaches, source_row=source, severity=severity, reasons=row["reasons"])

    limitations = ", ".join(field for field in ("date", "vendor", "category") if not quality["columns"][field])
    add("Q1", "quality", "Data quality and coverage",
        f'{quality["dropped_records"]:,} records excluded, {quality["records_with_missing_fields"]:,} with missing fields, '
        f'{quality["records_with_invalid_fields"]:,} with invalid fields. '
        + (f'Unmapped fields: {limitations}.' if limitations else 'Date, vendor and category columns were mapped.'),
        "coverage gaps present" if limitations or quality["dropped_records"] else "key ledger fields mapped",
        "quality", "Incomplete fields can limit vendor comparisons and the scope of testing.",
        {"coverage": "Reconcile excluded records to the source export and fill the unmapped or invalid fields."}
        if limitations or quality["records_with_missing_fields"] or quality["records_with_invalid_fields"] else {})
    return evidence


def _provider_error(code):
    if code in (401, 403):
        return ProviderFailure("Gemini rejected the configured credentials or permissions.", stop=True)
    if code == 404:
        return ProviderFailure("The configured Gemini model is unavailable to this API key.", stop=True)
    if code == 429:
        return ProviderFailure("Gemini rate or quota limits prevented this analysis.", stop=True)
    if code == 400:
        return ProviderFailure("Gemini rejected the model configuration or structured request.", stop=True)
    return ProviderFailure("Gemini service did not complete this stage. Retry or use Local Analysis.", stop=True)


def _gemini_selection(key, model, instruction, candidates):
    if not re.fullmatch(r"gemini-[a-z0-9.-]+", model):
        raise ProviderFailure("GEMINI_MODEL must contain a valid Gemini model identifier.", stop=True)
    body = json.dumps({
        "contents": [{"parts": [{"text": instruction + (
            " Select up to four distinct evidence IDs. For each, select one of its supplied approaches. "
            "Use only the supplied qualitative evidence. Do not introduce text, values or identifiers. Candidates: "
        ) + json.dumps(candidates)}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": Selection.model_json_schema(),
            "maxOutputTokens": 2048,
        },
    }).encode()
    request = Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                      data=body, headers={"Content-Type": "application/json"})
    request.add_unredirected_header("x-goog-api-key", key)
    for attempt in range(2):
        try:
            with urlopen(request, timeout=12) as response:
                data = json.loads(response.read(65536))
            parts = data["candidates"][0]["content"]["parts"]
            result = Selection.model_validate_json("".join(p.get("text", "") for p in parts if not p.get("thought")))
            ids = [item.evidence_id for item in result.choices]
            if len(set(ids)) != len(ids) or any(
                item.evidence_id not in candidates or item.approach not in candidates[item.evidence_id]["approaches"]
                for item in result.choices
            ):
                raise ProviderFailure("Gemini returned evidence or actions outside the audit allowlist.")
            return [choice.model_dump() for choice in result.choices]
        except HTTPError as exc:
            if attempt or exc.code not in {408, 429, 500, 502, 503, 504}:
                raise _provider_error(exc.code) from None
        except (TimeoutError, URLError, OSError, TransportError):
            if attempt:
                raise ProviderFailure("Gemini could not be reached before the request timed out.", stop=True) from None
        except (ValidationError, KeyError, IndexError, TypeError, AttributeError, json.JSONDecodeError):
            raise ProviderFailure("Gemini did not return a complete, valid structured response.") from None
        sleep(0.25)


def _select(state, step, instruction, ids):
    evidence = state["evidence"]
    focus = state.get("focus", "general")
    intent = state.get("intent", "general")
    ordered = sorted(ids, key=lambda code: (intent not in evidence[code]["approaches"], evidence[code]["topic"] != focus))
    candidates = {
        code: {"signal": evidence[code]["signal"], "approaches": list(evidence[code]["approaches"]) or ["observe"]}
        for code in ordered
    }
    steps = state.get("provider_steps", [])
    failures = state.get("provider_failures", {})
    stop = state.get("stop_provider", False)
    if state["allow_external"] and not stop:
        key, model = provider_config()
        try:
            if not key:
                raise ProviderFailure("No Gemini API key is configured on the backend.", stop=True)
            options = _gemini_selection(key, model, f"{instruction} Reviewer focus: {focus}; follow-up: {intent}.", candidates)
            return {step: options, "provider_steps": [*steps, step], "provider_failures": failures}
        except ProviderFailure as exc:
            failures = {**failures, step: str(exc)}
            stop = exc.stop
    return {step: [{"evidence_id": code, "approach": intent if intent in candidates[code]["approaches"]
                    else candidates[code]["approaches"][0]} for code in ordered[:4]],
            "provider_steps": steps, "provider_failures": failures, "stop_provider": stop}


def financial_agent(state):
    codes = [code for code in ("F2", "F3", "F4", "F1") if code in state["evidence"]]
    return _select(state, "financial", "Prioritize meaningful spending changes and concentration. Choose variance, cutoff, or reconciliation tests where supported.", codes)


def risk_agent(state):
    evidence = state["evidence"]
    codes = [code for code in evidence if code.startswith("T")]
    codes.sort(key=lambda code: ({"High": 0, "Medium": 1, "Low": 2}[evidence[code]["severity"]],
                                 "duplicate candidate" not in evidence[code]["signal"]))
    return _select(state, "risk", "Prioritize high exposure and corroborating signals. Match follow-up to the specific risk.", [*codes, "RB", "R0"])


def report_agent(state):
    financial = [item["evidence_id"] for item in state["financial"]]
    risk = [item["evidence_id"] for item in state["risk"]]
    limitations = ["Q1"] if state["evidence"]["Q1"]["approaches"] else []
    codes = list(dict.fromkeys([financial[0], risk[0], *limitations, *financial, *risk]))
    return _select(state, "highlights", "Synthesize management priorities from earlier financial and risk stages. Include meaningful limitations and select concrete corrective actions.", codes)


graph = StateGraph(AuditState)
for name, node in zip(STAGES, (financial_agent, risk_agent, report_agent)):
    graph.add_node(name, node)
graph.add_edge(START, "analyze_finances")
graph.add_edge("analyze_finances", "investigate_risk")
graph.add_edge("investigate_risk", "draft_report")
graph.add_edge("draft_report", END)
workflow = graph.compile()


def run_workflow(state, progress=lambda _step: None):
    progress("Financial analysis")
    with tracing_context(enabled=False):
        for update in workflow.stream(state, stream_mode="updates"):
            for node, changes in update.items():
                state.update(changes)
                next_index = list(STAGES).index(node) + 1
                progress(list(STAGES.values())[next_index][1] if next_index < len(STAGES) else "Saving draft")
    return state


def public_report(state):
    evidence = state["evidence"]
    groups = {
        "approval": "Trace CSV records {rows} to their invoices and approval trails.",
        "compare": "Compare CSV records {rows} with similar postings and document the business reasons for the differences.",
        "threshold": "Check CSV records {rows} against approval limits and fixed contract prices.",
        "duplicate": "Match CSV records {rows} to same-amount postings and verify that only one payment settled per invoice.",
    }
    selections = {}
    cited = set()
    for item in state["highlights"] + state["risk"] + state["financial"]:
        code = item["evidence_id"]
        action = evidence[code]["approaches"].get(item["approach"])
        if action and code not in cited:
            approach = item["approach"]
            group = approach if approach in groups else code
            selections.setdefault(group, []).append((code, action))
            cited.add(code)
    recommendations = []
    for group, items in selections.items():
        codes = [code for code, _ in items]
        action = items[0][1]
        if group in groups and len(codes) > 1:
            action = groups[group].format(rows=", ".join(str(evidence[code]["source_row"]) for code in codes))
        recommendations.append({"evidence_id": codes[0], "evidence_ids": codes, "action": action})
    steps = state["provider_steps"]
    failures = state["provider_failures"]
    model = provider_config()[1] if state["allow_external"] else None
    return {
        "mode": "gemini" if len(steps) == 3 else "fallback" if state["allow_external"] else "local",
        "requested_mode": "gemini" if state["allow_external"] else "local",
        "model": model, "focus": state.get("focus", "general"),
        "provider_steps": steps, "fallback_reason": " ".join(dict.fromkeys(failures.values())),
        "executive_summary": [item["evidence_id"] for item in state["highlights"]],
        "financial_summary": [item["evidence_id"] for item in state["financial"]],
        "risk_findings": list(dict.fromkeys([item["evidence_id"] for item in state["risk"]] + ["RB"])),
        "limitations": ["Q1"],
        "recommendations": recommendations,
        "evidence": {code: {key: value for key, value in item.items() if key not in {"signal", "approaches"}}
                     for code, item in evidence.items()},
    }
