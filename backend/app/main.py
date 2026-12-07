from __future__ import annotations

import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import date
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app import storage as db
from app import assistant_versions as versions
from app.audit_repository import read_audit, save_audit
from app.local_safety import LOCAL_HOSTS, MAX_UPLOAD_BYTES, LimitRequestBody, local_origins

from app.analysis.anomaly import ModelConfig, detect_anomalies
from app.analysis.benford import analyze_benford
from app.analysis.explain import build_flagged_transactions
from app.analysis.financial import (
    FLAG_LIMIT, build_analytics_frame, filter_options, filter_transactions, summarize_finances,
)
from app.analysis.heuristics import round_number_rate
from app.audit_assistant import build_evidence, public_report, revision_intent, run_workflow
from app.report.pdf_report import generate_pdf_report, generate_assistant_pdf
from app.utils.parsing import LedgerParseError, parse_ledger_csv

@asynccontextmanager
async def lifespan(_app):
    db.database()
    yield


app = FastAPI(
    title="FinSight",
    description="FinSight — AI-Powered Financial Audit & Risk Analytics.",
    version="1.0.0",
    lifespan=lifespan,
)

allowed_origins = os.environ.get("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
app.add_middleware(LimitRequestBody)
app.add_middleware(
    CORSMiddleware,
    allow_origins=local_origins(allowed_origins),
    allow_credentials=False,
    expose_headers=['Content-Disposition'],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(LOCAL_HOSTS), www_redirect=False)
Owner = Annotated[str, Depends(db.require_owner)]


Focus = Literal["general", "financial", "risk", "quality"]


class AssistantRequest(BaseModel):
    allow_external: bool = False
    version: int | None = Field(default=None, ge=1)


class ReviewRequest(BaseModel):
    decision: Literal["approved", "changes_requested"]
    version: int | None = Field(default=None, ge=1)
    feedback: str = Field(default="", max_length=2000)
    focus: Focus = "general"


class ManualReview(BaseModel):
    status: Literal["Pending", "Reviewed", "Confirmed Concern", "Dismissed"]
    notes: str = Field(default="", max_length=5000)


class FindingReview(BaseModel):
    status: Literal["Pending", "Reviewed", "Confirmed Concern", "Dismissed"]


@app.exception_handler(SQLAlchemyError)
def database_error(_request, _exc):
    from fastapi.responses import JSONResponse

    return JSONResponse({"detail": "Audit storage is unavailable. Try again later."}, status_code=503)


@app.post("/api/workspace", status_code=201)
def create_workspace(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return db.create_owner()


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/analyze")
def analyze(
    owner: Owner,
    file: UploadFile = File(...),
    column_mapping: str = Form("{}"),
    number_format: Literal["decimal_point", "decimal_comma"] = Form("decimal_point"),
    day_first: bool = Form(False),
    expense_sign: Literal["positive", "negative"] = Form("positive"),
    contamination: Annotated[float, Form(gt=0, le=0.5)] = 0.07,
):
    created = db.timestamp()
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a .csv file.")

    raw = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 15MB).")

    try:
        mapping = json.loads(column_mapping)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(status_code=422, detail="Column mapping must be a JSON object.") from exc
    if not isinstance(mapping, dict):
        raise HTTPException(status_code=422, detail="Column mapping must be a JSON object.")
    try:
        parsed = parse_ledger_csv(raw, filename=file.filename, column_mapping=mapping,
                                  number_format=number_format, day_first=day_first)
    except LedgerParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    benford_result = analyze_benford(parsed.df[parsed.amount_col])
    config = ModelConfig(contamination=contamination)
    anomaly_result = detect_anomalies(parsed, config)
    flagged = build_flagged_transactions(parsed, anomaly_result, benford_result, top_n=None)
    frame = build_analytics_frame(parsed, anomaly_result, flagged, expense_sign)
    options = filter_options(frame)
    has_category = bool(parsed.category_col and frame["category"].notna().any())
    analytics = summarize_finances(frame, options, has_category)

    n = len(parsed.df)
    n_flagged = len(flagged)
    n_model_anomalies = int(anomaly_result["is_anomaly"].sum())

    summary = {
        "Total transactions": n,
        "Rows dropped (invalid amount)": int(parsed.df.attrs.get("dropped_rows", 0)),
        "Flagged transactions": n_flagged,
        "Model-detected anomalies": n_model_anomalies,
        "Round-number rate": f"{round_number_rate(parsed) * 100:.1f}%",
        "Benford's Law conformity": benford_result.get("conformity", "N/A"),
        "Amount column detected": parsed.amount_col,
        "Date column detected": parsed.date_col or "none",
    }
    quality = {**parsed.quality, "potential_duplicate_transactions": analytics["kpis"]["duplicate_transaction_count"]}

    report_id = str(uuid.uuid4())
    snapshot = {
        "report_id": report_id,
        "filename": file.filename,
        "summary": summary,
        "benford": benford_result,
        "flagged": flagged[:FLAG_LIMIT],
        "total_transactions": n,
        "analytics": analytics,
        "data_quality": quality,
        "filter_options": options,
        "model": {
            "contamination": config.contamination,
            "n_estimators": config.n_estimators,
            "random_state": config.random_state,
            "explanation_status": anomaly_result["explanation_status"],
        },
    }


    pdf = generate_pdf_report(file.filename, summary, benford_result, flagged)
    snapshot.update(created_at=created, completed_at=db.timestamp(),
                    review={"status": "Pending", "notes": "", "reviewed_at": None})
    save_audit(owner, report_id, file.filename, sha256(raw).hexdigest(), len(raw), created, parsed,
               frame, anomaly_result["risk_score"], flagged, snapshot, pdf)
    return snapshot


@app.get("/api/audits")
def audit_history(owner: Owner, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    latest_review = select(db.reviews.c.status).where(
        db.reviews.c.audit_id == db.audits.c.id, db.reviews.c.kind == "manual",
    ).order_by(db.reviews.c.id.desc()).limit(1).scalar_subquery()
    stmt = select(db.audits.c.id, db.datasets.c.name, db.audits.c.transaction_count, db.audits.c.flagged_count,
                  db.audits.c.created_at, db.audits.c.completed_at, latest_review.label("review_status")).join(
        db.datasets, db.audits.c.dataset_id == db.datasets.c.id,
    ).where(db.audits.c.owner == owner).order_by(db.audits.c.created_at.desc(), db.audits.c.id.desc()).offset(offset).limit(limit)
    with db.database().connect() as conn:
        return [{**row, "review_status": row["review_status"] or "Pending"} for row in conn.execute(stmt).mappings()]


@app.get("/api/audits/{report_id}")
def get_audit(report_id: str, owner: Owner):
    with db.database().connect() as conn:
        return read_audit(conn, owner, report_id)


@app.delete("/api/audits/{report_id}", status_code=204)
def delete_audit(report_id: str, owner: Owner):
    with db.database().begin() as conn:
        audit = db.owned_audit(conn, owner, report_id)
        deleted = conn.execute(db.audits.delete().where(db.audits.c.id == report_id, db.audits.c.owner == owner))
        if deleted.rowcount:
            conn.execute(db.datasets.delete().where(db.datasets.c.id == audit["dataset_id"]))
    return Response(status_code=204)


@app.post("/api/audits/{report_id}/review")
def manual_review(report_id: str, request: ManualReview, owner: Owner):
    with db.database().begin() as conn:
        db.owned_audit(conn, owner, report_id)
        review = dict(status=request.status, notes=request.notes.strip(), reviewed_at=db.timestamp())
        conn.execute(db.reviews.insert().values(audit_id=report_id, kind="manual", **review))
        return review


def finding_rows(report_id):
    txn, score, review = db.transactions.c, db.scores.c, db.finding_reviews.c
    return select(
        txn.source_row, txn.amount, txn.vendor, txn.date, score.score, score.risk, score.finding,
        func.coalesce(review.status, "Pending").label("status"), review.reviewed_at,
    ).join(db.scores, and_(txn.audit_id == score.audit_id, txn.position == score.position)).outerjoin(
        db.finding_reviews, and_(txn.audit_id == review.audit_id, txn.source_row == review.source_row),
    ).where(txn.audit_id == report_id, score.finding.is_not(None)).subquery()


@app.get("/api/audits/{report_id}/findings")
def list_findings(
    report_id: str, owner: Owner, q: str = Query("", max_length=120),
    risk: Literal["low", "medium", "high"] | None = None,
    status: Literal["Pending", "Reviewed", "Confirmed Concern", "Dismissed"] | None = None,
    sort: Literal["source_row", "amount", "vendor", "date", "score", "status"] = "score",
    direction: Literal["asc", "desc"] = "desc", offset: int = Query(0, ge=0),
):
    rows = finding_rows(report_id)
    c = rows.c
    stmt = select(rows)
    if q.strip():
        text = q.strip()
        stmt = stmt.where(or_(cast(c.source_row, String).icontains(text, autoescape=True),
                              c.vendor.icontains(text, autoescape=True), c.date.icontains(text, autoescape=True)))
    if risk:
        stmt = stmt.where(c.risk == risk)
    if status:
        stmt = stmt.where(c.status == status)
    column = c[sort]
    order = column.asc() if direction == "asc" else column.desc()
    with db.database().connect() as conn:
        db.owned_audit(conn, owner, report_id)
        total = conn.scalar(select(func.count()).select_from(stmt.subquery()))
        items = conn.execute(stmt.order_by(order.nulls_last(), c.source_row).offset(offset).limit(25)).mappings()
        return {"total": total, "items": [dict(row) for row in items]}


@app.put("/api/audits/{report_id}/findings/{source_row}/review")
def review_finding(report_id: str, source_row: int, request: FindingReview, owner: Owner):
    with db.database().begin() as conn:
        db.owned_audit(conn, owner, report_id)
        rows = finding_rows(report_id)
        if conn.scalar(select(rows.c.source_row).where(rows.c.source_row == source_row)) is None:
            raise HTTPException(404, "Flagged transaction not found.")
        values = {"status": request.status, "reviewed_at": db.timestamp()}
        table = db.finding_reviews
        if not conn.execute(table.update().where(table.c.audit_id == report_id, table.c.source_row == source_row)
                            .values(**values)).rowcount:
            try:
                with conn.begin_nested():
                    conn.execute(table.insert().values(audit_id=report_id, source_row=source_row, **values))
            except IntegrityError:
                conn.execute(table.update().where(table.c.audit_id == report_id, table.c.source_row == source_row)
                             .values(**values))
        return values


@app.get("/api/report/{report_id}/assistant")
def get_assistant(report_id: str, owner: Owner):
    with db.database().connect() as conn:
        db.owned_audit(conn, owner, report_id)
        row = versions.latest(conn, report_id)
        return versions.report_payload(conn, row) if row else None


@app.get("/api/report/{report_id}/assistant/progress")
def get_assistant_progress(report_id: str, owner: Owner):
    with db.database().connect() as conn:
        db.owned_audit(conn, owner, report_id)
    return {"stage": versions.current_progress(report_id)}


@app.post("/api/report/{report_id}/assistant")
def generate_assistant(report_id: str, request: AssistantRequest, owner: Owner):
    with db.database().connect() as conn:
        data = read_audit(conn, owner, report_id)
    versions.reserve(report_id)
    try:
        with db.database().begin() as conn:
            db.owned_audit(conn, owner, report_id)
            prior = versions.latest(conn, report_id, backfill=True)
            if request.version is not None and (not prior or request.version != prior["version"]):
                raise HTTPException(409, "The assistant version changed. Refresh and retry.")
            high_flags = conn.scalar(select(func.count()).select_from(db.scores).where(
                db.scores.c.audit_id == report_id, db.scores.c.risk == "high", db.scores.c.finding.is_not(None),
            ))
        revised = bool(prior and prior["status"] == "changes_requested")
        state = {
            "evidence": build_evidence(data["analytics"], data["data_quality"], data["benford"], data["flagged"],
                                       data["summary"]["Model-detected anomalies"]),
            "allow_external": request.allow_external,
            "focus": prior["focus"] if revised else "general",
            "intent": revision_intent(prior["feedback"]) if revised else "general",
        }
        draft = public_report(run_workflow(state, lambda stage: versions.mark_progress(report_id, stage)))
        draft["audit_name"] = data["filename"]
        draft["metrics"] = {
            "total_transactions": data["total_transactions"], "flagged_transactions": data["summary"]["Flagged transactions"],
            "high_risk_findings": high_flags, "risk_distribution": data["analytics"]["risk_distribution"],
        }
        row = dict(audit_id=report_id, version=prior["version"] + 1 if prior else 1, draft=draft,
                   status="revised" if revised else "pending_review", created_at=db.timestamp(), approved_at=None,
                   feedback=prior["feedback"] if revised else "", focus=state["focus"],
                   revised_from=prior["version"] if revised else None)
        try:
            with db.database().begin() as conn:
                db.owned_audit(conn, owner, report_id)
                conn.execute(versions.table.insert().values(**row))
                return versions.report_payload(conn, row)
        except IntegrityError:
            raise HTTPException(409, "Another assistant version was saved first. Refresh and retry.") from None
    finally:
        versions.release(report_id)


@app.post("/api/report/{report_id}/assistant/review")
def review_assistant(report_id: str, request: ReviewRequest, owner: Owner):
    with db.database().connect() as conn:
        db.owned_audit(conn, owner, report_id)
    if request.decision == "changes_requested" and not request.feedback.strip():
        raise HTTPException(422, "Reviewer feedback is required to request changes.")
    versions.reserve(report_id)
    try:
        with db.database().begin() as conn:
            db.owned_audit(conn, owner, report_id)
            row = versions.latest(conn, report_id, backfill=True)
            if (not row or row["status"] not in {"pending_review", "revised"}
                    or request.version is not None and request.version != row["version"]):
                raise HTTPException(409, "There is no matching assistant draft awaiting review.")
            reviewed_at = db.timestamp()
            values = {"status": request.decision}
            if request.decision == "approved":
                values["approved_at"] = reviewed_at
            else:
                values.update(feedback=request.feedback.strip(), focus=request.focus)
            result = conn.execute(versions.table.update().where(
                versions.table.c.audit_id == report_id, versions.table.c.version == row["version"],
                versions.table.c.status == row["status"],
            ).values(**values))
            if result.rowcount != 1:
                raise HTTPException(409, "The draft changed while the decision was being saved.")
            conn.execute(db.reviews.insert().values(audit_id=report_id, kind="assistant", status=request.decision,
                                                  notes=request.feedback.strip(), reviewed_at=reviewed_at))
            return versions.report_payload(conn, {**row, **values})
    finally:
        versions.release(report_id)


@app.get("/api/report/{report_id}/assistant/pdf")
def download_assistant_report(report_id: str, owner: Owner):
    with db.database().connect() as conn:
        db.owned_audit(conn, owner, report_id)
        table = versions.table
        row = conn.execute(select(table).where(table.c.audit_id == report_id, table.c.status == "approved")
                           .order_by(table.c.version.desc()).limit(1)).mappings().first()
        if not row:
            legacy = versions.latest(conn, report_id)
            if legacy and legacy["status"] == "approved":
                row = legacy
        if not row:
            raise HTTPException(409, "Approve an assistant draft before exporting it.")
        snapshot = versions.report_payload(conn, row)
        snapshot.setdefault("audit_name", read_audit(conn, owner, report_id)["filename"])
    return Response(generate_assistant_pdf(snapshot), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="assistant_audit_v{row["version"]}.pdf"',
        "Cache-Control": "no-store",
    })


@app.get("/api/report/{report_id}/analytics")
def get_analytics(
    report_id: str,
    owner: Owner,
    start_date: date | None = None,
    end_date: date | None = None,
    vendor: str | None = Query(default=None, max_length=200),
    risk: Literal["low", "medium", "high"] | None = None,
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="Start date must be on or before end date.")
    with db.database().connect() as conn:
        data = read_audit(conn, owner, report_id, frame_required=True)
    frame = filter_transactions(data["frame"], start_date, end_date, vendor, risk)
    included = set(frame.index)
    return {
        "analytics": summarize_finances(frame, data["filter_options"], data["has_category"]),
        "flagged": [row for row in data["flagged"] if row["row_index"] in included][:FLAG_LIMIT],
    }


@app.get("/api/report/{report_id}/pdf")
def download_report(report_id: str, owner: Owner):
    with db.database().connect() as conn:
        db.owned_audit(conn, owner, report_id)
        pdf = conn.scalar(select(db.reports.c.pdf).where(db.reports.c.audit_id == report_id))
    headers = {"Content-Disposition": f'attachment; filename="audit_report_{report_id[:8]}.pdf"',
               "Cache-Control": "no-store"}
    return Response(pdf, media_type="application/pdf", headers=headers)
