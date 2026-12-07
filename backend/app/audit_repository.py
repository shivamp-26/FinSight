"""Read and write complete audit snapshots using SQLAlchemy transactions."""
import pandas as pd
from sqlalchemy import and_, func, select

from app import storage as db
from app.analysis.financial import FLAG_LIMIT


def save_audit(owner, audit_id, filename, digest, byte_count, created, parsed, frame, scores, flags, snapshot, pdf):
    findings = {item["row_index"]: item for item in flags}
    transaction_rows = []
    score_rows = []
    for index, row in enumerate(frame.itertuples(index=False)):
        posted = None if pd.isna(row.date) else row.date.date().isoformat()
        transaction_rows.append(dict(
            audit_id=audit_id, position=index, source_row=int(parsed.source_rows.iloc[index]),
            amount=row.amount, expenditure=row.expenditure, date=posted, vendor=row.vendor, category=row.category,
            account=str(parsed.df.at[index, parsed.account_col]) if parsed.account_col else None,
            description=str(parsed.df.at[index, parsed.desc_col]) if parsed.desc_col else None,
        ))
        finding = findings.get(index)
        score_rows.append(dict(
            audit_id=audit_id, position=index, score=float(scores[index]), risk=row.risk,
            outlier=row.outlier, duplicate=int(row.duplicate),
            finding={key: finding[key] for key in ("reasons", "is_model_anomaly", "is_round_number")} if finding else None,
        ))
    with db.database().begin() as conn:
        conn.execute(db.datasets.insert().values(id=audit_id, name=filename, sha256=digest,
                     byte_count=byte_count, quality=snapshot["data_quality"]))
        conn.execute(db.audits.insert().values(id=audit_id, dataset_id=audit_id, owner=owner, created_at=created,
                     completed_at=snapshot["completed_at"], transaction_count=len(frame), flagged_count=len(flags)))
        conn.execute(db.transactions.insert(), transaction_rows)
        conn.execute(db.scores.insert(), score_rows)
        conn.execute(db.analytics.insert().values(
            audit_id=audit_id, summary=snapshot["summary"], benford=snapshot["benford"],
            metrics=snapshot["analytics"], options=snapshot["filter_options"], model=snapshot["model"],
            has_category=int(frame["category"].notna().any()),
        ))
        conn.execute(db.reports.insert().values(audit_id=audit_id, pdf=pdf))


def _flagged_record(row):
    return {
        **row["finding"], "row_index": row["position"], "source_row": row["source_row"],
        "amount": row["amount"], "risk_score": row["score"], "is_duplicate": bool(row["duplicate"]),
        **{key: row[key] for key in ("date", "vendor", "category", "account", "description") if row[key] is not None},
    }


def read_audit(conn, owner, audit_id, *, frame_required=False):
    audit = db.owned_audit(conn, owner, audit_id)
    data = conn.execute(select(db.datasets).where(db.datasets.c.id == audit["dataset_id"])).mappings().one()
    analysis = conn.execute(select(db.analytics).where(db.analytics.c.audit_id == audit_id)).mappings().one()
    result = {
        "report_id": audit_id, "filename": data["name"], "data_quality": data["quality"],
        "created_at": audit["created_at"], "completed_at": audit["completed_at"],
        "total_transactions": audit["transaction_count"],
        "summary": analysis["summary"], "benford": analysis["benford"], "analytics": analysis["metrics"],
        "filter_options": analysis["options"], "model": analysis["model"],
        "review": db.review_record(conn, audit_id),
    }
    scores, txn = db.scores.c, db.transactions.c
    result["analytics"]["kpis"]["high_risk_transaction_value"] = conn.scalar(
        select(func.coalesce(func.sum(txn.amount), 0)).join(
            db.scores, and_(txn.audit_id == scores.audit_id, txn.position == scores.position),
        ).where(txn.audit_id == audit_id, scores.risk == "high")
    )
    records = select(
        txn.position, txn.source_row, txn.amount, txn.expenditure, txn.date, txn.vendor, txn.category,
        txn.account, txn.description, scores.score, scores.risk, scores.outlier, scores.duplicate, scores.finding,
    ).join(db.scores, and_(txn.audit_id == scores.audit_id, txn.position == scores.position)).where(txn.audit_id == audit_id)
    if frame_required:
        rows = conn.execute(records.order_by(txn.position)).mappings().all()
        frame = pd.DataFrame(rows).loc[:, ["amount", "expenditure", "date", "vendor", "category", "risk", "outlier", "duplicate"]]
        frame["flagged"] = [row["finding"] is not None for row in rows]
        frame["duplicate"] = frame["duplicate"].astype(bool)
        frame["date"] = pd.to_datetime(frame["date"])
        flags = [_flagged_record(row) for row in rows if row["finding"] is not None]
        result.update(frame=frame, has_category=bool(analysis["has_category"]),
                      flagged=sorted(flags, key=lambda item: (-item["risk_score"], item["row_index"])))
    else:
        stmt = records.where(scores.finding.is_not(None)).order_by(scores.score.desc(), scores.position).limit(FLAG_LIMIT)
        result["flagged"] = [_flagged_record(row) for row in conn.execute(stmt).mappings()]
    return result
