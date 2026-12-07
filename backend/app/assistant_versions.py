"""Versioned audit assistant drafts and review events."""
from threading import Lock

from fastapi import HTTPException
from sqlalchemy import select

from app import storage as db

table = db.assistant_versions
guard = Lock()
progress = {}


def latest(conn, audit_id, *, backfill=False):
    row = conn.execute(select(table).where(table.c.audit_id == audit_id)
                       .order_by(table.c.version.desc()).limit(1)).mappings().first()
    if row:
        return row
    old = conn.execute(select(db.insights).where(db.insights.c.audit_id == audit_id)).mappings().first()
    if not old:
        return None
    reviewed = conn.scalar(select(db.reviews.c.reviewed_at).where(
        db.reviews.c.audit_id == audit_id, db.reviews.c.kind == "assistant", db.reviews.c.status == "approved",
    ).order_by(db.reviews.c.id.desc()).limit(1))
    row = dict(audit_id=audit_id, version=1, draft=old["draft"], status=old["status"],
               created_at=old["created_at"], approved_at=reviewed, feedback="", focus="general", revised_from=None)
    if backfill:
        conn.execute(table.insert().values(**row))
    return row


def report_payload(conn, row):
    audit_id = row["audit_id"]
    history = conn.execute(select(table.c.version, table.c.status, table.c.created_at, table.c.approved_at,
                                  table.c.feedback, table.c.focus, table.c.revised_from)
                           .where(table.c.audit_id == audit_id).order_by(table.c.version.desc())).mappings().all()
    if not history:
        history = [{key: row[key] for key in ("version", "status", "created_at", "approved_at", "feedback", "focus", "revised_from")}]
    draft = row["draft"]
    # Old drafts lack enough provider metadata to label local as an intentional user choice.
    mode = draft.get("mode", "local")
    reason = draft.get("fallback_reason", "")
    if mode == "mixed":
        mode, reason = "fallback", "This earlier draft recorded partial Gemini execution. Regenerate for current diagnostics."
    elif mode == "local" and "requested_mode" not in draft:
        mode, reason = "legacy", "The provider choice was not recorded for this draft. Regenerate for current diagnostics."
    return {
        **draft, "mode": mode, "fallback_reason": reason, "status": row["status"], "version": row["version"],
        "generated_at": row["created_at"], "approved_at": row["approved_at"],
        "feedback": row["feedback"], "focus": row["focus"], "revised_from": row["revised_from"],
        "history": [dict(item) for item in history],
        "approved_version": next((item["version"] for item in history if item["status"] == "approved"), None),
    }


def mark_progress(audit_id, stage):
    with guard:
        progress[audit_id] = stage


def reserve(audit_id):
    with guard:
        if audit_id in progress:
            raise HTTPException(409, "An assistant operation is already in progress.")
        progress[audit_id] = "Preparing evidence"


def release(audit_id):
    with guard:
        progress.pop(audit_id, None)


def current_progress(audit_id):
    with guard:
        return progress.get(audit_id)
