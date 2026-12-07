import unittest

from datetime import date
from io import BytesIO
from storage_fixture import audit_database, new_owner

import numpy as np
import pandas as pd
from fastapi import UploadFile

from app.analysis.financial import build_analytics_frame, filter_options, filter_transactions, summarize_finances
from app.main import analyze, get_analytics
from app.report.pdf_report import generate_pdf_report
from app.utils.parsing import LedgerParseError, parse_ledger_csv


class LedgerParsingTests(unittest.TestCase):
    def test_mapping_quality_and_source_records(self):
        ledger = parse_ledger_csv(
            'Booked,Net,Partner,Account\r\n'
            '2025-01-15,"$1,250.50",A,001\r\n'
            '2025-01-15,"$1,250.50",A,001\r\n'
            'bad,($20.25),,002\r\n'
            '2025-02-01,"1,2.20",B,003\r\n'
            '2025-02-01,NaN,B,003\r\n'
            '2025-02-02,Infinity,B,003\r\n'
            '2025-03-04,7'.encode(),
            column_mapping={"date": "booked", "amount": "Net", "vendor": "Partner"},
        )
        self.assertEqual(ledger.df["Net"].tolist(), [1250.5, 1250.5, -20.25, 7])
        self.assertEqual(ledger.df["Account"].tolist(), ["001", "001", "002", ""])
        self.assertEqual(ledger.source_rows.tolist(), [2, 3, 4, 8])
        self.assertEqual(ledger.quality["missing_by_field"]["amount"], 1)
        self.assertEqual(ledger.quality["invalid_by_field"], {"amount": 2, "date": 1})
        self.assertEqual(ledger.quality["records_with_invalid_fields"], 3)
        self.assertEqual(ledger.quality["records_with_missing_fields"], 3)
        self.assertEqual(ledger.quality["duplicate_records"], 2)
        self.assertEqual(ledger.quality["dropped_records"], 3)
        self.assertTrue(pd.isna(ledger.df.loc[2, "Booked"]))

    def test_european_numbers_day_first_and_utc(self):
        ledger = parse_ledger_csv(
            'amount,date\n"€ 1.234,56",03/02/2025\n"(1 200,00)",2025-01-02T01:00:00+02:00\n"0,50",2025-02-01'.encode(),
            number_format="decimal_comma", day_first=True,
        )
        np.testing.assert_allclose(ledger.df["amount"], [1234.56, -1200, 0.5])
        self.assertEqual(ledger.df["date"].dt.strftime("%Y-%m-%d").tolist(), ["2025-02-03", "2025-01-01", "2025-02-01"])

    def test_invalid_schema_errors(self):
        cases = (
            (b"amount, AMOUNT\n1,2", {}),
            (b"amount,date\n1,2025-01-01,extra", {}),
            (b"debit,credit\n5,1", {}),
            (b"memo\nexample", {}),
            (b"amount\ninfinity\n", {}),
            (b'amount\n"unfinished\n', {}),
            (b"amount\n7", {"column_mapping": {"vendor": "absent"}}),
            (b"amount\n7", {"column_mapping": {"account": "amount"}}),
            (b"amount\n7", {"column_mapping": ["amount"]}),
        )
        for raw, options in cases:
            with self.subTest(raw=raw, options=options), self.assertRaises(LedgerParseError):
                parse_ledger_csv(raw, **options)
        selected = parse_ledger_csv(b"debit,credit\n5,1", column_mapping={"amount": "debit"})
        self.assertEqual(selected.df["debit"].tolist(), [5])


