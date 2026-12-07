"""Persistent audit records and browser ownership credentials."""
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
import os

from fastapi import Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import (
    JSON, Column, Float, ForeignKey, ForeignKeyConstraint, Index, Integer, LargeBinary,
    MetaData, String, Table, Text, URL, create_engine, event, select,
)

metadata = MetaData()


def table(name, *columns):
    return Table(name, metadata, *columns)


def audit_key():
    return Column("audit_id", ForeignKey("audit_sessions.id", ondelete="CASCADE"), primary_key=True)


owners = table("owners", Column("digest", String(64), primary_key=True))
schema_revision = table("schema_revision", Column("version", Integer, primary_key=True))
datasets = table("datasets",
    Column("id", String(36), primary_key=True), Column("name", Text, nullable=False),
    Column("sha256", String(64), nullable=False), Column("byte_count", Integer, nullable=False),
    Column("quality", JSON, nullable=False))
audits = table("audit_sessions",
    Column("id", String(36), primary_key=True),
    Column("dataset_id", ForeignKey("datasets.id"), nullable=False, unique=True),
    Column("owner", ForeignKey("owners.digest"), nullable=False),
    Column("created_at", String(32), nullable=False), Column("completed_at", String(32), nullable=False),
    Column("transaction_count", Integer, nullable=False), Column("flagged_count", Integer, nullable=False))
Index("ix_audit_owner_date", audits.c.owner, audits.c.created_at, audits.c.id)
transactions = table("financial_transactions",
    audit_key(), Column("position", Integer, primary_key=True), Column("source_row", Integer, nullable=False),
    Column("amount", Float, nullable=False), Column("expenditure", Float, nullable=False),
    Column("date", String(10)), Column("vendor", Text), Column("category", Text),
    Column("account", Text), Column("description", Text))
scores = table("anomaly_findings",
    Column("audit_id", String(36), primary_key=True), Column("position", Integer, primary_key=True),
    Column("score", Float, nullable=False), Column("risk", String(8), nullable=False),
    Column("outlier", String(8), nullable=False), Column("duplicate", Integer, nullable=False),
    Column("finding", JSON(none_as_null=True)),
    ForeignKeyConstraint(["audit_id", "position"], [transactions.c.audit_id, transactions.c.position], ondelete="CASCADE"))
analytics = table("financial_analytics",
    audit_key(), Column("summary", JSON, nullable=False), Column("benford", JSON, nullable=False),
    Column("metrics", JSON, nullable=False), Column("options", JSON, nullable=False),
    Column("model", JSON, nullable=False), Column("has_category", Integer, nullable=False))
reports = table("audit_reports", audit_key(), Column("pdf", LargeBinary, nullable=False))
insights = table("ai_insights", audit_key(), Column("draft", JSON, nullable=False),
                 Column("status", String(24), nullable=False), Column("created_at", String(32), nullable=False))
reviews = table("human_reviews",
    Column("id", Integer, primary_key=True), Column("audit_id", ForeignKey("audit_sessions.id", ondelete="CASCADE"), nullable=False),
    Column("kind", String(16), nullable=False), Column("status", String(24), nullable=False),
    Column("notes", Text, nullable=False), Column("reviewed_at", String(32), nullable=False))
Index("ix_review_audit_kind_id", reviews.c.audit_id, reviews.c.kind, reviews.c.id)

finding_reviews = table("finding_reviews", audit_key(), Column("source_row", Integer, primary_key=True),
                       Column("status", String(24), nullable=False), Column("reviewed_at", String(32), nullable=False))

assistant_versions = table("assistant_versions", audit_key(), Column("version", Integer, primary_key=True),
                           Column("draft", JSON, nullable=False), Column("status", String(24), nullable=False),
                           Column("created_at", String(32), nullable=False), Column("approved_at", String(32)),
                           Column("feedback", Text, nullable=False), Column("focus", String(16), nullable=False),
                           Column("revised_from", Integer))


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@lru_cache(maxsize=8)
def open_database(url):
    engine = create_engine(url, hide_parameters=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")
    with engine.begin() as conn:
        schema_revision.create(conn, checkfirst=True)
        revision = conn.scalar(select(schema_revision.c.version))
        if revision is None:
            metadata.create_all(conn)
            conn.execute(schema_revision.insert().values(version=3))
        elif revision in (1, 2):
            if revision == 1:
                finding_reviews.create(conn, checkfirst=True)
            assistant_versions.create(conn, checkfirst=True)
            conn.execute(schema_revision.update().values(version=3))
        elif revision != 3:
            raise RuntimeError("Unsupported audit database schema revision.")
    return engine


def database():
    configured = os.getenv("AUDIT_DATABASE_URL")
    if configured:
        return open_database(configured)
    path = Path(__file__).resolve().parents[1] / "data"
    path.mkdir(exist_ok=True)
    return open_database(URL.create("sqlite", database=str(path / "finsight.sqlite3")))


def create_owner():
    token = token_urlsafe(32)
    digest = sha256(token.encode()).hexdigest()
    with database().begin() as conn:
        conn.execute(owners.insert().values(digest=digest))
    return {"token": token}


bearer = HTTPBearer(auto_error=False)


def require_owner(response: Response, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    token = credentials.credentials if credentials else ""
    if len(token) == 43:
        digest = sha256(token.encode()).hexdigest()
        with database().connect() as conn:
            if conn.scalar(select(owners.c.digest).where(owners.c.digest == digest)):
                response.headers["Cache-Control"] = "no-store"
                return digest
    raise HTTPException(401, "A valid audit workspace token is required.", headers={"WWW-Authenticate": "Bearer"})


def owned_audit(conn, owner, audit_id):
    row = conn.execute(select(audits).where(audits.c.owner == owner, audits.c.id == audit_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Audit not found.")
    return row


def review_record(conn, audit_id):
    row = conn.execute(select(reviews.c.status, reviews.c.notes, reviews.c.reviewed_at)
                       .where(reviews.c.audit_id == audit_id, reviews.c.kind == "manual")
                       .order_by(reviews.c.id.desc()).limit(1)).mappings().first()
    return dict(row) if row else {"status": "Pending", "notes": "", "reviewed_at": None}
