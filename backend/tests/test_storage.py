import unittest
from io import BytesIO

from fastapi import HTTPException, UploadFile
from sqlalchemy import event, func, select

from app import storage as db
from app.main import (
    FindingReview, list_findings, review_finding,
    AssistantRequest, ManualReview, ReviewRequest, analyze, audit_history, delete_audit, download_report,
    generate_assistant, get_analytics, get_assistant, get_audit, manual_review, review_assistant,
)
from storage_fixture import audit_database, new_owner


class PersistentAuditTests(unittest.TestCase):
    def upload(self, owner):
        return analyze(owner, UploadFile(BytesIO(b"amount,vendor,date\n100,A,2025-02-01\n57,B,\n100,A,2025-02-01"),
                         filename="ledger.csv"), "{}", "decimal_point", False, "positive")

    def test_reconnect_review_history_and_owner_isolation(self):
        with audit_database() as engine:
            owner = new_owner()
            other = new_owner()
            report = self.upload(owner)
            audit_id = report["report_id"]
            draft = generate_assistant(audit_id, AssistantRequest(), owner)
            self.assertEqual(draft["status"], "pending_review")
            review_assistant(audit_id, ReviewRequest(decision="approved"), owner)
            manual_review(audit_id, ManualReview(status="Confirmed Concern", notes="Verify invoice"), owner)
            pdf = download_report(audit_id, owner).body
            engine.dispose()
            self.assertEqual(download_report(audit_id, owner).body, pdf)
            self.assertEqual(get_assistant(audit_id, owner)["status"], "approved")
            self.assertEqual(get_audit(audit_id, owner)["review"]["notes"], "Verify invoice")
            self.assertEqual(get_analytics(audit_id, owner, vendor="A")["analytics"]["kpis"]["total_transaction_count"], 2)
            self.assertEqual(audit_history(owner, 50, 0)[0]["review_status"], "Confirmed Concern")
            self.assertEqual(audit_history(other, 50, 0), [])
            for operation in (get_audit, get_analytics, download_report, get_assistant, delete_audit):
                with self.subTest(operation=operation), self.assertRaises(HTTPException) as error:
                    operation(audit_id, other)
                self.assertEqual(error.exception.status_code, 404)
            delete_audit(audit_id, owner)
            self.assertEqual(audit_history(owner, 50, 0), [])
            with engine.connect() as conn:
                for table in (db.datasets, db.transactions, db.scores, db.analytics, db.reports, db.insights,
                              db.assistant_versions, db.reviews):
                    self.assertEqual(conn.scalar(select(func.count()).select_from(table)), 0)

    def test_failed_write_rolls_back_completed_snapshot(self):
        with audit_database() as engine:
            owner = new_owner()

            @event.listens_for(engine, "before_cursor_execute")
            def fail_pdf(_conn, _cursor, statement, _parameters, _context, _executemany):
                if statement.startswith("INSERT INTO audit_reports"):
                    raise RuntimeError("simulated partial write")

            with self.assertRaisesRegex(RuntimeError, "simulated partial write"):
                self.upload(owner)
            self.assertEqual(audit_history(owner, 50, 0), [])
            with engine.connect() as conn:
                self.assertEqual(conn.scalar(select(func.count()).select_from(db.datasets)), 0)

    def test_finding_filters_sort_and_persistent_review(self):
        with audit_database() as engine:
            owner, other = new_owner(), new_owner()
            audit = self.upload(owner)
            audit_id = audit["report_id"]
            page = list_findings(audit_id, owner, q="A", sort="source_row", direction="asc", offset=0)
            self.assertEqual([item["source_row"] for item in page["items"]], [2, 4])
            self.assertEqual(list_findings(audit_id, owner, q="%", offset=0)["total"], 0)
            with self.assertRaises(HTTPException):
                review_finding(audit_id, 2, FindingReview(status="Dismissed"), other)
            review_finding(audit_id, 2, FindingReview(status="Reviewed"), owner)
            engine.dispose()
            reviewed = list_findings(audit_id, owner, q="A", status="Reviewed", offset=0)
            self.assertEqual([item["source_row"] for item in reviewed["items"]], [2])
            self.assertEqual(get_audit(audit_id, owner)["review"]["status"], "Pending")
            self.assertIn("high_risk_transaction_value", audit["analytics"]["kpis"])

    def test_revision_one_upgrade_retains_existing_audit(self):
        with audit_database() as engine:
            owner = new_owner()
            audit_id = self.upload(owner)["report_id"]
            with engine.begin() as conn:
                db.finding_reviews.drop(conn)
                db.assistant_versions.drop(conn)
                conn.execute(db.schema_revision.update().values(version=1))
            upgraded = db.open_database.__wrapped__(engine.url)
            try:
                with upgraded.connect() as conn:
                    self.assertEqual(conn.scalar(select(db.schema_revision.c.version)), 3)
                self.assertEqual(get_audit(audit_id, owner)["total_transactions"], 3)
                review_finding(audit_id, 2, FindingReview(status="Reviewed"), owner)
            finally:
                upgraded.dispose()