class FinancialAnalyticsTests(unittest.TestCase):
    def setUp(self):
        ledger = parse_ledger_csv(
            b"amount,date,vendor,account,category\n"
            b"100,2025-01-02,Acme,01,Travel\n"
            b"100,2025-01-02,Acme,01,Travel\n"
            b"100,2025-01-02,Acme,02,Travel\n"
            b"-20,2025-02-01,Delta,03,Utilities\n"
            b"50,bad,,,",
        )
        anomaly = {
            "risk_score": np.array([75, 40, 24, 100, 39.9]),
            "features": pd.DataFrame({"zscore_amount": [3, 0, 0, -3, 1]}),
        }
        self.frame = build_analytics_frame(ledger, anomaly, [{"row_index": 0}, {"row_index": 3}], "positive")
        self.options = filter_options(self.frame)
        self.negative_expense_frame = build_analytics_frame(ledger, anomaly, [], "negative")

    def test_totals_risk_and_patterns(self):
        result = summarize_finances(self.frame, self.options, True)
        self.assertEqual(result["kpis"], {
            "total_transaction_count": 5, "total_transaction_value": 330.0,
            "average_transaction_value": 66.0, "median_transaction_value": 100.0,
            "suspicious_transaction_count": 2, "high_risk_percentage": 40.0,
            "high_risk_transaction_value": 80.0,
            "flagged_transaction_value": 80.0, "duplicate_transaction_count": 2,
        })
        self.assertEqual([row["count"] for row in result["risk_distribution"]], [2, 1, 2])
        self.assertEqual([row["count"] for row in result["outlier_distribution"]], [1, 3, 1])
        self.assertEqual(result["monthly"], [
            {"month": "2025-01", "expenditure": 300, "high_risk_count": 1, "transaction_count": 3},
            {"month": "2025-02", "expenditure": 0, "high_risk_count": 1, "transaction_count": 1},
        ])
        self.assertEqual(result["unusual_frequency"], [{"month": "2025-01", "count": 3}])
        self.assertEqual(result["top_vendors"][0]["transaction_value"], 300)
        self.assertEqual(result["top_vendors"][1]["transaction_value"], 20)
        self.assertEqual(result["categories"][0]["category"], "Travel")
        self.assertEqual(sum(row["transaction_count"] for row in result["vendors"]), 5)
        negative = summarize_finances(self.negative_expense_frame, self.options, True)
        self.assertEqual([row["expenditure"] for row in negative["monthly"]], [0, 20])

    def test_combined_filters_and_empty_view(self):
        day = date(2025, 1, 2)
        filtered = filter_transactions(self.frame, day, day, "Acme", "high")
        result = summarize_finances(filtered, self.options, True)
        self.assertEqual(result["kpis"]["total_transaction_count"], 1)
        self.assertEqual(result["kpis"]["high_risk_percentage"], 100)
        self.assertEqual(result["kpis"]["duplicate_transaction_count"], 1)
        self.assertEqual(result["unusual_frequency"], [])
        empty = filter_transactions(self.frame, None, None, "Unknown", "low")
        result = summarize_finances(empty, self.options, True)
        self.assertEqual(result["kpis"]["total_transaction_count"], 0)
        self.assertIsNone(result["kpis"]["average_transaction_value"])
        self.assertEqual(result["monthly"], [])

    def test_optional_columns_absent(self):
        ledger = parse_ledger_csv(b"amount,date,memo\n52,bad,Invoice\n")
        anomaly = {"risk_score": [0], "features": pd.DataFrame({"zscore_amount": [0]})}
        frame = build_analytics_frame(ledger, anomaly, [], "positive")
        options = filter_options(frame)
        result = summarize_finances(frame, options, False)
        self.assertEqual(options["vendors"], [])
        self.assertIsNone(options["date_start"])
        self.assertEqual(result["vendors"], [])
        self.assertEqual(result["categories"], [])
        self.assertEqual(result["monthly"], [])


class ReportAnalyticsTests(unittest.TestCase):
    def test_filtered_flags_are_selected_before_the_display_limit(self):
        csv = b"amount,vendor\n" + b"100,A\n" * 205 + b"400,B\n" * 20
        upload = UploadFile(BytesIO(csv), filename="Department <Q1> & review.csv")
        with audit_database():
            owner = new_owner()
            report = analyze(owner, upload, "{}", "decimal_point", False, "positive")
            self.assertEqual(report["summary"]["Flagged transactions"], 225)
            self.assertEqual(len(report["flagged"]), 200)
            self.assertEqual(report["analytics"]["kpis"]["flagged_transaction_value"], 28500)
            filtered = get_analytics(report["report_id"], owner, vendor="B")
            self.assertEqual(len(filtered["flagged"]), 20)
            self.assertEqual(filtered["analytics"]["kpis"]["flagged_transaction_value"], 8000)
            pdf = generate_pdf_report(report["filename"], report["summary"], report["benford"], report["flagged"])
            self.assertTrue(pdf.startswith(b"%PDF-"))
